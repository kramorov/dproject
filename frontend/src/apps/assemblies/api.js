import api from '@/shared/api'

const B = '/configurator/assemblies'

export default {
  list(params = {}) { return api.get(`${B}/`, { params }) },
  get(id) { return api.get(`${B}/${id}/`) },
  create(data) { return api.post(`${B}/`, data) },
  update(id, data) { return api.patch(`${B}/${id}/`, data) },
  remove(id) { return api.delete(`${B}/${id}/`) },
  bulkDelete(ids) { return api.post(`${B}/bulk-delete/`, { ids }) },
  expand(id) { return api.post(`${B}/${id}/expand/`) },
  fork(id, data = {}) { return api.post(`${B}/${id}/fork/`, data) },
  fixate(id, data = {}) { return api.post(`${B}/${id}/fixate/`, data) },
  bom(id) { return api.get(`${B}/${id}/bom/`) },
  compliance(id) { return api.get(`${B}/${id}/compliance/`) },
  price(id, params = {}) { return api.get(`${B}/${id}/price/`, { params }) },
  savePriceCalculation(id, data) { return api.post(`${B}/${id}/price-calculations/`, data) },
  deletePriceCalculation(id, data) { return api.delete(`${B}/${id}/price-calculations/`, { data }) },
  priceSkuSearch(id, params = {}) { return api.get(`${B}/${id}/price/sku-search/`, { params }) },
  applyPrices(id, data) { return api.post(`${B}/${id}/price/apply/`, data) },
  priceDocument(id, data) { return api.post(`${B}/${id}/price-document/`, data) },
  complexDocuments(params = {}) { return api.get('/admin/prices/complex-documents/', { params }) },
  complexDocument(id) { return api.get(`/admin/prices/complex-documents/${id}/`) },
  saveComplexDocument(id, data) { return api.put(`/admin/prices/complex-documents/${id}/`, data) },
  postComplexDocument(id, data = {}) { return api.post(`/admin/prices/complex-documents/${id}/post/`, data) },
  unpostComplexDocument(id) { return api.post(`/admin/prices/complex-documents/${id}/unpost/`) },
  complexSkuSearch(q) { return api.get('/admin/prices/complex-documents/sku-search/', { params: { q } }) },
  toCart(id, data = {}) { return api.post(`${B}/${id}/to-cart/`, data) },
  quotation(id, params = {}) { return api.get(`${B}/${id}/quotation/`, { responseType: 'blob', params }) },
  quotationPreview(id, params = {}) { return api.get(`${B}/${id}/quotation/preview/`, { params }) },
  quotationCertificates(id, params = {}) { return api.get(`${B}/${id}/quotation/certificates/`, { responseType: 'blob', params }) },
  quotationUrl(id, params = {}) {
    const qs = new URLSearchParams(params || {}).toString()
    return `${B}/${id}/quotation/${qs ? `?${qs}` : ''}`
  },

  // Компоненты
  updateComponent(id, data) { return api.patch(`/configurator/components/${id}/requirements/`, data) },
  filterComponent(id) { return api.post(`/configurator/components/${id}/filter/`) },

  // Справочники
  compositionGroups() { return api.get('/ai-assistant/composition-groups/') },
}
