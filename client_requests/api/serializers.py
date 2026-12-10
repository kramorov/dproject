from rest_framework import serializers

from client_requests.models import (
    ClientRequest,
    ClientRequestItem,
    RequestItemType,
    RequestGoodsItem,
)


class RequestItemTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = RequestItemType
        fields = '__all__'


class ClientRequestSerializer(serializers.ModelSerializer):
    code = serializers.CharField(required=False, allow_blank=True)
    status_code = serializers.SerializerMethodField()

    class Meta:
        model = ClientRequest
        fields = '__all__'

    def get_status_code(self, obj):
        return obj.request_status.code if obj.request_status else None


class ClientRequestItemSerializer(serializers.ModelSerializer):
    item_type_code = serializers.SerializerMethodField()

    class Meta:
        model = ClientRequestItem
        fields = '__all__'

    def get_item_type_code(self, obj):
        return obj.item_type.symbolic_code if obj.item_type else None


class RequestGoodsItemSerializer(serializers.ModelSerializer):
    sku_code = serializers.SerializerMethodField()
    sku_name = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()

    class Meta:
        model = RequestGoodsItem
        fields = [
            'id', 'request', 'sku', 'sku_code', 'sku_name', 'price',
            'assembly', 'quantity', 'position', 'created_at',
        ]
        read_only_fields = ['id', 'created_at', 'price']

    def get_sku_code(self, obj):
        return obj.sku.code if obj.sku else None

    def get_sku_name(self, obj):
        return obj.sku.name if obj.sku else None

    def get_price(self, obj):
        if not obj.sku_id:
            return None
        try:
            from cart.serializers import _resolve_sku_price
            return _resolve_sku_price(obj.sku_id).get('price')
        except Exception:
            return None
