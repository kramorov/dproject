"""
configurator/api/serializers.py

Сериализаторы для AssemblyRequirements и ComponentRequirement.
"""
from rest_framework import serializers

from assemblies.models import (
    AssemblyRequirements,
    ComponentRequirement,
)
from configurator.services.provenance import build_requirement_sources


class ComponentRequirementSerializer(serializers.ModelSerializer):
    """Сериализатор ComponentRequirement."""

    equipment_type_code = serializers.SerializerMethodField()
    equipment_type_name = serializers.SerializerMethodField()
    composition_group_name = serializers.SerializerMethodField()
    assembly_ref_name = serializers.SerializerMethodField()
    group_type = serializers.SerializerMethodField()
    children = serializers.SerializerMethodField()
    requirement_sources = serializers.SerializerMethodField()

    class Meta:
        model = ComponentRequirement
        fields = [
            'id',
            'equipment_type',
            'equipment_type_code',
            'equipment_type_name',
            'composition_group_name',
            'assembly_ref_name',
            'group_type',
            'parent',
            'path',
            'level',
            'order',
            'included',
            'quantity',
            'assembly_ref',
            'own_requirements',
            'effective_requirements',
            'cascade_params',
            'requirement_sources',
            'filter_results',
            'selected_sku',
            'selected_product_specs',
            'accessory_meta',
            'status',
            'composition_group_node',
            'children',
        ]
        read_only_fields = [
            'id', 'effective_requirements', 'cascade_params',
            'requirement_sources',
            'filter_results', 'selected_sku',
            'selected_product_specs', 'accessory_meta',
            'path', 'level',
        ]

    def get_equipment_type_code(self, obj):
        return obj.equipment_type.code if obj.equipment_type else None

    def get_equipment_type_name(self, obj):
        return obj.equipment_type.name if obj.equipment_type else None

    def get_composition_group_name(self, obj):
        return obj.composition_group_node.name if obj.composition_group_node else None

    def get_assembly_ref_name(self, obj):
        if not obj.assembly_ref_id:
            return None
        return obj.assembly_ref.name or f'#{obj.assembly_ref_id}'

    def get_group_type(self, obj):
        if obj.group_type:
            return obj.group_type
        meta = obj.accessory_meta or {}
        if meta.get('group_type'):
            return meta['group_type']
        cg = obj.composition_group_node
        if cg and cg.group_type:
            return cg.group_type
        return 'optional'

    def get_children(self, obj):
        if hasattr(obj, '_prefetched_children'):
            children = obj._prefetched_children
        else:
            children = obj.children.all()
        return ComponentRequirementSerializer(
            children, many=True, context=self.context,
        ).data

    def get_requirement_sources(self, obj):
        """Происхождение требований компонента (вычисляется на лету)."""
        cache = self.context.setdefault('_requirement_sources_cache', {})
        return build_requirement_sources(obj, cache=cache)


class ComponentRequirementUpdateSerializer(serializers.ModelSerializer):
    """Сериализатор для обновления own_requirements."""

    class Meta:
        model = ComponentRequirement
        fields = ['own_requirements', 'status', 'included', 'quantity']


class AssemblyRequirementsSerializer(serializers.ModelSerializer):
    """Сериализатор AssemblyRequirements с деревом компонентов."""

    composition_group_code = serializers.SerializerMethodField()
    main_equipment_type_code = serializers.SerializerMethodField()
    components = serializers.SerializerMethodField()

    class Meta:
        model = AssemblyRequirements
        fields = [
            'id',
            'name',
            'composition_group',
            'composition_group_code',
            'main_equipment_type_code',
            'global_requirements',
            'status',
            'revision',
            'parent_assembly',
            'is_template',
            'requirement_version',
            'fixed_at',
            'fixation_comment',
            'fingerprint',
            'snapshot',
            'created_at',
            'updated_at',
            'components',
        ]
        read_only_fields = [
            'id', 'revision', 'parent_assembly',
            'fixed_at', 'created_at', 'updated_at',
        ]

    def get_composition_group_code(self, obj):
        return obj.composition_group.code if obj.composition_group else None

    def get_main_equipment_type_code(self, obj):
        cg = obj.composition_group
        if cg and cg.main_equipment_type:
            return cg.main_equipment_type.code
        return None

    def get_components(self, obj):
        roots = obj.components.filter(parent__isnull=True).order_by('order')
        return ComponentRequirementSerializer(roots, many=True).data


class AssemblyRequirementsCreateSerializer(serializers.Serializer):
    """Сериализатор для создания AssemblyRequirements."""

    composition_group_id = serializers.IntegerField()
    name = serializers.CharField(required=False, allow_blank=True, default='')
    global_requirements = serializers.JSONField(required=False, default=dict)
    requirement_version_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_composition_group_id(self, value):
        from ai_assistant.models import CompositionGroup
        if not CompositionGroup.objects.filter(id=value, is_active=True).exists():
            raise serializers.ValidationError(f"CompositionGroup id={value} not found or inactive")
        return value
