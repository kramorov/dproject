"""
configurator/services/model_introspection.py

Интроспекция Django-модели в плоский список полей (field_path).

Используется:
  - DerivationOptionsView (строгие селекторы «Field» для DerivationRule);
  - скрипт _introspect_model.py (CLI для наполнения ModelFieldSnapshot).

Логика «разматывает» модель через FK/OneToOne цепочки до MAX_DEPTH и
возвращает OrderedDict: {field_path: {field_type, depth, verbose_name, ...}}.
"""
from __future__ import annotations

from collections import OrderedDict

from django.db import models


SKIP_FIELD_NAMES = {
    'id', 'sorting_order', 'is_active', 'created_at', 'updated_at',
    'polymorphic_ctype', 'name', 'code', 'description', 'notes',
    'slug', 'uuid', 'image', 'image_thumb', 'image_preview',
    'created_by', 'updated_by', 'deleted_at', 'meta_title', 'meta_description',
    # Служебные/метаданные — не параметры подбора
    'tech_docs', 'cert_docs', 'image_gallery', 'images',
    'config_hash', 'is_deleted', 'content_type', 'equipment_type',
}

# Skip M2M and FK fields at depth >= 1 that are just metadata containers
SKIP_FK_TARGETS_DEEP = {'media_library', 'cert_doc', 'contenttypes'}
SKIP_FIELD_TYPES = {'AutoField', 'BigAutoField', 'UUIDField', 'DateTimeField', 'DateField', 'TimeField', 'FileField', 'ImageField', 'BinaryField'}
EXCLUDE_PREFIXES = ('_',)
MAX_DEPTH = 2


def infer_filter_type(ftype: str, fk_target: str = '') -> str:
    """Infer filter_type from Django field type."""
    if ftype == 'fk':
        if 'material' in fk_target.lower() or 'brand' in fk_target.lower():
            return 'choice'
        return 'exact'
    if ftype == 'm2m':
        return 'choice'
    if ftype in ('integer', 'positivesmallinteger', 'positiveinteger'):
        return 'gte'
    if ftype in ('decimal', 'float'):
        return 'gte'
    if ftype in ('boolean', 'bool'):
        return 'boolean'
    if ftype in ('char', 'text', 'textfield'):
        return 'icontains'
    if ftype == 'json':
        return 'icontains'
    return 'exact'


def infer_data_source(ftype: str, fk_target: str = '') -> str:
    """Infer data_source_type from Django field type."""
    if ftype == 'fk':
        return 'foreign_key'
    if ftype == 'm2m':
        return 'global_model'
    if ftype in ('integer', 'decimal', 'float', 'positivesmallinteger', 'positiveinteger'):
        return 'field_values'
    if ftype in ('boolean', 'bool'):
        return 'choices'
    if ftype in ('char', 'text', 'textfield', 'json'):
        return 'field_values'
    return 'field_values'


def should_skip_field(field):
    name = field.name
    if name in SKIP_FIELD_NAMES:
        return True
    if any(name.startswith(p) for p in EXCLUDE_PREFIXES):
        return True
    if type(field).__name__ in SKIP_FIELD_TYPES:
        return True
    if field.auto_created and name.endswith('_set'):
        return True
    return False


def _verbose(field):
    """Безопасно извлекает verbose_name (может быть lazy-translation)."""
    try:
        v = field.verbose_name
        return str(v) if v else ''
    except Exception:
        return ''


def _help(field):
    """Безопасно извлекает help_text (может быть lazy-translation или пустым)."""
    try:
        h = getattr(field, 'help_text', '') or ''
        return str(h)
    except Exception:
        return ''


def introspect_model(model_class, prefix='', depth=0, visited=None, max_depth=MAX_DEPTH):
    if visited is None:
        visited = set()
    if depth > max_depth:
        return OrderedDict()
    if model_class in visited:
        return OrderedDict()
    visited.add(model_class)
    result = OrderedDict()
    for field in model_class._meta.get_fields():
        if should_skip_field(field):
            continue
        param_name = f"{prefix}{field.name}"
        ftype = type(field).__name__
        if isinstance(field, (models.ForeignKey, models.OneToOneField)):
            target = f'{field.related_model._meta.app_label}.{field.related_model.__name__}'
            info = {'param_name': param_name, 'field_type': 'fk', 'source_model': f'{model_class._meta.app_label}.{model_class.__name__}', 'target_model': target, 'depth': depth}
            info['filter_type'] = infer_filter_type('fk', target)
            info['data_source_type'] = infer_data_source('fk', target)
            info['verbose_name'] = _verbose(field)
            info['help_text'] = _help(field)
            result[param_name] = info
            if depth < max_depth - 1:
                sub = introspect_model(field.related_model, f"{field.name}__", depth + 1, visited.copy(), max_depth)
                for n, i in sub.items():
                    if n not in result:
                        result[n] = i
                    else:
                        e = result[n]
                        e.setdefault('duplicates', [e.get('source_model', '?')]).append(i.get('source_model', '?'))
        elif isinstance(field, models.ManyToManyField):
            if depth >= 1 and field.related_model._meta.app_label in SKIP_FK_TARGETS_DEEP:
                continue
            target = f'{field.related_model._meta.app_label}.{field.related_model.__name__}'
            info = {'param_name': param_name, 'field_type': 'm2m', 'source_model': f'{model_class._meta.app_label}.{model_class.__name__}', 'target_model': target, 'depth': depth}
            info['filter_type'] = infer_filter_type('m2m', target)
            info['data_source_type'] = infer_data_source('m2m', target)
            info['verbose_name'] = _verbose(field)
            info['help_text'] = _help(field)
            result[param_name] = info
        elif isinstance(field, models.Field):
            info = {'param_name': param_name, 'field_type': ftype.lower().replace('field', ''), 'source_model': f'{model_class._meta.app_label}.{model_class.__name__}', 'depth': depth, 'null': field.null}
            info['filter_type'] = infer_filter_type(info['field_type'])
            info['data_source_type'] = infer_data_source(info['field_type'])
            info['verbose_name'] = _verbose(field)
            info['help_text'] = _help(field)
            result[param_name] = info
    return result
