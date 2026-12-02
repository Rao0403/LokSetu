import { ArrowUpRight, BookOpen, Check, ChevronRight, CircleAlert, Workflow } from "lucide-react";
import { useLocale } from "./locale.jsx";

export default function EvidenceSidebar({ response, limits, answerHandoffs, fallbackServices }) {
  const { t } = useLocale();
  return (
      <aside className="query-evidence-sidebar">
          {fallbackServices.length > 0 && <section aria-label={t("Official portals")} className="query-inspector-section">
            {fallbackServices.map((service) => <div key={service.id}><strong>{t(service.title)}</strong>
              {service.handoff_urls.map((url) => <a className="query-handoff" key={url} href={url} target="_blank" rel="noreferrer">{new URL(url).hostname}<ArrowUpRight size={14} /></a>)}
            </div>)}
          </section>}
        <section className="query-inspector-section">
          <header><BookOpen size={17} /><h2>{t("Evidence")}</h2></header>
          {!response?.citations?.length ? <p className="query-muted">{t("Sources will appear with your answer.")}</p> : response.citations.map((citation) => (
            <div className="query-source" key={`${citation.number}-${citation.id}`}>
              <a href={citation.url} target="_blank" rel="noreferrer"><span>[{citation.number}] {citation.title}</span><ArrowUpRight size={15} /></a>
              <small>{citation.publisher}</small>
              <div className="query-source-meta"><Check size={12} />{citation.retrieved_at ? t("Retrieved") : t("Verified")} {new Date(citation.retrieved_at || citation.verified_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</div>
              <p>{citation.section}{citation.page ? ` / Page ${citation.page}` : ""}</p>
              {citation.retrieved_at ? <small>Live official source</small> : <details><summary>{t("Source scope")}<ChevronRight size={13} /></summary><p>{citation.verification_scope}</p><small>{citation.capture_method === "manual_note" ? "Assisted factual research note" : "Source document capture"}</small></details>}
            </div>
          ))}
        </section>
        {limits?.length > 0 && <section className="query-inspector-section"><header><CircleAlert size={17} /><h2>{t("Verification limits")}</h2></header><ul className="query-limits">{limits.map((item) => <li key={item}>{item}</li>)}</ul></section>}
        <section className="query-inspector-section">
          <header><Workflow size={17} /><h2>{t("Activity")}</h2></header>
          {!response?.audit_events?.length ? <p className="query-muted">{t("No activity yet.")}</p> : <ol className="query-activity">{response.audit_events.filter((event) => ["tool_started", "tool_completed", "answer_validated", "dependency_unavailable", "answer_withheld", "completed", "budget_exhausted"].includes(event.event_type)).map((event) => <li key={event.sequence}><span className="query-event-dot" /><div>{activityLabel(event)}<small>{(event.elapsed_ms / 1000).toFixed(1)}s{event.payload.error ? ` / ${event.payload.error}` : ""}</small></div></li>)}</ol>}
          {response?.usage && <div className="query-usage"><span>{response.usage.model_calls} model calls</span><span>{response.usage.tool_calls} tool calls</span><span>{response.usage.input_tokens + response.usage.output_tokens} model tokens</span></div>}
        </section>
        {answerHandoffs?.length > 0 && <section className="query-inspector-section"><header><ArrowUpRight size={17} /><h2>{t("Official portals")}</h2></header>{answerHandoffs.map((url) => <a className="query-handoff" key={url} href={url} target="_blank" rel="noreferrer">{new URL(url).hostname}<ArrowUpRight size={14} /></a>)}</section>}
      </aside>
  );
}

function activityLabel(event) {
  const tools = { search_services: "Service discovery", search_evidence: "Evidence retrieval", read_evidence: "Source review" };
  if (event.event_type === "tool_started") return `${tools[event.payload.tool] || "Tool"} started`;
  if (event.event_type === "tool_completed") return `${tools[event.payload.tool] || "Tool"} ${event.payload.error ? "unavailable" : "completed"}`;
  return { answer_validated: "Citation checks completed", dependency_unavailable: "Provider or retrieval unavailable", answer_withheld: "Unsupported answer withheld", completed: "Request completed", budget_exhausted: "Request budget reached" }[event.event_type] || event.event_type;
}
