import { api } from '@/lib/api'
import type { Transaction } from '@/features/transactions/api'

export interface Aspsp {
  name: string
  country: string
  logo: string | null
}
export interface BankAccount {
  id: string
  name: string
  iban: string | null
  currency: string
  wallet_id: string | null
  import_from: string | null
  bank_balance: string | null
  balance_at: string | null
  last_synced_at: string | null
  /** Bank balance minus wallet balance. */
  gap: string | null
}
export interface BankConnection {
  id: string
  aspsp_name: string
  aspsp_country: string
  status: 'pending' | 'active' | 'expired'
  valid_until: string | null
  accounts: BankAccount[]
}
export interface SyncResult {
  accounts: number
  imported: number
  matched: number
  to_review: number
  /** Accounts skipped because they were read less than 15 minutes ago. */
  recent: number
  errors: string[]
}

/** One sentence for the user after pressing the sync button. */
export function describeSync(result: SyncResult) {
  const parts: string[] = [...result.errors]
  if (result.accounts) {
    const added = result.imported + result.to_review
    parts.push(
      added || result.matched
        ? `${added} mouvement${added > 1 ? 's' : ''} importé${added > 1 ? 's' : ''}, ${result.matched} rapproché${result.matched > 1 ? 's' : ''}.`
        : 'Rien de nouveau à la banque.',
    )
  }
  if (result.recent)
    parts.push(
      'Déjà à jour : la banque a été interrogée il y a moins de 15 minutes.',
    )
  return parts.join(' ')
}
export interface InboxItem {
  transaction: Transaction
  candidates: Transaction[]
}
export interface CategoryRule {
  id: string
  pattern: string
  category_id: string
  applied: number
}

export const bankKeys = {
  all: ['banking'] as const,
  connections: ['banking', 'connections'] as const,
  aspsps: (country: string) => ['banking', 'aspsps', country] as const,
  inbox: (walletId?: string) =>
    ['banking', 'inbox', walletId ?? 'all'] as const,
  rules: ['banking', 'rules'] as const,
}

const post = <T>(path: string, body?: unknown, signal?: AbortSignal) =>
  api<T>(path, {
    method: 'POST',
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  })

/** Real banks can take minutes to page through years of history. */
const bankImportTimeout = () => AbortSignal.timeout(10 * 60_000)

export const loadAspsps = (country: string, signal?: AbortSignal) =>
  api<Aspsp[]>(`/banking/aspsps?country=${country}`, { signal })
export const loadConnections = (signal?: AbortSignal) =>
  api<BankConnection[]>('/banking/connections', { signal })
export const startConnection = (aspsp_name: string, country: string) =>
  post<{ url: string }>('/banking/connections', { aspsp_name, country })
export const renewConnection = (id: string) =>
  post<{ url: string }>(`/banking/connections/${id}/renew`)
export const completeConnection = (code: string, state: string) =>
  post<BankConnection>('/banking/connections/complete', { code, state })
export const deleteConnection = (id: string) =>
  api<void>(`/banking/connections/${id}`, { method: 'DELETE' })
export const linkAccount = (
  id: string,
  body: {
    wallet_id?: string
    new_wallet_name?: string
    import_from?: string
  },
) =>
  api<BankAccount>(`/banking/accounts/${id}/link`, {
    method: 'PUT',
    body: JSON.stringify(body),
    signal: bankImportTimeout(),
  })
export const unlinkAccount = (id: string) =>
  api<BankAccount>(`/banking/accounts/${id}/link`, { method: 'DELETE' })
export const adjustAccount = (id: string) =>
  post<Transaction>(`/banking/accounts/${id}/adjust`)
export const syncBanks = (force = false, account_id?: string) =>
  post<SyncResult>('/banking/sync', { force, account_id }, bankImportTimeout())
export const loadInbox = (walletId?: string, signal?: AbortSignal) =>
  api<InboxItem[]>(
    `/banking/inbox${walletId ? `?wallet_id=${walletId}` : ''}`,
    { signal },
  )
export const mergeTransaction = (id: string, into: string) =>
  post<Transaction>(`/banking/transactions/${id}/merge`, { into })
export const keepTransaction = (id: string) =>
  post<Transaction>(`/banking/transactions/${id}/keep`)
export const loadRules = (signal?: AbortSignal) =>
  api<CategoryRule[]>('/banking/rules', { signal })
export const addRule = (pattern: string, category_id: string) =>
  post<CategoryRule>('/banking/rules', { pattern, category_id })
export const deleteRule = (id: string) =>
  api<void>(`/banking/rules/${id}`, { method: 'DELETE' })

/** Days left before the consent ends; null when unknown. */
export function daysLeft(validUntil: string | null, now = Date.now()) {
  if (!validUntil) return null
  return Math.ceil((Date.parse(validUntil) - now) / 86400000)
}

/** A short word that probably names the merchant, for a rule suggestion. */
export function suggestPattern(label: string) {
  const words = label
    .toLowerCase()
    .split(/[^a-zà-ÿ0-9&']+/)
    .filter((word) => word.length >= 3 && !/^\d+$/.test(word))
  return words[0] ?? label.toLowerCase().trim().slice(0, 30)
}
