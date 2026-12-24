"""
configurator/services/provenance.py

Происхождение требований компонента (provenance) — вычисляется на лету.

Для каждого параметра требования показывает, откуда взялось значение:
  - own        — own_requirements компонента (явное требование пользователя);
  - global     — null-source DerivationRule от global_requirements сборки
                 либо «сырое» глобальное требование сборки;
  - derivation — DerivationRule от выбранного предка (cascade_params):
                 product/own/global scope, тип-источник и поле, правило.

Снимок в БД не пишется: при чтении правила и глобальные требования
пересчитываются заново (решение пользователя: «вычислять на лету»).
"""
from __future__ import annotations

from typing import Optional

from assemblies.models import ComponentRequirement
from configurator.services.cascade import (
    component_source_context,
    resolve_derivation_params_detailed,
)


def build_requirement_sources(
    component: ComponentRequirement,
    cache: Optional[dict] = None,
) -> dict[str, dict]:
    """Собирает происхождение требований компонента.

    Приоритет (как в фильтре/резолвере): own > global > cascade (derivation).
    Возвращает {param_name: {value, source, detail}}.
    """
    if not component.equipment_type_id:
        return {}

    assembly = component.assembly
    global_reqs = (assembly.global_requirements or {}) if assembly else {}
    cg_id = assembly.composition_group_id if assembly else None
    out: dict[str, dict] = {}

    # 1. cascade_params (DerivationRule от предков) — самый низкий приоритет.
    cascade = component.cascade_params or {}
    if cascade:
        descriptors = _derivation_descriptors(component, global_reqs, cg_id, cache)
        for key, value in cascade.items():
            desc = descriptors.get(key)
            detail = dict(desc) if desc else {
                'rule_code': None,
                'note': 'активное правило не найдено',
            }
            out[key] = {
                'value': value,
                'source': 'derivation',
                'detail': detail,
            }

    # 2. Глобальные требования: null-source правила вычисляются на лету.
    #    Сначала «сырые» global_requirements (резолвер вливает их в effective),
    #    затем результаты null-source правил — они имеют приоритет (как в фильтре).
    for key_, value in global_reqs.items():
        if value is None:
            continue
        out[key_] = {
            'value': value,
            'source': 'global',
            'detail': {
                'source_type': None,
                'source_scope': 'global',
                'source_field': key_,
                'transform_mode': 'copy',
                'rule_code': None,
                'note': 'глобальное требование сборки',
            },
        }

    key = ('global', component.equipment_type_id, cg_id, id(assembly))
    if cache is not None and key in cache:
        g_params, g_sources = cache[key]
    else:
        try:
            g_params, g_sources = resolve_derivation_params_detailed(
                source_type=None,
                target_type=component.equipment_type,
                source_specs={},
                product_id=None,
                global_specs=global_reqs,
                own_specs={},
                composition_group_id=cg_id,
            )
        except Exception:
            g_params, g_sources = {}, {}
        if cache is not None:
            cache[key] = (g_params, g_sources)
    for key_, value in g_params.items():
        out[key_] = {
            'value': value,
            'source': 'global',
            'detail': dict(g_sources.get(key_) or {}),
        }

    own = component.own_requirements or {}

    # Точный id взрывозащиты — hint фильтра (как в _build_filter_params).
    exd_exact = global_reqs.get('exd_exact_id')
    if exd_exact is not None and 'exd_id' not in own:
        out['exd_id_exact'] = {
            'value': exd_exact,
            'source': 'global',
            'detail': {
                'source_type': None,
                'source_scope': 'global',
                'source_field': 'exd_exact_id',
                'transform_mode': 'copy',
                'rule_code': None,
            },
        }

    # 3. own_requirements — явное требование пользователя (высший приоритет).
    for key_, value in own.items():
        if value is None or value == '':
            continue
        out[key_] = {
            'value': value,
            'source': 'own',
            'detail': {'label': 'Задано в фильтре'},
        }

    return out


def _derivation_descriptors(component, global_reqs: dict, cg_id, cache=None):
    """Пересчитывает на лету правила предков → {param: descriptor}.

    Предки обходятся от корня к ближайшему: более глубокий родитель
    перекрывает результат корневого — как в recompute_all_derivations.
    Результаты кэшируются по (parent_id, target_type_id) внутри запроса.
    """
    cache_key = ('derivation', component.parent_id, component.equipment_type_id, cg_id)
    if cache is not None and cache_key in cache:
        return cache[cache_key]

    nodes_key = ('assembly_nodes', component.assembly_id)
    if cache is not None and nodes_key in cache:
        by_id = cache[nodes_key]
    else:
        nodes = list(
            component.assembly.components.select_related(
                'equipment_type', 'selected_sku',
            ).all()
        )
        by_id = {n.id: n for n in nodes}
        if cache is not None:
            cache[nodes_key] = by_id

    ancestors = []
    parent_id = component.parent_id
    while parent_id is not None:
        parent = by_id.get(parent_id)
        if parent is None:
            break
        ancestors.append(parent)
        parent_id = parent.parent_id
    ancestors.reverse()

    descriptors: dict[str, dict] = {}
    if not component.equipment_type_id:
        return descriptors
    for parent in ancestors:
        if not parent.equipment_type_id:
            continue
        if not (parent.selected_sku_id or (parent.selected_product_specs or {}).get('id') is not None):
            continue
        source_specs, product_id, own_specs = component_source_context(parent)
        try:
            _params, sources = resolve_derivation_params_detailed(
                source_type=parent.equipment_type,
                target_type=component.equipment_type,
                source_specs=source_specs,
                product_id=product_id,
                global_specs=global_reqs,
                own_specs=own_specs,
                composition_group_id=cg_id,
            )
        except Exception:
            continue
        parent_code = _parent_product_code(parent)
        for key, src in sources.items():
            desc = dict(src)
            desc['parent_code'] = parent_code
            descriptors[key] = desc
    if cache is not None:
        cache[cache_key] = descriptors
    return descriptors


def _parent_product_code(parent) -> str:
    """Артикул/код выбранного продукта родителя для подписи источника."""
    sku = getattr(parent, 'selected_sku', None)
    code = getattr(sku, 'code', None) if sku is not None else None
    if code:
        return str(code)
    specs = parent.selected_product_specs or {}
    for field in ('code', 'sku_code'):
        value = specs.get(field)
        if value:
            return str(value)
    return ''
