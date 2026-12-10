# client_requests/admin/request_goods_item_admin.py
from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from ..models import RequestGoodsItem


@admin.register(RequestGoodsItem)
class RequestGoodsItemAdmin(admin.ModelAdmin):
    list_display = ('request', 'sku', 'quantity', 'assembly', 'position')
    list_filter = ('request',)
    search_fields = ('request__code', 'sku__code', 'sku__name')
    list_editable = ('quantity', 'position')
    autocomplete_fields = ('request', 'sku', 'assembly')
    readonly_fields = ('created_at',)

    fieldsets = (
        (None, {
            'fields': ('request', 'sku', 'quantity', 'position'),
        }),
        (_('Источник'), {
            'fields': ('assembly',),
        }),
        (_('Служебное'), {
            'fields': ('created_at',),
        }),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('request', 'sku', 'assembly')
