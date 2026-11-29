import { queryOptions } from '@tanstack/react-query'
import { queryClient } from '@/features/auth/session'
import { listWallets, walletKeys } from '@/features/wallets/api'

/** First page of wallets: enough to know whether the user owns any. */
export const firstWalletsOptions = queryOptions({
  queryKey: walletKeys.page(1),
  queryFn: ({ signal }) => listWallets(1, signal),
  staleTime: 30_000,
})

/** Route guards: does the user own at least one wallet? Cached for 30 s. */
export async function hasWallet() {
  const page = await queryClient.fetchQuery(firstWalletsOptions)
  return page.pagination.total > 0
}
