import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import ts from 'typescript'

const zod = JSON.stringify(import.meta.resolve('zod'))
async function load(path, replacements = {}) {
  let output = ts
    .transpileModule(await readFile(new URL(path, import.meta.url), 'utf8'), {
      compilerOptions: {
        module: ts.ModuleKind.ESNext,
        target: ts.ScriptTarget.ES2022,
      },
    })
    .outputText.replaceAll("'zod'", zod)
  for (const [from, to] of Object.entries(replacements))
    output = output.replaceAll(from, to)
  return `data:text/javascript;base64,${Buffer.from(output).toString('base64')}`
}
const formValues = await load('../src/features/transactions/form-values.ts')
const model = await import(
  await load('../src/features/transfers/transfer-model.ts', {
    "'../transactions/form-values'": JSON.stringify(formValues),
  })
)

const names = { a: 'Courant', b: 'Épargne' }
const name = (id) => names[id] ?? ''

test('subtitle names the other side of the transfer', () => {
  const leg = { kind: 'transfer', counterpart_wallet_id: 'b' }
  assert.equal(
    model.transferSubtitle({ ...leg, type: 'expense' }, name),
    'Virement vers Épargne',
  )
  assert.equal(
    model.transferSubtitle({ ...leg, type: 'income' }, name),
    'Virement depuis Épargne',
  )
})

test('only ordinary, non-recurring movements can become transfers', () => {
  assert.equal(
    model.canBecomeTransfer({ kind: 'standard', type: 'expense' }),
    true,
  )
  assert.equal(
    model.canBecomeTransfer({
      kind: 'standard',
      type: 'expense',
      recurrence_id: 'r',
    }),
    false,
  )
  assert.equal(
    model.canBecomeTransfer({ kind: 'transfer', type: 'expense' }),
    false,
  )
  assert.equal(
    model.canBecomeTransfer({ kind: 'opening_balance', type: 'income' }),
    false,
  )
})

test('type filter keeps transfers out of expenses and income', () => {
  assert.deepEqual(model.movementFilterParams(''), { type: '', kind: '' })
  assert.deepEqual(model.movementFilterParams('expense'), {
    type: 'expense',
    kind: 'standard',
  })
  assert.deepEqual(model.movementFilterParams('transfer'), {
    type: '',
    kind: 'transfer',
  })
})

test('new transfer needs two different wallets', () => {
  const values = {
    from_wallet_id: 'a',
    to_wallet_id: 'a',
    amount: '10',
    date: '2020-01-01',
    label: 'Virement',
    note: '',
  }
  const same = model.transferFormSchema(false).safeParse(values)
  assert.equal(same.success, false)
  assert.equal(
    same.error.issues[0].message,
    'Choisissez deux portefeuilles différents.',
  )
  assert.equal(
    model.transferFormSchema(false).safeParse({ ...values, to_wallet_id: 'b' })
      .success,
    true,
  )
  // Editing keeps the wallets: they are not checked again.
  assert.equal(model.transferFormSchema(true).safeParse(values).success, true)
})
