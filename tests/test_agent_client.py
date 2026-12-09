import io
import json
import urllib.error

import pytest

from smartops import agent


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def answer():
    return Response(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())


def rate_limited(url):
    return urllib.error.HTTPError(url, 429, "Too Many Requests", {"retry-after": "0.01"}, io.BytesIO(b""))


def test_client_sends_a_user_agent_and_retries_rate_limits(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request)
        if len(calls) < 3:
            raise rate_limited(request.full_url)
        return answer()

    monkeypatch.setattr(agent.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(agent.time, "sleep", lambda seconds: None)
    client = agent.OpenAICompatibleClient("https://example.test/v1", "model", "key")
    assert client([], []) == {"content": "{}"}
    assert len(calls) == 3
    # Providers behind Cloudflare reject urllib's default agent (403 / 1010).
    assert calls[0].get_header("User-agent") == "AnomalIA-Agent/0.1"


def test_client_gives_up_after_bounded_retries_and_other_errors_are_not_retried(monkeypatch):
    calls = []

    def always_limited(request, timeout):
        calls.append(request)
        raise rate_limited(request.full_url)

    monkeypatch.setattr(agent.urllib.request, "urlopen", always_limited)
    monkeypatch.setattr(agent.time, "sleep", lambda seconds: None)
    client = agent.OpenAICompatibleClient("https://example.test/v1", "model")
    with pytest.raises(urllib.error.HTTPError):
        client([], [])
    assert len(calls) == agent.MAX_RATE_LIMIT_RETRIES + 1

    calls.clear()

    def forbidden(request, timeout):
        calls.append(request)
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(b""))

    monkeypatch.setattr(agent.urllib.request, "urlopen", forbidden)
    with pytest.raises(urllib.error.HTTPError):
        client([], [])
    assert len(calls) == 1


def test_retry_delay_honours_header_and_is_bounded():
    assert agent._retry_delay("3", 0) == 3
    assert agent._retry_delay("999", 0) == agent.MAX_RETRY_DELAY
    assert agent._retry_delay(None, 1) == 4


def test_rate_limit_waits_share_the_remaining_diagnosis_budget(monkeypatch):
    clock, timeouts, waits = [0.], [], []
    monkeypatch.setattr(agent.time, "monotonic", lambda: clock[0])

    def urlopen(request, timeout):
        timeouts.append(timeout)
        clock[0] += 2
        raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {"retry-after": "3"}, io.BytesIO(b""))

    def sleep(seconds):
        waits.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(agent.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(agent.time, "sleep", sleep)
    client = agent.OpenAICompatibleClient("https://example.test/v1", "model")
    with pytest.raises(TimeoutError):
        client([], [], timeout=7.)
    assert timeouts == [7., 2.]
    assert waits == [3.]


def incident():
    return {"id": "i", "status": "recovered", "start_index": 10, "end_index": 20, "severity": "mineure",
            "resources": ["cpu"], "explanation": "Charge CPU", "signature": {"id": "cpu", "title": "Charge CPU"},
            "indicators": [{"feature_id": "cpu_r", "label": "CPU", "resource": "cpu", "severity_ratio": 1.2}],
            "checks": [{"id": "CPU-1", "text": "Vérifier"}]}


class NoTools:
    def call(self, name, arguments):
        return {}


def test_malformed_model_output_gets_one_fresh_attempt():
    replies = iter([{"content": "pas du JSON"},
                    {"content": json.dumps({"resume": "Hausse CPU.", "hypotheses": [
                        {"cause": "Tâche planifiée", "indicateurs": ["cpu_r"], "confiance": "moyenne"}]})}])
    result = agent.diagnose(incident(), NoTools(), client=lambda messages, tools: next(replies), model_name="m")
    assert result["mode"] == "agent" and result["hypotheses"][0]["indicateurs"] == ["cpu_r"]


def test_network_errors_are_not_retried_and_fall_back_to_rules():
    calls = []

    def down(messages, tools):
        calls.append(1)
        raise urllib.error.URLError("down")

    assert agent.diagnose(incident(), NoTools(), client=down)["mode"] == "regles"
    assert len(calls) == 1
