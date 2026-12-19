# Virements

Un virement déplace de l'argent entre deux portefeuilles du même utilisateur. Il est
stocké comme deux mouvements `kind=transfer` qui partagent `transfer_id` : une jambe
`expense` sur le portefeuille source, une jambe `income` sur la destination. Chaque
jambe connaît le portefeuille de l'autre (`counterpart_wallet_id`).

- Les soldes suivent les deux jambes ; les statistiques, budgets et répartitions, qui
  ne gardent que `kind=standard`, les ignorent.
- Une jambe ne change jamais de portefeuille. `PATCH /transfers/{id}` change libellé,
  note, et montant et date si aucune jambe ne vient de la banque.
- `DELETE /transfers/{id}` supprime les jambes saisies ; une jambe importée de la banque
  redevient un mouvement ordinaire « À classer ».
- `POST /transfers/link` transforme un mouvement ordinaire (non récurrent) en jambe : avec
  `counterpart_id` (autre portefeuille, sens opposé, même montant) ou `wallet_id` (l'autre
  jambe est créée). `GET /transfers/candidates?transaction_id=` propose les correspondances
  à cinq jours au plus.
- `PATCH`/`DELETE /transactions/{id}` refusent une jambe de virement.
- La synchro bancaire rapproche une jambe saisie à la main de son écriture bancaire.

Specs : `docs/produit/specs-design.md` (I1).

```sh
RUN_POSTGRES_TESTS=1 uv run python -m pytest -q tests/test_transfer_postgres.py
```
