import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeftRight, Inbox } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { categoryKeys, loadCategoryTree } from '@/features/categories/api'
import { CategorySearch } from '@/features/categories/category-search'
import { saveTransaction, transactionKeys } from '@/features/transactions/api'
import type { Transaction } from '@/features/transactions/api'
import { formatBalance, walletKeys } from '@/features/wallets/api'
import { LinkTransferDialog } from '@/features/transfers/transfer-dialogs'
import { canBecomeTransfer } from '@/features/transfers/transfer-model'
import { cn } from 'cn'
import {
  addRule,
  bankKeys,
  keepTransaction,
  loadInbox,
  mergeTransaction,
  suggestPattern,
} from './api'

const shortDate = (iso: string) => iso.split('-').reverse().join('/')
const signed = (t: Transaction) =>
  `${t.type === 'income' ? '+' : '−'}${formatBalance(t.amount)}`

/** Imported entries waiting for a category, or that may be duplicates. */
export function ReviewInbox({ walletId }: { walletId?: string }) {
  const client = useQueryClient()
  const inbox = useQuery({
    queryKey: bankKeys.inbox(walletId),
    queryFn: ({ signal }) => loadInbox(walletId, signal),
  })
  const categories = useQuery({
    queryKey: categoryKeys.tree,
    queryFn: ({ signal }) => loadCategoryTree(signal),
  })
  const [suggestion, setSuggestion] = useState<{
    pattern: string
    categoryId: string
    name: string
  } | null>(null)
  const [notice, setNotice] = useState('')
  const [linking, setLinking] = useState<Transaction | null>(null)
  const refresh = () =>
    Promise.all([
      client.invalidateQueries({ queryKey: bankKeys.all }),
      client.invalidateQueries({ queryKey: transactionKeys.all }),
      client.invalidateQueries({ queryKey: walletKeys.all }),
    ])
  const classify = useMutation({
    mutationFn: ({ t, categoryId }: { t: Transaction; categoryId: string }) =>
      saveTransaction(
        {
          wallet_id: t.wallet_id,
          category_id: categoryId,
          type: t.type,
          amount: t.amount,
          date: t.date,
          label: t.label,
          note: t.note,
        },
        t.id,
      ),
    onSuccess: async (_saved, { t, categoryId }) => {
      const name = categories.data?.find((c) => c.id === categoryId)?.name ?? ''
      setSuggestion({ pattern: suggestPattern(t.label), categoryId, name })
      await refresh()
    },
  })
  const rule = useMutation({
    mutationFn: () => addRule(suggestion!.pattern, suggestion!.categoryId),
    onSuccess: async (created) => {
      setSuggestion(null)
      setNotice(
        `Règle créée${created.applied ? ` et appliquée à ${created.applied} autre(s) mouvement(s)` : ''}.`,
      )
      await refresh()
    },
  })
  const merge = useMutation({
    mutationFn: ({ id, into }: { id: string; into: string }) =>
      mergeTransaction(id, into),
    onSuccess: refresh,
  })
  const keep = useMutation({ mutationFn: keepTransaction, onSuccess: refresh })
  const error = classify.error ?? rule.error ?? merge.error ?? keep.error

  if (!inbox.data?.length && !suggestion && !notice) return null
  return (
    <section
      aria-labelledby="inbox-title"
      className="rounded-xl border border-amber-500/40 bg-card"
    >
      <h2
        id="inbox-title"
        className="flex items-center gap-2 border-b px-4 py-3 font-medium"
      >
        <Inbox className="size-4 text-amber-600" aria-hidden="true" />À classer
        <span className="rounded-full bg-muted px-2 text-xs tabular-nums">
          {inbox.data?.length ?? 0}
        </span>
      </h2>
      {suggestion && (
        <div className="flex flex-wrap items-center gap-2 border-b bg-muted/40 px-4 py-2 text-sm">
          <span>
            Toujours classer les libellés contenant
            <input
              aria-label="Mot à reconnaître"
              className="mx-1 w-32 rounded border bg-background px-1.5 py-0.5"
              value={suggestion.pattern}
              onChange={(event) =>
                setSuggestion({ ...suggestion, pattern: event.target.value })
              }
            />
            en <b>{suggestion.name}</b> ?
          </span>
          <Button
            size="sm"
            disabled={rule.isPending || suggestion.pattern.trim().length < 2}
            onClick={() => rule.mutate()}
          >
            Créer la règle
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setSuggestion(null)}>
            Non merci
          </Button>
        </div>
      )}
      <p
        role="status"
        className={notice ? 'border-b px-4 py-2 text-sm' : 'sr-only'}
      >
        {notice}
      </p>
      {error && (
        <p role="alert" className="border-b px-4 py-2 text-sm text-destructive">
          {error.message}
        </p>
      )}
      <ul className="max-h-96 divide-y overflow-y-auto">
        {inbox.data?.map(({ transaction: t, candidates }) => (
          <li key={t.id} className="grid gap-2 px-4 py-3 text-sm">
            <div className="flex items-center gap-3">
              <span className="w-12 shrink-0 text-xs text-muted-foreground tabular-nums">
                {shortDate(t.date)}
              </span>
              <span className="grid min-w-0 flex-1">
                <span className="truncate font-medium">{t.label}</span>
                {t.bank_communication && (
                  <span className="truncate text-xs text-muted-foreground">
                    {t.bank_communication}
                  </span>
                )}
              </span>
              <span
                className={cn(
                  'shrink-0 tabular-nums',
                  t.type === 'income' &&
                    'text-emerald-600 dark:text-emerald-400',
                )}
              >
                {signed(t)}
              </span>
            </div>
            {candidates.length > 0 ? (
              <div className="grid gap-1 rounded-lg bg-muted/40 p-2">
                <p className="text-xs text-muted-foreground">
                  Ressemble à ce que vous aviez déjà :
                </p>
                {candidates.map((c) => (
                  <div key={c.id} className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate">
                      {shortDate(c.date)} · {c.label} · {signed(c)}
                    </span>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={merge.isPending}
                      onClick={() => merge.mutate({ id: t.id, into: c.id })}
                    >
                      C’est le même
                    </Button>
                  </div>
                ))}
                <Button
                  size="sm"
                  variant="ghost"
                  className="justify-self-start"
                  disabled={keep.isPending}
                  onClick={() => keep.mutate(t.id)}
                >
                  Garder les deux
                </Button>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-2 sm:ml-15">
                <div className="w-full sm:w-72">
                  <CategorySearch
                    id={`inbox-category-${t.id}`}
                    value=""
                    disabled={classify.isPending}
                    placeholder="Choisir une catégorie"
                    categories={categories.data ?? []}
                    onChange={(categoryId) => {
                      if (categoryId) classify.mutate({ t, categoryId })
                    }}
                  />
                </div>
                {canBecomeTransfer(t) && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => setLinking(t)}
                  >
                    <ArrowLeftRight aria-hidden="true" />
                    C’est un virement
                  </Button>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
      {linking && (
        <LinkTransferDialog
          transaction={linking}
          onClose={() => setLinking(null)}
          onLinked={() => {
            setLinking(null)
            setNotice('Le mouvement est devenu un virement.')
          }}
        />
      )}
    </section>
  )
}
