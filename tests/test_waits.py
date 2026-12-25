import io
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from google.transit import gtfs_realtime_pb2

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from collect import rows, save_timetable
from passes import due_stops, find_passes, timetable_for

# a route that goes 11 km up a road and back down the same road, past the same stop twice
TRIPS = pd.DataFrame({"trip_id": ["T"], "shape_id": "S", "service_id": "FRI", "route_id": "R"})
SHAPES = pd.DataFrame({"shape_id": "S", "shape_pt_lat": [5.3, 5.4, 5.3], "shape_pt_lon": 100.3,
                       "shape_pt_sequence": [1, 2, 3], "shape_dist_traveled": [0, 11, 22]})
STOPS = pd.DataFrame({"stop_id": ["mid"], "stop_lat": 5.35, "stop_lon": 100.3})
STOP_TIMES = pd.DataFrame({"trip_id": "T", "stop_id": "mid", "stop_sequence": [1, 2], "shape_dist_traveled": [5.5, 16.5],
                           "arrival_time": ["08:00:00", "25:00:00"]})


def passes(ts, lat, trip="T", lon=100.3):
    p = pd.DataFrame({"ts": ts, "lat": lat, "lon": lon, "trip_id": trip, "vehicle_id": "V"})
    found = find_passes(p, TRIPS, SHAPES, STOP_TIMES, STOPS)
    return dict(zip(found.stop_sequence, found.passed_at))


def test_time_is_worked_out_between_two_positions():
    assert passes([1000, 1040], [5.348, 5.352]) == {1: 1020}


def test_out_and_back_on_one_road_are_told_apart():
    lat = 5.4 - 0.1 * np.abs(np.arange(-20, 21) / 20)
    found = passes(1000 + 60 * np.arange(41), lat)
    assert found == {1: 1600, 2: 2800}


def test_no_pass_is_invented():
    assert passes([1000, 2000], [5.348, 5.352]) == {}  # long silence
    assert passes([1000, 1040], [5.31, 5.39]) == {}  # impossible speed
    assert passes([1000, 1040], [5.348, 5.352], lon=100.31) == {}  # 1 km off the route
    assert passes([1000, 1040], [5.348, 5.352], trip="unknown") == {}


def test_wobble_at_a_stop_counts_once():
    assert passes([1000, 1030, 1060, 1090], [5.3499, 5.3501, 5.3499, 5.3501]) == {1: 1015}


def test_only_todays_timetable_counts():
    calendar = pd.DataFrame({"service_id": ["FRI"], "thursday": 0, "friday": 1, "start_date": "20261225", "end_date": "20270103"})
    routes = pd.DataFrame({"route_id": ["R"], "route_short_name": "101"})
    friday_8am = 1798156800  # 25 December 2026, 8:00 in Malaysia
    due = lambda t: due_stops(t - 60, t + 60, TRIPS, calendar, routes, STOP_TIMES).due_at.tolist()
    assert due(friday_8am) == [friday_8am]
    assert due(friday_8am - 86400) == []


def test_feed_is_read():
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    v = feed.entity.add(id="0").vehicle
    v.timestamp, v.vehicle.id, v.trip.trip_id, v.trip.route_id = 5, "V", "T", "R"
    v.position.latitude, v.position.longitude = 5.5, 100.5
    assert list(rows(feed.SerializeToString())) == [[5, "V", "T", "R", 5.5, 100.5, 0.0]]


def test_timetable_is_saved_only_when_it_changes(tmp_path):
    def timetable(trips, start, end="20270131"):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("trips.txt", trips)
            z.writestr("calendar.txt", f"service_id,start_date,end_date\nFRI,{start},{end}\n")
        return data.getvalue()

    for day, trips in [("20270101", "id\na\nb\n"), ("20270102", "id\nb\na\n"), ("20270103", "id\na\nc\n")]:
        save_timetable(timetable(trips, day), tmp_path / f"{day}T220000Z.zip")
    assert len(list(tmp_path.glob("*.zip"))) == 2
    assert timetable_for(tmp_path / "20270102T220000Z.csv.gz").stem == "20270101T220000Z"
    assert timetable_for(tmp_path / "20270103T220000Z.csv").stem == "20270103T220000Z"
    save_timetable(timetable("id\na\nc\n", "20270104", end="20270228"), tmp_path / "20270104T220000Z.zip")
    assert len(list(tmp_path.glob("*.zip"))) == 3  # runs for longer
