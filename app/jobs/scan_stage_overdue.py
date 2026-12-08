from __future__ import annotations

import argparse
import json
import logging
import sys
import time

from app.clock import SystemClock
from app.config import settings
from app.db import SessionLocal
from app.notifications import DatabaseNotifier
from app.services.scan import scan_stage_overdue

logger = logging.getLogger("scan_stage_overdue")


def run_once() -> dict[str, int]:
    with SessionLocal() as db:
        report = scan_stage_overdue(db, SystemClock(), DatabaseNotifier())
        return report.as_dict()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan leads whose current stage exceeds its time limit.")
    parser.add_argument("--once", action="store_true", help="run a single sweep and exit")
    parser.add_argument("--loop", action="store_true", help="run forever with a fixed interval")
    parser.add_argument("--interval", type=int, default=None, help="seconds between sweeps in loop mode")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if args.loop:
        interval = args.interval or settings.scan_interval_seconds
        logger.info("starting scan loop, interval=%ss", interval)
        while True:
            started = time.monotonic()
            try:
                print(json.dumps(run_once(), ensure_ascii=False), flush=True)
            except Exception:
                logger.exception("scan sweep failed")
            elapsed = time.monotonic() - started
            time.sleep(max(1.0, interval - elapsed))
    report = run_once()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

