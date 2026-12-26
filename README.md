# Is my bus actually coming?

Checks every Rapid Penang bus against its timetable: did it come, how late was it, and how long did people really wait?

**Status:** recording and matching buses to the timetable is built. The wait queries and the model are not written yet.

**First recording:** one morning, 25 December 2026, 7:58am to 9:53am in Penang, a public holiday.
- 170 trips were due to start in time to be judged. 158 appeared in the live feed. The other 12 either never ran or had no GPS.
- 7,260 stop times matched, leaving out stops due in the last 30 minutes. 61% were within 5 minutes of the timetable, 17% were more than 5 minutes late and 22% more than 5 minutes early.
- A few trips look very early (one by about 50 minutes). The bus may have left early or been signed on to the wrong trip, so check these before using them.

## Why Penang and not Bangkok

Malaysia publishes live bus positions as open data. No open source of Bangkok bus positions turned up in December 2026. iTIC's open vehicle GPS files were checked for 10 and 24 December 2025 with `src/find_buses.py`, and no vehicle kept to one bus route the way a bus would. Bangkok can be added if an operator shares data.

Kuala Lumpur was tried first. On the morning of 25 December 2026 its main bus feed showed about 54 buses at 7am, when the weekday timetable needs about 284. A bus missing from the feed looks the same as a bus that never came, so waits measured there would be wrong. In Penang the same morning, 104 of the 117 trips due to be running were live.

## Run it

```
pip install -r requirements.txt
python src/collect.py 120        # record for two hours, with the timetable if it changed
python src/passes.py             # match every timetabled stop to the bus that came
pytest
```

GitHub Actions records every morning from 5:45 to 10:00 in Malaysia and saves it in `data/recordings`. GitHub can start scheduled jobs hours late, so several are set and the first one in time does the recording.

## How it fits together

| File | Job |
|---|---|
| `src/collect.py` | Saves every bus position, every 30 seconds, and the timetable |
| `src/passes.py` | Works out when each bus passed each stop, next to when it was due |
| `sql/waits.sql` | No-shows, lateness and real waits |
| `src/models.py` | Predicts the wait |
| `.github/workflows/record.yml` | Records every morning |
| `src/find_buses.py` | Looks for buses in Bangkok's anonymous vehicle GPS |

## Data

Bus positions and timetable: [data.gov.my](https://developer.data.gov.my/realtime-api/gtfs-realtime), CC BY 4.0. Bangkok vehicle GPS: [iTIC Foundation](https://itic.longdo.com/opendata/probe-data), CC BY 4.0. Bangkok timetable: [Namtang](https://namtang-api.otp.go.th/opendata), CC BY.
