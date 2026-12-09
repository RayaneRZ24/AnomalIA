"use client";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ArrowUpRight, Bot, ListChecks, ShieldAlert } from "lucide-react";
import { api, groups, number, type Diagnosis, type Incident, type IncidentPage } from "@/lib/replay";

const severities: Record<string, string> = { critique: "Critique", majeure: "Majeure", mineure: "Mineure" };
const confidence: Record<string, string> = { faible: "Confiance faible", moyenne: "Confiance moyenne", "élevée": "Confiance élevée" };

export function IncidentsPanel({ runId, data, loading, corroborated, onCorroborated, onSelect }: {
  runId: string | null; data?: IncidentPage; loading: boolean; corroborated: boolean;
  onCorroborated: (value: boolean) => void; onSelect: (incident: Incident) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [diagnoses, setDiagnoses] = useState<Record<string, { snapshot: string; result: Diagnosis }>>({});
  const diagnose = useMutation({
    mutationFn: (incident: Incident) => api<Diagnosis>(`/runs/${runId}/incidents/${incident.id}/diagnosis`, {}, 150000),
    onSuccess: (result, incident) => setDiagnoses(previous => ({ ...previous,
      [result.incident_id]: { snapshot: JSON.stringify(incident), result } })),
  });
  return <section className="panel incidents-panel" aria-label="Incidents">
    <div className="panel-heading"><div><h2>Incidents</h2><p>Alertes proches regroupées · {number(data?.alert_count ?? 0)} alertes en {number(data?.all_total ?? 0)} incidents.</p></div><span className="alert-count">{data?.active_count ?? 0} en cours</span></div>
    <div className="alert-filters" role="group" aria-label="Filtrer les incidents"><button aria-pressed={!corroborated} onClick={() => onCorroborated(false)}>Tous<span>{data?.all_total ?? 0}</span></button><button aria-pressed={corroborated} onClick={() => onCorroborated(true)}>Plusieurs indicateurs{corroborated && <span>{data?.total ?? 0}</span>}</button></div>
    {!data?.items?.length ? <div className="alerts-empty">{loading ? "Regroupement en cours…" : "Aucun incident pour le moment."}</div> : <div className="alert-list">{data.items.map(incident => {
      const saved = diagnoses[incident.id];
      const result = saved?.snapshot === JSON.stringify(incident) ? saved.result : undefined;
      const expanded = open === incident.id;
      return <article className={`alert-entry incident-entry ${incident.status === "active" ? "is-active" : ""}`} key={incident.id}>
        <div className="alert-entry-heading"><ShieldAlert size={17} /><div><strong>{incident.signature.title}</strong><span>{incident.resources.map(r => groups[r] ?? r).join(" · ")} · {incident.indicators.length} indicateur(s) · #{number(incident.start_index)} – #{number(incident.end_index)}</span></div><span className={`severity ${incident.severity}`}>{severities[incident.severity]}</span><span className={`alert-status ${incident.status === "active" ? "active" : "recovered"}`}>{incident.status === "active" ? "En cours" : "Terminé"}</span></div>
        <p className="incident-explanation">{incident.explanation}</p>
        <div className="alert-actions"><button aria-expanded={expanded} onClick={() => setOpen(expanded ? null : incident.id)}><ListChecks size={12} />{expanded ? "Masquer les vérifications" : "Vérifications recommandées"}</button><button disabled={!runId || (diagnose.isPending && diagnose.variables?.id === incident.id)} onClick={() => diagnose.mutate(incident)}><Bot size={12} />{diagnose.isPending && diagnose.variables?.id === incident.id ? "Diagnostic en cours…" : result ? "Relancer le diagnostic" : "Diagnostic par l’agent"}</button><button onClick={() => onSelect(incident)}>Afficher sur le graphique<ArrowUpRight size={12} /></button></div>
        {expanded && <div className="joint-evidence"><p>Indicateurs classés par écart à leur seuil :</p><ul>{incident.indicators.slice(0, 6).map(i => <li key={i.feature_id}><span>{i.label} · {groups[i.resource] ?? i.resource}</span><strong>{number(i.severity_ratio)} × seuil</strong></li>)}</ul><p>À vérifier sur la machine :</p><ol className="incident-checks">{incident.checks.map(c => <li key={c.id}><code>{c.id}</code> {c.text}</li>)}</ol></div>}
        {diagnose.isError && diagnose.variables?.id === incident.id && <p className="incident-error" role="alert">{diagnose.error.message}</p>}
        {result && <div className="joint-evidence diagnosis" aria-label="Diagnostic"><p className="diagnosis-mode">{result.mode === "agent" ? `Agent · ${result.model ?? "modèle de langage"}${result.outils_utilises?.length ? ` · ${result.outils_utilises.length} consultation(s) des mesures` : ""}` : "Diagnostic par règles"}</p><p>{result.resume}</p>{result.hypotheses.length > 0 && <ul>{result.hypotheses.map((h, n) => <li key={n}><span>{h.cause} <em>({h.indicateurs.join(", ")})</em></span><strong>{confidence[h.confiance] ?? h.confiance}</strong></li>)}</ul>}<ol className="incident-checks">{result.verifications.map(id => <li key={id}><code>{id}</code> {result.checks[id]}</li>)}</ol><small>{result.limites}</small></div>}
      </article>;
    })}</div>}
  </section>;
}
