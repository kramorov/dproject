# pneumatic_actuators/actuator_selector_handler.py

import logging
from typing import Dict, Any, Tuple, Optional, List

from params.models import IpOption, HandWheelInstalledOption, StemShapes, \
    PneumaticAirSupplyPressure
from params.exd_models import ExdOption
from pneumatic_actuators.models import BodyThrustTorqueTable, PneumaticActuatorVariety, \
    PneumaticActuatorConstructionVariety

logger = logging.getLogger(__name__)


def get_actuator_options(model_line_id: Optional[int] = None ,
                         model_line_item_id: Optional[int] = None ,
                         actuator_variety_id: Optional[int] = None) -> Dict[str , Any] :
    """
    Возвращает все доступные опции для привода на основе выбранных параметров

    Args:
        model_line_id: ID выбранной серии моделей
        model_line_item_id: ID выбранной модели в серии
        actuator_variety_id: ID выбранного вида привода (DA/SR)

    Returns:
        Dict: словарь со всеми опциями
    """
    result = {
        'actuator_varieties' : [] ,
        'safety_positions' : [] ,
        'temperature_options' : [] ,
        'ip_options' : [] ,
        'exd_options' : [] ,
        'coating_options' : [] ,
        'manual_override_options' : []
    }

    # 1. Виды приводов (DA/SR) - не зависят от model_line
    result['actuator_varieties'] = PneumaticActuatorVariety.get_for_select(active_only=True)

    # 2. Положения безопасности — требования (реальные опции params.SafetyPositionOption),
    # а не through-строки серии: id идёт в create-sku и должен быть ID реальной опции.
    from params.models import SafetyPositionOption
    result['safety_positions'] = [
        {'id' : o.id , 'name' : o.name , 'code' : o.code}
        for o in SafetyPositionOption.objects.filter(is_active=True).order_by('sorting_order')
    ]

    # 3. IP, Exd, ручной дублер — мастер-справочники (требования):
    # exd используется в фильтре подбора (нужны ID видов params.ExdOption),
    # а ip/manual_override — в create-sku (нужны ID реальных опций).
    option_classes = {
        'ip_options' : IpOption ,
        'exd_options' : ExdOption ,
        'manual_override_options' : HandWheelInstalledOption
    }
    for key , option_class in option_classes.items() :
        result[key] = option_class.get_for_select(active_only=True)

    # Материал корпуса и покрытие корпуса — РАЗДЕЛЬНЫЕ ключи в модели
    # (body_material FK + body_coating_option FK), поэтому и селекторы раздельные:
    #   body_material_options — уникальные материалы (MaterialGeneral);
    #   coating_options       — уникальные покрытия (BodyCoatingOption, источник истины).
    from pneumatic_actuators.models.pa_options import PneumaticBodyDesignOption
    from materials.models import MaterialGeneral
    from params.models import BodyCoatingOption

    bd_qs = PneumaticBodyDesignOption.objects.filter(is_active=True)
    if model_line_id :
        bd_qs = bd_qs.filter(model_line_id=model_line_id)

    material_ids = bd_qs.values_list('body_material_id' , flat=True).distinct()
    result['body_material_options'] = [
        {'id' : m.id , 'name' : m.name , 'code' : m.code or ''}
        for m in MaterialGeneral.objects.filter(id__in=material_ids , is_active=True).order_by('name')
    ]

    coating_ids = bd_qs.exclude(body_coating_option__isnull=True).values_list(
        'body_coating_option_id' , flat=True
    ).distinct()
    result['coating_options'] = [
        {'id' : c.id , 'name' : c.name , 'code' : c.code or ''}
        for c in BodyCoatingOption.objects.filter(id__in=coating_ids , is_active=True).order_by('sorting_order')
    ]

    # Материал штока: два селектора — «материал» (FK MaterialGeneral) и
    # «спецификация материала» (FK MaterialSpecified). Имена — из справочников,
    # id — FK-значения для hard-фильтра по серии.
    from pneumatic_actuators.models.pa_options import PneumaticShaftMaterialOption
    from materials.models import MaterialSpecified

    sm_qs = PneumaticShaftMaterialOption.objects.filter(is_active=True)
    if model_line_id :
        sm_qs = sm_qs.filter(model_line_id=model_line_id)

    shaft_material_ids = sm_qs.exclude(shaft_material__isnull=True).values_list(
        'shaft_material_id' , flat=True
    ).distinct()
    result['shaft_material_options'] = [
        {'id' : m.id , 'name' : m.name , 'code' : m.code or ''}
        for m in MaterialGeneral.objects.filter(id__in=shaft_material_ids , is_active=True).order_by('name')
    ]

    specified_ids = sm_qs.exclude(shaft_material_specified__isnull=True).values_list(
        'shaft_material_specified_id' , flat=True
    ).distinct()
    result['shaft_material_specified_options'] = [
        {'id' : s.id , 'name' : s.name or s.code or '' , 'code' : s.code or ''}
        for s in MaterialSpecified.objects.filter(id__in=specified_ids , is_active=True).order_by('name')
    ]

    # Температура окружающей среды: уникальные нижние границы work_temp_min,
    # близкие значения объединяем (шаг 10°C, оставляем более холодную).
    from pneumatic_actuators.models.pa_options import PneumaticTemperatureOption
    temp_qs = PneumaticTemperatureOption.objects.filter(
        is_active=True , work_temp_min__isnull=False
    )
    if model_line_id :
        temp_qs = temp_qs.filter(model_line_id=model_line_id)
    temp_vals = sorted(set(temp_qs.values_list('work_temp_min' , flat=True)))  # от холодной к тёплой
    merged = []
    for v in temp_vals :
        if not merged or abs(v - merged[-1]) > 10 :
            merged.append(v)
    merged.sort(reverse=True)  # от тёплой к холодной (для UI)
    result['temperature_options'] = [
        {'id' : v , 'name' : f'{v}°C' , 'code' : str(v)} for v in merged
    ]

    return result

def get_safety_positions(model_line_id: Optional[int] = None ,
                         model_line_item_id: Optional[int] = None ,
                         actuator_variety_id: Optional[int] = None ,
                         active_only: bool = True) -> List[Dict] :
    """
    Получить опции положения безопасности с учетом всех параметров

    Логика отбора:
    1. Если есть model_line_item_id - берем опции для конкретной модели
    2. Если есть model_line_id - берем опции для всех моделей в серии
       (с учетом actuator_variety_id, если указан)
    3. Если есть actuator_variety_id - берем опции для всех моделей с таким видом привода
    4. Если ничего нет - берем базовые опции из params.SafetyPositionOption
    """
    from pneumatic_actuators.models import PneumaticActuatorModelLineItem
    from pneumatic_actuators.models.pa_options import PneumaticSafetyPositionOption
    from params.models import SafetyPositionOption

    # Приоритет: model_line_item_id > model_line_id > actuator_variety_id > базовые опции

    # Вариант 1: конкретная модель
    if model_line_item_id :
        logger.debug(f"Getting safety positions for model_line_item_id={model_line_item_id}")
        return PneumaticSafetyPositionOption.get_for_select(
            model_line_item_id=model_line_item_id ,
            active_only=active_only
        )

    # Вариант 2: серия моделей
    if model_line_id :
        logger.debug(f"Getting safety positions for model_line_id={model_line_id}")

        # Если указан вид привода, сначала фильтруем модели
        if actuator_variety_id :
            logger.debug(f"Filtering by actuator_variety_id={actuator_variety_id}")
            # Получаем model_line_item_id для данной серии и вида привода
            model_line_item_ids = PneumaticActuatorModelLineItem.objects.filter(
                model_line_id=model_line_id ,
                pneumatic_actuator_variety_id=actuator_variety_id
            ).values_list('id' , flat=True)

            if not model_line_item_ids :
                logger.warning(
                    f"No model line items found for model_line_id={model_line_id}, actuator_variety_id={actuator_variety_id}")
                return []

            return PneumaticSafetyPositionOption.get_for_select(
                model_line_item_ids=list(model_line_item_ids) ,
                active_only=active_only
            )

        # Без фильтрации по виду привода
        return PneumaticSafetyPositionOption.get_for_select(
            model_line_id=model_line_id ,
            active_only=active_only
        )

    # Вариант 3: только вид привода (без серии)
    if actuator_variety_id :
        logger.debug(f"Getting safety positions for actuator_variety_id={actuator_variety_id}")

        model_line_item_ids = PneumaticActuatorModelLineItem.objects.filter(
            pneumatic_actuator_variety_id=actuator_variety_id
        ).values_list('id' , flat=True)

        if not model_line_item_ids :
            logger.warning(f"No model line items found for actuator_variety_id={actuator_variety_id}")
            return []

        return PneumaticSafetyPositionOption.get_for_select(
            model_line_item_ids=list(model_line_item_ids) ,
            active_only=active_only
        )

    # Вариант 4: базовые опции
    logger.debug("Getting base safety positions from params.SafetyPositionOption")
    queryset = SafetyPositionOption.objects.all()
    if active_only :
        queryset = queryset.filter(is_active=True)

    return [{'id' : obj.id , 'name' : obj.name , 'code' : obj.code} for obj in queryset]


def get_filtered_model_line_items(model_line_id: Optional[int] = None,
                                  actuator_variety_id: Optional[int] = None) -> List[Dict]:
    """
    Возвращает список моделей в серии с фильтрацией по виду привода

    Args:
        model_line_id: ID серии моделей
        actuator_variety_id: ID вида привода (DA или SR)

    Returns:
        List[Dict]: список моделей
    """
    from pneumatic_actuators.models import PneumaticActuatorModelLineItem

    return PneumaticActuatorModelLineItem.get_for_select(
        model_line_id=model_line_id,
        actuator_variety_id=actuator_variety_id,
        active_only=True
    )

def get_initial_data(locale=None, fields=None) -> Dict[str, Any]:
    """
    Возвращает начальные данные для загрузки страницы.

    ``fields`` (опционально) — итерабельное с именами ключей; если задано,
    выполняются только запросы для этих ключей (лёгкий частичный ответ).
    """
    from pneumatic_actuators.models import PneumaticActuatorModelLine
    from params.models import DnVariety, PnVariety, MountingPlateTypes, StemSize, ValveTypes

    if fields is not None:
        fields = set(fields)
    want = (lambda key: fields is None or key in fields)

    data: Dict[str, Any] = {}
    if want('model_lines'):
        data['model_lines'] = PneumaticActuatorModelLine.get_for_select(active_only=True)
    if want('actuator_varieties'):
        data['actuator_varieties'] = PneumaticActuatorVariety.get_for_select(active_only=True, locale=locale)
    if want('construction_varieties'):
        data['construction_varieties'] = PneumaticActuatorConstructionVariety.get_for_select(active_only=True, locale=locale)
    if want('dn_varieties'):
        data['dn_varieties'] = DnVariety.get_for_select(active_only=True)
    if want('pn_varieties'):
        data['pn_varieties'] = PnVariety.get_for_select(active_only=True)
    if want('air_pressure'):
        data['air_pressure'] = PneumaticAirSupplyPressure.get_for_select(active_only=True)
    if want('mounting_plates'):
        data['mounting_plates'] = MountingPlateTypes.get_for_select(active_only=True)
    if want('stem_shapes'):
        data['stem_shapes'] = StemShapes.get_for_select(active_only=True)
    if want('stem_sizes'):
        data['stem_sizes'] = StemSize.get_for_select(active_only=True)
    if want('valve_types'):
        data['valve_types'] = ValveTypes.get_for_select(active_only=True)
    return data


def _normalize_selection_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """
    Приводит параметры подбора к внутреннему контракту (2026-09-01):
    - torque_with_safety = torque_without_safety * safety_factor (если явный не задан);
    - air_pressure_id: по умолчанию 13 (6 бар);
    - actuator_variety_code: из code или из id; по умолчанию 'DA'.
    Принимает как формат фронтенда (torque_without_safety + safety_factor),
    так и legacy-формат (готовый torque_with_safety).
    """
    p = dict(params)

    if not p.get('torque_with_safety'):
        try:
            tws = float(p.get('torque_without_safety') or 0)
            sf = float(p.get('safety_factor') or 0)
        except (TypeError, ValueError):
            tws = sf = 0
        p['torque_with_safety'] = tws * sf

    if not p.get('air_pressure_id'):
        p['air_pressure_id'] = 13  # 6 бар по умолчанию

    if not p.get('actuator_variety_code'):
        if p.get('actuator_variety_id'):
            from pneumatic_actuators.models import PneumaticActuatorVariety
            variety = PneumaticActuatorVariety.objects.filter(id=p['actuator_variety_id']).first()
            p['actuator_variety_code'] = variety.code if variety else 'DA'
        else:
            p['actuator_variety_code'] = 'DA'

    return p


def validate_selection_params(params: Dict[str , Any]) -> Tuple[bool , Optional[str] , Optional[str] , List[str]] :
    """
    Валидация параметров подбора привода

    Args:
        params: словарь с параметрами

    Returns:
        Tuple[bool, Optional[str], Optional[str], List[str]]:
            - is_valid: результат валидации
            - error_field: имя поля с ошибкой
            - error_message: сообщение об ошибке
            - error_fields: список всех полей с ошибками
    """
    errors = []
    error_fields = []

    # 1. Тип арматуры — необязателен: в поиске find_suitable_actuators() не используется
    #    (оставлен в контракте для совместимости с PaSelectionPage).

    # 2. Проверка момента с запасом (нормализован из torque_without_safety * safety_factor)
    try:
        torque_with_safety = float(params.get('torque_with_safety') or 0)
    except (TypeError, ValueError):
        torque_with_safety = 0
    if not torque_with_safety or torque_with_safety <= 0 :
        errors.append("Не указан момент с запасом (нужны torque_with_safety или torque_without_safety + safety_factor)")
        error_fields.append('torque_with_safety')

    # 2A. Проверка управляющего давления (нормализовано: по умолчанию 6 бар)
    if not params.get('air_pressure_id') or params.get('air_pressure_id') == 0:
        errors.append("Не указано давление в пневмосистеме")
        error_fields.append('air_pressure_id')

    # 3. Проверка типа привода DA/SR (code или id — нормализовано)
    actuator_variety_code = params.get('actuator_variety_code')
    if not actuator_variety_code:
        errors.append("Не выбран тип привода (DA/SR)")
        error_fields.append('actuator_variety_code')

    # 4. Если привод SR - проверка положения безопасности
    actuator_variety_code = params.get('actuator_variety_code')
    safety_position_id = params.get('safety_position_id')

    if actuator_variety_code == 'SR' :
        if not safety_position_id or safety_position_id == 0 :
            errors.append("Для привода SR обязательно выбор положения безопасности (NO/NC)")
            error_fields.append('safety_position_id')

    if errors :
        return False , error_fields[0] if error_fields else None , errors[0] , error_fields

    return True , None , None , []

# def find_apppropriate_model_line(params: Dict[str , Any]) -> Dict[str , Any] :

def _match_exd_for_model_lines(search_results: List[Dict], exd_value, exd_exact_id=None) -> List[Dict]:
    """Фильтрует серии по взрывозащите: семантика «не хуже чем» (exd-option.md §1.3).

    Принимает формат компонента ExdFilter:
      - None / '' / [] — фильтр не задан;
      - '_none_'  — «общепром» (только серии без конкретных видов Ex);
      - '_empty_' — нет совместимых видов (пустой результат);
      - одиночный id / список id / csv-строка id — виды params.ExdOption.

    ``exd_exact_id`` — точный запрошенный вид (для exact/compatible-разделения).
    Каждая совпавшая серия аннотируется ``exd_exact`` (True — в выбранной строке
    есть точный вид; для «общепром» — отсутствие Ex и есть точное совпадение).
    """
    from pneumatic_actuators.models.pa_options import PneumaticExdOption

    if exd_value in (None, '', []):
        return search_results

    # Нормализация sentinel'ов: приходят и скаляром, и списком (['_none_'] /
    # ['_empty_']) — из global_requirements.exd (ExdFilter).
    if isinstance(exd_value, (list, tuple, set)):
        str_values = {str(v) for v in exd_value}
        if '_empty_' in str_values:
            return []
        ids = [int(v) for v in exd_value if str(v) not in ('_none_', '_empty_')]
        if ids:
            compat_ids: set = set(ids)
            is_common = False
        elif '_none_' in str_values:
            compat_ids: set = set()
            is_common = True
        else:
            return search_results
    elif exd_value == '_none_':
        compat_ids: set = set()
        is_common = True
    elif exd_value == '_empty_':
        return []
    elif isinstance(exd_value, str) and ',' in exd_value:
        compat_ids = {int(v) for v in exd_value.split(',') if v.strip()}
        is_common = False
    else:
        # Одиночный id (старый селектор): расширяем до совместимых видов.
        try:
            single = int(exd_value)
            requested = ExdOption.objects.filter(id=single).first()
            compat_ids = requested.get_compatible_ids() if requested else {single}
        except (ValueError, TypeError):
            compat_ids = set()
        is_common = False

    # Точный запрошенный вид (для exact/compatible). Если exact_id не передан,
    # а значение — одиночный id (старый селектор) — считаем точным сам id.
    exact_int = None
    if exd_exact_id not in (None, ''):
        try:
            exact_int = int(exd_exact_id)
        except (ValueError, TypeError):
            exact_int = None
    elif not is_common:
        try:
            v = exd_value
            if isinstance(v, str) and ',' not in v:
                exact_int = int(v)
            elif isinstance(v, (int, float)):
                exact_int = int(v)
        except (ValueError, TypeError):
            exact_int = None

    rows_by_line: Dict[int, list] = {}
    for row in PneumaticExdOption.objects.filter(is_active=True).prefetch_related('exd_options'):
        rows_by_line.setdefault(row.model_line_id, []).append(row)

    result = []
    for ml in search_results:
        ml_id = ml.get('model_line_id')
        common_row = None  # «общепром»: M2M пуст либо только виды без code
        ex_row = None      # первый Ex-вариант (fallback для «общепром → совместимый»)
        best = None
        best_is_common = False
        for row in rows_by_line.get(ml_id, []):
            row_ex_ids = {o.id for o in row.exd_options.all() if o.code}
            if not row_ex_ids:
                # «общепром»-строка (без конкретных видов Ex).
                if common_row is None:
                    common_row = row
                continue
            if ex_row is None:
                ex_row = row
            if not is_common and (row_ex_ids & compat_ids):
                best = row
                break

        if is_common:
            # «общепром»: точное совпадение — серия с общепром-строкой;
            # серии только с Ex — совместимые (первый Ex-вариант).
            if common_row is not None:
                best = common_row
                best_is_common = True
            else:
                best = ex_row
                best_is_common = False
        elif best is None:
            continue  # серия не поддерживает запрошенную взрывозащиту

        if best is None:
            continue

        variety_ids = [o.id for o in best.exd_options.all()]
        ex_variety_ids = [o.id for o in best.exd_options.all() if o.code]
        ml['exd_option_id'] = best.id
        ml['exd_encoding'] = best.encoding or ''
        ml['exd_short'] = best.get_exd_short_list or ''
        ml['exd_variety_ids'] = variety_ids
        ml['exd_matched'] = True
        # exact: для «общепром» — только серии с общепром-строкой (без Ex);
        # иначе — точный вид есть в выбранной Ex-строке.
        if is_common:
            ml['exd_exact'] = best_is_common
        else:
            ml['exd_exact'] = exact_int is not None and exact_int in set(ex_variety_ids)
        result.append(ml)
    return result


def _dedup_series_by_body(search_results: List[Dict]) -> List[Dict]:
    """Для каждого body оставляет только одну серию.

    Приоритет — серия без конкретной взрывозащиты (общепром), затем по sorting_order.
    Вызывается ПОСЛЕ exd-фильтра: если exd обязателен, серии без exd уже отсеяны.
    """
    from collections import defaultdict

    specific_ml_ids = BodyThrustTorqueTable._get_specific_exd_series(
        {ml.get('model_line_id') for ml in search_results}
    )

    body_to_mls = defaultdict(list)
    for ml in search_results :
        for item in ml.get('model_line_items' , []) :
            body_to_mls[item['body_id']].append(ml)

    keep_ml_by_body = {}
    for body_id, mls in body_to_mls.items() :
        if len(mls) == 1 :
            keep_ml_by_body[body_id] = mls[0]['model_line_id']
        else :
            mls.sort(key=lambda m : (
                m['model_line_id'] in specific_ml_ids ,
                m.get('model_line_sorting_order' , 999)
            ))
            keep_ml_by_body[body_id] = mls[0]['model_line_id']

    for ml in search_results :
        ml['model_line_items'] = [
            it for it in ml.get('model_line_items' , [])
            if keep_ml_by_body.get(it['body_id']) == ml['model_line_id']
        ]

    return [ml for ml in search_results if ml.get('model_line_items')]


def _first_preview_images(ml_obj):
    """Первое (дефолтное) изображение серии для карточки списка — без N+1.

    Для списка нужно только ОДНО изображение (полная галерея — только в карточке
    товара). Поэтому в prefetch грузим элементы галереи с дефолтным первым и только
    preview-варианты (card/thumb/icon/page) этого изображения.
    """
    g = ml_obj.image_gallery if ml_obj is not None else None
    if not g:
        return []
    items = list(getattr(g, '_list_items', None) or [])
    if not items:
        return []
    gallery_item = items[0]  # дефолтный первый (ordering: -is_default, sorting_order)
    img = gallery_item.image
    if not img:
        return []
    variants = list(getattr(img, '_preview_variants', None) or [])

    def find(role, width=None):
        for v in variants:
            if v.role == role and (width is None or v.width == width):
                return v
        return None

    from storage_manager.services import file_service
    card800 = find('card', 800)
    card400 = find('card', 400)
    thumb150 = find('thumb', 150)
    thumb80 = find('thumb', 80)
    icon50 = find('icon', 50)

    url = ''
    if card800:
        url = file_service.get_file_url(card800.file_path)
    elif card400:
        url = file_service.get_file_url(card400.file_path)

    preview = ''
    if card400:
        preview = file_service.get_file_url(card400.file_path)
    elif thumb150:
        preview = file_service.get_file_url(thumb150.file_path)
    elif icon50:
        preview = file_service.get_file_url(icon50.file_path)
    else:
        candidates = [v for v in variants if v.role in ('card', 'thumb', 'icon', 'page')]
        if candidates:
            v = min(candidates, key=lambda x: x.width)
            preview = file_service.get_file_url(v.file_path)
        else:
            preview = img.preview_url or ''

    thumb = ''
    if thumb150:
        thumb = file_service.get_file_url(thumb150.file_path)
    elif thumb80:
        thumb = file_service.get_file_url(thumb80.file_path)
    else:
        thumb = preview or url

    return [{'id': img.id, 'url': url, 'preview_url': preview, 'thumb_url': thumb}]


def _enrich_pa_selection_results(search_results: List[Dict], params: Dict[str, Any], locale=None) -> List[Dict]:
    """Дополняет результаты подбора ПП полями карточки списка (SelectionResultGrid).

    По образцу БКВ: набор и порядок полей берутся из ``EquipmentType.list_params``
    (подпись → ключ реестра полей), значения резолвятся из данных подбора; плюс
    ``images`` (первое изображение серии) и ``list_title``.
    """
    from pneumatic_actuators.models import PneumaticActuatorModelLine, PneumaticActuatorVariety
    from core.utils.localization import localized_name, pick_i18n, DEFAULT_LOCALE
    from django.db.models import Prefetch
    from media_library.models import ImageGallerySetItem, MediaVariant

    locale = locale or DEFAULT_LOCALE
    ml_ids = [ml.get('model_line_id') for ml in search_results if ml.get('model_line_id')]
    ml_map = {
        ml.id: ml
        for ml in PneumaticActuatorModelLine.objects.filter(id__in=ml_ids)
        .select_related('equipment_type', 'brand', 'image_gallery', 'pneumatic_actuator_construction_variety')
        .prefetch_related(
            # Для списка достаточно ОДНОГО (дефолтного) изображения серии — не вся
            # галерея и не все роли вариантов (полная галерея нужна в карточке товара).
            Prefetch(
                'image_gallery__items',
                queryset=ImageGallerySetItem.objects
                .order_by('-is_default', 'sorting_order')
                .select_related('image')
                .prefetch_related(
                    Prefetch(
                        'image__variants',
                        queryset=MediaVariant.objects.filter(role__in=('card', 'thumb', 'icon', 'page')),
                        to_attr='_preview_variants',
                    )
                ),
                to_attr='_list_items',
            )
        )
    }

    def _list_params_config(ml_obj):
        et = getattr(ml_obj, 'equipment_type', None)
        if et is None:
            return {}
        cfg = getattr(et, 'list_params', None) or {}
        if locale != DEFAULT_LOCALE:
            i18n = getattr(et, 'list_params_i18n', None)
            if isinstance(i18n, dict) and isinstance(i18n.get(locale), dict):
                cfg = i18n.get(locale)
        if isinstance(cfg, str):
            import json
            try:
                cfg = json.loads(cfg)
            except Exception:
                return {}
        return cfg if isinstance(cfg, dict) else {}

    # Локализованный заголовок списка (list_title_template → title_template).
    def _list_title_template(ml_obj):
        et = getattr(ml_obj, 'equipment_type', None)
        if et is None:
            return ''
        ru = getattr(et, 'list_title_template', None) or getattr(et, 'title_template', None) or ''
        if locale == DEFAULT_LOCALE:
            return ru
        tpl_i18n = getattr(et, 'list_title_template_i18n', None)
        if isinstance(tpl_i18n, dict) and tpl_i18n.get(locale):
            return tpl_i18n.get(locale)
        title_i18n = getattr(et, 'title_template_i18n', None)
        if isinstance(title_i18n, dict) and title_i18n.get(locale):
            return title_i18n.get(locale)
        return ru

    def _render_list_title(template, placeholders):
        import re
        if not template:
            return ''
        # Сегменты шаблона разделены «;». Сегмент с плейсхолдерами, все значения
        # которых пусты (не выбранные на этапе подбора опции), отбрасываем целиком.
        segments = []
        for seg in template.split(';'):
            seg = seg.strip()
            if not seg:
                continue
            phs = re.findall(r'\{([^{}]+)\}', seg)
            if phs and all(not str(placeholders.get(p, '') or '').strip() for p in phs):
                continue
            filled = re.sub(r'\{([^{}]+)\}', lambda m: str(placeholders.get(m.group(1), '') or ''), seg)
            filled = re.sub(r'\s+', ' ', filled).strip()
            if filled:
                segments.append(filled)
        return '; '.join(segments)

    # Локализованные имя/описание вида привода (DA/SR).
    variety_info = {}
    for v in PneumaticActuatorVariety.objects.filter(is_active=True):
        if not v.code:
            continue
        variety_info[v.code] = {
            'name': localized_name(v, locale),
            'description': pick_i18n(getattr(v, 'description_i18n', None), locale, fallback=v.description or ''),
        }

    # Локализованные подписи количества пружин (для SR; у DA пружин нет).
    from pneumatic_actuators.models.pa_params import PneumaticActuatorSpringsQty
    springs_display = {
        s.id: s.display_name(locale)
        for s in PneumaticActuatorSpringsQty.objects.filter(is_active=True)
    }

    def _lookup_name(model, opt_id):
        if not opt_id:
            return ''
        try:
            obj = model.objects.filter(id=opt_id).first()
        except Exception:
            return ''
        return localized_name(obj, locale) if obj else ''

    from params.models import SafetyPositionOption, IpOption, BodyCoatingOption
    safety_name = _lookup_name(SafetyPositionOption, params.get('safety_position_id'))
    ip_name = _lookup_name(IpOption, params.get('ip_id'))
    coating_name = _lookup_name(BodyCoatingOption, params.get('coating_id'))

    for ml in search_results:
        ml_obj = ml_map.get(ml.get('model_line_id'))
        images = _first_preview_images(ml_obj)
        cfg = _list_params_config(ml_obj)
        title_tpl = _list_title_template(ml_obj)
        brand_name = (ml_obj.brand.name if ml_obj is not None and ml_obj.brand else '')
        construction_name = (
            localized_name(ml_obj.pneumatic_actuator_construction_variety, locale)
            if ml_obj is not None and ml_obj.pneumatic_actuator_construction_variety else ''
        )
        equipment_type_name = (
            localized_name(ml_obj.equipment_type, locale)
            if ml_obj is not None and ml_obj.equipment_type else ''
        )

        for item in ml.get('model_line_items', []):
            variety_code = item.get('actuator_variety_code') or ''
            variety = variety_info.get(variety_code, {})
            variety_name = variety.get('name') or item.get('actuator_variety_name') or ''
            variety_description = variety.get('description') or ''
            springs_qty = springs_display.get(item.get('spring_qty_id')) or ''

            values = {
                'model_line_name': ml.get('model_line_name') or '',
                'model_line_code': ml.get('model_line_code') or '',
                'brand_name': brand_name,
                'variety_name': variety_name,
                'variety_code': variety_code,
                'variety_description': variety_description,
                'body_name': item.get('body_name') or '',
                'body_code': item.get('body_code') or '',
                'springs_qty': springs_qty,
                'safety_position': safety_name,
                'ip': ip_name,
                'exd_short': ml.get('exd_short') or '',
                'coating': coating_name,
            }

            list_params = []
            for label, key in cfg.items():
                if not isinstance(key, str):
                    continue
                value = values.get(key)
                if value in (None, ''):
                    continue
                list_params.append({'label': label, 'value': value})

            placeholders = {
                'model_code': item.get('model_line_item_code') or '',
                'code': item.get('model_line_item_code') or '',
                'equipment_type': equipment_type_name,
                'brand': brand_name,
                'variety_name': variety_name,
                'variety_code': variety_code,
                'variety_description': variety_description,
                'body_name': item.get('body_name') or '',
                'body_code': item.get('body_code') or '',
                'construction_name': construction_name,
                'springs_qty': springs_qty,
                'safety_position': safety_name,
                'ip': ip_name,
                'exd_short': ml.get('exd_short') or '',
                'coating': coating_name,
                # Не выбираются на этапе подбора — остаются пустыми.
                'temperature': '', 'shaft_material': '', 'hand_wheel': '',
                'mounting': '', 'stem_shape': '', 'stem_size_dim': '',
                'thread_in': '', 'thread_out': '', 'pneumatic_conn': '',
            }

            item['list_params'] = list_params
            item['list_title'] = _render_list_title(title_tpl, placeholders) or item.get('model_line_item_name') or ''
            item['images'] = images

    return search_results


def process_selection_params(params: Dict[str , Any], locale: Optional[str] = None) -> Dict[str , Any] :
    """
    Обрабатывает параметры подбора привода со страницы PaSelectionPage.

    1. Валидирует входные параметры через validate_selection_params().
    2. Определяет рабочее давление (air_pressure_id, по умолчанию 6 бар).
    3. Вызывает BodyThrustTorqueTable.find_suitable_actuators() —
       поиск подходящих корпусов/пружин по моменту с запасом.
    4. Фильтрует серии по взрывозащите (exd_id) — «не хуже чем» по M2M видов
       through-строк PneumaticExdOption.
    5. Логирует все параметры и результаты поиска.

    Returns:
        Dict с ключами success, search_results (список серий с моделями), total_found.
    """
    import json
    from datetime import datetime

    # Нормализация входных параметров (torque_without_safety * safety_factor и т.д.)
    params = _normalize_selection_params(params)

    # Валидация
    is_valid , error_field , error_message , error_fields = validate_selection_params(params)

    if not is_valid :
        print(f"\n❌ ОШИБКА ВАЛИДАЦИИ: {error_message}")
        print(f"Поле с ошибкой: {error_field}")
        return {
            'success' : False ,
            'error' : error_message ,
            'error_field' : error_field ,
            'error_fields' : error_fields
        }

    print("\n" + "=" * 60)
    print("🔍 ПОЛУЧЕН ЗАПРОС НА ПОДБОР ПРИВОДА")
    print("=" * 60)
    print(f"📅 Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("\n📋 ПАРАМЕТРЫ АРМАТУРЫ:")
    print(f"  - Тип арматуры ID: {params.get('valve_type_id')}")
    print(f"  - DN ID: {params.get('dn_id')}")
    print(f"  - PN ID: {params.get('pn_id')}")
    print(f"  - Монтажная площадка ID: {params.get('mounting_plate_id')}")
    print(f"  - Шток ID: {params.get('stem_id')}")

    print("\n⚙️ РАСЧЕТНЫЕ ПАРАМЕТРЫ:")
    print(f"  - Момент без запаса: {params.get('torque_without_safety')} Нм")
    print(f"  - Коэффициент запаса: {params.get('safety_factor')}")
    print(f"  - Момент с запасом: {params.get('torque_with_safety')} Нм")

    print("\n🔧 ТРЕБОВАНИЯ К ПРИВОДУ:")
    print(f"  - Серия моделей ID: {params.get('model_line_id')}")
    print(f"  - Модель в серии ID: {params.get('model_line_item_id')}")
    print(f"  - Вид привода ID: {params.get('actuator_variety_id')}")
    print(f"  - Положение безопасности ID: {params.get('safety_position_id')}")
    print(f"  - Давление в пневмосистеме: {params.get('air_pressure_id')}")
    print(f"  - IP защита ID: {params.get('ip_id')}")
    print(f"  - Exd взрывозащита ID: {params.get('exd_id')}")
    print(f"  - Покрытие корпуса ID: {params.get('coating_id')}")
    print(f"  - Материал корпуса ID: {params.get('body_material_id')}")
    print(f"  - Ручной дублер ID: {params.get('manual_override_id')}")

    print("\n🌡️ ТЕМПЕРАТУРНЫЕ ПАРАМЕТРЫ:")
    print(f"  - Мин. температура: {params.get('temp_min')} °C")
    print(f"  - Макс. температура: {params.get('temp_max')} °C")

    print("\n" + "=" * 60)
    print("✅ ПАРАМЕТРЫ УСПЕШНО ПОЛУЧЕНЫ")
    print("=" * 60 + "\n")

    work_pressure_id = params.get('air_pressure_id')

    torque_with_safety = float(params.get('torque_with_safety' , 0))
    actuator_variety_code = params.get('actuator_variety_code' , 'DA')

    print(f"Требуемый момент с запасом: {torque_with_safety} Нм")
    print(f"Тип привода: {actuator_variety_code}")

    # Серия: ограничиваем корпуса рамками выбранной серии (через model_line_items).
    body_ids = None
    model_line_id = params.get('model_line_id')
    if model_line_id :
        from pneumatic_actuators.models.pa_model_line import PneumaticActuatorModelLineItem
        body_ids = list(
            PneumaticActuatorModelLineItem.objects.filter(
                model_line_id=model_line_id , is_active=True
            ).values_list('body_id' , flat=True).distinct()
        )

    # Вызываем поиск подходящих приводов
    try :
        search_results = BodyThrustTorqueTable.find_suitable_actuators(
            torque_with_sf=torque_with_safety ,
            work_pressure_id=work_pressure_id ,
            actuator_variety=actuator_variety_code ,
            body_ids=body_ids ,
            model_line_id=model_line_id ,
            max_bodies_per_series=2
        )

        print(f"\n✅ Найдено подходящих серий: {len(search_results)}")

        # 4. Взрывозащита: hard-фильтр по совместимым видам (exd-option.md §1.3).
        # Формат — как у компонента ExdFilter: _none_/_empty_/csv/список + exd_id_exact.
        exd_id = params.get('exd_id')
        if exd_id:
            search_results = _match_exd_for_model_lines(
                search_results , exd_id , exd_exact_id=params.get('exd_id_exact')
            )
            print(f"⚡ После фильтра по взрывозащите (exd_id={exd_id}): {len(search_results)} серий")

        # 5. Конструкция: hard-фильтр по серии (шестерня-рейка / кулисный).
        construction_variety_id = params.get('construction_variety_id')
        if construction_variety_id:
            from pneumatic_actuators.models import PneumaticActuatorModelLine
            allowed_model_line_ids = set(
                PneumaticActuatorModelLine.objects.filter(
                    pneumatic_actuator_construction_variety_id=construction_variety_id ,
                    is_active=True
                ).values_list('id' , flat=True)
            )
            search_results = [
                ml for ml in search_results
                if ml.get('model_line_id') in allowed_model_line_ids
            ]
            print(f"⚡ После фильтра по конструкции (construction_variety_id={construction_variety_id}): {len(search_results)} серий")

        # 6. Материал корпуса и покрытие корпуса: hard-фильтр по серии.
        # Условие КОМБИНИРОВАННОЕ: серия подходит, только если у неё есть
        # through-строка исполнения корпуса (PneumaticBodyDesignOption), в которой
        # выбранные материал и покрытие встречаются ВМЕСТЕ. Независимые фильтры
        # по серии пропускали бы «невозможные» комбинации (например, материал
        # есть только с одним покрытием, а выбран другой).
        body_material_id = params.get('body_material_id')
        coating_id = params.get('coating_id')
        if body_material_id or coating_id:
            from pneumatic_actuators.models.pa_options import PneumaticBodyDesignOption
            bd_qs = PneumaticBodyDesignOption.objects.filter(is_active=True)
            if body_material_id :
                bd_qs = bd_qs.filter(body_material_id=body_material_id)
            if coating_id :
                bd_qs = bd_qs.filter(body_coating_option_id=coating_id)
            allowed_ml_ids = set(bd_qs.values_list('model_line_id' , flat=True).distinct())
            search_results = [
                ml for ml in search_results
                if ml.get('model_line_id') in allowed_ml_ids
            ]
            print(f"⚡ После фильтра по материалу/покрытию корпуса (body_material_id={body_material_id}, coating_id={coating_id}): {len(search_results)} серий")

            # Аннотация исполнения корпуса: конкретная through-строка (материал+покрытие),
            # её id идёт в конфигуратор предвыбором (body_coating = id PneumaticBodyDesignOption).
            # Серия уже гарантированно имеет подходящую строку (комбинированный фильтр выше).
            for ml in search_results :
                row_qs = PneumaticBodyDesignOption.objects.filter(
                    model_line_id=ml.get('model_line_id') , is_active=True
                )
                if body_material_id :
                    row_qs = row_qs.filter(body_material_id=body_material_id)
                if coating_id :
                    row_qs = row_qs.filter(body_coating_option_id=coating_id)
                row = row_qs.order_by('-is_default' , 'sorting_order').first()
                if row :
                    ml['body_design_option_id'] = row.id

        # 6b. Материал штока: hard-фильтр по серии (FK материал и/или
        # спецификация — условие КОМБИНИРОВАННОЕ по одной строке опции) +
        # аннотация конкретной строки PneumaticShaftMaterialOption для
        # предвыбора в конфигураторе (shaft_material = id строки).
        shaft_material_id = params.get('shaft_material_id')
        shaft_material_specified_id = params.get('shaft_material_specified_id')
        if shaft_material_id or shaft_material_specified_id:
            from pneumatic_actuators.models.pa_options import PneumaticShaftMaterialOption
            sm_qs = PneumaticShaftMaterialOption.objects.filter(is_active=True)
            if shaft_material_id :
                sm_qs = sm_qs.filter(shaft_material_id=shaft_material_id)
            if shaft_material_specified_id :
                sm_qs = sm_qs.filter(shaft_material_specified_id=shaft_material_specified_id)
            allowed_ml_ids = set(sm_qs.values_list('model_line_id' , flat=True).distinct())
            search_results = [
                ml for ml in search_results
                if ml.get('model_line_id') in allowed_ml_ids
            ]
            for ml in search_results :
                row_qs = PneumaticShaftMaterialOption.objects.filter(
                    model_line_id=ml.get('model_line_id') , is_active=True
                )
                if shaft_material_id :
                    row_qs = row_qs.filter(shaft_material_id=shaft_material_id)
                if shaft_material_specified_id :
                    row_qs = row_qs.filter(shaft_material_specified_id=shaft_material_specified_id)
                row = row_qs.order_by('-is_default' , 'sorting_order').first()
                if row :
                    ml['shaft_material_option_id'] = row.id
            print(f"⚡ После фильтра по материалу/спецификации штока (shaft_material_id={shaft_material_id}, shaft_material_specified_id={shaft_material_specified_id}): {len(search_results)} серий")

        # 7. Температура окружающей среды: серия подходит, только если у неё есть
        # ОДНА температурная опция, покрывающая весь заданный диапазон
        # (work_temp_min <= temp_min И work_temp_max >= temp_max в одной строке).
        # Независимые фильтры по серии пропускали бы ложные результаты: мин могла
        # покрывать опция LT, а макс — опция HT, при этом цельной опции нет,
        # и в конфигураторе не нашлось бы чипса под запрошенный диапазон.
        temp_min = params.get('temp_min')
        temp_max = params.get('temp_max')
        if temp_min or temp_max:
            from pneumatic_actuators.models.pa_options import PneumaticTemperatureOption
            try:
                temp_min = float(temp_min) if temp_min not in (None , '') else None
            except (TypeError , ValueError):
                temp_min = None
            try:
                temp_max = float(temp_max) if temp_max not in (None , '') else None
            except (TypeError , ValueError):
                temp_max = None
            temp_qs = PneumaticTemperatureOption.objects.filter(is_active=True)
            if temp_min is not None:
                temp_qs = temp_qs.filter(work_temp_min__lte=temp_min)
            if temp_max is not None:
                temp_qs = temp_qs.filter(work_temp_max__gte=temp_max)
            allowed_ml_ids = set(temp_qs.values_list('model_line_id' , flat=True).distinct())
            search_results = [
                ml for ml in search_results
                if ml.get('model_line_id') in allowed_ml_ids
            ]
            print(f"⚡ После фильтра по температуре (temp_min={temp_min}, temp_max={temp_max}): {len(search_results)} серий")

        # 8. Дедуп: одинаковые body в разных сериях — оставляем одну серию (без exd приоритет).
        search_results = _dedup_series_by_body(search_results)

        # 8b. Обогащение карточки списка (list_params по EquipmentType + images),
        #     как у БКВ — чтобы SelectionResultGrid рендерил по настройкам типа.
        search_results = _enrich_pa_selection_results(search_results, params, locale)

        total_items = 0
        for ml in search_results :
            items_count = len(ml.get('model_line_items' , []))
            total_items += items_count
            print(
                f"\n  Серия: {ml.get('model_line_name' , 'N/A')} ({ml.get('model_line_code' , 'N/A')}) - {items_count} моделей")

            for item in ml.get('model_line_items' , []) :
                print(
                    f"\n    Модель: {item.get('model_line_item_name' , 'N/A')} ({item.get('model_line_item_code' , 'N/A')})")
                print(f"      Корпус: {item.get('body_name' , 'N/A')} ({item.get('body_code' , 'N/A')})")
                print(f"      Тип: {item.get('actuator_variety_code' , 'DA')}")
                print(f"      Score: {item.get('score' , 0):.1f}")
                print(f"      Запас по моменту: {item.get('spring_margin' , 0):.1f} Нм")

                if item.get('actuator_variety_code') == 'SR' :
                    print(f"      Пружины: {item.get('spring_qty_name' , 'N/A')}")
                    print(
                        f"        Моменты на пружинах: BTO={item.get('spring_bto' , 0):.1f}, ETO={item.get('spring_eto' , 0):.1f}")
                    print(
                        f"        Моменты по воздуху: BTO={item.get('pressure_bto' , 0):.1f}, ETO={item.get('pressure_eto' , 0):.1f}")
                else :
                    print(f"        Момент по воздуху (BTO): {item.get('spring_bto' , 0):.1f} Нм")

        print(f"\n✅ Всего найдено моделей: {total_items}")

        return {
            'success' : True ,
            'message' : 'Параметры получены, поиск выполнен' ,
            'params_received' : params ,
            'search_results' : search_results ,
            'total_found' : total_items
        }

    except Exception as e :
        print(f"\n❌ Ошибка при поиске: {str(e)}")
        import traceback
        traceback.print_exc()
        return {
            'success' : False ,
            'error' : f'Ошибка при поиске приводов: {str(e)}' ,
            'params_received' : params
        }
    # model_line_for_IP_list=PneumaticIpOption.get_model_line_for_IP(params.get('ip_id'))
    # print(model_line_for_IP_list)
    # # Здесь будет логика поиска подходящего привода
    # return {
    #     'success' : True ,
    #     'message' : 'Параметры получены' ,
    #     'params_received' : params
    # }

def find_compatible_actuators_by_model_line(
        selected_params: Dict[str, Any]
        ) -> List[Dict[str, Any]]:
    ''' Ищет модель по количеству пружин, моментам, модели'''
    return []
