import pytest

from smartops.incidents import CHECKS, CONFIG, group_alerts, rank_indicators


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
