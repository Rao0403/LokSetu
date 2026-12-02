import { useState } from "react";
import FactAssistance from "./FactAssistance.jsx";
import SandboxPanel from "./SandboxPanel.jsx";
import { useLocale } from "./locale.jsx";
import { casePacketPdf, downloadFile } from "./api.js";

export const taskLabels = {
  open_case: "Open a guided case", review_packet: "Review the preparation packet",
  handoff: "Continue with official guidance", verify: "Verify the official route",
  sandbox_tracking: "Follow simulated department application", sandbox_preparation: "Prepare simulated department packet",
  clarify_information: "Clarify missing case information", research_requirement: "Verify unresolved requirements",
  check_requirements: "Check document requirements", confirm_documents: "Review available documents",
  check_eligibility: "Check reviewed eligibility conditions", prepare_application: "Prepare the application",
  verify_prerequisite: "Verify the prerequisite",
};

export function OfficialOptionDetails({ option }) {
  const fields = { authority: "Responsible authority", jurisdiction: "Jurisdiction", purpose: "What it provides",
    relevance: "Why it may help", conditions: "Published conditions", missing: "Information to clarify",
    documents: "Published documents or application requirements", route: "Published application route" };
  return <>
    {option.match_status === "potential_service" && <p>Potential option · confirm requirements with the authority</p>}
    {Object.entries(fields).filter(([key]) => option[key]).map(([key, label]) =>
      <p key={key}><strong>{label}</strong> · {option[key]}</p>)}
    {option.guidance?.map((line) => <p key={line}>{line}</p>)}
    {option.urls.map((url) => <p key={url}><a href={url} target="_blank" rel="noreferrer">
      {option.official_sources?.find((item) => item.url === url)?.title || new URL(url).hostname}</a></p>)}
  </>;
}

export function OptionsCard({ proposal, busy, onApprove, approved }) {
  const { t } = useLocale();
  const [selected, setSelected] = useState(() => [proposal.candidates[0].id]);
  const [simulate, setSimulate] = useState(false);
  const [reuse, setReuse] = useState(false);
  const simulation = proposal.candidates.find((option) => selected.includes(option.id) && option.capabilities.sandbox_prerequisite
    && option.capabilities.document_reuse);
  return <section className="case-card" aria-label="Options and proposed plan">
    <h3>{t("Options for your goal")}</h3>
    {proposal.candidates.map((option) => <div className="case-rule" key={option.id}>
      <label className="case-check"><input type="checkbox" checked={selected.includes(option.id)} disabled={busy || approved}
        onChange={(event) => setSelected(event.target.checked ? [...selected, option.id] : selected.filter((id) => id !== option.id))} />
        {t(option.title)}
      </label>
      {option.reason && <p>{t(option.reason)}</p>}
      {option.match_status === "preliminary_catalog_match" && <p>Preliminary match · review your eligibility in the guided case</p>}
      <p>{t(option.capabilities.guided_case ? "Guided case and preparation" : "Official guidance and handoff")}</p>
      {option.evidence && <a href={option.evidence.url} target="_blank" rel="noreferrer">{option.evidence.title}</a>}
      {!option.capabilities.guided_case && <OfficialOptionDetails option={option} />}
    </div>)}
    {proposal.notice && <p>{t(proposal.notice)}</p>}
    {simulation && <label className="case-check"><input type="checkbox" checked={simulate} disabled={busy || approved} onChange={(event) => setSimulate(event.target.checked)} />
      {t("Include the simulated Revenue and Education journey and its income certificate case")}
    </label>}
    {simulate && simulation && proposal.reusable_revenue && <label className="case-check">
      <input type="checkbox" checked={reuse} disabled={busy || approved} onChange={(event) => setReuse(event.target.checked)} />
      Use my completed simulated Revenue case ({proposal.reusable_revenue.reference}). Ask me before sharing the certificate.
    </label>}
    {selected.length > 0 && <div className="case-rule">
      <h4>{t("Proposed steps")}</h4>
      <ol>{proposal.candidates.filter((option) => selected.includes(option.id)).map((option) =>
        <li key={option.id}>{t(option.title)} · {proposal.tasks?.filter((task) => task.candidate === option.id)
          .map((task) => t(taskLabels[task.kind] || task.kind)).join(" · ")}</li>)}
        {simulate && simulation && <li>{reuse && proposal.reusable_revenue
          ? "Reuse the completed simulated Revenue prerequisite."
          : t("Run the fictional Revenue prerequisite before simulated Education submission.")}</li>}
      </ol>
    </div>}
    <p>{t("Approval saves this goal and opens the selected guided cases. Sharing documents and sending applications each require their own approval.")}</p>
    <button type="button" disabled={busy || approved || !selected.length}
      onClick={() => onApprove(proposal.plan_id, selected, Boolean(simulate && simulation), Boolean(simulate && simulation && reuse && proposal.reusable_revenue))}>
      {t(approved ? "Plan approved" : "Approve selected plan")}</button>
  </section>;
}

function InlinePreparation({ progress, busy, perform, onUpdate, caseRequest }) {
  const { t } = useLocale();
  const preparation = progress.preparation;
  const [values, setValues] = useState(preparation.values);
  const [reviewed, setReviewed] = useState(false);
  const missing = preparation.fields.filter((field) => field.required && !String(values[field.id] || "").trim());
  return <details className="case-rule">
    <summary>{t("Application preparation")}</summary>
    {preparation.case_fields.map((field) => <p key={field.id}>{t(field.label)} · {field.value ?? t("Awaiting your confirmation")}</p>)}
    <form className="case-form" onSubmit={(event) => {
      event.preventDefault();
      perform(async () => onUpdate(await caseRequest({ id: progress.case_id }, "/draft",
        { expected_revision: progress.revision, fields: values }, "PUT")));
    }}>
      {preparation.fields.map((field) => <label key={field.id}>{t(field.label)}
        {field.options ? <select value={values[field.id] || ""} disabled={busy} onChange={(event) => setValues({ ...values, [field.id]: event.target.value })}>
          <option value="">{t("Choose a step")}</option>{field.options.map((option) => <option value={option} key={option}>{t(option)}</option>)}
        </select> : <input value={values[field.id] || ""} disabled={busy} maxLength={field.max_length}
          onChange={(event) => setValues({ ...values, [field.id]: event.target.value })} />}
      </label>)}
      <button disabled={busy || preparation.status === "paused"}>{t("Save progress / corrections")}</button>
    </form>
    <button type="button" disabled={busy || JSON.stringify(values) !== JSON.stringify(preparation.values)}
      onClick={() => perform(async () => downloadFile(await casePacketPdf({ id: progress.case_id }), "LokSetu-preparation.pdf"))}>
      Download preparation PDF
    </button>
    {preparation.status !== "not_started" && preparation.status !== "paused" && !missing.length
      && !preparation.review_valid && JSON.stringify(values) === JSON.stringify(preparation.values) && <>
      <label className="case-check"><input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} />
        {t("I reviewed the saved fields and understand what I still need to check.")}
      </label>
      <button type="button" disabled={busy || !reviewed} onClick={() => perform(async () => onUpdate(await caseRequest(
        { id: progress.case_id }, "/draft/review", { expected_revision: progress.revision, expected_input_sha256: preparation.input_sha256, confirmed: true }
      )))}>{t("Confirm review")}</button>
    </>}
  </details>;
}

export function NextActionCard({ progress, busy, perform, onUpdate, onOpen, caseRequest }) {
  const { t } = useLocale();
  const tracking = progress.goal?.tasks.filter((task) => task.kind === "sandbox_tracking") || [];
  const certificate = tracking.find((task) => task.observation?.department === "revenue" && task.observation?.status === "approved");
  return <section className="case-card" aria-label="Current next step">
    <p>{progress.goal?.description || t(progress.case_title)}</p>
    <h3>{t(progress.step.title)}</h3>
    {certificate && <p className="journey-update">{t("Simulated Revenue issued the income certificate. The Education case can use it after you confirm and share it.")}</p>}
    {progress.step.detail && <p>{t(progress.step.detail)}</p>}
    {progress.suggested_documents?.length > 0 && <p>Saved proofs to review: {progress.suggested_documents.map((item) => item.title).join(", ")}</p>}
    {progress.step.destination === "simulation" && <details className="case-rule" key={progress.case_id}>
      <summary>Review the simulated application here</summary>
      <SandboxPanel active={{ id: progress.case_id, service_id: progress.service_id, revision: progress.revision }} />
    </details>}
    {progress.case_id && <button type="button" disabled={busy} onClick={() => onOpen(progress.case_id, progress.step.destination)}>
      {t("Open this step in the case")}
    </button>}
    {progress.fact_assistance && <FactAssistance key={progress.case_id} active={progress} access={{ id: progress.case_id }}
      busy={busy} perform={perform} onUpdate={onUpdate} />}
    {progress.preparation && <InlinePreparation key={`${progress.case_id}:${progress.revision}`}
      progress={progress} busy={busy} perform={perform} onUpdate={onUpdate} caseRequest={caseRequest} />}
    {progress.goal?.candidates.filter((option) => option.source === "live_official").map((option) => <p key={option.id}>
      <a href={option.urls[0]} target="_blank" rel="noreferrer">{option.title}</a> · {t("Official guidance and handoff")}
    </p>)}
  </section>;
}
