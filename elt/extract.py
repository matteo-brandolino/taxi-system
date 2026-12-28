"""Extract: downloads one month of Chicago taxi trips into data/, as 4 CSV files.

Usage: uv run elt/extract.py 2025-01
"""

import gzip
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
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
ATTEMPTS = 3
TIMEOUT = 120  # seconds without any data


def split_month(month):
    """Returns (part, first day, day after the last) for the 4 parts of a month."""
    first = datetime.strptime(month, "%Y-%m").date()
    next_month = (first + timedelta(days=31)).replace(day=1)
    days = [first, first.replace(day=9), first.replace(day=17), first.replace(day=25), next_month]
    return list(zip("abcd", days, days[1:]))


def month_files(month):
    """Returns the 4 paths of a month, downloaded or not."""
    return [Path("data") / f"{month}-{part}.csv" for part, _, _ in split_month(month)]


def download_part(month, part, start, end):
    query = urlencode({
        "$select": COLUMNS,
        "$where": f"trip_start_timestamp >= '{start}' AND trip_start_timestamp < '{end}'",
        "$limit": 1_000_000,
    })
    request = Request(f"{URL}?{query}", headers={"Accept-Encoding": "gzip"})
    path = Path("data") / f"{month}-{part}.csv"
    # Written under another name first: a broken download never looks complete
    partial = path.with_suffix(".partial")

    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urlopen(request, timeout=TIMEOUT) as response, partial.open("wb") as f:
                compressed = response.headers.get("Content-Encoding") == "gzip"
                shutil.copyfileobj(gzip.open(response) if compressed else response, f)
            partial.replace(path)
            return path
        except (OSError, EOFError):  # network errors, or data cut halfway
            if attempt == ATTEMPTS:
                raise
            time.sleep(2 * attempt)


def extract_month(month):
    parts = split_month(month)
    Path("data").mkdir(exist_ok=True)
    # The 4 parts are downloaded at the same time
    with ThreadPoolExecutor() as pool:
        downloads = [pool.submit(download_part, month, *part) for part in parts]
        for download in downloads:
            path = download.result()  # raises the error, if the download failed
            print(f"{path}: {path.stat().st_size / 1_000_000:.0f} MB")


def read_month(usage):
    """Returns the month written on the command line, or stops with a message."""
    if len(sys.argv) != 2:
        sys.exit(f"Usage: {usage}")
    month = sys.argv[1]
    try:
        split_month(month)
    except ValueError:
        sys.exit(f"Not a month: {month}. Use the format 2025-01")
    return month


if __name__ == "__main__":
    extract_month(read_month("uv run elt/extract.py 2025-01"))
