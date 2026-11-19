import { api, apiUpload } from './client'
import type { Contract, ContractDoc } from '../types'

export const CONTRACT_DOC_TYPES = ['Contract', 'Amendment', 'SLA', 'Quotation', 'Other'] as const
export type ContractInput = { ref: string; title: string; start: string; end: string; remarks: string }

export const listContracts = (vendorId: number) => api<Contract[]>(`/vendors/${vendorId}/contracts`)
export const createContract = (vendorId: number, c: ContractInput) => api<Contract>(`/vendors/${vendorId}/contracts`, { method: 'POST', body: c })
export const updateContract = (id: number, c: ContractInput, active: boolean) => api<Contract>(`/contracts/${id}`, { method: 'PATCH', body: { ...c, active } })
export const uploadContractDoc = (contractId: number, docType: string, file: File) => {
  const f = new FormData()
  f.append('doc_type', docType)
  f.append('file', file)
  return apiUpload<ContractDoc>(`/contracts/${contractId}/documents`, f)
}
export const deleteContract = (id: number) => api(`/contracts/${id}`, { method: 'DELETE' })
export const deleteContractDoc = (id: number) => api(`/contract-documents/${id}`, { method: 'DELETE' })
export const contractDocUrl = (id: number, download = false) => `/api/contract-documents/${id}/file${download ? '?download=1' : ''}`
