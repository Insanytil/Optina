import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowLeftRight, LoaderCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  loadWalletOptions,
  walletOptionsKey,
} from '@/features/transactions/api'
import type { Transaction } from '@/features/transactions/api'
import { formatBalance } from '@/features/wallets/api'
import type { Wallet } from '@/features/wallets/api'
import { cn } from 'cn'
import {
  deleteTransfer,
  linkTransfer,
  loadTransfer,
  loadTransferCandidates,
  transferKeys,
} from './api'
import type { Transfer } from './api'
import { TransferForm, useTransferRefresh } from './transfer-form'

const shortDate = (iso: string) => iso.split('-').reverse().join('/')
const signed = (t: Transaction) =>
  `${t.type === 'income' ? '+' : '−'}${formatBalance(t.amount)}`
const selectClass =
  'h-9 min-w-0 rounded-lg border border-input bg-background px-2 text-sm disabled:opacity-50'

function useWallets(enabled = true) {
  return useQuery({
    queryKey: walletOptionsKey,
    queryFn: ({ signal }) => loadWalletOptions(signal),
    enabled,
  })
}

function NeedsTwoWallets() {
  return (
    <p className="text-sm">
      Il faut au moins deux portefeuilles pour faire un virement.{' '}
      <Link to="/wallets" className="underline">
        Créer un portefeuille
      </Link>
    </p>
  )
}

function Loading({
  query,
}: {
  query: { isError: boolean; error: Error | null; refetch: () => unknown }
}) {
  return query.isError ? (
    <div className="space-y-3">
      <p role="alert" className="text-sm text-destructive">
        {query.error?.message}
      </p>
      <Button variant="outline" onClick={() => void query.refetch()}>
        Réessayer
      </Button>
    </div>
  ) : (
    <p role="status">Chargement…</p>
  )
}

/** "Virement" button and its new-transfer dialog. */
export function TransferButton({
  walletId,
  className,
  compact = false,
  onDone,
}: {
  walletId?: string
  className?: string
  /** Icon only until wide screens, for crowded toolbars. */
  compact?: boolean
  onDone?: (message: string) => void
}) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const wallets = useWallets(open)
  return (
    <>
      <Button
        variant="outline"
        className={className}
        aria-label={compact ? 'Nouveau virement' : undefined}
        title={compact ? 'Nouveau virement' : undefined}
        onClick={() => setOpen(true)}
      >
        <ArrowLeftRight aria-hidden="true" />
        <span className={compact ? 'hidden 2xl:inline' : undefined}>
          Virement
        </span>
      </Button>
      <Dialog
        open={open}
        onOpenChange={(value) => {
          if (!busy) setOpen(value)
        }}
      >
        <DialogContent
          className="max-h-[90svh] overflow-y-auto sm:max-w-lg"
          showCloseButton={!busy}
        >
          <DialogHeader>
            <DialogTitle>Nouveau virement</DialogTitle>
            <DialogDescription>
              Déplacez de l’argent entre vos portefeuilles. Il ne compte ni en
              dépense ni en rentrée.
            </DialogDescription>
          </DialogHeader>
          {!wallets.isSuccess ? (
            <Loading query={wallets} />
          ) : wallets.data.length < 2 ? (
            <NeedsTwoWallets />
          ) : (
            <TransferForm
              wallets={wallets.data}
              initialFromWalletId={walletId}
              onBusy={setBusy}
              onCancel={() => setOpen(false)}
              onSaved={() => {
                setBusy(false)
                setOpen(false)
                onDone?.('Le virement a été enregistré.')
              }}
            />
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}

/** Edit dialog for the transfer one leg belongs to. */
export function EditTransferDialog({
  transferId,
  onClose,
  onSaved,
}: {
  transferId: string
  onClose: () => void
  onSaved: () => void
}) {
  const [busy, setBusy] = useState(false)
  const wallets = useWallets()
  const transfer = useQuery({
    queryKey: transferKeys.detail(transferId),
    queryFn: ({ signal }) => loadTransfer(transferId, signal),
  })
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) onClose()
      }}
    >
      <DialogContent
        className="max-h-[90svh] overflow-y-auto sm:max-w-lg"
        showCloseButton={!busy}
      >
        <DialogHeader>
          <DialogTitle>Modifier le virement</DialogTitle>
          <DialogDescription>
            Les deux portefeuilles sont mis à jour à l’enregistrement.
          </DialogDescription>
        </DialogHeader>
        {!wallets.isSuccess ? (
          <Loading query={wallets} />
        ) : !transfer.isSuccess ? (
          <Loading query={transfer} />
        ) : (
          <TransferForm
            key={transfer.data.id}
            wallets={wallets.data}
            transfer={transfer.data}
            onBusy={setBusy}
            onCancel={onClose}
            onSaved={() => {
              setBusy(false)
              onSaved()
            }}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}

/** Deletes a transfer; legs from the bank go back to "À classer". */
export function DeleteTransferDialog({
  leg,
  walletName,
  onClose,
  onDeleted,
}: {
  leg: Transaction
  walletName: (id: string) => string
  onClose: () => void
  onDeleted: () => void
}) {
  const refresh = useTransferRefresh()
  const transfer = useQuery({
    queryKey: transferKeys.detail(leg.transfer_id ?? ''),
    queryFn: ({ signal }) => loadTransfer(leg.transfer_id ?? '', signal),
    enabled: !!leg.transfer_id,
  })
  const mutation = useMutation({
    mutationFn: () => deleteTransfer(leg.transfer_id ?? ''),
    onSuccess: async () => {
      onDeleted()
      await refresh()
    },
  })
  const legs: Transaction[] = transfer.data
    ? [transfer.data.outgoing, transfer.data.incoming]
    : [leg]
  const fromBank = legs.some((item) => item.bank_account_id)
  const [from, to] =
    leg.type === 'expense'
      ? [leg.wallet_id, leg.counterpart_wallet_id ?? '']
      : [leg.counterpart_wallet_id ?? '', leg.wallet_id]
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !mutation.isPending) onClose()
      }}
    >
      <DialogContent showCloseButton={!mutation.isPending}>
        <DialogHeader>
          <DialogTitle>Supprimer le virement ?</DialogTitle>
          <DialogDescription>
            {fromBank
              ? 'Les mouvements importés de la banque sont conservés et repassent dans « À classer ». Les autres sont supprimés.'
              : `Les deux mouvements seront supprimés et les soldes de ${walletName(from)} et ${walletName(to)} rétablis.`}
          </DialogDescription>
        </DialogHeader>
        {mutation.error && (
          <p role="alert" className="text-sm text-destructive">
            {mutation.error.message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button
            variant="outline"
            disabled={mutation.isPending}
            onClick={onClose}
          >
            Annuler
          </Button>
          <Button
            variant="destructive"
            disabled={mutation.isPending || transfer.isPending}
            onClick={() => mutation.mutate()}
          >
            {mutation.isPending && (
              <LoaderCircle className="animate-spin" aria-hidden="true" />
            )}
            {mutation.isPending ? 'Suppression…' : 'Supprimer'}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}

/** "C'est un virement": pair a movement with its other leg, or create it. */
export function LinkTransferDialog({
  transaction,
  onClose,
  onLinked,
}: {
  transaction: Transaction
  onClose: () => void
  onLinked: (transfer: Transfer) => void
}) {
  const refresh = useTransferRefresh()
  const wallets = useWallets()
  const candidates = useQuery({
    queryKey: transferKeys.candidates(transaction.id),
    queryFn: ({ signal }) => loadTransferCandidates(transaction.id, signal),
  })
  // '' until the user picks: then the closest match, or "create".
  const [choice, setChoice] = useState('')
  const others: Wallet[] =
    wallets.data?.filter((wallet) => wallet.id !== transaction.wallet_id) ?? []
  const [walletId, setWalletId] = useState('')
  const target = walletId || others[0]?.id || ''
  const picked = choice || (candidates.data?.[0]?.id ?? 'create')
  const name = (id: string) =>
    wallets.data?.find((wallet) => wallet.id === id)?.name ?? ''
  const mutation = useMutation({
    mutationFn: () =>
      linkTransfer(
        transaction.id,
        picked === 'create'
          ? { wallet_id: target }
          : { counterpart_id: picked },
      ),
    onSuccess: async (transfer) => {
      onLinked(transfer)
      await refresh()
    },
  })
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !mutation.isPending) onClose()
      }}
    >
      <DialogContent
        className="max-h-[90svh] overflow-y-auto sm:max-w-lg"
        showCloseButton={!mutation.isPending}
      >
        <DialogHeader>
          <DialogTitle>Transformer en virement</DialogTitle>
          <DialogDescription>
            {transaction.label} · {signed(transaction)} ·{' '}
            {shortDate(transaction.date)}
            {name(transaction.wallet_id) && ` · ${name(transaction.wallet_id)}`}
          </DialogDescription>
        </DialogHeader>
        {!wallets.isSuccess ? (
          <Loading query={wallets} />
        ) : others.length === 0 ? (
          <NeedsTwoWallets />
        ) : candidates.isPending ? (
          <p role="status">Chargement des correspondances…</p>
        ) : (
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault()
              mutation.mutate()
            }}
          >
            <fieldset className="space-y-2" disabled={mutation.isPending}>
              <legend className="mb-2 text-sm font-medium">
                Mouvement correspondant
              </legend>
              {candidates.isError && (
                <p role="alert" className="text-sm text-destructive">
                  {candidates.error.message}
                </p>
              )}
              {candidates.data?.map((candidate) => (
                <label
                  key={candidate.id}
                  className={cn(
                    'flex cursor-pointer items-center gap-2 rounded-lg border p-2 text-sm',
                    picked === candidate.id && 'border-primary bg-primary/5',
                  )}
                >
                  <input
                    type="radio"
                    name="transfer-counterpart"
                    checked={picked === candidate.id}
                    onChange={() => setChoice(candidate.id)}
                  />
                  <span className="min-w-0 flex-1 truncate">
                    {shortDate(candidate.date)} · {candidate.label}
                  </span>
                  <span className="shrink-0 tabular-nums">
                    {signed(candidate)}
                  </span>
                  <span className="shrink-0 text-muted-foreground">
                    {name(candidate.wallet_id)}
                  </span>
                </label>
              ))}
              <label
                className={cn(
                  'flex cursor-pointer flex-wrap items-center gap-2 rounded-lg border p-2 text-sm',
                  picked === 'create' && 'border-primary bg-primary/5',
                )}
              >
                <input
                  type="radio"
                  name="transfer-counterpart"
                  checked={picked === 'create'}
                  onChange={() => setChoice('create')}
                />
                <span>
                  {candidates.data?.length ? 'Aucun : créer' : 'Créer'} le
                  mouvement dans
                </span>
                <select
                  aria-label="Portefeuille de l’autre mouvement"
                  className={selectClass}
                  value={target}
                  onChange={(event) => {
                    setWalletId(event.target.value)
                    setChoice('create')
                  }}
                >
                  {others.map((wallet) => (
                    <option key={wallet.id} value={wallet.id}>
                      {wallet.name}
                    </option>
                  ))}
                </select>
              </label>
            </fieldset>
            {mutation.error && (
              <p role="alert" className="text-sm text-destructive">
                {mutation.error.message}
              </p>
            )}
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={mutation.isPending}
                onClick={onClose}
              >
                Annuler
              </Button>
              <Button type="submit" disabled={mutation.isPending}>
                {mutation.isPending && (
                  <LoaderCircle className="animate-spin" aria-hidden="true" />
                )}
                {mutation.isPending
                  ? 'Transformation…'
                  : 'Transformer en virement'}
              </Button>
            </div>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}
