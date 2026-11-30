"""Group per-indicator alerts into incidents, rank indicators and attach verifiable checks.

Everything here is deterministic and uses only alert evidence that the detector already
persisted. Labels and interpretation annotations never reach this module.
"""
from math import ceil

VERSION = "incident-grouping-v1"
# Fixed before any incident-level measurement (see config/incident_protocol.json).
CONFIG = {"merge_gap": 30, "major_indicators": 2, "critical_resources": 3,
          "major_ratio": 2.0, "critical_ratio": 4.0, "corroboration_indicators": 2}

RESOURCE_LABELS = {"cpu": "CPU", "memory": "mémoire", "disk": "disque", "network": "réseau"}

# Verification procedures. They describe what an operator can check; SMD provides no logs,
# so none of them is presented as a confirmed cause.
CHECKS = {
    "CPU-1": "Lister les processus les plus consommateurs de CPU sur la période (top, pidstat) et les comparer à une période normale.",
    "CPU-2": "Comparer la charge système (load 1/5/15) au nombre de cœurs pour distinguer une saturation d’un pic bref.",
    "CPU-3": "Vérifier les tâches planifiées, déploiements ou traitements par lots déclenchés au même moment.",
    "MEM-1": "Contrôler la mémoire disponible et l’activité de swap (vmstat, free) ; un swap soutenu indique une pression mémoire.",
    "MEM-2": "Identifier les processus dont la mémoire résidente croît (fuite possible) et consulter les journaux du noyau (OOM killer).",
    "DSK-1": "Mesurer l’attente et la file des entrées-sorties par périphérique (iostat -x) pour confirmer une saturation disque.",
    "DSK-2": "Identifier les processus à l’origine des lectures/écritures (iotop) et vérifier sauvegardes, journaux ou compactions en cours.",
    "DSK-3": "Vérifier l’espace libre et l’état SMART du disque si l’utilisation reste élevée.",
    "NET-1": "Comparer le débit entrant et sortant aux limites de l’interface et rechercher un pic de trafic légitime ou anormal.",
    "NET-2": "Examiner retransmissions, expirations et réinitialisations TCP (ss -s, netstat -s) pour détecter des pertes ou un pair défaillant.",
    "NET-3": "Contrôler les dépassements de file d’écoute et les connexions établies : le service accepte-t-il les connexions assez vite ?",
    "NET-4": "Vérifier les erreurs de tampon UDP et la taille des tampons de réception/émission.",
    "GEN-1": "Consulter les journaux applicatifs et système autour de la première observation de l’incident.",
    "GEN-2": "Vérifier si un changement (déploiement, configuration, maintenance) a été effectué juste avant l’incident.",
}

# Signatures are ordered: the first matching rule wins. Matching uses only feature ids.
SIGNATURES = [
    {"id": "swap-pressure", "title": "Pression mémoire avec swap", "features": {"si", "so"}, "checks": ["MEM-1", "MEM-2", "GEN-1"]},
    {"id": "tcp-degradation", "title": "Dégradation des connexions TCP",
     "features": {"retransegs", "tcp_timeouts", "out_rsts", "in_errs"}, "checks": ["NET-2", "NET-1", "GEN-1"]},
    {"id": "listen-saturation", "title": "Saturation des connexions entrantes",
     "features": {"listen_overflows"}, "checks": ["NET-3", "CPU-1", "GEN-1"]},
    {"id": "udp-buffers", "title": "Erreurs de tampons UDP", "features": {"udp_rcv_buf_errs", "udp_snd_buf_errs"}, "checks": ["NET-4", "NET-1"]},
    {"id": "disk-saturation", "title": "Saturation des entrées-sorties disque",
     "features": {"disk_wa", "disk_q", "disk_svc", "disk_u"}, "checks": ["DSK-1", "DSK-2", "DSK-3"]},
    {"id": "load-and-traffic", "title": "Hausse conjointe de charge et de trafic", "resources": {"cpu", "network"},
     "checks": ["NET-1", "CPU-1", "CPU-3"]},
    {"id": "cpu-load", "title": "Charge CPU anormale", "resources": {"cpu"}, "checks": ["CPU-1", "CPU-2", "CPU-3"]},
    {"id": "memory-usage", "title": "Utilisation mémoire anormale", "resources": {"memory"}, "checks": ["MEM-1", "MEM-2"]},
    {"id": "disk-activity", "title": "Activité disque anormale", "resources": {"disk"}, "checks": ["DSK-2", "DSK-1"]},
    {"id": "network-traffic", "title": "Trafic réseau anormal", "resources": {"network"}, "checks": ["NET-1", "NET-2"]},
]
FALLBACK = {"id": "unclassified", "title": "Écart à examiner", "checks": ["GEN-1", "GEN-2"]}


def _end(alert):
    return alert["closed_index"] if alert.get("closed_index") is not None else alert["last_anomalous_index"]


def _ratio(alert):
    evidence = alert.get("evidence") or {}
    threshold = evidence.get("threshold") or 0
    return alert["peak_score"] / threshold if threshold > 0 else float(alert["peak_score"])


def rank_indicators(alerts):
    """Rank indicators by their strongest normalized deviation within the incident.

    Per-indicator alerts contribute their peak score divided by their own threshold.
    Combined alerts also credit their recorded contributors with their share of the score.
    """
    scores, info = {}, {}

    def credit(feature, label, resource, value):
        info.setdefault(feature, {"feature_id": feature, "label": label, "resource": resource})
        scores[feature] = max(scores.get(feature, 0.), value)

    for alert in alerts:
        ratio = _ratio(alert)
        credit(alert["feature_id"], alert["feature_label"], alert["resource"], ratio)
        contributors = (alert.get("evidence") or {}).get("contributors") or []
        total = sum(max(c.get("contribution", 0.), 0.) for c in contributors)
        for contributor in contributors:
            if total > 0:
                credit(contributor["feature_id"], contributor["label"], contributor["resource"],
                       ratio * max(contributor.get("contribution", 0.), 0.) / total)
    ranked = sorted(info.values(), key=lambda item: (-scores[item["feature_id"]], item["feature_id"]))
    return [{**item, "severity_ratio": round(scores[item["feature_id"]], 3)} for item in ranked]


def classify(indicators):
    """Return the first signature matching the leading indicators of the incident."""
    leading = indicators[:max(3, ceil(len(indicators) / 2))]
    features = {item["feature_id"] for item in leading}
    resources = {item["resource"] for item in leading}
    for signature in SIGNATURES:
        if "features" in signature and signature["features"] & features:
            return signature
        if "resources" in signature and signature["resources"] <= resources:
            return signature
    return FALLBACK


def _severity(indicators, resources, top_ratio):
    if len(resources) >= CONFIG["critical_resources"] or top_ratio >= CONFIG["critical_ratio"]:
        return "critique"
    if len(indicators) >= CONFIG["major_indicators"] or top_ratio >= CONFIG["major_ratio"]:
        return "majeure"
    return "mineure"


def explain(incident):
    top = incident["indicators"][0]
    names = ", ".join(RESOURCE_LABELS.get(r, r) for r in incident["resources"])
    others = len(incident["indicators"]) - 1
    duration = incident["end_index"] - incident["start_index"] + 1
    text = (f"{incident['signature']['title']} : {len(incident['indicators'])} indicateur(s) en écart "
            f"({names}) sur {duration} observations, de #{incident['start_index']} à #{incident['end_index']}. "
            f"Indicateur principal : {top['label']}, à {top['severity_ratio']:.1f} fois son seuil")
    text += f", suivi de {others} autre(s)." if others else "."
    return text + " Hypothèse à vérifier : ces écarts ne prouvent pas une cause de panne."


def build(alerts):
    indicators = rank_indicators(alerts)
    resources = sorted({i["resource"] for i in indicators},
                       key=lambda r: -max(i["severity_ratio"] for i in indicators if i["resource"] == r))
    first = min(alerts, key=lambda a: (a["detected_index"], a["id"]))
    signature = classify(indicators)
    alerting = {a["feature_id"] for a in alerts}
    incident = {
        "id": first["id"], "version": VERSION,
        "status": "active" if any(a["status"] == "active" for a in alerts) else "closed",
        "start_index": min(a["start_index"] for a in alerts),
        "detected_index": first["detected_index"],
        "end_index": max(_end(a) for a in alerts),
        "alert_count": len(alerts), "alert_ids": [a["id"] for a in sorted(alerts, key=lambda a: (a["detected_index"], a["id"]))],
        "resources": resources, "indicators": indicators,
        "corroborated": len(alerting) >= CONFIG["corroboration_indicators"],
        "severity": _severity(indicators, resources, indicators[0]["severity_ratio"]),
        "signature": {"id": signature["id"], "title": signature["title"]},
        "checks": [{"id": key, "text": CHECKS[key]} for key in signature["checks"]],
    }
    incident["explanation"] = explain(incident)
    return incident


def group_alerts(alerts, merge_gap=None):
    """Merge alerts whose intervals overlap or are separated by at most `merge_gap` observations."""
    gap = CONFIG["merge_gap"] if merge_gap is None else merge_gap
    groups, current, current_end = [], [], None
    for alert in sorted(alerts, key=lambda a: (a["start_index"], a["detected_index"], a["id"])):
        if current and alert["start_index"] <= current_end + gap:
            current.append(alert)
            current_end = max(current_end, _end(alert))
        else:
            if current:
                groups.append(current)
            current, current_end = [alert], _end(alert)
    if current:
        groups.append(current)
    return [build(group) for group in groups]
