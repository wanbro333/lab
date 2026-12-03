import { request } from './client'

export const listItems = (filters = {}) =>
  request(`/inventory/items/?${new URLSearchParams(filters)}`)
export const createItem = (item) => request('/inventory/items/', { method: 'POST', body: item })
export const listStock = (filters) => request(`/inventory/stock/?${new URLSearchParams(filters)}`)
export const listLocations = () => request('/inventory/locations/')
export const recordInbound = (body) => request('/inventory/inbound/', { method: 'POST', body })
