import { useState } from 'react'
import { useNavigate, useRouter } from '@tanstack/react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleCheck, Landmark, LogOut, WalletMinimal } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { setAnonymousSession } from '@/features/auth/session'
import {
  bankKeys,
  linkAccount,
  loadConnections,
  loadInbox,
} from '@/features/banking/api'
import type { BankAccount } from '@/features/banking/api'
import { ConnectDialog } from '@/features/banking/banks-page'
import { formatIban, listTransactions } from '@/features/transactions/api'
import { localToday } from '@/features/transactions/form-values'
import { walletKeys } from '@/features/wallets/api'
import { WalletForm } from '@/features/wallets/wallet-form'
import { api, ApiError } from '@/lib/api'
import { cn } from 'cn'

const STEPS = ['Choix', 'Compte', 'C’est prêt'] as const

interface Done {
  walletId: string
  name: string
  imported: number
  toSort: number
}

/** First wallet, in three steps: choose, pick the bank account, done. */
export function Welcome({
  email,
  linking,
}: {
  email: string
  linking?: string
}) {
  const [manual, setManual] = useState(false)
  const [done, setDone] = useState<Done | null>(null)
  const step = done ? 2 : linking ? 1 : 0

  return (
    <div className="flex min-h-svh flex-col bg-muted/40">
      <header className="flex items-center justify-between px-5 py-4">
        <span className="text-xl font-semibold tracking-tight">Optina</span>
        <LogoutButton email={email} />
      </header>
      <main className="mx-auto grid w-full max-w-2xl flex-1 content-start gap-6 px-4 py-6 sm:py-12">
        <ol className="flex items-center justify-center gap-2 text-xs">
          {STEPS.map((label, index) => (
            <li
              key={label}
              aria-current={index === step ? 'step' : undefined}
              className="flex items-center gap-2"
            >
              {index > 0 && (
                <span aria-hidden="true" className="h-px w-6 bg-border" />
              )}
              <span
                className={cn(
                  'grid size-6 place-items-center rounded-full border tabular-nums',
                  index < step &&
                    'border-primary bg-primary text-primary-foreground',
                  index === step && 'border-primary text-foreground',
                  index > step && 'text-muted-foreground',
                )}
              >
                {index + 1}
              </span>
              <span
                className={cn(
                  index === step ? 'font-medium' : 'text-muted-foreground',
                )}
              >
                {label}
              </span>
            </li>
          ))}
        </ol>
        {done ? (
          <Ready done={done} />
        ) : linking ? (
          <PickAccount connectionId={linking} onDone={setDone} />
        ) : manual ? (
          <ManualWallet onCancel={() => setManual(false)} />
        ) : (
          <Choose onManual={() => setManual(true)} />
        )}
      </main>
    </div>
  )
}

function Choose({ onManual }: { onManual: () => void }) {
  const [connecting, setConnecting] = useState(false)
  return (
    <section aria-labelledby="welcome-title" className="grid gap-6">
      <header className="grid gap-2 text-center">
        <h1
          id="welcome-title"
          className="text-2xl font-semibold tracking-tight"
        >
          Bienvenue sur Optina
        </h1>
        <p className="text-muted-foreground">
          Commencez par un portefeuille : il suit un compte, ses dépenses, ses
          rentrées et son solde. Vous pourrez en ajouter d’autres plus tard.
        </p>
      </header>
      <div className="grid gap-4 sm:grid-cols-2">
        <Choice
          icon={<Landmark className="size-6" aria-hidden="true" />}
          title="Lier mon compte bancaire"
          text="Vos opérations et votre solde arrivent tout seuls depuis votre banque."
          badge="Recommandé"
          action="Choisir ma banque"
          onClick={() => setConnecting(true)}
        />
        <Choice
          icon={<WalletMinimal className="size-6" aria-hidden="true" />}
          title="Sans banque"
          text="Vous notez vous-même vos dépenses et rentrées. Pratique pour l’argent liquide."
          action="Créer manuellement"
          variant="outline"
          onClick={onManual}
        />
      </div>
      <ConnectDialog open={connecting} onOpenChange={setConnecting} />
    </section>
  )
}

function Choice({
  icon,
  title,
  text,
  badge,
  action,
  variant,
  onClick,
}: {
  icon: React.ReactNode
  title: string
  text: string
  badge?: string
  action: string
  variant?: 'outline'
  onClick: () => void
}) {
  return (
    <div className="flex flex-col gap-3 rounded-xl border bg-card p-5">
      <div className="flex items-start justify-between">
        <span className="grid size-11 place-items-center rounded-lg bg-muted">
          {icon}
        </span>
        {badge && (
          <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
            {badge}
          </span>
        )}
      </div>
      <h2 className="font-medium">{title}</h2>
      <p className="flex-1 text-sm text-muted-foreground">{text}</p>
      <Button variant={variant} onClick={onClick}>
        {action}
      </Button>
    </div>
  )
}

function ManualWallet({ onCancel }: { onCancel: () => void }) {
  const router = useRouter()
  return (
    <section className="rounded-xl border bg-card p-6">
      <h1 className="mb-4 text-lg font-semibold">Portefeuille sans banque</h1>
      <WalletForm
        onSaved={() => void router.navigate({ to: '/', replace: true })}
        onCancel={onCancel}
      />
    </section>
  )
}

const ninetyDaysAgo = () => {
  const date = new Date()
  date.setDate(date.getDate() - 90)
  return localToday(date)
}

function PickAccount({
  connectionId,
  onDone,
}: {
  connectionId: string
  onDone: (done: Done) => void
}) {
  const navigate = useNavigate()
  const connections = useQuery({
    queryKey: bankKeys.connections,
    queryFn: ({ signal }) => loadConnections(signal),
  })
  const connection = connections.data?.find((c) => c.id === connectionId)
  const accounts = connection?.accounts.filter((a) => !a.wallet_id) ?? []
  const [picked, setPicked] = useState<string | null>(null)
  const account: BankAccount | undefined =
    accounts.find((a) => a.id === picked) ?? accounts.at(0)
  const [name, setName] = useState('')
  const [from, setFrom] = useState(ninetyDaysAgo)
  const link = useMutation({
    mutationFn: async () => {
      const walletName = name.trim() || account!.name
      const linked = await linkAccount(account!.id, {
        new_wallet_name: walletName,
        import_from: from,
      })
      const walletId = linked.wallet_id!
      const [page, inbox] = await Promise.all([
        listTransactions(
          1,
          {
            wallet_id: walletId,
            category_id: '',
            type: '',
            kind: 'standard',
            date_from: '',
            date_to: '',
            include_subcategories: true,
          },
          undefined,
          1,
        ),
        loadInbox(walletId),
      ])
      return {
        walletId,
        name: walletName,
        imported: page.pagination.total,
        toSort: inbox.length,
      }
    },
    onSuccess: onDone,
  })

  if (connections.isPending)
    return (
      <p role="status" className="text-center text-muted-foreground">
        Récupération de vos comptes…
      </p>
    )
  if (!connection || accounts.length === 0)
    return (
      <section className="grid justify-items-center gap-4 rounded-xl border bg-card p-6 text-center">
        <p role="alert">
          {connections.isError
            ? connections.error.message
            : 'Aucun compte à lier n’a été trouvé pour cet accord bancaire.'}
        </p>
        <Button onClick={() => void navigate({ to: '/bienvenue', search: {} })}>
          Recommencer
        </Button>
      </section>
    )

  return (
    <section aria-labelledby="pick-title" className="grid gap-6">
      <header className="grid gap-2 text-center">
        <h1 id="pick-title" className="text-2xl font-semibold tracking-tight">
          Quel compte suivre ?
        </h1>
        <p className="text-muted-foreground">
          {connection.aspsp_name} a donné son accord. Choisissez le compte et
          depuis quand importer ses opérations.
        </p>
      </header>
      <form
        className="grid gap-5 rounded-xl border bg-card p-6"
        aria-busy={link.isPending}
        onSubmit={(event) => {
          event.preventDefault()
          link.mutate()
        }}
      >
        {accounts.length > 1 && (
          <fieldset className="grid gap-2">
            <legend className="mb-1 text-sm font-medium">Compte</legend>
            {accounts.map((a) => (
              <label
                key={a.id}
                className={cn(
                  'flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2 text-sm',
                  a.id === account?.id && 'border-primary bg-primary/5',
                )}
              >
                <input
                  type="radio"
                  name="account"
                  value={a.id}
                  checked={a.id === account?.id}
                  disabled={link.isPending}
                  onChange={() => setPicked(a.id)}
                />
                <span className="grid">
                  <span className="font-medium">{a.name}</span>
                  {a.iban && (
                    <span className="font-mono text-xs text-muted-foreground">
                      {formatIban(a.iban)}
                    </span>
                  )}
                </span>
              </label>
            ))}
          </fieldset>
        )}
        {accounts.length === 1 && account && (
          <p className="text-sm">
            <span className="font-medium">{account.name}</span>
            {account.iban && (
              <span className="ml-2 font-mono text-xs text-muted-foreground">
                {formatIban(account.iban)}
              </span>
            )}
          </p>
        )}
        <div className="grid gap-2">
          <Label htmlFor="welcome-wallet-name">Nom du portefeuille</Label>
          <Input
            id="welcome-wallet-name"
            placeholder={account?.name}
            maxLength={255}
            disabled={link.isPending}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="welcome-from">Importer à partir du</Label>
          <Input
            id="welcome-from"
            type="date"
            required
            max={localToday()}
            disabled={link.isPending}
            value={from}
            onChange={(event) => setFrom(event.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            Plus vous remontez loin, plus l’import est long : plusieurs années
            peuvent prendre quelques minutes. Le solde du portefeuille sera
            celui de la banque.
          </p>
        </div>
        {link.isError && (
          <p role="alert" className="text-sm text-destructive">
            {link.error.message}
          </p>
        )}
        <Button type="submit" disabled={link.isPending || !from}>
          {link.isPending
            ? 'Import en cours (jusqu’à quelques minutes)…'
            : 'Créer le portefeuille et importer'}
        </Button>
      </form>
    </section>
  )
}

function Ready({ done }: { done: Done }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const open = async (to: 'wallet' | 'sort') => {
    // The route guards read this cache: refresh it before leaving.
    await client.invalidateQueries({ queryKey: walletKeys.all })
    await navigate(
      to === 'wallet'
        ? { to: '/wallets/$walletId', params: { walletId: done.walletId } }
        : { to: '/banks', search: {} },
    )
  }
  return (
    <section className="grid justify-items-center gap-4 rounded-xl border bg-card p-8 text-center">
      <CircleCheck className="size-10 text-emerald-600" aria-hidden="true" />
      <h1 className="text-2xl font-semibold tracking-tight">
        « {done.name} » est prêt
      </h1>
      <p className="text-muted-foreground">
        {done.imported} opération{done.imported > 1 ? 's' : ''} importée
        {done.imported > 1 ? 's' : ''}
        {done.toSort > 0
          ? `, dont ${done.toSort} à classer dans une catégorie.`
          : ', toutes classées.'}
      </p>
      <div className="flex flex-wrap justify-center gap-2">
        {done.toSort > 0 && (
          <Button onClick={() => void open('sort')}>
            Classer mes opérations
          </Button>
        )}
        <Button
          variant={done.toSort > 0 ? 'outline' : 'default'}
          onClick={() => void open('wallet')}
        >
          Ouvrir mon portefeuille
        </Button>
      </div>
    </section>
  )
}

function LogoutButton({ email }: { email: string }) {
  const router = useRouter()
  const logout = useMutation({
    mutationFn: async () => {
      try {
        await api<void>('/auth/logout', { method: 'POST' })
      } catch (cause) {
        if (!(cause instanceof ApiError && cause.status === 401)) throw cause
      }
    },
    onSuccess: async () => {
      setAnonymousSession()
      await router.invalidate()
      await router.navigate({
        to: '/login',
        search: { redirect: '/' },
        replace: true,
      })
    },
  })
  return (
    <div className="flex items-center gap-3 text-sm text-muted-foreground">
      <span className="hidden truncate sm:inline">{email}</span>
      <Button
        variant="ghost"
        size="sm"
        disabled={logout.isPending}
        onClick={() => logout.mutate()}
      >
        <LogOut aria-hidden="true" />
        Se déconnecter
      </Button>
    </div>
  )
}
