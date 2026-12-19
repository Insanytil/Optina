import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/privacy')({
  component: PrivacyPage,
})

const UPDATED = '27 novembre 2026'
const CONTACT = 'lucien.vervaeren.pro@gmail.com'

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-2">
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      <div className="grid gap-2 text-sm leading-relaxed text-muted-foreground">
        {children}
      </div>
    </section>
  )
}

/** Public page, reachable without an account (required by the bank aggregator). */
function PrivacyPage() {
  return (
    <main className="min-h-svh bg-muted/40 px-4 py-10">
      <article className="mx-auto grid max-w-2xl gap-8 rounded-xl border bg-card p-6 sm:p-10">
        <header className="grid gap-1">
          <p className="text-sm font-semibold">Optina</p>
          <h1 className="text-2xl font-semibold tracking-tight">
            Politique de confidentialité
          </h1>
          <p className="text-sm text-muted-foreground">Dernière mise à jour : {UPDATED}</p>
        </header>

        <Section title="Qui sommes-nous">
          <p>
            Optina est une application privée de gestion de budget personnel, utilisée
            par un cercle familial restreint. Elle n’est ni commercialisée ni ouverte au
            public. Le responsable du traitement est la personne qui l’exploite,
            joignable à l’adresse <a className="underline" href={`mailto:${CONTACT}`}>{CONTACT}</a>.
          </p>
        </Section>

        <Section title="Données traitées">
          <ul className="list-disc space-y-1 pl-5">
            <li>Votre compte Optina : adresse e-mail et mot de passe (stocké sous forme chiffrée).</li>
            <li>
              Si vous liez une banque : nom de la banque, IBAN et nom des comptes, soldes,
              et transactions (date, montant, libellé, contrepartie).
            </li>
            <li>
              Ce que vous saisissez vous-même : portefeuilles, catégories, budgets,
              récurrences, règles de classement et notes.
            </li>
          </ul>
          <p>
            Optina n’a jamais accès à vos identifiants bancaires : l’authentification se
            fait directement auprès de votre banque.
          </p>
        </Section>

        <Section title="Pourquoi">
          <p>
            Uniquement pour vous afficher vos dépenses, revenus, budgets et prévisions.
            Les données ne sont ni vendues, ni utilisées à des fins publicitaires, ni
            utilisées pour du profilage. La base légale est votre consentement, que vous
            donnez en liant votre banque et que vous pouvez retirer à tout moment.
          </p>
        </Section>

        <Section title="Accès aux comptes bancaires">
          <p>
            La lecture de vos comptes passe par Enable Banking Oy (Finlande), prestataire
            agréé d’informations sur les comptes au sens de la directive européenne DSP2.
            L’accès est en lecture seule : aucun paiement ne peut être initié. Votre
            accord est limité dans le temps (généralement 90 à 180 jours, selon la
            banque) et doit être renouvelé explicitement.
          </p>
        </Section>

        <Section title="Où et combien de temps">
          <p>
            Les données sont stockées sur un serveur privé situé dans l’Union européenne,
            accessible uniquement aux appareils autorisés de la famille. Elles sont
            conservées tant que votre compte Optina existe. Les sauvegardes chiffrées
            sont effacées au plus tard 30 jours après la suppression des données.
          </p>
        </Section>

        <Section title="Partage">
          <p>
            Aucun partage avec des tiers, à l’exception d’Enable Banking pour la
            connexion bancaire et de l’hébergeur du serveur, qui n’a pas accès au contenu.
          </p>
        </Section>

        <Section title="Vos droits">
          <p>
            Vous pouvez à tout moment accéder à vos données, les corriger, les exporter
            ou les faire supprimer, et retirer votre consentement bancaire : depuis
            Paramétrage › Banques (bouton de déconnexion), auprès de votre banque, ou en
            écrivant à <a className="underline" href={`mailto:${CONTACT}`}>{CONTACT}</a>.
            Vous pouvez aussi introduire une réclamation auprès de l’Autorité de
            protection des données (autoriteprotectiondonnees.be).
          </p>
        </Section>
      </article>
    </main>
  )
}
