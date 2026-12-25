import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from find_buses import find_buses, route_cells


def test_bus_stands_out_from_taxi(tmp_path):
    (tmp_path / "routes.txt").write_text("route_id,agency_id,route_short_name,route_type\nR1,BMTA,8,3\nR2,BTSC,Rail,0\n")
    (tmp_path / "trips.txt").write_text("route_id,trip_id,shape_id\nR1,1,S1\nR2,2,S2\n")
    (tmp_path / "shapes.txt").write_text(
        "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\nS1,13.70,100.50,1\nS1,13.80,100.50,2\nS2,13.70,100.60,1\nS2,13.80,100.60,2\n"
    )
    rng = np.random.default_rng(0)
    n = 400
    up_and_down = 13.70 + 0.10 * np.abs((np.arange(n) / 50) % 2 - 1)
    bus = pd.DataFrame({"id": "bus", "lat": up_and_down, "lon": 100.50 + rng.normal(0, 0.0001, n)})
    taxi = pd.DataFrame({"id": "taxi", "lat": rng.uniform(13.7, 13.8, n), "lon": rng.uniform(100.45, 100.55, n)})
    p = pd.concat([bus, taxi])
    p = p.assign(valid=1, ts="2025-12-01 08:00:00", speed=20, heading=0, for_hire=0, engine=1)
    p[["id", "valid", "lat", "lon", "ts", "speed", "heading", "for_hire", "engine"]].to_csv(
        tmp_path / "p.csv", header=False, index=False
    )

    cells, trips = route_cells(tmp_path)
    assert set(trips.route_id) == {"R1"}  # rail is left out
    found = find_buses(cells, trips, [tmp_path / "p.csv"]).set_index("id")
    assert found.share["bus"] > 0.95 and found.covered["bus"] > 0.9
    assert "taxi" not in found.index or found.share["taxi"] < 0.2
