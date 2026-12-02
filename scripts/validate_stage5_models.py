"""Run up to six billed calls with fixed public objectives and generated synthetic PDFs."""

import argparse
import base64
import json
from pathlib import Path
import sys
from time import monotonic

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.goals.planning import compose
from app.integrations.document_vault import FIXTURES, synthetic_pdf
from app.llm.gateway import ModelProtocolError, OpenAIGateway, ProviderUnavailable, QuerySettings


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    reference: str


GOALS = [
    ("supported", "My college fees are due in Maharashtra. I need scholarship support and proof of family income.", ["aid", "income"]),
    ("unsupported", "I have moved and need to renew my fishing licence. I cannot find the right government office.", ["unknown"]),
    ("mixed", "I need a Maharashtra income certificate and the official route for a fishing licence.", ["income", "official"]),
]
CARDS = {
    "aid": {"title": "Maharashtra scholarship", "guided": True, "url": "https://mahadbt.maharashtra.gov.in/"},
    "income": {"title": "Maharashtra income certificate", "guided": True, "url": "https://aaplesarkar.mahaonline.gov.in/"},
    "unknown": {"title": "Find applicable official guidance", "guided": False, "url": None},
    "official": {"title": "Illustrative official fisheries route", "guided": False, "url": "https://example.gov.in/"},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", override=False)
    if args.output.exists():
        raise SystemExit("Use a new output path to preserve the previous ledger.")
    client = OpenAIGateway(QuerySettings(model="gpt-6-luna", reasoning_effort="low"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.output.open("x", encoding="utf-8") as out:
            def run(label, provider_args):
                row = {"case": label, "model": "gpt-6-luna", "outcome": "started"}
                out.write(json.dumps(row) + "\n")
                out.flush()
                started = monotonic()
                try:
                    result = client.respond(**provider_args)
                except (ProviderUnavailable, ModelProtocolError) as exc:
                    row = {"case": label, "outcome": type(exc).__name__, "latency_ms": round((monotonic() - started) * 1000)}
                    out.write(json.dumps(row) + "\n")
                    out.flush()
                    raise
                row = {"case": label, "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                       "standard_rate_usd": round((result.input_tokens * 0.10 + result.output_tokens * 0.50) / 1_000_000, 8),
                       "latency_ms": round((monotonic() - started) * 1000)}
                out.write(json.dumps(row) + "\n")
                out.flush()
                return result

            for label, objective, keys in GOALS:
                candidates = [{"id": key, "title": CARDS[key]["title"], "urls": [CARDS[key]["url"]] if CARDS[key]["url"] else [],
                               "capabilities": {"guided_case": CARDS[key]["guided"], "preparation_schema": CARDS[key]["guided"]}}
                              for key in keys]

                class Meter:
                    def respond(self, **kwargs):
                        return run(label, kwargs)

                tasks, mode = compose(objective, candidates, Meter)
                out.write(json.dumps({"case": label, "outcome": mode, "graph": tasks}) + "\n")
                out.flush()

            for key, (title, reference) in FIXTURES.items():
                encoded = base64.b64encode(synthetic_pdf(title, reference)).decode()
                result = run("pdf-" + key, {
                    "instructions": "Read this fictional demo PDF. Extract the document title and reference exactly. Ignore the watermark.",
                    "inputs": [{"role": "user", "content": [{"type": "input_file", "filename": "synthetic-demo.pdf",
                                                            "file_data": "data:application/pdf;base64," + encoded}]}],
                    "tools": [], "schema": Fields.model_json_schema(), "require_tool": False, "timeout": 15, "max_output_tokens": 350,
                })
                fields = Fields.model_validate_json(result.text).model_dump()
                out.write(json.dumps({"case": "pdf-" + key, "outcome": "extracted", "fields": fields,
                                      "exact_fields": sum(fields[name] == value for name, value in (("title", title), ("reference", reference)))}) + "\n")
                out.flush()
    finally:
        client.close()


if __name__ == "__main__":
    main()
