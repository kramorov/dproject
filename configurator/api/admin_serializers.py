"""
configurator/api/admin_serializers.py

Сериализаторы для admin CRUD endpoints.
"""
from rest_framework import serializers
from core.models import EquipmentType
from configurator.models import (
    EquipmentTypeParameter,
    ParameterRule,
    ParameterBinding,
    DerivationRule,
    FittingPattern,
    FittingPatternItem,
    ModelFieldSnapshot,
    ParameterCatalog,
    SelectionRecommendation,
)


class ParameterRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = ParameterRule
        fields = '__all__'


class ParameterBindingSerializer(serializers.ModelSerializer):
    equipment_type_code = serializers.SerializerMethodField()
    rule_code = serializers.SerializerMethodField()

    class Meta:
        model = ParameterBinding
        fields = '__all__'

    def get_equipment_type_code(self, obj):
        return obj.equipment_type.code if obj.equipment_type else None

    def get_rule_code(self, obj):
        return obj.rule.code if obj.rule else None


class DerivationRuleSerializer(serializers.ModelSerializer):
    source_type_code = serializers.SerializerMethodField()
    target_type_code = serializers.SerializerMethodField()

    class Meta:
        model = DerivationRule
        fields = '__all__'

    def get_source_type_code(self, obj):
        return obj.source_type.code if obj.source_type else None

    def get_target_type_code(self, obj):
        return obj.target_type.code if obj.target_type else None

    def validate(self, attrs):
        source_type = attrs.get('source_type')
        scope = attrs.get('source_scope', 'product')
        mode = attrs.get('transform_mode', 'copy')
        if (
            source_type is None
            and scope in ('product', 'own')
            and mode in ('copy', 'map', 'function')
        ):
            raise serializers.ValidationError({
                'source_scope': (
                    'Правило без источника (source_type=null) может читать только '
                    'global или быть constant/switch.'
                ),
            })
        return attrs


class EquipmentTypeParameterSerializer(serializers.ModelSerializer):
    equipment_type_code = serializers.SerializerMethodField()
    rule_code = serializers.SerializerMethodField()

    class Meta:
        model = EquipmentTypeParameter
        fields = '__all__'

    def get_equipment_type_code(self, obj):
        return obj.equipment_type.code if obj.equipment_type else None

    def get_rule_code(self, obj):
        return obj.parameter_rule.code if obj.parameter_rule else None


class ModelFieldSnapshotSerializer(serializers.ModelSerializer):
    equipment_type_code = serializers.SerializerMethodField()

    class Meta:
        model = ModelFieldSnapshot
        fields = '__all__'

    def get_equipment_type_code(self, obj):
        return obj.equipment_type.code if obj.equipment_type else None


class ParameterCatalogSerializer(serializers.ModelSerializer):
    class Meta:
        model = ParameterCatalog
        fields = '__all__'


class FittingPatternSerializer(serializers.ModelSerializer):
    applies_to_code = serializers.SerializerMethodField()

    class Meta:
        model = FittingPattern
        fields = '__all__'

    def get_applies_to_code(self, obj):
        return obj.applies_to.code if obj.applies_to else None


class FittingPatternItemSerializer(serializers.ModelSerializer):
    equipment_type_code = serializers.SerializerMethodField()

    class Meta:
        model = FittingPatternItem
        fields = '__all__'

    def get_equipment_type_code(self, obj):
        return obj.equipment_type.code if obj.equipment_type else None


class EquipmentTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = EquipmentType
        fields = '__all__'


class SelectionRecommendationSerializer(serializers.ModelSerializer):
    source_type_code = serializers.SerializerMethodField()
    target_type_code = serializers.SerializerMethodField()

    class Meta:
        model = SelectionRecommendation
        fields = '__all__'

    def get_source_type_code(self, obj):
        return obj.source_type.code if obj.source_type else None

    def get_target_type_code(self, obj):
        return obj.target_type.code if obj.target_type else None

    def validate(self, attrs):
        source_type = attrs.get('source_type', getattr(self.instance, 'source_type', None))
        target_type = attrs.get('target_type', getattr(self.instance, 'target_type', None))
        if source_type is None and target_type is not None:
            qs = SelectionRecommendation.objects.filter(
                source_type__isnull=True, target_type=target_type
            )
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({
                    'source_type': 'Глобальная рекомендация (источник = «любой») для этого приёмника уже существует.'
                })
        return attrs
