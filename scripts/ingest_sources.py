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
    notes.add_argument("--only-missing", action="store_true", help="Keep existing source captures")
    review = commands.add_parser("review")
    review.add_argument("document_id")
    review.add_argument("--sha256", required=True)
    review.add_argument("--decision", choices=["approved", "rejected"], required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--method", choices=["human", "assisted"], required=True)
    review.add_argument("--notes", required=True)
    batch = commands.add_parser("review-batch")
    batch.add_argument("path", type=Path, help="Explicit hash-bound EvidenceReview records")
    diff = commands.add_parser("diff")
    diff.add_argument("document_id")
    commands.add_parser("export").add_argument("--include-stale", action="store_true",
        help="Archive approved reviews with original verification dates, including expired notes")
    recovery = commands.add_parser("recover-job")
    recovery.add_argument("job_id", help="Mark an interrupted job failed; stop its worker first")
    args = parser.parse_args()
    registry = load_registry(args.registry)
    if args.command in (None, "list"):
        payload = registry.model_dump(mode="json")
    else:
        store = EvidenceStore(LokSetuStore(args.db))
        fetcher = OfficialFetcher(rate_limit=store.reserve_request)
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
                    if args.only_missing and store.state(note["source_id"]).get("latest_document_id"):
                        continue
                    document = pipeline.import_note(
                        sources[note["source_id"]], note["sections"],
                        verified_at=datetime.fromisoformat(note["verified_at"]), scope=note["verification_scope"],
                        language=note.get("content_language", "en"),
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
            elif args.command == "review-batch":
                reviews = [EvidenceReview.model_validate(item) for item in json.loads(args.path.read_text(encoding="utf-8"))["reviews"]]
                for item in reviews:
                    document = store.document(item.document_id)
                    if document.review_status == item.decision:
                        continue
                    store.review(item)
                payload = {"reviews": [item.model_dump(mode="json") for item in reviews]}
            elif args.command == "diff":
                payload = pipeline.diff(args.document_id)
            elif args.command == "recover-job":
                payload = store.recover_job(args.job_id).model_dump(mode="json")
            else:
                if args.out is None:
                    parser.error("export requires --out before the subcommand")
                payload = store.export(registry, args.registry.read_bytes(), include_stale=args.include_stale).model_dump(mode="json")
        finally:
            fetcher.close()
    content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(content, encoding="utf-8", newline="\n")
        digest = hashlib.sha256(args.out.read_bytes()).hexdigest()
        if args.command == "export":
            manifest = {
                "schema_version": "1.0", "version": payload["version"],
                "exported_at": payload["exported_at"], "sha256": digest,
                "registry_sha256": payload["registry_sha256"],
                "document_count": len(payload["documents"]), "chunk_count": len(payload["chunks"]),
                "service_ids": sorted({service_id for document in payload["documents"] for service_id in document["service_ids"]}),
                "capture_methods": sorted({document["capture_method"] for document in payload["documents"]}),
                "review_methods": sorted({review["review_method"] for review in payload["reviews"]}),
                "limitations": "Source-checked factual research notes; no original HTTP source snapshots or independent human/domain review. Complete eligibility rules, document lists and live application windows remain unverified.",
            }
            args.out.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps({"output": str(args.out), "sha256": digest}))
    else:
        print(content)
    if args.command == "refresh" and (payload["status"] != "completed" or any(
            result["status"] in ("failed", "unavailable", "blocked", "manual_review") for result in payload["results"])):
        return 2
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
