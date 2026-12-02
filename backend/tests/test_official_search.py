from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.llm.gateway import ModelReply, OpenAIGateway, ProviderUnavailable, QuerySettings
from app.query.api import create_query_router
from app.query.official import resolve_official


SOURCE = "https://example.gov.in/public-service"


def provider_reply(text="ANSWER\nContact the local office for the application form.", *, url=SOURCE, consulted=SOURCE):
    return ModelReply(output=[
        {"type": "web_search_call", "status": "completed", "action": {"sources": [{"url": consulted}]}},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text,
            "annotations": [{"type": "url_citation", "url": url, "title": "Public service page", "start_index": 7, "end_index": 20}]}]},
    ], input_tokens=120, output_tokens=35)


def test_native_citations_have_live_provenance_and_wrap_each_paragraph():
    result = resolve_official("Where is the public form?", None, Mock(return_value=provider_reply()), timeout=5)
    assert result["status"] == "answered"
    assert result["answer_blocks"][0]["citation_numbers"] == [1]
    assert result["citations"][0]["retrieved_at"]
    assert "verified_at" not in result["citations"][0]
    assert result["usage"]["tool_calls"] == 1


def test_provider_markdown_citation_is_rendered_only_through_validated_metadata():
    reply = provider_reply(f"ANSWER\nUse the public service page. ([source]({SOURCE}))")
    result = resolve_official("Where is the public form?", None, Mock(return_value=reply), timeout=5)
    assert result["answer"] == "Use the public service page."
    assert result["answer_blocks"][0]["citation_numbers"] == [1]
    unrelated = provider_reply("ANSWER\nGo to [another site](https://evil.example/).")
    assert resolve_official("Where is the form?", None, Mock(return_value=unrelated), timeout=5)["status"] == "abstained"


def test_unverified_and_uncited_paragraphs_fail_closed():
    for reply in (provider_reply(url="https://example.gov.in.evil.example/path"),
                  provider_reply(consulted="https://elsewhere.gov.in/form"),
                  provider_reply(url="https://evil.example@example.gov.in/path"),
                  provider_reply(text="ANSWER\nContact the local office.\n\nThe fee is INR 3,000."),
                  provider_reply(text="UNVERIFIED")):
        result = resolve_official("Which form?", None, Mock(return_value=reply), timeout=5)
        assert result["status"] == "abstained"
        assert not result["citations"]


def test_ambiguity_privacy_and_provider_failure():
    search = Mock(return_value=provider_reply(text="CLARIFY\nWhich state are you applying in?"))
    assert resolve_official("Which district office?", None, search, timeout=5)["status"] == "clarification"
    search.reset_mock()
    assert resolve_official("Which office?", "Application ID: AB-123", search, timeout=5)["status"] == "abstained"
    search.assert_not_called()
    search.side_effect = ProviderUnavailable("private provider details")
    result = resolve_official("Which office?", None, search, timeout=5)
    assert "temporarily unavailable" in result["answer"]
    assert "private provider details" not in result["answer"]


def test_hosted_search_request_is_bounded_and_does_not_store_provider_state():
    client = Mock()
    client.with_options.return_value = client
    client.responses.create.return_value = SimpleNamespace(status="completed", output=[], usage=None)
    gateway = OpenAIGateway(QuerySettings(), client=client)
    gateway.search_official("public question", instructions="search official websites", timeout=2)
    sent = client.responses.create.call_args.kwargs
    assert sent["store"] is False and sent["max_tool_calls"] == 2
    assert sent["tools"][0]["filters"]["allowed_domains"] == ["gov.in", "nic.in"]
    assert sent["include"] == ["web_search_call.action.sources"]
    client.with_options.assert_called_once_with(timeout=2, max_retries=0)


def test_auto_routing_and_isolation_from_bound_case_inputs():
    gateway = Mock()
    gateway.search_official.return_value = provider_reply()
    corpus = SimpleNamespace(services={}, snapshot=lambda: {})
    runtime = SimpleNamespace(corpus=corpus, settings=QuerySettings(), get_gateway=lambda: gateway, get_workflow=Mock())
    accounts = Mock()
    case_store = Mock()
    app = FastAPI()
    app.include_router(create_query_router(runtime, SimpleNamespace(store=case_store), accounts=accounts))
    with patch.dict(os.environ, {"LOKSETU_LIVE_SEARCH": "1"}), TestClient(app) as client:
        response = client.post("/query", json={"message": "Which office issues birth certificates?", "mode": "auto"})
        assert response.status_code == 200 and response.json()["source_mode"] == "live_official"
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["session_id"] is None
        assert json.loads(gateway.search_official.call_args.args[0])["question"] == "Which office issues birth certificates?"
        accounts.require.assert_called_once()
        runtime.get_workflow.assert_not_called()
        accounts.query_session.assert_not_called()
        assert client.post("/query", json={"message": "Which office?", "mode": "official", "case_id": "case-" + "1" * 32}).status_code == 422
        case_store.get.assert_not_called()
        assert gateway.search_official.call_count == 1
