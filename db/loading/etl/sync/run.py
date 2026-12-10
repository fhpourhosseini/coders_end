"""One command that synchronises training_db from the two upstream feeds.

    python -m etl.sync --days 14            # plan only, writes nothing
    python -m etl.sync --days 14 --apply    # writes fires, windows, climate

Idempotent by construction: fires upsert on objid, windows upsert on
(objid, before_date, station_id), climate upserts on (station_id, control_date).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import uuid
from datetime import date, timedelta
from pathlib import Path

from ..contracts import RunContext
from .climate import GeosphereExtractor, PARAM_MAP
from .db import TrainingDbWriter
from .fire import FireFeedExtractor
from .geo import assign_stations, window_rows

log = logging.getLogger(__name__)

DEFAULT_DSN = "postgresql://postgres:Test1-@localhost:5432/training_db"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Synchronise training_db from the fire and climate feeds")
    parser.add_argument("--dsn", default=os.environ.get("DATABASE_URL", DEFAULT_DSN))
    parser.add_argument("--days", type=int, default=14, help="climate window ending yesterday")
    parser.add_argument("--max-km", type=float, default=30.0, help="reject fires further from a station")
    parser.add_argument("--all-stations", action="store_true", help="refresh every active station")
    parser.add_argument("--apply", action="store_true", help="write to the database (default: plan only)")
    parser.add_argument("--raw-dir", default="raw")
    parser.add_argument("--end", help="last climate day, YYYY-MM-DD (default: yesterday)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    end = date.fromisoformat(args.end) if args.end else date.today() - timedelta(days=1)
    start = end - timedelta(days=args.days - 1)
    ctx = RunContext(run_date=end, run_id=f"{end.isoformat()}-{uuid.uuid4().hex[:8]}")

    writer = TrainingDbWriter(args.dsn, dry_run=not args.apply)
    try:
        stations = writer.active_stations()
        gemeinde = writer.gemeinde_ids()

        feed = FireFeedExtractor(raw_dir=Path(args.raw_dir))
        fires = feed.extract(ctx, gemeinde_ids=gemeinde)
        matched, far = assign_stations(fires.rows, stations, max_km=args.max_km)
        windows = [
            row for fire in matched for row in window_rows(fire, int(fire["station_id"]))
        ]
        already = writer.existing_fire_ids([int(f["objid"]) for f in matched])

        if args.all_stations:
            station_ids = sorted(stations)
        else:
            station_ids = sorted({int(f["station_id"]) for f in matched}) or sorted(stations)[:50]

        climate = GeosphereExtractor(station_ids, start, end, raw_dir=Path(args.raw_dir)).extract(ctx)

        plan = {
            "run_id": ctx.run_id,
            "mode": "apply" if args.apply else "plan",
            "climate_window": {"start": start.isoformat(), "end": end.isoformat()},
            "fires_in_feed": len(fires.rows),
            "fires_new": len(fires.rows) - len(already),
            "fires_updated": len(already),
            "fires_rejected_far_from_station": len(far),
            "fire_rows_unusable": len(feed.last_rejected),
            "fire_rejections": feed.last_rejected[:5],
            "stations_matched": sorted({int(f["station_id"]) for f in matched}),
            "window_rows": len(windows),
            "climate_rows": len(climate.rows),
            "climate_parameters": list(PARAM_MAP),
        }

        if args.apply:
            plan["written_fires"] = writer.write_fires(matched)
            plan["written_windows"] = writer.write_windows(windows)
            plan["written_climate"] = writer.write_climate(climate.rows)
        print(json.dumps(plan, indent=2))
    finally:
        writer.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
