"""
configurator/api/views.py

API endpoints для Configurator.

Сборки:
    POST   /api/configurator/assemblies/           — создать
    GET    /api/configurator/assemblies/{id}/       — получить
    PATCH  /api/configurator/assemblies/{id}/       — обновить
    POST   /api/configurator/assemblies/{id}/expand/  — развернуть CG
    GET    /api/configurator/assemblies/{id}/bom/   — MBOM/EBOM

Компоненты:
    GET    /api/configurator/components/{id}/       — состояние
    PATCH  /api/configurator/components/{id}/       — own_requirements
    POST   /api/configurator/components/{id}/filter/  — подбор
    POST   /api/configurator/components/{id}/select/  — выбрать

Схема:
    GET    /api/configurator/equipment-types/{id}/filter-schema/
"""
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework import status
from django.shortcuts import get_object_or_404

from ai_assistant.models import CompositionGroup
from core.models import EquipmentType
from assemblies.models import (
    AssemblyRequirements,
    ComponentRequirement,
)
from configurator.services.expander import expand_composition_group
from configurator.services.resolver import (
    resolve_effective_requirements,
    resolve_all_components,
)
from configurator.services.filter_engine import (
    filter_by_requirements,
    select_product,
    get_filter_definitions_for_model,
)
from configurator.services.cascade import cascade_after_select
from assemblies.services import fork_assembly, fixate
from configurator.api.serializers import (
    AssemblyRequirementsSerializer,
    AssemblyRequirementsCreateSerializer,
    ComponentRequirementSerializer,
    ComponentRequirementUpdateSerializer,
)


# ═══════════════════════════════════════════════════════════════════
# AssemblyRequirements
# ═══════════════════════════════════════════════════════════════════


class AssemblyListView(APIView):
    """GET/POST /api/configurator/assemblies/ — список / создать сборку."""

    permission_classes = [AllowAny]

    def get(self, request):
        qs = AssemblyRequirements.objects.select_related('composition_group').order_by('-created_at')
        status_filter = request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)
        template = request.query_params.get('is_template')
        if template is not None:
            qs = qs.filter(is_template=template in ('1', 'true', 'True'))
        return Response(AssemblyRequirementsSerializer(qs, many=True).data)

    def post(self, request):
        serializer = AssemblyRequirementsCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        try:
            cg = CompositionGroup.objects.get(id=data['composition_group_id'], is_active=True)
        except CompositionGroup.DoesNotExist:
            return Response(
                {'error': f'CompositionGroup id={data["composition_group_id"]} not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        assembly = AssemblyRequirements.objects.create(
            composition_group=cg,
            name=data.get('name', ''),
            global_requirements=data.get('global_requirements', {}),
            status='draft',
        )

        # Разворачиваем CompositionGroup → дерево ComponentRequirement
        expand_composition_group(assembly)

        # Применяем global_requirements
        if assembly.global_requirements:
            resolve_all_components(assembly)

        result = AssemblyRequirementsSerializer(assembly).data
        return Response(result, status=status.HTTP_201_CREATED)


class AssemblyDetailView(APIView):
    """GET/PATCH /api/configurator/assemblies/{id}/"""

    permission_classes = [AllowAny]

    def get(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        return Response(AssemblyRequirementsSerializer(assembly).data)

    def patch(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        allowed = {'name', 'global_requirements', 'status'}
        for key in allowed:
            if key in request.data:
                setattr(assembly, key, request.data[key])
        assembly.save()

        # Если изменились global_requirements — пересчитываем все компоненты
        if 'global_requirements' in request.data:
            resolve_all_components(assembly)

        return Response(AssemblyRequirementsSerializer(assembly).data)


class AssemblyExpandView(APIView):
    """POST /api/configurator/assemblies/{id}/expand/ — переразвернуть CG."""

    permission_classes = [AllowAny]

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        expand_composition_group(assembly)

        if assembly.global_requirements:
            resolve_all_components(assembly)

        return Response(AssemblyRequirementsSerializer(assembly).data)


class AssemblyForkView(APIView):
    """POST /api/configurator/assemblies/{id}/fork/ — клонировать сборку."""

    permission_classes = [AllowAny]

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        for_requirements_change = request.data.get('for_requirements_change', False)
        requirement_version_id = request.data.get('requirement_version_id')

        new_requirement_version = None
        if requirement_version_id:
            from client_requests.models import ClientRequestItem
            new_requirement_version = get_object_or_404(ClientRequestItem, pk=requirement_version_id)

        clone = fork_assembly(
            assembly,
            for_requirements_change=for_requirements_change,
            new_requirement_version=new_requirement_version,
        )
        return Response(AssemblyRequirementsSerializer(clone).data, status=status.HTTP_201_CREATED)


class AssemblyFixateView(APIView):
    """POST /api/configurator/assemblies/{id}/fixate/ — закрепить сборку."""

    permission_classes = [AllowAny]

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        user = request.user if getattr(request.user, 'is_authenticated', False) else None
        try:
            fixate(assembly, user=user, comment=request.data.get('comment', ''))
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(AssemblyRequirementsSerializer(assembly).data)


class AssemblyBomView(APIView):
    """GET /api/configurator/assemblies/{id}/bom/ — MBOM/EBOM."""

    permission_classes = [AllowAny]

    def get(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)

        components = assembly.components.filter(
            status='selected',
        ).select_related('equipment_type').order_by('path')

        bom = []
        for cr in components:
            bom.append({
                'component_id': cr.id,
                'equipment_type': cr.equipment_type.code if cr.equipment_type else None,
                'equipment_name': cr.equipment_type.name if cr.equipment_type else None,
                'path': cr.path,
                'sku_id': cr.selected_sku_id,
                'sku_code': cr.selected_sku.code if cr.selected_sku else None,
                'product_name': cr.selected_product_specs.get('name', '') if cr.selected_product_specs else '',
                'product_code': cr.selected_product_specs.get('code', '') if cr.selected_product_specs else '',
            })

        return Response({
            'assembly_id': assembly.id,
            'assembly_name': assembly.name,
            'composition_group': assembly.composition_group.code if assembly.composition_group else None,
            'bom': bom,
            'total_selected': len(bom),
        })


# ═══════════════════════════════════════════════════════════════════
# ComponentRequirement
# ═══════════════════════════════════════════════════════════════════


class ComponentDetailView(APIView):
    """GET /api/configurator/components/{id}/ — состояние компонента."""

    permission_classes = [AllowAny]

    def get(self, request, pk):
        cr = get_object_or_404(ComponentRequirement, pk=pk)
        return Response(ComponentRequirementSerializer(cr).data)


class ComponentRequirementsView(APIView):
    """PATCH /api/configurator/components/{id}/requirements/ — own_requirements."""

    permission_classes = [AllowAny]

    def patch(self, request, pk):
        cr = get_object_or_404(ComponentRequirement, pk=pk)

        serializer = ComponentRequirementUpdateSerializer(cr, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        serializer.save()

        # Пересчитываем effective_requirements
        resolve_effective_requirements(cr)

        # included=False → status=skipped; included=True → вернуть в работу
        if 'included' in request.data:
            if cr.included:
                cr.status = 'requirements_filled' if cr.own_requirements else 'pending'
            else:
                cr.status = 'skipped'
            cr.save(update_fields=['status'])
        elif cr.own_requirements:
            cr.status = 'requirements_filled'
            cr.save(update_fields=['status'])

        return Response(ComponentRequirementSerializer(cr).data)


class ComponentFilterView(APIView):
    """POST /api/configurator/components/{id}/filter/ — запустить подбор."""

    permission_classes = [AllowAny]

    def post(self, request, pk):
        cr = get_object_or_404(ComponentRequirement, pk=pk)
        result = filter_by_requirements(cr)
        return Response(result)


class ComponentSelectView(APIView):
    """POST /api/configurator/components/{id}/select/ — выбрать продукт."""

    permission_classes = [AllowAny]

    def post(self, request, pk):
        cr = get_object_or_404(ComponentRequirement, pk=pk)

        product_id = request.data.get('product_id')
        if not product_id:
            return Response(
                {'error': 'product_id is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        specs = select_product(cr, int(product_id))
        if not specs:
            return Response(
                {'error': f'Product id={product_id} not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Каскад: DerivationRule + FittingPattern
        cascade_result = cascade_after_select(cr)

        return Response({
            'component_id': cr.id,
            'selected_product': specs,
            'cascade': cascade_result,
        })


# ═══════════════════════════════════════════════════════════════════
# Filter Schema
# ═══════════════════════════════════════════════════════════════════


class FilterSchemaView(APIView):
    """
    GET /api/configurator/equipment-types/{id}/filter-schema/

    Возвращает схему формы требований для equipment_type
    на основе FilterDefinition продукт-модели.

    Ответ: {fields: [{param_name, label, field_type, options, ...}], defaults: {...}}
    """
    permission_classes = [AllowAny]

    def get(self, request, pk):
        et = get_object_or_404(EquipmentType, pk=pk, is_active=True)

        from configurator.services.registry import get_product_model_class

        try:
            model_class = get_product_model_class(et)
        except KeyError:
            return Response(
                {'error': f'No product model registered for equipment_type "{et.code}"'},
                status=status.HTTP_404_NOT_FOUND,
            )

        # ── Спец-путь для пневмопривода: поля из PA selector ──
        if et.code == 'pneumatic-actuator':
            pa_fields = _get_pa_filter_schema(model_class)
            return Response({
                'equipment_type': et.code,
                'equipment_type_name': et.name,
                'fields': pa_fields,
            })

        # ── Каталожный FilterDefinition — единый источник правды ──
        filter_defs = get_filter_definitions_for_model(model_class)

        # Параметры, задаваемые глобально (Exd/климат) — не дублируем их
        # в форме отдельного компонента.
        global_only = {'exd_id', 'climate', 'work_temp_min', 'work_temp_max'}

        fields = []
        for fd in filter_defs:
            if fd.param_name in global_only:
                continue
            try:
                options = fd.get_options(model_class)
            except Exception:
                options = []
            fields.append({
                'param_name': fd.param_name,
                'label': fd.label,
                'filter_type': fd.filter_type.value,
                'data_source_type': fd.data_source_type.value,
                'options': options,
            })

        return Response({
            'equipment_type': et.code,
            'equipment_type_name': et.name,
            'fields': fields,
        })


# ── PA filter schema helper ──

def _get_pa_filter_schema(model_class) -> list[dict]:
    """
    Возвращает поля формы требований для пневмопривода.

    Использует get_actuator_options() из PA selector для получения
    всех доступных опций (varieties, safety_positions, ip, exd, etc.).
    """
    from pneumatic_actuators.actuator_selector_handler import get_actuator_options

    try:
        options = get_actuator_options()
    except Exception:
        return []

    fields = []

    # Серия моделей (загружаем отдельно — get_actuator_options не возвращает)
    try:
        from pneumatic_actuators.models import PneumaticActuatorModelLine
        model_lines = [
            {'id': ml.id, 'name': ml.name, 'code': ml.code or ''}
            for ml in PneumaticActuatorModelLine.objects.filter(is_active=True).order_by('sorting_order', 'name')
        ]
    except Exception:
        model_lines = []
    fields.append({
        'param_name': 'model_line_id',
        'model_field': 'model_line_id',
        'label': 'Серия моделей',
        'filter_type': 'choice',
        'parameter_rule_code': None,
        'options': model_lines,
    })

    # Давление в пневмосистеме (только для PA)
    try:
        from params.models import PneumaticAirSupplyPressure
        pressures = [
            {'id': p.id, 'name': p.name, 'code': p.code or ''}
            for p in PneumaticAirSupplyPressure.objects.filter(is_active=True).order_by('sorting_order', 'name')
        ]
    except Exception:
        pressures = []
    fields.append({
        'param_name': 'air_pressure_id',
        'model_field': 'air_pressure_id',
        'label': 'Давление в пневмосистеме',
        'filter_type': 'choice',
        'parameter_rule_code': None,
        'options': pressures,
    })

    # Вид привода (DA/SR)
    fields.append({
        'param_name': 'actuator_variety_id',
        'model_field': 'actuator_variety_id',
        'label': 'Вид привода',
        'filter_type': 'choice',
        'parameter_rule_code': None,
        'options': options.get('actuator_varieties', []),
    })

    # Положение безопасности (для SR)
    fields.append({
        'param_name': 'safety_position_id',
        'model_field': 'safety_position_id',
        'label': 'Положение безопасности',
        'filter_type': 'choice',
        'parameter_rule_code': None,
        'options': options.get('safety_positions', []),
    })

    # Покрытие корпуса
    fields.append({
        'param_name': 'coating_id',
        'model_field': 'coating_id',
        'label': 'Покрытие корпуса',
        'filter_type': 'choice',
        'parameter_rule_code': None,
        'options': options.get('coating_options', []),
    })

    # Ручной дублёр
    fields.append({
        'param_name': 'manual_override_id',
        'model_field': 'manual_override_id',
        'label': 'Ручной дублёр',
        'filter_type': 'choice',
        'parameter_rule_code': None,
        'options': options.get('manual_override_options', []),
    })

    # IP
    fields.append({
        'param_name': 'ip_id',
        'model_field': 'ip',
        'label': 'IP защита',
        'filter_type': 'ip_rank',
        'parameter_rule_code': 'ip',
        'options': options.get('ip_options', []),
    })

    # Exd (наследуется из global)
    fields.append({
        'param_name': 'exd',
        'model_field': 'exd',
        'label': 'Взрывозащита (из глобальных)',
        'filter_type': 'exd_compatible',
        'parameter_rule_code': 'exd',
        'options': options.get('exd_options', []),
    })

    # Температура (наследуется из global)
    fields.append({
        'param_name': 'temp_min',
        'model_field': 'temp_min',
        'label': 'Мин. температура (из глобальных)',
        'filter_type': 'temp_min',
        'parameter_rule_code': 'temperature_min',
        'options': options.get('temperature_options', []),
    })
    fields.append({
        'param_name': 'temp_max',
        'model_field': 'temp_max',
        'label': 'Макс. температура (из глобальных)',
        'filter_type': 'temp_max',
        'parameter_rule_code': 'temperature_max',
        'options': options.get('temperature_options', []),
    })

    return fields
