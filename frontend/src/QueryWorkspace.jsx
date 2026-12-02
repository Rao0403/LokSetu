import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, BookOpen, Check, ChevronDown, ChevronRight, CircleAlert, FileText, Landmark, Loader2, MessageSquarePlus, Search, Send, ShieldCheck, Square, Workflow } from "lucide-react";
import { accountSession, queryStatus, resolveQuery, signOut } from "./api.js";
import "./query.css";
import CaseWorkspace from "./CaseWorkspace.jsx";
import DiscoveryPanel from "./DiscoveryPanel.jsx";
import AccountPanel from "./AccountPanel.jsx";
import GoalWorkspace from "./GoalWorkspace.jsx";
import DocumentsWorkspace from "./DocumentsWorkspace.jsx";

const prompts = [
  "What documents are listed for an income certificate?",
  "Where can I apply for an income certificate?",
  "What are the published conditions for the SC post-matric scholarship?",
  "What do I need to check before registering for PM-KISAN?"
];

export default function QueryWorkspace({ onOpenSimulation }) {
  const [status, setStatus] = useState(null);
  const [connectionError, setConnectionError] = useState("");
  const [selected, setSelected] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [sessionId, setSessionId] = useState(null);
  const [officialMode, setOfficialMode] = useState(false);
  const [officialContext, setOfficialContext] = useState(null);
  const [response, setResponse] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [page, setPage] = useState("query");
  const [activeCase, setActiveCase] = useState(null);
  const [goalId, setGoalId] = useState(null);
  const [goalDraft, setGoalDraft] = useState("");
  const [account, setAccount] = useState(null);
  const [accountLoading, setAccountLoading] = useState(true);
  const controller = useRef(null);
  const bottom = useRef(null);

  async function refreshStatus() {
    setConnectionError("");
    try { setStatus(await queryStatus()); }
    catch (err) { setConnectionError(err.message); }
  }
  useEffect(() => { refreshStatus(); return () => controller.current?.abort(); }, []);
  useEffect(() => {
    let mounted = true;
    accountSession().then((result) => { if (mounted) setAccount(result.account); })
      .catch((err) => { if (mounted) setError(err.message); })
      .finally(() => { if (mounted) setAccountLoading(false); });
    window.addEventListener("loksetu-session-ended", endSession);
    return () => { mounted = false; window.removeEventListener("loksetu-session-ended", endSession); };
  }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages, busy]);

  function reset() {
    if (busy) return;
    clearCase();
    setPage("query");
  }

  function clearCase() {
    setMessages([]); setSessionId(null); setResponse(null); setError(""); setInput(""); setSelected(null);
    setOfficialContext(null); setOfficialMode(false);
    setActiveCase(null);
  }

  function endSession() {
    setAccount(null);
    clearCase();
    setGoalId(null); setGoalDraft("");
    setPage("account");
  }

  async function logout() {
    setBusy(true);
    try { await signOut(); endSession(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  function openCase(item) {
    setActiveCase(item); setSelected(item.service_id); setSessionId(item.query_session_id);
    setMessages(item.queries.flatMap((query) => [{ role: "user", text: query.question }, { role: "assistant", text: query.answer, result: query }]));
    setResponse(null); setError(""); setPage("case");
    setOfficialContext(null); setOfficialMode(false);
  }

  function selectService(id) {
    reset(); setSelected(id);
  }

  async function send(text = input) {
    if (!text.trim() || busy || account?.role !== "citizen") return;
    const question = text.trim();
    const abort = new AbortController();
    controller.current = abort;
    setBusy(true); setError(""); setInput("");
    setMessages((items) => [...items, { role: "user", text: question }]);
    try {
      const mode = activeCase || selected || sessionId ? "reviewed" : officialMode || officialContext ? "official" : "auto";
      const result = await resolveQuery({ message: question, session_id: sessionId, selected_service_id: selected,
        case_id: activeCase?.id || null, mode, ...(mode === "official" && officialContext ? { official_context: officialContext } : {}) }, abort.signal);
      setSessionId(result.session_id); setResponse(result);
      setOfficialContext(result.source_mode === "live_official" && result.status === "clarification" ? officialContext || question : null);
      if (result.case) setActiveCase(result.case);
      if (result.selected_service && !activeCase) setSelected(result.selected_service.id);
      setMessages((items) => [...items, { role: "assistant", text: result.answer, result }]);
    } catch (err) {
      setError(err.name === "AbortError" ? "Request stopped in this browser. The server may finish the current read-only request." : err.message);
      if (err.name !== "AbortError") refreshStatus();
    } finally { setBusy(false); controller.current = null; }
  }

  const configured = Boolean(status?.configured);
  const indexStatus = status?.index_status;
  useEffect(() => {
    if (!configured || !["pending", "building", "retrying", "ready"].includes(indexStatus)) return;
    const poll = window.setInterval(() => {
      if (document.visibilityState === "visible") refreshStatus();
    }, indexStatus === "ready" ? 30000 : 5000);
    return () => window.clearInterval(poll);
  }, [configured, indexStatus]);
  const citizen = account?.role === "citizen";
  const caseAccess = activeCase && { id: activeCase.id };
  const services = status?.services || [];
  const selectedService = services.find((service) => service.id === selected);
  const visibleServices = selectedService ? [selectedService] : services;
  const answerHandoffs = response?.preferred_handoff_url ? [response.preferred_handoff_url] : response?.handoff_urls;
  const fallbackServices = selectedService && response?.selected_service?.id === selectedService.id && answerHandoffs
    ? (answerHandoffs.length ? [{ ...selectedService, handoff_urls: answerHandoffs }] : [])
    : visibleServices;
  const available = visibleServices.some((service) => service.evidence_count > 0);
  const liveAvailable = Boolean(status?.live_search_available) && !activeCase && !selected && !sessionId;
  const reviewedReady = configured && available && indexStatus === "ready";
  const searchReady = liveAvailable || reviewedReady;
  const limits = response?.limitations?.length ? response.limitations : selectedService?.limitations;

  return (
    <main className="query-shell">
      <aside className="query-sidebar">
        <a className="query-brand" href="#" onClick={(event) => { event.preventDefault(); reset(); }}>
          <Landmark size={29} strokeWidth={1.6} />
          <span>LokSetu<small>Government services</small></span>
        </a>
        <button className="query-new" title="New conversation" aria-label="New conversation" onClick={reset} disabled={busy}><MessageSquarePlus size={17} />New conversation</button>
        <div className="query-section-label">Services</div>
        <nav className="query-service-list" aria-label="Service selection">
          <button className={page === "discovery" ? "selected" : ""} disabled={busy} onClick={() => setPage("discovery")}><Search size={17} /><span>Find a service</span></button>
          {services.map((service) => (
            <button key={service.id} className={page !== "discovery" && selected === service.id ? "selected" : ""} disabled={busy} onClick={() => selectService(service.id)}>
              <FileText size={17} /><span>{service.title}<small>{service.evidence_count ? `${service.evidence_count} reviewed evidence items` : "Evidence needs verification"}</small></span>
            </button>
          ))}
        </nav>
        <div className="query-sidebar-bottom">
          <span className="query-readonly"><ShieldCheck size={15} />Read-only assistance</span>
          <button className="query-subtle" onClick={onOpenSimulation} disabled={busy}><Workflow size={16} />Application simulation<ArrowUpRight size={14} /></button>
        </div>
      </aside>

      <section className="query-main">
        <header className="query-header">
          <div><h1>Service enquiries</h1>{selectedService && <span>{selectedService.title}</span>}</div>
          <span className={`query-connection ${searchReady ? "configured" : "pending"}`}><span />{!configured ? "Setup required" : searchReady ? "Search ready" : !available ? "Evidence needs verification" : "Search unavailable"}</span>
        </header>
        <nav className="case-tabs" aria-label="Workspace">
          <button disabled={busy} aria-pressed={page === "query"} onClick={() => setPage("query")}>Questions{activeCase ? " · current case" : ""}</button>
          <button disabled={busy || accountLoading || account?.role === "admin"} aria-pressed={page === "case"} onClick={() => setPage(citizen ? "case" : "account")}>My cases</button>
          <button disabled={busy || accountLoading || account?.role === "admin"} aria-pressed={page === "goals"} onClick={() => {
            setGoalDraft(""); setPage(citizen ? "goals" : "account");
          }}>My goals</button>
          <button disabled={busy || accountLoading || account?.role === "admin"} aria-pressed={page === "documents"}
            onClick={() => setPage(citizen ? "documents" : "account")}>My documents</button>
          <button disabled={busy || accountLoading} aria-pressed={page === "account"} onClick={() => setPage("account")}>{account ? "Account" : "Sign in"}</button>
          {account && <button disabled={busy} onClick={logout}>Sign out</button>}
        </nav>
        {page === "account" ? <AccountPanel account={account} onBusy={setBusy} onAuthenticated={(item) => {
          setAccount(item); setPage(item.role === "citizen" ? "case" : "account");
        }} /> : page === "discovery" ? <DiscoveryPanel onOpenCase={openCase} onAsk={selectService} onBusy={setBusy}
          canCreateCase={citizen} onSignIn={() => setPage("account")} /> :
        page === "documents" ? <DocumentsWorkspace onBusy={setBusy} /> :
        page === "goals" ? <GoalWorkspace initialDescription={goalDraft} selectedId={goalId} onSelect={setGoalId} onOpenCase={openCase}
          onBusy={setBusy} liveSearch={Boolean(status?.live_search_available)} /> :
        page === "case" ? <CaseWorkspace active={activeCase} access={caseAccess} onOpen={openCase} onUpdate={setActiveCase}
          onQuery={() => setPage("query")} onBusy={setBusy} onDelete={clearCase} /> : <>
        <div className="query-conversation" aria-live="polite" aria-busy={busy}>
          {!messages.length && (
            <div className="query-empty">
              <Landmark size={37} strokeWidth={1.4} />
              <h2>What service do you need?</h2>
              <p>Ask a question or choose a service to see its reviewed guidance.</p>
              {!citizen && !accountLoading && <p>Sign in with a citizen account to ask questions.</p>}
              <div className="query-suggestions">{prompts.map((prompt) => <button key={prompt} disabled={!citizen || busy || !searchReady} onClick={() => send(prompt)}>{prompt}<ArrowUpRight size={16} /></button>)}</div>
            </div>
          )}
          {messages.map((message, index) => (
            <article className={`query-message ${message.role}`} key={index}>
              <div className="query-speaker">{message.role === "user" ? "You" : "LokSetu"}{message.result?.status === "clarification" && <span>Clarification</span>}{message.result?.status === "abstained" && <span>Not verified</span>}</div>
              {message.result?.source_mode === "live_official" && <small>Live official-source search</small>}
              <div className="query-message-text">{message.result?.answer_blocks?.length ? message.result.answer_blocks.map((block, position) => (
                <p key={position}>{block.text} {block.citation_numbers.map((number) => {
                  const citation = message.result.citations.find((item) => item.number === number);
                  return <a href={citation.url} key={number} target="_blank" rel="noreferrer" aria-label={citation.title}>[{number}] </a>;
                })}</p>
              )) : message.text}</div>
              {message.result?.reviewed_services?.length > 0 && <div className="case-actions">
                {message.result.reviewed_services.map((service) => <button key={service.id} disabled={busy} onClick={() => selectService(service.id)}>Open reviewed guidance for {service.title}</button>)}
              </div>}
              {message.result?.source_mode !== "live_official" && message.result?.citations?.length > 0 && <details className="query-inline-sources"><summary><BookOpen size={14} />{message.result.citations.length} supporting sources<ChevronDown size={14} /></summary>{message.result.citations.map((citation) => <div className="query-inline-source" key={`${citation.number}-${citation.id}`}><a href={citation.url} target="_blank" rel="noreferrer">[{citation.number}] {citation.title}<ArrowUpRight size={13} /></a><blockquote>{citation.supporting_quote}</blockquote><small>{citation.section}{citation.page ? ` / Page ${citation.page}` : ""}</small></div>)}</details>}
            </article>
          ))}
          {busy && <div className="query-progress"><Loader2 size={16} className="query-spinner" />Checking sources</div>}
          <div ref={bottom} />
        </div>
        <div className="query-composer-area">
          {connectionError && <div className="query-alert" role="alert"><CircleAlert size={16} /><span>{connectionError}</span><button onClick={refreshStatus}>Retry</button></div>}
          {status && (!configured || (available && !searchReady)) && <div className="query-alert" role="status"><CircleAlert size={16} /><span>{status.message}</span><button onClick={refreshStatus}>Refresh</button></div>}
          {status && !available && !liveAvailable && <div className="query-alert" role="status"><CircleAlert size={16} /><span>Current reviewed evidence is unavailable. Source verification is needed.</span><button onClick={refreshStatus}>Refresh</button></div>}
          {error && <div className="query-alert" role="alert"><CircleAlert size={16} /><span>{error}</span></div>}
          {(!searchReady || error || response?.status === "abstained") && fallbackServices.length > 0 && <section aria-label="Official portals" className="query-inspector-section">
            {fallbackServices.map((service) => <div key={service.id}><strong>{service.title}</strong>
              {service.handoff_urls.map((url) => <a className="query-handoff" key={url} href={url} target="_blank" rel="noreferrer">{new URL(url).hostname}<ArrowUpRight size={14} /></a>)}
            </div>)}
            {limits?.length > 0 && <ul className="query-limits">{limits.map((item) => <li key={item}>{item}</li>)}</ul>}
          </section>}
          {liveAvailable && citizen && <label className="query-composer-note"><input type="checkbox" checked={officialMode || Boolean(officialContext)} disabled={busy || Boolean(officialContext)} onChange={(event) => setOfficialMode(event.target.checked)} /> Search official websites</label>}
          <form className="query-composer" onSubmit={(event) => { event.preventDefault(); send(); }}>
            <textarea rows={2} aria-label="Your question" maxLength={3000} placeholder="Ask about a service, documents, or application route..." value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send(); } }} disabled={!citizen || busy || !searchReady} />
            {busy ? <button type="button" title="Stop waiting" aria-label="Stop waiting" onClick={() => controller.current?.abort()}><Square size={17} /></button> : <button type="submit" title="Send question" aria-label="Send question" disabled={!citizen || !input.trim() || !searchReady}><Send size={18} /></button>}
          </form>
          {citizen && !busy && !activeCase && input.trim() && <button type="button" className="query-subtle" onClick={() => {
            setGoalDraft(input.trim()); setPage("goals");
          }}>Plan this as a goal</button>}
          <div className="query-composer-note">{liveAvailable ? "General questions may search public official websites. Keep personal details out of your question." : "Verify individual eligibility and submission details with the responsible department."}</div>
        </div>
        </>}
      </section>

      <aside className="query-evidence-sidebar">
        <section className="query-inspector-section">
          <header><BookOpen size={17} /><h2>Evidence</h2></header>
          {!response?.citations?.length ? <p className="query-muted">Sources will appear with your answer.</p> : response.citations.map((citation) => (
            <div className="query-source" key={`${citation.number}-${citation.id}`}>
              <a href={citation.url} target="_blank" rel="noreferrer"><span>[{citation.number}] {citation.title}</span><ArrowUpRight size={15} /></a>
              <small>{citation.publisher}</small>
              <div className="query-source-meta"><Check size={12} />{citation.retrieved_at ? "Retrieved" : "Verified"} {new Date(citation.retrieved_at || citation.verified_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</div>
              <p>{citation.section}{citation.page ? ` / Page ${citation.page}` : ""}</p>
              {citation.retrieved_at ? <small>Live official source</small> : <details><summary>Source scope<ChevronRight size={13} /></summary><p>{citation.verification_scope}</p><small>{citation.capture_method === "manual_note" ? "Assisted factual research note" : "Source document capture"}</small></details>}
            </div>
          ))}
        </section>
        {limits?.length > 0 && <section className="query-inspector-section"><header><CircleAlert size={17} /><h2>Verification limits</h2></header><ul className="query-limits">{limits.map((item) => <li key={item}>{item}</li>)}</ul></section>}
        <section className="query-inspector-section">
          <header><Workflow size={17} /><h2>Activity</h2></header>
          {!response?.audit_events?.length ? <p className="query-muted">No activity yet.</p> : <ol className="query-activity">{response.audit_events.filter((event) => ["tool_started", "tool_completed", "answer_validated", "dependency_unavailable", "answer_withheld", "completed", "budget_exhausted"].includes(event.event_type)).map((event) => <li key={event.sequence}><span className="query-event-dot" /><div>{activityLabel(event)}<small>{(event.elapsed_ms / 1000).toFixed(1)}s{event.payload.error ? ` / ${event.payload.error}` : ""}</small></div></li>)}</ol>}
          {response?.usage && <div className="query-usage"><span>{response.usage.model_calls} model calls</span><span>{response.usage.tool_calls} tool calls</span><span>{response.usage.input_tokens + response.usage.output_tokens} model tokens</span></div>}
        </section>
        {answerHandoffs?.length > 0 && <section className="query-inspector-section"><header><ArrowUpRight size={17} /><h2>Official portals</h2></header>{answerHandoffs.map((url) => <a className="query-handoff" key={url} href={url} target="_blank" rel="noreferrer">{new URL(url).hostname}<ArrowUpRight size={14} /></a>)}</section>}
      </aside>
    </main>
  );
}

function activityLabel(event) {
  const tools = { search_services: "Service discovery", search_evidence: "Evidence retrieval", read_evidence: "Source review" };
  if (event.event_type === "tool_started") return `${tools[event.payload.tool] || "Tool"} started`;
  if (event.event_type === "tool_completed") return `${tools[event.payload.tool] || "Tool"} ${event.payload.error ? "unavailable" : "completed"}`;
  return { answer_validated: "Citation checks completed", dependency_unavailable: "Provider or retrieval unavailable", answer_withheld: "Unsupported answer withheld", completed: "Request completed", budget_exhausted: "Request budget reached" }[event.event_type] || event.event_type;
}
