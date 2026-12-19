import { useEffect, useRef, useState } from 'react'
import { Link } from '@tanstack/react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, TriangleAlert } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { transactionKeys } from '@/features/transactions/api'
import { formatBalance, walletKeys } from '@/features/wallets/api'
import { cn } from 'cn'
import {
  adjustAccount,
  bankKeys,
  daysLeft,
  describeSync,
  loadConnections,
  loadInbox,
  renewConnection,
  syncBanks,
} from './api'

function useConnections() {
  return useQuery({
    queryKey: bankKeys.connections,
    queryFn: ({ signal }) => loadConnections(signal),
    staleTime: 60_000,
  })
}

function useRefreshAll() {
  const client = useQueryClient()
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: bankKeys.all }),
      client.invalidateQueries({ queryKey: walletKeys.all }),
      client.invalidateQueries({ queryKey: transactionKeys.all }),
    ])
}

/** Syncs once when the app opens; the server skips accounts synced < 6 h ago. */
export function useSyncOnOpen() {
  const refresh = useRefreshAll()
  const done = useRef(false)
  const { mutate } = useMutation({
    mutationFn: () => syncBanks(false),
    onSuccess: (result) => {
      if (result.accounts) void refresh()
    },
  })
  useEffect(() => {
    if (done.current) return
    done.current = true
    mutate()
  }, [mutate])
}

/** Warns a week before a bank consent ends, and once it has. */
export function BankExpiryBanner() {
  const connections = useConnections()
  const renew = useMutation({
    mutationFn: renewConnection,
    onSuccess: ({ url }) => window.location.assign(url),
  })
  const ending = (connections.data ?? []).filter((c) => {
    const left = daysLeft(c.valid_until)
    return c.status === 'expired' || (left !== null && left <= 7)
  })
  if (!ending.length) return null
  return (
    <div className="mb-4 grid gap-2">
      {ending.map((c) => {
        const left = daysLeft(c.valid_until) ?? 0
        const expired = c.status === 'expired' || left <= 0
        return (
          <div
            key={c.id}
            role="status"
            className={cn(
              'flex flex-wrap items-center gap-3 rounded-lg border px-4 py-2 text-sm',
              expired
                ? 'border-rose-500/40 bg-rose-500/10'
                : 'border-amber-500/40 bg-amber-500/10',
            )}
          >
            <TriangleAlert className="size-4 shrink-0" aria-hidden="true" />
            <span className="flex-1">
              {expired
                ? `L’accord avec ${c.aspsp_name} a expiré : plus rien n’est synchronisé.`
                : `L’accord avec ${c.aspsp_name} expire dans ${left} jour${left > 1 ? 's' : ''}.`}
            </span>
            <Button
              size="sm"
              disabled={renew.isPending}
              onClick={() => renew.mutate(c.id)}
            >
              Renouveler
            </Button>
          </div>
        )
      })}
    </div>
  )
}

/** On a wallet page: bank sync state, balance gap and what waits to be sorted. */
export function WalletBankStrip({ walletId }: { walletId: string }) {
  const connections = useConnections()
  const refresh = useRefreshAll()
  const account = connections.data
    ?.flatMap((c) => c.accounts)
    .find((a) => a.wallet_id === walletId)
  const inbox = useQuery({
    queryKey: bankKeys.inbox(walletId),
    queryFn: ({ signal }) => loadInbox(walletId, signal),
    enabled: !!account,
  })
  const [notice, setNotice] = useState('')
  const sync = useMutation({
    mutationFn: () => syncBanks(true, account!.id),
    onSuccess: async (result) => {
      setNotice(describeSync(result))
      await refresh()
    },
  })
  const adjust = useMutation({
    mutationFn: () => adjustAccount(account!.id),
    onSuccess: refresh,
  })
  if (!account) return null
  const gap = Number(account.gap ?? 0)
  const waiting = inbox.data?.length ?? 0
  return (
    <div className="grid gap-2 text-xs">
      <div className="flex items-center gap-2 text-muted-foreground">
        <span className="min-w-0 flex-1 truncate">
          {account.last_synced_at
            ? `Banque synchronisée le ${new Date(account.last_synced_at).toLocaleString('fr-BE', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}`
            : 'Pas encore synchronisé'}
        </span>
        <Button
          size="icon-sm"
          variant="ghost"
          aria-label="Synchroniser avec la banque"
          disabled={sync.isPending}
          onClick={() => sync.mutate()}
        >
          <RefreshCw
            className={cn(sync.isPending && 'animate-spin')}
            aria-hidden="true"
          />
        </Button>
      </div>
      {Math.abs(gap) >= 0.01 && (
        <div className="flex items-center gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-2 py-1.5">
          <span className="flex-1">
            Écart de {formatBalance(Math.abs(gap).toFixed(2))} € avec la banque
          </span>
          <Button
            size="sm"
            variant="outline"
            className="h-6 px-2 text-xs"
            disabled={adjust.isPending}
            onClick={() => adjust.mutate()}
          >
            Ajuster
          </Button>
        </div>
      )}
      {waiting > 0 && (
        <Link
          to="/banks"
          search={{}}
          className="rounded-md border px-2 py-1.5 hover:bg-muted"
        >
          {waiting} mouvement{waiting > 1 ? 's' : ''} à classer →
        </Link>
      )}
      {notice && !sync.isPending && (
        <p role="status" className="text-muted-foreground">
          {notice}
        </p>
      )}
      {(sync.error ?? adjust.error) && (
        <p role="alert" className="text-destructive">
          {(sync.error ?? adjust.error)?.message}
        </p>
      )}
    </div>
  )
}
