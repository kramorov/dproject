# price/urls.py
from django.urls import path

from price.views.document_detail import (
    PriceDocumentItemView, PriceDocumentDetailView,
    PriceDocumentExportView, PriceDocumentImportView,
)
from price.views.document_journal import PriceDocumentListView
from price.views.complex_document import (
    ComplexPriceDocumentListView, ComplexPriceDocumentDetailView,
    ComplexPriceDocumentPostView, ComplexPriceSkuSearchView,
)
from price.views.price_catalog import PriceCatalogView
from price.views.price_filters import PriceFilterOptionsView
from price.views.price_snapshot import PriceSnapshotView
from price.views.ea_configurator import EaPowerSuppliesView, EaConfiguratorOptionsView, EaConfiguratorDocumentView

urlpatterns_admin = [
    path('', PriceCatalogView.as_view(), name='price_catalog'),
    path('filters/', PriceFilterOptionsView.as_view(), name='price_filter_options'),
    path('snapshot/', PriceSnapshotView.as_view(), name='price_snapshot'),

    # EA Price Configurator
    path('ea-configurator/power-supplies/', EaPowerSuppliesView.as_view(), name='ea_power_supplies'),
    path('ea-configurator/options/', EaConfiguratorOptionsView.as_view(), name='ea_configurator_options'),
    path('ea-configurator/documents/', EaConfiguratorDocumentView.as_view(), name='ea_configurator_docs'),
    path('ea-configurator/documents/<int:doc_id>/', EaConfiguratorDocumentView.as_view(), name='ea_configurator_doc_detail'),
    path('ea-configurator/create/', EaConfiguratorDocumentView.as_view(), name='ea_configurator_create'),
    path('ea-configurator/documents/<int:doc_id>/post/', EaConfiguratorDocumentView.as_view(), name='ea_configurator_post'),
    path('ea-configurator/documents/<int:doc_id>/unpost/', EaConfiguratorDocumentView.as_view(), name='ea_configurator_unpost'),
    path('ea-configurator/documents/<int:doc_id>/export/', EaConfiguratorDocumentView.as_view(), name='ea_configurator_export'),
    path('ea-configurator/documents/<int:doc_id>/import/', EaConfiguratorDocumentView.as_view(), name='ea_configurator_import'),
    path('ea-configurator/documents/<int:doc_id>/print/', EaConfiguratorDocumentView.as_view(), name='ea_configurator_print'),
    path('ea-configurator/documents/<int:doc_id>/fill/', EaConfiguratorDocumentView.as_view(), name='ea_configurator_fill'),

    # Documents
    path('documents/', PriceDocumentListView.as_view(), name='price_document_list'),
    path('documents/<int:pk>/', PriceDocumentDetailView.as_view(), name='price_document_detail'),
    path('documents/<int:pk>/apply/', PriceDocumentDetailView.as_view(), name='price_document_apply'),
    path('documents/<int:pk>/unapply/', PriceDocumentDetailView.as_view(), name='price_document_unapply'),
    path('documents/<int:pk>/reprices/', PriceDocumentDetailView.as_view(), name='price_document_reprices'),
    path('documents/<int:doc_id>/items/', PriceDocumentItemView.as_view(), name='price_document_items'),
    path('documents/<int:pk>/export/', PriceDocumentExportView.as_view(), name='price_document_export'),
    path('documents/<int:pk>/import/', PriceDocumentImportView.as_view(), name='price_document_import'),

    # Комплексные документы установки цен
    path('complex-documents/', ComplexPriceDocumentListView.as_view(), name='price_complex_document_list'),
    path('complex-documents/sku-search/', ComplexPriceSkuSearchView.as_view(), name='price_complex_document_sku_search'),
    path('complex-documents/<int:pk>/', ComplexPriceDocumentDetailView.as_view(), name='price_complex_document_detail'),
    path('complex-documents/<int:pk>/post/', ComplexPriceDocumentPostView.as_view(), {'action': 'post'}, name='price_complex_document_post'),
    path('complex-documents/<int:pk>/unpost/', ComplexPriceDocumentPostView.as_view(), {'action': 'unpost'}, name='price_complex_document_unpost'),
]

urlpatterns = urlpatterns_admin  # совместимость с include('price.urls')