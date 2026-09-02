from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.core.catalog import Catalog


def embed(text: str, dimensions: int = 64) -> list[float]:
    vector = [0.0] * dimensions
    for token in text.casefold().split():
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:2], "big") % dimensions
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vector[index] += sign
    norm = sum(value * value for value in vector) ** 0.5 or 1.0
    return [round(value / norm, 6) for value in vector]


def main() -> int:
    parser = argparse.ArgumentParser(description="Index curated LokSetu records into Qdrant.")
    parser.add_argument("--url", default="http://localhost:6333")
    parser.add_argument("--collection", default="loksetu_services")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    catalog = Catalog()
    points = []
    for index, service in enumerate(catalog.records):
        points.append(
            {
                "id": index + 1,
                "vector": embed(service.search_text),
                "payload": service.to_dict(),
            }
        )

    if args.dry_run:
        print(json.dumps({"collection": args.collection, "points": len(points)}, indent=2))
        return 0

    try:
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, PointStruct, VectorParams
    except ImportError:
        print("qdrant-client is not installed. Run backend dependency installation first.", file=sys.stderr)
        return 2

    client = QdrantClient(url=args.url)
    client.recreate_collection(
        collection_name=args.collection,
        vectors_config=VectorParams(size=64, distance=Distance.COSINE),
    )
    client.upsert(
        collection_name=args.collection,
        points=[PointStruct(id=point["id"], vector=point["vector"], payload=point["payload"]) for point in points],
    )
    print(json.dumps({"collection": args.collection, "indexed": len(points), "url": args.url}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
