# Radar PS5 v2

Le veilleur vérifie 19 fiches toutes les 5 minutes sur les serveurs de GitHub, même quand ton PC est éteint. Il t'envoie une notification sur ton téléphone (appli ntfy) dès qu'une PS5 est disponible à un prix correct.

## Ce qu'il surveille

| Enseigne | Fiches |
|---|---|
| Sony (playstation.com) | 13 fiches : Slim lecteur, 1 To, Digital Slim, 825 Go, Pro, Pro 2 To, et les packs Astro Bot, Fortnite, CoD et FC 26 |
| E.Leclerc | Slim lecteur, Digital Slim, Pro |
| Boulanger | Slim lecteur, Digital Slim, Pro (**uniquement depuis ton PC** : Boulanger ne répond pas aux serveurs GitHub) |

Dans le cloud, le radar surveille donc 16 fiches (Sony et Leclerc). Pour Boulanger, active son bouton « M'alerter » ou lance le script sur ton PC.

Prix maximum pour déclencher une alerte : 700 € (PS5 avec lecteur), 650 € (Digital), 950 € (Pro). Au-dessus, ce sont des revendeurs tiers, ignorés. Tu peux changer ces plafonds dans `MAX_PRICE`.

## Notifications que tu recevras

- 🚨 **PS5 EN STOCK** (priorité urgente) : touche la notification pour ouvrir la fiche. Rappel toutes les 20 min tant que le stock dure.
- 🟢 **Radar PS5 actif**, une fois par jour vers 9 h : le veilleur tourne toujours. **Si ce message n'arrive pas un matin, c'est que le radar est en panne.**
- ⚠️ **Fiche illisible** : un site bloque le veilleur depuis 30 min. ✅ Un message suit quand la fiche redevient lisible.

## Mise en ligne (une fois, environ 10 min)

1. Crée un compte sur https://github.com si tu n'en as pas.
2. Crée un dépôt **public** nommé `radar-ps5` (bouton « New repository »). Il doit être public, car GitHub ne limite pas les minutes de calcul pour un dépôt public. Ton sujet ntfy n'y apparaît pas.
3. Dans le dépôt, clique « uploading an existing file » et glisse dedans `ps5_watch.py`, `README.md` et `.gitignore`. Valide avec « Commit changes ».
4. Clique « Add file » puis « Create new file ». Tape comme nom `.github/workflows/radar.yml`, colle le contenu du fichier `radar.yml`, puis « Commit changes ».
5. Va dans **Settings**, puis **Secrets and variables**, puis **Actions**, puis **New repository secret**.
   Nom : `NTFY_TOPIC`. Valeur : ton sujet ntfy actuel (celui auquel ton téléphone est déjà abonné).
6. Onglet **Actions** : clique « Radar PS5 », puis « Run workflow ». Après environ 3 min, ouvre l'exécution. Le journal liste les 19 fiches et leur état. Tu reçois aussi le message « Radar PS5 actif ».

Ensuite, le radar tourne tout seul toutes les 5 minutes.

## Sur ton PC (facultatif)

Crée un fichier `topic.txt` à côté du script, avec ton sujet ntfy sur une seule ligne, puis lance :

    python ps5_watch.py --ping    (notification d'essai)
    python ps5_watch.py --test    (un passage détaillé)
    python ps5_watch.py           (surveillance continue, toutes les ~90 s)

Ne mets jamais `topic.txt` sur GitHub.

## Limites

- GitHub lance la vérification « toutes les 5 min » mais peut la retarder de quelques minutes aux heures chargées. Chaque lancement fait 2 passages, à 2 min d'écart.
- Les serveurs de GitHub ne passent pas par la même connexion que ton PC. Un site peut accepter ton PC et bloquer GitHub. Dans ce cas, tu reçois l'alerte « fiche illisible ».
- GitHub met en pause les tâches planifiées d'un dépôt public sans aucune modification pendant 60 jours. Pour relancer, il suffit de cliquer « Enable workflow » dans l'onglet Actions.
- Amazon, Cdiscount, Fnac, Darty, Micromania et Carrefour bloquent tous les robots, y compris depuis un PC personnel (testé le 30/11). Pour ces sites, utilise leur bouton « M'alerter ».
- Sur ses fiches, Sony déclare parfois « en stock » dans les données cachées alors que la page affiche « Non disponible à l'achat ». Le veilleur lit donc le bouton d'achat visible, et non ces données.
