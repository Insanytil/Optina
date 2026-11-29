import { queryClient } from '@/features/auth/session'
import { listWallets, walletKeys } from '@/features/wallets/api'

/** Route guards: does the user own at least one wallet? Cached for 30 s. */
export async function hasWallet() {
  const page = await queryClient.fetchQuery({
    queryKey: walletKeys.page(1),
    queryFn: ({ signal }) => listWallets(1, signal),
    staleTime: 30_000,
  })
  return page.pagination.total > 0
}
