"""Групповое удаление сборок (админ-страница /admin/assemblies)."""
from django.db import transaction

from assemblies.models import AssemblyRequirements


@transaction.atomic
def delete_assemblies(ids) -> dict:
    """Удалить сборки по списку id.

    Компоненты удаляются каскадом (ComponentRequirement.assembly → CASCADE),
    внешние ссылки (CartItem, RequestGoodsItem, assembly_ref и т.п.) — SET_NULL.
    Возвращает количество фактически удалённых сборок.
    """
    qs = AssemblyRequirements.objects.filter(pk__in=ids)
    deleted = qs.count()
    qs.delete()
    return {'deleted': deleted}
