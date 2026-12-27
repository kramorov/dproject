# price/views/complex_document.py
"""API комплексных документов установки цен (ComplexPriceDocument).

GET    /api/admin/prices/complex-documents/               — список (assembly_id, status, search)
GET    /api/admin/prices/complex-documents/<pk>/           — детали (шапка + строки + справочники)
PUT    /api/admin/prices/complex-documents/<pk>/           — «Записать» (шапка + строки, без проведения)
POST   /api/admin/prices/complex-documents/<pk>/post/      — «Провести» (сохранить и провести)
POST   /api/admin/prices/complex-documents/<pk>/unpost/    — отменить проведение
DELETE /api/admin/prices/complex-documents/<pk>/           — пометить на удаление
GET    /api/admin/prices/complex-documents/sku-search/     — поиск SKU для добавления строк
"""
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import SystemObjectPermission
from price.models import ComplexPriceDocument
from price.services import complex_document as service
from sku.models import SKU


def _int_param(value):
    if value in (None, ''):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f'Некорректный идентификатор: {value!r}')


class ComplexPriceDocumentListView(APIView):
    """GET /api/admin/prices/complex-documents/ — список комплексных документов."""

    permission_classes = [SystemObjectPermission]
    required_object = 'admin.prices'
    required_action = 'view'

    def get(self, request):
        try:
            assembly_id = _int_param(request.query_params.get('assembly_id'))
            limit = _int_param(request.query_params.get('limit')) or 50
            offset = _int_param(request.query_params.get('offset')) or 0
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        result = service.document_list(
            assembly_id=assembly_id,
            status=(request.query_params.get('status') or '').strip() or None,
            search=(request.query_params.get('search') or '').strip() or None,
            limit=limit,
            offset=offset,
        )
        return Response(result)


class ComplexPriceDocumentDetailView(APIView):
    """GET/PUT/DELETE /api/admin/prices/complex-documents/<pk>/."""

    permission_classes = [SystemObjectPermission]
    required_object = 'admin.prices'

    def get_permissions(self):
        self.required_action = 'edit' if self.request.method in ('PUT', 'DELETE') else 'view'
        return super().get_permissions()

    def _get_doc(self, pk):
        return (ComplexPriceDocument.objects
                .select_related('assembly', 'calculation')
                .filter(pk=pk)
                .first())

    def get(self, request, pk):
        doc = self._get_doc(pk)
        if doc is None:
            return Response({'error': 'Документ не найден'},
                            status=status.HTTP_404_NOT_FOUND)
        return Response(service.serialize_document(doc))

    def put(self, request, pk):
        doc = self._get_doc(pk)
        if doc is None:
            return Response({'error': 'Документ не найден'},
                            status=status.HTTP_404_NOT_FOUND)
        try:
            service.save_document(doc, request.data)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        doc.refresh_from_db()
        return Response(service.serialize_document(doc))

    def delete(self, request, pk):
        doc = self._get_doc(pk)
        if doc is None:
            return Response({'error': 'Документ не найден'},
                            status=status.HTTP_404_NOT_FOUND)
        doc.mark_deleted()
        return Response({'success': True, 'status': doc.status})


class ComplexPriceDocumentPostView(APIView):
    """POST .../<pk>/post/ — провести; .../<pk>/unpost/ — отменить проведение."""

    permission_classes = [SystemObjectPermission]
    required_object = 'admin.prices'
    required_action = 'edit'

    def post(self, request, pk, action):
        doc = (ComplexPriceDocument.objects
               .select_related('assembly', 'calculation')
               .filter(pk=pk).first())
        if doc is None:
            return Response({'error': 'Документ не найден'},
                            status=status.HTTP_404_NOT_FOUND)
        try:
            if action == 'unpost':
                service.unpost_document(doc)
            else:
                service.post_document(doc, request.data or None)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        doc.refresh_from_db()
        return Response(service.serialize_document(doc))


class ComplexPriceSkuSearchView(APIView):
    """GET .../sku-search/?q= — поиск SKU по коду/названию для добавления строк."""

    permission_classes = [SystemObjectPermission]
    required_object = 'admin.prices'
    required_action = 'view'

    def get(self, request):
        q = (request.query_params.get('q') or '').strip()
        if not q:
            return Response({'results': []})
        qs = (SKU.objects
              .filter(is_active=True)
              .filter(Q(code__icontains=q) | Q(name__icontains=q))
              .order_by('code')[:20])
        return Response({'results': [
            {'id': s.id, 'code': s.code, 'name': s.name}
            for s in qs
        ]})
