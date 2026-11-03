from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.sqlite import LokSetuStore
from app.evidence.fetch import OfficialFetcher
from app.evidence.models import EvidenceReview, ReviewStatus, now_utc
from app.evidence.pipeline import EvidencePipeline
from app.evidence.registry import DEFAULT_REGISTRY, load_registry
from app.evidence.storage import configured_snapshots
from app.evidence.store import EvidenceStore


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch and review official-source evidence; no network access without refresh.")
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--out", type=Path)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list")
    commands.add_parser("status")
    refresh = commands.add_parser("refresh")
    refresh.add_argument("--source", action="append", required=True, help="Registered source ID; repeat to refresh multiple sources")
    notes = commands.add_parser("import-notes")
    notes.add_argument("path", type=Path)
    review = commands.add_parser("review")
    review.add_argument("document_id")
    review.add_argument("--sha256", required=True)
    review.add_argument("--decision", choices=["approved", "rejected"], required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--method", choices=["human", "assisted"], required=True)
    review.add_argument("--notes", required=True)
    diff = commands.add_parser("diff")
    diff.add_argument("document_id")
    commands.add_parser("export")
    args = parser.parse_args()
    registry = load_registry(args.registry)
    if args.command in (None, "list"):
        payload = registry.model_dump(mode="json")
    else:
        store = EvidenceStore(LokSetuStore(args.db))
        fetcher = OfficialFetcher()
        pipeline = EvidencePipeline(store, configured_snapshots(), fetcher)
        sources = {source.id: source for source in registry.sources}
        try:
            if args.command == "status":
                payload = {"sources": [store.state(source.id) for source in registry.sources]}
            elif args.command == "refresh":
                unknown = set(args.source) - sources.keys()
                if unknown:
                    parser.error(f"Unknown sources: {sorted(unknown)}")
                job = store.create_job(list(dict.fromkeys(args.source)))
                pipeline.run_job(job.id, registry)
                payload = store.job(job.id).model_dump(mode="json")
            elif args.command == "import-notes":
                raw = json.loads(args.path.read_text(encoding="utf-8"))
                documents = []
                for note in raw["notes"]:
                    document = pipeline.import_note(
                        sources[note["source_id"]], note["sections"],
                        verified_at=datetime.fromisoformat(note["verified_at"]), scope=note["verification_scope"],
                    )
                    documents.append(document.model_dump(mode="json"))
                payload = {"documents": documents, "publication": "pending explicit review"}
            elif args.command == "review":
                item = EvidenceReview(
                    id=uuid4().hex, document_id=args.document_id, content_sha256=args.sha256,
                    decision=ReviewStatus(args.decision), reviewer=args.reviewer, review_method=args.method,
                    notes=args.notes, reviewed_at=now_utc(),
                )
                store.review(item)
                payload = item.model_dump(mode="json")
            elif args.command == "diff":
                payload = pipeline.diff(args.document_id)
            else:
                if args.out is None:
                    parser.error("export requires --out before the subcommand")
                payload = store.export(registry, args.registry.read_bytes()).model_dump(mode="json")
        finally:
            fetcher.close()
    content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(content, encoding="utf-8")
        print(json.dumps({"output": str(args.out), "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()}))
    else:
        print(content)
    if args.command == "refresh" and any(result["status"] in ("failed", "blocked", "manual_review") for result in payload["results"]):
        return 2
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
