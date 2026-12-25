"""Record where every Rapid Penang bus is, every 30 seconds, and the timetable it was meant to follow.

Usage: python src/collect.py <minutes>
Data: data.gov.my GTFS Realtime, CC BY 4.0. Limit is 4 requests a minute.
"""
import csv
import io
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from google.transit import gtfs_realtime_pb2

DATA = Path(__file__).parents[1] / "data"
API = "https://api.data.gov.my/{}/prasarana?category=rapid-bus-penang"
COLUMNS = ["ts", "vehicle_id", "trip_id", "route_id", "lat", "lon", "speed"]


def rows(message):
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(message)
    for e in feed.entity:
        v = e.vehicle
        yield [v.timestamp, v.vehicle.id, v.trip.trip_id, v.trip.route_id,
               round(v.position.latitude, 6), round(v.position.longitude, 6), round(v.position.speed, 1)]


def contents(zipped):
    """The rows of each file. Every download shuffles them and moves the start dates on, which changes nothing."""
    with zipfile.ZipFile(zipped) as z:
        rows = {n: sorted(z.read(n).decode().splitlines()) for n in z.namelist() if n != "calendar.txt"}
        calendar = csv.DictReader(io.TextIOWrapper(z.open("calendar.txt")))
        return rows, sorted(sorted((k, v) for k, v in r.items() if k != "start_date") for r in calendar)


def save_timetable(data, path):
    """Trip ids change with every timetable, so keep each new one. It is 5 MB, so skip it when nothing changed."""
    saved = sorted(path.parent.glob("*.zip"))
    if not saved or contents(io.BytesIO(data)) != contents(saved[-1]):
        path.write_bytes(data)


def collect(minutes, out=DATA / "recordings"):
    out.mkdir(parents=True, exist_ok=True)
    path = out / time.strftime("%Y%m%dT%H%M%SZ.csv", time.gmtime())
    with urllib.request.urlopen(API.format("gtfs-static"), timeout=60) as r:
        save_timetable(r.read(), path.with_suffix(".zip"))
    end = time.time() + minutes * 60
    last = {}  # the feed repeats a bus until it reports again
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        while time.time() < end:
            started = time.time()
            try:
                with urllib.request.urlopen(API.format("gtfs-realtime/vehicle-position"), timeout=20) as r:
                    new = [x for x in rows(r.read()) if last.get(x[1]) != x[0]
                           and abs(x[0] - started) < 600]  # a few buses have a broken clock
                last.update((x[1], x[0]) for x in new)
                w.writerows(new)
                f.flush()
            except Exception as e:  # one bad poll must not end the recording
                print(time.strftime("%H:%M:%S"), "skipped a poll:", e, file=sys.stderr)
            time.sleep(max(0, min(30 - (time.time() - started), end - time.time())))
    return path


if __name__ == "__main__":
    print(collect(float(sys.argv[1])))
