import { useLocale } from "./locale.jsx";
import { useEffect, useState } from "react";
import { casePacketPdf, caseRequest, documentRequest, downloadFile, downloadJson } from "./api.js";

export default function PreparationPanel({ active, access, busy, perform, onUpdate }) {
  const { t } = useLocale();
  const preparation = active.preparation;
  const [fields, setFields] = useState(preparation.values);
  const [confirmed, setConfirmed] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [shared, setShared] = useState(null);
  useEffect(() => { setFields(preparation.values); setDirty(false); }, [active.draft?.version]);
  useEffect(() => { setConfirmed(false); }, [preparation.input_sha256, preparation.status]);
  const paused = preparation.status === "paused";
  const missing = preparation.fields.filter((spec) => preparation.missing_fields.includes(spec.id));
  const canReview = !busy && !dirty && Boolean(active.draft) && !paused && !missing.length && !preparation.review_valid;

  function save(event) {
    event.preventDefault();
    perform(async () => onUpdate(await caseRequest(access, "/draft", { expected_revision: active.revision, fields }, "PUT")));
  }

  function review() {
    perform(async () => onUpdate(await caseRequest(access, "/draft/review", {
      expected_revision: active.revision, expected_input_sha256: preparation.input_sha256, confirmed: true,
    })));
  }

  async function download() {
    const packet = await caseRequest(access, "/packet");
    downloadJson(packet, `LokSetu-${active.id.slice(-6)}-preparation.json`);
  }

  return <section className="case-card" id="application-preparation" tabIndex={-1} aria-labelledby="preparation-title"><h3 id="preparation-title">{t("Application preparation")}</h3><p>{preparation.scope}</p>
    {active.draft && <p>{paused ? t("Preparation paused.") : `Saved draft version ${active.draft.version}.`}</p>}
    {preparation.case_fields.length > 0 && <dl className="case-facts">
      {preparation.case_fields.map((field) => <div key={field.id}><dt>{t(field.label)}</dt><dd>
        {field.value ?? t("Awaiting your confirmation")}
        {field.value !== null && <small>{t(preparation.field_provenance[field.id].collection === "confirmed_reuse" ? "Confirmed from an earlier case"
          : preparation.field_provenance[field.id].collection ? "Confirmed guided reply" : "Confirmed case fact")}</small>}
        <a href="#case-facts">{field.value === null ? "Confirm in Your facts" : "Update in Your facts"}</a>
      </dd></div>)}
    </dl>}
    <form className="case-form" onSubmit={save}>
      {preparation.fields.map((spec) => {
        const saved = preparation.field_provenance[spec.id] && fields[spec.id] === preparation.values[spec.id];
        const fieldProps = { id: `prep-${spec.id}`, value: fields[spec.id] || "", disabled: busy || paused,
          "aria-describedby": saved ? `prep-source-${spec.id}` : undefined,
          onChange: (event) => { setFields({ ...fields, [spec.id]: event.target.value }); setDirty(true); setConfirmed(false); } };
        return <div key={spec.id}>
          <label htmlFor={`prep-${spec.id}`}>{t(spec.label)}{spec.required && t(" (required for review)")}
            {spec.options ? <select {...fieldProps}><option value="">{t("Choose a step")}</option>
              {spec.options.map((option) => <option key={option} value={option}>{t(option)}</option>)}</select> : <input {...fieldProps} maxLength={spec.max_length} />}
          </label>
          {saved && <small id={`prep-source-${spec.id}`}>Saved from your entry on this sheet</small>}
        </div>;
      })}
      <button disabled={busy || paused || !dirty}>{t("Save progress / corrections")}</button>
    </form>
    <button type="button" disabled={busy} onClick={() => perform(async () => setShared(await documentRequest(`/for-case/${active.id}`)))}>
      Check shared document fields
    </button>
    {shared?.conflicts.map((item, index) => <p role="alert" key={index}>{item.field.replaceAll("_", " ")} differs between your document and this case. {item.reason}</p>)}
    {shared && !shared.conflicts.length && !Object.keys(shared.draft_suggestions).length && <p>No shared fields are available to fill this draft.</p>}
    {shared && preparation.fields.some((field) => !fields[field.id] && shared.draft_suggestions[field.id]) && <button type="button" disabled={busy || paused}
      onClick={() => perform(async () => {
        const fresh = await documentRequest(`/for-case/${active.id}`);
        setShared(fresh);
        const entries = preparation.fields.filter((field) => !fields[field.id] && fresh.draft_suggestions[field.id])
          .map((field) => [field.id, fresh.draft_suggestions[field.id]]);
        if (entries.length) { setFields({ ...fields, ...Object.fromEntries(entries) }); setDirty(true); setConfirmed(false); }
      })}>Fill empty draft fields from shared documents</button>}
    {missing.length > 0 && <p>{t("Needed for review: {fields}. You can save an incomplete draft.", { fields: missing.map((spec) => t(spec.label)).join(", ") })}</p>}
    {active.draft && <div className="case-actions"><button disabled={busy || dirty} onClick={() => perform(async () => onUpdate(await caseRequest(access, `/draft/${paused ? "resume" : "pause"}`, { expected_revision: active.revision })))}>{paused ? t("Resume preparation") : t("Pause preparation")}</button></div>}
    <h4>{t("Review and download")}</h4>
    <p>{preparation.handoff.requirements_scope}</p>
    {active.readiness.blockers.length > 0 && <details><summary>{t("Items to check before applying")}</summary>
      <ul>{active.readiness.blockers.map((item) => <li key={item}>{item}</li>)}</ul>
    </details>}
    {dirty && <p>{t("Save your changes before reviewing or downloading.")}</p>}
    <label className="case-document"><input type="checkbox" checked={confirmed} disabled={!canReview} onChange={(event) => setConfirmed(event.target.checked)} />{t("I reviewed the saved fields and understand what I still need to check.")}</label>
    <div className="case-actions"><button disabled={!canReview || !confirmed} onClick={review}>{t("Confirm review")}</button><button disabled={busy || dirty || !preparation.review_valid} onClick={() => perform(download)}>{t("Download preparation sheet")}</button></div>
    {preparation.review_valid ? <p>Your review matches the saved facts, documents and evidence.</p> : preparation.status === "reviewed" && <p>The saved review is out of date. Review again after checking the changes.</p>}
    {active.draft?.history.length > 0 && <details><summary>Saved correction history</summary>{active.draft.history.map((item) => <div key={item.version}><h4>Draft {item.version}</h4><dl>{Object.entries(item.fields).map(([key, value]) => <div key={key}><dt>{preparation.fields.find((spec) => spec.id === key)?.label || key}</dt><dd>{value || "Not provided"}</dd></div>)}</dl></div>)}</details>}
    <button type="button" disabled={busy || dirty} onClick={() => perform(async () => {
      downloadFile(await casePacketPdf(access), `LokSetu-${active.id.slice(-6)}-preparation.pdf`);
    })}>Download preparation PDF</button>
    <h4>{t("Continue on an official portal")}</h4><p>{preparation.handoff.instructions}</p>
    <p>Enter the application yourself on the official portal. Opening the link leaves your saved preparation in LokSetu.</p>
    {preparation.handoff.links.map(({ url, label }) => <p key={url}><a href={url} target="_blank" rel="noreferrer">{label}</a></p>)}
  </section>;
}
