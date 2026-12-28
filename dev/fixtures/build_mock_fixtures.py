"""Build the mock-IO files for the overall report's mock test cases.

The overall report runs the five MNC reports in one workflow, so its mock data is theirs:
each report's dev/fixtures/build_mock_fixtures.py makes seeded, synthetic EarthRanger data
(no real Mara North records), and this script gathers those files into dev/mock-io.

A mock replaces a task, not a step, so every `get_events` step in the overall report gets
the same file. That file joins the logistics, livestock and wildlife events with the patrol
forms from the patrol effort mock; each section keeps only its own event types. The patrol
mock's other events stay out, as they would land in the other sections' tables. The patrol
section reads its events from the display-names step, which keeps the patrol mock's own file.

Run from the repository root, with the five reports checked out next to this one and their
mock files built:

    python dev/fixtures/build_mock_fixtures.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

import geopandas as gpd
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO.parent
OUT = REPO / "dev" / "mock-io"

COPY = {
    "mnc-weather-report": ["get-subjectgroup-observations"],
    "mnc-patrol-effort": [
        "patrol-events-named",
        "patrols",
        "patrol-legs",
        "patrol-observations",
        "choice-names",
    ],
}
EVENTS = {
    "mnc-logistics-report": "logistics-events",
    "mnc-livestock-report": "livestock-events",
    "mnc-wildlife-report": "wildlife-events",
}
PATROL_FORMS = ["patrol_info", "patrol_information"]


def mock(folder: str, stem: str) -> Path:
    return WORKFLOWS / folder / "dev" / "mock-io" / f"{stem}.example-return.parquet"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for folder, stems in COPY.items():
        for stem in stems:
            shutil.copyfile(mock(folder, stem), OUT / f"{stem}.example-return.parquet")

    parts = [gpd.read_parquet(mock(folder, stem)) for folder, stem in EVENTS.items()]
    patrol = gpd.read_parquet(mock("mnc-patrol-effort", "patrol-events"))
    parts.append(patrol[patrol["event_type"].isin(PATROL_FORMS)])
    events = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=parts[0].crs)
    if events["id"].duplicated().any():
        raise SystemExit("event ids repeat across the reports' mock files")
    events = events.sort_values(["time", "id"], ignore_index=True)
    events.to_parquet(OUT / "overall-events.example-return.parquet")

    print(
        f"{len(events)} events, {events['time'].min():%Y-%m-%d} to {events['time'].max():%Y-%m-%d}"
    )
    print(events["event_type"].value_counts().to_string())


if __name__ == "__main__":
    main()
