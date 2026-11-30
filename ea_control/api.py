# ea_control/api.py
"""
API ea_control: CRUD моделей для фронт-админки + пакет конфигуратора БУ.

Эндпоинты (под префиксом /api/ea-control/):

- CRUD (DRF-роутер, IsAdminUser): control-units, sections, slots,
  slot-options, matrix-entries, slot-rules, control-signal-forms,
  feedback-signal-forms, control-signals, feedback-signals,
  comm-protocols, feedback-devices, heater-supplies, location-options,
  capabilities, local-control-types, display-types, signal-power-sources,
  signal-powers, control-logics;
- GET units/ — список типов БУ (id/code/name/kind/brand);
- GET meta/ — справочники для селекторов (серии, напряжения, бренды, БУ,
  режимы выбора, род значения);
- GET product-types/?model_line=&power_supply= — доступные типы изделия
  для серии (резолвер слота-селектора типа, slot_kind=subtype);
- GET package/?unit=&model_line=&power_supply=&mode=&locale= — пакет
  конфигуратора (slots.md §5).

Пакет — серверный источник истины: доступность, дефолты и правила
резолвятся на бэке (ea_control.services).
"""
from django.shortcuts import get_object_or_404
from django.http import HttpResponse
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from ea_control.models import (CuCapability, CuCommProtocol, CuControlLogic,
                               CuControlSignal, CuControlSignalForm,
                               CuDisplayType, CuFeedbackDevice,
                               CuFeedbackSignal, CuFeedbackSignalForm,
                               CuHeaterSupply, CuLocalControlType,
                               CuLocationOption, CuMatrixEntry, CuSignalPower,
                               CuSignalPowerSource, CuSlot, CuSlotOption,
                               CuSlotRule, CuUnitPowerSource, ControlUnit,
                               ControlUnitKind, CuSectionNode, CuSlotSource,
                               SLOT_SOURCE_PAYLOAD, ControlUnitBinding)
from core.models import ConfigSlotKind
from ea_control.services.cu_matrix import resolve_product_types
from ea_control.services.cu_package import build_package
from ea_control.services.cu_report import build_description
from ea_control.services.cu_unit_matrix import (MatrixValidationError,
                                                 apply_unit_matrix_changes,
                                                 apply_unit_rule_changes,
                                                 apply_option_conditions,
                                                 apply_unit_code_changes,
                                                 build_unit_matrix,
                                                 build_unit_codes)


class _LargePagination(PageNumberPagination):
    """Админ-таблицы: без жёсткого лимита страницы по умолчанию."""
    page_size = 1000


def _clean_via_model(instance, model_cls, attrs, extra_fields=()):
    """Прогнать model.clean() для API-пути (DRF full_clean не вызывает).

    Недостающие для проверки поля подставляются из редактируемого
    экземпляра; M2M исключаются (их clean проверяет только при pk).
    """
    from django.core.exceptions import ValidationError as DjValidationError
    m2m = {f.name for f in model_cls._meta.many_to_many}
    probe_kwargs = {k: v for k, v in attrs.items() if k not in m2m}
    if instance is not None:
        for f in extra_fields:
            if f not in probe_kwargs:
                val = getattr(instance, f)
                if val is not None:
                    probe_kwargs[f] = val
    probe = model_cls(**probe_kwargs)
    # probe с pk редактируемого экземпляра: проверки уникальности с
    # ``exclude(pk=self.pk)`` не должны считать сам экземпляр дублем
    # (иначе любое сохранение сущности с непустой кодировкой падало бы
    # с ложной «должна быть уникальной»).
    if instance is not None and instance.pk:
        probe.pk = instance.pk
    try:
        probe.clean()
    except DjValidationError as exc:
        raise serializers.ValidationError(
            exc.message_dict if hasattr(exc, 'message_dict')
            else {'non_field_errors': exc.messages})


def _serializer(model_cls):
    """ModelSerializer «все поля» для модели (фронт-админка)."""
    class S(serializers.ModelSerializer):
        class Meta:
            model = model_cls
            fields = '__all__'
            # i18n синхронизируется миксином из name/description (только ru);
            # полный PUT без этих полей не должен сбрасывать переводы en/cn.
            read_only_fields = ('name_i18n', 'description_i18n', 'key')
    S.__name__ = f'{model_cls.__name__}Serializer'
    return S


def _viewset(model_cls, serializer_cls):
    """ModelViewSet с IsAdminUser и крупной страницей."""
    class V(viewsets.ModelViewSet):
        queryset = model_cls.objects.all()
        serializer_class = serializer_cls
        permission_classes = [IsAdminUser]
        pagination_class = _LargePagination
    V.__name__ = f'{model_cls.__name__}ViewSet'
    return V


def _guarded_delete_viewset(model_cls, serializer_cls, usage_specs):
    """ModelViewSet, у которого DELETE не блокируется защитой FK.

    ``usage_specs`` — список (label, count_qs_fn, cascade_fn):
    count_qs_fn(obj) → QuerySet зависимых строк (для отчёта), cascade_fn(obj)
    удаляет их при подтверждении (?cascade=1); None — зависимость удаляется
    сама (FK с on_delete=CASCADE).

    Без ?cascade=1 при наличии зависимостей возвращается 409 с перечнем
    ``usage`` — фронт спрашивает «данные используются в …, удалить?» и
    повторяет DELETE с ?cascade=1.
    """
    base = _viewset(model_cls, serializer_cls)

    class V(base):
        def destroy(self, request, *args, **kwargs):
            obj = self.get_object()
            force = request.query_params.get('cascade') in ('1', 'true', 'yes')
            usage = []
            for label, count_qs, _cascade_fn in usage_specs:
                count = count_qs(obj).count()
                if count:
                    usage.append({'label': str(label), 'count': count})
            if usage and not force:
                return Response(
                    {'detail': _('Объект используется. '
                                 'Удалить вместе с зависимыми данными?'),
                     'usage': usage,
                     'cascade_url': request.path + '?cascade=1'},
                    status=status.HTTP_409_CONFLICT)
            if force:
                for _label, _count_qs, cascade_fn in usage_specs:
                    if cascade_fn:
                        cascade_fn(obj)
            self.perform_destroy(obj)
            return Response(status=status.HTTP_204_NO_CONTENT)

    V.__name__ = f'{model_cls.__name__}ViewSet'
    return V


def _slot_usage_specs():
    """Слот: блокируют строки матрицы (PROTECT); опции и правила каскадят сами."""
    def matrix(o):
        return CuMatrixEntry.objects.filter(slot=o)

    return [
        (_('строки матрицы'), matrix, lambda o: matrix(o).delete()),
        (_('опции слота'), lambda o: CuSlotOption.objects.filter(slot=o), None),
        (_('правила'),
         lambda o: CuSlotRule.objects.filter(Q(when_slot=o) | Q(target_slot=o)),
         None),
    ]


def _option_usage_specs():
    """Опция: строки матрицы со ссылкой на неё (SET_NULL) — при подтверждении
    удаляются вместе с опцией (без опции строки бесполезны)."""
    def matrix(o):
        return CuMatrixEntry.objects.filter(option=o)

    return [
        (_('строки матрицы'), matrix, lambda o: matrix(o).delete()),
    ]


def _node_usage_specs():
    """Узел: слоты всей ветки (SET_NULL) — при подтверждении удаляются вместе
    со своими строками матрицы; вложенные узлы каскадят сами (CASCADE)."""

    def _subtree_ids(root_id):
        ids = [root_id]
        frontier = [root_id]
        while frontier:
            children = list(
                CuSectionNode.objects.filter(parent_id__in=frontier)
                .values_list('id', flat=True))
            ids.extend(children)
            frontier = children
        return ids

    def slots(o):
        return CuSlot.objects.filter(section_id__in=_subtree_ids(o.id))

    def cascade(o):
        for slot in slots(o):
            CuMatrixEntry.objects.filter(slot=slot).delete()
            slot.delete()

    return [
        (_('слоты'), slots, cascade),
        (_('вложенные узлы'),
         lambda o: CuSectionNode.objects.filter(parent=o), None),
    ]


def _delete_options_with_matrix(options_qs):
    """Удалить опции слотов вместе со строками матрицы, ссылающимися на них."""
    ids = list(options_qs.values_list('id', flat=True))
    if ids:
        CuMatrixEntry.objects.filter(option_id__in=ids).delete()
    options_qs.delete()


def _delete_signal_power_rows(pairs_qs):
    """Удалить схемы цепей вместе с опциями и строками матрицы по ним."""
    ids = list(pairs_qs.values_list('id', flat=True))
    if ids:
        opt_ids = list(CuSlotOption.objects.filter(signal_power_id__in=ids)
                       .values_list('id', flat=True))
        if opt_ids:
            CuMatrixEntry.objects.filter(option_id__in=opt_ids).delete()
        CuSlotOption.objects.filter(signal_power_id__in=ids).delete()
    pairs_qs.delete()


def _delete_signal_rows(signals_qs, field):
    """Удалить сигналы вместе с опциями и строками матрицы, ссылающимися по
    полю ``field`` ('control_signal'/'feedback_signal')."""
    ids = list(signals_qs.values_list('id', flat=True))
    if ids:
        kw = {field + '_id__in': ids}
        opt_ids = list(CuSlotOption.objects.filter(**kw)
                       .values_list('id', flat=True))
        if opt_ids:
            CuMatrixEntry.objects.filter(option_id__in=opt_ids).delete()
        CuSlotOption.objects.filter(**kw).delete()
        CuMatrixEntry.objects.filter(**kw).delete()
    signals_qs.delete()


def _ref_usage_specs(option_field=None, matrix_field=None, extra_specs=None):
    """Usage-спеки для справочников физики: опции слотов и строки матрицы,
    ссылающиеся на справочник по option_field/matrix_field (+extra_specs)."""
    specs = []
    if option_field:
        def options(o, _f=option_field):
            return CuSlotOption.objects.filter(**{_f: o})
        specs.append((_('опции слотов'), options,
                      lambda o: _delete_options_with_matrix(options(o))))
    if matrix_field:
        def rows(o, _f=matrix_field):
            return CuMatrixEntry.objects.filter(**{_f: o})
        specs.append((_('строки матрицы'), rows, lambda o: rows(o).delete()))
    if extra_specs:
        specs.extend(extra_specs)
    return specs


def _ctl_form_extra_specs():
    def pairs(o):
        return CuSignalPower.objects.filter(input_form=o)

    def signals(o):
        return CuControlSignal.objects.filter(form=o)

    return [
        (_('схемы цепей'), pairs,
         lambda o: _delete_signal_power_rows(pairs(o))),
        (_('командные сигналы'), signals,
         lambda o: _delete_signal_rows(signals(o), 'control_signal')),
    ]


def _fb_form_extra_specs():
    def signals(o):
        return CuFeedbackSignal.objects.filter(form=o)

    return [
        (_('сигналы ОС'), signals,
         lambda o: _delete_signal_rows(signals(o), 'feedback_signal')),
    ]


def _sp_source_usage_specs():
    def pairs(o):
        return CuSignalPower.objects.filter(source=o)

    return [
        (_('схемы цепей'), pairs,
         lambda o: _delete_signal_power_rows(pairs(o))),
    ]


def _slot_serializer():
    """CuSlot + model.clean() (object обязан объявить источник и т.п.)."""
    class S(serializers.ModelSerializer):
        class Meta:
            model = CuSlot
            fields = '__all__'
            read_only_fields = ('name_i18n', 'description_i18n', 'key')

        def validate(self, attrs):
            _clean_via_model(self.instance, CuSlot, attrs,
                             ('code', 'name', 'slot_kind', 'source',
                              'encoding'))
            return attrs

    S.__name__ = 'CuSlotSerializer'
    return S


def _section_serializer():
    """CuSectionNode + model.clean() (код/кодировка без разделителей и т.п.)."""
    class S(serializers.ModelSerializer):
        class Meta:
            model = CuSectionNode
            fields = '__all__'
            read_only_fields = ('name_i18n', 'description_i18n', 'key')

        def validate(self, attrs):
            _clean_via_model(self.instance, CuSectionNode, attrs,
                             ('code', 'name', 'encoding'))
            return attrs

    S.__name__ = 'CuSectionNodeSerializer'
    return S


def _slot_option_serializer():
    """CuSlotOption + валидация «display-опция без видов отображения».

    model.clean() для M2M не надёжен (см. cu_config.py) — проверяем здесь,
    чтобы API-путь фронта не мог сохранить пустую display-опцию.
    """
    class S(serializers.ModelSerializer):
        class Meta:
            model = CuSlotOption
            fields = '__all__'
            read_only_fields = ('name_i18n', 'description_i18n', 'key')

        def validate(self, attrs):
            # object-слот: kind опции определяется источником слота
            slot = attrs.get('slot', getattr(self.instance, 'slot', None))
            src = getattr(slot, 'source', '') if slot is not None else ''
            if src:
                expected_kind, _field = SLOT_SOURCE_PAYLOAD.get(src, (None, None))
                kind = attrs.get('kind', getattr(self.instance, 'kind', None))
                if not kind and expected_kind:
                    attrs['kind'] = expected_kind
                elif kind and expected_kind and kind != expected_kind \
                        and kind != 'none':
                    raise serializers.ValidationError(
                        {'kind': _('Слот «%(slot)s» (источник %(src)s): у опции '
                                   'должен быть kind=%(kind)s (или none).')
                         % {'slot': slot.code, 'src': src,
                            'kind': expected_kind}})
            kind = attrs.get('kind', getattr(self.instance, 'kind', None))
            if kind == 'display':
                if 'display_types' in attrs:
                    types = attrs.get('display_types') or []
                elif self.instance and self.instance.pk:
                    types = list(self.instance.display_types.all())
                else:
                    types = []
                if not types:
                    raise serializers.ValidationError(
                        {'display_types': _('Для опции отображения нужен '
                                            'хотя бы один вид отображения.')})
            # источник: правила model.clean() должны действовать и через API
            _clean_via_model(self.instance, CuSlotOption, attrs,
                             _OPT_CLEAN_FIELDS)
            return attrs

    S.__name__ = 'CuSlotOptionSerializer'
    return S


_OPT_CLEAN_FIELDS = (
    'code', 'name', 'slot', 'kind', 'control_signal', 'feedback_signal',
    'protocol', 'heater_supply', 'signal_power', 'control_logic',
    'control_unit', 'control_unit_kind', 'device', 'local_control_type',
    'unit_power_source', 'cable_gland_set', 'location_option',
    'access_device_option', 'encoding',
)

_MATRIX_CLEAN_FIELDS = (
    'slot', 'option', 'brand', 'model_line', 'body', 'model_line_item',
    'control_unit', 'power_supply', 'mode', 'when_slot', 'when_operator',
    'control_signal', 'feedback_signal', 'device', 'heater_supply',
    'availability', 'is_default', 'bundle', 'encoding', 'ext_encoding',
    'name', 'description', 'sorting_order', 'is_active',
)


def _matrix_entry_serializer():
    """CuMatrixEntry + model.clean() + валидация when_options (M2M).

    ``when_options`` — M2M, model.clean() его не видит — проверяем здесь,
    чтобы API-путь не мог сохранить битое условие условной строки.
    """
    class S(serializers.ModelSerializer):
        class Meta:
            model = CuMatrixEntry
            fields = '__all__'
            read_only_fields = ('name_i18n', 'description_i18n', 'key')

        def validate(self, attrs):
            _clean_via_model(self.instance, CuMatrixEntry, attrs,
                             _MATRIX_CLEAN_FIELDS)
            when_slot = attrs.get('when_slot',
                                  getattr(self.instance, 'when_slot', None))
            when_op = attrs.get('when_operator',
                                getattr(self.instance, 'when_operator', '') or '')
            when_options = attrs.get('when_options')
            if when_options is None and self.instance and self.instance.pk:
                when_options = list(self.instance.when_options.all())
            when_options = list(when_options or [])
            ws_id = when_slot.pk if hasattr(when_slot, 'pk') else when_slot
            if not when_slot:
                if when_options:
                    raise serializers.ValidationError(
                        {'when_options': _('Безусловная строка не должна иметь '
                                           'опций условия.')})
            else:
                if when_options:
                    opt_ids = {o.pk if hasattr(o, 'pk') else o
                               for o in when_options}
                    wrong = (CuSlotOption.objects.filter(pk__in=opt_ids)
                             .exclude(slot_id=ws_id))
                    if wrong.exists():
                        raise serializers.ValidationError(
                            {'when_options': _('Опции условия должны '
                                               'принадлежать слоту-условию.')})
                if when_op in ('in', 'not_in') and not when_options:
                    raise serializers.ValidationError(
                        {'when_options': _('in/not_in требуют хотя бы одну '
                                           'опцию.')})
                if when_op == 'is_set' and when_options:
                    raise serializers.ValidationError(
                        {'when_options': _('is_set не использует набор опций.')})
            return attrs

    S.__name__ = 'CuMatrixEntrySerializer'
    return S


def _control_unit_serializer():
    """ControlUnit: ``key`` — неизменяемый стабильный ключ (read-only).

    Заполняется в ``ControlUnit.save()`` из ``code`` при создании и больше
    не меняется; фронт не должен его писать.
    """
    class S(serializers.ModelSerializer):
        class Meta:
            model = ControlUnit
            fields = '__all__'
            read_only_fields = ('name_i18n', 'description_i18n', 'key')
    S.__name__ = 'ControlUnitSerializer'
    return S


def _binding_serializer():
    """ControlUnitBinding + проверка «модель принадлежит серии»."""
    class S(serializers.ModelSerializer):
        class Meta:
            model = ControlUnitBinding
            fields = '__all__'

        def validate(self, attrs):
            item = attrs.get('model_line_item',
                             getattr(self.instance, 'model_line_item', None))
            if item is not None and item.model_line_id is None:
                raise serializers.ValidationError(
                    {'model_line_item': _('Модель не привязана к серии.')})
            return attrs

    S.__name__ = 'ControlUnitBindingSerializer'
    return S


# ── CRUD-вьюсеты (регистрируются в urls.py роутером) ────────────────────────


class ControlUnitViewSet(viewsets.ModelViewSet):
    """Типы БУ + копирование (с матрицей/правилами) и удаление с очисткой."""
    queryset = ControlUnit.objects.all().order_by('brand', 'sorting_order', 'code')
    serializer_class = _control_unit_serializer()
    permission_classes = [IsAdminUser]
    pagination_class = _LargePagination

    @action(detail=True, methods=['post'])
    def copy(self, request, pk=None):
        """Копия БУ: скаляры + M2M + опция слота-селектора типа (subtype) +
        профильные строки матрицы + правила, завязанные на код опции.
        Привязки копируются по подтверждению пользователя
        (body/query ``copy_bindings``)."""
        unit = get_object_or_404(ControlUnit, pk=pk)
        data = request.data if isinstance(request.data, dict) else {}

        def _flag(v):
            return v in (True, 1, '1', 'true', 'yes', 'on')

        copy_bindings = (_flag(data.get('copy_bindings'))
                         or _flag(request.query_params.get('copy_bindings')))
        base = unit.code
        n = 1
        code = f'{base}-cp{n}'
        while ControlUnit.objects.filter(brand=unit.brand, code=code).exists():
            n += 1
            code = f'{base}-cp{n}'
        new = ControlUnit.objects.create(
            brand=unit.brand, code=code, name=unit.name,
            kind=unit.kind,
            name_template=unit.name_template,
            name_template_i18n=unit.name_template_i18n,
            description=unit.description,
            sorting_order=(unit.sorting_order or 0) + 1, is_active=unit.is_active)
        # имя «(копия)» без перегенерации шаблоном (TemplateMixin.save)
        new.name = f'{unit.name} (копия)'
        new.description = unit.description
        new.save(skip_auto_generate=True)
        new.accepts.set(unit.accepts.all())
        new.emits.set(unit.emits.all())
        new.protocols.set(unit.protocols.all())
        new.capabilities.set(unit.capabilities.all())

        # опция слота-селектора типа для копии (коды опций глобально уникальны)
        old_opt = CuSlotOption.objects.filter(
            slot__slot_kind=ConfigSlotKind.SUBTYPE, control_unit=unit).first()
        new_opt = None
        if old_opt:
            m = 1
            opt_code = f'{old_opt.code}_CP{m}'
            while CuSlotOption.objects.filter(code=opt_code).exists():
                m += 1
                opt_code = f'{old_opt.code}_CP{m}'
            new_opt = CuSlotOption.objects.create(
                code=opt_code, slot=old_opt.slot, kind='product_type',
                control_unit=new, encoding=old_opt.encoding,
                ext_encoding=old_opt.ext_encoding,
                sorting_order=old_opt.sorting_order, is_active=old_opt.is_active)

        # профильные строки матрицы (control_unit → копия) + конфликты
        old_rows = list(CuMatrixEntry.objects.filter(control_unit=unit))
        id_map = {}
        for r in old_rows:
            nr = CuMatrixEntry.objects.create(
                slot=r.slot, option=r.option, brand=r.brand,
                model_line=r.model_line, body=r.body,
                model_line_item=r.model_line_item, control_unit=new,
                power_supply=r.power_supply,
                mode=r.mode,
                control_signal=r.control_signal, feedback_signal=r.feedback_signal,
                device=r.device,
                heater_supply=r.heater_supply, availability=r.availability,
                is_default=r.is_default, bundle=r.bundle,
                encoding=r.encoding, ext_encoding=r.ext_encoding,
                name=r.name, description=r.description,
                sorting_order=r.sorting_order)
            id_map[r.id] = nr
        for r in old_rows:
            for c in r.conflicts.all():
                if c.id in id_map:
                    id_map[r.id].conflicts.add(id_map[c.id])

        # правила, завязанные на код опции выбора БУ (в т.ч. списки — 'in')
        def _remap(value):
            if value == old_opt.code:
                return (new_opt.code if new_opt else None), True
            if isinstance(value, list) and old_opt.code in value:
                out = [(new_opt.code if x == old_opt.code else x)
                       for x in value]
                if new_opt is None:
                    out = [x for x in out if x is not None]
                return out, True
            return value, False

        if old_opt:
            for rule in CuSlotRule.objects.filter(
                    when_slot__slot_kind=ConfigSlotKind.SUBTYPE):
                wv, c1 = _remap(rule.when_value)
                av, c2 = _remap(rule.action_value)
                if c1 or c2:
                    CuSlotRule.objects.create(
                        when_slot=rule.when_slot, target_slot=rule.target_slot,
                        when_operator=rule.when_operator, when_value=wv,
                        action=rule.action, action_value=av,
                        priority=rule.priority, is_active=rule.is_active,
                        description=rule.description)

        if copy_bindings:
            for b in unit.bindings.all():
                ControlUnitBinding.objects.update_or_create(
                    control_unit=new, model_line_item=b.model_line_item,
                    defaults={'is_active': b.is_active,
                              'sorting_order': b.sorting_order})
        return Response({'id': new.id, 'code': new.code}, status=201)

    @action(detail=True, methods=['delete'], url_path='delete-unit')
    def delete_unit(self, request, pk=None):
        """Удаление БУ: опция слота-селектора типа (PROTECT) снимается,
        связанные правила чистятся, профильные строки матрицы — каскадом."""
        unit = get_object_or_404(ControlUnit, pk=pk)
        opts = list(CuSlotOption.objects.filter(
            slot__slot_kind=ConfigSlotKind.SUBTYPE, control_unit=unit))
        for o in opts:
            # exact-правила
            CuSlotRule.objects.filter(
                Q(when_slot__slot_kind=ConfigSlotKind.SUBTYPE, when_value=o.code)
                | Q(action_value=o.code)).delete()
            # правила со списками (оператор in/not_in): убрать код из списка
            for rule in CuSlotRule.objects.filter(
                    when_slot__slot_kind=ConfigSlotKind.SUBTYPE):
                wv, av = rule.when_value, rule.action_value
                changed = False
                if isinstance(wv, list) and o.code in wv:
                    wv = [x for x in wv if x != o.code]
                    changed = True
                if isinstance(av, list) and o.code in av:
                    av = [x for x in av if x != o.code]
                    changed = True
                if changed:
                    rule.when_value = wv
                    rule.action_value = av
                    rule.save(update_fields=['when_value', 'action_value'])
            o.delete()
        unit.delete()
        return Response(status=204)
ControlUnitBindingViewSet = _viewset(ControlUnitBinding, _binding_serializer())
CuSectionNodeViewSet = _guarded_delete_viewset(
    CuSectionNode, _section_serializer(), _node_usage_specs())
CuSlotViewSet = _guarded_delete_viewset(
    CuSlot, _slot_serializer(), _slot_usage_specs())
CuSlotOptionViewSet = _guarded_delete_viewset(
    CuSlotOption, _slot_option_serializer(), _option_usage_specs())
CuMatrixEntryViewSet = _viewset(CuMatrixEntry, _matrix_entry_serializer())
CuSlotRuleViewSet = _viewset(CuSlotRule, _serializer(CuSlotRule))
CuControlSignalFormViewSet = _guarded_delete_viewset(
    CuControlSignalForm, _serializer(CuControlSignalForm),
    _ref_usage_specs(extra_specs=_ctl_form_extra_specs()))
CuFeedbackSignalFormViewSet = _guarded_delete_viewset(
    CuFeedbackSignalForm, _serializer(CuFeedbackSignalForm),
    _ref_usage_specs(extra_specs=_fb_form_extra_specs()))
CuControlSignalViewSet = _guarded_delete_viewset(
    CuControlSignal, _serializer(CuControlSignal),
    _ref_usage_specs('control_signal', 'control_signal'))
CuFeedbackSignalViewSet = _guarded_delete_viewset(
    CuFeedbackSignal, _serializer(CuFeedbackSignal),
    _ref_usage_specs('feedback_signal', 'feedback_signal'))
CuCommProtocolViewSet = _guarded_delete_viewset(
    CuCommProtocol, _serializer(CuCommProtocol),
    _ref_usage_specs('protocol'))
CuFeedbackDeviceViewSet = _guarded_delete_viewset(
    CuFeedbackDevice, _serializer(CuFeedbackDevice),
    _ref_usage_specs('device', 'device'))
CuHeaterSupplyViewSet = _viewset(CuHeaterSupply, _serializer(CuHeaterSupply))
CuLocationOptionViewSet = _viewset(CuLocationOption, _serializer(CuLocationOption))
CuCapabilityViewSet = _viewset(CuCapability, _serializer(CuCapability))
CuLocalControlTypeViewSet = _viewset(CuLocalControlType,
                                     _serializer(CuLocalControlType))
CuDisplayTypeViewSet = _viewset(CuDisplayType, _serializer(CuDisplayType))
CuUnitPowerSourceViewSet = _viewset(CuUnitPowerSource,
                                    _serializer(CuUnitPowerSource))
CuSignalPowerSourceViewSet = _guarded_delete_viewset(
    CuSignalPowerSource, _serializer(CuSignalPowerSource),
    _sp_source_usage_specs())
CuSignalPowerViewSet = _guarded_delete_viewset(
    CuSignalPower, _serializer(CuSignalPower),
    _ref_usage_specs('signal_power'))
CuControlLogicViewSet = _viewset(CuControlLogic, _serializer(CuControlLogic))

# Общие справочники ЭП, используемые и БУ (kind/technology устройств ОС).
from electric_actuators.models import (EaFeedbackDeviceKind,  # noqa: E402
                                       EaFeedbackTechnology,
                                       EaAccessDeviceOption,
                                       EaSignalFormCategory,
                                       EaControlSignalRole,
                                       EaFeedbackSignalRole,
                                       EaContactNormal,
                                       EaProtocolTransport)
from ea_control.models.cu_power import CuPolarity  # noqa: E402
EaFeedbackDeviceKindViewSet = _viewset(
    EaFeedbackDeviceKind, _serializer(EaFeedbackDeviceKind))
EaFeedbackTechnologyViewSet = _viewset(
    EaFeedbackTechnology, _serializer(EaFeedbackTechnology))
EaAccessDeviceOptionViewSet = _viewset(
    EaAccessDeviceOption, _serializer(EaAccessDeviceOption))
ControlUnitKindViewSet = _viewset(ControlUnitKind, _serializer(ControlUnitKind))
EaSignalFormCategoryViewSet = _viewset(
    EaSignalFormCategory, _serializer(EaSignalFormCategory))
EaControlSignalRoleViewSet = _viewset(
    EaControlSignalRole, _serializer(EaControlSignalRole))
EaFeedbackSignalRoleViewSet = _viewset(
    EaFeedbackSignalRole, _serializer(EaFeedbackSignalRole))
EaContactNormalViewSet = _viewset(
    EaContactNormal, _serializer(EaContactNormal))
EaProtocolTransportViewSet = _viewset(
    EaProtocolTransport, _serializer(EaProtocolTransport))
CuPolarityViewSet = _viewset(CuPolarity, _serializer(CuPolarity))


# ── Особые эндпоинты ────────────────────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAdminUser])
def units_view(request):
    """Список типов БУ (для селекторов админки и конфигуратора)."""
    units = []
    for u in ControlUnit.objects.select_related('brand', 'kind').order_by(
            'brand__name', 'sorting_order', 'code'):
        units.append({
            'id': u.id,
            'code': u.code,
            'key': u.key,
            'name': u.name,
            'kind': u.kind_id,
            'kind_name': u.kind.name if u.kind_id else '',
            'brand_name': u.brand.name if u.brand_id else '',
            'description': u.description or '',
            'name_template': u.name_template or '',
            'article_code_template': u.article_code_template or '',
            'ext_article_code_template': u.ext_article_code_template or '',
        })
    return Response(units)


@api_view(['GET', 'PUT'])
@permission_classes([IsAdminUser])
def code_settings_view(request):
    """Настройки кодировок БУ (синглтон): GET — чтение, PUT — сохранение."""
    from ea_control.models import CuCodeSettings
    settings = CuCodeSettings.get()
    if request.method == 'GET':
        return Response({'system_code_template': settings.system_code_template or ''})
    template = request.data.get('system_code_template')
    settings.system_code_template = template or None
    settings.save()
    return Response({'ok': True,
                     'system_code_template': settings.system_code_template or ''})


@api_view(['GET'])
@permission_classes([IsAdminUser])
def meta_view(request):
    """Справочники для селекторов конфигуратора и админки."""
    from electric_actuators.models import (CableGlandHolesSet,
                                           ElectricActuatorBody,
                                           ElectricActuatorModelLine,
                                           ElectricActuatorModelLineItem)
    from params.models import PowerSupplies, ThreadSize
    from producers.models import Brands

    model_lines = [{'id': m.id, 'code': m.code, 'name': m.name}
                   for m in ElectricActuatorModelLine.objects.order_by('code')]
    power_supplies = [{'id': p.id, 'code': p.code, 'name': p.name}
                      for p in PowerSupplies.objects.order_by('sorting_order', 'name')]
    brands = [{'id': b.id, 'name': b.name, 'code': getattr(b, 'code', '')}
              for b in Brands.objects.order_by('name')]
    bodies = [{'id': b.id, 'code': getattr(b, 'code', ''), 'name': str(b)}
              for b in ElectricActuatorBody.objects.order_by('id')]
    model_line_items = [{'id': i.id, 'code': getattr(i, 'code', ''), 'name': str(i)}
                        for i in ElectricActuatorModelLineItem.objects.order_by('id')[:500]]
    thread_sizes = [{'id': t.id, 'code': t.code or '', 'name': t.name or str(t.id)}
                    for t in ThreadSize.objects.filter(is_active=True)
                    .order_by('sorting_order', 'name')]
    cg_hole_sets = [{'id': s.id, 'name': s.text_description or s.name or str(s.id)}
                    for s in CableGlandHolesSet.objects.order_by('name')]
    # словари режима выбора/рода значения — единый источник для фронта
    from ea_control.models import CuSlot, SLOT_SOURCE_PAYLOAD
    selection_modes = [{'value': v, 'label': str(l)}
                       for v, l in CuSlot._meta.get_field('selection_mode').choices]
    slot_kinds = [{'value': v, 'label': str(l)}
                  for v, l in CuSlot._meta.get_field('slot_kind').choices]
    _source_dicts = {
        'control_signal': 'controlSignals',
        'feedback_signal': 'feedbackSignals',
        'protocol': 'protocols',
        'heater_supply': 'heaterSupplies',
        'signal_power': 'signalPowers',
        'control_logic': 'controlLogics',
        'control_unit_kind': 'controlUnitKinds',
        'device': 'devices',
        'local_control': 'localControlTypes',
        'display': 'displayTypes',
        'unit_power': 'unitPowerSources',
        'cable_gland': 'cgHoleSets',
        'location': 'locationOptions',
        'access_device': 'accessDevices',
    }
    slot_sources = []
    for value, label in CuSlot._meta.get_field('source').choices:
        kind, field = SLOT_SOURCE_PAYLOAD.get(value, (None, None))
        slot_sources.append({
            'value': value, 'label': str(label), 'kind': kind,
            'field': field, 'dict': _source_dicts.get(value, ''),
            'multiple': field == 'display_types',
        })
    return Response({
        'model_lines': model_lines,
        'power_supplies': power_supplies,
        'brands': brands,
        'bodies': bodies,
        'model_line_items': model_line_items,
        'thread_sizes': thread_sizes,
        'cg_hole_sets': cg_hole_sets,
        'selection_modes': selection_modes,
        'slot_kinds': slot_kinds,
        'slot_sources': slot_sources,
    })


@api_view(['GET'])
@permission_classes([IsAdminUser])
def product_types_view(request):
    """Доступные типы изделия для серии/напряжения (слот-селектор типа)."""
    from electric_actuators.models import ElectricActuatorModelLine
    from params.models import PowerSupplies

    try:
        model_line = ElectricActuatorModelLine.objects.get(
            pk=request.query_params['model_line'])
    except (KeyError, ElectricActuatorModelLine.DoesNotExist):
        return Response({'error': 'model_line обязателен'}, status=400)
    power_supply = None
    ps_id = request.query_params.get('power_supply')
    if ps_id:
        try:
            power_supply = PowerSupplies.objects.get(pk=ps_id)
        except PowerSupplies.DoesNotExist:
            return Response({'error': 'power_supply не найден'}, status=400)
    locale = request.query_params.get('locale', 'ru')
    return Response(resolve_product_types(model_line, power_supply=power_supply,
                                          locale=locale))


@api_view(['GET'])
@permission_classes([IsAdminUser])
def describe_view(request):
    """Описание БУ для проверки производителем: все слоты по узлам,
    каждая опция с доступностью std/opt/na."""
    try:
        unit = ControlUnit.objects.get(pk=request.query_params['unit'])
    except (KeyError, ControlUnit.DoesNotExist):
        return Response({'error': 'unit обязателен'}, status=400)
    locale = request.query_params.get('locale', 'ru')
    return Response(build_description(unit, locale=locale))


@api_view(['GET'])
@permission_classes([IsAdminUser])
def unit_matrix_view(request):
    """Редактируемая матрица профиля БУ: слоты → опции с std/opt/na."""
    try:
        unit = ControlUnit.objects.get(pk=request.query_params['unit'])
    except (KeyError, ControlUnit.DoesNotExist):
        return Response({'error': 'unit обязателен'}, status=400)
    power_supply = None
    ps_id = request.query_params.get('power_supply')
    if ps_id:
        from params.models import PowerSupplies
        try:
            power_supply = PowerSupplies.objects.get(pk=ps_id)
        except PowerSupplies.DoesNotExist:
            return Response({'error': 'power_supply не найден'}, status=400)
    locale = request.query_params.get('locale', 'ru')
    return Response(build_unit_matrix(unit, power_supply=power_supply,
                                      locale=locale))


@api_view(['PUT'])
@permission_classes([IsAdminUser])
def unit_matrix_save_view(request):
    """Перезаписать профильные строки матрицы и правила БУ."""
    data = request.data
    try:
        unit = ControlUnit.objects.get(pk=data.get('unit'))
    except (TypeError, ControlUnit.DoesNotExist):
        return Response({'error': 'unit обязателен'}, status=400)
    power_supply = None
    ps_id = data.get('power_supply')
    if ps_id:
        from params.models import PowerSupplies
        try:
            power_supply = PowerSupplies.objects.get(pk=ps_id)
        except PowerSupplies.DoesNotExist:
            return Response({'error': 'power_supply не найден'}, status=400)
    changes = data.get('changes') or []
    rule_changes = data.get('rule_changes') or []
    condition_changes = data.get('condition_changes') or []
    try:
        saved = apply_unit_matrix_changes(unit, power_supply=power_supply,
                                          changes=changes)
        saved_rules = apply_unit_rule_changes(unit, rule_changes)
        saved_conditions = apply_option_conditions(unit, condition_changes)
    except MatrixValidationError as exc:
        return Response({'error': str(exc)}, status=400)
    return Response({'ok': True, 'saved': saved, 'saved_rules': saved_rules,
                     'saved_conditions': saved_conditions})


@api_view(['GET'])
@permission_classes([IsAdminUser])
def unit_codes_view(request):
    """Артикульные кодировки опций БУ (вкладка «Кодировки» редактора БУ)."""
    try:
        unit = ControlUnit.objects.get(pk=request.query_params['unit'])
    except (KeyError, ControlUnit.DoesNotExist):
        return Response({'error': 'unit обязателен'}, status=400)
    locale = request.query_params.get('locale', 'ru')
    return Response(build_unit_codes(unit, locale=locale))


@api_view(['PUT'])
@permission_classes([IsAdminUser])
def unit_codes_save_view(request):
    """Перезаписать артикульные кодировки опций БУ (encoding/ext_encoding)."""
    data = request.data
    try:
        unit = ControlUnit.objects.get(pk=data.get('unit'))
    except (TypeError, ControlUnit.DoesNotExist):
        return Response({'error': 'unit обязателен'}, status=400)
    changes = data.get('changes') or []
    try:
        saved = apply_unit_code_changes(unit, changes)
    except MatrixValidationError as exc:
        return Response({'error': str(exc)}, status=400)
    return Response({'ok': True, 'saved': saved})


@api_view(['GET'])
@permission_classes([IsAdminUser])
def package_view(request):
    """Пакет конфигуратора БУ (slots.md §5)."""
    from electric_actuators.models import ElectricActuatorModelLine
    from params.models import PowerSupplies

    try:
        unit = ControlUnit.objects.get(pk=request.query_params['unit'])
    except (KeyError, ControlUnit.DoesNotExist):
        return Response({'error': 'unit обязателен'}, status=400)
    model_line = None
    if request.query_params.get('model_line'):
        try:
            model_line = ElectricActuatorModelLine.objects.get(
                pk=request.query_params['model_line'])
        except ElectricActuatorModelLine.DoesNotExist:
            return Response({'error': 'model_line не найден'}, status=400)
    power_supply = None
    if request.query_params.get('power_supply'):
        try:
            power_supply = PowerSupplies.objects.get(
                pk=request.query_params['power_supply'])
        except PowerSupplies.DoesNotExist:
            return Response({'error': 'power_supply не найден'}, status=400)
    snapshot = None
    raw_snapshot = request.query_params.get('snapshot')
    if raw_snapshot:
        import json as _json
        try:
            snapshot = _json.loads(raw_snapshot)
        except ValueError:
            return Response({'error': 'snapshot должен быть JSON-объектом'},
                            status=400)
        if not isinstance(snapshot, dict):
            return Response({'error': 'snapshot должен быть объектом'},
                            status=400)
    mode = request.query_params.get('mode', 'both')
    locale = request.query_params.get('locale', 'ru')
    return Response(build_package(unit, model_line=model_line,
                                  power_supply=power_supply,
                                  mode=mode, snapshot=snapshot, locale=locale))


def _unit_from_body(request):
    """ControlUnit из тела запроса {unit: id} + snapshot + locale.

    Возвращает (unit, kwargs) или (None, error_response).
    """
    data = request.data
    try:
        unit = ControlUnit.objects.get(pk=data.get('unit'))
    except (TypeError, ValueError, ControlUnit.DoesNotExist):
        return None, Response({'error': 'unit обязателен'}, status=400)
    snapshot = data.get('snapshot') or None
    if snapshot is not None and not isinstance(snapshot, dict):
        return None, Response({'error': 'snapshot должен быть объектом'},
                              status=400)
    return unit, {'snapshot': snapshot,
                  'locale': data.get('locale', 'ru')}


@api_view(['POST'])
@permission_classes([IsAdminUser])
def specification_view(request):
    """Спецификация модификации БУ: видимые узлы/слоты, значения из снимка
    (или std-дефолты профиля). Тело: {unit, snapshot?, locale?}."""
    from ea_control.services.cu_description import build_specification
    unit, err_or_kw = _unit_from_body(request)
    if unit is None:
        return err_or_kw
    return Response(build_specification(unit, **err_or_kw))


@api_view(['POST'])
@permission_classes([IsAdminUser])
def description_view(request):
    """Текстовое описание модификации БУ (локализованное).
    Тело: {unit, snapshot?, locale?}."""
    from ea_control.services.cu_description import (
        build_description as build_mod_description)
    unit, err_or_kw = _unit_from_body(request)
    if unit is None:
        return err_or_kw
    return Response({'text': build_mod_description(unit, **err_or_kw)})


@api_view(['GET'])
@permission_classes([IsAdminUser])
def export_settings_view(request):
    """Экспорт настроек БУ в Excel (xlsx) — вкладка «Редактор БУ»."""
    import re
    from ea_control.services.cu_export import build_settings_xlsx

    try:
        unit = ControlUnit.objects.get(pk=request.query_params['unit'])
    except (KeyError, ValueError, ControlUnit.DoesNotExist):
        return Response({'error': 'unit обязателен'}, status=400)
    safe_code = re.sub(r'[^A-Za-z0-9_.-]+', '_', unit.code or 'unit')
    filename = f'cu_settings_{safe_code}.xlsx'
    resp = HttpResponse(
        build_settings_xlsx(unit),
        content_type='application/vnd.openxmlformats-officedocument'
                     '.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp


@api_view(['GET'])
@permission_classes([IsAdminUser])
def unit_bindings_view(request):
    """Привязки выбранного БУ + дерево серий/моделей для селектора.

    ``bindings`` — привязанные модели (сгруппированы по сериям на фронте);
    ``series`` — все серии с моделями для выбора «вся серия / выборочные».
    """
    from electric_actuators.models import ElectricActuatorModelLine

    try:
        unit = ControlUnit.objects.get(pk=request.query_params['unit'])
    except (KeyError, ValueError, ControlUnit.DoesNotExist):
        return Response({'error': 'unit обязателен'}, status=400)

    bindings = []
    qs = (unit.bindings
          .select_related('model_line_item', 'model_line_item__model_line')
          .order_by('sorting_order', 'id'))
    for b in qs:
        item = b.model_line_item
        line = item.model_line if item.model_line_id else None
        bindings.append({
            'id': b.id,
            'model_line': line.id if line else None,
            'model_line_code': line.code if line else '',
            'model_line_name': line.name if line else '',
            'model_line_item': item.id,
            'item_code': item.code or '',
            'item_name': item.name,
            'is_active': b.is_active,
            'sorting_order': b.sorting_order,
        })

    series = []
    for line in ElectricActuatorModelLine.objects.order_by(
            'sorting_order', 'name'):
        items = [{'id': i.id, 'code': i.code or '', 'name': i.name}
                 for i in line.model_line_item_model_line.order_by(
                     'sorting_order', 'name')]
        series.append({
            'id': line.id, 'code': line.code or '', 'name': line.name,
            'items': items,
        })

    return Response({'bindings': bindings, 'series': series})


@api_view(['PUT'])
@permission_classes([IsAdminUser])
def unit_bindings_save_view(request):
    """Полная замена привязок БУ: body {unit, bindings:[{model_line_item,
    sorting_order?, is_active?}]}.

    Кнопка «вся серия» на фронте разворачивается в строки по моделям до
    вызова — здесь хранятся только явные пары (БУ, модель).
    """
    from electric_actuators.models import ElectricActuatorModelLineItem

    data = request.data
    try:
        unit = ControlUnit.objects.get(pk=data.get('unit'))
    except (TypeError, ValueError, ControlUnit.DoesNotExist):
        return Response({'error': 'unit обязателен'}, status=400)
    raw = data.get('bindings')
    if not isinstance(raw, list):
        return Response({'error': 'bindings должен быть списком'}, status=400)

    # нормализация + дедуп по model_line_item
    items = []
    seen = set()
    for idx, it in enumerate(raw):
        if not isinstance(it, dict):
            return Response({'error': 'Каждая привязка — объект'}, status=400)
        try:
            item_id = int(it.get('model_line_item'))
        except (TypeError, ValueError):
            return Response(
                {'error': 'model_line_item должен быть id'}, status=400)
        if item_id in seen:
            continue
        seen.add(item_id)
        items.append({
            'model_line_item_id': item_id,
            'sorting_order': it.get('sorting_order', idx),
            'is_active': bool(it.get('is_active', True)),
        })

    found = {m.id: m for m in ElectricActuatorModelLineItem.objects.filter(
        id__in=[i['model_line_item_id'] for i in items])}
    missing = [i['model_line_item_id'] for i in items
               if i['model_line_item_id'] not in found]
    if missing:
        return Response({'error': f'Модели не найдены: {missing}'}, status=400)
    no_line = [m.id for m in found.values() if m.model_line_id is None]
    if no_line:
        return Response({'error': f'Модели без серии: {no_line}'}, status=400)

    unit.bindings.all().delete()
    objs = [
        ControlUnitBinding(
            control_unit=unit, model_line_item=found[i['model_line_item_id']],
            is_active=i['is_active'], sorting_order=i['sorting_order'])
        for i in items
    ]
    ControlUnitBinding.objects.bulk_create(objs)
    return Response({'ok': True, 'count': len(objs)})
