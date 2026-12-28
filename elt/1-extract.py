"""Extract: downloads one month of Chicago taxi trips into data/, as a CSV file.

Usage: uv run elt/1-extract.py 2025-01
"""

import gzip
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

URL = "https://data.cityofchicago.org/resource/ajtu-isnz.csv"
# Same columns, in the same order, as trips_raw
COLUMNS = (
    "trip_id,taxi_id,trip_start_timestamp,trip_end_timestamp,trip_seconds,trip_miles,"
    "pickup_community_area,dropoff_community_area,fare,tips,tolls,extras,trip_total,"
    "payment_type,company"
)
LIMIT = 1_000_000  # the most trips the site may return
ATTEMPTS = 3
TIMEOUT = 120  # seconds without any data


def month_bounds(month):
    """Returns the first day of the month and the first day of the next one."""
    first = datetime.strptime(month, "%Y-%m").date()
    next_month = (first + timedelta(days=31)).replace(day=1)
    return first, next_month


def month_file(month):
    """Returns the path of a month, downloaded or not."""
    return Path("data") / f"{month}.csv"


def download(request, path):
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urlopen(request, timeout=TIMEOUT) as response, path.open("wb") as f:
                compressed = response.headers.get("Content-Encoding") == "gzip"
                shutil.copyfileobj(gzip.open(response) if compressed else response, f)
            return
        except (OSError, EOFError):  # network errors, or data cut halfway
            if attempt == ATTEMPTS:
                raise
            time.sleep(2 * attempt)


def count_trips(path):
    with path.open("rb") as f:
        return sum(1 for _ in f) - 1  # without the header


def extract_month(month):
    first, next_month = month_bounds(month)
    query = urlencode({
        "$select": COLUMNS,
        "$where": f"trip_start_timestamp >= '{first}' AND trip_start_timestamp < '{next_month}'",
        "$limit": LIMIT,
    })
    request = Request(f"{URL}?{query}", headers={"Accept-Encoding": "gzip"})

    path = month_file(month)
    path.parent.mkdir(exist_ok=True)
    # Written under another name first: a broken download never looks complete
    partial = path.with_suffix(".partial")
    download(request, partial)

    trips = count_trips(partial)
    if trips >= LIMIT:
        sys.exit(f"{month} reached the limit of {LIMIT} trips: some are probably missing")
    partial.replace(path)
    print(f"{path}: {trips} trips")


def read_month(usage):
    """Returns the month written on the command line, or stops with a message."""
    if len(sys.argv) != 2:
        sys.exit(f"Usage: {usage}")
    try:
        month = datetime.strptime(sys.argv[1], "%Y-%m")
    except ValueError:
        sys.exit(f"Not a month: {sys.argv[1]}. Use the format 2025-01")
    return month.strftime("%Y-%m")  # always two digits: 2025-1 becomes 2025-01


if __name__ == "__main__":
    extract_month(read_month("uv run elt/1-extract.py 2025-01"))
