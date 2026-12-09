import json

import pytest

from smartops.agent import _parse, diagnose, validate
from smartops.diagnosis_cache import DiagnosisCache
from tests.test_incidents import incident_and_tools


@pytest.mark.parametrize("arguments", [None, [], 42, "text"])
def test_tool_arguments_are_reported_to_the_model(arguments):
    _, tools = incident_and_tools()
    assert "erreur" in tools.call("lire_mesures", arguments)


@pytest.mark.parametrize("value", ["oops", [], {}, float("inf")])
def test_invalid_window_is_a_tool_error_not_a_failed_investigation(value):
    _, tools = incident_and_tools()
    assert "erreur" in tools.call("lire_mesures", {"indicateur": "cpu_r", "avant": value})


@pytest.mark.parametrize("prefix", ["<think>Compare {unknown} first.</think>",
                                    '{"reasoning": {"step": 1}} Explanation:',
                                    "Reasoning {invalid braces} before the result:"])
def test_parser_extracts_the_final_diagnostic_without_selecting_nested_objects(prefix):
    result = {"resume": "Diagnostic", "hypotheses": [{"cause": "Hypothesis", "indicateurs": ["cpu_r"]}]}
    assert _parse(prefix + "\n```json\n" + json.dumps(result) + "\n```") == result


@pytest.mark.parametrize("answer", [None, [], {"resume": {}}, {"resume": "ok", "hypotheses": None},
                                    {"resume": "ok", "hypotheses": [None]}, {"resume": "ok", "verifications": {}}])
def test_validator_rejects_incompatible_json_types(answer):
    incident, _ = incident_and_tools()
    with pytest.raises(ValueError):
        validate(answer, incident)


def test_bad_arguments_can_be_corrected_in_the_same_investigation():
    incident, tools = incident_and_tools()
    seen = []

    def model(messages, specs):
        seen.append(messages[-1])
        if len(seen) <= 2:
            arguments = "null" if len(seen) == 1 else json.dumps({"indicateur": "cpu_r", "avant": "oops"})
            return {"tool_calls": [{"id": str(len(seen)), "function": {"name": "lire_mesures", "arguments": arguments}}]}
        return {"content": json.dumps({"resume": "Hypothèse à confirmer."})}

    assert diagnose(incident, tools, model)["mode"] == "agent"
    assert all("erreur" in json.loads(message["content"]) for message in seen[1:])


def test_tspulse_global_threshold_has_its_own_score_definition():
    _, tools = incident_and_tools()
    tools.references["cpu_r"].update(detector_version="tspulse-v1", global_threshold=3., error_scale=.02)
    result = tools.measures("cpu_r", 20)
    assert result["seuil_detection_global"] == 3.
    assert result["echelle_erreur_reference"] == .02
    assert "Maximum" in result["definition_score_detection"]
    assert "seuil_en_echelles" not in result


def test_fifo_cache_evicts_one_old_entry_and_preserves_other_results():
    cache = DiagnosisCache(capacity=2)
    cache.put("a", {"value": 1})
    cache.put("b", {"value": 2})
    assert cache.get("a") == {"value": 1}
    cache.put("c", {"value": 3})
    assert cache.get("a") is None
    assert cache.get("b") == {"value": 2} and len(cache) == 2
    cache.put("b", {"value": 4})
    assert cache.get("c") == {"value": 3} and len(cache) == 2
