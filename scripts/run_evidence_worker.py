"""Schedule permitted refreshes and process the durable local queue."""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.sqlite import LokSetuStore
from app.evidence.fetch import OfficialFetcher
from app.evidence.pipeline import EvidencePipeline
from app.evidence.registry import load_registry
from app.evidence.storage import configured_snapshots
from app.evidence.store import EvidenceStore
from app.evidence.worker import schedule_due, tick


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--schedule-only", action="store_true", help="Queue due work without fetching it")
    parser.add_argument("--poll-seconds", type=int, default=60)
    args = parser.parse_args()
    if not 1 <= args.poll_seconds <= 3600:
        parser.error("Poll interval must be between 1 and 3600 seconds")
    load_dotenv(ROOT / ".env", override=False)
    store = EvidenceStore(LokSetuStore(args.db))
    if args.schedule_only:
        print(json.dumps(schedule_due(store, load_registry(args.registry))), flush=True)
        return
    fetcher = OfficialFetcher(rate_limit=store.reserve_request)
    try:
        pipeline = EvidencePipeline(store, configured_snapshots(), fetcher)
        while True:
            try:
                print(json.dumps(tick(pipeline, load_registry(args.registry))), flush=True)
            except Exception:
                if args.once:
                    raise
                logging.exception("Evidence worker cycle failed")
            if args.once:
                break
            time.sleep(args.poll_seconds)
    except KeyboardInterrupt:
        return
    finally:
        fetcher.close()


if __name__ == "__main__":
    main()
