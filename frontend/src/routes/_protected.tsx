import { AppShell } from '@/components/layout/app-shell'
import { useEffect } from 'react'
import {
  createFileRoute,
  Outlet,
  redirect,
  useNavigate,
} from '@tanstack/react-router'
import { useQuery } from '@tanstack/react-query'
import { getSession } from '@/features/auth/session'
import { useSession } from '@/features/auth/session-provider'
import {
  firstWalletsOptions,
  hasWallet,
} from '@/features/onboarding/has-wallet'

export const Route = createFileRoute('/_protected')({
  beforeLoad: async ({ location }) => {
    const user = await getSession()
    if (!user)
      throw redirect({ to: '/login', search: { redirect: location.href } })
    // Nothing to show without a wallet: first steps happen on /bienvenue.
    if (!(await hasWallet())) throw redirect({ to: '/bienvenue', search: {} })
    return { user }
  },
  component: ProtectedLayout,
})

function ProtectedLayout() {
  const user = useSession()
  const navigate = useNavigate()
  // Wallet deletions invalidate this query: leave as soon as the last one is gone.
  const wallets = useQuery({ ...firstWalletsOptions, enabled: !!user })
  const empty = wallets.data?.pagination.total === 0
  useEffect(() => {
    if (empty) void navigate({ to: '/bienvenue', search: {}, replace: true })
  }, [empty, navigate])
  if (!user)
    return (
      <p className="p-6" role="status">
        Vérification de la session…
      </p>
    )
  return (
    <AppShell user={user}>
      <Outlet />
    </AppShell>
  )
}
