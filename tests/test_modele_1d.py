import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modele_1d_depuis_3d import (drop_water, fit_layers, layers_from_bounds, median_profile,
                                 near_seismicity, read_catalogue)


def test_fit_layers_finds_exact_interfaces():
    vp = np.array([5.0] * 10 + [6.0] * 20 + [8.0] * 11)
    vs = vp / 1.73
    bounds, rms = fit_layers(vp, vs, 3)
    assert bounds == [0, 10, 30, 41]
    assert rms < 1e-9
    layers = layers_from_bounds(np.arange(41.0), vp, vs, bounds)
    assert [round(t) for t, _, _ in layers] == [0, 10, 30]
    assert [round(p, 3) for _, p, _ in layers] == [5.0, 6.0, 8.0]


def test_layer_velocity_is_harmonic_mean():
    vp = np.array([4.0, 8.0])
    layers = layers_from_bounds(np.arange(2.0), vp, vp / 2, [0, 2])
    assert abs(layers[0][1] - 2 / (1 / 4 + 1 / 8)) < 1e-12  # temps vertical conservé


def _model(columns):
    rows = []
    for (lon, lat), vps in columns.items():
        for z, vp in enumerate(vps):
            rows.append((lon, lat, float(z), vp, vp / 1.73))
    return pd.DataFrame(rows, columns=["lon", "lat", "depth", "vp", "vs"])


def test_drop_water_removes_sea_columns():
    df = _model({(5.0, 44.0): [5.0, 6.0], (5.1, 44.0): [1.5, 6.0]})
    kept, n_wet = drop_water(df)
    assert n_wet == 1
    assert set(kept.lon) == {5.0}


def test_near_seismicity_counts_neighbours():
    df = _model({(5.0, 44.0): [5.0, 6.0], (6.0, 44.0): [5.0, 6.0]})
    events = np.array([[44.0, 5.0]] * 3 + [[44.0, 6.0]])  # lat, lon
    kept, n, total = near_seismicity(df, events, 10.0, min_events=2)
    assert (n, total) == (1, 2)
    assert set(kept.lon) == {5.0}


def test_median_profile_is_per_km():
    df = _model({(5.0, 44.0): [5.0, 6.0, 7.0], (5.1, 44.0): [5.2, 6.2, 7.2]})
    prof = median_profile(df, 2.0)
    assert list(prof.index) == [0.0, 1.0, 2.0]
    assert abs(prof.vp_med.iloc[1] - 6.1) < 1e-9


def test_read_catalogue_fdsn_text_and_csv(tmp_path):
    fdsn = tmp_path / "cat.txt"
    fdsn.write_text("#EventID|Time|Latitude|Longitude|Depth/km\nA|2024-01-01|44.5|6.7|5\n")
    csv = tmp_path / "loc.csv"
    csv.write_text("evid,time,latitude,longitude\n1,x,45.0,6.0\n")
    assert read_catalogue(fdsn).tolist() == [[44.5, 6.7]]
    assert read_catalogue(csv).tolist() == [[45.0, 6.0]]
