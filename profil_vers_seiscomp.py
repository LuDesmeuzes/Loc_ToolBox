"""
profil_vers_seiscomp.py
=======================
Prépare un profil local (creer_profil.py, nll_run.py) pour SeisComP : un
dossier à copier tel quel sur la machine SeisComP, avec le fichier de
contrôle, la topographie, les grilles de temps et les lignes de
configuration pour :
  - le localisateur NonLinLoc (plugin locnll, dans scolv) ;
  - scrtdd : les grilles sont déclarées comme table de temps de trajet
    SeisComP (plugin tttnll de scrtdd, interface NLLGrid), au nom du profil.
    Les profils scrtdd qui l'utilisent viennent de chaque relocalisation
    (scrtdd_inputs.py).

NLL et scrtdd lisent ainsi les mêmes grilles, celles calculées en local,
sans les recalculer. Pour relocaliser avec screloc toute la période des
runs, les XML journaliers des pointés (cache de fetch_picks.py,
fetch.cache_dir : passer la configuration de la région en --config) sont
joints, avec un screloc.cfg : screloc repart des mêmes origines et des
mêmes pointés que nll_run.py. Par défaut, seules les grilles des stations pointées
dans les runs du profil sont copiées (tous les runs de <run.runs_dir> dont
run.yaml nomme ce profil, ou ceux de --run).

--toutes-stations [KM] ajoute toutes les stations actives de l'inventaire
(fdsnws-station de la config) à moins de KM km (100 par défaut) de la grille
de recherche, et calcule leurs grilles manquantes (Grid2Time) : en temps
réel, NLL peut alors utiliser toute station pointée par scautopick, y compris
hors de la zone. --stations FICHIER limite cet ajout aux stations du fichier
(par exemple la sortie de slinktool -L : les stations reçues du seedlink).
Les runs ne sont alors plus obligatoires.

Le fichier de contrôle est autonome : les fichiers qu'il cite (topographie,
y compris celle d'un autre profil) sont copiés dans le dossier et cités par
leur chemin sur la machine SeisComP, ${NLLROOT} remplacé par --nllroot
(locnll n'interprète pas les variables dans le fichier de contrôle).

Vérifications : TRANS du fichier de contrôle identique à celui des grilles
copiées, stations des runs sans grille signalées, aucun chemin local restant.

Sorties (dans <racine>/export_seiscomp/<profil>/, à copier dans
<nllroot>/<profil>/) :
  - NLL.<profil>.conf     : fichier de contrôle NLL
  - topo.asc              : topographie (si le profil en a une)
  - time/                 : grilles de temps (.hdr, .buf) des stations des
                            runs, et grilles du modèle (.mod, exigées par tttnll)
  - scolv-NLL.cfg         : configuration SeisComP complète du plugin, pour
                            une première installation (plugin, NLLROOT, profil)
  - locnll_<profil>.cfg   : lignes du seul profil, à ajouter à un
                            scolv-NLL.cfg existant
  - scrtdd-NLL.cfg        : pour scrtdd, première installation : plugin
                            tttnll et table NLLGrid du profil
  - scrtdd_<profil>.cfg   : table seule, à ajouter à une configuration
                            scrtdd qui a déjà tttnll
  - screloc.cfg           : configuration de screloc (plugin, profil, origines
                            manuelles acceptées), à copier dans ~/.seiscomp/
  - screloc/entree/       : XML journaliers des périodes des runs (absents
                            du cache : signalés, screloc ne les traitera pas)
  - INSTALLER.txt         : commandes à copier, dans l'ordre

Le script ne se connecte pas au serveur et n'écrit rien en base.

Utilisation :
    python profil_vers_seiscomp.py --profil exemple_ubaye_1D
    python profil_vers_seiscomp.py --config <config de la région> --profil <profil>
    python profil_vers_seiscomp.py --config <config de la région> --profil <profil> \\
        --run <run>
    python profil_vers_seiscomp.py --config <config de la région> --profil <profil> \\
        --toutes-stations 100 --stations stations_seedlink.txt
"""

import argparse
import getpass
import re
import io
import shutil
import tempfile
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from nll_common import LANGUES, AzimuthalEquidistant, load_config, log, output_language, require_nll
from nll_run import (keyword_values, make_time_grids, read_grid_control, read_profile_conf,
                     stations_used, time_grid_root)


def profile_runs(runs_dir, profil, names=None):
    """Dossiers des runs du profil : ceux de names, sinon tous ceux dont run.yaml nomme profil."""
    runs = []
    for meta_path in sorted(Path(runs_dir).glob("*/run.yaml")):
        meta = yaml.safe_load(meta_path.read_text()) or {}
        if names is not None and meta_path.parent.name not in names:
            continue
        if meta.get("profil") != profil:
            if names is not None:
                raise SystemExit(f"Le run {meta_path.parent.name} est du profil {meta.get('profil')}, "
                                 f"pas {profil}")
            continue
        runs.append(meta_path.parent)
    missing = set(names or []) - {r.name for r in runs}
    if missing:
        raise SystemExit(f"Runs introuvables dans {runs_dir} : {', '.join(sorted(missing))}")
    return runs


def run_stations(run_dir):
    """Stations pointées d'un run : fichier de pointés de run.yaml, sinon phases.csv."""
    meta = yaml.safe_load((Path(run_dir) / "run.yaml").read_text()) or {}
    obs = meta.get("pointes")
    if obs and Path(obs).exists():
        return set().union(*stations_used(obs).values())
    phases = Path(run_dir) / "phases.csv"
    if phases.exists():
        return set(pd.read_csv(phases, usecols=["station"])["station"])
    raise SystemExit(f"Ni pointés ni phases.csv pour le run {run_dir}")


def read_station_list(path):
    """
    Codes de stations d'un fichier : un code par ligne, NET.STA, ou sortie de
    slinktool -L (« NET STA description »). Lignes vides et # ignorées.
    """
    codes = set()
    for line in Path(path).read_text().splitlines():
        parts = line.split()
        if not parts or parts[0].startswith("#"):
            continue
        if "." in parts[0]:
            codes.add(parts[0].split(".")[1])
        elif len(parts) > 1 and len(parts[0]) <= 2:
            codes.add(parts[1])
        else:
            codes.add(parts[0])
    return codes


def km_to_rectangle(lat, lon, region):
    """Distance approchée (km) d'un point au rectangle (lat_min, lon_min, lat_max, lon_max), 0 dedans."""
    lat_min, lon_min, lat_max, lon_max = region
    clat, clon = np.clip(lat, lat_min, lat_max), np.clip(lon, lon_min, lon_max)
    dy = (lat - clat) * 111.2
    dx = (lon - clon) * 111.2 * np.cos(np.radians((lat + clat) / 2))
    return np.hypot(dx, dy)


def parse_inventory(text):
    """Texte fdsnws-station (level=station) → {code: (lat, lon, altitude_km)}, première ligne par code."""
    if not text.strip():
        return {}
    inv = pd.read_csv(io.StringIO(text), sep="|")
    inv.columns = [c.strip().lstrip("#") for c in inv.columns]
    inv = inv.drop_duplicates("Station")
    return {r.Station: (float(r.Latitude), float(r.Longitude), float(r.Elevation) / 1000.0)
            for r in inv.itertuples()}


def inventory_near(url, region, margin_km, day):
    """
    Stations de l'inventaire actives le jour day (époque ouverte ou finissant
    après) à moins de margin_km km du rectangle region : {code: (lat, lon, alt_km)}.
    """
    lat_min, lon_min, lat_max, lon_max = region
    dlat = margin_km / 111.2
    dlon = margin_km / (111.2 * np.cos(np.radians(max(abs(lat_min), abs(lat_max)))))
    params = {"level": "station", "format": "text", "endafter": day.isoformat(),
              "minlatitude": f"{lat_min - dlat:.3f}", "maxlatitude": f"{lat_max + dlat:.3f}",
              "minlongitude": f"{lon_min - dlon:.3f}", "maxlongitude": f"{lon_max + dlon:.3f}"}
    with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(params)}", timeout=120) as resp:
        text = resp.read().decode() if resp.status != 204 else ""
    return {s: c for s, c in parse_inventory(text).items()
            if km_to_rectangle(c[0], c[1], region) <= margin_km}


def beyond_2d_grid(grid_control, conf_lines, coords):
    """
    Modèle 1D (grilles 2D) : stations dont la grille, limitée à la distance du
    modèle .mod, n'atteint pas le coin le plus éloigné de LOCGRID ; [] en 3D.
    """
    if "GRID2D" not in grid_control["gtmode"]:
        return []
    head = Path(f"{grid_control['model_root']}.P.mod.hdr").read_text().split()
    reach = (int(head[1]) - 1) * float(head[7])
    trans = keyword_values(conf_lines, "TRANS")
    nx, ny, _, x0, y0, _, dx, dy, _ = (float(v) for v in keyword_values(conf_lines, "LOCGRID")[:9])
    corners_x = np.array([x0, x0 + (nx - 1) * dx])
    corners_y = np.array([y0, y0 + (ny - 1) * dy])
    proj = AzimuthalEquidistant(float(trans[3]), float(trans[2]))
    far = []
    for s, (lat, lon, _) in sorted(coords.items()):
        x, y = proj.forward(lon, lat)
        dmax = np.hypot(np.abs(corners_x - x).max(), np.abs(corners_y - y).max())
        if dmax > reach:
            far.append(s)
    return far


def grid_files(grid_root, stations):
    """
    Fichiers des grilles (.time/.angle, .hdr/.buf, P et S) des stations, et
    stations sans aucune grille.
    """
    grid_root = Path(grid_root)
    files, without = [], []
    for s in sorted(stations):
        found = sorted(grid_root.parent.glob(f"{grid_root.name}.[PS].{s}.*.hdr"))
        found = [f for hdr in found for f in (hdr, hdr.with_suffix(".buf")) if f.exists()]
        if found:
            files += found
        else:
            without.append(s)
    return files, without


def model_files(grid_root):
    """Grilles du modèle (<préfixe>.P.mod.*, <préfixe>.S.mod.*), à côté des grilles de temps."""
    grid_root = Path(grid_root)
    return sorted(grid_root.parent.glob(f"{grid_root.name}.[PS].mod.*"))


def run_days(runs):
    """Jours (date) couverts par les runs, d'après debut et fin de run.yaml."""
    days = set()
    for run_dir in runs:
        meta = yaml.safe_load((Path(run_dir) / "run.yaml").read_text()) or {}
        day, fin = date.fromisoformat(str(meta["debut"])), date.fromisoformat(str(meta["fin"]))
        while day <= fin:
            days.add(day)
            day += timedelta(days=1)
    return sorted(days)


def copy_day_xml(cache_dir, days, out_dir):
    """
    Copie les XML journaliers <cache_dir>/<AAAA-MM-JJ>.xml des jours donnés
    dans out_dir ; renvoie (nombre d'événements, jours absents du cache).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    n_events, absent = 0, []
    for day in days:
        src = Path(cache_dir) / f"{day.isoformat()}.xml"
        if not src.exists():
            absent.append(day)
            continue
        shutil.copy2(src, out_dir / src.name)
        n_events += src.read_text().count("<event ")
    return n_events, absent


def hdr_trans(hdr_path):
    """(LatOrig, LongOrig, RotCW) de la ligne TRANSFORM d'un .hdr de grille."""
    text = Path(hdr_path).read_text()
    m = re.search(r"LatOrig\s+(\S+)\s+LongOrig\s+(\S+)\s+RotCW\s+(\S+)", text)
    if not m:
        raise SystemExit(f"Pas de TRANSFORM AZIMUTHAL_EQUIDIST lisible dans {hdr_path}")
    return tuple(float(v) for v in m.groups())


def check_trans(conf_lines, hdrs, tol=1e-4):
    """Arrête si le TRANS du fichier de contrôle diffère de celui d'une grille."""
    trans = keyword_values(conf_lines, "TRANS")
    if not trans or trans[0] != "AZIMUTHAL_EQUIDIST":
        raise SystemExit(f"TRANS AZIMUTHAL_EQUIDIST attendu dans le fichier de contrôle : {trans}")
    ref = (float(trans[2]), float(trans[3]), float(trans[4]))
    for hdr in hdrs:
        if not np.allclose(hdr_trans(hdr), ref, atol=tol):
            raise SystemExit(f"TRANS du profil {ref} différent de celui de {hdr.name} "
                             f"{hdr_trans(hdr)} : grilles d'un autre profil ?")


def export_conf(conf_path, profils_dir, remote_dir, out_dir):
    """
    Fichier de contrôle pour la machine SeisComP : chaque fichier cité par
    ${NLLROOT}/… est copié dans out_dir et cité par remote_dir/<nom>.
    Renvoie (lignes, fichiers copiés).
    """
    lines, copied = [], []
    for raw in Path(conf_path).read_text().splitlines():
        words = []
        for word in raw.split(" "):
            if "${NLLROOT}" in word:
                local = Path(word.replace("${NLLROOT}", str(profils_dir)))
                if not local.exists():
                    raise SystemExit(f"Fichier cité par {conf_path.name} introuvable : {local}")
                shutil.copy2(local, out_dir / local.name)
                copied.append(local.name)
                word = f"{remote_dir}/{local.name}"
            words.append(word)
        lines.append(" ".join(words))
    return lines, copied


def locgrid_region(conf_lines):
    """Rectangle géographique (lat_min, lon_min, lat_max, lon_max) de LOCGRID, au centième près vers l'extérieur."""
    trans = keyword_values(conf_lines, "TRANS")
    nx, ny, _, x0, y0, _, dx, dy, _ = (float(v) for v in keyword_values(conf_lines, "LOCGRID")[:9])
    x1, y1 = x0 + (nx - 1) * dx, y0 + (ny - 1) * dy
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    xs = [x0, xm, x1, x0, x1, x0, xm, x1]
    ys = [y0, y0, y0, ym, ym, y1, y1, y1]
    lon, lat = AzimuthalEquidistant(float(trans[3]), float(trans[2])).inverse(xs, ys)
    return (float(np.floor(lat.min() * 100) / 100), float(np.floor(lon.min() * 100) / 100),
            float(np.ceil(lat.max() * 100) / 100), float(np.ceil(lon.max() * 100) / 100))


def profile_block(profil, grid_prefix, region):
    """Lignes NonLinLoc.profile.<profil>.* de la configuration SeisComP."""
    p = f"NonLinLoc.profile.{profil}"
    return "\n".join([
        f"{p}.earthModelID = {profil}",
        f"{p}.tablePath = ${{NLLROOT}}/{profil}/time/{grid_prefix}",
        f"{p}.controlFile = ${{NLLROOT}}/{profil}/NLL.{profil}.conf",
        f"{p}.stationNameFormat = @STA@",
        f"{p}.region = {region[0]:.2f}, {region[1]:.2f}, {region[2]:.2f}, {region[3]:.2f}",
    ]) + "\n"


def scrtdd_block(profil, table_path):
    """
    Table NLLGrid du profil (chemin complet des grilles). Les profils scrtdd
    qui l'utilisent (tableModel = <profil>) sont écrits par scrtdd_inputs.py,
    un par relocalisation.
    """
    return f"ttt.NLLGrid.{profil}.tablePath = {table_path}\n"


# Commentaires des fichiers .cfg générés, par langue (les lignes de réglage ne changent pas)
CFG_COMMENTS = {
    "fr": {
        "scrtdd": ["Grilles NLL comme table de temps de trajet SeisComP (plugin tttnll de",
                   "scrtdd), écrites par profil_vers_seiscomp.py (Loc_ToolBox). Les",
                   "profils scrtdd viennent des relocalisations (scrtdd_inputs.py, LANCER.txt)."],
        "scolv": ["Configuration du plugin NonLinLoc (locnll) pour scolv, écrite par",
                  "profil_vers_seiscomp.py (Loc_ToolBox). Ajoutée à une copie de",
                  "scolv-PROD.cfg : voir INSTALLER.txt."],
        "screloc": ["Configuration du plugin NonLinLoc (locnll) pour screloc, écrite par",
                    "profil_vers_seiscomp.py (Loc_ToolBox). Copiée dans",
                    "~/.seiscomp/screloc.cfg : voir INSTALLER.txt."],
        "pick_error": "Incertitude (s) des pointés sans incertitude, comme en local",
        "profiles": "Profils disponibles (ordre = priorité pour une recherche automatique)",
    },
    "en": {
        "scrtdd": ["NLL grids as a SeisComP travel time table (tttnll plugin of",
                   "scrtdd), written by profil_vers_seiscomp.py (Loc_ToolBox). The",
                   "scrtdd profiles come from the relocations (scrtdd_inputs.py, LANCER.txt)."],
        "scolv": ["NonLinLoc plugin (locnll) configuration for scolv, written by",
                  "profil_vers_seiscomp.py (Loc_ToolBox). Appended to a copy of",
                  "scolv-PROD.cfg: see INSTALLER.txt."],
        "screloc": ["NonLinLoc plugin (locnll) configuration for screloc, written by",
                    "profil_vers_seiscomp.py (Loc_ToolBox). Copied to",
                    "~/.seiscomp/screloc.cfg: see INSTALLER.txt."],
        "pick_error": "Uncertainty (s) given to picks without one, as locally",
        "profiles": "Available profiles (order = priority for an automatic search)",
    },
}


def scrtdd_cfg(profil, block, langue="fr"):
    """scrtdd-NLL.cfg d'une première installation : plugin tttnll, liste des tables, un profil."""
    return "\n".join([f"# {line}" for line in CFG_COMMENTS[langue]["scrtdd"]] + [
        "plugins = ${plugins}, tttnll",
        f"ttt.NLLGrid.tables = {profil}",
        "",
    ]) + block


def screloc_cfg(profil, nllroot, block, pick_error, langue="fr"):
    """
    screloc.cfg : plugin et profil comme scolv-NLL.cfg, NonLinLoc choisi,
    origines manuelles acceptées (les origines de départ des XML sont les
    LOCSAT manuelles), sans les fichiers intermédiaires de NLL (une grille
    de densité de probabilité par événement).
    """
    return scolv_cfg(profil, nllroot, block, pick_error, langue, "screloc") + "\n".join([
        "",
        "NonLinLoc.saveIntermediateOutput = false",
        "reloc.locator = NonLinLoc",
        f"reloc.profile = {profil}",
        "reloc.allowManualOrigins = true",
    ]) + "\n"


def scolv_cfg(profil, nllroot, block, pick_error, langue="fr", module="scolv"):
    """
    scolv-NLL.cfg d'une première installation : plugin, chemins, incertitude
    des pointés qui n'en ont pas (celle de nll_run.py, phases.default_error_s ;
    0,5 s par défaut dans le plugin), un profil. module = screloc pour l'en-tête
    de screloc.cfg.
    """
    text = CFG_COMMENTS[langue]
    return "\n".join([f"# {line}" for line in text[module]] + [
        "plugins = ${plugins}, locnll",
        f"NLLROOT = {nllroot}",
        "NonLinLoc.outputPath = ${NLLROOT}/output/",
        f"# {text['pick_error']}",
        f"NonLinLoc.defaultPickError = {pick_error:g}",
        "",
        f"# {text['profiles']}",
        f"NonLinLoc.profiles = {profil}",
        "",
    ]) + block


def installer_text(profil, login, nllroot, out_dir, n_stations, n_events, runs_dir, langue="fr",
                   runs=None):
    """
    INSTALLER.txt : commandes à copier, sans commentaires (zsh). Le sommaire dit
    quelles étapes suivre selon l'usage, chaque étape dit sur quelle machine la
    lancer, et une alternative (cas A / cas B) est précédée de la commande qui
    dit laquelle s'applique. langue (fr, en) ne change que les explications :
    les commandes sont les mêmes.
    """
    en = langue == "en"

    def t(fr, english):
        return english if en else fr

    host = login.split("@")[-1]
    pdir = f"{nllroot}/{profil}"
    dd = f"{pdir}/screloc"
    pc = t("[ton ordinateur]", "[your computer]")
    sv = t(f"[serveur {host}]", f"[server {host}]")
    runs = list(runs or [])
    with_screloc = n_events > 0
    title = t(f"Installer le profil {profil} sur {host}", f"Installing profile {profil} on {host}")
    out = [title, "=" * len(title), t(
        f"Dossier préparé par profil_vers_seiscomp.py : fichier de contrôle NLL, grilles\n"
        f"de temps de {n_stations} stations, exemples de configuration. Ces commandes\n"
        f"n'écrivent rien dans la base de données.",
        f"Folder prepared by profil_vers_seiscomp.py: NLL control file, travel time\n"
        f"grids of {n_stations} stations, configuration examples. These commands\n"
        f"write nothing to the database."), ""]
    out += [t("Étapes à suivre selon l'usage :", "Steps to follow, depending on the use:"),
            t("  - localiser avec NonLinLoc dans scolv : étapes 1 à 4 ;",
              "  - locating with NonLinLoc in scolv: steps 1 to 4;"),
            t("  - relocaliser avec scrtdd (double différence) : étapes 1 et 5, puis le\n"
              "    LANCER.txt de chaque relocalisation (scrtdd_inputs.py)" + (" ;" if with_screloc else "."),
              "  - relocating with scrtdd (double difference): steps 1 and 5, then the\n"
              "    LANCER.txt of each relocation (scrtdd_inputs.py)" + (";" if with_screloc else "."))]
    if with_screloc:
        out.append(t("  - comparer le serveur au local avec screloc : étapes 1, 6 et 7.",
                     "  - comparing the server with the local runs using screloc: steps 1, 6 and 7."))
    out += ["", t(
        f"Où lancer les commandes : {pc} = la machine où tourne Loc_ToolBox ;\n"
        f"{sv} = la machine SeisComP, après « ssh {login} ».",
        f"Where to run the commands: {pc} = the machine running Loc_ToolBox;\n"
        f"{sv} = the SeisComP machine, after \"ssh {login}\"."), ""]

    out += [t(f"1. {pc} Copier le dossier sur le serveur :", f"1. {pc} Copy the folder to the server:"), "",
            f'ssh {login} "mkdir -p {nllroot}/output"',
            f"rsync -avz {out_dir}/ {login}:{pdir}/", ""]

    out += [t(f"2. {sv} Configurer scolv. Il y a deux cas : la première commande dit lequel.",
              f"2. {sv} Configure scolv. There are two cases: the first command tells which."), "",
            "ls ~/.seiscomp/scolv-NLL.cfg", "",
            t("   Cas A, « No such file or directory » : première installation. Copie de la\n"
              "   configuration scolv habituelle (scolv-PROD.cfg), puis ajout du plugin et du profil :",
              "   Case A, \"No such file or directory\": first installation. Copy of the usual\n"
              "   scolv configuration (scolv-PROD.cfg), then the plugin and the profile are added:"), "",
            "cp ~/.seiscomp/scolv-PROD.cfg ~/.seiscomp/scolv-NLL.cfg",
            f"cat {pdir}/scolv-NLL.cfg >> ~/.seiscomp/scolv-NLL.cfg", "",
            t("   Cas B, le fichier est affiché : il existe déjà, on n'y ajoute que ce profil.\n"
              "   Ne pas lancer aussi les commandes du cas A.",
              "   Case B, the file is listed: it already exists, only this profile is added.\n"
              "   Do not also run the commands of case A."), "",
            f"cat {pdir}/locnll_{profil}.cfg >> ~/.seiscomp/scolv-NLL.cfg",
            f"sed -i 's/^NonLinLoc.profiles = .*/&, {profil}/' ~/.seiscomp/scolv-NLL.cfg", "",
            t(f"   Dans les deux cas, contrôle : la liste doit contenir {profil}, une seule fois.",
              f"   In both cases, check: the list must contain {profil}, exactly once."), "",
            'grep "^NonLinLoc.profiles" ~/.seiscomp/scolv-NLL.cfg', ""]

    out += [t(f"3. {sv} Lancer scolv avec cette configuration, depuis le dossier qui contient\n"
              "   LaunchScolv.bash (celui d'où scolv est lancé d'habitude) :",
              f"3. {sv} Start scolv with this configuration, from the folder that holds\n"
              "   LaunchScolv.bash (the one scolv is usually started from):"), "",
            "./LaunchScolv.bash NLL", ""]

    step4 = [t(f"4. {sv} Essai dans scolv : ouvrir un événement de la zone, choisir le\n"
               f"   localisateur NonLinLoc et le profil {profil}, puis Relocate.",
               f"4. {sv} Test in scolv: open an event in the area, choose the NonLinLoc\n"
               f"   locator and the profile {profil}, then Relocate.")]
    if runs:
        step4.append(t("   Comparer à la localisation locale du même événement, dans ce fichier\n"
                       "   de ton ordinateur (une ligne par événement, colonne evid) :",
                       "   Compare with the local location of the same event, in this file on\n"
                       "   your computer (one line per event, column evid):"))
        step4 += [f"     {runs_dir}/{r}/localisations.csv" for r in runs]
    else:
        step4.append(t("   Pas de run local pour ce profil : comparer à l'origine LOCSAT de l'événement.",
                       "   No local run for this profile: compare with the event's LOCSAT origin."))
    out += step4 + [""]

    out += [t(f"5. {sv} scrtdd avec les mêmes grilles (plugin tttnll). Seulement pour relocaliser\n"
              "   avec scrtdd. D'abord, le plugin doit être installé : la commande doit\n"
              "   afficher tttnll.so. Sinon, s'adresser à l'administrateur du serveur.",
              f"5. {sv} scrtdd with the same grids (tttnll plugin). Only for relocating with\n"
              "   scrtdd. First, the plugin must be installed: the command must print\n"
              "   tttnll.so. Otherwise, ask the server's administrator."), "",
            "seiscomp exec bash -c 'ls $SEISCOMP_ROOT/share/plugins' | grep tttnll", "",
            t("   Dossier de cache des formes d'onde, une fois par machine (par défaut, scrtdd\n"
              "   l'écrit dans l'installation de SeisComP, souvent en lecture seule :\n"
              "   « cacheDirectory: failed to create path »). Sans effet s'il est déjà réglé :",
              "   Waveform cache folder, once per machine (by default, scrtdd writes it\n"
              "   inside the SeisComP installation, often read-only:\n"
              "   \"cacheDirectory: failed to create path\"). No effect if already set:"), "",
            "mkdir -p ~/scrtdd/cache",
            'grep -q "^performance.cacheDirectory" ~/.seiscomp/scrtdd.cfg || echo "performance.cacheDirectory = $HOME/scrtdd/cache" >> ~/.seiscomp/scrtdd.cfg',
            'grep "^performance.cacheDirectory" ~/.seiscomp/scrtdd.cfg', "",
            t("   Table de temps du profil. Il y a deux cas : la commande suivante dit lequel.",
              "   The profile's travel time table. There are two cases: the next command tells which."), "",
            'grep "^ttt.NLLGrid.tables" ~/.seiscomp/scrtdd.cfg', "",
            t(f"   Si la liste affichée contient déjà {profil} : rien à faire.\n"
              "   Cas A, rien ne s'affiche : première installation de tttnll.",
              f"   If the list shown already contains {profil}: nothing to do.\n"
              "   Case A, nothing is printed: first installation of tttnll."), "",
            f"cat {pdir}/scrtdd-NLL.cfg >> ~/.seiscomp/scrtdd.cfg", "",
            t("   Cas B, une liste s'affiche sans ce profil : ajout de la table. Ne pas\n"
              "   lancer aussi la commande du cas A.",
              "   Case B, a list is printed without this profile: the table is added. Do\n"
              "   not also run the command of case A."), "",
            f"cat {pdir}/scrtdd_{profil}.cfg >> ~/.seiscomp/scrtdd.cfg",
            f"sed -i 's/^ttt.NLLGrid.tables = .*/&, {profil}/' ~/.seiscomp/scrtdd.cfg", "",
            t(f"   Contrôle : la liste doit contenir {profil}, une seule fois.",
              f"   Check: the list must contain {profil}, exactly once."), "",
            'grep "^ttt.NLLGrid.tables" ~/.seiscomp/scrtdd.cfg', "",
            t("   Les profils scrtdd qui utilisent cette table viennent de chaque relocalisation :\n"
              "   scrtdd_inputs.py --run … --reloc … écrit le profil, les entrées et les\n"
              "   commandes (LANCER.txt).",
              "   The scrtdd profiles that use this table come from each relocation:\n"
              "   scrtdd_inputs.py --run … --reloc … writes the profile, the inputs and\n"
              "   the commands (LANCER.txt).")]

    if with_screloc:
        out += ["", t(
            f"6. {sv} screloc sur toute la période des runs ({n_events} événements), à partir\n"
            "   des mêmes origines et pointés qu'en local. screloc lit l'inventaire dans la\n"
            "   base (-d) et écrit du XML, sans rien écrire en base.",
            f"6. {sv} screloc over the whole period of the runs ({n_events} events), from\n"
            "   the same origins and picks as locally. screloc reads the inventory from\n"
            "   the database (-d) and writes XML, without writing to the database."), "",
            t("   Configuration de screloc. Si la première commande affiche le fichier, il\n"
              "   existe déjà : la seconde ne l'écrase pas (cp -n) ; y ajouter alors à la main\n"
              f"   les lignes de {pdir}/screloc.cfg qui manquent.",
              "   screloc configuration. If the first command lists the file, it already\n"
              "   exists: the second does not overwrite it (cp -n); then add by hand the\n"
              f"   lines of {pdir}/screloc.cfg that are missing."), "",
            "ls ~/.seiscomp/screloc.cfg",
            f"cp -n {pdir}/screloc.cfg ~/.seiscomp/screloc.cfg", "",
            t("   Connexion à la base, lue dans la configuration de scolv. La seconde commande\n"
              "   doit afficher une adresse du type mysql://…@…/seiscomp ; si elle n'affiche\n"
              "   rien, recopier à la main la ligne database de la configuration de scolv.\n"
              "   À refaire après une reconnexion ssh : la variable disparaît avec la session.",
              "   Database connection, read from the scolv configuration. The second command\n"
              "   must print an address like mysql://…@…/seiscomp; if it prints nothing,\n"
              "   copy the database line of the scolv configuration by hand.\n"
              "   Redo it after reconnecting with ssh: the variable ends with the session."), "",
            'BASE=$(grep -h "^database *=" ~/.seiscomp/scolv-PROD.cfg ~/.seiscomp/global.cfg | head -1 | cut -d= -f2- | xargs)',
            'echo "$BASE"', "",
            t("   Relocalisation, un jour après l'autre (seiscomp exec charge l'environnement de\n"
              "   SeisComP, sans quoi le plugin locnll est introuvable). Les erreurs de screloc\n"
              "   s'affichent pendant la boucle. Le compte final doit donner "
              f"{n_events} ; chaque\n"
              "   fichier de sortie contient les origines de départ et les relocalisées, dont\n"
              "   l'identifiant est celui de l'origine de départ suivi de .nll.",
              "   Relocation, one day after another (seiscomp exec loads the SeisComP\n"
              "   environment, without which the locnll plugin cannot be found). screloc's\n"
              f"   errors are printed during the loop. The final count must be {n_events}; each\n"
              "   output file contains the starting origins and the relocated ones, whose ID\n"
              "   is that of the starting origin followed by .nll."), "",
            f"mkdir -p {dd}/sortie",
            f'for f in {dd}/entree/*.xml; do seiscomp exec screloc -d "$BASE" --ep $f --origin-id-suffix .nll > {dd}/sortie/$(basename $f); done',
            f"grep -o '<origin publicID=\"[^\"]*\\.nll\"' {dd}/sortie/*.xml | wc -l", "",
            t(f"7. {pc} Rapatrier les sorties :", f"7. {pc} Bring the outputs back:"), "",
            f"rsync -avz {login}:{dd}/sortie/ {runs_dir}/screloc_{profil}/"]
    return "\n".join(out) + "\n"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Prépare un profil local pour SeisComP (scolv, screloc, scrtdd).",
        epilog="Exemple : python profil_vers_seiscomp.py --profil exemple_ubaye_1D",
    )
    parser.add_argument("--profil", required=True, help="Nom du profil (dossier de run.profils_dir)")
    parser.add_argument("--run", action="append", metavar="NOM",
                        help="Run dont prendre les stations (répétable ; défaut : tous les runs du profil)")
    parser.add_argument("--toutes-stations", type=float, nargs="?", const=100.0, metavar="KM",
                        help="Ajouter toutes les stations actives de l'inventaire à moins de KM km "
                             "de la grille de recherche (défaut : 100) et calculer leurs grilles")
    parser.add_argument("--stations", metavar="FICHIER",
                        help="Avec --toutes-stations : seulement les stations de ce fichier "
                             "(un code par ligne, NET.STA, ou sortie de slinktool -L)")
    parser.add_argument("--utilisateur", default=getpass.getuser(),
                        help="Identifiant sur la machine SeisComP (défaut : celui de cette machine)")
    parser.add_argument("--hote", default="ist-oar.u-ga.fr",
                        help="Machine SeisComP (défaut : ist-oar.u-ga.fr)")
    parser.add_argument("--nllroot",
                        help="Dossier des profils sur la machine SeisComP "
                             "(défaut : /home/<utilisateur>/.seiscomp/nll)")
    parser.add_argument("--force", action="store_true",
                        help="Écraser un export existant du même profil")
    parser.add_argument("--langue", choices=LANGUES,
                        help="Langue d'INSTALLER.txt et des commentaires des .cfg "
                             "(défaut : clé langue de la config, sinon fr)")
    parser.add_argument(
        "--config",
        default=str(Path(__file__).resolve().parent / "config.yaml"),
        help="Chemin vers le fichier de configuration YAML (défaut : config.yaml)",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    config = load_config(args.config)
    langue = output_language(config, args.langue)
    profils_dir = Path(config["run"]["profils_dir"])
    profile_dir = profils_dir / args.profil
    conf_path = profile_dir / f"NLL.{args.profil}.conf"
    if not conf_path.exists():
        raise SystemExit(f"Configuration du profil introuvable : {conf_path}")
    nllroot = (args.nllroot or f"/home/{args.utilisateur}/.seiscomp/nll").rstrip("/")
    remote_dir = f"{nllroot}/{args.profil}"
    out_dir = Path(config["racine"]) / "export_seiscomp" / args.profil
    if out_dir.exists():
        if not args.force:
            raise SystemExit(f"{out_dir} existe déjà (--force pour l'écraser)")
        shutil.rmtree(out_dir)
    (out_dir / "time").mkdir(parents=True)

    log(f"Profil {args.profil} → {args.utilisateur}@{args.hote}:{remote_dir}")
    if args.stations and args.toutes_stations is None:
        raise SystemExit("--stations va avec --toutes-stations")
    runs = profile_runs(config["run"]["runs_dir"], args.profil, args.run)
    if not runs and args.toutes_stations is None:
        raise SystemExit(f"Aucun run du profil {args.profil} dans {config['run']['runs_dir']} "
                         "(nll_run.py d'abord, ou --run, ou --toutes-stations)")
    stations = set().union(set(), *(run_stations(r) for r in runs))
    if runs:
        log(f"{len(runs)} runs, {len(stations)} stations pointées : "
            f"{', '.join(r.name for r in runs)}", 1)

    grid_control = read_grid_control(profile_dir, profils_dir)
    grid_root = time_grid_root(profile_dir, grid_control)
    if args.toutes_stations is not None:
        stations |= add_inventory_stations(args, config, profils_dir, conf_path, grid_control,
                                           grid_root)
    files, without = grid_files(grid_root, stations)
    if without:
        log(f"⚠ {len(without)} stations sans grille (ignorées par NLL, comme en local) : "
            f"{', '.join(without)}", 1)
    if not files:
        raise SystemExit(f"Aucune grille de temps pour ces stations dans {grid_root.parent}")

    models = model_files(grid_root)
    if not models:
        log(f"⚠ Pas de grilles du modèle ({grid_root.name}.P.mod.*) à côté des grilles de temps : "
            "NLL fonctionnera, pas scrtdd (tttnll)", 1)
    lines, copied = export_conf(conf_path, profils_dir, remote_dir, out_dir)
    check_trans(lines, [f for f in files + models if f.suffix == ".hdr"])
    files += models
    for f in files:
        shutil.copy2(f, out_dir / "time" / f.name)
    size = sum(f.stat().st_size for f in files) / 1e6
    log(f"{len(files)} fichiers de grilles ({size:.0f} Mo), {', '.join(copied) or 'pas de fichier'} "
        "cité par le fichier de contrôle", 1)
    (out_dir / conf_path.name).write_text("\n".join(lines) + "\n")

    region = locgrid_region(lines)
    block = profile_block(args.profil, grid_root.name, region)
    (out_dir / f"locnll_{args.profil}.cfg").write_text(block)
    pick_error = (config["phases"].get("default_error_s") or {}).get("P", 0.02)
    (out_dir / "scolv-NLL.cfg").write_text(scolv_cfg(args.profil, nllroot, block, pick_error, langue))
    dd_block = scrtdd_block(args.profil, f"{remote_dir}/time/{grid_root.name}")
    (out_dir / f"scrtdd_{args.profil}.cfg").write_text(dd_block)
    (out_dir / "scrtdd-NLL.cfg").write_text(scrtdd_cfg(args.profil, dd_block, langue))
    (out_dir / "screloc.cfg").write_text(screloc_cfg(args.profil, nllroot, block, pick_error, langue))
    n_events, absent = copy_day_xml(config["fetch"]["cache_dir"], run_days(runs),
                                    out_dir / "screloc" / "entree")
    log(f"screloc : {n_events} événements dans les XML journaliers de {config['fetch']['cache_dir']}", 1)
    if absent:
        log(f"⚠ {len(absent)} jours absents du cache (--config de la région ?) : "
            f"{absent[0]} … {absent[-1]}", 1)
    n_stations = len(stations) - len(without)
    (out_dir / "INSTALLER.txt").write_text(
        installer_text(args.profil, f"{args.utilisateur}@{args.hote}", nllroot, out_dir, n_stations,
                       n_events, config["run"]["runs_dir"], langue, runs=[r.name for r in runs]))

    local = [p.name for p in out_dir.iterdir() if p.is_file() and p.suffix in (".conf", ".cfg")
             and re.search(re.escape(str(Path(config["racine"]))) + "|/Users/", p.read_text())]
    if local:
        raise SystemExit(f"Chemins locaux restants dans {', '.join(local)}")
    log(f"→ {out_dir} (commandes : INSTALLER.txt)", 1)
    log("Terminé.")


if __name__ == "__main__":
    main()
