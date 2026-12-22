"""Run update_data.main() inside a scratch copy of the repository, with the network cut off.

    python tests/driver.py <copy> <json: {indicator id: what its fetcher should do} or null for the real fetchers>
"""
import json
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.dont_write_bytecode = True


def offline(*args, **kwargs):
    raise urllib.error.URLError("offline test")


def next_point(point):
    day = date.fromisoformat(point["date"]) + timedelta(days=92)
    return {"date": day.isoformat(), "label": day.isoformat(), "value": point["value"]}


def fake(update_data, published, action):
    def fetch():
        series = [dict(p) for p in published]
        kind = "live"
        if action == "new_quarter":            # one new reading and two routine revisions
            for p in series[-3:-1]:
                p["value"] = round(p["value"] + 0.001, 4)
            series.append(next_point(series[-1]))
        elif action == "short":
            series = series[-5:]
        elif action == "old":
            series = series[:-2]
        elif action == "times100":
            series = [dict(p, value=p["value"] * 100) for p in series]
        elif action == "repo_new":
            series.append(next_point(series[-1]))
            kind = "repo_copy"
        update_data.used(kind, "data/raw/test.csv" if kind == "repo_copy" else None)
        return series
    return fetch


if __name__ == "__main__":
    root, plan = Path(sys.argv[1]), json.loads(sys.argv[2])
    urllib.request.urlopen = offline
    sys.path.insert(0, str(root / "scripts"))
    import update_data
    if plan is not None:
        data = json.loads((root / "data" / "data.json").read_text())
        for entry in data["indicators"]:
            update_data.FETCHERS[entry["id"]] = fake(update_data, entry["series"], plan.get(entry["id"], "same"))
    update_data.main()
