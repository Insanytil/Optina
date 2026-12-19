import { createFileRoute, redirect } from '@tanstack/react-router'
import { getSession } from '@/features/auth/session'
import { hasWallet } from '@/features/onboarding/has-wallet'
import { Welcome } from '@/features/onboarding/welcome'

/** First steps: the user must link a bank account or create a wallet. */
export const Route = createFileRoute('/bienvenue')({
  validateSearch: (search: Record<string, unknown>): { linking?: string } => ({
    linking: typeof search.linking === 'string' ? search.linking : undefined,
  }),
  beforeLoad: async ({ location }) => {
    const user = await getSession()
    if (!user)
      throw redirect({ to: '/login', search: { redirect: location.href } })
    if (await hasWallet()) throw redirect({ to: '/' })
    return { user }
  },
  component: WelcomeRoute,
})

function WelcomeRoute() {
  const { user } = Route.useRouteContext()
  return <Welcome email={user.email} linking={Route.useSearch().linking} />
}
