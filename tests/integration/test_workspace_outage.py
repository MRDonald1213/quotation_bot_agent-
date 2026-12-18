"""Exercise workspace errors at the provider boundary without using a real key."""
import httpx2
import pytest

from freight_agent.config import Settings
from freight_agent.domain.conversation import AssistantQuestion
from freight_agent.services import conversation


@pytest.mark.parametrize("status", [401, 403, 429, 500, "timeout", "malformed"])
@pytest.mark.parametrize("question,language,marker", [
    ("Зачем нужен экспедитор?", "ru", "ИИ"),
    ("What does a forwarder do?", "en", "AI"),
    ("Ekspeditor nə edir?", "az", "Süni intellekt"),
])
def test_provider_failure_is_not_a_clarification(monkeypatch, caplog, status, question, language, marker):
    calls = []
    async def send(self, request, **kwargs):
        calls.append(request.url.host)
        if status == "timeout":
            raise httpx2.ReadTimeout("PRIVATE_ERROR", request=request)
        if status == "malformed":
            return httpx2.Response(200, request=request, json={
                "id": "test", "created": 1, "model": "fake", "object": "chat.completion",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "PRIVATE_ERROR"}}],
            })
        return httpx2.Response(status, request=request, json={"error": {"message": "PRIVATE_ERROR"}})

    monkeypatch.setattr(httpx2.AsyncClient, "send", send)
    settings = Settings(_env_file=None, LLM_API_KEY="private-key", LLM_BASE_URL="https://unit.invalid/v1", LLM_MODEL="fake")
    result = conversation.handle(settings, AssistantQuestion(question=question), {})
    assert calls == ["unit.invalid"]
    assert result["topic"] == "unavailable" and marker in result["answer"]
    assert result["language"] == language
    assert not result.get("open") and not result.get("draft")
    assert "workspace_model_failed" in caplog.text
    for private in ("PRIVATE_ERROR", "private-key", question):
        assert private not in caplog.text + str(result)
