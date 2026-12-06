"""Diagnostic agent: an LLM that investigates one incident with read-only tools.

The agent talks to any OpenAI-compatible chat endpoint (Groq, Gemini, OpenRouter, Ollama…).
It may only cite indicators of the incident and checks of the catalogue; anything else is
dropped. Without a configured model, or when the call fails, a deterministic rule-based
diagnosis is returned instead, and the response says which mode produced it.
"""
import json
import logging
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

SYSTEM = """Tu es l’agent de diagnostic de SmartOps, une console de supervision de serveurs.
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
        if feature not in self.allowed or feature not in self.metrics.columns:
            return {"erreur": "Indicateur inconnu pour cette machine."}
        before = int(min(max(int(before or 200), 10), MAX_WINDOW))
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
        return {"indicateur": feature, "libelle": reference.get("label"), "ressource": reference.get("group"),
                "reference_mediane": reference.get("center"), "seuil_en_echelles": reference.get("threshold"),
                "avant_incident": stats(prior), "pendant_incident": stats(during)}


def rule_diagnosis(incident):
    top = incident["indicators"][:3]
    return {"mode": "regles", "model": None,
            "resume": incident["explanation"],
            "hypotheses": [{"cause": incident["signature"]["title"], "indicateurs": [i["feature_id"] for i in top],
                            "confiance": "faible"}],
            "verifications": [c["id"] for c in incident["checks"]],
            "limites": "Diagnostic par règles : aucun modèle de langage n’est configuré ou disponible."}


def validate(answer, incident):
    """Keep only grounded content; raise if the answer is unusable."""
    indicators = {i["feature_id"] for i in incident["indicators"]}
    summary = str(answer.get("resume", "")).strip()
    if not summary:
        raise ValueError("empty summary")
    hypotheses = []
    for item in answer.get("hypotheses", [])[:4]:
        cited = [f for f in item.get("indicateurs", []) if f in indicators]
        confidence = item.get("confiance") if item.get("confiance") in CONFIDENCE else "faible"
        if str(item.get("cause", "")).strip() and cited:
            hypotheses.append({"cause": str(item["cause"]).strip()[:300], "indicateurs": cited, "confiance": confidence})
    checks = [c for c in answer.get("verifications", []) if c in CHECKS][:5]
    if not checks:
        checks = [c["id"] for c in incident["checks"]]
    return {"resume": summary[:800], "hypotheses": hypotheses, "verifications": checks,
            "limites": str(answer.get("limites", "")).strip()[:300]
            or "Hypothèses issues de mesures normalisées, sans journaux : à confirmer sur la machine."}


def _parse(content):
    content = (content or "").strip()
    if content.startswith("```"):
        content = content.strip("`").removeprefix("json").strip()
    start, end = content.find("{"), content.rfind("}")
    return json.loads(content[start:end + 1])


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

    def __call__(self, messages, tools):
        body = json.dumps({"model": self.model, "messages": messages, "tools": tools, "temperature": 0.1}).encode()
        # Some providers (Groq behind Cloudflare) reject urllib's default User-Agent with 403 / 1010.
        headers = {"Content-Type": "application/json", "User-Agent": "SmartOps-Agent/0.1"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            request = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read())["choices"][0]["message"]
            except urllib.error.HTTPError as error:
                # Free tiers limit tokens per minute; a multi-step diagnosis often hits it briefly.
                if error.code != 429 or attempt == MAX_RATE_LIMIT_RETRIES:
                    raise
                time.sleep(_retry_delay(error.headers.get("retry-after"), attempt))


def diagnose(incident, toolbox, client=None, model_name=None):
    """Run the tool loop; fall back to rules on any failure. Never raises for model errors."""
    if client is None:
        return rule_diagnosis(incident)
    started = time.monotonic()
    context = {key: incident[key] for key in ("id", "status", "start_index", "end_index", "severity", "resources", "explanation")}
    context["indicateurs"] = [{k: i[k] for k in ("feature_id", "label", "resource", "severity_ratio")} for i in incident["indicators"][:12]]
    context["signature_regles"] = incident["signature"]
    prompt = "Incident à diagnostiquer :\n" + json.dumps(context, ensure_ascii=False)
    for attempt in range(MODEL_ATTEMPTS):
        calls = []
        try:
            result = _investigate(prompt, incident, toolbox, client, calls)
            return {"mode": "agent", "model": model_name, **result, "outils_utilises": calls,
                    "duree_s": round(time.monotonic() - started, 2)}
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            code = getattr(error, "code", None)
            logger.warning("LLM diagnosis attempt %d failed: %s%s", attempt + 1, type(error).__name__,
                           f" {code}" if code else "")
            # Malformed model output (bad JSON, misnamed tool -> HTTP 400) is worth one fresh attempt;
            # network, authentication or quota errors are not.
            model_error = isinstance(error, (ValueError, KeyError, TypeError, AttributeError)) or code == 400
            if not model_error:
                break
    fallback = rule_diagnosis(incident)
    fallback["limites"] = "Le modèle de langage n’a pas répondu correctement ; diagnostic par règles."
    return fallback


def _investigate(prompt, incident, toolbox, client, calls):
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
    for _ in range(MAX_STEPS):
        message = client(messages, TOOLS)
        requested = message.get("tool_calls") or []
        if not requested:
            return validate(_parse(message.get("content")), incident)
        messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": requested})
        for call in requested:
            name = call["function"]["name"]
            try:
                arguments = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                arguments = {}
            calls.append(name)
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(toolbox.call(name, arguments), ensure_ascii=False)})
    raise ValueError("too many steps")


def client_from_settings(settings):
    if not settings.llm_base_url or not settings.llm_model:
        return None
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    return OpenAICompatibleClient(settings.llm_base_url, settings.llm_model, key, settings.llm_timeout)
