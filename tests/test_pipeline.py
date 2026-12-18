import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nll_pipeline import largest_rect_histogram, step2_largest_rectangle


def test_largest_rect_histogram_simple():
    # Histogramme plat de hauteur 3 sur 4 colonnes → aire max = 12
    area, left, right = largest_rect_histogram([3, 3, 3, 3])
    assert area == 12
    assert (left, right) == (0, 3)


def test_largest_rect_histogram_with_dip():
    # Un creux au milieu limite le plus grand rectangle plein-hauteur
    # aux colonnes autour du creux ; ici la meilleure aire vient des 2
    # premières colonnes de hauteur 4 (aire 8) plutôt que du bloc entier.
    area, left, right = largest_rect_histogram([4, 4, 1, 4, 4])
    assert area == 8
    assert (left, right) == (0, 1)


def test_step2_largest_rectangle_extracts_full_subgrid(tmp_path):
    """
    Grille 3x3 en x/y avec un point manquant en (1,1) : le plus grand
    rectangle complet doit être une bande de 3x1 ou 1x3 (aire 3),
    jamais la grille entière (qui contient un trou).
    """
    step_km = 1.0
    rows = []
    for x in (0.0, 1.0, 2.0):
        for y in (0.0, 1.0, 2.0):
            if (x, y) == (1.0, 1.0):
                continue  # point manquant
            rows.append([x, y, 0.0, 5.0, 3.0])

    in_path = tmp_path / "modele_projete.txt"
    out_path = tmp_path / "modele_rectangle.txt"
    np.savetxt(in_path, np.array(rows), header="x_km y_km z_km Vp Vs", fmt="%.4f")

    step2_largest_rectangle(in_path, out_path, step_km)
    result = np.loadtxt(out_path, comments="#")

    # Le point manquant ne doit jamais apparaître, et le rectangle extrait
    # doit être complet (pas de trou) et non-trivial (plus d'un point).
    assert len(result) >= 3
    extracted_xy = {(round(r[0], 4), round(r[1], 4)) for r in result}
    assert (1.0, 1.0) not in extracted_xy


def test_topo_header_matches_nll_reader():
    """
    NLL (velmod.c, read_grd) lit l'en-tête par position : ligne 4 doit dire
    "Normal" (enregistrement aux nœuds) et ligne 9 donner scale_factor, sinon
    les altitudes sont multipliées par un facteur non initialisé.
    """
    from nll_pipeline import topo_header

    lines = topo_header(6.11, 7.39, 44.06, 44.96, 0.001, 1281, 901, 269.0, 3943.0).splitlines()
    assert len(lines) == 9
    assert lines[3].split()[1] == "Normal"
    assert lines[5].split()[-1] == "1281" and "x_inc: 0.001000" in lines[5]
    assert lines[6].split()[-1] == "901"
    assert lines[8] == "topo.grd: scale_factor: 1 add_offset: 0"


def test_seiscomp_xml_to_obs(tmp_path):
    """Une arrivée utilisée → une ligne NLLOC_OBS ; l'arrivée non utilisée est ignorée."""
    from seiscomp_xml_to_obs import obs_line, parse_events_xml

    xml = tmp_path / "ev.xml"
    xml.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<seiscomp xmlns="http://geofon.gfz-potsdam.de/ns/seiscomp3-schema/0.13"><EventParameters>'
        '<pick publicID="p1"><time><value>2023-05-14T06:25:18.5603Z</value></time>'
        '<waveformID networkCode="FR" stationCode="CREF"/><phaseHint>Pg</phaseHint></pick>'
        '<pick publicID="p2"><time><value>2023-05-14T06:25:23.7164Z</value>'
        '<lowerUncertainty>0.1</lowerUncertainty><upperUncertainty>0.3</upperUncertainty></time>'
        '<waveformID networkCode="FR" stationCode="JAUF"/><phaseHint>Sg</phaseHint></pick>'
        '<pick publicID="p3"><time><value>2023-05-14T06:25:30.0Z</value></time>'
        '<waveformID networkCode="FR" stationCode="SURF"/></pick>'
        '<origin publicID="o1"><time><value>2023-05-14T06:25:16.7Z</value></time><methodID>LOCSAT</methodID>'
        '<arrival><pickID>p1</pickID><phase>Pg</phase><timeUsed>true</timeUsed></arrival>'
        '<arrival><pickID>p2</pickID><phase>Sg</phase><timeUsed>true</timeUsed></arrival>'
        '<arrival><pickID>p3</pickID><phase>Pg</phase><timeUsed>false</timeUsed></arrival>'
        '</origin></EventParameters></seiscomp>'
    )
    [event] = parse_events_xml(xml)
    assert event["event_id"] is None
    assert event["method"] == "LOCSAT"
    phases = event["phases"]
    assert [p["station"] for p in phases] == ["CREF", "JAUF"]
    assert phases[0]["error_s"] is None
    assert phases[1]["error_s"] == pytest.approx(0.2)

    line = obs_line(phases[0], 0.1).split()
    assert line[0] == "CREF" and line[4] == "Pg"
    assert line[6:9] == ["20230514", "0625", "18.5603"]
    assert line[9:11] == ["GAU", "0.100"]


def test_parse_events_xml_journee(tmp_path):
    """XML d'une journée : un événement par <event>, avec son origine préférée."""
    from seiscomp_xml_to_obs import parse_events_xml, write_obs

    xml = tmp_path / "2024-11-01.xml"
    xml.write_text(
        '<seiscomp xmlns="http://geofon.gfz-potsdam.de/ns/seiscomp3-schema/0.13"><EventParameters>'
        '<pick publicID="p1"><time><value>2024-11-01T23:55:56.38Z</value></time>'
        '<waveformID networkCode="FR" stationCode="SURF"/></pick>'
        '<pick publicID="p2"><time><value>2024-11-01T22:39:53.1Z</value></time>'
        '<waveformID networkCode="FR" stationCode="JAUF"/></pick>'
        '<origin publicID="o1"><time><value>2024-11-01T23:55:55.36Z</value></time>'
        '<latitude><value>44.49</value><uncertainty>0.5</uncertainty></latitude>'
        '<longitude><value>6.88</value><uncertainty>0.4</uncertainty></longitude>'
        '<depth><value>1.57</value></depth><methodID>LOCSAT</methodID>'
        '<quality><standardError>0.12</standardError></quality>'
        '<arrival><pickID>p1</pickID><phase>P</phase><timeUsed>true</timeUsed></arrival></origin>'
        '<origin publicID="o2"><time><value>2024-11-01T22:39:51.9Z</value></time><methodID>LOCSAT</methodID>'
        '<arrival><pickID>p2</pickID><phase>S</phase><timeUsed>true</timeUsed></arrival></origin>'
        '<event publicID="ev1"><preferredOriginID>o1</preferredOriginID><type>earthquake</type></event>'
        '<event publicID="ev2"><preferredOriginID>o2</preferredOriginID><type>earthquake</type></event>'
        '</EventParameters></seiscomp>'
    )
    events = parse_events_xml(xml)
    assert [e["event_id"] for e in events] == ["ev1", "ev2"]
    assert events[0]["origin_id"] == "o1" and events[0]["latitude"] == pytest.approx(44.49)
    assert events[0]["lat_unc_km"] == pytest.approx(0.5) and events[0]["rms"] == pytest.approx(0.12)
    assert [p["station"] for p in events[1]["phases"]] == ["JAUF"]

    obs, csv_path = tmp_path / "p.obs", tmp_path / "p.csv"
    n_ev, n_ph, n_default = write_obs(events, obs, csv_path, {"P": 0.02, "S": 0.02})
    assert (n_ev, n_ph, n_default) == (2, 2, 2)
    text = obs.read_text()
    assert "PUBLIC_ID ev1" in text and "PUBLIC_ID ev2" in text
    assert " 0.020 " in text


def test_read_profile_conf(tmp_path):
    """Commentaires et lignes gérées par nll_run.py retirés, ${NLLROOT} remplacé."""
    from nll_run import control_file, keyword_values, read_profile_conf

    conf = tmp_path / "NLL.p.conf"
    conf.write_text(
        "CONTROL 9 159753\n"
        "# commentaire\n"
        "LOCSEARCH OCT 30 30 9 0.001 50000 5000 0 1    # depuis v2\n"
        "LOCFILES a b c d\n"
        "LOCTOPO_SURFACE ${NLLROOT}/p/topo.asc\n"
    )
    lines = read_profile_conf(conf, "/profils")
    assert lines == ["LOCSEARCH OCT 30 30 9 0.001 50000 5000 0 1",
                     "LOCTOPO_SURFACE /profils/p/topo.asc"]
    assert keyword_values(lines, "LOCSEARCH")[:4] == ["OCT", "30", "30", "9"]
    text = control_file(lines, "obs.obs", "time/layer", "loc/loc")
    assert text.startswith("CONTROL 1 ")
    assert "LOCFILES obs.obs NLLOC_OBS time/layer loc/loc" in text


def test_read_grid_control_and_model_bounds(tmp_path):
    """Lignes Grid2Time lues dans nll_<profil>.in ; emprise du modèle 3D."""
    from nll_run import inside_model_grid, read_grid_control, time_grid_root

    profile = tmp_path / "profils" / "p3d"
    (profile / "model").mkdir(parents=True)
    (profile / "nll_p3d.in").write_text(
        "CONTROL 1 159753\n"
        "TRANS AZIMUTHAL_EQUIDIST WGS-84 44.505000 6.745000 0\n"
        "GTFILES ${NLLROOT}/p3d/model/layer ${NLLROOT}/p3d/time/layer P   # commentaire\n"
        "GTMODE GRID3D ANGLES_YES\n"
    )
    gc = read_grid_control(profile, tmp_path / "profils")
    assert gc["model_root"] == str(tmp_path / "profils" / "p3d" / "model" / "layer")
    assert gc["gtmode"] == "GRID3D ANGLES_YES" and gc["gt_plfd"] == "1.0e-4 1"
    assert time_grid_root(profile, gc) == tmp_path / "profils" / "p3d" / "time" / "layer"

    # Modèle de 20 x 20 km centré sur l'origine de TRANS
    (profile / "model" / "layer.P.mod.hdr").write_text(
        "41 41 10  -10.0 -10.0 -5.0  0.5 0.5 0.5  SLOW_LEN\n")
    assert inside_model_grid(gc["model_root"], gc["trans"], 44.505, 6.745)
    assert not inside_model_grid(gc["model_root"], gc["trans"], 45.5585, 2.9121)


def test_build_nll_model_on_grid_reproduces_linear_model(tmp_path):
    """
    Modèle source régulier en (lon, lat, prof) et linéaire : l'interpolation
    dans la grille d'origine doit le restituer exactement aux nœuds NLL
    (ramenés en lon/lat par la projection AE inverse).
    """
    from nll_common import AzimuthalEquidistant
    from nll_pipeline import build_nll_model_on_grid

    lon0, lat0 = 6.745, 44.505
    lons = np.round(np.arange(6.5, 7.0001, 0.05), 4)
    lats = np.round(np.arange(44.3, 44.7001, 0.05), 4)
    deps = np.arange(-1.0, 4.0001, 1.0)
    vp = lambda lo, la, z: 5000 + 100 * (lo - 6.5) + 200 * (la - 44.3) + 50 * z
    rows = ["Longitude,Latitude,Depth,Vitesse onde P,Vitesse onde S"]
    for lo in lons:
        for la in lats:
            for z in deps:
                rows.append(f"{lo},{la},{z},{vp(lo, la, z)},{vp(lo, la, z) / 1.73}")
    csv = tmp_path / "tuile_elevated.csv"
    csv.write_text("\n".join(rows) + "\n")

    assert build_nll_model_on_grid(csv, tmp_path, lon0, lat0, 0.5, True)
    head = (tmp_path / "layer.P.mod.hdr").read_text().split()
    nx, ny, nz = int(head[0]), int(head[1]), int(head[2])
    x0, y0, z0 = float(head[3]), float(head[4]), float(head[5])
    assert x0 % 0.5 == 0 and y0 % 0.5 == 0 and z0 == -1.0   # nœuds aux multiples exacts du pas
    v = 0.5 / np.fromfile(tmp_path / "layer.P.mod.buf", dtype=np.float32).reshape(nx, ny, nz)
    i, j, k = nx // 2, ny // 3, 2
    lon, lat = AzimuthalEquidistant(lon0, lat0).inverse(x0 + 0.5 * i, y0 + 0.5 * j)
    assert v[i, j, k] == pytest.approx(vp(lon, lat, z0 + 0.5 * k) / 1000, rel=1e-5)


def test_azimuthal_equidistant_inverse_roundtrip():
    from nll_common import AzimuthalEquidistant

    ae = AzimuthalEquidistant(6.745, 44.505)
    lon = np.array([5.5, 6.745, 8.0]); lat = np.array([43.7, 44.505, 45.4])
    back_lon, back_lat = ae.inverse(*ae.forward(lon, lat))
    assert back_lon == pytest.approx(lon, abs=1e-9)
    assert back_lat == pytest.approx(lat, abs=1e-9)


def test_fix_vpvs(tmp_path):
    """Seuls les nœuds hors bornes changent ; Vp n'est jamais modifié."""
    from nll_pipeline import fix_vpvs

    vp = np.array([5.0, 5.0, 5.0, 5.0], dtype=np.float32)
    vs = np.array([2.9, 6.0, 3.6, 2.0], dtype=np.float32)   # Vp/Vs 1,72 · 0,83 · 1,39 · 2,5
    (0.5 / vp).astype(np.float32).tofile(tmp_path / "layer.P.mod.buf")
    (0.5 / vs).astype(np.float32).tofile(tmp_path / "layer.S.mod.buf")
    n, total = fix_vpvs(tmp_path, 1.5, 2.0, 1.73)
    assert (n, total) == (3, 4)
    new_vs = 0.5 / np.fromfile(tmp_path / "layer.S.mod.buf", dtype=np.float32)
    assert new_vs == pytest.approx([2.9, 5 / 1.73, 5 / 1.73, 5 / 1.73], rel=1e-5)
    assert 0.5 / np.fromfile(tmp_path / "layer.P.mod.buf", dtype=np.float32) == pytest.approx(vp)


def test_parse_phase_line():
    """Ligne réelle du bloc PHASE d'un .hyp NLLoc 7."""
    from nll_run import parse_phase_line

    line = ("JAUF   ?    ?    ? S      ? 20240601 0338   10.7272 GAU  5.00e-02 -1.00e+00 "
            "-1.00e+00 -1.00e+00 >    4.3940   -0.1787    0.8278   -0.0954   -9.0169   "
            "-1.6410   12.2572 200.54 200.5 112.5  9     0.0000")
    ph = parse_phase_line("ev1", line)
    assert (ph["station"], ph["phase"], ph["event_id"]) == ("JAUF", "S", "ev1")
    assert ph["time"] == "2024-06-01T03:38:10.727200"
    assert ph["error_s"] == pytest.approx(0.05)
    assert (ph["tt_pred_s"], ph["residual_s"], ph["weight"]) == (4.394, -0.1787, 0.8278)
    assert (ph["dist_km"], ph["azimuth"], ph["ray_dip"]) == (12.2572, 200.54, 112.5)

    # Phase arrivée juste après minuit : NLLoc écrit 2400 la veille
    line = ("SGSF   ?    ?    ? S      ? 20261021 2400    1.6900 GAU  2.00e-02 -1.00e+00 "
            "-1.00e+00 -1.00e+00 >   17.8128   -0.0378    1.5689   -3.2579  -59.8303   "
            "-0.9700   59.2993 183.55 183.5  99.3  9     0.0000")
    assert parse_phase_line("ev2", line)["time"] == "2026-10-22T00:00:01.690000"


def test_drop_stations(tmp_path):
    from nll_run import drop_stations, stations_used

    line = "{} ?    ?    ? {}      ? 20241101 2355  56.3800 GAU  0.020      -1.00e+00 -1.00e+00 -1.00e+00"
    obs = tmp_path / "p.obs"
    obs.write_text("#event ev1 3 picks\nPUBLIC_ID ev1\n" + "\n".join(
        [line.format("SURF", "P"), line.format("LOIN", "P"), line.format("LOIN", "S")]) + "\n\n")
    out, n = drop_stations(obs, ["LOIN"], tmp_path / "f.obs")
    assert n == 2
    assert stations_used(out) == {"P": {"SURF"}, "S": set()}
    assert "PUBLIC_ID ev1" in out.read_text()


def test_split_obs_and_missing_grids(tmp_path):
    from nll_run import split_obs, stations_without_grid

    obs = tmp_path / "p.obs"
    line = "{} ?    ?    ? {}      ? 20241101 2355  56.3800 GAU  0.020      -1.00e+00 -1.00e+00 -1.00e+00"
    blocks = [f"#event ev{i} 2 picks\nPUBLIC_ID ev{i}\n" + line.format("SURF", "P") + "\n"
              + line.format("ABSE", "S") for i in range(5)]
    obs.write_text("\n\n".join(blocks) + "\n\n")
    paths, n = split_obs(obs, 2, tmp_path / "parts")
    assert n == 5 and len(paths) == 2
    assert sum(p.read_text().count("PUBLIC_ID") for p in paths) == 5

    (tmp_path / "time").mkdir()
    (tmp_path / "time" / "layer.P.SURF.time.hdr").write_text("")
    missing = stations_without_grid(obs, tmp_path / "time" / "layer")
    assert missing == {"P": [], "S": ["ABSE"]}
    # Grilles à calculer avec --grilles : P et S pour toute station pointée
    to_make = stations_without_grid(obs, tmp_path / "time" / "layer", both_phases=True)
    assert to_make == {"P": ["ABSE"], "S": ["ABSE", "SURF"]}


def test_read_hyp(tmp_path):
    from nll_common import read_hyp

    hyp = tmp_path / "run.hyp"
    hyp.write_text(
        'NLLOC "loc.a" "LOCATED" "Location completed."\n'
        "PUBLIC_ID ev1\n"
        "GEOGRAPHIC  OT 2023 05 14  06 25 16.700850  Lat 44.618439 Long 6.677626 Depth -2.581676\n"
        "QUALITY  Pmax 1.6e+10 MFmin 10.3 MFmax 12.5 RMS 0.00237999 Nphs 5 Gap 199.6 Dist 8.8\n"
        "STATISTICS  ExpectX 1 Y 2 Z 3  CovXX 4 XY 0 XZ 0 YY 1 YZ 0 ZZ 9 EllAz1 0\n"
        "END_NLLOC\n\n"
        'NLLOC "loc.b" "REJECTED" "too few phases"\n'
        "GEOGRAPHIC  OT 2023 05 15  19 03 38.29  Lat 44.5 Long 6.8 Depth 2.2\n"
        "END_NLLOC\n"
    )
    events = read_hyp(hyp)
    assert [(e["event_id"], e["status"]) for e in events] == [("ev1", "LOCATED"), (None, "REJECTED")]
    assert events[0]["time"].isoformat() == "2023-05-14T06:25:16.700850"
    assert events[0]["depth"] == pytest.approx(-2.581676)
    assert events[0]["rms"] == pytest.approx(0.00237999)
    assert events[0]["n_phases"] == 5 and events[0]["gap"] == pytest.approx(199.6)
    assert events[0]["erh"] == pytest.approx(2.0) and events[0]["erz"] == pytest.approx(3.0)
    assert "erh" not in events[1]


def test_write_locations(tmp_path):
    import csv

    from nll_run import write_locations

    hyp = tmp_path / "run.hyp"
    hyp.write_text(
        'NLLOC "loc.a" "LOCATED" "Location completed."\n'
        "PUBLIC_ID ev1\n"
        "GEOGRAPHIC  OT 2023 05 14  06 25 16.700850  Lat 44.618439 Long 6.677626 Depth -2.581676\n"
        "QUALITY  Pmax 1.6e+10 MFmin 10.3 MFmax 12.5 RMS 0.00237999 Nphs 5 Gap 199.6 Dist 8.8\n"
        "STATISTICS  ExpectX 1 Y 2 Z 3  CovXX 4 XY 0 XZ 0 YY 1 YZ 0 ZZ 9 EllAz1 0\n"
        "END_NLLOC\n\n"
        'NLLOC "loc.b" "REJECTED" "too few phases"\n'
        "GEOGRAPHIC  OT 2023 05 15  19 03 38.29  Lat 44.5 Long 6.8 Depth 2.2\n"
        "END_NLLOC\n"
    )
    out = tmp_path / "localisations.csv"
    assert write_locations(hyp, out) == 1
    rows = list(csv.DictReader(out.open()))
    assert rows == [{"evid": "ev1", "time": "2023-05-14T06:25:16.700850",
                     "latitude": "44.618439", "longitude": "6.677626", "depth_km": "-2.5817",
                     "erh_km": "2.0", "erz_km": "3.0", "rms_s": "0.00238",
                     "n_phases": "5", "gap_deg": "199.6"}]


def test_scrtdd_build_tables():
    from datetime import date, datetime

    from scrtdd_inputs import build_tables, select_events

    hyp = [
        {"event_id": "ev2", "status": "LOCATED", "time": datetime(2024, 12, 2, 1, 0, 0),
         "latitude": 44.5, "longitude": 6.8, "depth": 3.0},
        {"event_id": "ev1", "status": "LOCATED", "time": datetime(2024, 12, 1, 0, 45, 59, 153000),
         "latitude": 44.50265, "longitude": 6.84224, "depth": -0.5},
        {"event_id": None, "status": "LOCATED", "time": datetime(2024, 12, 1, 3, 0, 0),
         "latitude": 44.5, "longitude": 6.8, "depth": 3.0},
        {"event_id": "ev3", "status": "REJECTED", "time": datetime(2024, 12, 1, 4, 0, 0),
         "latitude": 44.5, "longitude": 6.8, "depth": 3.0},
        {"event_id": "ev4", "status": "LOCATED", "time": datetime(2025, 1, 1, 0, 0, 0),
         "latitude": 44.5, "longitude": 6.8, "depth": 3.0},
    ]
    events = select_events(hyp, date(2024, 12, 1), date(2024, 12, 31))
    assert [e["event_id"] for e in events] == ["ev1", "ev2"]

    def phase(sta, ph, lo=None, up=None):
        return {"station": sta, "phase": ph, "time": datetime(2024, 12, 1, 0, 46, 1, 500000),
                "network": "FR", "location": "00", "channel": "HHZ", "lower_s": lo, "upper_s": up}

    xml = {"ev1": {"origin_id": "o1", "magnitude": 0.42,
                   "phases": [phase("SURF", "Pg", 0.1, 0.1), phase("BHB", "Sg")]},
           "ev2": {"origin_id": "o2", "magnitude": None, "phases": [phase("BHB", "P")]}}
    ev_rows, ph_rows, el_rows, stations = build_tables(events, xml, excluded={"BHB"})
    # ev2 n'a plus de phase une fois BHB exclue : ignoré, les id restent contigus
    assert [r["id"] for r in ev_rows] == [1]
    assert ev_rows[0]["isotime"] == "2024-12-01T00:45:59.153000Z"
    assert ev_rows[0]["depth"] == "-0.5000" and ev_rows[0]["magnitude"] == "0.42"
    assert el_rows == [{"origin": "o1", "event": "ev1"}]
    assert [(r["eventId"], r["stationCode"], r["type"], r["lowerUncertainty"]) for r in ph_rows] \
        == [(1, "SURF", "Pg", "0.1")]
    assert stations == {("FR", "SURF", "00")}


def test_scrtdd_filtres_rms_et_phases():
    from datetime import date, datetime

    from scrtdd_inputs import build_tables, select_events

    def ev(eid, rms):
        return {"event_id": eid, "status": "LOCATED", "time": datetime(2024, 12, 1),
                "latitude": 44.5, "longitude": 6.8, "depth": 3.0, "rms": rms}

    events = select_events([ev("a", 0.1), ev("b", 0.8), ev("c", None)], date(2024, 12, 1),
                           date(2024, 12, 1), rms_max=0.5)
    assert [e["event_id"] for e in events] == ["a"]
    assert len(select_events([ev("a", 0.1), ev("b", 0.8)])) == 2

    def phase(sta):
        return {"station": sta, "phase": "P", "time": datetime(2024, 12, 1, 0, 0, 5),
                "network": "FR", "location": "", "channel": "HHZ", "lower_s": None, "upper_s": None}

    xml = {"a": {"origin_id": "o", "magnitude": None, "phases": [phase("S1"), phase("S2")]}}
    assert build_tables(events, xml, set(), min_phases=3)[0] == []
    assert len(build_tables(events, xml, set(), min_phases=2)[0]) == 1


def test_scrtdd_modele_et_profil():
    from scrtdd_inputs import MODELS_DIR, apply_overrides, cfg_value, load_model, profile_cfg

    # Les modèles du dépôt se chargent par leur nom et ont les deux sections
    assert {p.stem for p in MODELS_DIR.glob("*.yaml")} >= {"essaim", "region"}
    _, model = load_model("essaim")
    assert model["entrees"]["phases_min"] == 8 and model["profil"]["crossCorrelation.enable"] is True

    changes = apply_overrides(model, ["solver.dampingFactor=0.05", "entrees.rms_max=null",
                                      "crossCorrelation.enable=false",
                                      "solver.downWeightingByResidual=[8, 4]"])
    assert model["profil"]["solver.dampingFactor"] == 0.05 and model["entrees"]["rms_max"] is None
    assert changes[0] == "solver.dampingFactor = 0.01 → 0.05"
    # Une faute de frappe est refusée, avec la clé probable
    with pytest.raises(SystemExit, match="solver.dampingFactor"):
        apply_overrides(model, ["solver.dampingFacteur=0.1"])
    with pytest.raises(SystemExit, match="clé=valeur"):
        apply_overrides(model, ["solver.dampingFactor"])

    assert cfg_value(True) == "true" and cfg_value([10, 5]) == "10, 5"
    # Le filtre contient des virgules : entre guillemets, sinon lu comme une liste
    assert cfg_value("ITAPER(1)>>BW_HLP(2,1,20)") == '"ITAPER(1)>>BW_HLP(2,1,20)"'
    cfg = profile_cfg("ubaye_dec24", model["profil"], "05_ubaye_1D_topo", (44.04, 6.11, 44.95, 7.39),
                      ["en-tête"])
    lines = cfg.splitlines()
    assert lines[0] == "# en-tête"
    assert "profile.ubaye_dec24.tableType = NLLGrid" in lines
    assert "profile.ubaye_dec24.tableModel = 05_ubaye_1D_topo" in lines
    assert "profile.ubaye_dec24.region = 44.04, 6.11, 44.95, 7.39" in lines
    assert "profile.ubaye_dec24.crossCorrelation.enable = false" in lines
    assert "profile.ubaye_dec24.solver.downWeightingByResidual = 8, 4" in lines
    # Un modèle peut remplacer la table de temps (ex. LOCSAT) : une seule ligne tableType
    cfg = profile_cfg("e", {"tableType": "LOCSAT", "tableModel": "iasp91"}, "p", (0, 0, 1, 1), [])
    assert cfg.count("tableType") == 1 and "profile.e.tableType = LOCSAT" in cfg


def test_scrtdd_lancer():
    from datetime import date

    from scrtdd_inputs import lancer_text

    counts = {"evenements": 120, "phases": 2400, "stations": 30, "fenetres": 2000}
    text = lancer_text("ubaye_dec24", "r1", date(2024, 12, 1), date(2025, 2, 28), "essaim",
                       ["solver.dampingFactor = 0.01 → 0.05"], counts, "u@ist-oar",
                       "/home/u/scrtdd/r1/ubaye_dec24", "/local/r1/scrtdd/ubaye_dec24",
                       "/home/u/sds/r1", "05_ubaye_1D_topo", 33, True)
    assert "--profile ubaye_dec24" in text and "-I sdsarchive:///home/u/sds/r1" in text
    # Formes d'onde lues sur le serveur par défaut, l'archive dédiée en secours (après)
    assert text.index('-I "fdsnws://ist-scprod-sig.u-ga.fr:8081"') < text.index("telecharger_formes_onde")
    assert 'BASE=$(' in text and text.index("BASE=$(") < text.index("seiscomp exec scrtdd")
    assert 'grep -c "^profile.ubaye_dec24\\." ~/.seiscomp/scrtdd.cfg' in text
    assert "rsync -avz --exclude mseed/ u@ist-oar:/home/u/scrtdd/r1/ubaye_dec24/ " in text
    # Commandes à copier : pas de commentaire # (zsh) ni de repère <…>
    commands = [l for l in text.splitlines() if l and not l.startswith(" ") and "=" not in l[:3]]
    assert not any("#" in l or "<" in l for l in commands if l.startswith(("ssh", "rsync", "grep", "cat", "seiscomp", "python3", "cd")))
    sans_cc = lancer_text("e", "r1", date(2024, 12, 1), date(2025, 2, 28), "essaim", [], counts,
                          "u@h", "/r", "/l", "/a", "p", 3, False)
    assert "sdsarchive" not in sans_cc and "telecharger_formes_onde" not in sans_cc
    autre = lancer_text("e", "r1", date(2024, 12, 1), date(2025, 2, 28), "essaim", [], counts,
                        "u@h", "/r", "/l", "/a", "p", 3, True, "fdsnws://autre:8081")
    assert '-I "fdsnws://autre:8081"' in autre and "ist-scprod" not in autre


def test_scrtdd_reference_positions(tmp_path):
    from datetime import datetime

    from scrtdd_inputs import reference_positions

    csv_path = tmp_path / "evenements.csv"
    csv_path.write_text(
        "event_id,origin_id,origin_time,method,latitude,longitude,depth\n"
        "ev1,o1,2026-10-22T05:28:01.5Z,LOCSAT,45.5858,3.6704,13.6\n"
        "ev2,o2,,LOCSAT,,,\n"
    )
    events = [
        {"event_id": "ev1", "status": "LOCATED", "time": datetime(2026, 10, 22, 5, 28, 1),
         "latitude": 45.59, "longitude": 3.66, "depth": 11.0},
        {"event_id": "ev2", "status": "LOCATED", "time": datetime(2026, 10, 22, 6, 0, 0),
         "latitude": 45.59, "longitude": 3.66, "depth": 11.0},
    ]
    out = reference_positions(events, csv_path)
    # ev2 n'a pas d'origine de référence complète : ignoré
    assert [e["event_id"] for e in out] == ["ev1"]
    assert (out[0]["latitude"], out[0]["longitude"], out[0]["depth"]) == (45.5858, 3.6704, 13.6)
    assert out[0]["time"].replace(tzinfo=None) == datetime(2026, 10, 22, 5, 28, 1, 500000)


def test_waveform_windows_and_requests(tmp_path):
    from scrtdd_inputs import POST_CHUNK, waveform_windows, write_waveform_requests

    def ph(ev, sta, loc, cha, t):
        return {"eventId": ev, "networkCode": "CH", "stationCode": sta,
                "locationCode": loc, "channelCode": cha, "isotime": t}

    rows = [ph(1, "BRANT", "", "HHZ", "2018-01-02T05:21:59.900000Z"),   # P
            ph(1, "BRANT", "", "HHN", "2018-01-02T05:22:05.200000Z"),   # S, autre composante
            ph(1, "CHMF", "00", "HHZ", "2018-01-02T05:22:01.000000Z"),
            ph(2, "BRANT", "", "HHZ", "2018-01-03T00:00:10.000000Z")]
    windows = waveform_windows(rows, before_s=20, after_s=40)
    # Une fenêtre par événement et par station, du premier pointé - 20 s au dernier + 40 s,
    # location vide → --, les 3 composantes
    assert windows == ["CH BRANT -- HH? 2018-01-02T05:21:39 2018-01-02T05:22:45",
                       "CH CHMF 00 HH? 2018-01-02T05:21:41 2018-01-02T05:22:41",
                       "CH BRANT -- HH? 2018-01-02T23:59:50 2018-01-03T00:00:50"]

    n = write_waveform_requests(tmp_path, windows * POST_CHUNK)
    assert n == 3
    assert len((tmp_path / "formes_onde_01.post").read_text().splitlines()) == POST_CHUNK
    assert (tmp_path / "telecharger_formes_onde.py").exists()


def test_telecharger_routing_and_scart_list():
    from telecharger_formes_onde import parse_routing, scart_list

    reponse = ("https://eida.ethz.ch/fdsnws/dataselect/1/query\n"
               "CH BRANT -- HH? 2023-06-01T00:00:00 2023-06-01T00:01:00\n\n"
               "https://seisdata.epos-france.fr/fdsnws/dataselect/1/query\n"
               "FR RONF 00 HH? 2023-06-01T00:00:00 2023-06-01T00:01:00\n")
    routes = parse_routing(reponse)
    assert list(routes) == ["https://eida.ethz.ch/fdsnws/dataselect/1/query",
                            "https://seisdata.epos-france.fr/fdsnws/dataselect/1/query"]
    assert routes["https://eida.ethz.ch/fdsnws/dataselect/1/query"][0].startswith("CH BRANT")
    # Liste scart : « début;fin;NET.STA.LOC.CHA », location -- → vide
    assert scart_list(["5C AVEN 00 HH? 2023-06-01T00:00:00 2023-06-01T00:01:00",
                       "CH BRANT -- HH? 2023-06-01T00:00:00 2023-06-01T00:01:00"]) == [
        "2023-06-01 00:00:00;2023-06-01 00:01:00;5C.AVEN.00.HH?",
        "2023-06-01 00:00:00;2023-06-01 00:01:00;CH.BRANT..HH?"]


def test_telecharger_fetch_splits_refused_requests(monkeypatch):
    import telecharger_formes_onde as t

    calls = []

    def fake_post(url, body):
        # Faux centre : refuse plus de 2 fenêtres par requête (comme RESIF au-delà de 200)
        lines = body.split()
        n = len(lines) // 6
        calls.append(n)
        return (400, b"too many source identifiers") if n > 2 else (200, b"x" * n)

    monkeypatch.setattr(t, "post", fake_post)
    windows = [f"FR RONF 00 HH? 2023-06-01T00:0{i}:00 2023-06-01T00:0{i}:30" for i in range(5)]
    data, errors = t.fetch("https://centre", windows)
    assert data == b"x" * 5 and errors == []
    assert max(calls) == 5 and calls.count(5) == 1


def test_creer_profil_lit_les_modeles(tmp_path):
    from creer_profil import read_model

    nd = tmp_path / "m.nd"
    nd.write_text("0.0 5.5 3.2 2.6\n2.0 5.5 3.2 2.6\n2.0 6.0 3.5 2.7\n10.0 6.4 3.7 2.8\n"
                  "mantle\n10.0 8.0 4.6 3.3\n")
    layers = read_model(nd)
    # Couche constante prolongée jusqu'au toit des grilles, gradient entre 2 et 10 km
    assert [l["top"] for l in layers] == [-5.0, 2.0, 10.0]
    assert layers[1]["vp_grad"] == pytest.approx(0.05)
    assert (layers[2]["vp"], layers[2]["vs"]) == (8.0, 4.6)

    couches = tmp_path / "m.txt"
    couches.write_text("# toit Vp Vs\n3 6.0 3.5\n0 5.3 3.1\n")
    layers = read_model(couches)
    assert [(l["top"], l["vp"]) for l in layers] == [(-5.0, 5.3), (3.0, 6.0)]

    faux = tmp_path / "faux.txt"
    faux.write_text("0 5300 3100\n")  # m/s au lieu de km/s
    with pytest.raises(SystemExit):
        read_model(faux)


def test_creer_profil_geometrie_jura():
    from creer_profil import geometry, profile_files, read_model

    # Doit redonner le profil 1_jura_1D_topo fait à la main (30 oct. 2026)
    g = geometry((46.95, 47.55, 5.45, 7.55), prof_max=50, pas=1, marge_km=10,
                 cellule_km=4, distance_max_km=400)
    assert (g["lat0"], g["lon0"]) == (47.25, 6.5)
    assert g["locgrid"] == (181, 91, 56, -90, -45, -5.0)
    assert g["oct"] == (45, 23, 14, 75000)
    assert g["vggrid"] == (2, 401, 66, 1)

    layers = [{"top": -5.0, "vp": 5.5, "vp_grad": 0.0, "vs": 3.2, "vs_grad": 0.0,
               "rho": 2.6, "rho_grad": 0.0}]
    files = profile_files("p", g, layers, "m.nd", 1, topo=True)
    conf = files["NLL.p.conf"]
    assert "LOCSEARCH OCT 45 23 14 0.001 75000 5000 0 1" in conf
    assert "LOCTOPO_SURFACE ${NLLROOT}/p/topo.asc 0" in conf
    assert "GTFILES ${NLLROOT}/p/model/layer ${NLLROOT}/p/time/layer P" in files["nll_p.in"]
    assert "VGGRID 2 401 66 0.0 0.0 -5.0 1 1 1 SLOW_LEN" in files["vel2grid_S.in"]
    assert "LOCTOPO_SURFACE" not in profile_files("p", g, layers, "m.nd", 1, topo=False)["NLL.p.conf"]


def test_creer_profil_3d_geometrie_montblanc():
    from creer_profil import check_model_covers, geometry, profile_files, tile_box

    # Zone du Mont-Blanc, centre imposé : redonne LOCGRID / OCT de 05_montblanc_3D_topo
    zone = (45.72, 45.95, 6.70, 7.03)
    g = geometry(zone, prof_max=30, pas=0.5, marge_km=37, cellule_km=3.34, center=(45.835, 6.865))
    assert g["locgrid"] == (101, 101, 36, -50, -50, -5.0)
    assert g["oct"] == (30, 30, 11, 50000)

    # Tuile symétrique autour du centre, arrondie vers l'extérieur à 0,01°
    lat_min, lat_max, lon_min, lon_max = tile_box(zone, 45.835, 6.865, 80)
    assert lat_min < 45.72 - 0.7 and lat_max > 45.95 + 0.7
    assert abs((lon_min + lon_max) / 2 - 6.865) < 0.01

    # Modèle de la tuile Mont-Blanc (en-tête réel) : la grille de recherche y tient…
    hdr = (384, 390, 131, -94.5, -98.5, -5.0, 0.5, 0.5, 0.5)
    assert check_model_covers(hdr, g, 30) is None
    # … mais pas une recherche jusqu'à 70 km (modèle jusqu'à 60 km)
    assert "dépasse le modèle" in check_model_covers(hdr, g, 70)

    files = profile_files("p3", g, None, "wet_new.asc", 0.5, topo=True, mode="3D")
    assert set(files) == {"nll_p3.in", "NLL.p3.conf"}
    assert "GTMODE GRID3D ANGLES_YES" in files["nll_p3.in"]
    assert "LOCSEARCH OCT 30 30 11 0.001 50000 5000 0 1" in files["NLL.p3.conf"]


def test_creer_profil_3d_tuile_et_bords_du_modele():
    from creer_profil import (box_covers, clip_tile, geometry, grid_footprint, grid_outside_model,
                              min_tile_margin, tile_box, tile_margins_km)
    extent = (42.5, 47.5, 4.5, 10.5)          # emprise de wet_new.asc
    # Ubaye : la grille tient dans le modèle ; --marge-tuile 0 serait trop petite
    ubaye = (44.40, 44.62, 6.59, 6.91)
    c = (44.51, 6.75)
    g = geometry(ubaye, 30, 1, 10, 3, 400, center=c)
    fp = grid_footprint(g)
    assert grid_outside_model(fp, extent, ubaye, 10) is None
    assert not box_covers(tile_box(ubaye, *c, 0), fp)
    need = min_tile_margin(ubaye, *c, fp)
    assert 10 < need < 25 and box_covers(tile_box(ubaye, *c, need), fp)

    # Jura de la commande signalée (--marge-tuile 5) : marge relevée, tuile rognée au nord
    jura = (46.95, 47.0, 5.45, 7.55)
    c = (46.975, 6.5)
    fp = grid_footprint(geometry(jura, 30, 1, 10, 3, 400, center=c))
    assert grid_outside_model(fp, extent, jura, 10) is None
    assert min_tile_margin(jura, *c, fp) > 5
    full = tile_box(jura, *c, 80)
    box = clip_tile(full, extent)
    assert full[1] > 47.5 and box[1] == 47.5 and box_covers(box, fp)
    m = tile_margins_km(jura, box, c[0])
    assert 50 < m["nord"] < 60 and m["sud"] > 75

    # Jura complet et Alpes du Sud collées à 4,5° E : refus, avec la limite à respecter
    jura_complet = (46.95, 47.55, 5.45, 7.55)
    fp = grid_footprint(geometry(jura_complet, 30, 1, 10, 3, 400, center=(47.25, 6.5)))
    msg = grid_outside_model(fp, extent, jura_complet, 10)
    assert "au nord" in msg and "47.50° N" in msg and "bord nord de la zone à" in msg
    alpes_sud = (43.9, 45.1, 4.5, 7.6)
    fp = grid_footprint(geometry(alpes_sud, 30, 1, 10, 3, 400, center=(44.5, 6.05)))
    msg = grid_outside_model(fp, extent, alpes_sud, 10)
    assert "à l'ouest" in msg and "4.50° E" in msg and "modele_1d_depuis_3d.py" in msg


def test_fetch_cache_refuse_une_autre_zone(tmp_path):
    from fetch_picks import check_cache
    cfg = {"fdsnws_url": "http://serveur/fdsnws/event/1/query",
           "zone": {"lat_min": 46.95, "lat_max": 47.55, "lon_min": 5.45, "lon_max": 7.55}}
    (tmp_path / "2019-01-01.xml").write_text("<seiscomp/>")
    check_cache(cfg, tmp_path)
    check_cache(cfg, tmp_path)
    autre = {**cfg, "zone": {**cfg["zone"], "lat_min": 47.66}}
    with pytest.raises(SystemExit, match="autre requête"):
        check_cache(autre, tmp_path)
    assert (tmp_path / "2019-01-01.xml").exists()
    check_cache(autre, tmp_path, refresh=True)
    assert not (tmp_path / "2019-01-01.xml").exists()
    check_cache(autre, tmp_path)


def test_profil_vers_seiscomp(tmp_path):
    from profil_vers_seiscomp import (check_trans, export_conf, grid_files, locgrid_region,
                                      model_files, profile_runs, run_stations, scrtdd_block)
    profils, runs = tmp_path / "profils", tmp_path / "runs"
    (profils / "p1" / "time").mkdir(parents=True)
    (profils / "p0").mkdir()
    (profils / "p0" / "topo.asc").write_text("topo")
    (profils / "p1" / "NLL.p1.conf").write_text(
        "# commentaire\nTRANS AZIMUTHAL_EQUIDIST WGS-84 44.5 6.75 0\n"
        "LOCGRID  101 101 36 -50 -50 -5.0000  1.0000 1.0000 1.0000  PROB_DENSITY  SAVE\n"
        "LOCTOPO_SURFACE ${NLLROOT}/p0/topo.asc 0\n")
    hdr = ("1 401 66 0 0 -5 1 1 1 TIME2D FLOAT\nSTA 0 0 0\n"
           "TRANSFORM  AZIMUTHAL_EQUIDIST RefEllipsoid WGS-84  LatOrig 44.500000  "
           "LongOrig 6.750000  RotCW 0.000000\n")
    for phase in "PS":
        (profils / "p1" / "time" / f"layer.{phase}.OGAG.time.hdr").write_text(hdr)
        (profils / "p1" / "time" / f"layer.{phase}.OGAG.time.buf").write_text("")
    for name, profil in (("r1", "p1"), ("r2", "p2")):
        (runs / name).mkdir(parents=True)
        (runs / name / "run.yaml").write_text(f"profil: {profil}\n")
        (runs / name / "phases.csv").write_text("event_id,station\ne1,OGAG\ne1,SALSA\n")

    found = profile_runs(runs, "p1")
    assert [r.name for r in found] == ["r1"]
    with pytest.raises(SystemExit, match="du profil p2"):
        profile_runs(runs, "p1", ["r2"])
    (profils / "p1" / "time" / "layer.P.mod.hdr").write_text(hdr)
    files, without = grid_files(profils / "p1" / "time" / "layer", run_stations(found[0]))
    assert len(files) == 4 and without == ["SALSA"]
    assert [f.name for f in model_files(profils / "p1" / "time" / "layer")] == ["layer.P.mod.hdr"]

    out = tmp_path / "export"
    out.mkdir()
    lines, copied = export_conf(profils / "p1" / "NLL.p1.conf", profils, "/home/u/nll/p1", out)
    assert copied == ["topo.asc"] and (out / "topo.asc").exists()
    assert "LOCTOPO_SURFACE /home/u/nll/p1/topo.asc 0" in lines
    check_trans(lines, [f for f in files if f.suffix == ".hdr"])
    with pytest.raises(SystemExit, match="autre profil"):
        check_trans([l.replace("6.75", "6.80") for l in lines], files[:1])

    # ±50 km autour de 44,5° N 6,75° E, arrondi au centième vers l'extérieur
    assert locgrid_region(lines) == (44.04, 6.11, 44.95, 7.39)

    block = scrtdd_block("p1", "/home/u/nll/p1/time/layer")
    assert block == "ttt.NLLGrid.p1.tablePath = /home/u/nll/p1/time/layer\n"


def test_profil_vers_seiscomp_xml_screloc(tmp_path):
    from profil_vers_seiscomp import copy_day_xml, run_days, screloc_cfg
    run = tmp_path / "r1"
    run.mkdir()
    (run / "run.yaml").write_text("profil: p1\ndebut: '2024-11-29'\nfin: '2024-12-01'\n")
    days = run_days([run])
    assert [d.isoformat() for d in days] == ["2024-11-29", "2024-11-30", "2024-12-01"]
    cache = tmp_path / "cache"
    cache.mkdir()
    for day in ("2024-11-29", "2024-12-01"):
        (cache / f"{day}.xml").write_text('<event publicID="a"/><event publicID="b"/>')
    n_events, absent = copy_day_xml(cache, days, tmp_path / "entree")
    assert n_events == 4 and [d.isoformat() for d in absent] == ["2024-11-30"]
    cfg = screloc_cfg("p1", "/home/u/nll", "NonLinLoc.profile.p1.earthModelID = p1\n", 0.02)
    assert "reloc.allowManualOrigins = true" in cfg and "NonLinLoc.defaultPickError = 0.02" in cfg
    assert "reloc.profile = p1" in cfg and "pour screloc" in cfg


# ── Langue des fichiers d'instructions (INSTALLER.txt, LANCER.txt, .cfg) ─────

COMMAND_PREFIXES = ("ssh ", "rsync ", "cp ", "cat ", "sed ", "grep ", "./", "ls ", "mkdir ",
                    "seiscomp ", "BASE=", "echo ", "for ", "cd ", "python3 ")


def commands(text):
    """Lignes de commande (non indentées) d'un fichier d'instructions, dans l'ordre."""
    return [l for l in text.splitlines() if l.startswith(COMMAND_PREFIXES)]


def settings(text):
    """Lignes de réglage d'un .cfg (sans les commentaires)."""
    return [l for l in text.splitlines() if l and not l.startswith("#")]


def test_output_language():
    from nll_common import output_language
    assert output_language({}) == "fr"
    assert output_language({"langue": "en"}) == "en"
    assert output_language({"langue": "en"}, "fr") == "fr"
    with pytest.raises(SystemExit, match="inconnue"):
        output_language({"langue": "de"})


def test_installer_text_langues():
    from profil_vers_seiscomp import installer_text
    args = ("p1", "u@ist-oar", "/home/u/nll", "/local/export/p1", 57, 1200, "/local/runs")
    fr, en = installer_text(*args), installer_text(*args, langue="en")
    assert "Installer le profil p1 sur ist-oar" in fr and "Installing profile p1 on ist-oar" in en
    assert len(commands(fr)) >= 20 and commands(fr) == commands(en)
    assert "Copier" not in en and "Rien n'est écrit" not in en


def test_installer_text_lisible():
    from profil_vers_seiscomp import installer_text
    args = ("p1", "u@ist-oar", "/home/u/nll", "/local/export/p1", 57, 1200, "/local/runs")
    fr = installer_text(*args, runs=["p1_20240901_20240930"])
    # Chaque étape dit où la lancer ; les alternatives sont annoncées et départagées
    steps = [l for l in fr.splitlines() if l[:2] in ("1.", "2.", "3.", "4.", "5.", "6.", "7.")]
    assert len(steps) == 7 and all("[ton ordinateur]" in l or "[serveur ist-oar]" in l for l in steps)
    assert fr.count("Cas A") == 2 and fr.count("Cas B") == 2
    assert fr.index("ls ~/.seiscomp/scolv-NLL.cfg") < fr.index("cp ~/.seiscomp/scolv-PROD.cfg")
    # screloc.cfg existant jamais écrasé ; vrai chemin des localisations locales
    assert "cp -n /home/u/nll/p1/screloc.cfg" in fr
    assert "/local/runs/p1_20240901_20240930/localisations.csv" in fr and "<run>" not in fr
    # Sans événements (export --toutes-stations sans run) : pas d'étapes screloc
    sans = installer_text("p1", "u@h", "/n", "/e", 57, 0, "/r")
    assert "screloc --ep" not in sans and "\n6." not in sans and "Pas de run local" in sans


def test_lancer_text_langues():
    from datetime import date

    from scrtdd_inputs import lancer_text, profile_header
    counts = {"evenements": 120, "phases": 2400, "stations": 30, "fenetres": 2000}
    for cc in (True, False):
        args = ("ubaye_dec24", "r1", date(2024, 12, 1), date(2025, 2, 28), "essaim",
                ["solver.dampingFactor = 0.01 → 0.05"], counts, "u@ist-oar",
                "/home/u/scrtdd/r1/ubaye_dec24", "/local/r1/scrtdd/ubaye_dec24",
                "/home/u/sds/r1", "05_ubaye_1D_topo", 33, cc)
        fr, en = lancer_text(*args), lancer_text(*args, langue="en")
        assert commands(fr) == commands(en) and len(commands(fr)) >= 10
        assert "Relocalisation scrtdd" in fr and "scrtdd relocation ubaye_dec24" in en
        assert "changed by --set: solver.dampingFactor" in en
    lisible = lancer_text(*args[:-1], True, expected={"solver.dampingFactor": "0.05"},
                          installer="/local/export_seiscomp/05_ubaye_1D_topo/INSTALLER.txt")
    # Contrôle des formes d'onde juste après la relocalisation, avant le téléchargement
    assert lisible.index("Catalog waveform data") < lisible.index("telecharger_formes_onde")
    assert "Plus de\n   200 absentes (10 %)" in lisible
    assert "     solver.dampingFactor = 0.05" in lisible
    assert "/local/export_seiscomp/05_ubaye_1D_topo/INSTALLER.txt" in lisible
    # Chaque étape lancée sur le serveur après la relocalisation commence par un cd
    for n in ("5.", "6.", "7."):
        block = lisible[lisible.index(f"\n{n} "):]
        assert block.split("\n\n")[1].startswith("cd /home/u/scrtdd/r1/ubaye_dec24")
    header = profile_header("e", "r1", date(2024, 12, 1), date(2025, 2, 28), "essaim", "en")
    assert header[0].startswith("scrtdd profile of relocation e")


def test_cfg_langues():
    from profil_vers_seiscomp import scolv_cfg, screloc_cfg, scrtdd_cfg
    block = "NonLinLoc.profile.p1.earthModelID = p1\n"
    for make in (lambda l: scolv_cfg("p1", "/home/u/nll", block, 0.02, l),
                 lambda l: screloc_cfg("p1", "/home/u/nll", block, 0.02, l),
                 lambda l: scrtdd_cfg("p1", "ttt.NLLGrid.p1.tablePath = /x\n", l)):
        fr, en = make("fr"), make("en")
        assert settings(fr) == settings(en) and fr != en
    en = screloc_cfg("p1", "/home/u/nll", block, 0.02, "en")
    assert "for screloc" in en and "Copied to" in en and "pour" not in en


def test_hyp_vers_csv_sorties(tmp_path):
    from hyp_vers_csv import hyp_and_output

    run = tmp_path / "r1"
    run.mkdir()
    (run / "r1.hyp").write_text("")
    (tmp_path / "autre.hyp").write_text("")
    assert hyp_and_output(run) == (run / "r1.hyp", run / "localisations.csv")
    assert hyp_and_output(run / "r1.hyp") == (run / "r1.hyp", run / "localisations.csv")
    assert hyp_and_output(tmp_path / "autre.hyp") == (tmp_path / "autre.hyp", tmp_path / "autre.csv")
    with pytest.raises(SystemExit, match="dossier de run"):
        hyp_and_output(tmp_path)
