import { createFileRoute } from '@tanstack/react-router'
import { BanksPage } from '@/features/banking/banks-page'

export const Route = createFileRoute('/_protected/banks/')({
  validateSearch: (search: Record<string, unknown>): { linking?: string } => ({
    linking: typeof search.linking === 'string' ? search.linking : undefined,
  }),
  component: BanksRoute,
})

function BanksRoute() {
  const { linking } = Route.useSearch()
  return <BanksPage linking={linking} />
}
