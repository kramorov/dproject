"""
configurator/api/views.py

API endpoints для Configurator.

Сборки:
    POST   /api/configurator/assemblies/           — создать
    GET    /api/configurator/assemblies/{id}/       — получить
    PATCH  /api/configurator/assemblies/{id}/       — обновить
    POST   /api/configurator/assemblies/{id}/expand/  — развернуть CG
    GET    /api/configurator/assemblies/{id}/bom/   — MBOM/EBOM
    DELETE /api/configurator/assemblies/{id}/       — удалить сборку
    POST   /api/configurator/assemblies/bulk-delete/ — удалить сборки по ids

Компоненты:
    GET    /api/configurator/components/{id}/       — состояние
    PATCH  /api/configurator/components/{id}/       — own_requirements
    POST   /api/configurator/components/{id}/filter/  — подбор
    POST   /api/configurator/components/{id}/select/  — выбрать

Схема:
    GET    /api/configurator/equipment-types/{id}/filter-schema/
    GET    /api/configurator/derivation-options/?source_type=&target_type=
"""
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from django.http import HttpResponse
from rest_framework import status
from django.db import models
from django.db.models import Q
from django.shortcuts import get_object_or_404

from core.permissions import SystemObjectPermission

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
from configurator.services.cascade import cascade_after_select, recompute_all_derivations
from assemblies.services import (
    fork_assembly,
    fixate,
    assembly_to_cart,
    assembly_to_request_goods,
    delete_assemblies,
)
from configurator.services.compliance import build_assembly_compliance
from assemblies.services.price import (
    apply_prices_to_db,
    build_assembly_price,
    save_price_calculation,
)
from assemblies.services.goods import iter_assembly_lines
from configurator.api.serializers import (
    AssemblyRequirementsSerializer,
    AssemblyRequirementsCreateSerializer,
    ComponentRequirementSerializer,
    ComponentRequirementUpdateSerializer,
)


def _resolve_requirement_version(requirement_version_id):
    """Резолвит ClientRequestItem по UUID (или None)."""
    if not requirement_version_id:
        return None
    from client_requests.models import ClientRequestItem
    return get_object_or_404(ClientRequestItem, pk=requirement_version_id)


def _int_param(value):
    """Целочисленный id из query/тела; None для пустого, ValueError для мусора."""
    if value in (None, ''):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f'Некорректный идентификатор: {value!r}')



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
            requirement_version=_resolve_requirement_version(data.get('requirement_version_id')),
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

    def get_permissions(self):
        # Удаление сборки — разрушающее действие: только с правом configurator.rules.
        if self.request.method == 'DELETE':
            self.permission_classes = [SystemObjectPermission]
            self.required_object = 'configurator.rules'
            self.required_action = 'edit'
        return super().get_permissions()

    def get(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        return Response(AssemblyRequirementsSerializer(assembly).data)

    def patch(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        allowed = {'name', 'global_requirements'}
        for key in allowed:
            if key in request.data:
                setattr(assembly, key, request.data[key])

        # Привязка к позиции запроса (перепривязка допустима только для draft;
        # фиксированная сборка уже является снимком).
        if 'requirement_version_id' in request.data:
            if assembly.status != 'draft':
                return Response(
                    {'error': 'Нельзя перепривязать fixed-сборку к другой позиции'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            assembly.requirement_version = _resolve_requirement_version(
                request.data.get('requirement_version_id')
            )

        assembly.save()

        # Если изменились global_requirements — пересчитываем каскад (глобальные
        # правила и правила со scope=global влияют на cascade_params потомков) и
        # effective_requirements. У fixed-сборки каскад не пересчитываем, чтобы
        # не сбросить выбор в зафиксированном снимке.
        if 'global_requirements' in request.data:
            if assembly.status == 'draft':
                recompute_all_derivations(assembly)
            resolve_all_components(assembly)

        return Response(AssemblyRequirementsSerializer(assembly).data)

    def delete(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        assembly.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AssemblyBulkDeleteView(APIView):
    """POST /api/configurator/assemblies/bulk-delete/ — удалить сборки по ids."""

    permission_classes = [SystemObjectPermission]
    required_object = 'configurator.rules'
    required_action = 'edit'

    def post(self, request):
        ids = request.data.get('ids')
        if not isinstance(ids, list) or not ids:
            return Response(
                {'error': 'ids (non-empty list) is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            ids = [int(i) for i in ids]
        except (TypeError, ValueError):
            return Response(
                {'error': 'ids must be integers'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(delete_assemblies(ids))


class AssemblyComplianceView(APIView):
    """GET /api/configurator/assemblies/{id}/compliance/ — анализ соответствия."""

    permission_classes = [AllowAny]

    def get(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        return Response(build_assembly_compliance(assembly))


class AssemblyPriceView(APIView):
    """GET /api/configurator/assemblies/{id}/price/ — расчёт цены сборки.

    Query params (все опциональны):
      calculation_id — отдать сохранённый расчёт (снимок);
      currency_id — валюта КП для свежего расчёта;
      price_variety_id — вид цены для свежего расчёта.
    """

    permission_classes = [AllowAny]

    def get(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)

        try:
            calc_id = _int_param(request.query_params.get('calculation_id'))
            currency_id = _int_param(request.query_params.get('currency_id'))
            variety_id = _int_param(request.query_params.get('price_variety_id'))
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        calculation = None
        if calc_id is not None:
            from assemblies.models import PriceCalculation
            calculation = get_object_or_404(PriceCalculation, pk=calc_id, assembly=assembly)

        currency = None
        if currency_id is not None:
            from price.models import Currency
            currency = Currency.objects.filter(pk=currency_id).first()

        price_variety = None
        if variety_id is not None:
            from price.models import PriceVariety
            price_variety = PriceVariety.objects.filter(pk=variety_id).first()

        return Response(build_assembly_price(
            assembly,
            calculation=calculation,
            currency=currency,
            price_variety=price_variety,
        ))


class AssemblyPriceCalculationView(APIView):
    """POST/DELETE /api/configurator/assemblies/{id}/price-calculations/

    POST — сохранить расчёт цены (снимок строк) или обновить существующий
    (по calculation_id в теле); DELETE — удалить по calculation_id в теле/query.
    """

    permission_classes = [SystemObjectPermission]
    # Цепочка «калькуляция → документ установки цен»: доступна и правилам
    # конфигуратора, и администраторам цен — иначе сохранение и формирование
    # документа расходятся по правам (фронт сохраняет калькуляцию перед
    # формированием документа).
    required_objects = [
        ('configurator.rules', 'edit'),
        ('admin.prices', 'edit'),
    ]

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        raw_calc_id = request.data.get('calculation_id')
        is_update = raw_calc_id not in (None, '')
        try:
            calc = save_price_calculation(assembly, request.data, user=request.user)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            build_assembly_price(assembly, calculation=calc),
            status=status.HTTP_200_OK if is_update else status.HTTP_201_CREATED,
        )

    def delete(self, request, pk):
        from assemblies.models import PriceCalculation

        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        raw_calc_id = request.data.get('calculation_id') or request.query_params.get('calculation_id')
        try:
            calc_id = _int_param(raw_calc_id)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if calc_id is None:
            return Response(
                {'error': 'calculation_id is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        calc = PriceCalculation.objects.filter(pk=calc_id, assembly=assembly).first()
        if calc is None:
            return Response({'error': 'Расчёт не найден'}, status=status.HTTP_404_NOT_FOUND)
        calc.delete()
        return Response({'deleted': True})


class AssemblyPriceApplyView(APIView):
    """POST /api/configurator/assemblies/{id}/price/apply/ — записать цены в БД.

    Тело: currency_id, items[{sku_id, price_no_discount, supplier_price,
    supplier_currency_id, markup_pct}], retail_variety_id, cost_variety_id.
    Себестоимость пишется в валюте поставщика, розничная цена («Цена без
    скидки») — в валюте КП и в рублях по курсу ЦБ.
    Право — ``admin.prices`` (домен цен), не только configurator.rules.
    """

    permission_classes = [SystemObjectPermission]
    required_object = 'admin.prices'
    required_action = 'edit'

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        try:
            result = apply_prices_to_db(assembly, request.data)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class AssemblyPriceDocumentView(APIView):
    """POST /api/configurator/assemblies/{id}/price-document/ — сформировать
    черновик комплексного документа установки цен из расчёта цены сборки.

    Тело — текущее состояние таблицы «Расчет цены» (currency_id,
    price_variety_id, calculation_id, name, items[{sku_id, price_no_discount,
    supplier_price, supplier_currency_id}]). Возвращает документ в формате
    редактора (serialize_document).
    """

    permission_classes = [SystemObjectPermission]
    required_objects = [
        ('admin.prices', 'edit'),
        ('configurator.rules', 'edit'),
    ]

    def post(self, request, pk):
        from price.services.complex_document import (
            build_document_from_assembly,
            serialize_document,
        )

        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        try:
            doc = build_document_from_assembly(assembly, request.data, user=request.user)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serialize_document(doc), status=status.HTTP_201_CREATED)


class AssemblyPriceSkuSearchView(APIView):
    """GET /api/configurator/assemblies/{id}/price/sku-search/?q=...

    Поиск активных SKU по коду/названию для ручного добавления строки в
    калькуляцию. Если переданы currency_id и price_variety_id, возвращает
    также справочную цену из БД (в валюте источника и в RUB).
    """

    permission_classes = [SystemObjectPermission]
    required_objects = [
        ('configurator.rules', 'view'),
        ('admin.prices', 'view'),
    ]

    def get(self, request, pk):
        from assemblies.services.price import (
            _rates_from_json,
            get_latest_rates,
            lookup_prices,
        )
        from price.models import Currency, PriceVariety
        from sku.models import SKU

        get_object_or_404(AssemblyRequirements, pk=pk)
        q = (request.query_params.get('q') or '').strip()
        if not q:
            return Response({'results': []})
        try:
            currency_id = _int_param(request.query_params.get('currency_id'))
            variety_id = _int_param(request.query_params.get('price_variety_id'))
            calc_id = _int_param(request.query_params.get('calculation_id'))
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        qs = (SKU.objects
              .filter(is_active=True)
              .filter(Q(code__icontains=q) | Q(name__icontains=q))
              .order_by('code')[:20])
        skus = list(qs)
        currency = Currency.objects.filter(pk=currency_id).first() if currency_id else None
        variety = PriceVariety.objects.filter(pk=variety_id).first() if variety_id else None
        prices = {}
        if skus and currency is not None and variety is not None:
            rates = None
            if calc_id:
                from assemblies.models import PriceCalculation

                calculation = PriceCalculation.objects.filter(
                    pk=calc_id, assembly_id=pk,
                ).first()
                if calculation is not None:
                    rates = _rates_from_json(calculation.exchange_rates)
            if not rates:
                _, rates = get_latest_rates()
            prices = lookup_prices([s.id for s in skus], variety, currency, rates)

        results = []
        for s in skus:
            price = prices.get(s.id) or {}
            results.append({
                'id': s.id,
                'code': s.code,
                'name': s.name,
                'base_price': price.get('base_price'),
                'base_currency_id': price.get('base_currency_id'),
                'base_currency_code': price.get('base_currency_code'),
                'base_price_rub': price.get('base_price_rub'),
                'price_no_discount': price.get('price_no_discount'),
            })
        return Response({'results': results})


class AssemblyExpandView(APIView):
    """POST /api/configurator/assemblies/{id}/expand/ — переразвернуть CG."""

    permission_classes = [AllowAny]

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        expand_composition_group(assembly)

        if assembly.global_requirements:
            resolve_all_components(assembly)

        return Response(AssemblyRequirementsSerializer(assembly).data)


class AssemblyRecomputeDerivationsView(APIView):
    """POST /api/configurator/assemblies/{id}/recompute-derivations/.

    Отладочное обновление автоподстановки: пересчитывает cascade_params по всем
    выбранным родителям заново (без пересоздания аксессуаров) и возвращает
    обновлённую сборку.
    """

    permission_classes = [AllowAny]

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        result = recompute_all_derivations(assembly)
        return Response({
            'recomputed': result,
            'assembly': AssemblyRequirementsSerializer(assembly).data,
        })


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
            result = fixate(assembly, user=user, comment=request.data.get('comment', ''))
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        reused = result.pk != assembly.pk
        if reused:
            # Избыточный черновик (тот же состав, что у существующей сборки) —
            # удаляем, чтобы не плодить дубликаты в БД.
            assembly.delete()
        data = AssemblyRequirementsSerializer(result).data
        data['reused'] = reused
        return Response(data)


class AssemblyBomView(APIView):
    """GET /api/configurator/assemblies/{id}/bom/ — MBOM/EBOM."""
    permission_classes = [AllowAny]

    def get(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)

        bom = []
        for cr, qty, path in iter_assembly_lines(assembly):
            if not cr.selected_sku_id:
                continue
            bom.append({
                'component_id': cr.id,
                'equipment_type': cr.equipment_type.code if cr.equipment_type else None,
                'equipment_name': cr.equipment_type.name if cr.equipment_type else None,
                'path': path,
                'quantity': qty,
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


class AssemblyToCartView(APIView):
    """POST /api/configurator/assemblies/{id}/to-cart/ — добавить сборку в корзину (товары)."""

    permission_classes = [AllowAny]

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)

        cart = None
        if request.data.get('cart_id'):
            from cart.models import Cart
            cart = get_object_or_404(Cart, pk=request.data['cart_id'])

        client_request = None
        if request.data.get('client_request_id'):
            from client_requests.models import ClientRequest
            client_request = get_object_or_404(ClientRequest, pk=request.data['client_request_id'])

        cart, lines = assembly_to_cart(
            assembly,
            cart=cart,
            client_request=client_request,
            replace=bool(request.data.get('replace', False)),
        )

        from cart.serializers import CartSerializer
        return Response({
            'cart_id': str(cart.id),
            'cart': CartSerializer(cart).data,
            'lines_added': len(lines),
        })


class AssemblyQuotationPreviewView(APIView):
    """GET /api/configurator/assemblies/{id}/quotation/preview/ — КП (JSON, попап).

    Query params:
      calculation_id — сохранённая калькуляция (иначе свежий расчёт);
      опции окна настройки вида КП (table_composition, lead_time, compliance,
      descriptions, hide_article, specification, certificates) — bool-подобные.
    """

    permission_classes = [SystemObjectPermission]
    required_objects = [
        ('configurator.rules', 'view'),
        ('admin.prices', 'view'),
    ]

    def get(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)

        try:
            calc_id = _int_param(request.query_params.get('calculation_id'))
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        calculation = None
        if calc_id is not None:
            from assemblies.models import PriceCalculation
            calculation = get_object_or_404(
                PriceCalculation, pk=calc_id, assembly=assembly,
            )

        from commercial.services.assembly_quotation_preview import (
            OPTION_DEFS,
            build_assembly_quotation_preview,
        )

        options = {
            key: request.query_params.get(key)
            for key, _label in OPTION_DEFS
            if key in request.query_params
        }
        data = build_assembly_quotation_preview(
            assembly, calculation=calculation, options=options,
        )
        return Response(data)


class AssemblyQuotationCertificatesView(APIView):
    """GET /api/configurator/assemblies/{id}/quotation/certificates/ — ZIP сертификатов.

    Уникальные SKU калькуляции → активные сертификаты серии → email-вариант
    PDF → ZIP. Query param: calculation_id (опционально).
    """

    permission_classes = [SystemObjectPermission]
    required_objects = [
        ('configurator.rules', 'view'),
        ('admin.prices', 'view'),
    ]

    def get(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)

        try:
            calc_id = _int_param(request.query_params.get('calculation_id'))
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        calculation = None
        if calc_id is not None:
            from assemblies.models import PriceCalculation
            calculation = get_object_or_404(
                PriceCalculation, pk=calc_id, assembly=assembly,
            )

        from commercial.services.assembly_quotation_preview import (
            build_quotation_certificates_zip,
        )

        result = build_quotation_certificates_zip(assembly, calculation=calculation)
        if not result['files']:
            return Response(
                {'error': 'Для позиций калькуляции не найдено сертификатов'},
                status=status.HTTP_404_NOT_FOUND,
            )
        response = HttpResponse(result['bytes'], content_type='application/zip')
        response['Content-Disposition'] = (
            f'attachment; filename="{result["filename"]}"'
        )
        response['X-Cert-Files-Count'] = str(len(result['files']))
        return response


class AssemblyQuotationView(APIView):
    """GET /api/configurator/assemblies/{id}/quotation/ — КП (.docx) по сборке."""

    permission_classes = [AllowAny]

    def get(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)

        from commercial.services.assembly_quotation import build_assembly_quotation

        calculation = None
        raw_calc_id = request.query_params.get('calculation_id')
        if raw_calc_id:
            try:
                calc_id = _int_param(raw_calc_id)
            except ValueError as exc:
                return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            from assemblies.models import PriceCalculation
            calculation = get_object_or_404(
                PriceCalculation, pk=calc_id, assembly=assembly,
            )

        docx_bytes = build_assembly_quotation(assembly, calculation=calculation)

        filename = f'Assembly_{assembly.id}_quotation.docx'
        response = HttpResponse(
            docx_bytes,
            content_type=(
                'application/vnd.openxmlformats-officedocument'
                '.wordprocessingml.document'
            ),
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response


class AssemblyToRequestView(APIView):
    """POST /api/configurator/assemblies/{id}/to-request/ — добавить сборку в таблицу товаров заявки."""

    permission_classes = [AllowAny]

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        client_request_id = request.data.get('client_request_id')
        if not client_request_id:
            return Response(
                {'error': 'client_request_id is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from client_requests.models import ClientRequest
        client_request = get_object_or_404(ClientRequest, pk=client_request_id)

        created, lines = assembly_to_request_goods(
            assembly,
            client_request,
            replace=bool(request.data.get('replace', False)),
        )
        return Response({
            'client_request_id': str(client_request.id),
            'goods_added': created,
            'lines': lines,
        })


class AssemblyAddModuleView(APIView):
    """POST /api/configurator/assemblies/{id}/add-module/ — вставить сборку-модуль (assembly_ref)."""

    permission_classes = [AllowAny]

    def post(self, request, pk):
        assembly = get_object_or_404(AssemblyRequirements, pk=pk)
        module_id = request.data.get('assembly_ref_id')
        if not module_id:
            return Response(
                {'error': 'assembly_ref_id is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        module = get_object_or_404(AssemblyRequirements, pk=module_id)
        if module.id == assembly.id:
            return Response(
                {'error': 'Нельзя вложить сборку саму в себя'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        parent_id = request.data.get('parent_id')
        parent = None
        if parent_id:
            parent = get_object_or_404(ComponentRequirement, pk=parent_id, assembly=assembly)

        try:
            quantity = int(request.data.get('quantity', 1))
        except (TypeError, ValueError):
            quantity = 1
        if quantity < 1:
            quantity = 1

        max_order = assembly.components.aggregate(
            max_order=models.Max('order')
        )['max_order'] or 0
        max_order += 1

        cr = ComponentRequirement.objects.create(
            assembly=assembly,
            equipment_type=None,
            composition_group_node=None,
            parent=parent,
            path=f"{parent.path}/M{max_order}" if parent else f"M{max_order}",
            level=(parent.level + 1) if parent else 1,
            order=max_order,
            status='selected',
            included=True,
            quantity=quantity,
            assembly_ref=module,
        )

        return Response(
            ComponentRequirementSerializer(cr).data,
            status=status.HTTP_201_CREATED,
        )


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
        elif cr.status == 'requirements_filled':
            # Сброс собственных требований — компонент снова без заполненных
            # требований (выбранные/пропущенные статусы не трогаем).
            cr.status = 'pending'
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

        # Подсказки для PA: у одного body несколько активных MLI (DA/SR, серии),
        # без них select_product() недетерминирован. Необязательны.
        model_line_id = request.data.get('model_line_id')
        actuator_variety = request.data.get('actuator_variety')
        try:
            model_line_id = int(model_line_id) if model_line_id not in (None, '') else None
        except (TypeError, ValueError):
            model_line_id = None
        actuator_variety = str(actuator_variety) if actuator_variety not in (None, '') else None

        specs = select_product(
            cr, int(product_id),
            model_line_id=model_line_id,
            actuator_variety=actuator_variety,
        )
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


# Поля модели-источника, читаемые каскадом напрямую (не FilterDefinition),
# — дополнительные опции селектора «Field» в DerivationRule.
_EXTRA_PRODUCT_FIELDS = {
    'directional-valve': [
        {'value': 'pneumatic_connection_thread_id',
         'label': 'Резьба пневмовыхода (тип+размер)'},
        {'value': 'cable_gland_thread_id',
         'label': 'Резьба отверстий КВ (тип+размер)'},
    ],
}


def _build_filter_schema_fields(et):
    """Список полей требований для типа (FilterDefinition + PA-спецпуть).

    Raises KeyError, если для equipment_type нет зарегистрированной модели.
    """
    from configurator.services.registry import get_product_model_class

    model_class = get_product_model_class(et)

    # ── Спец-путь для пневмопривода: поля из PA selector ──
    if et.code == 'pneumatic-actuator':
        return _get_pa_filter_schema(model_class)

    # ── Каталожный FilterDefinition — единый источник правды ──
    filter_defs = get_filter_definitions_for_model(model_class)

    # Климат — отдельный слайдер в блоке глобальных требований (не дублируем).
    # exd/ip/temp показываем в форме компонента как опциональные: пусто =
    # «из глобальных требований», своё значение = переопределение глобала.
    global_only = {'climate'}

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
            'filter_type': getattr(fd.filter_type, 'value', fd.filter_type),
            'data_source_type': getattr(fd.data_source_type, 'value', fd.data_source_type),
            'global_key': getattr(fd, 'global_key', None),
            'options': options,
        })
    return fields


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

        try:
            fields = _build_filter_schema_fields(et)
        except KeyError:
            return Response(
                {'error': f'No product model registered for equipment_type "{et.code}"'},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response({
            'equipment_type': et.code,
            'equipment_type_name': et.name,
            'fields': fields,
        })


class IpOptionsView(APIView):
    """GET /api/configurator/ip-options/ — активные IpOption для глобального фильтра IP."""
    permission_classes = [AllowAny]

    def get(self, request):
        from params.models import IpOption
        options = IpOption.objects.filter(is_active=True).order_by('sorting_order', 'name')
        return Response([
            {'id': o.id, 'name': o.name or o.code or str(o), 'code': o.code or ''}
            for o in options
        ])


class RecommendationView(APIView):
    """GET /api/configurator/recommendation/?source_type=<code>&target_type=<code>

    Рекомендация по выбору опций приёмника для пары источник→приёмник (Markdown).
    Приоритет: точное совпадение (source,target), затем глобальная (source=null,
    target). Возвращает {title, text, source_type_code, target_type_code} или 404.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        from core.models import EquipmentType
        from configurator.models import SelectionRecommendation

        source_code = (request.query_params.get('source_type') or '').strip()
        target_code = (request.query_params.get('target_type') or '').strip()
        if not target_code:
            return Response({'error': 'target_type query param required'}, status=400)

        source = EquipmentType.objects.filter(code=source_code, is_active=True).first() if source_code else None
        target = EquipmentType.objects.filter(code=target_code, is_active=True).first()
        if target is None:
            return Response({'error': f'Unknown target_type: {target_code}'}, status=404)

        qs = SelectionRecommendation.objects.filter(target_type=target, is_active=True)
        if source is not None:
            rec = qs.filter(source_type=source).first()
        else:
            rec = None
        if rec is None:
            rec = qs.filter(source_type__isnull=True).first()
        if rec is None:
            return Response({'error': 'No recommendation'}, status=404)

        return Response({
            'id': rec.id,
            'title': rec.get_title(),
            'text': rec.get_text(),
            'source_type_code': rec.source_type.code if rec.source_type else None,
            'target_type_code': rec.target_type.code if rec.target_type else None,
        })


class DerivationOptionsView(APIView):
    """
    GET /api/configurator/derivation-options/?source_type=<id>&target_type=<id>

    Строгие опции селекторов для DerivationRule:
      - source.product_fields — поля модели-источника, участвующие в фильтрах
        (FilterDefinition.model_field; scope=product);
      - source.own_params      — параметры собственных требований источника (scope=own);
      - source.global_params   — ключи глобальных требований сборки (scope=global);
      - target_params          — параметры требований приёмника (target_param).
    """
    permission_classes = [AllowAny]

    def get(self, request):
        source_type_id = request.query_params.get('source_type')
        target_type_id = request.query_params.get('target_type')

        payload = {
            'source': {
                'product_fields': [],
                'own_params': [],
                'global_params': self._global_params(),
            },
            'target_params': [],
        }

        if source_type_id:
            et_src = EquipmentType.objects.filter(id=source_type_id, is_active=True).first()
            if et_src:
                payload['source']['product_fields'] = self._product_fields(et_src)
                payload['source']['own_params'] = self._param_options(et_src)

        if target_type_id:
            et_tgt = EquipmentType.objects.filter(id=target_type_id, is_active=True).first()
            if et_tgt:
                payload['target_params'] = self._param_options(et_tgt)

        return Response(payload)

    def _param_options(self, et):
        try:
            fields = _build_filter_schema_fields(et)
        except KeyError:
            return []
        return [
            {'value': f.get('param_name'), 'label': f.get('label') or f.get('param_name')}
            for f in fields if f.get('param_name')
        ]

    def _product_fields(self, et):
        """Поля модели-источника, участвующие в фильтрах (FilterDefinition.model_field).

        Строгий селектор «Field» ограничиваем только полями, реально
        используемыми при подборе модели — они и есть допустимые значения
        для проброса по каскаду.
        """
        from configurator.services.registry import get_product_model_class
        try:
            model_class = get_product_model_class(et)
        except KeyError:
            return []

        if et.code == 'pneumatic-actuator':
            raw = _get_pa_filter_schema(model_class)
            opts = [{'value': f.get('model_field'), 'label': f.get('label') or f.get('model_field')} for f in raw]
        else:
            opts = [
                {'value': fd.model_field, 'label': fd.label or fd.model_field}
                for fd in get_filter_definitions_for_model(model_class)
            ]

        # Поля продукта, которые каскад читает напрямую (не являются
        # FilterDefinition): резьба порта/отверстий — одно значение типа+размера.
        extra_fields = _EXTRA_PRODUCT_FIELDS.get(et.code, [])
        opts.extend(extra_fields)

        seen = set()
        out = []
        for o in opts:
            value = (o.get('value') or '').strip()
            if not value or value in seen:
                continue
            seen.add(value)
            out.append({'value': value, 'label': o.get('label') or value})
        return out

    def _global_params(self):
        return [
            {'value': 'exd', 'label': 'Взрывозащита'},
            {'value': 'ip', 'label': 'Степень защиты IP'},
            {'value': 'temp_min', 'label': 'Мин. температура'},
            {'value': 'temp_max', 'label': 'Макс. температура'},
        ]


class DerivationValueOptionsView(APIView):
    """GET /api/configurator/derivation-value-options/?source_type=&source_field=&target_type=&target_param=

    Типизированные варианты значений для map-редактора DerivationRule:
    - source_options — варианты значения поля-источника (source_product_field);
    - target_options — варианты значения параметра цели (target_param).

    Каждый вариант — {value, label}; value — строковое представление (JSON-ключ
    словаря map), label — человекочитаемое имя из справочника.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        source_type_id = request.query_params.get('source_type')
        source_field = request.query_params.get('source_field')
        target_type_id = request.query_params.get('target_type')
        target_param = request.query_params.get('target_param')
        condition_field = request.query_params.get('condition_field')

        payload = {'source_options': [], 'target_options': [], 'condition_options': []}
        if source_type_id and source_field:
            payload['source_options'] = self._source_options(source_type_id, source_field)
        if target_type_id and target_param:
            payload['target_options'] = self._target_options(target_type_id, target_param)
        if source_type_id and condition_field:
            payload['condition_options'] = self._condition_options(source_type_id, condition_field)
        return Response(payload)

    def _condition_options(self, source_type_id, condition_field):
        ns, _, field = condition_field.partition('.')
        if ns == 'global':
            if field == 'exd':
                return self._exd_options()
            if field == 'ip':
                return self._ip_options()
            return []
        if ns == 'product':
            return self._source_options(source_type_id, field)
        return []

    def _exd_options(self):
        from params.exd_models import ExdOption
        qs = ExdOption.objects.filter(is_active=True)
        if hasattr(ExdOption, 'sorting_order'):
            qs = qs.order_by('sorting_order', 'name')
        return [self._opt(o) for o in qs]

    def _ip_options(self):
        from params.models import IpOption
        qs = IpOption.objects.filter(is_active=True)
        if hasattr(IpOption, 'sorting_order'):
            qs = qs.order_by('sorting_order', 'name')
        return [self._opt(o) for o in qs]

    def _source_options(self, source_type_id, source_field):
        et = EquipmentType.objects.filter(id=source_type_id, is_active=True).first()
        if not et:
            return []
        # Спец-поля резьбы (свойства модели, не FilterDefinition)
        for extra in _EXTRA_PRODUCT_FIELDS.get(et.code, []):
            if extra['value'] == source_field:
                return self._thread_options()
        from configurator.services.registry import get_product_model_class
        try:
            model_class = get_product_model_class(et)
        except KeyError:
            return []
        for fd in get_filter_definitions_for_model(model_class):
            if getattr(fd, 'model_field', None) == source_field:
                return self._normalize(fd.get_options(model_class))
        return []

    def _target_options(self, target_type_id, target_param):
        et = EquipmentType.objects.filter(id=target_type_id, is_active=True).first()
        if not et:
            return []
        from configurator.services.registry import get_product_model_class
        try:
            model_class = get_product_model_class(et)
        except KeyError:
            return []
        for fd in get_filter_definitions_for_model(model_class):
            if getattr(fd, 'param_name', None) == target_param:
                return self._normalize(fd.get_options(model_class))
        return []

    def _thread_options(self):
        from params.models import ThreadSize
        qs = ThreadSize.objects.all()
        if hasattr(ThreadSize, 'is_active'):
            qs = qs.filter(is_active=True)
        if hasattr(ThreadSize, 'sorting_order'):
            qs = qs.order_by('sorting_order', 'name')
        return [self._opt(o) for o in qs]

    @staticmethod
    def _normalize(options):
        out = []
        for o in options or []:
            val = o.get('id') if isinstance(o, dict) else getattr(o, 'id', None)
            name = o.get('name') if isinstance(o, dict) else (getattr(o, 'name', None) or getattr(o, 'code', None))
            if val is None:
                continue
            out.append({'value': str(val), 'label': name or str(val)})
        return out

    @staticmethod
    def _opt(o):
        # Для ExdOption «общепром» (id=1) name/code пустые, а осмысленное
        # название лежит в exd_full_code → используем str(o) как фолбэк.
        name = getattr(o, 'name', None) or getattr(o, 'code', None) or str(o) or str(o.id)
        return {'value': str(o.id), 'label': name}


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

    # Момент: без запаса × коэффициент = с запасом (как /selector/pa)
    fields.append({
        'param_name': 'torque_without_safety',
        'model_field': 'torque_without_safety',
        'label': 'Момент без запаса, Нм',
        'filter_type': 'gte',
        'parameter_rule_code': None,
        'options': [],
    })
    fields.append({
        'param_name': 'safety_factor',
        'model_field': 'safety_factor',
        'label': 'Коэффициент запаса',
        'filter_type': 'gte',
        'parameter_rule_code': None,
        'options': [],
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

    # Материал корпуса
    fields.append({
        'param_name': 'body_material_id',
        'model_field': 'body_material_id',
        'label': 'Материал корпуса',
        'filter_type': 'choice',
        'parameter_rule_code': None,
        'options': options.get('body_material_options', []),
    })

    # Материал штока
    fields.append({
        'param_name': 'shaft_material_id',
        'model_field': 'shaft_material_id',
        'label': 'Материал штока',
        'filter_type': 'choice',
        'parameter_rule_code': None,
        'options': options.get('shaft_material_options', []),
    })
    fields.append({
        'param_name': 'shaft_material_specified_id',
        'model_field': 'shaft_material_specified_id',
        'label': 'Материал штока (уточн.)',
        'filter_type': 'choice',
        'parameter_rule_code': None,
        'options': options.get('shaft_material_specified_options', []),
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
