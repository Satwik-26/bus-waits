"""Set every timetabled stop next to the time the bus really got there.

Usage: python src/passes.py      reads data/recordings, writes data/stop_times.csv

One row per trip and stop that was due while recording. `passed_at` is empty when no bus was seen passing:
the bus never ran, its GPS was silent, or it was still on its way when the recording ended.
"""
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).parents[1] / "data"
TZ = 8 * 3600  # Malaysia
OFF_ROUTE_M = 60
MAX_GAP_S = 180  # a longer silence says nothing about when the bus passed
MAX_KMH = 100
WOBBLE_M = 100  # GPS can drift backwards a little while a bus stands still
TEXT = {c: str for c in ("trip_id", "shape_id", "stop_id", "route_id", "vehicle_id", "service_id", "start_date", "end_date")}


def to_metres(lat, lon):
    # fine at city scale this close to the equator
    return np.column_stack([np.asarray(lon) * 111320 * np.cos(np.radians(5.4)), np.asarray(lat) * 110574])


def along(line, points, ts):
    """How far along the line the bus was at each time, in metres, or NaN when it was off the route.

    Routes loop and double back, so a point can fit several places. This picks the places that together
    make one steady drive forwards (the Viterbi algorithm).
    """
    a, d = line[:-1], np.diff(line, axis=0)
    length = np.hypot(*d.T)
    start = np.concatenate([[0], np.cumsum(length)[:-1]])
    result = np.full(len(points), np.nan)
    steps = []  # (point number, candidate places, best total cost, best previous candidate)
    for n, point in enumerate(points):
        t = np.clip(((point - a) * d).sum(1) / np.maximum(length**2, 1e-9), 0, 1)
        off = np.hypot(*(point - a - t[:, None] * d).T)
        near = np.flatnonzero(off <= OFF_ROUTE_M)
        if not len(near):
            continue
        place, cost, back = start[near] + t[near] * length[near], off[near], None
        if steps:
            m, before, total, _ = steps[-1]
            moved = place[:, None] - before
            impossible = (moved < -WOBBLE_M) | (moved > (ts[n] - ts[m]) * MAX_KMH / 3.6 + WOBBLE_M)
            step = total + impossible * 1000.0
            back = step.argmin(1)
            cost = cost + step.min(1)
        steps.append((n, place, cost, back))
    if steps:
        k = steps[-1][2].argmin()
        for n, place, _, back in reversed(steps):
            result[n] = place[k]
            k = back[k] if back is not None else None
    return result


def find_passes(positions, trips, shapes, stop_times, stops):
    """When each bus passed each stop of its trip. Positions on a trip not in the timetable are left out."""
    out = []
    lines = dict(tuple(shapes.sort_values("shape_pt_sequence").groupby("shape_id")))
    trip_stops = stop_times[stop_times.trip_id.isin(positions.trip_id)].sort_values("stop_sequence").merge(stops, on="stop_id")
    stops_of = dict(tuple(trip_stops.groupby("trip_id")))
    shape_of = trips.set_index("trip_id").shape_id
    positions = positions.drop_duplicates(["vehicle_id", "ts"]).sort_values("ts")
    for (trip, vehicle), p in positions.groupby(["trip_id", "vehicle_id"]):
        if trip not in stops_of or shape_of[trip] not in lines:
            continue
        shape, s = lines[shape_of[trip]], stops_of[trip]
        line = to_metres(shape.shape_pt_lat, shape.shape_pt_lon)
        # the timetable says how far along each stop is, in its own units
        metres = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
        stop_at = np.interp(s.shape_dist_traveled, shape.shape_dist_traveled, metres)
        ts = p.ts.to_numpy()
        at = along(line, to_metres(p.lat, p.lon), ts)
        ts, at = ts[~np.isnan(at)], np.maximum.accumulate(at[~np.isnan(at)])
        for t0, t1, a0, a1 in zip(ts, ts[1:], at, at[1:]):
            if t1 - t0 <= MAX_GAP_S and a1 - a0 <= (t1 - t0) * MAX_KMH / 3.6 + WOBBLE_M:
                for k in np.flatnonzero((stop_at > a0) & (stop_at <= a1)):
                    out.append([trip, int(s.stop_sequence.iloc[k]), vehicle,
                                int(round(t0 + (t1 - t0) * (stop_at[k] - a0) / (a1 - a0)))])
    passes = pd.DataFrame(out, columns=["trip_id", "stop_sequence", "vehicle_id", "passed_at"])
    return passes.sort_values("passed_at").drop_duplicates(["trip_id", "stop_sequence"])


def due_stops(first, last, trips, calendar, routes, stop_times):
    """Every timetabled stop due between two moments on the day of the first one."""
    midnight = (first + TZ) // 86400 * 86400 - TZ
    # shortcut: one recording belongs to one day, split it before recording past midnight
    day = pd.Timestamp(midnight + TZ, unit="s")
    runs = (calendar.start_date <= day.strftime("%Y%m%d")) & (calendar.end_date >= day.strftime("%Y%m%d"))
    services = calendar[runs & (calendar[day.day_name().lower()] == 1)].service_id
    due = trips[trips.service_id.isin(services)].merge(stop_times, on="trip_id").merge(routes, on="route_id")
    due["due_at"] = midnight + pd.to_timedelta(due.arrival_time).dt.total_seconds().astype(int)
    due = due.rename(columns={"route_short_name": "route"})
    return due[due.due_at.between(first, last)][["route", "shape_id", "trip_id", "stop_id", "stop_sequence", "due_at"]]


def timetable_for(recording):
    """The newest timetable saved by the time this recording started."""
    started = recording.name.split(".")[0]
    return max(z for z in recording.parent.glob("*.zip") if z.stem <= started)


def process(recording):
    with zipfile.ZipFile(timetable_for(recording)) as z:
        gtfs = {n: pd.read_csv(z.open(f"{n}.txt"), dtype=TEXT)
                for n in ("trips", "shapes", "stop_times", "stops", "routes", "calendar")}
    positions = pd.read_csv(recording, dtype=TEXT)
    passes = find_passes(positions, gtfs["trips"], gtfs["shapes"], gtfs["stop_times"], gtfs["stops"])
    due = due_stops(positions.ts.min(), positions.ts.max(), gtfs["trips"], gtfs["calendar"], gtfs["routes"], gtfs["stop_times"])
    return due.merge(passes, on=["trip_id", "stop_sequence"], how="left").astype({"passed_at": "Int64"})


if __name__ == "__main__":
    done = pd.concat(process(f) for f in sorted((DATA / "recordings").glob("*.csv*")))
    done.sort_values(["shape_id", "stop_id", "due_at"]).to_csv(DATA / "stop_times.csv", index=False)
    print(f"{done.trip_id.nunique()} trips due, {done.trip_id[done.passed_at.notna()].nunique()} seen")
    print(f"{len(done)} stops due, {done.passed_at.notna().mean():.0%} with a time the bus passed")
