"""Diagnostic agent: an LLM that investigates one incident with read-only tools.

The agent talks to any OpenAI-compatible chat endpoint (Groq, Gemini, OpenRouter, Ollama…).
It may only cite indicators of the incident and checks of the catalogue; anything else is
dropped. Without a configured model, or when the call fails, a deterministic rule-based
diagnosis is returned instead, and the response says which mode produced it.
"""
import json
import logging
import re
import time
import urllib.error
import urllib.request

import numpy as np

from smartops.incidents import CHECKS, SIGNATURES

logger = logging.getLogger("smartops.agent")
MAX_STEPS = 8
MODEL_ATTEMPTS = 2
MAX_WINDOW = 2000
CONFIDENCE = ("faible", "moyenne", "élevée")

SYSTEM = """Tu es l’agent de diagnostic d’AnomalIA, une console de supervision de serveurs.
Tu examines UN incident détecté sur une machine : des indicateurs normalisés entre 0 et 1
(CPU, mémoire, disque, réseau) ont dépassé leur plage de référence apprise.
Règles strictes :
- Utilise les outils pour regarder les mesures avant de conclure ; tu ne vois que le passé.
- Les données ne contiennent ni journaux, ni noms de processus, ni dates : ne les invente pas.
- Une corrélation n’est pas une cause : formule des hypothèses avec un niveau de confiance.
- Ne cite que des identifiants d’indicateurs présents dans l’incident et des vérifications du catalogue.
Réponds en français, uniquement avec un objet JSON :
{"resume": "2 à 3 phrases", "hypotheses": [{"cause": "...", "indicateurs": ["id"], "confiance": "faible|moyenne|élevée"}],
 "verifications": ["ID du catalogue"], "limites": "1 phrase"}"""

TOOLS = [
    {"type": "function", "function": {
        "name": "lire_mesures",
        "description": "Statistiques d’un indicateur avant et pendant l’incident (valeurs normalisées, observations passées uniquement).",
        "parameters": {"type": "object", "properties": {
            "indicateur": {"type": "string", "description": "Identifiant de l’indicateur, par exemple cpu_r"},
            "avant": {"type": "integer", "description": "Nombre d’observations à examiner avant l’incident (10 à 2000)"}},
            "required": ["indicateur"]}}},
    {"type": "function", "function": {
        "name": "catalogue_verifications",
        "description": "Liste les vérifications opérationnelles disponibles et les signatures connues.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "incidents_precedents",
        "description": "Incidents antérieurs de la même lecture, pour repérer une récurrence.",
        "parameters": {"type": "object", "properties": {}}}},
]


class Toolbox:
    """Read-only tools bound to one incident; data after the confirmed cursor is never read."""

    def __init__(self, incident, metrics, cursor_index, previous, references):
        self.incident, self.metrics, self.cursor = incident, metrics, cursor_index
        self.previous, self.references = previous, references
        self.allowed = {i["feature_id"] for i in incident["indicators"]} | set(references)

    def call(self, name, arguments):
        if not isinstance(arguments, dict):
            return {"erreur": "Les arguments doivent être un objet JSON."}
        if name == "lire_mesures":
            return self.measures(arguments.get("indicateur", ""), arguments.get("avant", 200))
        if name == "catalogue_verifications":
            return {"verifications": CHECKS, "signatures": {s["id"]: s["title"] for s in SIGNATURES}}
        if name == "incidents_precedents":
            return {"incidents": [{"id": p["id"], "signature": p["signature"]["title"], "debut": p["start_index"],
                                   "fin": p["end_index"], "indicateurs": [i["feature_id"] for i in p["indicators"][:5]]}
                                  for p in self.previous[-10:]]}
        return {"erreur": f"Outil inconnu : {name}"}

    def measures(self, feature, before):
        if not isinstance(feature, str) or feature not in self.allowed or feature not in self.metrics.columns:
            return {"erreur": "Indicateur inconnu pour cette machine."}
        try:
            before = int(min(max(int(200 if before is None else before), 10), MAX_WINDOW))
        except (TypeError, ValueError, OverflowError):
            return {"erreur": "Le paramètre avant doit être un nombre entier."}
        start, end = self.incident["start_index"], min(self.incident["end_index"], self.cursor)
        column = self.metrics[feature].to_numpy(dtype=float)
        prior = column[max(0, start - before):start]
        during = column[start:end + 1]

        def stats(values):
            values = values[np.isfinite(values)]
            if not len(values):
                return None
            return {"n": int(len(values)), "moyenne": round(float(values.mean()), 4), "min": round(float(values.min()), 4),
                    "max": round(float(values.max()), 4), "ecart_type": round(float(values.std()), 4)}

        reference = self.references.get(feature, {})
        result = {"indicateur": feature, "libelle": reference.get("label"), "ressource": reference.get("group"),
                "reference_mediane": reference.get("center"),
                "avant_incident": stats(prior), "pendant_incident": stats(during)}
        if reference.get("detector_version") == "tspulse-v1":
            result.update(seuil_detection_global=reference.get("global_threshold"),
                          echelle_erreur_reference=reference.get("error_scale"),
                          definition_score_detection="Maximum des erreurs absolues de prévision divisées par leur échelle de référence.")
        elif reference.get("threshold") is not None:
            result["seuil_en_echelles"] = reference["threshold"]
        return result


def rule_diagnosis(incident):
    top = incident["indicators"][:3]
    return {"mode": "regles", "model": None,
            "resume": incident["explanation"],
            "hypotheses": [{"cause": incident["signature"]["title"], "indicateurs": [i["feature_id"] for i in top],
                            "confiance": "faible"}],
            "verifications": [c["id"] for c in incident["checks"]],
            "limites": "Diagnostic par règles : aucun modèle de langage n’est configuré ou disponible."}


def validate(answer, incident):
    """Validate structure and referenced IDs; free-form prose remains a hypothesis."""
    if not isinstance(answer, dict) or not isinstance(answer.get("resume"), str):
        raise ValueError("expected a JSON object with a text summary")
    indicators = {i["feature_id"] for i in incident["indicators"]}
    summary = str(answer.get("resume", "")).strip()
    if not summary:
        raise ValueError("empty summary")
    hypotheses = []
    supplied_hypotheses = answer.get("hypotheses", [])
    supplied_checks = answer.get("verifications", [])
    if not isinstance(supplied_hypotheses, list) or not isinstance(supplied_checks, list):
        raise ValueError("hypotheses and checks must be arrays")
    for item in supplied_hypotheses[:4]:
        if not isinstance(item, dict) or not isinstance(item.get("indicateurs"), list) or not isinstance(item.get("cause"), str):
            raise ValueError("invalid hypothesis structure")
        cited = [f for f in item["indicateurs"] if isinstance(f, str) and f in indicators]
        confidence = item.get("confiance") if item.get("confiance") in CONFIDENCE else "faible"
        if str(item.get("cause", "")).strip() and cited:
            hypotheses.append({"cause": str(item["cause"]).strip()[:300], "indicateurs": cited, "confiance": confidence})
    checks = [c for c in supplied_checks if isinstance(c, str) and c in CHECKS][:5]
    if not checks:
        checks = [c["id"] for c in incident["checks"]]
    limitations = str(answer.get("limites", "")).strip()[:200]
    # This factual boundary must survive even when a model omits or misstates it.
    boundary = "Mesures normalisées, sans journaux ni processus observés : hypothèses à confirmer sur la machine."
    return {"resume": summary[:800], "hypotheses": hypotheses, "verifications": checks,
            "limites": f"{limitations} {boundary}".strip()}


def _parse(content):
    if not isinstance(content, str):
        raise ValueError("model content must be text")
    content = re.sub(r"<(think|analysis)\b[^>]*>.*?</\1>", "", content, flags=re.S | re.I)
    decoder, cursor, answer = json.JSONDecoder(), 0, None
    while (start := content.find("{", cursor)) != -1:
        try:
            candidate, end = decoder.raw_decode(content, start)
        except json.JSONDecodeError:
            cursor = start + 1
            continue
        cursor = end
        if isinstance(candidate, dict) and "resume" in candidate:
            answer = candidate
    if answer is None:
        raise ValueError("no diagnostic JSON object found")
    return answer


MAX_RATE_LIMIT_RETRIES = 3
MAX_RETRY_DELAY = 20.


def _retry_delay(header, attempt):
    try:
        delay = float(header)
    except (TypeError, ValueError):
        delay = 2. ** (attempt + 1)
    return min(max(delay, .5), MAX_RETRY_DELAY)


class OpenAICompatibleClient:
    def __init__(self, base_url, model, api_key=None, timeout=30.):
        self.url, self.model, self.key, self.timeout = base_url.rstrip("/") + "/chat/completions", model, api_key, timeout

    def __call__(self, messages, tools, *, timeout=None):
        body = json.dumps({"model": self.model, "messages": messages, "tools": tools,
                           "temperature": 0.1, "max_tokens": 768}).encode()
        # Some providers (Groq behind Cloudflare) reject urllib's default User-Agent with 403 / 1010.
        headers = {"Content-Type": "application/json", "User-Agent": "AnomalIA-Agent/0.1"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        deadline = time.monotonic() + timeout if timeout is not None else None
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            remaining = deadline - time.monotonic() if deadline is not None else self.timeout
            if remaining <= 0:
                raise TimeoutError("diagnosis budget exhausted")
            request = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=min(self.timeout, remaining)) as response:
                    return json.loads(response.read())["choices"][0]["message"]
            except urllib.error.HTTPError as error:
                # Free tiers limit tokens per minute; a multi-step diagnosis often hits it briefly.
                if error.code != 429 or attempt == MAX_RATE_LIMIT_RETRIES:
                    raise
                delay = _retry_delay(error.headers.get("retry-after"), attempt)
                if deadline is not None and delay >= deadline - time.monotonic():
                    raise TimeoutError("diagnosis budget exhausted") from error
                time.sleep(delay)


def diagnose(incident, toolbox, client=None, model_name=None, *, budget_seconds=60.):
    """Run the tool loop; fall back to rules on any failure. Never raises for model errors."""
    if client is None:
        return rule_diagnosis(incident)
    started = time.monotonic()
    context = {key: incident[key] for key in ("id", "status", "start_index", "end_index", "severity", "resources", "explanation")}
    context["indicateurs"] = [{k: i[k] for k in ("feature_id", "label", "resource", "severity_ratio")} for i in incident["indicators"][:12]]
    context["signature_regles"] = incident["signature"]
    prompt = "Incident à diagnostiquer :\n" + json.dumps(context, ensure_ascii=False)
    deadline = started + budget_seconds
    for attempt in range(MODEL_ATTEMPTS):
        calls = []
        try:
            result = _investigate(prompt, incident, toolbox, client, calls, deadline)
            return {"mode": "agent", "model": model_name, **result, "outils_utilises": calls,
                    "duree_s": round(time.monotonic() - started, 2)}
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            code = getattr(error, "code", None)
            logger.warning("LLM diagnosis attempt %d failed: %s%s", attempt + 1, type(error).__name__,
                           f" {code}" if code else "")
            # Malformed model output (bad JSON, misnamed tool -> HTTP 400) is worth one fresh attempt;
            # network, authentication or quota errors are not.
            model_error = isinstance(error, (ValueError, KeyError, TypeError, AttributeError, IndexError)) or code == 400
            if not model_error:
                break
    fallback = rule_diagnosis(incident)
    fallback["limites"] = "Le modèle de langage n’a pas répondu correctement ; diagnostic par règles."
    return fallback


def _investigate(prompt, incident, toolbox, client, calls, deadline):
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
    for _ in range(MAX_STEPS):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("diagnosis budget exhausted")
        message = (client(messages, TOOLS, timeout=remaining)
                   if isinstance(client, OpenAICompatibleClient) else client(messages, TOOLS))
        if time.monotonic() >= deadline:
            raise TimeoutError("diagnosis budget exhausted")
        requested = message.get("tool_calls") or []
        if not requested:
            return validate(_parse(message.get("content")), incident)
        messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": requested})
        for call in requested:
            if not isinstance(call, dict) or not isinstance(call.get("function"), dict) or not isinstance(call.get("id"), str):
                raise ValueError("invalid tool call")
            name = call["function"]["name"]
            try:
                arguments = json.loads(call["function"].get("arguments") or "{}")
            except (json.JSONDecodeError, TypeError):
                arguments = None
            calls.append(name)
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(toolbox.call(name, arguments), ensure_ascii=False)})
    raise ValueError("too many steps")


def client_from_settings(settings):
    if not settings.llm_base_url or not settings.llm_model:
        return None
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    return OpenAICompatibleClient(settings.llm_base_url, settings.llm_model, key, settings.llm_timeout)
