import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { LoaderCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { transactionKeys } from '@/features/transactions/api'
import { localToday } from '@/features/transactions/form-values'
import { walletKeys } from '@/features/wallets/api'
import type { Wallet } from '@/features/wallets/api'
import { bankKeys } from '@/features/banking/api'
import { createTransfer, transferKeys, updateTransfer } from './api'
import type { Transfer } from './api'
import { transferFormSchema } from './transfer-model'

const selectClass =
  'h-10 w-full min-w-0 rounded-lg border border-input bg-background px-3 text-sm disabled:opacity-50'

type Values = {
  from_wallet_id: string
  to_wallet_id: string
  amount: string
  date: string
  label: string
  note: string
}

/** Refreshes everything a transfer moves: lists, balances, bank inbox. */
export function useTransferRefresh() {
  const client = useQueryClient()
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: transactionKeys.all }),
      client.invalidateQueries({ queryKey: walletKeys.all }),
      client.invalidateQueries({ queryKey: transferKeys.all }),
      client.invalidateQueries({ queryKey: bankKeys.all }),
    ])
}

/** New transfer, or edit of `transfer` (its wallets then stay fixed). */
export function TransferForm({
  wallets,
  transfer,
  initialFromWalletId,
  onSaved,
  onCancel,
  onBusy,
}: {
  wallets: Wallet[]
  transfer?: Transfer
  initialFromWalletId?: string
  onSaved: () => void
  onCancel: () => void
  onBusy: (value: boolean) => void
}) {
  const refresh = useTransferRefresh()
  // Bank entries keep their amount and booking dates.
  const fromBank =
    !!transfer?.outgoing.bank_account_id || !!transfer?.incoming.bank_account_id
  const from = initialFromWalletId ?? wallets.at(0)?.id ?? ''
  const {
    register,
    getValues,
    setValue,
    handleSubmit,
    formState: { errors },
  } = useForm<Values>({
    resolver: zodResolver(transferFormSchema(!!transfer)),
    defaultValues: {
      from_wallet_id: transfer?.outgoing.wallet_id ?? from,
      to_wallet_id:
        transfer?.incoming.wallet_id ??
        wallets.find((wallet) => wallet.id !== from)?.id ??
        '',
      amount: transfer?.amount ?? '',
      date: transfer?.outgoing.date ?? localToday(),
      label: transfer?.label ?? 'Virement',
      note: transfer?.note ?? '',
    },
  })
  const mutation = useMutation({
    mutationFn: (values: Values) => {
      const common = {
        amount: values.amount.replace(',', '.'),
        date: values.date,
        label: values.label.trim(),
        note: values.note.trim() || null,
      }
      return transfer
        ? updateTransfer(transfer.id, common)
        : createTransfer({
            ...common,
            from_wallet_id: values.from_wallet_id,
            to_wallet_id: values.to_wallet_id,
          })
    },
    onMutate: () => onBusy(true),
    onSuccess: async () => {
      await refresh()
      onSaved()
    },
    onSettled: () => onBusy(false),
  })
  const name = (id: string) =>
    wallets.find((wallet) => wallet.id === id)?.name ?? 'Portefeuille'

  /** Picking on one side the wallet of the other side swaps them. */
  function swapIfSame(changed: 'from_wallet_id' | 'to_wallet_id') {
    return (event: { target: { value: string } }) => {
      const other =
        changed === 'from_wallet_id' ? 'to_wallet_id' : 'from_wallet_id'
      const previous = getValues(changed)
      if (event.target.value === getValues(other))
        setValue(other, previous, { shouldValidate: true })
    }
  }
  function error(field: keyof Values) {
    return errors[field] ? (
      <p id={`transfer-${field}-error`} className="text-sm text-destructive">
        {errors[field].message}
      </p>
    ) : null
  }
  const described = (field: keyof Values) =>
    errors[field] ? `transfer-${field}-error` : undefined

  return (
    <form
      noValidate
      className="space-y-4"
      aria-busy={mutation.isPending}
      onSubmit={handleSubmit((values) => mutation.mutate(values))}
    >
      {fromBank && (
        <p className="rounded-lg bg-muted p-3 text-sm text-muted-foreground">
          Ce virement vient de votre banque : le montant et la date ne peuvent
          pas être modifiés.
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        {(['from_wallet_id', 'to_wallet_id'] as const).map((field) => (
          <div key={field} className="space-y-2">
            <Label htmlFor={`transfer-${field}`}>
              {field === 'from_wallet_id' ? 'De' : 'Vers'}
            </Label>
            {transfer ? (
              <p
                id={`transfer-${field}`}
                className="rounded-lg border p-2.5 text-sm"
              >
                {name(
                  field === 'from_wallet_id'
                    ? transfer.outgoing.wallet_id
                    : transfer.incoming.wallet_id,
                )}
              </p>
            ) : (
              <select
                id={`transfer-${field}`}
                className={selectClass}
                disabled={mutation.isPending}
                aria-invalid={!!errors[field]}
                aria-describedby={described(field)}
                {...register(field)}
                onChange={(event) => {
                  swapIfSame(field)(event)
                  setValue(field, event.target.value, { shouldValidate: true })
                }}
              >
                <option value="">Choisir un portefeuille</option>
                {wallets.map((wallet) => (
                  <option key={wallet.id} value={wallet.id}>
                    {wallet.name}
                  </option>
                ))}
              </select>
            )}
            {error(field)}
          </div>
        ))}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <Label htmlFor="transfer-amount">Montant</Label>
          <Input
            id="transfer-amount"
            inputMode="decimal"
            placeholder="0,00"
            className="h-10"
            autoFocus={!transfer}
            readOnly={fromBank}
            disabled={mutation.isPending}
            aria-invalid={!!errors.amount}
            aria-describedby={described('amount')}
            {...register('amount')}
          />
          {error('amount')}
        </div>
        <div className="space-y-2">
          <Label htmlFor="transfer-date">Date</Label>
          <Input
            id="transfer-date"
            type="date"
            max={localToday()}
            className="h-10"
            readOnly={fromBank}
            disabled={mutation.isPending}
            aria-invalid={!!errors.date}
            aria-describedby={described('date')}
            {...register('date')}
          />
          {error('date')}
        </div>
      </div>
      <div className="space-y-2">
        <Label htmlFor="transfer-label">Libellé</Label>
        <Input
          id="transfer-label"
          className="h-10"
          disabled={mutation.isPending}
          aria-invalid={!!errors.label}
          aria-describedby={described('label')}
          {...register('label')}
        />
        {error('label')}
      </div>
      <div className="space-y-2">
        <Label htmlFor="transfer-note">
          Note{' '}
          <span className="font-normal text-muted-foreground">
            (facultative)
          </span>
        </Label>
        <Textarea
          id="transfer-note"
          rows={2}
          maxLength={5000}
          disabled={mutation.isPending}
          {...register('note')}
        />
        {error('note')}
      </div>
      {mutation.error && (
        <p role="alert" className="text-sm text-destructive">
          {mutation.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2 pt-2">
        <Button
          type="button"
          variant="outline"
          disabled={mutation.isPending}
          onClick={onCancel}
        >
          Annuler
        </Button>
        <Button type="submit" disabled={mutation.isPending}>
          {mutation.isPending && (
            <LoaderCircle className="animate-spin" aria-hidden="true" />
          )}
          {mutation.isPending
            ? transfer
              ? 'Enregistrement…'
              : 'Création…'
            : transfer
              ? 'Enregistrer'
              : 'Créer le virement'}
        </Button>
      </div>
    </form>
  )
}
