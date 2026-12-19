import { api } from '@/lib/api'
import type { Transaction } from '@/features/transactions/api'

export interface Transfer {
  id: string
  amount: string
  label: string
  note: string | null
  outgoing: Transaction
  incoming: Transaction
}
export interface TransferValues {
  amount: string
  date: string
  label: string
  note: string | null
}
export interface NewTransferValues extends TransferValues {
  from_wallet_id: string
  to_wallet_id: string
}
/** Pair with an existing movement, or create the other leg in a wallet. */
export type TransferLinkTarget =
  { counterpart_id: string } | { wallet_id: string }

export const transferKeys = {
  all: ['transfers'] as const,
  detail: (id: string) => ['transfers', id] as const,
  candidates: (transactionId: string) =>
    ['transfers', 'candidates', transactionId] as const,
}

export const loadTransfer = (id: string, signal?: AbortSignal) =>
  api<Transfer>(`/transfers/${id}`, { signal })
export const createTransfer = (values: NewTransferValues) =>
  api<Transfer>('/transfers', { method: 'POST', body: JSON.stringify(values) })
export const updateTransfer = (id: string, values: TransferValues) =>
  api<Transfer>(`/transfers/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(values),
  })
export const deleteTransfer = (id: string) =>
  api<void>(`/transfers/${id}`, { method: 'DELETE' })
export const loadTransferCandidates = (
  transactionId: string,
  signal?: AbortSignal,
) =>
  api<Transaction[]>(`/transfers/candidates?transaction_id=${transactionId}`, {
    signal,
  })
export const linkTransfer = (
  transactionId: string,
  target: TransferLinkTarget,
) =>
  api<Transfer>('/transfers/link', {
    method: 'POST',
    body: JSON.stringify({ transaction_id: transactionId, ...target }),
  })
