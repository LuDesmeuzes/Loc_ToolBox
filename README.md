# Loc_ToolBox

La chaîne de production des localisations : récupérer les pointés d'un
serveur SeisComP, localiser avec **NonLinLoc (NLL)** sur son propre
ordinateur, installer un profil dans SeisComP et préparer la double
différence (scrtdd). L'analyse des résultats est dans un dépôt à part
(LocQuality_ToolBox, ci-dessous). Quatre usages :

1. **Créer un profil NLL pour une nouvelle région** à partir d'un modèle de
   vitesse 1D ou du modèle 3D (`creer_profil.py`).
2. **Localiser une période** avec un profil : pointés récupérés sur le
   serveur, grilles de temps calculées, NLLoc lancé en parallèle
   (`nll_run.py`).
3. **Préparer une relocalisation en double différence** avec scrtdd sur le
   serveur (`scrtdd_inputs.py`, `telecharger_formes_onde.py`).
4. **Installer un profil dans SeisComP** (scolv avec le plugin NonLinLoc,
   et scrtdd), avec les grilles calculées en local (`profil_vers_seiscomp.py`).

La qualité des localisations s'analyse ensuite avec le dépôt
[LocQuality_ToolBox](https://github.com/LuDesmeuzes/LocQuality_ToolBox), qui
lit directement les dossiers produits ici.

```
  modèle de vitesse ──► creer_profil.py ──► profil NLL ─┐
                                                        ├─► nll_run.py ──► run (.hyp, csv)
  serveur SeisComP ───► pointés (fdsnws) ───────────────┘        │
                                                                  ├─► LocQuality_ToolBox
                                                                  └─► scrtdd_inputs.py ──► scrtdd (serveur)
  profil NLL + runs ──► profil_vers_seiscomp.py ──► dossier à copier ──► scolv (SeisComP)
```

## Par où commencer

1. **Installer** les outils et NonLinLoc, puis faire le **premier essai sur
   l'Ubaye** (sections [Installation](#installation) et
   [Premier essai](#premier-essai--lubaye-en-5-minutes), quelques
   minutes).
2. **Comprendre ce que font les outils** : le PDF *Mise en place NLL sur
   SeisComP* (`docs/`) explique les concepts, les paramètres ligne par ligne
   et l'installation sur OAR. Les commandes, elles, sont dans ce README.
3. **Votre région** : choisir la zone, créer le profil, lancer un run
   ([Créer un profil](#créer-un-profil-pour-une-nouvelle-région),
   [Lancer un run](#lancer-un-run--nll_runpy)).
4. **Analyser la qualité** des localisations avec
   [LocQuality_ToolBox](https://github.com/LuDesmeuzes/LocQuality_ToolBox).
5. **Installer le profil sur OAR**, puis préparer **scrtdd**
   ([Installer un profil dans SeisComP](#installer-un-profil-dans-seiscomp--profil_vers_seiscomppy),
   [Relocaliser avec scrtdd](#relocaliser-avec-scrtdd-sur-le-serveur)).

## Prérequis

- macOS ou Linux, Python 3.9 ou plus récent, `git`, un compilateur C et
  `cmake` (pour NonLinLoc).
- Un accès au service web **fdsnws** du serveur SeisComP de la région
  (ex. `http://ist-scprod-sig.u-ga.fr:8080/fdsnws`, le serveur de production). Les
  serveurs de l'ISTerre se consultent depuis le réseau de l'université ;
  ailleurs, passer par le VPN.
- Un accès à internet pour la topographie (données SRTM, téléchargées une
  fois).
- Pour le modèle 3D seulement : le fichier du modèle de Jean Virieux et
  Nouibat Ahmed (voir [Modèle 3D](#modèle-3d--découper-une-tuile)).

## Installation

### 1. Loc_ToolBox

```bash
git clone https://github.com/LuDesmeuzes/Loc_ToolBox.git
cd Loc_ToolBox
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest tests/
```

`source .venv/bin/activate` est à refaire dans chaque nouveau terminal.
`pytest` vérifie l'installation : tous les tests doivent passer.

Le dépôt peut être placé n'importe où. Le travail (profils, runs, pointés)
va dans un **dossier de travail** à part, `racine`. Par défaut, c'est
`Loc_ToolBox_travail/` **à côté** du dépôt, créé au besoin. Il survit donc à
un nouveau clone du dépôt.

### 2. NonLinLoc

NonLinLoc (Anthony Lomax) se compile une fois, avec le script fourni :

```bash
python installer_nll.py
```

Il télécharge NonLinLoc, le compile (quelques minutes) et copie ses
programmes dans `<racine>/bin/`, où les scripts les trouvent sans rien
configurer. S'il manque un outil de compilation, il donne la commande pour
l'installer : `xcode-select --install` et `brew install cmake` sur Mac,
`sudo apt install build-essential cmake` sous Linux.

NonLinLoc déjà compilé ailleurs ? Les scripts cherchent `NLLoc`,
`Vel2Grid` et `Grid2Time`, qui doivent être **dans un même dossier**, dans
l'ordre suivant : `nll_bin` de `config.yaml`, `<racine>/bin/`,
`<racine>/outils/bin/`, puis le PATH.

### 3. Configuration (facultative)

Sans `config.yaml`, les scripts prennent `config.example.yaml`, et tout
fonctionne avec le dossier de travail par défaut. Pour le changer, ou pour
un autre réglage :

```bash
cp config.example.yaml config.yaml
```

puis modifier dans `config.yaml` :

| Clé | Contenu |
| --- | --- |
| `racine` | Dossier de travail (défaut : `Loc_ToolBox_travail/` à côté du dépôt) |
| `nll_bin` | Dossier des programmes NonLinLoc, s'ils ne sont ni dans `<racine>/bin/` ni dans le PATH |
| `paths.model_file` | Modèle 3D global (pour `--modele-3d` seulement) |
| `langue` | Langue des fichiers d'instructions générés (`INSTALLER.txt`, `LANCER.txt`, commentaires des `.cfg`) : `fr` (défaut) ou `en`. Les commandes ne changent pas |

Les autres chemins (`run.profils_dir`, `run.runs_dir`, `fetch.cache_dir`…)
sont relatifs à `racine` et ont des valeurs par défaut : il n'y a pas à y
toucher. Un chemin absolu (`/…` ou `~/…`) est pris tel quel.
`config.example.yaml` documente chaque clé. `config.yaml` est propre à
chaque machine et n'est pas versionné.

Contenu du dossier de travail :

```
<racine>/
├── bin/                   NLLoc, Grid2Time, Vel2Grid (installer_nll.py)
├── donnees/pointes/       pointés téléchargés (cache)
├── profils/               un dossier par profil NLL
├── profils_travail/       une configuration par région
└── runs/                  un dossier par run
```

## Premier essai : l'Ubaye en 5 minutes

L'exemple crée un profil 1D pour l'Ubaye, puis localise les quelque 1 080
séismes de septembre 2024 (essaim de l'Ubaye). Il faut l'accès au serveur
fdsnws de production (`ist-scprod-sig`). Depuis le dossier `Loc_ToolBox`,
environnement activé :

1. Créer le profil et la configuration de la région (≈ 5 s, topographie
   comprise) :

```bash
python creer_profil.py --region exemple_ubaye --nom exemple_ubaye_1D \
    --modele modeles_vitesse/alpes_labo.txt --lat 44.39 44.59 --lon 6.61 6.90 \
    --prof-max 40 --fdsnws http://ist-scprod-sig.u-ga.fr:8080/fdsnws
```

2. Localiser septembre 2024 (≈ 1 min : 30 jours de pointés, 34 stations,
   NLLoc). Le plus simple est de copier la commande que l'étape 1 affiche
   sous « Étape suivante », avec le vrai chemin, en remplaçant les
   `AAAA-MM-JJ` par les dates. Écrite à la main, `<racine>` est le dossier
   de travail (par défaut `Loc_ToolBox_travail/`, à côté du dépôt) :

```bash
python nll_run.py --config <racine>/profils_travail/exemple_ubaye/config_exemple_ubaye.yaml \
    --profil exemple_ubaye_1D --debut 2024-09-01 --fin 2024-09-30 --grilles
```

À la fin, le run doit annoncer
« 1083 localisés, 0 rejetés » (le nombre peut varier légèrement si des
événements ont été revus sur le serveur depuis). Les résultats sont dans
`<racine>/runs/exemple_ubaye_1D_20240901_20240930/` :

- `exemple_ubaye_1D_20240901_20240930.hyp` : les localisations au format
  NLLoc ;
- `evenements.csv` : un événement par ligne, avec l'origine du serveur pour
  comparer ;
- `localisations.csv` : une ligne par événement localisé (`evid`, `time`,
  `latitude`, `longitude`, `depth_km`, `erh_km`, `erz_km`, `rms_s`,
  `n_phases`, `gap_deg`), à glisser tel quel dans l'outil carte et coupes
  HTML ;
- `phases.csv` : les résidus de chaque phase ;
- `run.yaml` : profil, période, paramètres et comptes.

Le run affiche ensuite les deux étapes suivantes (installer le profil dans
SeisComP, préparer une relocalisation scrtdd) : voir plus bas.

Pour regarder ces résultats (carte, coupes, comparaison au serveur), passer
à LocQuality_ToolBox (`paths.nll_runs`).

## Créer un profil pour une nouvelle région

Un profil est un dossier de `profils/` qui contient tout ce dont NLL a
besoin pour une région : modèle de vitesse, grilles de temps, paramètres de
la recherche. Il porte le nom d'un profil NLL de SeisComP quand il en est
la copie.

### Choisir la zone sur une carte : `choisir_zone.html`

Le plus simple pour une nouvelle région est d'ouvrir `choisir_zone.html`
dans un navigateur (double-clic, ou `open choisir_zone.html` sur Mac,
`xdg-open choisir_zone.html` sous Linux ; internet nécessaire pour le fond
de carte). On y dessine un rectangle autour des séismes à localiser. On
choisit ensuite le modèle 1D ou 3D, le pas des grilles, la topographie, la
région et le serveur. La page affiche alors la commande `creer_profil.py`
complète, avec un nom de profil construit sur le modèle
`<pas>_<région>_<1D|3D>[_topo]`, et un bouton pour la copier.

La carte montre aussi la grille de recherche NLL qui sera créée (en
tirets : la zone et la marge, arrondies à 5 km). En 3D, elle montre la
tuile du modèle (en pointillés, à vérifier : elle doit couvrir les
stations) et estime la place disque des grilles de temps. La page ne
lance rien elle-même : c'est la commande copiée qui crée le profil.

### Avec un modèle 1D : `creer_profil.py`

```bash
python creer_profil.py --region <région> --nom <profil> --modele <fichier> \
    --lat <min> <max> --lon <min> <max> --fdsnws <adresse …/fdsnws>
```

Les options obligatoires :

| Option | Ce que c'est | Exemple |
| --- | --- | --- |
| `--region` | Nom court de la région. Il nomme la configuration de la région (`<regions_dir>/<région>/config_<région>.yaml`) et le cache des pointés (`par_jour_<région>`). Plusieurs profils peuvent partager une région : un 1D puis un 3D, ou deux modèles à comparer. La configuration existante est alors gardée, à condition que le serveur, la zone et les types d'événements soient les mêmes. | `ubaye` |
| `--nom` | Nom du profil. Il nomme le dossier `<profils_dir>/<profil>/`, c'est lui qu'on donne à `nll_run.py --profil`, et il apparaît dans le nom des runs (`<profil>_<début>_<fin>`). Quand le profil est la copie d'un profil NLL de SeisComP, reprendre le même nom. Sinon, l'usage est `<n°>_<région>_<1D ou 3D>[_topo]`. | `1_ubaye_1D_topo` |
| `--modele` | Modèle de vitesse 1D (formats ci-dessous). Pour un modèle 3D, voir `--modele-3d` plus bas. | `modeles_vitesse/alpes_labo.txt` |
| `--lat`, `--lon` | Zone des séismes à localiser, en degrés : latitudes min et max, longitudes min et max (est positif). Les pointés sont récupérés dans cette zone, et la grille de recherche la couvre, plus `--marge`. Les stations peuvent être en dehors. | `--lat 44.39 44.59 --lon 6.61 6.90` |
| `--fdsnws` | Adresse fdsnws du serveur SeisComP de la région, jusqu'à `/fdsnws` : le script y ajoute `/event/1/query` et `/station/1/query`. | `http://ist-scprod-sig.u-ga.fr:8080/fdsnws` |

Les noms de région et de profil sont limités aux lettres sans accent, aux chiffres, à `_` et à `-`, parce qu'ils servent de noms de dossiers et de fichiers. Toutes les options, avec leur valeur par défaut, s'affichent avec `python creer_profil.py --help`.

Modèles acceptés :

- **`.nd`** (format TauP) : « profondeur Vp Vs densité » par ligne ; une
  discontinuité = deux lignes à la même profondeur ; les lignes de texte
  (`mantle`…) sont ignorées. Entre deux profondeurs, la vitesse varie
  linéairement. Exemple : `modeles_vitesse/jura.nd`.
- **texte en couches** : « toit Vp Vs [densité] » par ligne, en km et km/s,
  vitesses constantes dans chaque couche, commentaires après `#`.
  Exemples : `modeles_vitesse/alpes_labo.txt`, `modeles_vitesse/alpes_paul2001.txt`,
  `modeles_vitesse/auvergne_40km.txt`.

Profondeurs en km sous le niveau de la mer. La première couche est
prolongée jusqu'à −5 km pour couvrir le relief.

Le script choisit lui-même les paramètres, en suivant les profils de
l'Ubaye, du Mont-Blanc, d'Ambert et du Jura :

| Paramètre NLL | Choix | Option |
| --- | --- | --- |
| `TRANS` (centre de la projection) | milieu de la zone | — |
| `LOCGRID` (grille de recherche, pas de 1 km) | la zone + 10 km de chaque côté, arrondie à 5 km ; de −5 km à 30 km | `--marge`, `--prof-max` |
| `LOCSEARCH OCT` (recherche octree) | cellules initiales d'environ 3 km ; nœuds = 5 × cellules initiales, au moins 50 000 | `--cellule` |
| `VGGRID` (grilles de temps 2D) | pas de 1 km, sur 400 km, de −5 à max(60, prof. max + 10) km | `--pas`, `--distance-max` |
| `LOCTOPO_SURFACE` (topographie) | relief SRTM sur l'emprise de la recherche | `--sans-topo` |
| Types d'événements récupérés | `earthquake` (sans les tirs de carrière) | `--types` |

Deux réglages sont à choisir selon la région :

- **`--prof-max`** : profondeur maximale de la recherche. La prendre un peu
  au-delà des séismes les plus profonds du catalogue de la région (le Jura
  en a jusqu'à 54 km : `--prof-max 50` aurait pu être 60).
- **`--cellule`** : taille des cellules de départ de la recherche. NLL ne
  teste pas toutes les positions : il découpe le volume de recherche en
  cellules de `--cellule` km, calcule la probabilité au centre de chacune,
  puis coupe en 8 la plus probable, et recommence jusqu'à épuiser son budget
  de nœuds (5e nombre de `LOCSEARCH OCT`). Des cellules trop grandes
  balayent grossièrement et peuvent rater la bonne zone ; trop petites, elles
  consomment le budget au départ, et il en reste moins pour affiner (le
  script fixe le budget à 5 fois le nombre de cellules de départ : des
  cellules plus petites rendent donc chaque localisation plus lente).
  Garder 3 km ; passer à 4 ou 5 km si la zone dépasse 100 km de côté. Jura
  (180 × 90 × 55 km) : 34 200 cellules de départ à 3 km, 14 490 à 4 km,
  soit un budget de 171 000 au lieu de 75 000 nœuds (calcul environ 2,3 fois
  plus long à 3 km, estimé d'après le nombre de nœuds).

Le script écrit :

- **`<profils_dir>/<profil>/`** : `NLL.<profil>.conf` (paramètres de
  localisation), `nll_<profil>.in` (grilles de temps, lu par
  `nll_run.py --grilles`), `vel2grid_P.in` et `vel2grid_S.in`, `model/`
  (modèle NLL, calculé par Vel2Grid), `topo.asc`, un `README.txt` qui
  résume les choix, et `time/` (vide : les grilles de temps sont calculées
  au premier run, pour les seules stations pointées) ;
- **`<regions_dir>/<région>/config_<région>.yaml`** : la configuration de la
  région (serveur fdsnws, zone, dossiers des pointés), à passer en
  `--config` à `fetch_picks.py`, `nll_run.py` et `scrtdd_inputs.py`.

Il refuse d'écraser un profil existant, ou une région existante d'un autre serveur ou d'une autre zone (`--force` pour le
faire). Vérification : recréé avec ce script, le profil `1_jura_1D_topo`
fait à la main donne exactement les mêmes localisations.

### Avec le modèle 3D : `creer_profil.py --modele-3d`

Le même script crée un profil 3D à partir du modèle de Jean Virieux et
Nouibat Ahmed (voir [Modèle 3D](#modèle-3d--découper-une-tuile) pour se le
procurer). `--modele-3d` sans valeur prend `paths.model_file` de
`config.yaml` :

```bash
python creer_profil.py --region montblanc --nom 1_montblanc_3D_topo --modele-3d \
    --lat 45.72 45.95 --lon 6.70 7.03 --pas 1 \
    --fdsnws http://ist-scprod-sig.u-ga.fr:8080/fdsnws
```

#### Ce qui se passe, concrètement

NLL ne lit pas `wet_new.asc` directement : ce fichier est une liste de
points en longitude, latitude et profondeur (1,9 million de points, tous les
0,04° et 1 km), alors que NLL veut une grille régulière en kilomètres, dans
une projection centrée sur la zone (`TRANS`). Le script ne convertit donc
qu'un rectangle du modèle autour de la zone : la **tuile** (le même
découpage que [Modèle 3D : découper une tuile](#modèle-3d--découper-une-tuile),
fait ici automatiquement, une tuile par profil). Trois rectangles sont
emboîtés :

```
┌──────────────────────────────────────────┐  tuile : zone + --marge-tuile (80 km par défaut)
│  ▲           ▲                 ▲         │    partie du modèle convertie pour NLL ;
│      ┌ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┐      ▲   │    seules les stations dedans ont des temps de trajet
│  ▲   │ ┌───────────────────┐ │          │
│      │ │  zone (--lat/lon) │ │   ▲      │  grille de recherche : zone + --marge (10 km)
│      │ └───────────────────┘ │          │    où NLL cherche l'hypocentre (LOCGRID)
│  ▲   └ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┘      ▲   │
└──────────────────────────────────────────┘  ▲ = station
```

1. **`creer_profil.py --modele-3d`** (une fois, quelques minutes) lit le
   modèle, calcule la tuile et vérifie qu'elle tient dans le modèle et
   contient la grille de recherche. `segment_from_zones.py` extrait les
   points de la tuile, les projette en km et ajoute des points jusqu'à 5 km
   d'altitude pour le relief ; `nll_pipeline.py` les interpole au pas
   `--pas`, garde le plus grand rectangle sans trou, corrige les Vp/Vs
   impossibles et écrit le modèle NLL (réglages des sections `segment` et
   `pipeline` de `config.yaml`). Les CSV intermédiaires sont supprimés.
   Dans `profils/<nom>/` : `model/layer.[PS].mod.*` (le modèle de la tuile),
   `NLL.<nom>.conf` (localisation : `TRANS`, `LOCGRID`, `LOCSEARCH`…),
   `nll_<nom>.in` (temps de trajet, `GTMODE GRID3D`), `topo.asc`,
   `tuile_README.txt`, et `time/`, vide.
2. **`nll_run.py --grilles`** (au premier run, puis pour chaque nouvelle
   station) : Grid2Time calcule, pour chaque station pointée **dans la
   tuile**, le temps de trajet vers chaque nœud de la tuile, en P et en S,
   avec les vitesses 3D. Une grille 3D complète par station et par phase
   dans `time/` ; une station hors de la tuile n'en a pas, et ses phases
   sont ignorées.
3. **NLLoc**, pour chaque séisme : la recherche octree parcourt la grille
   de recherche ; en chaque point, NLL lit dans les grilles des stations les
   temps prévus et les compare aux pointés.

En 1D, la vitesse ne dépend que de la profondeur : une petite grille 2D par
station (distance × profondeur, jusqu'à `--distance-max`) suffit, valable
partout, sans tuile ni limite géographique. En 3D, chaque station a besoin
d'une grille 3D qui ne vaut que dans la tuile. Trois points en découlent :

- **La tuile doit couvrir les stations**, pas seulement les séismes : une
  station hors du modèle n'a pas de grille de temps, et ses phases sont
  perdues. Par défaut, la tuile déborde de 80 km autour de la zone
  (`--marge-tuile`) ; `--tuile-lat` / `--tuile-lon` l'imposent. Au
  Mont-Blanc, avec une tuile de ±99 km, 71 stations restaient hors du
  modèle (1 010 phases sur 155 219).
- **La place disque** : une grille 3D complète par station et par phase. Le
  script affiche l'estimation : sur une tuile de 200 km, ≈ 20 Mo par
  station et par phase au pas de 1 km, ≈ 157 Mo au pas de 0,5 km
  (Mont-Blanc : `time/` = 5 Go au pas de 1 km, 40 Go au pas de 0,5 km).
  Commencer au pas de 1 km.
- **Le modèle ne couvre qu'une région** (`wet_new.asc` : 42,5–47,5° N ×
  4,5–10,5° E). La grille de recherche (la zone + `--marge` km, arrondie à
  5 km) doit y tenir entièrement : sinon, le script s'arrête aussitôt après
  la lecture du modèle, en disant de quel côté elle sort et jusqu'où la zone
  peut aller (ex. Jura complet jusqu'à 47,55° N : bord nord de la zone à
  47,39° N au plus ; zones qui commencent à 4,5° E : impossible avec
  `--marge 10`). Dans ce cas, prendre un modèle 1D.
- **La tuile s'ajuste d'elle-même** : une `--marge-tuile` trop petite pour
  contenir la grille de recherche est relevée au minimum nécessaire
  (13 à 15 km pour une zone de quelques dizaines de km), et une tuile qui
  sortirait du modèle est rognée à son bord, avec un avertissement : les
  stations au-delà n'ont pas de grille de temps. Une tuile imposée par
  `--tuile-lat` / `--tuile-lon` n'est pas modifiée, mais elle est refusée
  si elle ne contient pas la grille de recherche ou si elle sort du modèle.
  Après construction, le script vérifie encore que le modèle obtenu couvre
  la grille de recherche : des données manquantes au bord de la tuile
  peuvent la réduire.

Vérification : recréé avec ce script (`--tuile-lat 44.94 46.73 --tuile-lon
5.59 8.14 --pas 0.5 --marge 37 --cellule 3.34`), le profil
`05_montblanc_3D_topo` fait à la main donne le même modèle NLL.

Pour un profil écrit à la main (autre modèle 3D, réglages particuliers),
prendre exemple sur un profil existant : `nll_<profil>.in` (`TRANS`,
`GTFILES <modèle> <grilles> P`, `GTMODE GRID3D`, `GT_PLFD` ; `${NLLROOT}` =
`run.profils_dir` ; deux profils peuvent partager les mêmes grilles en
pointant `GTFILES` vers le même dossier) et `NLL.<profil>.conf` (même
`TRANS`, `LOCGRID`, `LOCSEARCH`, `LOCMETH`…, `LOCTOPO_SURFACE`).

### Un modèle 1D tiré du modèle 3D : `modele_1d_depuis_3d.py`

Pour une zone sans bon modèle 1D, ou pour comparer, le script tire un
modèle 1D en couches du modèle 3D (`paths.model_file`) :

```bash
python modele_1d_depuis_3d.py --nom alpes_sud_3d1d --lat 43.9 45.1 --lon 4.5 7.6 \
    --sismicite <racine>/donnees/catalogues/scprod_2010_2026.txt \
    --comparer modeles_vitesse/alpes_labo.txt modeles_vitesse/alpes_paul2001.txt
```

Il prend les profils verticaux du modèle 3D dans la zone (sans ceux en
mer), calcule le profil médian de 0 à `--prof-max` km (défaut 60), puis
le découpe en `--couches` couches (défaut 6). La vitesse de chaque couche
est la moyenne harmonique du profil médian, ce qui conserve le temps de
trajet vertical. Avec `--sismicite` (catalogue texte fdsnws-event, ou CSV
avec `latitude`/`longitude` comme `localisations.csv`), il ne garde que
les profils qui ont au moins `--min-voisins` séismes (défaut 30) à moins de
`--rayon` km (défaut 10) : le modèle représente alors l'endroit où sont
les séismes, pas toute la zone.

Sorties dans `<racine>/modeles_vitesse/` (ou `--sortie`) : `<nom>.txt`, à
passer à `creer_profil.py --modele`, `<nom>_mediane.csv` (profil médian
et quantiles 10–90 %) et `<nom>.png` (profils de la zone, médiane, modèle
en couches et modèles `--comparer` ; il faut matplotlib). Le script
affiche aussi l'écart au profil médian pour 3 à 10 couches, pour choisir
`--couches`.

## Lancer un run : `nll_run.py`

`nll_run.py` localise avec NLL en ligne de commande les événements d'une
période, avec un profil, sans passer par le serveur :

```bash
python nll_run.py --config <config de la région> --profil <profil> \
    --debut AAAA-MM-JJ --fin AAAA-MM-JJ --grilles
```

Options, à ajouter si besoin (elles se combinent) :
- `--grilles` : calculer les grilles de temps manquantes (point 3) ;
- `--nom <nom>` : nommer le run autrement que `<profil>_<début>_<fin>` ;
- `--locsearch "OCT 15 15 15 0.001 50000 5000 0 1"` : remplacer le
  `LOCSEARCH` du profil, pour un test ;
- `--jobs N` : nombre de morceaux en parallèle ;
- `--force` : écraser un run du même nom.

1. Les pointés de la période sont récupérés par `fetch_picks.py`
   (ci-dessous), avec un cache par jour.
2. Le fichier de contrôle reprend `<profils_dir>/<profil>/NLL.<profil>.conf`
   (`TRANS`, `LOCGRID`, `LOCSEARCH`, `LOCMETH`, `LOCTOPO_SURFACE`…), avec les
   grilles de temps de `<profil>/time/`. `${NLLROOT}` est remplacé par
   `run.profils_dir`. `--locsearch` remplace `LOCSEARCH` pour un test.
3. **`--grilles`** calcule d'abord les grilles de temps manquantes
   (Grid2Time), pour les seules stations pointées sur la période, en P et en
   S même si une seule des deux phases y est pointée (scrtdd peut avoir
   besoin de l'autre). Les lignes `TRANS`, `GTFILES`, `GTMODE` et `GT_PLFD`
   sont lues dans `<profil>/nll_<profil>.in`. Les positions des stations
   viennent de l'inventaire du serveur (`fetch.fdsnws_station_url`), valides
   sur la période. Compter environ 2 s par station et par phase pour une
   grille 3D au pas de 0,5 km (157 Mo par grille, angles compris), moins
   d'une seconde en 1D.
4. `NLLoc` tourne en parallèle sur `--jobs` morceaux de la période (par
   défaut, nombre de cœurs − 1) : environ 2 minutes pour 3000 événements.
5. Le run est écrit dans `<runs_dir>/<nom>/` (par défaut
   `<profil>_<début>_<fin>`) : `<nom>.hyp`, `localisations.csv`, `evenements.csv`, `phases.csv`
   et `run.yaml`. LocQuality_ToolBox lit ce dossier directement
   (`paths.nll_runs`).
6. En fin de run, `nll_run.py` affiche les deux commandes suivantes, à
   copier : `profil_vers_seiscomp.py` pour installer le profil dans SeisComP
   (une fois par profil), puis `scrtdd_inputs.py` pour préparer une
   relocalisation scrtdd sur ce run (nom `reloc1` à changer à volonté).

Les stations pointées sans grille de temps sont signalées : NLLoc ignore
leurs phases. Avec `--grilles`, ce sont les stations absentes de
l'inventaire du serveur, ou hors de la tuile en 3D
(`--exclure-hors-modele <profil>` retire leurs phases pour comparer des
profils sur les mêmes données).

Pour un run fait avant que `nll_run.py` n'écrive `localisations.csv`, ou
pour un `.hyp` venu d'ailleurs, `hyp_vers_csv.py` écrit ce fichier sans
relancer NLLoc :

```bash
python hyp_vers_csv.py <runs_dir>/05_ubaye_1D_topo_20230514_20250630
python hyp_vers_csv.py <runs_dir>/*/          # tous les runs
python hyp_vers_csv.py autre.hyp --sortie autre_localisations.csv
```

Pour qu'un run local reproduise SeisComP, `NLL.<profil>.conf` doit être à
jour avec la configuration du profil sur le serveur : c'est ce que garantit
`profil_vers_seiscomp.py`, qui installe le profil local tel quel (voir
[Installer un profil dans SeisComP](#installer-un-profil-dans-seiscomp--profil_vers_seiscomppy)).

## Pointés SeisComP : `fetch_picks.py`

`fetch_picks.py` récupère sur le serveur SeisComP (service web
fdsnws-event) les événements d'une période et de `fetch.zone`, avec leur
origine préférée (le manuel), ses arrivées et ses pointés, et les convertit
au format `NLLOC_OBS`. `nll_run.py` l'appelle tout seul ; on peut aussi le
lancer à part :

```bash
python fetch_picks.py --config <config de la région> --debut AAAA-MM-JJ --fin AAAA-MM-JJ
```

Une requête par jour ; chaque journée est gardée dans `fetch.cache_dir` et
n'est plus redemandée ensuite (`--refresh` pour retélécharger, par exemple
après une révision des pointés). Le service ne renvoie que l'origine
préférée de chaque événement : les origines NLL du serveur ne sont pas
récupérables par ce biais.

Seules les arrivées utilisées (`timeUsed`) sont gardées. Les pointés sans
incertitude (presque tous) reçoivent `phases.default_error_s`, la valeur de
`NonLinLoc.defaultPickError` de SeisComP (0,02 s). Chaque événement est
précédé de `PUBLIC_ID <Event ID>`, que NLLoc recopie dans ses `.hyp`.

`seiscomp_xml_to_obs.py` fait la même conversion sur des dossiers de XML
déjà téléchargés (`phases.xml_dirs`, un ou plusieurs événements par
fichier) : `python seiscomp_xml_to_obs.py`.

## Installer un profil dans SeisComP : `profil_vers_seiscomp.py`

`profil_vers_seiscomp.py` prépare un profil local pour SeisComP, sur
l'instance OAR de chacun :
- pour le localisateur NonLinLoc (plugin `locnll`, dans scolv) ;
- pour scrtdd : les grilles sont déclarées comme table de temps de trajet
  SeisComP (plugin `tttnll`, fourni avec scrtdd, interface `NLLGrid`), au
  nom du profil. Les profils scrtdd qui s'en servent viennent de chaque
  relocalisation (`scrtdd_inputs.py`, voir [Relocaliser avec scrtdd](#relocaliser-avec-scrtdd-sur-le-serveur)).

NLL et scrtdd lisent ainsi les mêmes grilles, celles calculées en local.
Le dossier permet aussi de relocaliser avec screloc toute la période des
runs du profil, à partir des mêmes origines et des mêmes pointés que
`nll_run.py`, pour comparer le serveur au local. Le script ne se connecte à rien et n'écrit rien en base : il
remplit un dossier, et `INSTALLER.txt` donne les commandes à copier.

```bash
python profil_vers_seiscomp.py --config <config de la région> --profil <profil>
```

Par exemple, pour le profil du premier essai :
`--config <racine>/profils_travail/exemple_ubaye/config_exemple_ubaye.yaml --profil exemple_ubaye_1D`.
Pour l'essayer dans scolv (étape 4 d'`INSTALLER.txt`), il faut des
événements de la région du profil dans la base qu'ouvre scolv.

La configuration de la région (celle passée à `nll_run.py`) donne le cache
des XML journaliers des pointés ; sans elle, ce sont ceux de `config.yaml`.

| Option | Ce que c'est | Défaut |
| --- | --- | --- |
| `--profil` | Profil à installer (dossier de `<profils_dir>`) | obligatoire |
| `--run` | Run dont prendre les stations, répétable | tous les runs du profil |
| `--toutes-stations [KM]` | Ajoute toutes les stations actives de l'inventaire (fdsnws-station de la config) à moins de KM km de la grille de recherche, et calcule leurs grilles | non (100 km si l'option est donnée sans valeur) |
| `--stations` | Avec `--toutes-stations` : seulement les stations de ce fichier (un code par ligne, `NET.STA`, ou sortie de `slinktool -L`) | toutes celles de l'inventaire |
| `--utilisateur` | Identifiant sur la machine SeisComP | celui de l'ordinateur |
| `--hote` | Machine SeisComP | `ist-oar.u-ga.fr` |
| `--nllroot` | Dossier des profils sur la machine SeisComP | `/home/<utilisateur>/.seiscomp/nll` |
| `--langue` | Langue d'`INSTALLER.txt` et des commentaires des `.cfg` : `fr` ou `en` | clé `langue` de la config, sinon `fr` |

Par défaut, seules les grilles des stations pointées dans les runs du
profil sont copiées : lancer d'abord `nll_run.py --grilles` sur la période
voulue. Pour une localisation automatique en temps réel, ajouter
`--toutes-stations` : NLL pourra utiliser toute station pointée par le
picker, y compris hors de la zone du profil, et les runs ne sont plus
obligatoires. Pour un modèle 1D, chaque grille de station porte jusqu'à
`--distance-max` km (`creer_profil.py`) : une station dont la grille
n'atteint pas tout le volume de recherche est signalée. Le
dossier `<racine>/export_seiscomp/<profil>/` contient :

| Fichier | Contenu |
| --- | --- |
| `NLL.<profil>.conf` | Fichier de contrôle, avec les chemins de la machine SeisComP (`${NLLROOT}` remplacé) |
| `topo.asc` | Topographie, copiée même si elle vient d'un autre profil |
| `time/` | Grilles de temps (P et S) des stations des runs, et grilles du modèle (`.mod`, exigées par `tttnll`) |
| `scolv-NLL.cfg` | Configuration du plugin pour une première installation : `plugins`, `NLLROOT`, `NonLinLoc.profiles` et les lignes du profil |
| `locnll_<profil>.cfg` | Les seules lignes du profil (`earthModelID`, `tablePath`, `controlFile`, `stationNameFormat`, `region`), à ajouter à un `scolv-NLL.cfg` existant |
| `scrtdd-NLL.cfg` | Pour scrtdd, première installation : plugin `tttnll`, `ttt.NLLGrid.tables` et la table du profil |
| `scrtdd_<profil>.cfg` | La table seule (`ttt.NLLGrid.<profil>.tablePath`), à ajouter à une configuration scrtdd qui a déjà `tttnll` |
| `screloc.cfg` | Configuration de screloc : plugin et profil, `reloc.locator = NonLinLoc`, `reloc.allowManualOrigins = true` (les origines de départ sont les LOCSAT manuelles) |
| `screloc/entree/` | XML journaliers des périodes des runs, copiés du cache de `fetch_picks.py` |
| `INSTALLER.txt` | Commandes à copier. Un sommaire dit quelles étapes suivre selon l'usage (scolv : 1 à 4 ; scrtdd : 1 et 5 ; comparaison screloc : 1, 6 et 7), chaque étape dit où la lancer (`[ton ordinateur]` ou `[serveur …]`), et quand il faut choisir entre deux blocs (première installation ou ajout d'un profil), la commande qui précède dit lequel lancer |

La configuration va dans `~/.seiscomp/scolv-NLL.cfg`, une copie de
`scolv-PROD.cfg` : la configuration habituelle de scolv reste intacte, et
on lance `./LaunchScolv.bash NLL` pour localiser avec NonLinLoc. `region`
est le rectangle de la grille de recherche (`LOCGRID`).

`NonLinLoc.defaultPickError` y vaut `phases.default_error_s` (0,02 s,
comme en local ; le plugin prend 0,5 s par défaut). screloc se lance par
`seiscomp exec screloc … --ep <jour>.xml`, sans quoi le plugin `locnll`
peut être introuvable ; il n'écrit rien en base, seulement du XML, qui
contient les origines de départ et les relocalisées (suffixe `.nll`).
screloc utilise aussi les arrivées désactivées par l'analyste
(`timeUsed = false`), que `nll_run.py` écarte : c'est la principale cause
d'écart entre les deux (validé sur novembre 2024, profil 1D de l'Ubaye :
98 % des positions identiques à 10 m près à phases égales).

Côté scrtdd, les lignes vont dans `~/.seiscomp/scrtdd.cfg` ; les profils
scrtdd viennent des relocalisations. Le plugin `tttnll` retrouve la grille d'une
station par sa position et non par son nom : une station déplacée de plus
de 10 m (`maxSearchDistance`) depuis le calcul des grilles n'a plus de
temps de trajet.

Le script s'arrête si le `TRANS` du fichier de contrôle n'est pas celui des
grilles. Il signale aussi les stations des runs qui n'ont pas de grille :
NLL ignore leurs phases, sur le serveur comme en local.

## Relocaliser avec scrtdd sur le serveur

`scrtdd_inputs.py` prépare une **relocalisation** scrtdd (double différence) à partir
d'un run NLL local : les entrées de scrtdd, le profil scrtdd de la relocalisation et
les commandes pour le lancer sur la machine SeisComP. scrtdd lit les
positions de départ dans ces fichiers plutôt que dans la base : on
relocalise sur le serveur des localisations qui n'existent qu'en local, avec
les mêmes grilles de temps que NLL (plugin `tttnll`).

Prérequis, une fois par profil NLL : le profil installé avec
`profil_vers_seiscomp.py` (étape 5 de son `INSTALLER.txt` : plugin `tttnll`
et table de temps du profil dans `~/.seiscomp/scrtdd.cfg`).

Le déroulé tient en deux temps : **une** commande `scrtdd_inputs.py` en
local, qui prépare la relocalisation, puis les commandes de son `LANCER.txt`, dans
l'ordre, sur la machine SeisComP. La commande de base est affichée à la fin
de chaque `nll_run.py` :

```bash
python scrtdd_inputs.py --config <config de la région> --run <run> --reloc <reloc>
```

`<run>` est le nom d'un run de `nll_run.py` (dossier de `<racine>/runs/`,
ex. `exemple_ubaye_1D_20240901_20240930`) ; son profil doit être installé
(prérequis ci-dessus). `<reloc>` est un nom libre (lettres, chiffres, `_`),
par exemple `ubaye_sept24`.

Options, à ajouter si besoin (elles se combinent) :
- `--debut AAAA-MM-JJ --fin AAAA-MM-JJ` : ne garder qu'une partie du run
  (par défaut, tout le run) ;
- `--modele region` : réglages pour une région étendue (défaut : `essaim`,
  voir ci-dessous) ;
- `--set <nom>=<valeur>` : changer une valeur pour cette relocalisation, répétable
  (ex. `--set solver.dampingFactor=0.05 --set entrees.rms_max=0.3`) ;
- `--recordstream <source>` : lire les formes d'onde ailleurs que sur le
  serveur de la config (voir « Formes d'onde » ci-dessous) ;
- `--langue en` : `LANCER.txt` et l'en-tête du profil scrtdd en anglais
  (défaut : clé `langue` de la config, sinon `fr`) ;
- `--force` : remplacer une relocalisation du même nom.

Par exemple, une relocalisation sur décembre seulement, avec un amortissement plus
fort :

```bash
python scrtdd_inputs.py --config <config de la région> --run <run> --reloc <reloc> \
    --debut 2024-12-01 --fin 2024-12-31 --set solver.dampingFactor=0.05
```

### Réglages : modèles et `--set`

Les réglages viennent d'un **modèle de réglages** (`modeles_scrtdd/`), un
fichier YAML commenté en deux sections :

- `entrees` : tri des événements du run avant scrtdd — `rms_max` (RMS NLL
  maximal, s) et `phases_min` (nombre minimal de phases ; 8 par défaut,
  comme `minNumPhases` : en dessous, un événement ne peut former aucun
  couple) ;
- `profil` : les paramètres du profil scrtdd, sous leur nom de scrtdd 2.x
  (sans le préfixe `profile.<reloc>.`). La table de temps (NLLGrid, grilles
  du profil NLL du run) et la région (grille de recherche LOCGRID) sont
  ajoutées par le script.

| Modèle | Pour | Différence |
|---|---|---|
| `essaim` (défaut) | un essaim de quelques km (Ubaye, Ambert) | valeurs par défaut de scrtdd, corrélation croisée |
| `region` | une région étendue (Jura, ~160 km) | inversion plus contrainte : `dampingFactor` 0,1, `absoluteLocationConstraint` 1,0 (Jura v4, à confirmer) |

Pour changer une valeur le temps d'une relocalisation : `--set <nom>=<valeur>`
(répétable), par exemple `--set crossCorrelation.enable=false` ou
`--set solver.downWeightingByResidual=[8,4]`. Le nom doit exister dans le
modèle (une faute de frappe est refusée, scrtdd l'ignorerait en silence).
Pour un jeu de réglages durable, ou un paramètre absent du modèle : copier
le modèle et passer `--modele <chemin de la copie>`.

### Le dossier de la relocalisation

Dans `<run>/scrtdd/<reloc>/` (`--sortie` pour un autre dossier ; `--force`
remplace une relocalisation existante, sorties rapatriées comprises) :

| Fichier | Contenu |
|---|---|
| `event.csv` | les localisations gardées du run, `id` scrtdd = 1, 2, … dans l'ordre chronologique |
| `phase.csv` | les pointés de l'origine de référence, relus dans les XML du cache de `fetch_picks.py`, sans les stations exclues du run ni celles absentes de l'inventaire (scrtdd refuserait tout le catalogue) |
| `station.csv` | positions de l'inventaire SeisComP, valides sur la période |
| `eventlist_<run>.csv` | `origin,event` dans l'ordre des `id` : LocQuality relie ainsi les `id` scrtdd aux Event ID |
| `scrtdd_<reloc>.cfg` | le profil scrtdd de la relocalisation (`profile.<reloc>.*`), à ajouter à `~/.seiscomp/scrtdd.cfg` |
| `reloc.yaml` | run, période, modèle, modifications (`--set`), valeurs effectives, comptes (événements écartés par le tri), machine et dossiers |
| `LANCER.txt` | **les commandes à copier, dans l'ordre** : prérequis, copie, profil, connexion à la base, scrtdd, contrôle des formes d'onde (avec le seuil au-delà duquel faire l'étape suivante), téléchargement des formes d'onde manquantes si besoin, contrôles (valeurs de réglage attendues dans le log), rapatriement. Chaque étape dit où la lancer et commence, sur le serveur, par un `cd` |
| `formes_onde_NN.post` | formes d'onde utiles à la corrélation croisée, au format POST des services FDSN : une fenêtre par événement et par station pointée, de 20 s avant le premier pointé à 40 s après le dernier (`--marge-avant`, `--marge-apres`) |
| `telecharger_formes_onde.py` | copie du script du dépôt, à lancer sur le serveur si son archive n'a pas toutes les stations |

Le nom de la relocalisation est aussi celui du profil scrtdd : lettres, chiffres et
`_`. Par défaut, la relocalisation est copiée dans `/home/<utilisateur>/scrtdd/<run>/<reloc>/`
d'`ist-oar` (`--utilisateur`, `--hote`, `--dossier-distant`), et les formes
d'onde rassemblées dans `/home/<utilisateur>/sds/<run>/`, commun aux relocalisations
du run (`--archive`).

Avec `--origines reference`, les positions de départ sont celles de
l'origine de référence du run (`evenements.csv`, en général le LOCSAT
manuel) : mêmes événements, mêmes phases et mêmes stations que le jeu NLL,
pour comparer les deux points de départ de la double différence.

Les pointés dont le réseau diffère de l'inventaire (ex. `XX.GREVE` pour
`9W.GREVE`) sont rattachés au réseau de l'inventaire. La magnitude vaut 0
quand l'export fdsnws n'en donne pas.

### À savoir

- **Version** : les noms de paramètres sont ceux de scrtdd 2.x ; beaucoup ont
  changé depuis la 1.8. `LANCER.txt` fait vérifier dans le log que les
  valeurs de `reloc.yaml` ont été prises.
- **Grilles** : avec `tttnll`, il faut des grilles P **et** S pour toutes les
  stations de `station.csv`, y compris celles où une seule phase est pointée
  (`nll_run.py --grilles` les calcule, `profil_vers_seiscomp.py` les copie).
- **Inventaire** : la corrélation des S demande l'orientation des
  composantes, donc les stations dans l'inventaire de la base que lit scrtdd
  (Jura sur une base de test : 100 % d'échec en S à 8 stations). Sur une
  base de test, importer leur StationXML avec
  `seiscomp exec import_inv fdsnxml <fichier>`, vérifier avec
  `seiscomp exec scinv check`, puis `seiscomp update-config inventory`.
  Ne rien importer dans une base de production.
- **Formes d'onde** : pour la corrélation croisée, scrtdd lit les formes
  d'onde sur le service fdsnws-dataselect du serveur (`-I` dans
  `LANCER.txt`) : `fetch.recordstream` de la config
  (`fdsnws://ist-scprod-sig.u-ga.fr:8081` par défaut), ou `--recordstream`.
  Sans `-I`, scrtdd chercherait un SeedLink local (`localhost:18000` :
  « Connection refused » en boucle). Si beaucoup de fenêtres manquent
  (ligne « Catalog waveform data: … not available N » du log), `telecharger_formes_onde.py` les rassemble dans
  une archive SDS dédiée, puis scrtdd la lit avec `-I sdsarchive://<archive>`
  (étape 6 de `LANCER.txt`). Le script attribue chaque fenêtre à son centre
  de données public par le routage EIDA (CH → ETH, FR et 6F → RESIF…) ;
  celles des réseaux qu'aucun centre public ne sert (ex. 5C) sont extraites
  de l'archive de la machine (`--archive-serveur`). Tout est rangé avec
  `scart`, sans toucher à l'archive de la machine ; `bilan_formes_onde.txt`
  résume ce qui vient d'où.
- **Cache** : scrtdd garde les formes d'onde lues dans
  `performance.cacheDirectory` (`<dossier>/<profil>/wfcache`) : une relance
  sur les mêmes événements est bien plus rapide (Ambert : 7 min → 17 s de
  corrélation). Par défaut, ce dossier est dans l'installation de SeisComP,
  souvent en lecture seule (« cacheDirectory: failed to create path ») :
  l'étape 5 d'`INSTALLER.txt` le place dans `~/scrtdd/cache`, une fois par
  machine.

Une fois les sorties rapatriées (`reloc-event.csv`, `reloc-phase.csv`,
dossier de diagnostics), les scripts `dd_*` de LocQuality_ToolBox lisent
directement le dossier de la relocalisation : l'ajouter à `compare.scrtdd_runs`.

## Modèle 3D : découper une tuile

Le modèle 3D de Jean Virieux et Nouibat Ahmed (VP/VS en fonction de la
longitude, de la latitude et de la profondeur) s'obtient auprès de
ludovic.desmeuzes@univ-grenoble-alpes.fr ou
mickael.langlais@univ-grenoble-alpes.fr ; renseigner son chemin dans
`paths.model_file`. Deux scripts en tirent les fichiers NLL d'une région :

```
<model_file>.asc                          config.yaml
      (modèle global VP/VS)          (segment.zones : découpage en tuiles)
                    \                      /
                     v                    v
              ┌───────────────────────────────┐
              │     segment_from_zones.py     │
              └───────────────────────────────┘
                              │
                              v
                     <tuiles_dir>/<tuile>/
                       <tuile>_standard.csv
                       <tuile>_elevated.csv
                       README.txt
                              │
                              v
              ┌───────────────────────────────┐
              │        nll_pipeline.py        │
              └───────────────────────────────┘
                              │
                              v
                     <tuiles_dir>/<tuile>/model/
                       layer.P.mod.hdr / .buf
                       layer.S.mod.hdr / .buf
                       topo.asc
```

```bash
python segment_from_zones.py
python nll_pipeline.py
```

1. **`segment_from_zones.py`** découpe le modèle global en tuiles
   régionales (une par zone de `segment.zones` : `numero`, `nom`,
   `lon_min`, `lon_max`, `lat_min`, `lat_max`, et optionnellement
   `depth_max_km`), avec extension optionnelle en altitude pour couvrir la
   topographie.
2. **`nll_pipeline.py`** fait, pour chaque tuile, la projection Azimuthal
   Equidistant, l'interpolation sur grille régulière, l'extraction du plus
   grand rectangle complet, l'écriture des fichiers binaires NLL
   (`layer.P/S.mod.hdr/.buf`) et de la topographie (`topo.asc`).

   Avec `pipeline.interp_method: grille` (par défaut), chaque nœud de la
   grille NLL est ramené en longitude/latitude par la projection inverse et
   la vitesse est interpolée linéairement dans la grille d'origine du modèle :
   environ 10 s pour une tuile de 20 millions de nœuds, contre plus d'une
   heure avec l'ancienne interpolation par points dispersés (`linear` /
   `nearest`, gardée pour un modèle non régulier). Avec `pipeline.fix_vpvs`,
   les Vp/Vs physiquement impossibles sont corrigés dans les fichiers
   produits.

   Attention : `nll_pipeline.py` traite **tous** les sous-dossiers de
   `paths.tuiles_dir` qui ont un `README.txt`. Pour refaire une seule tuile,
   utiliser un dossier de travail et une configuration à part (exemple :
   `profils_travail/tuile_3D_60km/config_tuile_3D_60km.yaml`), passée avec
   `--config`.

Le code partagé (projection, lecture des `README.txt`, configuration) est
dans `nll_common.py`.

## En cas de problème

| Message ou symptôme | Cause probable |
| --- | --- |
| `Fichier de configuration introuvable : …` | Le fichier passé en `--config` n'existe pas (souvent une faute dans le chemin d'un `config_<région>.yaml`) |
| `NonLinLoc introuvable` | Lancer `python installer_nll.py`, ou indiquer le dossier des programmes dans `nll_bin` de `config.yaml` |
| `Vel2Grid a échoué` / `Grid2Time a échoué` | Le journal `.log` indiqué donne le détail (souvent une ligne mal écrite du modèle de vitesse) |
| Téléchargement des pointés bloqué ou en erreur | Serveur fdsnws inaccessible : réseau de l'université ou VPN ; tester l'adresse dans un navigateur |
| `topo.asc non généré` | Pas d'internet ou `srtm.py` absent ; relancer avec `--force`, ou `--sans-topo` |
| `… existe déjà (--force pour l'écraser)` | Profil ou région déjà créés : choisir un autre nom, ou `--force` |
| `⚠ N stations sans grille` | Stations absentes de l'inventaire du serveur (ou hors de la tuile 3D) : leurs phases sont ignorées |
| Séismes collés au fond de la grille (profondeur = `--prof-max`) | Grille de recherche trop peu profonde : recréer le profil avec un `--prof-max` plus grand |

## Documentation

Ce README est la référence des outils (commandes, options, fichiers
produits) : c'est lui qu'on met à jour avec le code.

- `docs/Mise en place NLL sur Seiscomp.pdf` : les concepts, qui ne changent
  pas avec le code — `TRANS`, modèle 1D vs 3D, grilles `VGGRID`/`LOCGRID`,
  ce que fait l'installation d'un profil sur OAR (scolv, screloc, scrtdd),
  explication ligne par ligne des paramètres (`vel2grid.in`, `grid2time.in`,
  `NLL.<profil>.conf`), et la voie manuelle avec les programmes de NonLinLoc.
  Les commandes y renvoient à ce README.
- `docs/vel2grid_grid2time.in.example` : fichier Vel2Grid + Grid2Time
  commenté pour un modèle 1D, pour comprendre ce qu'écrit
  `creer_profil.py` ou le faire à la main.
- `modeles_vitesse/` : modèles 1D prêts à passer en `--modele` :
  - `jura.nd` : modèle du Jura ;
  - `alpes_labo.txt` : modèle à 4 couches du laboratoire, celui du profil
    SeisComP `1D_ubaye`, des profils 1D du Mont-Blanc et du premier essai ;
  - `alpes_paul2001.txt` : modèle à 7 couches de Paul et al. (2001), réseau
    Sismalp (profil `05_ubaye_1D_paul2001`) ;
  - `auvergne_40km.txt` : modèle « auvergne-40km » des tables LOCSAT,
    retrouvé à partir des temps de trajet ; utilisé pour l'essaim d'Ambert
    (profil `05_ambert_1D_auvergne_topo`).

## Tests

```bash
pytest tests/
```

Les tests couvrent la projection Azimuthal Equidistant, la configuration,
l'extraction du plus grand rectangle complet, l'en-tête de `topo.asc`, la
conversion des XML SeisComP en pointés NLL, la préparation d'un run local,
la création d'un profil (lecture des modèles, géométrie du profil du Jura)
et la préparation de scrtdd (fenêtres de formes d'onde, routage).

## Structure des fichiers

```
Loc_ToolBox/
├── README.md                  ← ce fichier
├── requirements.txt           ← dépendances Python
├── config.example.yaml        ← configuration par défaut, chaque clé documentée (versionné)
├── config.yaml                ← configuration de la machine, facultative (non versionné)
├── installer_nll.py           ← télécharge et compile NonLinLoc dans <racine>/bin
├── choisir_zone.html          ← carte : dessiner la zone, obtenir la commande creer_profil.py
├── creer_profil.py            ← nouveau profil 1D ou 3D + configuration de la région
├── modele_1d_depuis_3d.py     ← modèle 1D en couches tiré du modèle 3D sur une zone
├── nll_run.py                 ← run NLL local : profil × période
├── hyp_vers_csv.py            ← .hyp d'un run → localisations.csv (sans relancer NLLoc)
├── fetch_picks.py             ← pointés d'une période depuis le serveur (fdsnws)
├── seiscomp_xml_to_obs.py     ← pointés SeisComP (XML déjà téléchargés) → NLLOC_OBS
├── profil_vers_seiscomp.py    ← profil local → dossier à installer dans SeisComP (scolv, scrtdd)
├── scrtdd_inputs.py           ← relocalisation scrtdd à partir d'un run local (entrées, profil, LANCER.txt)
├── telecharger_formes_onde.py ← sur le serveur : formes d'onde pour scrtdd (FDSN + archive)
├── segment_from_zones.py      ← modèle 3D : découpage en tuiles
├── nll_pipeline.py            ← modèle 3D : fichiers NLL de chaque tuile, topographie
├── nll_common.py              ← code partagé (projection, configuration, lecture)
├── modeles_vitesse/           ← modèles de vitesse 1D (Jura, Alpes, Auvergne)
├── modeles_scrtdd/            ← modèles de réglages scrtdd (essaim, région)
├── tests/                     ← tests unitaires (pytest)
└── docs/                      ← tutoriel NLL/SeisComP + exemple de fichier .in
```
