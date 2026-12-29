# commercial/services/assembly_quotation_preview.py
"""
Предпросмотр КП по сборке (JSON) и пакет сертификатов (ZIP).

Для отладки формирования КП вместо .docx собирается структура секций:
    * таблица состава (строки калькуляции: артикул / описание / кол-во /
      срок изготовления);
    * срок изготовления: по строкам (если включена опция) и общий — максимум
      из строк в календарных днях (выводится всегда, если есть сроки);
    * анализ соответствия;
    * описание компонентов (порты/отверстия основного компонента и что в них
      подобрано — из `accessory_meta` дерева сборки);
    * спецификации уникальных SKU (как в docx-КП: `_extract_spec_rows`);
    * пакет сертификатов: уникальные SKU → сертификаты серии → email-вариант
      PDF → ZIP.

Флаги формирования КП на позицию задаются на строке калькуляции
(`hide_in_quotation`, `hide_article_in_quotation`, `hide_brand_in_quotation`):
строка не выводится во все секции КП, скрываются артикул и/или бренд.
Калькуляция — внутренний документ, в ней строки видны всегда.
"""
from __future__ import annotations

import io
import logging
import re
import zipfile

from django.utils import timezone

from assemblies.services.goods import iter_assembly_lines
from assemblies.services.price import build_assembly_price
from commercial.services.quotation import _extract_spec_rows

logger = logging.getLogger(__name__)

# Опции окна настройки вида КП (порядок — как чек-боксы в UI).
OPTION_DEFS = [
    ('table_composition', 'Таблица состава'),
    ('lead_time', 'Срок изготовления'),
    ('compliance', 'Анализ соответствия'),
    ('descriptions', 'Выводить описание компонентов'),
    ('hide_article', 'Не выводить артикул'),
    ('specification', 'Спецификация'),
    ('certificates', 'Сформировать пакет сертификатов'),
]

DEFAULT_OPTIONS = {
    'table_composition': True,
    'lead_time': True,
    'compliance': False,
    'descriptions': False,
    'hide_article': False,
    'specification': True,
    'certificates': False,
}

_TRUTHY = {'1', 'true', 'on', 'yes', 'да'}
_HIDE_PLACEHOLDER_RE = re.compile(r'\{(model_code|brand)\}')
_ACCESSORY_KINDS = ('port', 'cable_gland')
_SPEC_ARTICLE_LABELS = ('артикул', 'код', 'модель')
_SPEC_BRAND_LABELS = ('бренд', 'brand')


def parse_options(raw):
    """Разобрать опции КП из dict/QueryDict (bool-подобные значения)."""
    options = dict(DEFAULT_OPTIONS)
    if not raw:
        return options
    for key, _label in OPTION_DEFS:
        if key not in raw:
            continue
        value = raw.get(key)
        if isinstance(value, bool):
            options[key] = value
        else:
            options[key] = str(value).strip().lower() in _TRUTHY
    return options


def _option_defs_payload():
    return [{'key': key, 'label': label} for key, label in OPTION_DEFS]


# ── Описание / имя SKU (с опциональным скрытием артикула и бренда) ───────────

def sku_brand_name(sku):
    brand = getattr(sku, 'brand', None)
    if brand is not None and getattr(brand, 'name', None):
        return brand.name
    src = getattr(sku, 'source_object', None)
    brand = getattr(src, 'brand', None) if src is not None else None
    return getattr(brand, 'name', '') or ''


def _strip_tokens(text, sku, hide_article=True, hide_brand=True):
    """Убрать из готового текста артикул и/или бренд SKU."""
    if not text:
        return text
    tokens = []
    if hide_article:
        tokens.append(getattr(sku, 'code', '') or '')
    if hide_brand:
        tokens.append(sku_brand_name(sku))
    for token in tokens:
        token = (token or '').strip()
        if len(token) < 2:
            continue
        text = re.sub(
            r'(?<!\w)' + re.escape(token) + r'(?!\w)', '',
            text, flags=re.IGNORECASE,
        )
    # Чистим пунктуацию/пробелы, оставшиеся после вырезания токенов.
    text = re.sub(r'\s+([,;:.!?])', r'\1', text)
    text = re.sub(r'([,;:])\s*([,;:])', r'\1', text)
    text = re.sub(r'\s{2,}', ' ', text)
    text = re.sub(r'^[\s,;:\-–—]+', '', text)
    text = re.sub(r'[\s,;:\-–—]+$', '', text)
    return text.strip()


def _render_source_text(sku, template_attr, hide_article=False, hide_brand=False):
    """Текст из шаблона модели-источника (name_template/description_template)."""
    src = getattr(sku, 'source_object', None)
    if src is None or not hasattr(src, '_fill_template'):
        return ''
    try:
        template = src._resolve_template(template_attr)
        if template and (hide_article or hide_brand):
            drop = []
            if hide_article:
                drop.append('model_code')
            if hide_brand:
                drop.append('brand')
            template = _HIDE_PLACEHOLDER_RE.sub(
                lambda m: '' if m.group(1) in drop else m.group(0), template,  # noqa: E501
            )
        return src._fill_template(template) or ''
    except Exception:
        return ''


def sku_description(sku, hide_article=False, hide_brand=False):
    """Детальное описание SKU (из шаблона модели-источника, иначе из БД)."""
    text = _render_source_text(
        sku, 'description_template',
        hide_article=hide_article, hide_brand=hide_brand,
    )
    if text:
        return _strip_tokens(
            text, sku, hide_article=hide_article, hide_brand=hide_brand,
        ) if (hide_article or hide_brand) else text
    text = (getattr(sku, 'description', '') or getattr(sku, 'name', '') or '')
    if hide_article or hide_brand:
        text = _strip_tokens(
            text, sku, hide_article=hide_article, hide_brand=hide_brand,
        )
    return text


def sku_name(sku, hide_article=False, hide_brand=False):
    """Краткое наименование SKU (с опциональным скрытием артикула/бренда)."""
    text = _render_source_text(
        sku, 'name_template', hide_article=hide_article, hide_brand=hide_brand,
    )
    if text:
        return _strip_tokens(
            text, sku, hide_article=hide_article, hide_brand=hide_brand,
        ) if (hide_article or hide_brand) else text
    text = (getattr(sku, 'name', '') or getattr(sku, 'description', '') or '')
    if hide_article or hide_brand:
        text = _strip_tokens(
            text, sku, hide_article=hide_article, hide_brand=hide_brand,
        )
    return text


def _row_hide_flags(row, global_hide_article=False):
    """(hide_in, hide_article, hide_brand) для строки калькуляции."""
    if not isinstance(row, dict):
        return False, bool(global_hide_article), False
    return (
        bool(row.get('hide_in_quotation')),
        bool(row.get('hide_article_in_quotation')) or bool(global_hide_article),
        bool(row.get('hide_brand_in_quotation')),
    )


def _sku_quotation_flags(price_items, global_hide_article=False):
    """Флаги КП по SKU: исключён, скрывать артикул, скрывать бренд.

    SKU исключается из секций (спецификации, сертификаты, описания,
    анализ), когда все его строки отмечены «Не выводить в КП». Если
    строка скрыта, а другая строка того же SKU видима — SKU остаётся,
    флаги берутся по видимым строкам.
    """
    acc = {}
    for row in price_items or []:
        sku_id = row.get('sku_id') if isinstance(row, dict) else None
        if not sku_id:
            continue
        hide_in, hide_article, hide_brand = _row_hide_flags(row, global_hide_article)
        cur = acc.setdefault(sku_id, {
            'total': 0, 'visible': 0,
            'hide_article': False, 'hide_brand': False,
        })
        cur['total'] += 1
        if hide_in:
            continue
        cur['visible'] += 1
        cur['hide_article'] = cur['hide_article'] or hide_article
        cur['hide_brand'] = cur['hide_brand'] or hide_brand
    return {
        sku_id: {
            'hide_in': cur['visible'] == 0,
            'hide_article': cur['hide_article'],
            'hide_brand': cur['hide_brand'],
        }
        for sku_id, cur in acc.items()
    }



def _hidden_row_indexes(price_items, hide_article_option=False):
    """Индексы строк, отмеченных «Не выводить в КП» (legacy-совместимость)."""
    return {
        idx for idx, row in enumerate(price_items or [])
        if isinstance(row, dict) and row.get('hide_in_quotation')
    }


def _hidden_sku_ids(price_items, hide_article_option=False):
    """SKU, у которых все строки отмечены «Не выводить в КП»."""
    flags = _sku_quotation_flags(price_items, hide_article_option)
    return {sku_id for sku_id, f in flags.items() if f.get('hide_in')}


# ── Секции КП ───────────────────────────────────────────────────────────────

def _build_table(price_items, options, hidden_rows=None):
    """Таблица состава: без цен комплектующих (цена комплекта — в итоге)."""
    from sku.models import SKU

    hidden = set(hidden_rows or ())
    global_hide_article = bool((options or {}).get('hide_article'))
    sku_ids = {row.get('sku_id') for row in price_items or [] if row.get('sku_id')}
    sku_map = {
        s.id: s for s in SKU.objects.filter(pk__in=sku_ids)
        .select_related('brand', 'equipment_type')
    }
    headers = ['№', 'Артикул', 'Описание', 'Кол-во']
    if options.get('lead_time'):
        headers.append('Срок изготовления')
    rows = []
    for idx, row in enumerate(price_items or []):
        if idx in hidden or (isinstance(row, dict) and row.get('hide_in_quotation')):
            continue
        hide_article, hide_brand = (
            _row_hide_flags(row, global_hide_article)[1:]
            if isinstance(row, dict) else (global_hide_article, False)
        )
        sku_id = row.get('sku_id')
        sku = sku_map.get(sku_id) if sku_id else None
        if row.get('kind') == 'text' or sku is None:
            article = row.get('code') or ''
            description = row.get('name') or ''
            hide_article = False
            hide_brand = False
        else:
            article = '' if hide_article else (row.get('code') or sku.code or '')
            description = sku_description(
                sku, hide_article=hide_article, hide_brand=hide_brand,
            ) or row.get('name') or ''
        item = {
            'n': len(rows) + 1,
            'article': article,
            'description': description,
            'qty': int(row.get('quantity') or 0),
            'hide_article': hide_article,
            'hide_brand': hide_brand,
            'kind': row.get('kind') or 'sku',
        }
        if options.get('lead_time'):
            item['lead_time'] = row.get('lead_time_label') or ''
        rows.append(item)
    return {'headers': headers, 'rows': rows}


def _build_compliance(assembly, hidden_sku_ids, sku_flags=None):
    from configurator.services.compliance import build_assembly_compliance
    from assemblies.models import ComponentRequirement
    from sku.models import SKU

    data = build_assembly_compliance(assembly)
    # В compliance `selected.id` — pk объекта-источника (напр. DirectionValve),
    # а не SKU: сопоставляем через компонент сборки (selected_sku_id).
    cr_sku = dict(
        ComponentRequirement.objects.filter(assembly=assembly)
        .values_list('id', 'selected_sku_id')
    )
    flags = sku_flags or {}
    hidden_ids = set(hidden_sku_ids or ())
    flags_ids = set(flags.keys())
    sku_map = {
        s.id: s for s in SKU.objects.filter(pk__in=(hidden_ids | flags_ids))
        .select_related('brand')
    }
    components = []
    for comp in data.get('components') or []:
        rows = comp.get('rows') or []
        if not rows:
            continue
        sku_id = cr_sku.get(comp.get('component_id'))
        if sku_id and sku_id in hidden_ids:
            continue
        f = flags.get(sku_id) or {}
        if f.get('hide_in'):
            continue
        hide_article = bool(f.get('hide_article'))
        hide_brand = bool(f.get('hide_brand'))
        hide_sku = sku_map.get(sku_id) if sku_id else None
        selected = comp.get('selected') or {}
        out_rows = []
        for r in rows:
            actual = r.get('actual_value') or ''
            reason = r.get('reason') or ''
            if hide_sku is not None and (hide_article or hide_brand):
                actual = _strip_tokens(
                    actual, hide_sku, hide_article=hide_article, hide_brand=hide_brand,
                )
                reason = _strip_tokens(
                    reason, hide_sku, hide_article=hide_article, hide_brand=hide_brand,
                )
            out_rows.append({
                'label': r.get('label') or '',
                'source_label': r.get('source_label') or '',
                'filter_value': r.get('filter_value') or '',
                'actual_value': actual,
                'assessment': r.get('assessment') or '',
                'assessment_label': r.get('assessment_label') or '',
                'reason': reason,
            })
        components.append({
            'component_id': comp.get('component_id'),
            'title': comp.get('equipment_type_name') or comp.get('equipment_type_code') or '',
            'selected_article': '' if hide_article else (selected.get('code') or ''),
            'selected_name': (
                sku_name(
                    hide_sku, hide_article=hide_article, hide_brand=hide_brand,
                ) if hide_sku is not None and (hide_article or hide_brand)
                else (selected.get('name') or '')
            ),
            'hide_article': hide_article,
            'hide_brand': hide_brand,
            'status': comp.get('status'),
            'has_selection': comp.get('has_selection'),
            'summary': comp.get('summary'),
            'rows': out_rows,
        })
    return components


def _build_component_descriptions(assembly, hidden_sku_ids, sku_flags=None):
    """Описания выбранных компонентов и их аксессуаров (порты/отверстия)."""
    from core.models import EquipmentType
    from sku.models import SKU

    flags = sku_flags or {}
    hidden_ids = set(hidden_sku_ids or ())
    entries = []
    sku_ids = set()
    et_ids = set()
    for cr, qty, path in iter_assembly_lines(assembly):
        meta = cr.accessory_meta or {}
        entries.append((cr, qty, path, meta.get('kind') or '', meta))
        if cr.selected_sku_id:
            sku_ids.add(cr.selected_sku_id)
        if cr.equipment_type_id:
            et_ids.add(cr.equipment_type_id)
    sku_map = {
        s.id: s for s in SKU.objects.filter(pk__in=sku_ids).select_related('brand')
    }
    et_map = {
        e.id: e for e in EquipmentType.objects.filter(pk__in=et_ids)
    }

    def _flags(sku_id):
        f = flags.get(sku_id) or {}
        return (
            bool(f.get('hide_in')) or sku_id in hidden_ids,
            bool(f.get('hide_article')),
            bool(f.get('hide_brand')),
        )

    main_items = []  # (idx, cr, qty, path, meta)
    main_by_path = {}
    for cr, qty, path, kind, meta in entries:
        if kind in _ACCESSORY_KINDS or kind == 'slot':
            continue
        if not cr.selected_sku_id:
            continue
        hide_in, _ha, _hb = _flags(cr.selected_sku_id)
        if hide_in:
            continue
        main_by_path[path] = len(main_items)
        main_items.append([cr, qty, path, meta, []])

    # Аксессуары раскладываем по ближайшему главному компоненту-предку
    # (путь `1/S3/I4` → `1`): O(глубина), без квадратичного обхода.
    for acr, aqty, apath, akind, ameta in entries:
        if akind not in _ACCESSORY_KINDS or not acr.selected_sku_id:
            continue
        hide_in, _ha, _hb = _flags(acr.selected_sku_id)
        if hide_in:
            continue
        parent_path = apath.rsplit('/', 1)[0] if '/' in apath else ''
        while parent_path and parent_path not in main_by_path:
            parent_path = parent_path.rsplit('/', 1)[0] if '/' in parent_path else ''
        if not parent_path:
            continue
        main_items[main_by_path[parent_path]][4].append((acr, aqty, ameta))

    out = []
    for cr, qty, path, meta, acc_entries in main_items:
        sku = sku_map.get(cr.selected_sku_id)
        if sku is None:
            continue
        _hide_in, hide_article, hide_brand = _flags(sku.id)
        accessories = []
        for acr, aqty, ameta in acc_entries:
            asku = sku_map.get(acr.selected_sku_id)
            if asku is None:
                continue
            _ahide_in, ahide_article, ahide_brand = _flags(asku.id)
            accessories.append({
                'component_id': acr.id,
                'purpose': ameta.get('purpose') or '',
                'role_label': ameta.get('role_label') or ameta.get('role') or '',
                'thread_name': ameta.get('thread_name') or '',
                'article': '' if ahide_article else (asku.code or ''),
                'name': sku_name(
                    asku, hide_article=ahide_article, hide_brand=ahide_brand,
                ),
                'description': sku_description(
                    asku, hide_article=ahide_article, hide_brand=ahide_brand,
                ),
                'hide_article': ahide_article,
                'hide_brand': ahide_brand,
                'quantity': aqty,
            })
        et = et_map.get(cr.equipment_type_id)
        out.append({
            'component_id': cr.id,
            'equipment_type': et.name if et else '',
            'article': '' if hide_article else (sku.code or ''),
            'brand': '' if hide_brand else sku_brand_name(sku),
            'name': sku_name(
                sku, hide_article=hide_article, hide_brand=hide_brand,
            ),
            'description': sku_description(
                sku, hide_article=hide_article, hide_brand=hide_brand,
            ),
            'hide_article': hide_article,
            'hide_brand': hide_brand,
            'quantity': qty,
            'accessories': accessories,
        })
    return out


def _build_specifications(price_items, hidden_sku_ids, sku_flags=None):
    """Спецификации уникальных SKU (как в docx-КП), с учётом скрытия."""
    from sku.models import SKU

    flags = sku_flags or {}
    hidden_ids = set(hidden_sku_ids or ())
    sku_ids = {row.get('sku_id') for row in price_items or [] if row.get('sku_id')}
    sku_map = {
        s.id: s for s in SKU.objects.filter(pk__in=sku_ids)
        .select_related('brand', 'equipment_type')
    }
    seen = set()
    specs = []
    for row in price_items or []:
        sku_id = row.get('sku_id')
        if not sku_id or sku_id in seen:
            continue
        seen.add(sku_id)
        sku = sku_map.get(sku_id)
        if sku is None:
            continue
        f = flags.get(sku_id) or {}
        if f.get('hide_in') or sku_id in hidden_ids:
            continue
        hide_article = bool(f.get('hide_article'))
        hide_brand = bool(f.get('hide_brand'))
        rows = _extract_spec_rows(sku, [])
        if hide_article or hide_brand:
            # Где может всплыть бренд/артикул: отдельные строки «Бренд»/«Артикул»,
            # а также значения «Серия = RD - Artorq» (бренд в значении).
            drop_labels = (
                (_SPEC_ARTICLE_LABELS if hide_article else ())
                + (_SPEC_BRAND_LABELS if hide_brand else ())
            )
            rows = [
                r for r in rows
                if (r.get('label') or '').strip().lower() not in drop_labels
            ]
            rows = [
                {**r, 'value': _strip_tokens(
                    str(r.get('value') or ''), sku,
                    hide_article=hide_article, hide_brand=hide_brand,
                )}
                for r in rows
            ]
        specs.append({
            'sku_id': sku_id,
            'article': '' if hide_article else (sku.code or ''),
            'name': sku_name(sku, hide_article=hide_article, hide_brand=hide_brand),
            'description': sku_description(
                sku, hide_article=hide_article, hide_brand=hide_brand,
            ),
            'hide_article': hide_article,
            'hide_brand': hide_brand,
            'rows': rows,
        })
    return specs


# ── Сертификаты ─────────────────────────────────────────────────────────────

def _sanitize_filename(name):
    name = re.sub(r'[\\/*?:"<>|]', '_', name or '').strip()
    return name or 'certificate'


def _cert_docs_for_sku(sku):
    """Активные сертификаты серии SKU (CertDocMixin у model_line)."""
    src = getattr(sku, 'source_object', None)
    ml = getattr(src, 'model_line', None) if src is not None else None
    if ml is None or not hasattr(ml, 'cert_docs'):
        return []
    return list(
        ml.cert_docs.filter(is_active=True)
        .select_related('media_item', 'cert_variety')
    )


def _cert_public_info(cert, media):
    has_email = media.variants.filter(role='email').exists()
    variety = cert.cert_variety.name if cert.cert_variety else ''
    return {
        'cert_id': cert.id,
        'media_id': media.id,
        'name': cert.name or '',
        'code': cert.code or '',
        'variety': variety,
        'has_email': has_email,
    }


def _build_certificates(price_items, hidden_sku_ids, sku_flags=None):
    """Метаданные пакета сертификатов: уникальные SKU → сертификаты серии."""
    from sku.models import SKU

    flags = sku_flags or {}
    hidden_ids = set(hidden_sku_ids or ())
    sku_ids = {row.get('sku_id') for row in price_items or [] if row.get('sku_id')}
    sku_map = {
        s.id: s for s in SKU.objects.filter(pk__in=sku_ids).select_related('brand')
    }
    seen = set()
    groups = []
    for row in price_items or []:
        sku_id = row.get('sku_id')
        if not sku_id or sku_id in seen:
            continue
        seen.add(sku_id)
        sku = sku_map.get(sku_id)
        if sku is None:
            continue
        f = flags.get(sku_id) or {}
        if f.get('hide_in') or sku_id in hidden_ids:
            continue
        hide_article = bool(f.get('hide_article'))
        hide_brand = bool(f.get('hide_brand'))
        certs = []
        for cert in _cert_docs_for_sku(sku):
            media = getattr(cert, 'media_item', None)
            if media is None:
                continue
            certs.append(_cert_public_info(cert, media))
        groups.append({
            'sku_id': sku_id,
            'article': '' if hide_article else (sku.code or ''),
            'name': sku_name(sku, hide_article=hide_article, hide_brand=hide_brand),
            'hide_article': hide_article,
            'hide_brand': hide_brand,
            'certs': certs,
        })
    return groups


def _read_cert_bytes(media):
    """Байты файла сертификата: email-вариант PDF, иначе оригинал."""
    from storage_manager.services import file_service

    try:
        variant = media.variants.filter(role='email').first()
        if variant is not None:
            f = file_service.storage.open(variant.file_path, 'rb')
        elif media.media_file and media.media_file.name:
            f = media.media_file.open('rb')
        else:
            logger.warning(
                'Сертификат: у медиа #%s нет ни email-варианта, ни файла',
                getattr(media, 'pk', None),
            )
            return None
        try:
            return f.read()
        finally:
            try:
                f.close()
            except Exception:
                pass
    except Exception as exc:
        logger.warning(
            'Сертификат: не удалось прочитать файл медиа #%s: %s',
            getattr(media, 'pk', None), exc,
        )
        return None


def _cert_archive_name(cert, media):
    variety = (cert.cert_variety.name if cert.cert_variety else '') or 'Сертификат'
    code = (cert.code or '').strip()
    ext = 'pdf'
    variant = media.variants.filter(role='email').first()
    if variant is None:
        ext = getattr(media, 'file_extension', '') or 'pdf'
    base = f'{variety} {code}'.strip() or (cert.name or f'cert-{cert.id}')
    return _sanitize_filename(base) + f'.{ext}'


def build_quotation_certificates_zip(assembly, calculation=None):
    """ZIP с сертификатами (email-версии) для уникальных SKU калькуляции.

    Returns:
        dict: {'filename', 'bytes', 'files': [names], 'skipped': [names]}
    """
    from sku.models import SKU

    price_data = build_assembly_price(assembly, calculation=calculation)
    items = price_data.get('items') or []
    hidden_sku_ids = _hidden_sku_ids(items)
    sku_flags = _sku_quotation_flags(items)

    groups = _build_certificates(items, hidden_sku_ids, sku_flags)
    buf = io.BytesIO()
    files = []
    skipped = []
    used_names = set()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for group in groups:
            sku = SKU.objects.filter(pk=group['sku_id']).first()
            if sku is None:
                continue
            for cert in _cert_docs_for_sku(sku):
                media = getattr(cert, 'media_item', None)
                if media is None:
                    continue
                data = _read_cert_bytes(media)
                if not data:
                    skipped.append(cert.name or f'cert-{cert.id}')
                    continue
                name = _cert_archive_name(cert, media)
                if name in used_names:
                    base, dot, ext = name.rpartition('.')
                    counter = 2
                    while f'{base} ({counter}).{ext}' in used_names:
                        counter += 1
                    name = f'{base} ({counter}).{ext}'
                used_names.add(name)
                zf.writestr(name, data)
                files.append(name)

    filename = f'certificates_assembly_{assembly.id}.zip'
    return {
        'filename': filename,
        'bytes': buf.getvalue(),
        'files': files,
        'skipped': skipped,
    }


# ── Публичный API: предпросмотр КП ──────────────────────────────────────────

def build_assembly_quotation_preview(assembly, calculation=None, options=None):
    """Структура КП для попапа-предпросмотра.

    ``calculation`` — сохранённая ``PriceCalculation`` (необязательно);
    иначе берётся свежий расчёт цены. ``options`` — словарь чек-боксов
    окна настройки вида КП (см. ``OPTION_DEFS``).
    """
    from commercial.services.numbering import peek_quotation_number

    opts = dict(DEFAULT_OPTIONS)
    if options:
        opts.update(parse_options(options))

    price_data = build_assembly_price(assembly, calculation=calculation)
    price_items = price_data.get('items') or []
    global_hide_article = bool(opts.get('hide_article'))
    hidden_rows = _hidden_row_indexes(price_items, global_hide_article)
    hidden_sku_ids = _hidden_sku_ids(price_items, global_hide_article)
    sku_flags = _sku_quotation_flags(price_items, global_hide_article)
    currency_code = price_data.get('currency_code') or 'RUB'
    currency_symbol = price_data.get('currency_symbol') or '₽'

    sections = []
    if opts.get('table_composition'):
        sections.append('table_composition')
    if opts.get('compliance'):
        sections.append('compliance')
    if opts.get('descriptions'):
        sections.append('descriptions')
    if opts.get('specification'):
        sections.append('specification')
    if opts.get('certificates'):
        sections.append('certificates')

    return {
        'assembly_id': assembly.id,
        'assembly_name': assembly.name or f'Сборка #{assembly.id}',
        'calculation_id': price_data.get('calculation_id'),
        'number': peek_quotation_number(),
        'date': timezone.now().strftime('%d.%m.%Y'),
        'customer': '',
        'currency_code': currency_code,
        'currency_symbol': currency_symbol,
        'comment': price_data.get('comment') or '',
        'options': opts,
        'option_defs': _option_defs_payload(),
        'sections': sections,
        'table': _build_table(price_items, opts, hidden_rows) if opts.get('table_composition') else None,
        # Общий срок изготовления (максимум по строкам, в календарных днях)
        # выводится всегда, если у строк задан срок.
        'lead_time_total_days': price_data.get('lead_time_total_days'),
        'lead_time_total_label': price_data.get('lead_time_total_label') or '',
        'compliance': (
            _build_compliance(assembly, hidden_sku_ids, sku_flags)
            if opts.get('compliance') else None
        ),
        'descriptions': (
            _build_component_descriptions(assembly, hidden_sku_ids, sku_flags)
            if opts.get('descriptions') else None
        ),
        'specifications': (
            _build_specifications(price_items, hidden_sku_ids, sku_flags)
            if opts.get('specification') else None
        ),
        'certificates': (
            _build_certificates(price_items, hidden_sku_ids, sku_flags)
            if opts.get('certificates') else None
        ),
        'total': price_data.get('total'),
        'quote_price': price_data.get('quote_price'),
        'quote_price_effective': price_data.get('quote_price_effective'),
        'lines_count': price_data.get('lines_count'),
    }
