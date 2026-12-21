# Boc@l Laser

**Un logiciel autonome pour les lasers xTool P2 et F1 Ultra et la laser CO2
Robotseed du Boc@l (Smoothieboard pilotée par OctoPrint) sous Linux, avec une
interface proche de xTool Studio.**

Anciennement « Atelier Laser » : ce logiciel faisait partie du dépôt de
l'extension Inkscape xTool (`~/Documents/claude/xtool-inkscape`). Il en est
maintenant séparé et a été renommé quand la laser Robotseed a été ajoutée. Il
garde sa propre copie du code des machines xTool (`xtool_common.py`,
`xtool_raster.py`) et de `materiaux.json`. Au premier lancement, il reprend les
réglages de `~/.config/atelier-laser` (machine, clé OctoPrint, matériaux
enregistrés, recalage de la caméra) dans `~/.config/bocal-laser`.

![Boc@l Laser](captures/bocal-laser.png)

## Installation

Quatre fichiers, construits depuis Linux :

| Version | Fichier | Construction |
|---|---|---|
| Linux (Debian, Ubuntu, Zorin, Mint) | `dist/bocal-laser_0.4.1_all.deb` | `bash construire_deb.sh` |
| Linux (autres distributions) | `dist/bocal-laser-0.4.1-linux.tar.gz` | même commande |
| Windows 10 et 11 (64 bits), installateur | `dist/BocalLaser-0.4.1-setup.exe` | `bash construire_setup.sh` |
| Windows 10 et 11 (64 bits), portable | `dist/BocalLaser-0.4.1-windows.zip` | `bash construire_windows.sh` |

### Linux

**Avec le paquet `.deb`** (Ubuntu 24.04, Zorin OS 18, Linux Mint 22,
Debian 13 et distributions proches) :

```
bash construire_deb.sh
sudo apt install ./dist/bocal-laser_0.4.1_all.deb
```

`apt` installe aussi les dépendances manquantes. Pour désinstaller :
`sudo apt remove bocal-laser`. Le paquet ne contient que des fichiers
Python et web : le même `.deb` sert sur tous les PC (`all`).

**Sans droits administrateur**, pour l'utilisateur courant seulement :

```
bash installer.sh
```

Dans les deux cas, Boc@l Laser apparaît dans le menu des applications.
On peut aussi le lancer avec la commande `bocal-laser`.

Il faut Python 3, numpy, Pillow, GTK 4 et WebKitGTK 6. Ces paquets sont
déjà présents sur Ubuntu 24.04, Zorin OS 18 et les distributions proches.
`installer.sh` indique ceux qui manquent. Sans WebKit, l'interface s'ouvre
dans le navigateur (`bocal_laser.py --navigateur`).

**Avec l'archive `.tar.gz`** : la décompresser, puis lancer `./installer.sh`
dans le dossier obtenu.

### Windows

**Le plus simple : l'installateur** `BocalLaser-0.4.2-setup.exe`. Double-cliquer
dessus et suivre les étapes. Il installe Boc@l Laser pour le compte courant,
sans droits administrateur, dans `%LOCALAPPDATA%\Programs\BocalLaser`, avec
un raccourci dans le menu Démarrer et un sur le Bureau. On le désinstalle
depuis Paramètres > Applications. Les réglages sont gardés. L'installateur
n'est pas signé : Windows SmartScreen peut afficher « Windows a protégé votre
ordinateur ». Cliquer alors sur « Informations complémentaires », puis
« Exécuter quand même ».

**Version portable** : le zip est autonome : il contient Python 3.12 (version embarquée de
python.org) avec numpy, Pillow et pywebview. Rien d'autre à installer.

- **Essayer** : décompresser le zip, double-cliquer sur `Boc@l Laser.cmd`.
- **Installer** : double-cliquer sur `Installer (menu Démarrer et Bureau).cmd`.
  Le programme est copié dans `%LOCALAPPDATA%\Programs\BocalLaser`, sans
  droits administrateur, avec un raccourci dans le menu Démarrer et un sur
  le Bureau.
- **Si la fenêtre ne s'ouvre pas** : `Boc@l Laser (navigateur).cmd` ouvre
  l'interface dans le navigateur et affiche les messages d'erreur.

La fenêtre utilise le moteur Microsoft Edge WebView2, fourni avec Windows 11
et Windows 10 à jour. Sans lui, l'interface s'ouvre dans le navigateur.
Les réglages sont dans `%APPDATA%\bocal-laser`. « Convertir en chemin »
demande Inkscape installé dans Program Files.

`construire_windows.sh` télécharge Python embarqué (gardé dans
`~/.cache/bocal-laser-windows`) et les modules en version Windows avec pip.
Il faut `curl`, `unzip`, `zip` et ImageMagick (`convert`, pour l'icône).
`construire_setup.sh` emballe ce zip dans l'installateur avec NSIS
(`installateur.nsi`). Il prend `makensis` s'il est installé ; sinon, il
télécharge les paquets Ubuntu `nsis` et les décompresse dans `~/.cache/nsis`,
sans `sudo`.

### Premier lancement : réglages du lieu

Au premier lancement, Boc@l Laser demande où il est utilisé. **Boc@l
Chemillé** règle d'un coup la Robotseed (adresse 192.168.1.242, recalage de
la caméra, hauteur focale), le point de mesure de la P2 et l'envoi des temps
au tableur Nextcloud du Boc@l. *Autre lieu* part de réglages vierges. On
peut y revenir par *Fichier › Réglages du lieu…*.

Les profils sont les fichiers `profils/*.json` (réglages, lien Nextcloud et
fichiers de configuration comme `camera-robotseed.json`). La clé d'accès
OctoPrint n'y est pas : chaque poste la demande au premier envoi vers la
Robotseed.

## Ce qu'on retrouve de xTool Studio

| Zone | Contenu |
|---|---|
| En haut | menus Fichier, Édition, Affichage, Aide ; annuler et rétablir ; **Connecter l'appareil** et l'état de la machine |
| À gauche | outils : sélection, rectangle, ellipse, polygone ou étoile, ligne, texte, import |
| Barre des propriétés | X, Y, largeur, hauteur, proportions, rotation, miroir, police, alignement, ordre, dupliquer, supprimer |
| Canevas | plateau à l'échelle, règles en mm, grille, **Rafraîchir l'arrière-plan** (caméra P2), zoom |
| À droite | appareil, mode **Laser plat**, **Matériel**, **Épaisseur** et **Mesure automatique** ; **Paramètres de traitement** de l'objet sélectionné ; **Liste d'objets** |
| En bas à droite | **Encadrement** et **Démarrer** |

Comme dans xTool Studio, chaque objet a son propre **type de traitement** :

- **Marquage** : marquage en suivant le trait ;
- **Graver** : remplissage par balayage, pour les formes, les textes et les
  images (nuances de gris, tramage, noir et blanc) ;
- **Couper**.

### Réglages par couleur (comme VisiCut)

Un fichier SVG importé est séparé en un objet par couleur de trait, par
couleur de remplissage, plus un pour les textes et un pour les images. La
fenêtre « Réglages par couleur » s'ouvre alors. Pour chaque couleur, on choisit :

- le traitement : Couper, Marquage, Graver ou Ne pas traiter ;
- la puissance, la vitesse et le nombre de passes.

Les choix sont retenus pour chaque machine et appliqués d'office aux fichiers
suivants. La première fois, le trait rouge est coupé, les autres traits sont
marqués et les remplissages, textes et images sont gravés. La fenêtre se rouvre
par Édition → Réglages par couleur…, ou par le lien du même nom dans les
paramètres de l'objet.

Chaque objet a aussi sa puissance, sa vitesse, ses passes, son assistance
d'air et, pour la gravure, ses lignes par cm. L'ordre de travail est
toujours le même : gravures, puis contours, puis découpes.

**Démarrer** ouvre l'**aperçu du traitement** : trajets, durée estimée,
zone et réglages. On envoie ensuite le travail à la machine, ou on exporte
le G-code. La machine attend toujours l'appui sur son bouton.

## Robotseed du Boc@l (remplace VisiCut)

Dans « Connecter l'appareil », choisir **Robotseed (Boc@l)** et l'adresse du
Raspberry Pi d'OctoPrint (`192.168.1.242` par défaut).

- **Autorisation, une fois par ordinateur.** Boc@l Laser demande une clé à
  OctoPrint. Une fenêtre s'ouvre alors dans OctoPrint : se connecter, puis
  cliquer sur *Allow*. La clé est gardée dans `~/.config/bocal-laser/octoprint.json`,
  lisible par l'utilisateur seul. Si OctoPrint n'est pas relié à la
  Smoothieboard, Boc@l Laser le relie lui-même.
- **Réglages repris de VisiCut** (`config_laser_bocal.vcsettings`, machine
  « Haum-Laser-Robotseed-6040 ») :
  - G-code identique, avec `G92 X0 Y0 Z0` au début : **l'origine est la
    position de la tête au lancement**, dans le coin bas gauche du plateau
    (repéré par un viseur orange) ;
  - plateau de 1000 × 600 mm ;
  - puissance S de 0 à 1, vitesse maximale 100 mm/s (100 % dans VisiCut) ;
  - à la fin, l'extraction tourne encore 60 s.
- **Matériaux.** Les trois réglages Robotseed de VisiCut sont repris :
  Acrylique 1 mm (découpe et gravure) et MDF 1 mm (marquage). Les autres sont
  à ajouter au fil des essais (« Enregistrer comme matériau… »). Les 50
  matériaux allemands de VisiCut étaient réglés pour une Epilog Zing : ils ne
  sont pas repris.
- **Démarrer.** « Envoyer à OctoPrint » dépose le fichier dans OctoPrint sans
  le lancer. La découpe ne démarre qu'après avoir coché une liste de
  vérification : matériau et focale, origine, capot, extraction et
  refroidissement, présence. Le **suivi** montre l'avancement et le temps
  restant, avec Pause, Reprendre et Arrêter. L'arrêt envoie aussi `M5`.
- **Hauteur focale** (case « Hauteur focale » sous « Matériel »). Elle
  fonctionne comme les fichiers `test_focale_lentille100mm*.gcode` du Boc@l :
  - au début du travail, Z part de sa position (`G92 Z0`) puis va à la
    hauteur donnée (`G0 Z… F100`) ;
  - à la fin, Z revient à 0 ;
  - 0 = Z ne bouge pas ;
  - la valeur peut être enregistrée avec chaque matériau.
- **Suivi en direct** : la fenêtre de suivi montre la vidéo de la webcam
  d'OctoPrint (flux MJPEG). Si le flux n'est pas disponible, elle affiche
  une photo toutes les 1,5 s.
- **Prise d'origine.** Reprend la séquence `zeroxyz.gcode` du Boc@l : fins de
  course X, Y et Z, puis tête au coin avant gauche.
- **Encadrement.** La tête fait le tour du dessin, laser éteint (G0 seulement),
  puis revient à l'origine. Le mouvement est immédiat.
- **Caméra (webcam d'OctoPrint).** Elle filme le plateau en biais : il faut la
  recaler une fois.
  1. Faire la prise d'origine.
  2. Graver 4 croix sur un carton.
  3. Cliquer chaque croix sur la photo.

  La photo est ensuite redressée en vue de dessus sous le dessin. Le
  recalage est gardé dans `~/.config/bocal-laser/camera-robotseed.json`.
- **Gravure** (images et remplissages) : ligne par ligne, dans les deux sens.
  Un élan laser éteint est laissé en bout de ligne (v²/2a, accélération de
  1000 mm/s²), pour que les bords ne soient pas plus foncés.

## Utilisation

1. **Connecter l'appareil** : *Rechercher sur le réseau*, ou saisir
   l'adresse IP. *Travailler sans machine* permet de préparer un projet et
   d'exporter le G-code.
2. Choisir le **mode** (P2) : **Laser plat** ou **Panneau alvéolé**,
   puis le **matériau**. Il règle l'épaisseur et les paramètres des objets.
3. Dessiner, ou **importer** un SVG ou une image. On peut aussi glisser les
   fichiers sur le canevas. Un SVG en mm qui tient dans le plateau garde sa
   position : un dessin fait dans Inkscape sur une page de 600 × 305 mm
   tombe donc au même endroit.
4. Sélectionner chaque objet et choisir son traitement et ses réglages.
5. **Rafraîchir l'arrière-plan** (P2) pour placer le dessin sur la photo du
   plateau.
6. **Encadrement**, puis **Démarrer**.

### Matériaux de xTool Studio

Si xTool Studio est installé sur le même PC, ses matériaux apparaissent
dans la liste, dans le groupe **xTool Studio (réglages officiels)**. Ce sont
les réglages de xTool pour la P2 et pour la F1 Ultra (un matériau par
source laser : diode bleue ou infrarouge). Boc@l Laser les lit dans le
cache de xTool Studio (`~/.config/xTool Studio/IndexedDB/`), sans connexion
et sans rien y modifier.

Ce cache ne contient que les matériaux **déjà ouverts dans xTool Studio**.
Pour en avoir d'autres, il suffit de les sélectionner une fois dans xTool
Studio. Ils apparaissent au lancement suivant d'Boc@l Laser.

Les réglages repris sont la puissance, la vitesse, les passes, les lignes
par cm et le mode image. Sur la F1 Ultra, les images de xTool sont réglées
autrement (points par seconde) : elles ne sont pas reprises.

### Mes matériaux

Un réglage validé peut être ajouté à la liste avec **Enregistrer comme
matériau…**. Il est écrit dans `materiaux.json`. Avec le paquet `.deb`,
ce fichier est copié dans `~/.config/bocal-laser/` au premier
enregistrement.

### Panneau alvéolé (P2)

Avec le mode **Panneau alvéolé**, le champ **Épaisseur** devient
**Distance focale**, comme dans xTool Studio. C'est directement la hauteur
de travail de la tête : Z = distance focale, de 0 à 28 mm. Le panneau doit
être posé sur les supports de lamelle.

### Recaler la caméra de la P2 (4 croix)

L'arrière-plan de la P2 est redressé par le calibrage d'usine de la machine.
S'il reste décalé, le bouton **Recaler la caméra** (à côté de « Rafraîchir
l'arrière-plan ») le corrige avec 4 croix :

1. poser un carton de l'épaisseur habituelle, puis « Graver les 4 croix »
   (puissance et vitesse de marquage du matériau choisi) et appuyer sur le
   bouton de la machine ;
2. « Nouvelle photo », puis cliquer sur les 4 croix dans l'ordre. Une loupe
   aide à viser, et chaque point se cale tout seul sur le centre de la croix
   (à 0,1 mm près dans les essais) ;
3. « Enregistrer ».

La correction (décalage, échelle et biais) est gardée pour chaque P2, par
adresse, dans `camera-p2.json`. Elle vaut pour l'épaisseur du carton : si le
matériau est beaucoup plus épais (plus de 2 mm d'écart), un message prévient
qu'un petit décalage peut revenir. « Revenir au calibrage d'usine » retire la
correction.

### Mesure de la hauteur (P2)

**Mesure automatique**, sous **Épaisseur** ou **Distance focale**, mesure
le matériau avec le capteur infrarouge de la tête. La tête se déplace
laser éteint, puis revient à l'origine. Le point mesuré est au choix :

- le **centre de la sélection** (ou des objets, ou du plateau) ;
- **toujours le même point du plateau** : X et Y en mm, ou « Choisir sur le
  plateau » puis un clic. Une cible orange marque ce point sur le plateau.

Le capteur est environ 68 mm à droite du laser : la mesure n'est possible
qu'à partir de X = 70 mm. L'option **Mesurer automatiquement avant chaque
envoi** refait la mesure juste avant d'envoyer le travail, et le Z du
travail utilise la valeur mesurée. Le point et l'option sont retenus.

- **Laser plat** : la valeur mesurée est l'épaisseur (0 à 25 mm), et
  Z = 25 − épaisseur.
- **Panneau alvéolé** : la valeur mesurée va de −3 à 25 mm, et la distance
  focale vaut 25 − valeur, comme dans xTool Studio.

Cette fonction n'a pas encore été essayée sur la machine. Chaque mesure est
notée dans `~/.config/bocal-laser/mesures.log`, avec la réponse brute de
la P2. En cas d'échec, cette réponse est aussi affichée : elle sert à
corriger la fonction.

Les projets sont enregistrés dans des fichiers `.blaser` (JSON). Les anciens
projets `.alaser` d'Atelier Laser s'ouvrent toujours. Une
sauvegarde de secours est faite toutes les 20 secondes. Elle est proposée
au lancement suivant si le projet n'a pas été enregistré.

Les textes à marquer ou à couper doivent d'abord être convertis avec
**Convertir en chemin**. Cette fonction appelle Inkscape, en version
classique ou Flatpak.

## Temps de découpe

Boc@l Laser mesure le **temps réel d'usage** de chaque découpe ou gravure,
arrondi à la minute entamée.

- **Ce qui est compté** : après chaque envoi, le logiciel interroge la
  machine toutes les 1,5 s. Le temps compte du lancement du travail sur la
  machine (mode *P_WORKING* d'une xTool, état *Printing* d'OctoPrint pour la
  Robotseed) jusqu'à sa fin, **pauses comprises** : elles sont notées à part
  (*dont pauses*). L'attente du bouton de la machine n'est pas comptée. Un
  travail envoyé mais jamais lancé (45 min) n'est pas noté.
- **Minutes comptées** : le temps de laser d'une session est arrondi à la
  minute entamée (27 s → 1 min, 14 min 41 s → 15 min). Un travail hors
  session est arrondi seul.
- **Prénom seulement** : pour limiter les données personnelles (RGPD), on
  ne note que le prénom de l'usager (le premier mot saisi), avec une
  initiale en cas d'homonymes : « Marie D. ».
- **Sessions** : la pastille ⏱ en haut de la fenêtre indique l'usager en
  cours, son temps de laser et ses minutes comptées. Au premier envoi, si
  aucune session n'est ouverte, le logiciel demande *Qui utilise la
  laser ?*. **Terminer la session** affiche les minutes comptées.
- **Historique** (*Fichier › Historique des temps de découpe*) : sessions,
  temps et minutes comptées par usager et par mois, détail des travaux,
  export CSV du mois.
- **Tableur sur Nextcloud** : dans Nextcloud, partagez par lien un classeur
  `.xlsx` (ou un dossier) en cochant *Autoriser la modification*, de
  préférence avec un mot de passe, puis collez le lien dans *Historique ›
  Réglages*. Après chaque travail terminé, chaque poste relit le classeur,
  y remplace les lignes de son poste par son journal et le réécrit : feuilles
  *Par mois* (minutes comptées par usager, total du mois), *Sessions*,
  *Travaux* et *À lire*. Avec un lien vers un dossier, chaque poste y dépose
  aussi son journal (`journaux/temps-laser-<poste>.csv`) et le classeur
  s'appelle **Temps de découpe laser.xlsx**. Il s'ouvre dans Nextcloud
  Office, Excel ou LibreOffice. **Tant qu'un onglet du navigateur l'affiche
  dans l'éditeur en ligne (ONLYOFFICE, Nextcloud Office), il est verrouillé**,
  même sans modification : l'envoi attend que l'onglet soit fermé (nouvel
  essai toutes les 5 minutes). Pour le consulter sans bloquer les envois,
  ouvrez-le par un second lien de partage, en lecture seule. Avec un lien
  vers un dossier, le journal du poste passe même quand le classeur est
  ouvert : seul le classeur attend. Aucun compte Nextcloud n'est enregistré sur les postes,
  seulement le lien (et son mot de passe). Sans réseau, l'envoi est retenté
  toutes les 5 minutes et au lancement suivant. Le classeur étant réécrit à
  chaque travail, faites-en une copie pour l'annoter.
- **Journal local** : un fichier `temps-laser-<poste>.csv` par ordinateur,
  qui s'ouvre dans Excel ou LibreOffice (séparateur `;`). Il fait foi si
  Nextcloud est injoignable. Son dossier se règle aussi dans *Réglages*.
- Laissez Boc@l Laser ouvert pendant la découpe. S'il est fermé pendant un
  travail, le suivi reprend au lancement suivant. Le temps écoulé entre-temps
  est compté si la machine travaille encore, et la ligne du journal porte la
  mention *(logiciel fermé pendant le travail)*.
- Un travail lancé depuis un autre logiciel (xTool Studio, l'interface
  d'OctoPrint) n'est pas compté.

## Paramètres retenus d'un travail à l'autre

Les paramètres utilisés sont retenus pour chaque machine, chaque matériau et
chaque traitement (couper, marquage, graver, image) : puissance, vitesse,
passes, air, résolution. Un objet importé ou dessiné ensuite reprend ces
paramètres, et non plus les valeurs par défaut. Ils sont retenus dès qu'on
les modifie et à chaque envoi ou export. Ils sont gardés après la fermeture
du logiciel, comme le dernier matériau et l'épaisseur choisis.

## Limites

Machines xTool (voir aussi le README de l'extension Inkscape) :

- la gravure, l'encadrement et la caméra ne fonctionnent pas encore sur la F1 Ultra ;
- la mesure automatique de l'épaisseur n'a pas encore été testée sur la
  machine ;
- le **convoyeur d'alimentation** n'est pas encore pris en charge (voir
  `PROTOCOLE.md` dans le dépôt de l'extension) ;
- le mode **Panneau alvéolé** n'a pas encore été testé sur la machine.

Temps de découpe : les états *P_WORKING* et *P_PAUSE* des xTool restent à
vérifier sur la P2 et la F1 Ultra. Le chronomètre a été testé contre un
OctoPrint simulé et avec des états de xTool simulés.

Robotseed : prise en charge écrite le 10/12/2026 d'après VisiCut et testée
seulement contre un OctoPrint simulé ; à valider sur la machine (taille du
plateau, sens de l'axe Y, prise d'origine Z).

Windows : version testée seulement sous Wine (serveur, G-code, réglages,
polices, ouverture dans le navigateur ; installation, raccourcis et
désinstallation par l'installateur .exe). La fenêtre Edge WebView2, les boîtes
Ouvrir / Enregistrer et la recherche des lasers sur le réseau
restent à essayer sur un vrai PC Windows.

S'y ajoutent les limites propres à Boc@l Laser :

- pas d'édition des nœuds ;
- pas d'opérations booléennes ;
- les masques et les découpes (`clipPath`) des SVG importés ne sont pas
  pris en compte.

## Fichiers

| Fichier | Rôle |
|---|---|
| `bocal_laser.py` | fenêtre GTK/WebKit et serveur local : G-code, envoi, caméra, recherche des machines, fichiers |
| `chrono.py` | temps de découpe réel : chronomètre des travaux, sessions, journal CSV |
| `nuage.py` | envoi des temps vers Nextcloud par un lien de partage (WebDAV) |
| `profils/*.json` | réglages d'un lieu, proposés au premier lancement |
| `tableur.py` | écriture et lecture du classeur .xlsx, sans dépendance |
| `web/temps.js` | pastille de session, historique et réglages des temps |
| `smoothie.py` | Robotseed : G-code Smoothieboard (format VisiCut du Boc@l), API OctoPrint, recalage de la caméra |
| `xtool_common.py`, `xtool_raster.py` | xTool P2 et F1 Ultra : G-code, envoi réseau, caméra de la P2 |
| `materiaux.json` | réglages par matériau et par machine |
| `web/index.html`, `web/style.css` | interface |
| `xtool_studio.py` | lecture des matériaux dans le cache de xTool Studio (LevelDB, Snappy, sérialisation V8) |
| `web/app.js` | canevas, outils, réglages, préparation du travail (tracés et images de gravure) |
| `web/geometrie.js` | lecture des chemins SVG et aplatissement des courbes |
| `web/icones.js` | icônes |
| `installer.sh` | installation sans droits administrateur : raccourci dans le menu et commande `bocal-laser` |
| `construire_deb.sh` | construit le paquet `dist/bocal-laser_VERSION_all.deb` et l'archive `dist/bocal-laser-VERSION-linux.tar.gz` |
| `construire_windows.sh` | construit la version Windows portable `dist/BocalLaser-VERSION-windows.zip` |
