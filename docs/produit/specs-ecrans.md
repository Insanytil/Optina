# Specs des écrans : itérations I1 à I3

Conventions : composants shadcn/ui déjà présents (`Dialog`, `Sheet`, `Button`, `NativeSelect`),
icônes lucide, textes en français, montants au format `fr-BE`. Chaque écran précise ses états
(chargement, vide, erreur, envoi en cours).

---

## E1. Bouton « Virement » (I1)

**Où** : barre d'outils du tableau de bord d'un portefeuille (à gauche de « Ajouter une
transaction ») et en-tête de la page Transactions (à côté de « Voir le tableau de bord »).

```
┌──────────────────────────────────────────────────────────────┐
│ Solde  Répartition  Transactions     [Déc. 2026 ▾] [⇄ Virement] [+ Ajouter une transaction] │
└──────────────────────────────────────────────────────────────┘
```

- Variante `outline`, icône `ArrowLeftRight`.
- Dans la barre du tableau de bord, déjà chargée, le bouton n'affiche que l'icône
  (infobulle et nom accessible « Nouveau virement ») jusqu'aux très grands écrans (`2xl`).
- Sur mobile (tableau de bord), le bouton apparaît dans la barre d'outils mobile, le bouton
  rond flottant reste réservé à « Ajouter une transaction ».

## E2. Fenêtre « Nouveau virement » (I1)

```
┌ Nouveau virement ─────────────────────────────┐
│ Déplacez de l'argent entre vos portefeuilles.  │
│ Il ne compte ni en dépense ni en rentrée.      │
│                                                │
│ De            [Compte courant        ▾]        │
│ Vers          [Épargne               ▾]        │
│ Montant       [ 500,00 ]   Date [2026-12-19]   │
│ Libellé       [ Virement              ]        │
│ Note          [                       ]        │
│                                                │
│                     [Annuler] [Créer le virement] │
└────────────────────────────────────────────────┘
```

- « De » est prérempli avec le portefeuille courant ; « Vers » avec le premier autre portefeuille.
- Choisir dans « Vers » le portefeuille de « De » inverse les deux.
- Validation (sous le champ, `text-destructive`) : « Choisissez deux portefeuilles différents. »,
  « Saisissez un montant positif avec au maximum 2 décimales. », « La date ne peut pas être dans
  le futur. », « Saisissez un libellé. ».
- Envoi : bouton désactivé, `LoaderCircle`, « Création… » ; la fenêtre ne se ferme pas pendant l'envoi.
- Erreur serveur : message `role="alert"` au-dessus des boutons.
- **Moins de deux portefeuilles** : la fenêtre affiche « Il faut au moins deux portefeuilles pour
  faire un virement. » et un lien « Créer un portefeuille » vers `/wallets`.
- Succès : fermeture, rafraîchissement des soldes et des listes, message d'état « Le virement a été enregistré. ».

## E3. Ligne de virement dans la liste des transactions (I1)

```
│ ⇄  Virement épargne                          −500,00 │
│    Virement vers Épargne                              │
```

- Icône `ArrowLeftRight` grise à la place de la pastille de catégorie.
- Montant en gris, signe conservé.
- Le total du jour et le total net de la liste incluent le virement (ce sont des mouvements de solde).

## E4. Filtre de type (I1)

Le sélecteur « Dépenses et rentrées » gagne une option : **Virements**.
« Dépenses » et « Rentrées » ne montrent plus que les mouvements ordinaires (`kind=standard`).

## E5. Détail d'un virement (panneau latéral) (I1)

```
┌ Virement épargne ──────────────── ✕ ┐
│ vendredi 19 décembre 2026           │
│ −500,00 €                           │
│ Type        Virement sortant        │
│ De          Compte courant          │
│ Vers        Épargne                 │
│ Origine     Saisie / Importée…      │
│ Note        …                       │
│ [✎ Modifier le virement] [🗑 Supprimer le virement] │
└─────────────────────────────────────┘
```

## E6. Fenêtre « Modifier le virement » (I1)

Même formulaire que E2, avec :
- « De » et « Vers » en lecture seule (texte) ;
- montant et date en lecture seule si une jambe vient de la banque, avec l'encadré
  « Ce virement vient de votre banque : le montant et la date ne peuvent pas être modifiés. » ;
- bouton « Enregistrer ».

## E7. Fenêtre « Supprimer le virement ? » (I1)

- Cas saisi : « Les deux mouvements seront supprimés et les soldes de {De} et {Vers} rétablis. »
- Cas avec jambe bancaire : « Les mouvements importés de la banque sont conservés et
  repassent dans « À classer ». Les autres sont supprimés. »
- Boutons « Annuler » / « Supprimer » (destructif), état d'envoi « Suppression… ».

## E8. « C'est un virement » : transformer un mouvement (I1)

**Accès** : bouton « C'est un virement » (icône `ArrowLeftRight`) dans le panneau de détail
d'un mouvement ordinaire non récurrent, et dans chaque ligne « À classer » de la boîte de revue
bancaire (à côté du choix de catégorie).

```
┌ Transformer en virement ──────────────────────┐
│ VIR SAVINGS 123   −500,00 · 19/12 · Courant    │
│                                                │
│ Mouvement correspondant                        │
│ ( ) 19/12 · VIR FROM CURRENT · +500,00 · Épargne │
│ ( ) 21/12 · Remboursement   · +500,00 · Livret  │
│ (•) Aucun : créer le mouvement dans [Épargne ▾] │
│                                                │
│              [Annuler] [Transformer en virement] │
└────────────────────────────────────────────────┘
```

- Les correspondances sont chargées à l'ouverture (`Chargement des correspondances…`).
- S'il y en a, la plus proche est présélectionnée ; sinon l'option « créer » l'est.
- Le sélecteur de l'option « créer » exclut le portefeuille du mouvement.
- Un seul portefeuille : message « Il faut au moins deux portefeuilles… » comme en E2.
- Succès : fermeture, message « Le mouvement est devenu un virement. », listes et boîte de revue rafraîchies.

## E9. Prévisions « Tous les portefeuilles » (I2)

```
Prévisions      [Tous les portefeuilles ▾] [3 mois|6 mois|12 mois] [Gérer les récurrences]
```

- Première option du sélecteur ; valeur par défaut avec deux portefeuilles ou plus.
- Cartes de synthèse, courbe, tableau mensuel : identiques, sur le solde consolidé.
- Liste « Prochaines échéances » : sous chaque libellé, pastille couleur + nom du portefeuille.
- « Gérer les récurrences » ouvre la page sans filtre de portefeuille.
- État vide : « Aucune échéance sur cette période » + « Créer une récurrence ».

## E10. Export CSV (I3)

```
│ 128 mouvements filtrés            [⭳ Exporter]   −1 240,55 │
```

- Dans le pied de la liste des transactions (tableau de bord et page Transactions).
- Visible dès qu'il y a au moins un mouvement.
- Lien direct de téléchargement, `aria-label="Exporter ces mouvements en CSV"`.
