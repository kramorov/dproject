# configurator/urls.py
from django.urls import path

from rest_framework.routers import DefaultRouter

from configurator.api.views import (
    AssemblyListView,
    AssemblyDetailView,
    AssemblyBulkDeleteView,
    AssemblyComplianceView,
    AssemblyPriceView,
    AssemblyPriceCalculationView,
    AssemblyPriceApplyView,
    AssemblyPriceDocumentView,
    AssemblyPriceSkuSearchView,
    AssemblyExpandView,
    AssemblyRecomputeDerivationsView,
    AssemblyBomView,
    AssemblyForkView,
    AssemblyFixateView,
    AssemblyToCartView,
    AssemblyQuotationView,
    AssemblyQuotationPreviewView,
    AssemblyQuotationCertificatesView,
    AssemblyToRequestView,
    AssemblyAddModuleView,
    ComponentDetailView,
    ComponentRequirementsView,
    ComponentFilterView,
    ComponentSelectView,
    FilterSchemaView,
    DerivationOptionsView,
    DerivationValueOptionsView,
    IpOptionsView,
    RecommendationView,
)
from configurator.api.admin_views import (
    ParameterRuleViewSet,
    ParameterBindingViewSet,
    DerivationRuleViewSet,
    EquipmentTypeParameterViewSet,
    FittingPatternViewSet,
    FittingPatternItemViewSet,
    EquipmentTypeViewSet,
    ModelFieldSnapshotViewSet,
    ParameterCatalogViewSet,
    SelectionRecommendationViewSet,
)

urlpatterns = [
    # Assemblies
    path('assemblies/', AssemblyListView.as_view(), name='configurator_assembly_list'),
    path('assemblies/bulk-delete/', AssemblyBulkDeleteView.as_view(), name='configurator_assembly_bulk_delete'),
    path('assemblies/<int:pk>/', AssemblyDetailView.as_view(), name='configurator_assembly_detail'),
    path('assemblies/<int:pk>/compliance/', AssemblyComplianceView.as_view(), name='configurator_assembly_compliance'),
    path('assemblies/<int:pk>/price/', AssemblyPriceView.as_view(), name='configurator_assembly_price'),
    path('assemblies/<int:pk>/price-calculations/', AssemblyPriceCalculationView.as_view(), name='configurator_assembly_price_calculations'),
    path('assemblies/<int:pk>/price/apply/', AssemblyPriceApplyView.as_view(), name='configurator_assembly_price_apply'),
    path('assemblies/<int:pk>/price-document/', AssemblyPriceDocumentView.as_view(), name='configurator_assembly_price_document'),
    path('assemblies/<int:pk>/price/sku-search/', AssemblyPriceSkuSearchView.as_view(), name='configurator_assembly_price_sku_search'),
    path('assemblies/<int:pk>/expand/', AssemblyExpandView.as_view(), name='configurator_assembly_expand'),
    path('assemblies/<int:pk>/recompute-derivations/', AssemblyRecomputeDerivationsView.as_view(), name='configurator_assembly_recompute_derivations'),
    path('assemblies/<int:pk>/bom/', AssemblyBomView.as_view(), name='configurator_assembly_bom'),
    path('assemblies/<int:pk>/fork/', AssemblyForkView.as_view(), name='configurator_assembly_fork'),
    path('assemblies/<int:pk>/fixate/', AssemblyFixateView.as_view(), name='configurator_assembly_fixate'),
    path('assemblies/<int:pk>/to-cart/', AssemblyToCartView.as_view(), name='configurator_assembly_to_cart'),
    path('assemblies/<int:pk>/quotation/', AssemblyQuotationView.as_view(), name='configurator_assembly_quotation'),
    path('assemblies/<int:pk>/quotation/preview/', AssemblyQuotationPreviewView.as_view(), name='configurator_assembly_quotation_preview'),
    path('assemblies/<int:pk>/quotation/certificates/', AssemblyQuotationCertificatesView.as_view(), name='configurator_assembly_quotation_certificates'),
    path('assemblies/<int:pk>/to-request/', AssemblyToRequestView.as_view(), name='configurator_assembly_to_request'),
    path('assemblies/<int:pk>/add-module/', AssemblyAddModuleView.as_view(), name='configurator_assembly_add_module'),

    # Components
    path('components/<int:pk>/', ComponentDetailView.as_view(), name='configurator_component_detail'),
    path('components/<int:pk>/requirements/', ComponentRequirementsView.as_view(), name='configurator_component_requirements'),
    path('components/<int:pk>/filter/', ComponentFilterView.as_view(), name='configurator_component_filter'),
    path('components/<int:pk>/select/', ComponentSelectView.as_view(), name='configurator_component_select'),

    # Schema
    path('equipment-types/<int:pk>/filter-schema/', FilterSchemaView.as_view(), name='configurator_filter_schema'),
    path('derivation-options/', DerivationOptionsView.as_view(), name='configurator_derivation_options'),
    path('derivation-value-options/', DerivationValueOptionsView.as_view(), name='configurator_derivation_value_options'),
    path('ip-options/', IpOptionsView.as_view(), name='configurator_ip_options'),
    path('recommendation/', RecommendationView.as_view(), name='configurator_recommendation'),
]

# ── Admin CRUD ──
router = DefaultRouter()
router.register(r'admin/parameter-rules', ParameterRuleViewSet, basename='admin_parameter_rule')
router.register(r'admin/parameter-bindings', ParameterBindingViewSet, basename='admin_parameter_binding')
router.register(r'admin/derivation-rules', DerivationRuleViewSet, basename='admin_derivation_rule')
router.register(r'admin/equipment-type-parameters', EquipmentTypeParameterViewSet, basename='admin_equipment_type_parameter')
router.register(r'admin/field-snapshots', ModelFieldSnapshotViewSet, basename='admin_field_snapshot')
router.register(r'admin/parameter-catalog', ParameterCatalogViewSet, basename='admin_parameter_catalog')
router.register(r'admin/fitting-patterns', FittingPatternViewSet, basename='admin_fitting_pattern')
router.register(r'admin/fitting-pattern-items', FittingPatternItemViewSet, basename='admin_fitting_pattern_item')
router.register(r'admin/equipment-types', EquipmentTypeViewSet, basename='admin_equipment_type')
router.register(r'admin/selection-recommendations', SelectionRecommendationViewSet, basename='admin_selection_recommendation')
urlpatterns += router.urls
