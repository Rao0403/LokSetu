from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
load_dotenv(ROOT / ".env", override=False)

from app.db.sqlite import LokSetuStore
from app.evidence.publication import DEFAULT_PUBLICATION, load_publication, seed_publication
from app.evidence.registry import DEFAULT_REGISTRY, configured_registry_path, load_registry
from app.evidence.store import EvidenceStore
from app.llm.gateway import OpenAIGateway, ProviderUnavailable, QuerySettings
from app.retrieval.dense import DenseEvidenceRetriever, RetrievalUnavailable
from app.retrieval.evidence import EvidenceCorpus, load_scope


def main() -> int:
    parser = argparse.ArgumentParser(description="Index approved query evidence using real OpenAI embeddings and Qdrant.")
    parser.add_argument("--describe", action="store_true", help="Show scope and evidence counts without network calls")
    parser.add_argument("--rebuild", action="store_true", help="Build a replacement generation even if the corpus is unchanged")
    args = parser.parse_args()
    database = LokSetuStore()
    store = EvidenceStore(database)
    registry = load_registry()
    if configured_registry_path().resolve() == DEFAULT_REGISTRY.resolve():
        seed_publication(store, load_publication(DEFAULT_PUBLICATION, registry, DEFAULT_REGISTRY.read_bytes()))
    corpus = EvidenceCorpus(store, registry, load_scope(), registry_loader=load_registry)
    settings = QuerySettings.from_environment()
    if args.describe:
        print(json.dumps({"embedding_model": settings.embedding_model, "dimensions": settings.embedding_dimensions,
                          "evidence_chunks": len(corpus.snapshot()), "services": list(corpus.services)}, indent=2))
        return 0
    gateway = None
    retriever = None
    try:
        gateway = OpenAIGateway(settings)
        retriever = DenseEvidenceRetriever(corpus, gateway, settings)
        print(json.dumps(retriever.ensure_index(timeout=settings.timeout_seconds, force=args.rebuild), indent=2))
        return 0
    except (ProviderUnavailable, RetrievalUnavailable) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    finally:
        if retriever:
            retriever.close()
        if gateway:
            gateway.close()


if __name__ == "__main__":
    raise SystemExit(main())
