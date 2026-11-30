import json
import urllib.error

import numpy as np
import pandas as pd
import pytest

from smartops.agent import Toolbox, diagnose, validate
from smartops.incidents import CHECKS, CONFIG, group_alerts, rank_indicators
from tests.test_postgres import database  # noqa: F401  (pytest fixture)


def alert(identifier, feature, resource, start, detected, end, peak, threshold=6., status="recovered", contributors=None):
    evidence = {"threshold": threshold}
    if contributors:
        evidence["contributors"] = contributors
    return {"id": identifier, "feature_id": feature, "feature_label": feature.upper(), "resource": resource,
            "status": status, "start_index": start, "detected_index": detected, "last_anomalous_index": end,
            "closed_index": None if status == "active" else end + 5, "peak_score": peak, "evidence": evidence}


def test_overlapping_and_close_alerts_form_one_incident_far_ones_do_not():
    alerts = [alert("a", "cpu_r", "cpu", 100, 102, 120, 12),
              alert("b", "load_1", "cpu", 110, 112, 130, 30),
              alert("c", "si", "memory", 130 + 5 + CONFIG["merge_gap"], 170, 180, 9),
              alert("d", "disk_wa", "disk", 1000, 1002, 1010, 7)]
    incidents = group_alerts(alerts)
    assert [i["alert_count"] for i in incidents] == [3, 1]
    first = incidents[0]
    assert first["id"] == "a" and first["start_index"] == 100 and first["end_index"] == 185
    assert first["corroborated"] and not incidents[1]["corroborated"]
    # load_1 reached 5x its threshold: it must lead the ranking.
    assert [i["feature_id"] for i in first["indicators"]] == ["load_1", "cpu_r", "si"]
    assert first["signature"]["id"] == "swap-pressure"
    assert first["severity"] == "critique"
    assert all(c["id"] in CHECKS for c in first["checks"])
    assert "ne prouvent pas" in first["explanation"]


def test_group_is_order_independent_and_active_status_propagates():
    alerts = [alert("x", "retransegs", "network", 10, 12, 40, 8, status="active"),
              alert("y", "tcp_timeouts", "network", 15, 18, 30, 7)]
    assert group_alerts(alerts) == group_alerts(list(reversed(alerts)))
    incident = group_alerts(alerts)[0]
    assert incident["status"] == "active" and incident["end_index"] == 40
    assert incident["signature"]["id"] == "tcp-degradation"


def test_combined_alerts_credit_their_contributors():
    contributors = [{"feature_id": "disk_wa", "label": "Attente", "resource": "disk", "contribution": 3.},
                    {"feature_id": "cpu_r", "label": "CPU", "resource": "cpu", "contribution": 1.}]
    ranking = rank_indicators([alert("p", "disk_wa", "disk", 0, 3, 9, 4., threshold=1., contributors=contributors)])
    assert [i["feature_id"] for i in ranking] == ["disk_wa", "cpu_r"]
    assert ranking[1]["severity_ratio"] == pytest.approx(1.)


def incident_and_tools(cursor=60):
    incident = group_alerts([alert("a", "cpu_r", "cpu", 40, 42, 55, 20), alert("b", "load_1", "cpu", 41, 43, 50, 9)])[0]
    metrics = pd.DataFrame({"sample_index": range(100), "cpu_r": np.r_[np.full(40, .2), np.full(60, .9)],
                            "load_1": np.full(100, .3)})
    references = {"cpu_r": {"label": "CPU", "group": "cpu", "center": .2, "threshold": 6.},
                  "load_1": {"label": "Load", "group": "cpu", "center": .3, "threshold": 6.}}
    return incident, Toolbox(incident, metrics, cursor, [], references)


def test_toolbox_reads_only_past_values_of_known_indicators():
    incident, tools = incident_and_tools(cursor=50)
    result = tools.call("lire_mesures", {"indicateur": "cpu_r", "avant": 20})
    assert result["avant_incident"]["moyenne"] == pytest.approx(.2)
    assert result["pendant_incident"]["n"] == 11  # indices 40..50, never beyond the cursor
    assert "erreur" in tools.call("lire_mesures", {"indicateur": "label"})
    assert "erreur" in tools.call("outil_inconnu", {})


def test_without_model_the_rules_answer():
    incident, tools = incident_and_tools()
    result = diagnose(incident, tools, client=None)
    assert result["mode"] == "regles"
    assert result["verifications"] == [c["id"] for c in incident["checks"]]


def test_agent_uses_tools_then_answers_and_ungrounded_content_is_dropped():
    incident, tools = incident_and_tools()
    seen = []

    def fake_llm(messages, tool_specs):
        seen.append(messages[-1])
        if len(seen) == 1:
            return {"content": None, "tool_calls": [{"id": "1", "type": "function", "function": {
                "name": "lire_mesures", "arguments": json.dumps({"indicateur": "cpu_r"})}}]}
        assert messages[-1]["role"] == "tool" and "pendant_incident" in messages[-1]["content"]
        return {"content": "```json\n" + json.dumps({
            "resume": "Le CPU passe de 0,2 à 0,9.",
            "hypotheses": [{"cause": "Pic de calcul", "indicateurs": ["cpu_r", "inventé"], "confiance": "moyenne"},
                           {"cause": "Sans preuve", "indicateurs": ["inconnu"], "confiance": "élevée"}],
            "verifications": ["CPU-1", "XXX-9"], "limites": "Pas de journaux."}) + "\n```"}

    result = diagnose(incident, tools, client=fake_llm, model_name="test-model")
    assert result["mode"] == "agent" and result["model"] == "test-model"
    assert result["outils_utilises"] == ["lire_mesures"]
    assert result["hypotheses"] == [{"cause": "Pic de calcul", "indicateurs": ["cpu_r"], "confiance": "moyenne"}]
    assert result["verifications"] == ["CPU-1"]


@pytest.mark.parametrize("failure", [urllib.error.URLError("down"), TimeoutError(), ValueError("bad json")])
def test_model_failures_fall_back_to_rules(failure):
    incident, tools = incident_and_tools()

    def broken(messages, tool_specs):
        raise failure

    result = diagnose(incident, tools, client=broken)
    assert result["mode"] == "regles" and "n’a pas répondu" in result["limites"]


def test_endless_tool_calls_are_bounded():
    incident, tools = incident_and_tools()
    loop = {"content": None, "tool_calls": [{"id": "1", "function": {"name": "catalogue_verifications", "arguments": "{}"}}]}
    assert diagnose(incident, tools, client=lambda m, t: loop)["mode"] == "regles"


def test_validation_rejects_empty_answers():
    incident, _ = incident_and_tools()
    with pytest.raises(ValueError):
        validate({"resume": "  "}, incident)


@pytest.mark.integration
def test_incident_and_diagnosis_endpoints_follow_the_cursor(database, tmp_path):
    from uuid import uuid4
    from fastapi.testclient import TestClient
    from smartops.api import create_app
    from tests.fixtures.session import build_session
    engine, _ = database
    scenario = build_session(tmp_path)
    file = tmp_path / scenario["id"] / "metrics.parquet"
    frame = pd.read_parquet(file)
    frame.cpu_r = .2
    frame.loc[3:7, "cpu_r"] = .9
    frame.to_parquet(file, index=False)
    now = [0.]
    answers = []

    def fake_llm(messages, tool_specs):
        answers.append(messages)
        return {"content": json.dumps({"resume": "Hausse du CPU.", "hypotheses": [
            {"cause": "Pic de calcul", "indicateurs": ["cpu_r"], "confiance": "moyenne"}],
            "verifications": ["CPU-1"], "limites": "Sans journaux."})}

    fake_llm.model = "fake"
    app = create_app(engine=engine, monitoring_dir=tmp_path, worker_enabled=False, monotonic=lambda: now[0], llm_client=fake_llm)
    with TestClient(app) as client:
        run = client.post("/api/v1/runs", json={"request_id": str(uuid4()), "scenario_id": scenario["id"], "speed": 1}).json()
        url = f"/api/v1/runs/{run['id']}"
        assert client.post(url + "/commands", json={"command_id": str(uuid4()), "action": "start"}).status_code == 200
        assert client.get(url + "/incidents").json()["total"] == 0
        now[0] = 5
        app.state.replay.tick()
        page = client.get(url + "/incidents").json()
        assert page["total"] == page["active_count"] == 1 and page["alert_count"] == 1
        incident = page["items"][0]
        assert incident["end_index"] <= page["cursor_index"] and incident["indicators"][0]["feature_id"] == "cpu_r"
        assert client.get(url + "/incidents?corroborated=true").json()["total"] == 0
        result = client.post(f"{url}/incidents/{incident['id']}/diagnosis").json()
        assert result["mode"] == "agent" and result["model"] == "fake" and result["checks"]["CPU-1"]
        client.post(f"{url}/incidents/{incident['id']}/diagnosis")
        assert len(answers) == 1  # identical incident state is served from cache
        missing = client.post(f"{url}/incidents/{uuid4()}/diagnosis")
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "INCIDENT_NOT_FOUND"
