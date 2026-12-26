import json

import pytest

from app import logs


@pytest.fixture
def sent(monkeypatch):
    sent = []

    class Done:
        def close(self):
            pass

    def answer(request, timeout):
        sent.append(request)
        return Done()

    monkeypatch.setattr(logs.urllib.request, "urlopen", answer)
    return sent


@pytest.fixture
def sender(monkeypatch):
    monkeypatch.setattr(logs.Sender, "EVERY", 3600)  # only sends when the test asks
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://grafana.test/otlp")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", "Authorization=Basic%20abc==")
    return logs.sender()


def test_lines_reach_grafana_with_their_level(sender, sent):
    sender.add("api", "Traceback (most recent call last):")
    sender.add("api", "ValueError: something broke")
    sender.add("scan-worker", "INFO scan-worker Waiting for scans")
    sender.flush()
    [request] = sent
    assert request.full_url == "https://grafana.test/otlp/v1/logs"
    assert request.get_header("Authorization") == "Basic abc=="
    records = json.loads(request.data)["resourceLogs"][0]["scopeLogs"][0]["logRecords"]
    assert [record["severityText"] for record in records] == ["ERROR", "ERROR", "INFO"]


def test_losing_grafana_does_not_stop_the_app(sender, monkeypatch):
    def broken(*_, **__):
        raise OSError("no answer")

    monkeypatch.setattr(logs.urllib.request, "urlopen", broken)
    for number in range(6000):  # more than fits
        sender.add("api", f"INFO request {number}")
    sender.flush()


def test_nothing_is_sent_without_an_address(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert logs.sender() is None
