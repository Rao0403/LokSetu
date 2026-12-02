import { useLocale } from "./locale.jsx";
import { useEffect, useState } from "react";
import { caseMeta, caseRequest, claimCase, createCase, documentRequest, listCases, operatorRequest } from "./api.js";
import { forgetCaseAccess, readCaseAccess } from "./caseAccess.js";
import "./case.css";
import FactAssistance from "./FactAssistance.jsx";
import CasePlan from "./CasePlan.jsx";
import PreparationPanel from "./PreparationPanel.jsx";
import TrackingPanel from "./TrackingPanel.jsx";
import CasePrivacyPanel from "./CasePrivacyPanel.jsx";
import SandboxPanel from "./SandboxPanel.jsx";

export default function CaseWorkspace({ active, access, onOpen, onUpdate, onQuery, onGuide, onBusy, onDelete }) {
  const { t } = useLocale();
  const [saved, setSaved] = useState([]);
  const [legacy, setLegacy] = useState(readCaseAccess);
  const [meta, setMeta] = useState(null);
  const [serviceId, setServiceId] = useState(active?.service_id || "mh-income-certificate");
  const [goal, setGoal] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [field, setField] = useState("resident_state");
  const [value, setValue] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [noticeCaseId, setNoticeCaseId] = useState(null);
  const [vaultDocs, setVaultDocs] = useState([]);
  const [vaultDocId, setVaultDocId] = useState("");
  const [delegations, setDelegations] = useState([]);
  const [issuedCode, setIssuedCode] = useState(null);
  const [walkinCode, setWalkinCode] = useState("");
  useEffect(() => {
    caseMeta().then(setMeta).catch((err) => setError(err.message));
    refreshList().catch((err) => setError(err.message));
    documentRequest("").then((result) => setVaultDocs((result.documents || []).filter((doc) => doc.confirmed))).catch(() => setVaultDocs([]));
  }, []);
  useEffect(() => {
    if (!active?.id) { setDelegations([]); return; }
    setIssuedCode(null);
    operatorRequest(`/cases/${active.id}/delegations`).then((res) => setDelegations(res.delegations || [])).catch(() => setDelegations([]));
  }, [active?.id]);
  useEffect(() => { setValue(""); setConfirmed(false); }, [active?.id]);
  useEffect(() => {
    if (active?.id !== noticeCaseId) return;
    const section = document.getElementById("case-policy");
    section?.focus();
    section?.scrollIntoView({ block: "start" });
    setNoticeCaseId(null);
  }, [active?.id, noticeCaseId]);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") refreshList().catch(() => setError("Could not refresh case updates."));
    }, 30000);
    return () => window.clearInterval(timer);
  }, []);

  async function perform(action) {
    setError(""); setBusy(true); onBusy(true);
    try { await action(); } catch (err) { setError(err.message); } finally { setBusy(false); onBusy(false); }
  }
  async function reload() { await refreshList(); onUpdate(await caseRequest(access)); }
  async function saveFact(event) {
    event.preventDefault();
    const type = meta.fact_fields[field].type;
    const parsed = value === "" ? null : type === "boolean" ? value === "true" : type === "number" ? Number(value) : value;
    await perform(async () => {
      onUpdate(await caseRequest(access, "/facts", { expected_revision: active.revision, field, value: parsed, confirmed }, "PUT"));
      setValue(""); setConfirmed(false);
    });
  }
  async function refreshList() {
    setSaved((await listCases()).cases);
  }
  async function openSaved(item) {
    const record = await caseRequest(item);
    onOpen(record);
    if (item.notice && record.policy_impact.changes.length) setNoticeCaseId(record.id);
  }
  async function claim(item) {
    const claimed = await claimCase(item);
    forgetCaseAccess(item.id);
    setLegacy(readCaseAccess().filter((key) => key.id !== item.id));
    onOpen(claimed);
    await refreshList();
  }

  const linkedIncome = saved.find((item) => item.id === active?.links?.[0]?.case_id);

  return <div className="case-workspace" aria-busy={busy}>
    <header><h2>{t("My service cases")}</h2><p>Your account saves the facts, documents and draft for each service. Use fictional details during testing.</p></header>
    {error && <div className="query-alert" role="alert">{t(error)}<button disabled={busy} onClick={() => perform(access ? reload : refreshList)}>{t("Refresh")}</button></div>}
    <section className="case-card"><h3>{t("Resume a case")}</h3>
      {!saved.length && <p>{t("No cases saved to this account.")}</p>}
      <div className="case-actions">{saved.map((item, index) => <button key={item.id} disabled={busy} aria-pressed={active?.id === item.id} onClick={() => perform(() => openSaved(item))}>Case {index + 1} · {item.title}{item.notice && " · Review update"}</button>)}</div>
      {legacy.length > 0 && <details><summary>Import cases saved in this browser</summary>
        <p>Choose the cases you want to move to your signed-in account.</p>
        <div className="case-actions">{legacy.map((item) => <button key={item.id} disabled={busy}
          onClick={() => perform(() => claim(item))}>Import {item.title || item.id.slice(-6)}</button>)}</div>
      </details>}
      <details><summary>{t("Start another case")}</summary><form className="case-form" onSubmit={(event) => { event.preventDefault(); perform(async () => {
        const result = await createCase({ service_id: serviceId, goal });
        onOpen(result.case); setGoal("");
        await refreshList();
      }); }}>
        <label>{t("Service")}<select aria-label={t("Service")} value={serviceId} onChange={(event) => setServiceId(event.target.value)}>{meta?.services.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>
        <label>{t("What do you want to achieve?")}<input value={goal} maxLength={400} required onChange={(event) => setGoal(event.target.value)} placeholder="Describe your goal without identity or account numbers" /></label>
        <button disabled={busy || !meta}>{t("Create case")}</button>
      </form></details>
      <details><summary>Claim a walk-in CSC / Seva Kendra case</summary>
        <form className="case-form" onSubmit={(event) => {
          event.preventDefault();
          perform(async () => {
            const res = await operatorRequest("/cases/claim", { code: walkinCode });
            setWalkinCode("");
            onOpen(res.case);
            await refreshList();
          });
        }}>
          <label>Claim code from CSC operator<input value={walkinCode} onChange={(e) => setWalkinCode(e.target.value)} placeholder="CSC-XXXX-XXXX" required disabled={busy} /></label>
          <button disabled={busy}>Claim assisted case</button>
        </form>
      </details>
    </section>
    {active && <>
      <section className="case-card"><div className="case-heading"><h3>{t(active.service_title)}</h3><span>Revision {active.revision}</span></div><p>{active.goal}</p>
        {active.policy_impact.changes.length > 0 && <p><a href="#case-policy">Review policy and evidence changes</a></p>}
        <div className="case-actions"><button disabled={busy} onClick={() => perform(reload)}>{t("Refresh case")}</button><button disabled={busy} onClick={onQuery}>{t("Ask about this service")}</button></div>
        <button type="button" disabled={busy} onClick={() => onGuide(active.id)}>{t("Continue in conversation")}</button>
        <CasePlan key={`plan-${active.id}`} active={active} access={access} busy={busy} perform={perform}
          modelAvailable={Boolean(meta?.model_planning_available)} />
        <details><summary>All case checks and suggestions</summary><ol>{active.next_actions.map((item) => <li key={item}>{t(item)}</li>)}</ol></details>
      </section>
      {active.fact_assistance && <FactAssistance key={`facts-${active.id}`} active={active} access={access} busy={busy} perform={perform} onUpdate={onUpdate} />}
      <section className="case-card" id="case-facts" tabIndex={-1}><h3>{t("Your facts")}</h3><p>These are your statements, not government-verified records. Unknown or unconfirmed facts remain unresolved.</p>
        <dl className="case-facts">{Object.entries(active.facts).map(([key, fact]) => <div key={key}><dt>{meta?.fact_fields[key]?.label || key}</dt><dd>{String(fact.value)} <small>{fact.origin === "digilocker_sandbox_verified" ? `Auto-filled from DigiLocker Sandbox (${fact.document_reference || "verified"})` : fact.document_reference ? `Auto-filled from Vault (${fact.document_reference})` : fact.origin === "operator_assisted" ? `Prepared by CSC operator (${fact.assisted_by || "assisted"})` : fact.confirmed ? "Confirmed by you" : "Unconfirmed"}{fact.collection && " · Guided reply"}</small><button disabled={busy} onClick={() => { setField(key); setValue(String(fact.value)); setConfirmed(fact.confirmed); }}>{t("Edit")}</button></dd></div>)}</dl>
        {meta && <form className="case-form" onSubmit={saveFact}>
          <label>{t("Fact")}<select aria-label={t("Fact")} value={field} onChange={(event) => { setField(event.target.value); setValue(""); setConfirmed(false); }}>{Object.entries(meta.fact_fields).map(([key, spec]) => <option key={key} value={key}>{spec.label}</option>)}</select></label>
          <label>{t("Value")}{meta.fact_fields[field].type === "boolean" ? <select aria-label={t("Value")} value={value} onChange={(event) => setValue(event.target.value)}><option value="">Unknown / remove</option><option value="true">{t("Yes")}</option><option value="false">{t("No")}</option></select> : <input aria-label={t("Value")} type={meta.fact_fields[field].type === "number" ? "number" : "text"} min="0" step="any" maxLength={100} value={value} onChange={(event) => setValue(event.target.value)} placeholder="Leave empty to remove" />}</label>
          <label className="case-check"><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />{t("I confirm this statement is accurate")}</label>
          <button disabled={busy}>{t("Save fact")}</button>
        </form>}
      </section>
      <section className="case-card"><h3>{t("Evidence attached to this case")}</h3>{!active.evidence.length && <p>Ask a question within this case to attach cited evidence.</p>}{active.evidence.map((item) => <p key={item.id}><a href={item.url} target="_blank" rel="noreferrer">{item.title}</a> · {item.current ? "Current reviewed evidence" : "Needs re-verification"}</p>)}</section>
      <section className="case-card" id="case-documents" tabIndex={-1}><h3>{t("Documents and preparation readiness")}</h3><strong>{active.readiness.status.replaceAll("_", " ")}</strong><p>{active.readiness.scope}</p><p>{active.readiness.limitation}</p>
        {vaultDocs.length > 0 && <div className="case-rule">
          <h4>Reuse verified proof from My Documents / DigiLocker</h4>
          <div className="case-actions">
            <select aria-label="Confirmed vault document" disabled={busy} value={vaultDocId} onChange={(event) => setVaultDocId(event.target.value)}>
              <option value="">Choose a confirmed document to auto-fill...</option>
              {vaultDocs.map((doc) => <option key={doc.id} value={doc.id}>{doc.confirmed.title} ({doc.confirmed.reference})</option>)}
            </select>
            <button type="button" disabled={busy || !vaultDocId} onClick={() => perform(async () => {
              const doc = vaultDocs.find((item) => item.id === vaultDocId);
              if (!doc) return;
              await documentRequest(`/${doc.id}/consents`, { case_id: active.id, purpose: "case_autofill", expected_revision: doc.revision, confirmed: true });
              await reload();
            })}>Apply to this case</button>
          </div>
        </div>}
        <p>These are preparation checks, not clearance for government submission. Choose alternatives suitable for your circumstances.</p>
        {active.readiness.requirements.some((item) => item.scope === "legacy_reference") && <h4>Legacy scholarship checklist for reference</h4>}
        {active.readiness.requirements.map((item) => <div className="case-rule" key={item.id}><h4>{item.label} · {item.status.replaceAll("_", " ")}</h4>
          {item.applies !== false && item.options.map((option) => <label className="case-document" key={option.id}><input type="checkbox" disabled={busy || item.applies === null || !item.evidence} checked={Boolean(active.documents[option.id]?.available)} onChange={(event) => { const available = event.target.checked; perform(async () => onUpdate(await caseRequest(access, "/documents", { expected_revision: active.revision, document_type: option.id, available, note: "Reported in preparation checklist" }, "PUT"))); }} />{option.label} <small>(I report having this)</small></label>)}
          {item.evidence && <a href={item.evidence.url} target="_blank" rel="noreferrer">Source · {item.evidence.section}</a>}
        </div>)}
        {active.readiness.blockers.length > 0 && <><h4>Unresolved preparation items</h4><ul>{active.readiness.blockers.map((item) => <li key={item}>{item}</li>)}</ul></>}
        {active.readiness.dependencies.map((item) => <div key={item.service_id}><h4>Prepare an income certificate</h4><p>{item.explanation}</p>
          <p>Use the separate case to work through the income-certificate checklist. You can return to the scholarship from your saved cases and mark the certificate as available once you actually have it.</p>
          {active.links.length ? (linkedIncome
            ? <button disabled={busy} onClick={() => perform(() => openSaved(linkedIncome))}>Open linked income-certificate case</button>
            : <p>If you saved this linked case before sign-in was added, import it from its original browser.</p>)
          : <button disabled={busy || !item.evidence} onClick={() => perform(async () => {
            const result = await caseRequest(access, "/prerequisites/income-certificate", { expected_revision: active.revision });
            onUpdate(result.case);
            await refreshList();
          })}>Create linked income-certificate case</button>}
          {!active.links.length && !item.evidence && <p>The source needs re-verification before you can link a case.</p>}
        </div>)}
      </section>
      <PreparationPanel key={`preparation-${active.id}`} active={active} access={access} busy={busy} perform={perform} onUpdate={onUpdate} />
      <section className="case-card" id="case-policy" tabIndex={-1}><h3>{t("Policy and evidence changes")}</h3><strong>{active.policy_impact.status.replaceAll("_", " ")}</strong><p>{active.policy_impact.scope}</p>
        {active.policy_impact.changes.map((item) => <details key={`${item.kind}-${item.label}`}><summary>{item.label}: {item.kind.replaceAll("_", " ")}</summary><p>{Array.isArray(item.before) ? `Previously available sections: ${[...new Set(item.before.map((section) => section.section))].join(", ") || "None"}. Currently available sections: ${[...new Set(item.after.map((section) => section.section))].join(", ") || "None"}. The reviewed evidence revision or its availability changed.` : "The assessment or preparation definition changed. Recheck the displayed requirements and review your preparation sheet."}</p>{item.url && <a href={item.url} target="_blank" rel="noreferrer">Review official source</a>}</details>)}
        {active.policy_impact.unresolved_bases.length > 0 && <p>Evidence still needs review: {active.policy_impact.unresolved_bases.map((item) => item.replaceAll("_", " ")).join(", ")}. Acknowledging this does not resolve these gaps.</p>}
        {(!active.policy_impact.baseline_saved || active.policy_impact.changes.length > 0) && <button disabled={busy} onClick={() => perform(async () => {
          onUpdate(await caseRequest(access, "/policy/review", { expected_revision: active.revision,
            expected_observed_sha256: active.policy_impact.observed_sha256, confirmed: true }));
          await refreshList();
        })}>{active.policy_impact.baseline_saved ? "Acknowledge these updates" : "Save observed policy baseline"}</button>}
        <p>{active.impact_reviews.length} acknowledgement(s) recorded.</p>
      </section>
      <TrackingPanel key={`tracking-${active.id}`} active={active} access={access} busy={busy} perform={perform} onUpdate={onUpdate} />
      <SandboxPanel key={`sandbox-${active.id}`} active={active} />
      <section className="case-card"><h3>CSC / Assisted-Operator Access</h3>
        <p>Generate a 60-minute assistance code so a verified CSC / Seva Kendra operator can help fill this case without seeing your other cases or vault.</p>
        <div className="case-actions">
          <button type="button" disabled={busy} onClick={() => perform(async () => {
            const res = await operatorRequest("/delegations", { case_id: active.id, expires_minutes: 60, confirmed: true });
            setIssuedCode(res);
            setDelegations((await operatorRequest(`/cases/${active.id}/delegations`)).delegations || []);
          })}>Generate CSC assistance code</button>
        </div>
        {issuedCode && <p role="status"><strong>Share this code with your operator:</strong> <code>{issuedCode.code}</code></p>}
        {delegations.filter((item) => item.active).map((item) => <p key={item.id}>
          Active assistance {item.operator_username ? `(${item.operator_username})` : "(awaiting operator)"}{" "}
          <button type="button" disabled={busy} onClick={() => perform(async () => {
            await operatorRequest(`/delegations/${item.id}`, undefined, "DELETE");
            setDelegations((await operatorRequest(`/cases/${active.id}/delegations`)).delegations || []);
          })}>Revoke operator access</button>
        </p>)}
      </section>
      <section className="case-card" id="case-assessment" tabIndex={-1}><h3>{t("Published-condition assessment")}</h3><strong>{active.eligibility.status.replaceAll("_", " ")}</strong><p>{active.eligibility.scope}</p>
        {active.eligibility.applicability && <div className="case-rule">
          <p>{active.eligibility.applicability.jurisdiction}{active.eligibility.applicability.academic_year && ` · Academic year ${active.eligibility.applicability.academic_year}`}{active.eligibility.applicability.scheme_period && ` · Scheme period ${active.eligibility.applicability.scheme_period}`}</p>
          <p>{active.eligibility.applicability.explanation}</p>
          {active.eligibility.applicability.handoff_url && <a href={active.eligibility.applicability.handoff_url} target="_blank" rel="noreferrer">Check this academic year on MahaDBT 2.0</a>}
        </div>}
        {active.eligibility.comparison_status && active.eligibility.comparison_status !== active.eligibility.status && <><h4>Comparison with the published summary</h4><p>{active.eligibility.comparison_status.replaceAll("_", " ")}</p></>}
        <small>Policy version {active.eligibility.policy_version}</small>
        {!active.eligibility.checks.length && <p>No verified eligibility rules are encoded for this service. Document guidance does not establish individual eligibility.</p>}
        {active.eligibility.checks.map((check) => <div className="case-rule" key={check.id}><h4>{check.label} · {check.status.replaceAll("_", " ")}</h4><p>{check.explanation}</p><p>Your confirmed statement: {check.actual === null ? "Unknown" : String(check.actual)}. {check.reason}</p>{check.evidence && <a href={check.evidence.url} target="_blank" rel="noreferrer">Official source · {check.evidence.section}</a>}</div>)}
        <button disabled={busy} onClick={() => perform(async () => onUpdate(await caseRequest(access, "/eligibility", { expected_revision: active.revision })))}>Save assessment snapshot</button>
        {active.assessments.length > 0 && <p>{active.assessments.length} assessment snapshot(s) saved. The displayed assessment uses current facts and evidence.</p>}
      </section>
      <details className="case-card"><summary>Case activity</summary><ol>{active.events?.map((item) => <li key={item.revision}>Revision {item.revision}: {item.kind.replaceAll("_", " ")} · {new Date(item.created_at).toLocaleString()}</li>)}</ol></details>
      <CasePrivacyPanel key={`privacy-${active.id}`} active={active} access={access} busy={busy} perform={perform} onDeleted={async () => {
        onDelete();
        await refreshList();
      }} />
    </>}
  </div>;
}
