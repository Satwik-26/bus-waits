"""Look for buses among anonymous GPS vehicles: a bus keeps to one route all day, a taxi does not.

Usage: python src/find_buses.py <gtfs folder> <probe csv> [<probe csv> ...]
"""
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

CELL = 0.0005  # degrees, about 55 m
STRETCH = 10  # cells, so about 550 m: pings are a minute apart and skip single cells


def route_cells(gtfs):
    """Grid cells each bus shape passes through, plus the 8 around each, so GPS error up to ~55 m still matches."""
    gtfs = Path(gtfs)
    trips = pd.read_csv(gtfs / "trips.txt", dtype=str)
    routes = pd.read_csv(gtfs / "routes.txt", dtype=str).query("route_type == '3'")
    trips = trips.merge(routes, on="route_id")[["shape_id", "route_id", "agency_id", "route_short_name"]]
    shapes = pd.read_csv(gtfs / "shapes.txt", dtype={"shape_id": str})
    parts = []
    for shape_id, s in shapes[shapes.shape_id.isin(trips.shape_id)].groupby("shape_id"):
        s = s.sort_values("shape_pt_sequence")
        lat, lon = s.shape_pt_lat.to_numpy(), s.shape_pt_lon.to_numpy()
        # points can be far apart on straight roads, so fill in every half cell
        steps = np.maximum(np.abs(np.diff(lat)), np.abs(np.diff(lon))) / (CELL / 2)
        pos = np.concatenate([[0], np.cumsum(np.ceil(steps) + 1)])
        at = np.arange(pos[-1] + 1)
        y = np.floor(np.interp(at, pos, lat) / CELL).astype(int)
        x = np.floor(np.interp(at, pos, lon) / CELL).astype(int)
        core = pd.DataFrame({"y": y, "x": x}).drop_duplicates()
        core["stretch"] = np.arange(len(core)) // STRETCH
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                parts.append(pd.DataFrame({"shape_id": shape_id, "y": core.y + dy, "x": core.x + dx, "stretch": core.stretch}))
    return pd.concat(parts), trips.drop_duplicates()


def find_buses(cells, trips, csvs):
    """One row per vehicle and its best route: share of moving pings on it, and how much of it was covered."""
    con = duckdb.connect()
    con.register("cells_df", cells)
    con.register("trips_df", trips)
    con.execute("CREATE TABLE route_cells AS SELECT shape_id, y, x, min(stretch) AS stretch FROM cells_df GROUP BY ALL")
    con.execute(
        """
        CREATE TABLE pings AS
        SELECT id, CAST(floor(lat / $cell) AS INT) AS y, CAST(floor(lon / $cell) AS INT) AS x, count(*) AS n
        FROM read_csv($files, header = false, columns = {
            'id': 'VARCHAR', 'valid': 'INT', 'lat': 'DOUBLE', 'lon': 'DOUBLE', 'ts': 'TIMESTAMP',
            'speed': 'DOUBLE', 'heading': 'DOUBLE', 'for_hire': 'INT', 'engine': 'INT'})
        WHERE valid = 1 AND speed > 5
        GROUP BY ALL
        """,
        {"cell": CELL, "files": [str(c) for c in csvs]},
    )
    return con.execute(
        """
        WITH total AS (SELECT id, sum(n) AS moving FROM pings GROUP BY id HAVING sum(n) >= 60),
        size AS (SELECT shape_id, max(stretch) + 1 AS stretches FROM route_cells GROUP BY shape_id),
        hits AS (
            SELECT id, shape_id, sum(n) AS on_route, count(DISTINCT stretch) AS visited
            FROM pings JOIN route_cells USING (y, x) GROUP BY ALL
        )
        SELECT id, shape_id, route_id, moving, on_route / moving AS share, visited / stretches AS covered
        FROM hits JOIN total USING (id) JOIN size USING (shape_id)
            JOIN (SELECT shape_id, min(route_id) AS route_id FROM trips_df GROUP BY shape_id) USING (shape_id)
        QUALIFY row_number() OVER (PARTITION BY id ORDER BY share * covered DESC) = 1
        ORDER BY share DESC
        """
    ).df()


if __name__ == "__main__":
    cells, trips = route_cells(sys.argv[1])
    found = find_buses(cells, trips, sys.argv[2:])
    names = trips.drop_duplicates("route_id")[["route_id", "agency_id", "route_short_name"]]
    found = found[found.covered >= 0.6]
    print(found.merge(names, on="route_id").head(60).to_string(index=False))
    print(f"\n{len(found)} vehicles drove at least 60% of the length of some bus route")
    for share in (0.5, 0.7, 0.8, 0.9, 0.95):
        print(f"  {(found.share >= share).sum():5d} with at least {share:.0%} of their driving on one bus route")
