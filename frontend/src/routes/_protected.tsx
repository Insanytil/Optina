import { AppShell } from '@/components/layout/app-shell'
import { createFileRoute, Outlet, redirect } from '@tanstack/react-router'
import { getSession } from '@/features/auth/session'
import { useSession } from '@/features/auth/session-provider'
import { hasWallet } from '@/features/onboarding/has-wallet'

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
