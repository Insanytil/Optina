import { api } from '@/lib/api'
import type { Wallet, WalletPage } from '@/features/wallets/api'

export type TransactionType = 'expense' | 'income'
export interface Transaction {
  recurrence_id?: string | null
  id: string
  wallet_id: string
  category_id: string | null
  type: TransactionType
  kind: 'standard' | 'opening_balance' | 'transfer'
  amount: string
  date: string
  label: string
  note: string | null
  created_at: string
  updated_at: string
  /** Set when the entry comes from the bank: amount and date are locked. */
  bank_account_id?: string | null
  possible_duplicate?: boolean
  /** As sent by the bank (read-only). */
  bank_communication?: string | null
  counterparty_iban?: string | null
  /** Transfer legs share this id. */
  transfer_id?: string | null
  /** Wallet of the other leg of a transfer. */
  counterpart_wallet_id?: string | null
}

/** "BE71096123456769" → "BE71 0961 2345 6769". */
export const formatIban = (iban: string) => iban.replace(/(.{4})(?=.)/g, '$1 ')
export interface TransactionValues {
  wallet_id: string
  category_id: string | null
  type: TransactionType
  amount: string
  date: string
  label: string
  note: string | null
}
export interface TransactionFilters {
  wallet_id: string
  category_id: string
  type: string
  kind: string
  date_from: string
  date_to: string
  include_subcategories: boolean
  q?: string
  origin?: 'all' | 'recurring' | 'manual'
  /** Only entries without a category. */
  uncategorized?: boolean
}
export interface TransactionPage {
  items: Transaction[]
  /** Income minus expenses over every matching transaction. */
  net?: string
  pagination: {
    page: number
    page_size: number
    total: number
    total_pages: number
  }
}
export const transactionKeys = {
  all: ['transactions'] as const,
  page: (page: number, filters: TransactionFilters) =>
    ['transactions', page, filters] as const,
}
export const walletOptionsKey = ['wallets', 'options'] as const

export function listTransactions(
  page: number,
  filters: TransactionFilters,
  signal?: AbortSignal,
  pageSize = 20,
) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })
  for (const [key, value] of Object.entries(filters))
    if (value !== '') query.set(key, String(value))
  return api<TransactionPage>(`/transactions?${query}`, { signal })
}
function filterQuery(filters: TransactionFilters) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(filters))
    if (value !== '' && value !== undefined) query.set(key, String(value))
  return query
}
/** Direct download link: every movement matching the filters, as CSV. */
export const exportTransactionsUrl = (filters: TransactionFilters) =>
  `/api/transactions/export?${filterQuery(filters)}`
export function saveTransaction(values: TransactionValues, id?: string) {
  return api<Transaction>(id ? `/transactions/${id}` : '/transactions', {
    method: id ? 'PATCH' : 'POST',
    body: JSON.stringify(values),
  })
}
export function deleteTransaction(id: string) {
  return api<void>(`/transactions/${id}`, { method: 'DELETE' })
}
export async function loadWalletOptions(
  signal?: AbortSignal,
): Promise<Wallet[]> {
  const items: Wallet[] = []
  let page = 1
  while (true) {
    const result = await api<WalletPage>(
      `/wallets?page=${page}&page_size=100`,
      { signal },
    )
    items.push(...result.items)
    if (page >= result.pagination.total_pages) return items
    page++
  }
}
