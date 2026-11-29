import { useEffect, useRef } from 'react'
import { Link, useNavigate } from '@tanstack/react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { bankKeys, completeConnection } from './api'

/** Finishes the connection with the code the bank returned. */
export function BankCallback({
  code,
  state,
  error,
  firstWallet,
}: {
  code?: string
  state?: string
  error?: string
  /** No wallet yet: the user came from the welcome flow and goes back there. */
  firstWallet: boolean
}) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const started = useRef(false)
  const complete = useMutation({
    mutationFn: () => completeConnection(code!, state!),
    onSuccess: async (connection) => {
      await client.invalidateQueries({ queryKey: bankKeys.all })
      await navigate({
        to: firstWallet ? '/bienvenue' : '/banks',
        search: { linking: connection.id },
        replace: true,
      })
    },
  })
  const { mutate } = complete
  useEffect(() => {
    // The code works once: never send it twice (React strict mode).
    if (code && state && !error && !started.current) {
      started.current = true
      mutate()
    }
  }, [code, state, error, mutate])

  // Cancel, refusal or a closed bank page all come back with an error or no code.
  const cancelled = !!error || !code || !state
  const problem = cancelled ? error : complete.error?.message
  const failed = cancelled || complete.isError
  return (
    <main className="grid min-h-svh place-items-center bg-muted/40 p-4">
      <section className="grid w-full max-w-md justify-items-center gap-4 rounded-xl border bg-card p-6 text-center">
        <p className="text-lg font-semibold tracking-tight">Optina</p>
        {failed ? (
          <>
            <h1 className="font-semibold">
              {cancelled
                ? 'Connexion à la banque annulée'
                : 'La connexion n’a pas abouti'}
            </h1>
            <p className="text-sm text-muted-foreground">
              {cancelled
                ? 'Aucun compte n’a été lié. Vous pouvez réessayer quand vous voulez.'
                : 'Votre banque n’a pas confirmé l’accès. Vous pouvez réessayer.'}
            </p>
            {problem && (
              <p role="alert" className="text-xs text-muted-foreground">
                Détail : {problem}
              </p>
            )}
            <Button
              nativeButton={false}
              render={
                firstWallet ? (
                  <Link to="/bienvenue" search={{}} replace />
                ) : (
                  <Link to="/banks" search={{}} replace />
                )
              }
            >
              {firstWallet ? 'Revenir au choix' : 'Retour aux banques'}
            </Button>
          </>
        ) : (
          <p role="status" className="text-muted-foreground">
            Connexion à votre banque…
          </p>
        )}
      </section>
    </main>
  )
}
