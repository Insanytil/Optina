import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Building2,
  Link2,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Unlink,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { categoryKeys, loadCategoryTree } from '@/features/categories/api'
import {
  loadWalletOptions,
  transactionKeys,
  walletOptionsKey,
} from '@/features/transactions/api'
import { formatBalance, walletKeys } from '@/features/wallets/api'
import { cn } from 'cn'
import {
  bankKeys,
  daysLeft,
  deleteConnection,
  deleteRule,
  linkAccount,
  loadAspsps,
  loadConnections,
  loadRules,
  renewConnection,
  startConnection,
  syncBanks,
  unlinkAccount,
} from './api'
import type { BankAccount, BankConnection } from './api'
import { ReviewInbox } from './review-inbox'

const ago = (iso: string | null) => {
  if (!iso) return 'jamais synchronisé'
  const minutes = Math.round((Date.now() - Date.parse(iso)) / 60000)
  if (minutes < 1) return 'synchronisé à l’instant'
  if (minutes < 60) return `synchronisé il y a ${minutes} min`
  const hours = Math.round(minutes / 60)
  if (hours < 48) return `synchronisé il y a ${hours} h`
  return `synchronisé il y a ${Math.round(hours / 24)} j`
}

/** Bank connections, their accounts and what was imported. */
export function BanksPage({ linking }: { linking?: string }) {
  const client = useQueryClient()
  const [connecting, setConnecting] = useState(false)
  const [linkTarget, setLinkTarget] = useState<BankAccount | null>(null)
  const [message, setMessage] = useState('')
  const connections = useQuery({
    queryKey: bankKeys.connections,
    queryFn: ({ signal }) => loadConnections(signal),
  })
  const wallets = useQuery({
    queryKey: walletOptionsKey,
    queryFn: ({ signal }) => loadWalletOptions(signal),
  })
  const refresh = () =>
    Promise.all([
      client.invalidateQueries({ queryKey: bankKeys.all }),
      client.invalidateQueries({ queryKey: walletKeys.all }),
      client.invalidateQueries({ queryKey: transactionKeys.all }),
    ])
  const sync = useMutation({
    mutationFn: () => syncBanks(true),
    onSuccess: async (result) => {
      await refresh()
      setMessage(
        result.errors.length
          ? result.errors.join(' ')
          : `${result.imported + result.to_review} mouvement(s) importé(s), ${result.matched} rapproché(s).`,
      )
    },
    onError: (error) => setMessage(error.message),
  })
  const walletName = (id: string | null) =>
    wallets.data?.find((wallet) => wallet.id === id)?.name
  const fresh = connections.data?.find((c) => c.id === linking)

  return (
    <section className="mx-auto w-full min-w-0 max-w-5xl space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Banques</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Les transactions des comptes liés arrivent toutes seules dans leur
            portefeuille.
          </p>
        </div>
        <div className="flex gap-2">
          {!!connections.data?.length && (
            <Button
              variant="outline"
              disabled={sync.isPending}
              onClick={() => sync.mutate()}
            >
              <RefreshCw
                className={cn(sync.isPending && 'animate-spin')}
                aria-hidden="true"
              />
              Synchroniser
            </Button>
          )}
          <Button onClick={() => setConnecting(true)}>
            <Plus aria-hidden="true" />
            Connecter une banque
          </Button>
        </div>
      </header>
      <p role="status" className={message ? 'text-sm' : 'sr-only'}>
        {message}
      </p>

      {fresh && fresh.accounts.some((a) => !a.wallet_id) && (
        <p className="rounded-lg border border-emerald-600/40 bg-emerald-600/10 px-4 py-3 text-sm">
          {fresh.aspsp_name} est connectée. Choisissez maintenant le
          portefeuille de chaque compte.
        </p>
      )}

      <ReviewInbox />

      {connections.isPending ? (
        <p role="status" className="text-muted-foreground">
          Chargement…
        </p>
      ) : connections.isError ? (
        <div className="space-y-3 rounded-xl border p-6">
          <p role="alert" className="text-sm text-destructive">
            {connections.error.message}
          </p>
          <Button variant="outline" onClick={() => void connections.refetch()}>
            Réessayer
          </Button>
        </div>
      ) : connections.data.length === 0 ? (
        <div className="rounded-xl border border-dashed px-6 py-12 text-center">
          <Building2
            className="mx-auto size-8 text-muted-foreground"
            aria-hidden="true"
          />
          <p className="mt-3 font-medium">Aucune banque connectée</p>
          <p className="mt-1 text-sm text-muted-foreground">
            Connectez votre banque pour ne plus saisir vos transactions à la
            main.
          </p>
          <Button className="mt-4" onClick={() => setConnecting(true)}>
            Connecter une banque
          </Button>
        </div>
      ) : (
        connections.data.map((connection) => (
          <ConnectionCard
            key={connection.id}
            connection={connection}
            walletName={walletName}
            onLink={setLinkTarget}
            onChanged={refresh}
          />
        ))
      )}

      <RulesList />

      <ConnectDialog open={connecting} onOpenChange={setConnecting} />
      <LinkDialog
        account={linkTarget}
        wallets={wallets.data ?? []}
        linked={
          new Set(
            connections.data?.flatMap((c) =>
              c.accounts.flatMap((a) =>
                a.wallet_id && a.id !== linkTarget?.id ? [a.wallet_id] : [],
              ),
            ),
          )
        }
        onClose={() => setLinkTarget(null)}
        onDone={async () => {
          setLinkTarget(null)
          await refresh()
        }}
      />
    </section>
  )
}

function ConnectionCard({
  connection,
  walletName,
  onLink,
  onChanged,
}: {
  connection: BankConnection
  walletName: (id: string | null) => string | undefined
  onLink: (account: BankAccount) => void
  onChanged: () => Promise<unknown>
}) {
  const [confirm, setConfirm] = useState(false)
  const left = daysLeft(connection.valid_until)
  const expired =
    connection.status === 'expired' || (left !== null && left <= 0)
  const renew = useMutation({
    mutationFn: () => renewConnection(connection.id),
    onSuccess: ({ url }) => window.location.assign(url),
  })
  const remove = useMutation({
    mutationFn: () => deleteConnection(connection.id),
    onSuccess: onChanged,
  })
  const unlink = useMutation({
    mutationFn: (id: string) => unlinkAccount(id),
    onSuccess: onChanged,
  })
  return (
    <section
      aria-label={connection.aspsp_name}
      className="rounded-xl border bg-card"
    >
      <header className="flex flex-wrap items-center gap-3 border-b px-4 py-3">
        <Building2
          className="size-5 text-muted-foreground"
          aria-hidden="true"
        />
        <h2 className="font-medium">{connection.aspsp_name}</h2>
        <span
          className={cn(
            'rounded-full px-2 py-0.5 text-xs',
            expired
              ? 'bg-rose-500/15 text-rose-600 dark:text-rose-400'
              : left !== null && left <= 7
                ? 'bg-amber-500/15 text-amber-700 dark:text-amber-400'
                : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400',
          )}
        >
          {expired
            ? 'Accord expiré'
            : left !== null && left <= 7
              ? `Expire dans ${left} j`
              : 'Active'}
        </span>
        <div className="ml-auto flex gap-1">
          {(expired || (left !== null && left <= 30)) && (
            <Button
              size="sm"
              variant={expired ? 'default' : 'outline'}
              disabled={renew.isPending}
              onClick={() => renew.mutate()}
            >
              Renouveler l’accord
            </Button>
          )}
          {confirm ? (
            <>
              <Button
                size="sm"
                variant="destructive"
                disabled={remove.isPending}
                onClick={() => remove.mutate()}
              >
                Confirmer la déconnexion
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setConfirm(false)}
              >
                Annuler
              </Button>
            </>
          ) : (
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Déconnecter ${connection.aspsp_name}`}
              onClick={() => setConfirm(true)}
            >
              <Trash2 aria-hidden="true" />
            </Button>
          )}
        </div>
      </header>
      {confirm && (
        <p className="border-b px-4 py-2 text-xs text-muted-foreground">
          Les transactions déjà importées restent dans leurs portefeuilles ;
          plus rien ne sera synchronisé.
        </p>
      )}
      {(renew.error ?? remove.error) && (
        <p role="alert" className="px-4 py-2 text-sm text-destructive">
          {(renew.error ?? remove.error)?.message}
        </p>
      )}
      <ul className="divide-y">
        {connection.accounts.map((account) => (
          <li
            key={account.id}
            className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-sm"
          >
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium">{account.name}</p>
              <p className="text-xs text-muted-foreground tabular-nums">
                {account.iban ?? 'Sans IBAN'}
                {account.bank_balance !== null &&
                  ` · solde ${formatBalance(account.bank_balance)} ${account.currency}`}
              </p>
            </div>
            {account.wallet_id ? (
              <>
                <span className="text-muted-foreground">
                  →{' '}
                  <span className="text-foreground">
                    {walletName(account.wallet_id) ?? 'Portefeuille'}
                  </span>
                  {' · '}
                  {ago(account.last_synced_at)}
                </span>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={unlink.isPending}
                  onClick={() => unlink.mutate(account.id)}
                >
                  <Unlink aria-hidden="true" />
                  Délier
                </Button>
              </>
            ) : (
              <Button
                size="sm"
                variant="outline"
                disabled={expired}
                onClick={() => onLink(account)}
              >
                <Link2 aria-hidden="true" />
                Lier à un portefeuille
              </Button>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

export function ConnectDialog({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const [search, setSearch] = useState('')
  const banks = useQuery({
    queryKey: bankKeys.aspsps('BE'),
    queryFn: ({ signal }) => loadAspsps('BE', signal),
    enabled: open,
    staleTime: 3600_000,
  })
  const start = useMutation({
    mutationFn: (name: string) => startConnection(name, 'BE'),
    onSuccess: ({ url }) => window.location.assign(url),
  })
  const shown = useMemo(
    () =>
      (banks.data ?? []).filter((bank) =>
        bank.name.toLowerCase().includes(search.trim().toLowerCase()),
      ),
    [banks.data, search],
  )
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85svh] sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Connecter une banque</DialogTitle>
          <DialogDescription>
            Vous serez envoyé sur le site de votre banque pour donner votre
            accord. Optina ne voit jamais vos identifiants.
          </DialogDescription>
        </DialogHeader>
        <label className="relative block">
          <span className="sr-only">Rechercher une banque</span>
          <Search
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden="true"
          />
          <Input
            id="bank-search"
            className="pl-9"
            placeholder="Rechercher une banque…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        {banks.isPending ? (
          <p role="status" className="text-sm text-muted-foreground">
            Chargement des banques…
          </p>
        ) : banks.isError ? (
          <p role="alert" className="text-sm text-destructive">
            {banks.error.message}
          </p>
        ) : (
          <ul className="-mx-2 max-h-80 overflow-y-auto">
            {shown.map((bank) => (
              <li key={`${bank.country}-${bank.name}`}>
                <button
                  type="button"
                  disabled={start.isPending}
                  className="flex w-full items-center gap-3 rounded-md px-2 py-2 text-left text-sm hover:bg-muted disabled:opacity-50"
                  onClick={() => start.mutate(bank.name)}
                >
                  {bank.logo ? (
                    <img
                      src={bank.logo}
                      alt=""
                      className="size-6 rounded object-contain"
                    />
                  ) : (
                    <Building2
                      className="size-6 text-muted-foreground"
                      aria-hidden="true"
                    />
                  )}
                  {bank.name}
                </button>
              </li>
            ))}
            {shown.length === 0 && (
              <li className="px-2 py-3 text-sm text-muted-foreground">
                Aucune banque ne correspond.
              </li>
            )}
          </ul>
        )}
        {start.isError && (
          <p role="alert" className="text-sm text-destructive">
            {start.error.message}
          </p>
        )}
      </DialogContent>
    </Dialog>
  )
}

function LinkDialog({
  account,
  wallets,
  linked,
  onClose,
  onDone,
}: {
  account: BankAccount | null
  wallets: { id: string; name: string }[]
  linked: Set<string>
  onClose: () => void
  onDone: () => Promise<unknown>
}) {
  const [target, setTarget] = useState('new')
  const [name, setName] = useState('')
  const [from, setFrom] = useState('')
  const mutation = useMutation({
    mutationFn: () =>
      linkAccount(account!.id, {
        ...(target === 'new'
          ? { new_wallet_name: name.trim() || account!.name }
          : { wallet_id: target }),
        ...(from ? { import_from: from } : {}),
      }),
    onSuccess: onDone,
  })
  return (
    <Dialog
      open={account !== null}
      onOpenChange={(open) => {
        if (!open && !mutation.isPending) onClose()
      }}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Lier {account?.name}</DialogTitle>
          <DialogDescription>
            Les transactions de ce compte arriveront dans le portefeuille
            choisi.
          </DialogDescription>
        </DialogHeader>
        <form
          className="grid gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            mutation.mutate()
          }}
        >
          <div className="grid gap-2">
            <Label htmlFor="link-wallet">Portefeuille</Label>
            <select
              id="link-wallet"
              className="h-10 rounded-lg border bg-background px-3 text-sm"
              value={target}
              onChange={(event) => setTarget(event.target.value)}
            >
              <option value="new">+ Nouveau portefeuille</option>
              {wallets.map((wallet) => (
                <option
                  key={wallet.id}
                  value={wallet.id}
                  disabled={linked.has(wallet.id)}
                >
                  {wallet.name}
                  {linked.has(wallet.id) ? ' (déjà lié)' : ''}
                </option>
              ))}
            </select>
          </div>
          {target === 'new' && (
            <div className="grid gap-2">
              <Label htmlFor="link-name">Nom du portefeuille</Label>
              <Input
                id="link-name"
                placeholder={account?.name}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
              <p className="text-xs text-muted-foreground">
                Son solde de départ est calculé pour égaler celui de la banque.
              </p>
            </div>
          )}
          <div className="grid gap-2">
            <Label htmlFor="link-from">Importer à partir du</Label>
            <Input
              id="link-from"
              type="date"
              value={from}
              onChange={(event) => setFrom(event.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              {target === 'new'
                ? 'Vide : les 90 derniers jours.'
                : 'Vide : le lendemain de la dernière transaction du portefeuille, pour ne rien importer en double.'}
            </p>
          </div>
          {mutation.isError && (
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
              {mutation.isPending
                ? 'Import en cours (jusqu’à quelques minutes)…'
                : 'Lier et importer'}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function RulesList() {
  const client = useQueryClient()
  const rules = useQuery({
    queryKey: bankKeys.rules,
    queryFn: ({ signal }) => loadRules(signal),
  })
  const categories = useQuery({
    queryKey: categoryKeys.tree,
    queryFn: ({ signal }) => loadCategoryTree(signal),
  })
  const remove = useMutation({
    mutationFn: deleteRule,
    onSuccess: () => client.invalidateQueries({ queryKey: bankKeys.rules }),
  })
  if (!rules.data?.length) return null
  const names = new Map(categories.data?.map((c) => [c.id, c.name]))
  return (
    <section
      aria-labelledby="rules-title"
      className="rounded-xl border bg-card"
    >
      <h2 id="rules-title" className="border-b px-4 py-3 font-medium">
        Règles de classement
      </h2>
      <ul className="divide-y text-sm">
        {rules.data.map((rule) => (
          <li key={rule.id} className="flex items-center gap-3 px-4 py-2">
            <span className="min-w-0 flex-1 truncate">
              Libellé contenant « {rule.pattern} » →{' '}
              <b>{names.get(rule.category_id) ?? '…'}</b>
            </span>
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label={`Supprimer la règle ${rule.pattern}`}
              onClick={() => remove.mutate(rule.id)}
            >
              <Trash2 aria-hidden="true" />
            </Button>
          </li>
        ))}
      </ul>
    </section>
  )
}
