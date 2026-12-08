#!/usr/bin/env python3
"""
modele_1d_depuis_3d.py
======================
Tire un modèle de vitesse 1D en couches du modèle 3D (« LON LAT DEPTH VP
VS », celui de paths.model_file) sur une zone, pour creer_profil.py --modele.

Étapes :
  1. extraction des profils verticaux (Vp, Vs) du modèle 3D dans la zone,
     sans ceux qui contiennent de l'eau (Vp < 2 km/s : mer) ; avec
     --sismicite, seulement ceux qui ont au moins --min-voisins séismes du
     catalogue à moins de --rayon km, pour que le modèle représente l'endroit
     où sont les séismes (si le catalogue en compte moins de --min-seismes
     dans la zone, ou s'il reste moins de 20 profils : toute la zone, et le
     script le dit) ;
  2. profil médian (et quantiles 10 et 90 %) à chaque profondeur, de 0 à
     --prof-max km ;
  3. découpage en --couches couches à vitesse constante, aux interfaces
     communes à Vp et Vs qui minimisent l'écart relatif au profil médian
     (programmation dynamique, au km). La vitesse de chaque couche est la
     moyenne harmonique du profil médian sur la couche : le temps de trajet
     vertical à travers la couche est conservé. La dernière couche se
     prolonge en dessous de --prof-max.

Sorties (dans --sortie, défaut <racine>/modeles_vitesse/) :
  - <nom>.txt          : modèle en couches « toit Vp Vs densité », lisible
                         par creer_profil.py --modele (densité de Gardner,
                         indicative : Grid2Time ne s'en sert pas) ;
  - <nom>_mediane.csv  : profil médian et quantiles, au km ;
  - <nom>.png          : profils de la zone, médiane, modèle en couches et
                         modèles 1D de comparaison (--comparer), si
                         matplotlib est installé.

La profondeur 0 du modèle 3D est le niveau de la mer ; creer_profil.py
prolonge la première couche jusqu'au toit des grilles (-5 km).

Exemple :
    python modele_1d_depuis_3d.py --nom alpes_sud_3d1d --lat 43.9 45.1 --lon 4.5 7.6 \\
        --sismicite catalogue.txt --comparer modeles_vitesse/alpes_labo.txt
"""

import argparse
import math
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from nll_common import AzimuthalEquidistant, load_config, log

# ─────────────────────────────────────────────────────────────────────────────
# LECTURE
# ─────────────────────────────────────────────────────────────────────────────


def read_model_3d(path, sep=r"\s+", header=True, depth_in_meters=True, velocities_in_ms=True):
    """Modèle 3D → DataFrame lon, lat, depth (km), vp, vs (km/s)."""
    df = pd.read_csv(path, sep=sep, header=0 if header else None, engine="python" if sep != r"\s+" else "c")
    df = df.iloc[:, :5]
    df.columns = ["lon", "lat", "depth", "vp", "vs"]
    if depth_in_meters:
        df["depth"] = df["depth"] / 1000.0
    if velocities_in_ms:
        df[["vp", "vs"]] = df[["vp", "vs"]] / 1000.0
    return df


def read_catalogue(path):
    """
    Positions des séismes d'un catalogue : texte fdsnws-event (« | »), ou CSV
    avec des colonnes latitude/longitude (ou lat/lon), comme localisations.csv.
    """
    first = Path(path).read_text(errors="replace").split("\n", 1)[0]
    sep = "|" if "|" in first else ("," if "," in first else r"\s+")
    df = pd.read_csv(path, sep=sep, engine="python")
    cols = {c.lower().lstrip("#").strip(): c for c in df.columns}
    lat = cols.get("latitude") or cols.get("lat")
    lon = cols.get("longitude") or cols.get("lon")
    if not lat or not lon:
        raise SystemExit(f"{path} : colonnes latitude et longitude introuvables ({list(df.columns)})")
    return df[[lat, lon]].rename(columns={lat: "lat", lon: "lon"}).dropna().to_numpy(float)


def read_layered(path):
    """Modèle 1D « toit Vp Vs [densité] » (format de modeles_vitesse/) → liste (toit, vp, vs)."""
    rows = []
    for raw in Path(path).read_text().splitlines():
        parts = raw.split("#", 1)[0].split()
        try:
            values = [float(v) for v in parts]
        except ValueError:
            continue
        if len(values) >= 3:
            rows.append(tuple(values[:3]))
    return sorted(rows)


# ─────────────────────────────────────────────────────────────────────────────
# CALCUL
# ─────────────────────────────────────────────────────────────────────────────


def columns_in_zone(df, zone):
    """Nœuds du modèle dans la zone (lat_min, lat_max, lon_min, lon_max)."""
    lat_min, lat_max, lon_min, lon_max = zone
    sel = df[df.lat.between(lat_min, lat_max) & df.lon.between(lon_min, lon_max)]
    if sel.empty:
        raise SystemExit(f"Aucun nœud du modèle 3D dans la zone {zone} "
                         f"(modèle : {df.lat.min()}–{df.lat.max()}° N, {df.lon.min()}–{df.lon.max()}° E)")
    return sel


def drop_water(sel, vp_min=2.0):
    """Retire les colonnes qui contiennent de l'eau (Vp < vp_min km/s) : mer, lacs profonds."""
    wet = sel.loc[sel.vp < vp_min, ["lon", "lat"]].drop_duplicates()
    if wet.empty:
        return sel, 0
    merged = sel.merge(wet.assign(_wet=True), on=["lon", "lat"], how="left")
    return sel[merged["_wet"].isna().to_numpy()], len(wet)


def near_seismicity(sel, events, radius_km, min_events=1):
    """Garde les colonnes (lon, lat) qui ont au moins min_events séismes à moins de radius_km."""
    cols = sel[["lon", "lat"]].drop_duplicates().to_numpy(float)
    lat0, lon0 = float(np.mean(cols[:, 1])), float(np.mean(cols[:, 0]))
    proj = AzimuthalEquidistant(lon0, lat0)
    cx, cy = proj.forward(cols[:, 0], cols[:, 1])
    ex, ey = proj.forward(events[:, 1], events[:, 0])
    cx, cy, ex, ey = map(np.asarray, (cx, cy, ex, ey))
    keep = np.zeros(len(cols), dtype=bool)
    r2 = radius_km ** 2
    for i in range(0, len(cols), 500):  # par paquets, pour limiter la mémoire
        d2 = (cx[i:i + 500, None] - ex[None, :]) ** 2 + (cy[i:i + 500, None] - ey[None, :]) ** 2
        keep[i:i + 500] = (d2 <= r2).sum(axis=1) >= min_events
    kept = {(round(a, 6), round(b, 6)) for a, b in cols[keep]}
    mask = [(round(a, 6), round(b, 6)) in kept for a, b in zip(sel.lon, sel.lat)]
    return sel[np.asarray(mask)], int(keep.sum()), len(cols)


def median_profile(sel, prof_max):
    """Profil médian et quantiles 10/90 % au km, de 0 à prof_max (interpolé si besoin)."""
    g = sel[sel.depth <= prof_max + 1e-6].groupby("depth")
    prof = pd.DataFrame({
        "vp_med": g.vp.median(), "vs_med": g.vs.median(),
        "vp_p10": g.vp.quantile(0.10), "vp_p90": g.vp.quantile(0.90),
        "vs_p10": g.vs.quantile(0.10), "vs_p90": g.vs.quantile(0.90),
    })
    depths = np.arange(0.0, prof_max + 1e-6, 1.0)
    prof = prof.reindex(prof.index.union(depths)).interpolate(method="index").reindex(depths)
    prof.index.name = "depth_km"
    return prof


def segment_cost(vp, vs):
    """
    cost[i][j] : écart relatif (somme des carrés) entre les échantillons i..j-1
    et leur moyenne harmonique, Vp et Vs additionnés.
    """
    n = len(vp)
    cost = np.full((n + 1, n + 1), np.inf)
    for i in range(n):
        for j in range(i + 1, n + 1):
            c = 0.0
            for v in (vp[i:j], vs[i:j]):
                h = (j - i) / np.sum(1.0 / v)
                c += float(np.sum(((v - h) / h) ** 2))
            cost[i, j] = c
    return cost


def fit_layers(vp, vs, n_layers):
    """
    Découpage optimal de profils échantillonnés au km en n_layers couches
    (programmation dynamique) → (bornes des couches en indices, écart RMS
    relatif). Les bornes commencent à 0 et finissent à len(vp).
    """
    n = len(vp)
    n_layers = max(1, min(n_layers, n))
    cost = segment_cost(vp, vs)
    best = np.full((n_layers + 1, n + 1), np.inf)
    prev = np.zeros((n_layers + 1, n + 1), dtype=int)
    best[0, 0] = 0.0
    for k in range(1, n_layers + 1):
        for j in range(k, n + 1):
            cands = best[k - 1, k - 1:j] + cost[k - 1:j, j]
            i = int(np.argmin(cands))
            best[k, j] = cands[i]
            prev[k, j] = i + k - 1
    bounds = [n]
    for k in range(n_layers, 0, -1):
        bounds.append(prev[k, bounds[-1]])
    bounds = bounds[::-1]
    rms = math.sqrt(best[n_layers, n] / (2 * n))
    return bounds, rms


def layers_from_bounds(depths, vp, vs, bounds):
    """Couches (toit, vp, vs) : moyenne harmonique du profil sur chaque couche."""
    out = []
    for i, j in zip(bounds, bounds[1:]):
        out.append((float(depths[i]), (j - i) / float(np.sum(1.0 / vp[i:j])),
                    (j - i) / float(np.sum(1.0 / vs[i:j]))))
    return out


def gardner_density(vp_kms):
    """Densité (g/cm³) de Gardner à partir de Vp (km/s), indicative."""
    return 0.31 * (vp_kms * 1000.0) ** 0.25


def model_text(nom, zone, layers, n_cols, n_total, prof_max, rms, source, sismicite, rayon,
               min_voisins=1):
    lat_min, lat_max, lon_min, lon_max = zone
    if sismicite:
        origine = (f"{n_cols} colonnes sur {n_total} de la zone, celles qui ont au moins "
                   f"{min_voisins} séismes de {Path(sismicite).name} à moins de {rayon:g} km")
    else:
        origine = f"toutes les colonnes de la zone ({n_total})"
    lines = [
        f"# Modèle 1D {nom}, tiré du modèle 3D {Path(source).name} par modele_1d_depuis_3d.py "
        f"({date.today().isoformat()}).",
        f"# Zone : {lat_min}–{lat_max}° N, {lon_min}–{lon_max}° E ; {origine}.",
        f"# Profil médian de 0 à {prof_max:g} km découpé en {len(layers)} couches (moyenne "
        f"harmonique par couche) ; écart RMS relatif au profil médian : {100 * rms:.1f} %.",
        "# Une ligne par couche : toit (km sous le niveau de la mer), Vp, Vs (km/s), densité.",
        "# Vitesses constantes dans chaque couche ; creer_profil.py prolonge la",
        "# première jusqu'à -5 km pour couvrir le relief. Densités de Gardner,",
        "# indicatives (non utilisées par Grid2Time).",
    ]
    lines += [f"{top:5.1f}   {vp:5.2f}   {vs:5.2f}   {gardner_density(vp):4.2f}" for top, vp, vs in layers]
    return "\n".join(lines) + "\n"


# ─────────────────────────────────────────────────────────────────────────────
# FIGURE
# ─────────────────────────────────────────────────────────────────────────────


def step_xy(layers, idx, zmax):
    """Escalier (vitesse, profondeur) d'un modèle en couches, jusqu'à zmax."""
    xs, ys = [], []
    for k, layer in enumerate(layers):
        top = max(layer[0], 0.0)
        bottom = layers[k + 1][0] if k + 1 < len(layers) else zmax
        if bottom <= 0:
            continue
        xs += [layer[idx], layer[idx]]
        ys += [top, min(bottom, zmax)]
    return xs, ys


def make_figure(path, nom, sel, prof, layers, comparisons, prof_max, max_columns=300):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        log("matplotlib absent : pas de figure", 1)
        return False
    fig, axes = plt.subplots(1, 2, figsize=(10, 7), sharey=True)
    cols = sel[["lon", "lat"]].drop_duplicates()
    if len(cols) > max_columns:
        cols = cols.sample(max_columns, random_state=0)
    sub = sel.merge(cols, on=["lon", "lat"])
    sub = sub[sub.depth <= prof_max]
    colors = ["#2b6cb0", "#c05621", "#2f855a", "#6b46c1", "#975a16"]
    for ax, key, label, idx in ((axes[0], "vp", "Vp (km/s)", 1), (axes[1], "vs", "Vs (km/s)", 2)):
        for _, g in sub.groupby(["lon", "lat"]):
            ax.plot(g[key], g.depth, color="#a0aec0", lw=0.4, alpha=0.35)
        ax.fill_betweenx(prof.index, prof[f"{key}_p10"], prof[f"{key}_p90"], color="#718096",
                         alpha=0.25, label="10–90 %")
        ax.plot(prof[f"{key}_med"], prof.index, color="#1a202c", lw=2, label="médiane")
        x, y = step_xy(layers, idx, prof_max)
        ax.plot(x, y, color="#e53e3e", lw=2.5, label=f"{nom} ({len(layers)} couches)")
        for (cname, clayers), color in zip(comparisons, colors):
            x, y = step_xy(clayers, idx, prof_max)
            ax.plot(x, y, color=color, lw=1.5, ls="--", label=cname)
        ax.set_xlabel(label)
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("Profondeur (km sous le niveau de la mer)")
    axes[0].set_ylim(prof_max, 0)
    axes[1].legend(loc="lower left", fontsize=8)
    fig.suptitle(f"{nom} : {cols.shape[0] if len(cols) < max_columns else max_columns} profils "
                 f"du modèle 3D tracés", fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return True


# ─────────────────────────────────────────────────────────────────────────────
# PRINCIPAL
# ─────────────────────────────────────────────────────────────────────────────


def parse_args():
    parser = argparse.ArgumentParser(
        description="Tire un modèle 1D en couches du modèle 3D sur une zone (pour creer_profil.py --modele).")
    parser.add_argument("--nom", required=True, help="Nom du modèle : <nom>.txt, <nom>.png…")
    parser.add_argument("--lat", required=True, nargs=2, type=float, metavar=("MIN", "MAX"),
                        help="Latitudes de la zone, en degrés")
    parser.add_argument("--lon", required=True, nargs=2, type=float, metavar=("MIN", "MAX"),
                        help="Longitudes de la zone, en degrés")
    parser.add_argument("--modele-3d", metavar="FICHIER",
                        help="Modèle 3D « LON LAT DEPTH VP VS » (défaut : paths.model_file)")
    parser.add_argument("--prof-max", type=float, default=60.0,
                        help="Profondeur maximale du profil, en km (défaut : 60)")
    parser.add_argument("--couches", type=int, default=6, help="Nombre de couches (défaut : 6)")
    parser.add_argument("--sismicite", metavar="CATALOGUE",
                        help="Catalogue (texte fdsnws-event, ou CSV latitude/longitude) : ne garder "
                             "que les profils proches des séismes")
    parser.add_argument("--rayon", type=float, default=10.0,
                        help="Avec --sismicite : rayon autour de chaque profil, en km (défaut : 10)")
    parser.add_argument("--min-voisins", type=int, default=30,
                        help="Avec --sismicite : nombre minimal de séismes dans ce rayon pour garder "
                             "un profil (défaut : 30)")
    parser.add_argument("--min-seismes", type=int, default=30,
                        help="Avec --sismicite : en dessous de ce nombre de séismes dans la zone, "
                             "toute la zone est prise (défaut : 30)")
    parser.add_argument("--comparer", nargs="*", default=[], metavar="MODELE",
                        help="Modèles 1D (format de modeles_vitesse/) à tracer sur la figure")
    parser.add_argument("--sortie", help="Dossier de sortie (défaut : <racine>/modeles_vitesse)")
    parser.add_argument("--force", action="store_true", help="Écraser un modèle existant")
    parser.add_argument("--config", default=str(Path(__file__).resolve().parent / "config.yaml"),
                        help="Configuration de la machine (défaut : config.yaml)")
    return parser.parse_args()


def main():
    args = parse_args()
    (lat_min, lat_max), (lon_min, lon_max) = sorted(args.lat), sorted(args.lon)
    zone = (lat_min, lat_max, lon_min, lon_max)
    config = load_config(args.config)
    out_dir = Path(args.sortie or Path(config["racine"]) / "modeles_vitesse")
    out_txt = out_dir / f"{args.nom}.txt"
    if out_txt.exists() and not args.force:
        raise SystemExit(f"{out_txt} existe déjà (--force pour l'écraser)")
    model_file = args.modele_3d or (config.get("paths") or {}).get("model_file")
    if not model_file or not Path(model_file).exists():
        raise SystemExit(f"Modèle 3D introuvable : {model_file} (--modele-3d, ou paths.model_file)")

    seg = config.get("segment") or {}
    pipe = config.get("pipeline") or {}
    log(f"Modèle 1D {args.nom} : {lat_min}–{lat_max}° N, {lon_min}–{lon_max}° E")
    df = read_model_3d(model_file, seg.get("model_sep", r"\s+"), seg.get("model_header", True),
                       seg.get("depth_in_meters", True), pipe.get("velocities_in_ms", True))
    sel = columns_in_zone(df, zone)
    sel, n_wet = drop_water(sel)
    if n_wet:
        log(f"{n_wet} profils en mer (eau, Vp < 2 km/s) écartés", 1)
    if sel.empty:
        raise SystemExit("La zone n'a que des profils en mer")
    n_total = len(sel[["lon", "lat"]].drop_duplicates())
    n_cols, sismicite = n_total, None
    if args.sismicite:
        events = read_catalogue(args.sismicite)
        inside = events[(events[:, 0] >= lat_min) & (events[:, 0] <= lat_max)
                        & (events[:, 1] >= lon_min) & (events[:, 1] <= lon_max)]
        if len(inside) < args.min_seismes:
            log(f"{len(inside)} séismes du catalogue dans la zone (< {args.min_seismes}) : "
                f"toute la zone est prise", 1)
        else:
            near, n_cols, _ = near_seismicity(sel, events, args.rayon, args.min_voisins)
            if n_cols < 20:
                log(f"seulement {n_cols} profils avec {args.min_voisins} séismes à moins de "
                    f"{args.rayon:g} km : toute la zone est prise", 1)
                n_cols = n_total
            else:
                sel, sismicite = near, args.sismicite
                log(f"{len(inside)} séismes dans la zone : {n_cols} profils sur {n_total} "
                    f"avec au moins {args.min_voisins} séismes à moins de {args.rayon:g} km", 1)
    else:
        log(f"{n_total} profils dans la zone", 1)

    prof = median_profile(sel, args.prof_max)
    depths = prof.index.to_numpy()
    vp, vs = prof.vp_med.to_numpy(), prof.vs_med.to_numpy()
    for k in range(3, 11):
        _, r = fit_layers(vp, vs, k)
        log(f"{k:2d} couches : écart RMS {100 * r:.1f} %" + ("  ←" if k == args.couches else ""), 1)
    bounds, rms = fit_layers(vp, vs, args.couches)
    layers = layers_from_bounds(depths, vp, vs, bounds)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_txt.write_text(model_text(args.nom, zone, layers, n_cols, n_total, args.prof_max, rms,
                                  model_file, sismicite, args.rayon, args.min_voisins))
    prof.round(4).to_csv(out_dir / f"{args.nom}_mediane.csv")
    comparisons = [(Path(p).stem, read_layered(p)) for p in args.comparer]
    for top, p, s in layers:
        log(f"toit {top:5.1f} km   Vp {p:5.2f}   Vs {s:5.2f}   Vp/Vs {p / s:4.2f}", 1)
    figure = make_figure(out_dir / f"{args.nom}.png", args.nom, sel, prof, layers, comparisons,
                         args.prof_max)
    log(f"→ {out_txt}")
    log(f"→ {out_dir / (args.nom + '_mediane.csv')}")
    if figure:
        log(f"→ {out_dir / (args.nom + '.png')}")
    log("Étape suivante : creer_profil.py … --modele " + str(out_txt))


if __name__ == "__main__":
    main()
