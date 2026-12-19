# Analyse des besoins et feuille de route

_Décembre 2026, après la fusion de la synchronisation bancaire (PR #1)._

## 1. Besoins exprimés

Les besoins viennent de la présentation du produit (`README.md`) :

| # | Besoin | Formulation d'origine |
|---|--------|-----------------------|
| B1 | Plusieurs portefeuilles | « Gérer plusieurs portefeuilles et consulter leurs soldes, individuellement ou dans une vue d'ensemble. » |
| B2 | Revenus et dépenses classés | « Suivre les revenus et les dépenses, avec un classement par catégories et sous-catégories. » |
| B3 | Visualisation | « Tableaux de bord et graphiques par période et par catégorie. » |
| B4 | Budgets | « Définir des budgets et suivre leur progression dans le temps. » |
| B5 | Récurrences | « Planifier les mouvements récurrents (…) avec génération automatique des transactions à échéance. » |
| B6 | Prévisions | « Prévoir les soldes à venir à partir du solde actuel et des revenus et dépenses récurrents. » |
| B7 | Centraliser les mouvements | « Centraliser les entrées et sorties d'argent de plusieurs portefeuilles. » (rempli en grande partie par la synchro bancaire PSD2) |

## 2. Ce que propose l'application aujourd'hui

| Besoin | Couverture | Écrans / API |
|--------|-----------|--------------|
| B1 | ✅ Complet pour les soldes ; ⚠️ aucun mouvement **entre** portefeuilles | Mes portefeuilles, Vue globale, `/wallets`, `/wallets/overview` |
| B2 | ✅ Arbre de catégories, catégories limitées à certains portefeuilles, règles de classement automatique | Catégories, Transactions, `/transactions`, `/categories` |
| B3 | ✅ Tableau de bord par portefeuille (solde, répartition, transactions), vue globale | `/wallets/{id}/analytics`, `/category-breakdown` |
| B4 | ✅ Budgets répétitifs ou ponctuels, report, seuil d'alerte, historique | Suivi des budgets, Budgets de dépenses |
| B5 | ✅ Worker quotidien, pause, archivage, rattrapage | Récurrences, Accueil (calendrier) |
| B6 | ⚠️ Prévisions **par portefeuille uniquement** | Prévisions, `/recurrences/forecast?wallet_id=` |
| B7 | ✅ Import bancaire, boîte de revue, doublons ; ⚠️ aucune sortie des données | Banques, `/banking/*` |

## 3. Écarts relevés

### É1. Les virements entre portefeuilles faussent les statistiques (B1, B2, B3, B4)

Le module transactions l'indique : « Aucun transfert entre portefeuilles n'est exposé. »
Pour déplacer 500 € du compte courant vers l'épargne, l'utilisateur doit saisir une
dépense de 500 € et une rentrée de 500 €, chacune dans une catégorie. Conséquences :

- les dépenses et rentrées du mois sont gonflées de 500 € des deux côtés ;
- la catégorie choisie (« Épargne ») peut faire déborder un budget ;
- avec deux comptes bancaires liés, la synchronisation importe les deux jambes
  comme deux mouvements « À classer » que l'utilisateur ne peut classer correctement.

C'est l'écart le plus structurant : il touche la cohérence de toutes les statistiques
dès que l'on a plus d'un portefeuille, ce qui est la promesse principale du produit.

### É2. Pas de prévision consolidée (B1, B6)

Le besoin B1 parle d'une « vue d'ensemble » et l'Accueil montre déjà les échéances de
tous les portefeuilles. Mais la page Prévisions oblige à choisir un portefeuille :
impossible de savoir si, globalement, on passe le mois.

### É3. Les données ne sortent pas de l'application (B7)

On centralise tout, mais on ne peut rien en extraire : ni pour un tableur, ni pour
un comptable, ni comme sauvegarde personnelle.

### É4. Autres écarts, moins urgents

- **Virements récurrents** : l'épargne mensuelle automatique ne peut pas être une récurrence
  sans fausser les stats (dépend de É1).
- **Transactions tous portefeuilles** : la page Transactions travaille sur un portefeuille à la fois.
- **Compte utilisateur** : pas de changement de mot de passe dans l'interface.
- **Import CSV** pour les banques non couvertes par Enable Banking.
- **Objectifs d'épargne** (cible + date) : non demandés explicitement, à valider.

## 4. Itérations proposées

L'ordre suit les dépendances : chaque itération garde l'ensemble cohérent avant d'élargir.

| Itération | Contenu | Écarts | Statut |
|-----------|---------|--------|--------|
| **I1 — Virements entre portefeuilles** | Nouveau type de mouvement `transfer` à deux jambes, exclu des stats et des budgets ; saisie, modification, suppression ; conversion d'un mouvement existant (ou importé) en virement | É1 | **Implémentée dans cette branche** |
| **I2 — Prévisions tous portefeuilles** | Option « Tous les portefeuilles » sur la page Prévisions, solde consolidé, portefeuille de chaque échéance | É2 | **Implémentée dans cette branche** |
| **I3 — Export CSV des transactions** | Export des mouvements filtrés (période, portefeuille, catégorie, recherche) au format tableur | É3 | **Implémentée dans cette branche** |
| I4 — Virements récurrents | Une récurrence peut viser un portefeuille de destination ; les prévisions par portefeuille en tiennent compte, la consolidée les neutralise | É4 | À faire, dépend de I1 |
| I5 — Transactions tous portefeuilles | Option « Tous » sur la page Transactions, colonne portefeuille | É4 | À faire |
| I6 — Compte et sécurité | Page « Mon compte » : e-mail, mot de passe, sessions actives | É4 | À faire |
| I7 — Import CSV | Import d'un relevé CSV avec la même boîte de revue que la synchro | É4 | À faire, réutilise I3 pour le format |

Les specs détaillées de I1 à I3 sont dans [specs-design.md](specs-design.md) (modèle,
règles, API, langage visuel) et [specs-ecrans.md](specs-ecrans.md) (écrans et états).
I4 à I7 y sont esquissés pour vérifier que les choix d'I1 à I3 ne les bloquent pas.
