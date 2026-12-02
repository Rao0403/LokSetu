import { LocaleProvider, locales, useLocale } from "./locale.jsx";
import { ReadAloud, VoiceInput } from "./VoiceControls.jsx";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { ArrowUpRight, BookOpen, Check, ChevronDown, ChevronRight, CircleAlert, FileText, Landmark, Loader2, MessageSquarePlus, Search, Send, ShieldCheck, Square, Workflow } from "lucide-react";
import { accountSession, assistantRequest, caseRequest, demoReadiness, queryStatus, resolveQuery, signOut } from "./api.js";
import { NextActionCard, OptionsCard } from "./AssistantCards.jsx";
import "./query.css";
import DiscoveryPanel from "./DiscoveryPanel.jsx";
import AccountPanel from "./AccountPanel.jsx";

// Workspaces behind sign-in load on first visit instead of in the initial bundle.
const CaseWorkspace = lazy(() => import("./CaseWorkspace.jsx"));
const GoalWorkspace = lazy(() => import("./GoalWorkspace.jsx"));
const DocumentsWorkspace = lazy(() => import("./DocumentsWorkspace.jsx"));

const prompts = [
  "What documents are listed for an income certificate?",
  "Where can I apply for an income certificate?",
  "What are the published conditions for the SC post-matric scholarship?",
  "What do I need to check before registering for PM-KISAN?"
];

const localDemo = import.meta.env.VITE_LOCAL_DEMO === "1";

function DemoAvailability() {
  const [readiness, setReadiness] = useState(null);
  useEffect(() => {
    let active = true;
    const check = () => document.visibilityState === "visible" && demoReadiness().then((result) => {
      if (active) setReadiness(result);
    }).catch(() => {
      if (active) setReadiness({ state: "unavailable" });
    });
    check();
    const timer = window.setInterval(check, 10000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);
  if (!readiness || readiness.state === "ready") return null;
  const message = readiness.sandbox === "unavailable" ? "The simulated departments are unavailable. Saved progress is still available."
    : readiness.state === "unavailable" ? "The local API is unavailable."
      : "A background worker needs attention. Check local demo status.";
  return <div className="query-alert demo-status" role="status"><span>{message}</span><a href="#recorded-replay">Open recorded replay</a></div>;
}

export default function QueryWorkspace({ onOpenSimulation }) {
  return <LocaleProvider><CitizenWorkspace onOpenSimulation={onOpenSimulation} /></LocaleProvider>;
}

function CitizenWorkspace({ onOpenSimulation }) {
  const { locale, setLocale, t } = useLocale();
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
  const [assistContext, setAssistContext] = useState(null);
  const [guidance, setGuidance] = useState(null);
  const [approvedPlans, setApprovedPlans] = useState([]);
  const [caseSection, setCaseSection] = useState(null);
  const [account, setAccount] = useState(null);
  const [accountLoading, setAccountLoading] = useState(true);
  const controller = useRef(null);
  const bottom = useRef(null);
  const guidancePath = guidance?.focus_case ? `/cases/${guidance.focus_case}`
    : guidance?.goal ? `/goals/${guidance.goal.id}` : guidance?.case_id ? `/cases/${guidance.case_id}` : null;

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
  useEffect(() => {
    if (page !== "case" || !caseSection) return;
    const focusStep = () => {
      const target = document.getElementById(caseSection);
      if (!target) return false;
      target.scrollIntoView({ block: "start" });
      target.focus({ preventScroll: true });
      return true;
    };
    if (focusStep()) return;
    const observer = new MutationObserver(() => { if (focusStep()) observer.disconnect(); });
    observer.observe(document.body, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [caseSection, page, activeCase?.id]);
  useEffect(() => {
    if (!guidancePath || busy || page !== "query") return;
    let current = true;
    const poll = window.setInterval(() => {
      if (document.visibilityState === "visible") assistantRequest(guidancePath)
        .then((result) => { if (current) setGuidance(result); })
        .catch((err) => { if (current) setError(err.message); });
    }, 5000);
    return () => { current = false; window.clearInterval(poll); };
  }, [guidancePath, busy, page]);

  function reset() {
    if (busy) return;
    clearCase();
    setPage("query");
  }

  function clearCase() {
    setMessages([]); setSessionId(null); setResponse(null); setError(""); setInput(""); setSelected(null);
    setOfficialContext(null); setOfficialMode(false);
    setActiveCase(null); setAssistContext(null); setGuidance(null); setApprovedPlans([]); setCaseSection(null);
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

  function openCase(item, keepGuidance = false) {
    if (!keepGuidance) { setGuidance(null); setAssistContext(null); setApprovedPlans([]); setCaseSection(null); }
    setActiveCase(item); setSelected(item.service_id); setSessionId(item.query_session_id);
    if (!keepGuidance) setMessages(item.queries.flatMap((query) => [{ role: "user", text: query.question }, { role: "assistant", text: query.answer, result: query }]));
    setResponse(null); setError(""); setPage("case");
    setOfficialContext(null); setOfficialMode(false);
  }

  function selectService(id) {
    reset(); setSelected(id);
  }

  async function runAction(action) {
    if (busy) return;
    setBusy(true); setError("");
    try { await action(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  function continueGuidance(path) {
    runAction(async () => {
      const next = await assistantRequest(path);
      clearCase();
      setGuidance(next); setPage("query");
      if (next.goal) setGoalId(next.goal.id);
    });
  }

  function approvePlan(id, selectedOptions, simulate) {
    runAction(async () => {
      const next = await assistantRequest(`/plans/${id}/approve`, { confirmed: true, selected: selectedOptions, simulate });
      setApprovedPlans((previous) => [...previous, id]);
      setGuidance(next);
      setGoalId(next.goal.id);
    });
  }

  function openAction(id, destination) {
    runAction(async () => {
      openCase(await caseRequest({ id }), true);
      const section = { "guided-facts": "guided-facts", "case-facts": "case-facts", assessment: "case-assessment",
        documents: "case-documents", preparation: "application-preparation", policy: "case-policy", tracking: "case-tracking",
        simulation: "case-simulation" }[destination];
      setCaseSection(section || null);
    });
  }

  async function send(text = input) {
    if (!text.trim() || busy || account?.role !== "citizen") return;
    const question = text.trim();
    const abort = new AbortController();
    controller.current = abort;
    setBusy(true); setError(""); setInput("");
    setMessages((items) => [...items, { role: "user", text: question }]);
    try {
      if (!activeCase && !selected && !sessionId && !officialContext) {
        const assist = await assistantRequest("/turn", {
          message: question, locale, use_live: Boolean(officialMode && liveAvailable), ...(assistContext || {}),
        }, abort.signal);
        setAssistContext(assist.context || null);
        if (assist.kind !== "question") {
          if (assist.progress) {
            setGuidance(assist.progress);
            if (assist.progress.goal) setGoalId(assist.progress.goal.id);
          }
          setMessages((items) => [...items, { role: "assistant", text: assist.message || null,
            proposal: assist.kind === "options" ? assist : null, cases: assist.cases }]);
          return;
        }
      }
      if (!searchReady) {
        setMessages((items) => [...items, { role: "assistant", text: "Reviewed answers are unavailable right now. You can still describe a goal or use the official portal." }]);
        return;
      }
      const mode = activeCase || selected || sessionId ? "reviewed" : officialMode || officialContext ? "official" : "auto";
      const result = await resolveQuery({ message: question, session_id: sessionId, selected_service_id: selected,
        case_id: activeCase?.id || null, mode, locale, ...(mode === "official" && officialContext ? { official_context: officialContext } : {}) }, abort.signal);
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
          <span>LokSetu<small>{t("Government services")}</small></span>
        </a>
        <button className="query-new" title={t("New conversation")} aria-label={t("New conversation")} onClick={reset} disabled={busy}><MessageSquarePlus size={17} />{t("New conversation")}</button>
        <div className="query-section-label">{t("Services")}</div>
        <nav className="query-service-list" aria-label={t("Service selection")}>
          <button className={page === "discovery" ? "selected" : ""} disabled={busy} onClick={() => setPage("discovery")}><Search size={17} /><span>{t("Find a service")}</span></button>
          {services.map((service) => (
            <button key={service.id} className={page !== "discovery" && selected === service.id ? "selected" : ""} disabled={busy} onClick={() => selectService(service.id)}>
              <FileText size={17} /><span>{t(service.title)}<small>{service.evidence_count ? t("{count} reviewed evidence items", { count: service.evidence_count }) : t("Evidence needs verification")}</small></span>
            </button>
          ))}
        </nav>
        <div className="query-sidebar-bottom">
          <a className="query-subtle" href="#recorded-replay">Recorded replay</a>
          <span className="query-readonly"><ShieldCheck size={15} />{t("Read-only assistance")}</span>
          <button className="query-subtle" onClick={onOpenSimulation} disabled={busy}><Workflow size={16} />{t("Application simulation")}<ArrowUpRight size={14} /></button>
        </div>
      </aside>

      <section className="query-main">
        <header className="query-header">
          <div><h1>{t("Service enquiries")}</h1>{selectedService && <span>{t(selectedService.title)}</span>}</div>
          <label className="query-language" htmlFor="citizen-language">{t("Language")}</label>
          <select id="citizen-language" className="query-language-select" value={locale} onChange={(event) => setLocale(event.target.value)} disabled={busy}>
            {Object.entries(locales).map(([value, label]) => <option key={value} value={value} lang={value}>{label}</option>)}
          </select>
          <span className={`query-connection ${searchReady ? "configured" : "pending"}`}><span />{!configured ? t("Setup required") : searchReady ? t("Search ready") : !available ? t("Evidence needs verification") : t("Search unavailable")}</span>
        </header>
        {localDemo && <DemoAvailability />}
        <nav className="case-tabs" aria-label={t("Workspace")}>
          <button disabled={busy} aria-pressed={page === "query"} onClick={() => setPage("query")}>{t("Questions")}{activeCase ? " · current case" : ""}</button>
          <button disabled={busy || accountLoading || account?.role === "admin"} aria-pressed={page === "case"} onClick={() => setPage(citizen ? "case" : "account")}>{t("My cases")}</button>
          <button disabled={busy || accountLoading || account?.role === "admin"} aria-pressed={page === "goals"} onClick={() => {
            setGoalDraft(""); setPage(citizen ? "goals" : "account");
          }}>{t("My goals")}</button>
          <button disabled={busy || accountLoading || account?.role === "admin"} aria-pressed={page === "documents"}
            onClick={() => setPage(citizen ? "documents" : "account")}>{t("My documents")}</button>
          <button disabled={busy || accountLoading} aria-pressed={page === "account"} onClick={() => setPage("account")}>{account ? t("Account") : t("Sign in")}</button>
          {account && <button disabled={busy} onClick={logout}>{t("Sign out")}</button>}
        </nav>
        <Suspense fallback={<div className="query-progress" role="status"><Loader2 size={16} className="query-spinner" />{t("Loading")}</div>}>
        {page === "account" ? <AccountPanel account={account} onBusy={setBusy} onAuthenticated={(item) => {
          setAccount(item); setPage(item.role === "citizen" ? "case" : "account");
        }} /> : page === "discovery" ? <DiscoveryPanel onOpenCase={openCase} onAsk={selectService} onBusy={setBusy}
          canCreateCase={citizen} onSignIn={() => setPage("account")} /> :
        page === "documents" ? <DocumentsWorkspace onBusy={setBusy} /> :
        page === "goals" ? <GoalWorkspace initialDescription={goalDraft} selectedId={goalId} onSelect={setGoalId} onOpenCase={openCase}
          onContinue={(id) => continueGuidance(`/goals/${id}`)} onBusy={setBusy} liveSearch={Boolean(status?.live_search_available)} /> :
        page === "case" ? <CaseWorkspace active={activeCase} access={caseAccess} onOpen={openCase} onUpdate={setActiveCase}
          onQuery={() => setPage("query")} onGuide={(id) => continueGuidance(`/cases/${id}`)} onBusy={setBusy} onDelete={clearCase} /> : <>
        <div className="query-conversation" aria-live="polite" aria-busy={busy}>
          {!messages.length && !guidance && (
            <div className="query-empty">
              <Landmark size={37} strokeWidth={1.4} />
              <h2>{t("What service do you need?")}</h2>
              <p>{t("Ask a question or describe your situation. LokSetu can help you find options and make a plan.")}</p>
              {!citizen && !accountLoading && <p>{t("Sign in with a citizen account to ask questions.")}</p>}
              <div className="query-suggestions">{prompts.map((prompt) => <button key={prompt} disabled={!citizen || busy || !searchReady} onClick={() => send(prompt)}>{prompt}<ArrowUpRight size={16} /></button>)}</div>
            </div>
          )}
          {messages.map((message, index) => (
            <article className={`query-message ${message.role}`} key={index}>
              <div className="query-speaker">{message.role === "user" ? t("You") : "LokSetu"}{message.result?.status === "clarification" && <span>{t("Clarification")}</span>}{message.result?.status === "abstained" && <span>{t("Not verified")}</span>}</div>
              {message.result?.source_mode === "live_official" && <small>{t("Live official-source search")}</small>}
              {message.result?.answer_explanation && <div className="query-message-text" lang={message.result.locale}>
                <small>{t("Localized explanation")}</small><p>{message.result.answer_explanation}</p>
              </div>}
              <div className="query-message-text">{message.result?.answer_blocks?.length ? message.result.answer_blocks.map((block, position) => (
                <p key={position}>{block.text} {block.citation_numbers.map((number) => {
                  const citation = message.result.citations.find((item) => item.number === number);
                  return <a href={citation.url} key={number} target="_blank" rel="noreferrer" aria-label={citation.title}>[{number}] </a>;
                })}</p>
              )) : message.result?.answer_explanation ?
                <details><summary>{t("Original sourced answer")}</summary><p>{message.text}</p></details> : message.role === "user" || message.result ? message.text : t(message.text)}</div>
              {message.cases && <div className="case-actions">{message.cases.map((item) => <button type="button" key={item.id} disabled={busy}
                onClick={() => continueGuidance(`/cases/${item.id}`)}>{t(item.title)} · {item.id.slice(-6)}</button>)}</div>}
              {message.proposal && <OptionsCard proposal={message.proposal} busy={busy} onApprove={approvePlan} approved={approvedPlans.includes(message.proposal.plan_id)} />}
              {message.role === "assistant" && message.text && <ReadAloud text={message.result?.answer_explanation || message.text}
                language={message.result?.answer_explanation || message.result?.source_mode === "live_official" ? message.result.locale || locale : "en"} />}
              {message.result?.reviewed_services?.length > 0 && <div className="case-actions">
                {message.result.reviewed_services.map((service) => <button key={service.id} disabled={busy} onClick={() => selectService(service.id)}>Open reviewed guidance for {service.title}</button>)}
              </div>}
              {message.result?.source_mode !== "live_official" && message.result?.citations?.length > 0 && <details className="query-inline-sources"><summary><BookOpen size={14} />{message.result.citations.length} supporting sources<ChevronDown size={14} /></summary>{message.result.citations.map((citation) => <div className="query-inline-source" key={`${citation.number}-${citation.id}`}><a href={citation.url} target="_blank" rel="noreferrer">[{citation.number}] {citation.title}<ArrowUpRight size={13} /></a><blockquote>{citation.supporting_quote}</blockquote><small>{citation.section}{citation.page ? ` / Page ${citation.page}` : ""}</small></div>)}</details>}
            </article>
          ))}
          {guidance && <NextActionCard progress={guidance} busy={busy} perform={runAction} onOpen={openAction}
            caseRequest={caseRequest} onUpdate={async () => setGuidance(await assistantRequest(guidancePath))} />}
          {busy && <div className="query-progress"><Loader2 size={16} className="query-spinner" />{t("Checking sources")}</div>}
          <div ref={bottom} />
        </div>
        <div className="query-composer-area">
          {connectionError && <div className="query-alert" role="alert"><CircleAlert size={16} /><span>{t(connectionError)}</span><button onClick={refreshStatus}>{t("Retry")}</button></div>}
          {status && (!configured || (available && !searchReady)) && <div className="query-alert" role="status"><CircleAlert size={16} /><span>{t(status.message)}</span><button onClick={refreshStatus}>{t("Refresh")}</button></div>}
          {status && !available && !liveAvailable && <div className="query-alert" role="status"><CircleAlert size={16} /><span>{t("Current reviewed evidence is unavailable. Source verification is needed.")}</span><button onClick={refreshStatus}>{t("Refresh")}</button></div>}
          {error && <div className="query-alert" role="alert"><CircleAlert size={16} /><span>{t(error)}</span></div>}
          {(!searchReady || error || response?.status === "abstained") && fallbackServices.length > 0 && <section aria-label={t("Official portals")} className="query-inspector-section">
            {fallbackServices.map((service) => <div key={service.id}><strong>{t(service.title)}</strong>
              {service.handoff_urls.map((url) => <a className="query-handoff" key={url} href={url} target="_blank" rel="noreferrer">{new URL(url).hostname}<ArrowUpRight size={14} /></a>)}
            </div>)}
            {limits?.length > 0 && <ul className="query-limits">{limits.map((item) => <li key={item}>{item}</li>)}</ul>}
          </section>}
          {liveAvailable && citizen && <label className="query-composer-note"><input type="checkbox" checked={officialMode || Boolean(officialContext)} disabled={busy || Boolean(officialContext)} onChange={(event) => setOfficialMode(event.target.checked)} /> {t("Search official websites")}</label>}
          <form className="query-composer" onSubmit={(event) => { event.preventDefault(); send(); }}>
            <textarea rows={2} aria-label={t("Your question")} maxLength={3000} placeholder={t("Ask about a service, documents, or application route...")} value={input}
              onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) {
                  event.preventDefault(); send();
                }
              }} disabled={!citizen || busy} />
            {busy ? <button type="button" title={t("Stop waiting")} aria-label={t("Stop waiting")} disabled={!controller.current} onClick={() => controller.current?.abort()}><Square size={17} /></button> : <button type="submit" title={t("Send question")} aria-label={t("Send question")} disabled={!citizen || !input.trim()}><Send size={18} /></button>}
          </form>
          {citizen && <VoiceInput key={locale} disabled={busy} onUse={setInput} />}
          {citizen && !busy && !activeCase && input.trim() && <button type="button" className="query-subtle" onClick={() => {
            setGoalDraft(input.trim()); setPage("goals");
          }}>{t("Plan this as a goal")}</button>}
          <div className="query-composer-note">{liveAvailable ? "General questions may search public official websites. Keep personal details out of your question." : "Verify individual eligibility and submission details with the responsible department."}</div>
        </div>
        </>}</Suspense>
      </section>

      <aside className="query-evidence-sidebar">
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
    </main>
  );
}

function activityLabel(event) {
  const tools = { search_services: "Service discovery", search_evidence: "Evidence retrieval", read_evidence: "Source review" };
  if (event.event_type === "tool_started") return `${tools[event.payload.tool] || "Tool"} started`;
  if (event.event_type === "tool_completed") return `${tools[event.payload.tool] || "Tool"} ${event.payload.error ? "unavailable" : "completed"}`;
  return { answer_validated: "Citation checks completed", dependency_unavailable: "Provider or retrieval unavailable", answer_withheld: "Unsupported answer withheld", completed: "Request completed", budget_exhausted: "Request budget reached" }[event.event_type] || event.event_type;
}
