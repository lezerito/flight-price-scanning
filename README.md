# flight-price-scanning

Surveillance automatique du prix des vols **Japon → New York** : aller simple,
classe économique, départ entre le **17 et le 27 février 2027**, 1 escale
maximum (les longues escales sont acceptées).

Chaque jour, le système relève les prix auprès de plusieurs sources et les
enregistre dans un historique. Il repère les bonnes affaires, envoie un email
récapitulatif et met à jour un tableau de bord en ligne.

- **Tableau de bord** : https://lezerito.github.io/flight-price-scanning/
- **Email** : un récapitulatif chaque jour, avec les bonnes affaires en haut
  quand il y en a. Il arrive tous les jours, même sans affaire : s'il manque
  un jour, c'est que quelque chose est cassé.
- **Prix en euros**, à vérifier sur le site de réservation avant d'acheter.

---

## Sommaire

1. [Fonctionnement](#1-fonctionnement)
2. [Les sources de prix](#2-les-sources-de-prix)
3. [L'email quotidien](#3-lemail-quotidien)
4. [Le tableau de bord](#4-le-tableau-de-bord)
5. [Les règles d'alerte](#5-les-règles-dalerte)
6. [Le scan Google sur le Mac](#6-le-scan-google-sur-le-mac)
7. [Configuration](#7-configuration)
8. [Installation depuis zéro](#8-installation-depuis-zéro)
9. [Lancer et tester en local](#9-lancer-et-tester-en-local)
10. [Organisation des fichiers](#10-organisation-des-fichiers)
11. [Dépannage](#11-dépannage)
12. [Limites connues](#12-limites-connues)

---

## 1. Fonctionnement

Deux machines travaillent chaque jour, à environ deux heures d'intervalle
(heures du Japon) :

```
 08:00  Mac (à la maison)                    10:23  GitHub Actions (cloud)
 ─────────────────────────                   ──────────────────────────────
 Scan Google Flights gratuit                 1. Interroge Aviasales et SerpApi
 66 recherches (6 villes × 11 jours)         2. Charge le fichier envoyé par le Mac
 → envoie un fichier JSON sur GitHub  ───►   3. Enregistre tout dans la base SQLite
   (data/inbox/)                             4. Détecte les bonnes affaires
                                             5. Envoie l'email
                                             6. Reconstruit le tableau de bord
                                             7. Sauvegarde base + tableau sur GitHub
```

- **Le cloud (GitHub Actions)** fait le gros du travail, sans qu'aucun
  ordinateur ne doive rester allumé. GitHub retarde souvent ses tâches
  programmées, parfois de plus de 18 h, voire en saute certaines. Le scan est
  donc programmé **4 fois par jour** (01:23, 07:23, 13:23 et 19:23 UTC). Le
  premier qui passe fait le travail, les suivants s'arrêtent tout de suite.
- **Le Mac** s'occupe uniquement du scan Google Flights gratuit : Google
  bloque cet outil depuis les serveurs de GitHub, mais pas depuis une
  connexion à la maison.
- **La base de données** (`data/prices.sqlite`) est la mémoire du système.
  Elle conserve tous les prix relevés depuis le 17 juillet 2026, ce qui
  permet de savoir si un prix est bas par rapport aux semaines précédentes.

## 2. Les sources de prix

| Source | Où elle tourne | Coût | Ce qu'elle couvre | Bagage en soute |
|---|---|---|---|---|
| **Google Flights (Mac)** | Mac, 08:00 | gratuit | Les 6 villes (Tokyo, Osaka, Nagoya, Fukuoka, Sapporo, Okinawa) × les 11 jours, chaque jour | Prix **avec** 1 bagage inclus |
| **Google (SerpApi)** | cloud | gratuit, 250 recherches/mois | 7 jours par jour, en rotation, depuis HND, NRT, KIX, FUK et CTS | Inconnu |
| **Aviasales** (Travelpayouts) | cloud | gratuit | Tout le mois, mais seulement les prix récemment cherchés par d'autres internautes | Lu dans le lien de réservation |

**À savoir sur chaque source**

- **Google Flights (Mac)** est la source la plus complète, avec environ
  420 vols par jour. Elle ne fonctionne que si le Mac a été allumé dans les
  26 dernières heures.
- **SerpApi** passe par l'API officielle de Google Flights. Avec plusieurs
  aéroports de départ, certaines recherches ne renvoient rien (5 sur 7 le
  17 décembre). Au-delà de 5 aéroports, elle ne renvoie plus aucun résultat.
- **Aviasales** ne cherche pas les vols lui-même : il garde en mémoire les
  prix trouvés par ses utilisateurs pendant les ~48 dernières heures.
  Japon → New York en février est peu cherché, donc la source est souvent
  vide (aucun prix entre le 17 et le 27 février depuis le 12 décembre). Ce
  n'est pas une panne : la couverture devrait s'améliorer à l'approche du
  départ.

**Sources abandonnées** : Amadeus (service fermé le 17/07/2026) et Duffel
(payant).

## 3. L'email quotidien

Envoyé depuis Gmail aux adresses de la variable `MAIL_TO`. Il contient, dans
l'ordre :

1. **🔥 Les bonnes affaires** (s'il y en a) : le prix, la raison de l'alerte et
   l'itinéraire complet. L'objet de l'email commence alors par
   « 🔥 Flight deal ».
2. **Le récapitulatif** :
   - le meilleur prix du jour et son évolution depuis le scan précédent ;
   - la médiane des 30 derniers jours ;
   - **l'avis de Google** (prix bas, normal ou élevé, et fourchette
     habituelle), quand Google le fournit ;
   - les 8 vols les moins chers, chacun avec ses vols, escales, durées,
     bagage, source et lien de réservation.
3. **« Sources today »** : combien de vols chaque source a trouvés et, si
   une source est vide, pourquoi (✅ = a fonctionné, ⚠️ = vide ou en
   retard).
4. Les éventuelles erreurs d'API.

**Bagage en soute** : les tarifs sans bagage sont gardés, car le bagage peut
s'ajouter à la réservation. Chaque vol l'indique :

- **✓ 1 bag, fee in price** : prix avec bagage (Google Flights via le Mac) ;
- **✓ 1 pc, 23 kg** : bagage inclus dans le tarif (Aviasales) ;
- **not incl. — add at booking** : sans bagage, à ajouter en payant ;
- **unknown** : information non disponible (SerpApi).

Attention : un vol Google « avec bagage » peut sembler plus cher qu'un vol
Aviasales sans bagage alors qu'il est en réalité moins cher.

## 4. Le tableau de bord

https://lezerito.github.io/flight-price-scanning/ est mis à jour à chaque scan
et contient :

- **Cheapest offers** : les vols les moins chers du dernier scan ;
- **Daily best price** : la courbe du meilleur prix jour après jour ;
- **Month calendar** : le prix le plus bas pour chaque jour de départ ;
- **Detected deals** : l'historique des alertes ;
- **Manual search** : un formulaire (départ, arrivée, dates, classe) qui ouvre
  la recherche dans Google Flights.

Ne modifie pas `docs/index.html`, qui est régénéré à chaque scan. Pour
changer le tableau de bord, il faut modifier
`tools/dashboard_template.html`.

## 5. Les règles d'alerte

Le meilleur prix du jour (toutes sources et toutes villes confondues)
déclenche une alerte s'il remplit **au moins une** de ces conditions :

| Règle | Seuil actuel | Active dès |
|---|---|---|
| Prix sous le seuil fixe | < 450 € | le 1er jour |
| Parmi les 15 % les plus bas des 30 derniers jours **et** au moins 10 % sous la médiane | 15ᵉ centile, −10 % | 5 jours d'historique |
| Nettement sous la médiane des 30 derniers jours | −25 % | 5 jours d'historique |
| Sous le bas de la fourchette habituelle de Google pour cette date | — | quand Google donne son avis |

Pour éviter les répétitions, il n'y a pas de nouvelle alerte pendant 3 jours,
sauf si le prix baisse encore d'au moins 1 %. Tous les seuils se règlent
dans `config.json` → `deal_rules` (voir [Configuration](#7-configuration)).

## 6. Le scan Google sur le Mac

### Ce qui est installé

| Élément | Emplacement |
|---|---|
| Copie du projet dédiée au scan | `~/.flight-scanner/repo` |
| Environnement Python | `~/.flight-scanner/repo/.venv` |
| Journal | `~/.flight-scanner/scan.log` |
| Tâche programmée (launchd) | `~/Library/LaunchAgents/com.flightscanner.google.plist` |

La copie est rangée hors du dossier Documents, car macOS empêche les tâches
automatiques d'y accéder. Elle envoie ses résultats sur GitHub avec la
connexion de l'outil `gh`.

### Horaire

Le scan part tous les jours à **08:00** (heure du Mac). Si le Mac est en
veille à ce moment-là, il part au réveil. S'il est éteint toute la journée,
il est sauté ce jour-là, et l'email le signale par un ⚠️.

### Commandes utiles

```bash
# Installer, ou mettre à jour après une modification du code
bash tools/mac/install.sh

# Changer l'heure (ici 7 h 30)
bash ~/.flight-scanner/repo/tools/mac/install.sh 7 30

# Lancer un scan tout de suite
launchctl kickstart gui/$(id -u)/com.flightscanner.google

# Voir le journal
tail -f ~/.flight-scanner/scan.log

# Vérifier l'état de la tâche (runs = nombre de lancements, last exit code 0 = OK)
launchctl print gui/$(id -u)/com.flightscanner.google | grep -E "state|runs|last exit"

# Scanner sans rien envoyer (test)
~/.flight-scanner/repo/.venv/bin/python ~/.flight-scanner/repo/tools/mac_google_scan.py --dry-run

# Désinstaller
bash ~/.flight-scanner/repo/tools/mac/install.sh uninstall
```

Le scan se met à jour tout seul : il récupère la dernière version du code
avant chaque lancement. Il faut relancer `install.sh` seulement si
`requirements.txt` change.

### Le fichier envoyé

Chaque scan dépose `data/inbox/google_flights-<date heure UTC>.json`, qui
contient l'heure du scan, le nombre de recherches, les erreurs et les vols.
Le scan cloud utilise le fichier le plus récent s'il a moins de 26 h, et
supprime les fichiers de plus de 3 jours.

## 7. Configuration

Tout se règle dans `config.json`.

**La surveillance (`watches`)**

| Champ | Valeur actuelle | Rôle |
|---|---|---|
| `origins` | TYO, OSA, NGO, FUK, SPK, OKA | Villes de départ (codes de ville IATA) |
| `destination` | NYC | Ville d'arrivée (JFK, EWR et LGA) |
| `months` | `["2027-02"]` | Mois de départ (Aviasales ne travaille que par mois entier) |
| `depart_from` / `depart_to` | 2027-02-17 / 2027-02-27 | Fenêtre de départ au jour près |
| `max_transfers` | 1 | Nombre d'escales maximum |
| `cabin` | ECONOMY | La classe affaires n'est pas proposée par les sources gratuites |

Une surveillance dont la fenêtre est passée est ignorée automatiquement,
mais ses prix restent dans la base. Pour surveiller un autre trajet, il
suffit d'ajouter un bloc dans `watches`.

**Les alertes (`deal_rules`)** : `absolute_below_eur` (seuil fixe),
`percentile_trigger` et `percentile_min_drop_pct`, `economy_drop_pct`,
`history_window_days`, `min_history_days`, `google_below_typical`
(`true`/`false`).

**Les sources (`sources`)**

- `travelpayouts.enabled` ;
- `serpapi` : `searches_per_day` (7 pour tenir dans 250 par mois),
  `origin_airports` (5 au maximum), `destination_airports` ;
- `google_flights` : `enabled` doit rester `false` (sinon le cloud tente le
  scan et se fait bloquer), `mac_job: true` (l'email signale l'absence du
  scan Mac), `checked_bags: 1`.

**L'email (`recap`)** : `top_n` fixe le nombre de vols listés (8).

## 8. Installation depuis zéro

Seulement utile pour remonter le projet ailleurs : tout est déjà en place.

1. **Clés et accès**
   - Travelpayouts (gratuit) : https://www.travelpayouts.com → profil → API
     token.
   - SerpApi (gratuit, 250/mois) : https://serpapi.com → clé API.
   - Mot de passe d'application Gmail :
     https://myaccount.google.com/apppasswords
2. **Secrets GitHub** (Settings → Secrets and variables → Actions, ou en
   ligne de commande avec `gh secret set NOM --body "..."`) :
   `TRAVELPAYOUTS_TOKEN`, `SERPAPI_KEY`, `GMAIL_ADDRESS`,
   `GMAIL_APP_PASSWORD` et `MAIL_TO` (plusieurs adresses séparées par des
   virgules).
3. **GitHub Pages** : Settings → Pages → Deploy from branch → `main` /
   `docs/`.
4. **Mac** : `bash tools/mac/install.sh` (nécessite `gh auth login`).

Pour lancer un scan à la main : onglet Actions → *daily-flight-scan* →
*Run workflow*. Cocher *skip_email* pour ne pas envoyer d'email. Un
lancement manuel scanne toujours, même si le scan du jour a déjà eu lieu.

## 9. Lancer et tester en local

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env              # remplir les clés
set -a; source .env; set +a

# Tester sur une COPIE de la vraie base, sans envoyer d'email
cp data/prices.sqlite /tmp/test.sqlite
unset GMAIL_ADDRESS GMAIL_APP_PASSWORD MAIL_TO
FLIGHT_DB=/tmp/test.sqlite .venv/bin/python tools/run_daily.py
open .tmp/last_email.html         # aperçu de l'email
git checkout docs/                # annuler le tableau de bord de test
```

- `FLIGHT_DB` : chemin d'une autre base, pour ne jamais toucher la vraie.
- `FLIGHT_INBOX` : dossier où lire et écrire les fichiers du Mac (tests).
- `--mock` : données inventées, sans aucun appel aux API. À n'utiliser
  qu'avec une base vide, et jamais avec la vraie base.
- `--once-a-day` : ne fait rien si le scan du jour (date UTC) a déjà eu lieu.
  Le cloud l'utilise.

## 10. Organisation des fichiers

```
config.json                  Surveillance, seuils d'alerte, sources
data/prices.sqlite           Historique des prix (NE JAMAIS SUPPRIMER)
data/inbox/                  Fichiers envoyés par le Mac
docs/index.html              Tableau de bord (généré)
.github/workflows/daily-scan.yml   Scan cloud (4 créneaux/jour)
tools/
  run_daily.py               Enchaîne : scan → alertes → email → tableau de bord
  scan.py                    Interroge les sources, charge le fichier du Mac
  travelpayouts_client.py    Aviasales (+ lecture du bagage dans le lien)
  serpapi_client.py          Google Flights via SerpApi (+ avis de prix Google)
  google_flights_client.py   Google Flights gratuit (fast-flights)
  mac_google_scan.py         Le scan lancé par le Mac
  mac/install.sh             Installe ou désinstalle la tâche du Mac
  detect_deals.py            Règles d'alerte + données du récapitulatif
  send_alert.py              Construction et envoi de l'email
  itinerary.py               Détail des vols (vols, escales, durées)
  build_dashboard.py         Génère docs/index.html
  dashboard_template.html    Modèle du tableau de bord
  db.py                      Schéma de la base
workflows/flight_scan.md     Procédure technique détaillée et décisions
log.md                       Journal daté du projet
CLAUDE.md                    Consignes pour l'assistant de code
```

**Tables de la base**

- `observations` : un prix relevé (date du scan, source, aéroports, date de
  départ, prix, compagnie, escales, bagage, itinéraire, lien) ;
- `deals` : les alertes envoyées ;
- `google_insights` : l'avis de prix de Google par date de départ ;
- `runs` : un jour = un scan terminé (sert à éviter les doublons).

## 11. Dépannage

| Symptôme | Cause probable | Que faire |
|---|---|---|
| Pas d'email aujourd'hui | GitHub en retard, ou un scan en échec | Onglet Actions, ou `gh run list --workflow=daily-scan.yml` ; lire le journal du run en rouge |
| ⚠️ « no fresh scan from the Mac » | Mac éteint ou tâche en échec | `tail ~/.flight-scanner/scan.log` ; relancer avec `launchctl kickstart …` |
| Google Flights (Mac) : beaucoup d'erreurs | Google a changé sa page ou bloque | Le journal du Mac montre l'erreur ; mettre à jour `fast-flights` dans `requirements.txt` puis relancer `install.sh` |
| ⚠️ Aviasales : 0 vol | Personne n'a cherché ces dates récemment | Normal pour ce trajet (voir [section 2](#2-les-sources-de-prix)) |
| SerpApi : « no results » | Recherche multi-aéroports capricieuse | Réduire `origin_airports` ; les recherches vides comptent quand même dans le quota |
| SerpApi : erreur de quota | 250 recherches dépassées | Attendre le mois suivant ou baisser `searches_per_day` |
| Le Mac n'arrive pas à envoyer sur GitHub | Connexion `gh` expirée | `gh auth status`, puis `gh auth login` ; le fichier part au scan suivant |

## 12. Limites connues

- Les prix sont **indicatifs** : le cache Aviasales a jusqu'à ~48 h, et
  Google peut afficher un tarif qui a changé depuis. Il faut toujours
  vérifier avant d'acheter.
- **Classe économique uniquement** : aucune source gratuite ne fournit la
  classe affaires.
- **Aller simple uniquement** : Aviasales refuse les allers-retours de plus
  de 30 jours. Le retour se suit donc comme un second aller simple.
- L'avis de prix de Google n'a pas encore été reçu avec les recherches
  multi-aéroports de SerpApi. Une recherche par ville (Tokyo → New York)
  pourrait corriger ça, mais ce n'est pas encore testé.
- Les dates sont en **UTC** dans le cloud, mais le scan Mac part à l'heure
  locale (JST). Un décalage d'une date entre les deux est normal.
