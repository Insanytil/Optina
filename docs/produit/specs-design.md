# Specs de design : itérations I1 à I3

Ce document décrit le modèle, les règles métier, l'API et le langage visuel. Les écrans
sont détaillés dans [specs-ecrans.md](specs-ecrans.md).

---

## I1. Virements entre portefeuilles

### Principe

Un virement déplace de l'argent d'un portefeuille de l'utilisateur vers un autre. Il ne
s'agit ni d'une dépense ni d'une rentrée : **les soldes bougent, les statistiques non**.

Un virement est enregistré comme **deux jambes** dans `wallet_transactions` :

| Jambe | Portefeuille | `type` | `kind` |
|-------|--------------|--------|--------|
| Sortante | source | `expense` | `transfer` |
| Entrante | destination | `income` | `transfer` |

Ce choix garde intact tout le calcul de solde existant (somme signée des mouvements,
`adjust_balance`, historique de solde, synchro bancaire) : seules les statistiques, qui
filtrent déjà `kind = 'standard'`, ignorent automatiquement les virements, comme elles
ignorent déjà les soldes initiaux.

### Modèle

Colonnes ajoutées à `wallet_transactions` :

| Colonne | Type | Rôle |
|---------|------|------|
| `transfer_id` | UUID, nullable | Identifiant commun aux deux jambes |
| `counterpart_wallet_id` | UUID, nullable | Portefeuille de l'autre jambe, pour afficher « vers / depuis » sans jointure |

Contraintes :

- `kind IN ('standard', 'opening_balance', 'transfer')`.
- `(kind = 'transfer') = (transfer_id IS NOT NULL AND counterpart_wallet_id IS NOT NULL)`.
- `counterpart_wallet_id <> wallet_id`.
- Un seul `expense` et un seul `income` par `transfer_id` (index unique partiel sur `transfer_id, type`).
- `(counterpart_wallet_id, user_id)` référence `wallets(id, user_id)` en `RESTRICT`.
- La contrainte existante `kind = 'standard' OR category_id IS NULL` interdit déjà une catégorie sur un virement.

Le portefeuille d'une jambe ne change jamais : pour changer de portefeuille, on supprime
le virement et on en crée un autre. Ainsi `counterpart_wallet_id` reste toujours exact.

### Règles

1. **Création** : portefeuilles différents, tous deux à l'utilisateur ; montant > 0 ;
   date passée ou du jour ; libellé obligatoire (« Virement » proposé par défaut) ; note facultative.
   Les deux portefeuilles sont verrouillés dans l'ordre de leurs identifiants, puis les deux
   jambes et les deux ajustements de solde sont validés dans le même commit.
2. **Statistiques** : un virement n'entre ni dans les dépenses, ni dans les rentrées, ni
   dans la répartition par catégorie, ni dans les budgets. Il compte dans les soldes et dans
   le total net de la liste des transactions (qui est un mouvement de solde).
3. **Modification** : libellé et note toujours ; montant et date seulement si aucune jambe
   ne vient de la banque. Les deux jambes reçoivent les mêmes valeurs.
4. **Suppression** : une jambe saisie est supprimée et son effet sur le solde annulé ; une
   jambe importée de la banque **n'est pas supprimée** : elle redevient un mouvement ordinaire
   « À classer » et retourne dans la boîte de revue.
5. **Conversion** (« C'est un virement ») : un mouvement ordinaire existant devient la jambe
   d'un virement, soit en l'associant à un **mouvement correspondant** (autre portefeuille,
   type opposé, même montant), soit en **créant l'autre jambe** dans le portefeuille choisi,
   à la même date. La catégorie est retirée, le marqueur « doublon possible » aussi.
   Les mouvements générés par une récurrence ne sont pas convertibles (I4 les traitera).
6. **Correspondances proposées** : mouvements ordinaires d'un autre portefeuille, de type
   opposé, de même montant, à cinq jours au plus, hors récurrences ; les plus proches en date d'abord.
7. **Garde-fous** : `PATCH` et `DELETE /transactions/{id}` refusent une jambe de virement
   (409, « Ce mouvement fait partie d'un virement : modifiez le virement. »).
8. **Synchro bancaire** : une jambe saisie à la main peut être rapprochée de l'écriture
   bancaire, comme un mouvement ordinaire ; elle reste un virement et reçoit les données de la banque.

### API

| Méthode | Route | Corps / paramètres | Réponse |
|---------|-------|--------------------|---------|
| POST | `/transfers` | `from_wallet_id, to_wallet_id, amount, date, label, note?` | 201 `Transfer` |
| GET | `/transfers/{id}` | | `Transfer` |
| PATCH | `/transfers/{id}` | `amount, date, label, note?` | `Transfer` |
| DELETE | `/transfers/{id}` | | 204 |
| GET | `/transfers/candidates` | `transaction_id` | `Transaction[]` |
| POST | `/transfers/link` | `transaction_id` et soit `counterpart_id`, soit `wallet_id` | 201 `Transfer` |

`Transfer` = `{ id, amount, label, note, outgoing: Transaction, incoming: Transaction }`.
`Transaction` gagne `transfer_id` et `counterpart_wallet_id`. Le filtre `kind=transfer`
de `GET /transactions` liste les virements. Écritures sous jeton CSRF, comme le reste.

### Langage visuel

| Élément | Mouvement ordinaire | Virement |
|---------|--------------------|----------|
| Pastille de liste | Rond couleur de la catégorie racine | Icône `ArrowLeftRight` (lucide) grise, même taille |
| Sous-titre | Nom de la catégorie | « Virement vers {portefeuille} » / « Virement depuis {portefeuille} » |
| Montant | Rentrée en émeraude, dépense en couleur du texte | Toujours en `text-muted-foreground`, signe conservé (− sortant, + entrant) |
| Type (détail) | « Dépense » / « Rentrée » | « Virement sortant » / « Virement entrant » |
| Bouton d'action | « Ajouter une transaction » (émeraude, `Plus`) | « Virement » (contour, `ArrowLeftRight`) placé juste avant |

Le gris signale qu'un virement est **neutre** : ni gain, ni perte.

---

## I2. Prévisions tous portefeuilles

### Règles

- `GET /recurrences/forecast` accepte `wallet_id` **facultatif**. Sans lui, la prévision
  part de la **somme des soldes** de tous les portefeuilles et de toutes les récurrences actives.
- Chaque échéance renvoyée porte désormais `wallet_id`.
- Tous les portefeuilles sont verrouillés en lecture cohérente (ordre des identifiants),
  comme pour un seul.
- Sans portefeuille, la réponse est une prévision vide à 0 (pas d'erreur).
- I4 (virements récurrents) devra neutraliser les virements dans la vue consolidée :
  le champ `wallet_id` des échéances le permet déjà.

### Interface

- Le sélecteur de la page Prévisions commence par « Tous les portefeuilles ».
- C'est la valeur par défaut dès que l'utilisateur a au moins deux portefeuilles ;
  avec un seul, ce portefeuille reste choisi.
- En vue consolidée, chaque échéance affiche le nom de son portefeuille sous le libellé,
  avec la pastille de couleur du portefeuille.
- L'URL porte `?walletId=all` pour pouvoir partager ou recharger la vue.

---

## I3. Export CSV des transactions

### Règles

- `GET /transactions/export` accepte les mêmes filtres que `GET /transactions`
  (portefeuille, période, catégorie, type, kind, recherche, origine, à classer), sans pagination.
- Format pensé pour Excel et LibreOffice en français : UTF-8 avec BOM, séparateur `;`,
  décimales à virgule, dates `AAAA-MM-JJ`, une ligne d'en-tête.
- Colonnes : `Date ; Portefeuille ; Type ; Catégorie ; Libellé ; Montant ; Note ; Communication ; IBAN contrepartie ; Origine`.
  - Type : Dépense, Rentrée, Virement sortant, Virement entrant, Solde initial.
  - Catégorie : chemin complet, « Maison › Énergie ». Pour un virement : « → Épargne » ou « ← Courant ».
  - Montant : signé (dépense négative).
  - Origine : Saisie, Récurrence, Banque.
- Protection contre l'injection de formules : une cellule texte qui commence par `=`, `+`,
  `-`, `@`, tabulation ou retour chariot est préfixée d'une apostrophe.
- Ordre : date croissante, comme un relevé. Nom de fichier :
  `optina-{portefeuille|tous}-{du}-{au}.csv`.
- Plafond de 50 000 lignes par export (au-delà, 422 avec un message demandant de réduire la période).

### Interface

- Bouton « Exporter » (icône `Download`, variante fantôme, petite taille) dans le pied de la
  liste des transactions, à côté du nombre de mouvements. Il exporte **exactement ce qui est
  affiché** : période, portefeuille et filtres en cours.
- Le téléchargement est un lien direct (`<a download>`), sans fenêtre intermédiaire.

---

## Esquisses I4 à I7 (non implémentées)

- **I4 Virements récurrents** : `recurrences.counterpart_wallet_id` nullable ; une échéance
  génère un virement (deux jambes) au lieu d'un mouvement. Les prévisions par portefeuille
  comptent la jambe concernée ; la vue consolidée les ignore. Les budgets ne sont pas touchés.
- **I5 Transactions tous portefeuilles** : `wallet_id` déjà facultatif côté API ; l'écran ajoute
  « Tous » et une pastille portefeuille par ligne. L'export I3 suit.
- **I6 Compte** : routes FastAPI Users existantes pour le mot de passe ; liste des sessions
  depuis `auth_sessions`.
- **I7 Import CSV** : lecture du format I3, passage par `_import` de la synchro pour profiter
  du rapprochement et de la boîte de revue.
