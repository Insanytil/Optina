import { createFileRoute, redirect } from '@tanstack/react-router'
import { getSession } from '@/features/auth/session'
import { BankCallback } from '@/features/banking/bank-callback'
import { hasWallet } from '@/features/onboarding/has-wallet'

/**
 * The bank sends the user back here after consent, refusal or cancel.
 * Outside the app shell: a first-time user has no wallet yet.
 */
export const Route = createFileRoute('/banks/callback')({
  validateSearch: (
    search: Record<string, unknown>,
  ): { code?: string; state?: string; error?: string } => ({
    code: typeof search.code === 'string' ? search.code : undefined,
    state: typeof search.state === 'string' ? search.state : undefined,
    error:
      typeof search.error_description === 'string'
        ? search.error_description
        : typeof search.error === 'string'
          ? search.error
          : undefined,
  }),
  beforeLoad: async ({ location }) => {
    if (!(await getSession()))
      throw redirect({ to: '/login', search: { redirect: location.href } })
    return { firstWallet: !(await hasWallet()) }
  },
  component: CallbackRoute,
})

function CallbackRoute() {
  const { firstWallet } = Route.useRouteContext()
  return <BankCallback {...Route.useSearch()} firstWallet={firstWallet} />
}
