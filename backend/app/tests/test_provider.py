import json

import httpx

from app.schemas import QuoteFacts
from app.services.extraction.provider import HostedJSONExtractor


def test_hosted_adapter_redacts_and_reports_missing_usage(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://extractor.example.invalid/v1")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    original = httpx.Client
    captured = []

    def respond(request):
        body = json.loads(request.content)
        captured.append(body)
        facts = QuoteFacts(food_amount="260.00", evidence_available=True, receipt_available=True)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": facts.model_dump_json()}}]}
        )

    monkeypatch.setattr(
        "app.services.extraction.provider.httpx.Client",
        lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs),
    )
    facts, metrics = HostedJSONExtractor().extract(
        "Food subtotal: $260.00\nPassword: PRIVATE-DEMO-SECRET"
    )
    assert "PRIVATE-DEMO-SECRET" not in json.dumps(captured)
    assert "[REDACTED SENSITIVE FIELD]" in captured[0]["messages"][1]["content"]
    assert facts.evidence_available is False and facts.receipt_available is None
    assert metrics["llm_calls"] == 1 and metrics["llm_tokens"] is None
    assert metrics["llm_latency_ms"] > 0
    assert "tools" not in captured[0]


def test_failed_hosted_attempt_preserves_facts_and_counts(client, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    before = client.get("/api/events/1").json()
    response = client.post("/api/events/1/extract?document_id=2&provider=hosted")
    assert response.status_code == 503
    after = client.get("/api/events/1").json()
    assert after["facts"] == before["facts"]
    assert after["llm_calls"] == before["llm_calls"] + 1
    assert after["analysis"]["telemetry"]["llm_calls"] == 0
