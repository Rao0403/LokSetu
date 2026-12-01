import { useEffect, useState } from "react";
import { caseRequest } from "./api.js";

export default function PreparationPanel({ active, access, busy, perform, onUpdate }) {
  const preparation = active.preparation;
  const [fields, setFields] = useState(preparation.values);
  const [confirmed, setConfirmed] = useState(false);
  const [dirty, setDirty] = useState(false);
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
    const url = URL.createObjectURL(new Blob([JSON.stringify(packet, null, 2)], { type: "application/json" }));
    const link = document.createElement("a"); link.href = url; link.download = `LokSetu-${active.id.slice(-6)}-preparation.json`;
    document.body.appendChild(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <section className="case-card" id="application-preparation" tabIndex={-1} aria-labelledby="preparation-title"><h3 id="preparation-title">Application preparation</h3><p>{preparation.scope}</p>
    {active.draft && <p>{paused ? "Preparation paused." : `Saved draft version ${active.draft.version}.`}</p>}
    {preparation.case_fields.length > 0 && <dl className="case-facts">
      {preparation.case_fields.map((field) => <div key={field.id}><dt>{field.label}</dt><dd>
        {field.value ?? "Awaiting your confirmation"}
        {field.value !== null && <small>{preparation.field_provenance[field.id].collection ? "Confirmed guided reply" : "Confirmed case fact"}</small>}
        <a href="#case-facts">{field.value === null ? "Confirm in Your facts" : "Update in Your facts"}</a>
      </dd></div>)}
    </dl>}
    <form className="case-form" onSubmit={save}>
      {preparation.fields.map((spec) => {
        const saved = preparation.field_provenance[spec.id] && fields[spec.id] === preparation.values[spec.id];
        return <div key={spec.id}>
          <label htmlFor={`prep-${spec.id}`}>{spec.label}{spec.required && " (required for review)"}
            <input id={`prep-${spec.id}`} value={fields[spec.id] || ""} maxLength={spec.max_length}
              aria-describedby={saved ? `prep-source-${spec.id}` : undefined}
              disabled={busy || paused} onChange={(event) => {
                setFields({ ...fields, [spec.id]: event.target.value }); setDirty(true); setConfirmed(false);
              }} />
          </label>
          {saved && <small id={`prep-source-${spec.id}`}>Saved from your entry on this sheet</small>}
        </div>;
      })}
      <button disabled={busy || paused || !dirty}>Save progress / corrections</button>
    </form>
    {missing.length > 0 && <p>Needed for review: {missing.map((spec) => spec.label).join(", ")}. You can save an incomplete draft.</p>}
    {active.draft && <div className="case-actions"><button disabled={busy || dirty} onClick={() => perform(async () => onUpdate(await caseRequest(access, `/draft/${paused ? "resume" : "pause"}`, { expected_revision: active.revision })))}>{paused ? "Resume preparation" : "Pause preparation"}</button></div>}
    <h4>Review and download</h4>
    <p>{preparation.handoff.requirements_scope}</p>
    {active.readiness.blockers.length > 0 && <details><summary>Items to check before applying</summary>
      <ul>{active.readiness.blockers.map((item) => <li key={item}>{item}</li>)}</ul>
    </details>}
    {dirty && <p>Save your changes before reviewing or downloading.</p>}
    <label className="case-document"><input type="checkbox" checked={confirmed} disabled={!canReview} onChange={(event) => setConfirmed(event.target.checked)} />I reviewed the saved fields and understand what I still need to check.</label>
    <div className="case-actions"><button disabled={!canReview || !confirmed} onClick={review}>Confirm review</button><button disabled={busy || dirty || !preparation.review_valid} onClick={() => perform(download)}>Download preparation sheet</button></div>
    {preparation.review_valid ? <p>Your review matches the saved facts, documents and evidence.</p> : preparation.status === "reviewed" && <p>The saved review is out of date. Review again after checking the changes.</p>}
    {active.draft?.history.length > 0 && <details><summary>Saved correction history</summary>{active.draft.history.map((item) => <div key={item.version}><h4>Draft {item.version}</h4><dl>{Object.entries(item.fields).map(([key, value]) => <div key={key}><dt>{preparation.fields.find((spec) => spec.id === key)?.label || key}</dt><dd>{value || "Not provided"}</dd></div>)}</dl></div>)}</details>}
    <h4>Continue on an official portal</h4><p>{preparation.handoff.instructions}</p>
    <p>Enter the application yourself on the official portal. Opening the link leaves your saved preparation in LokSetu.</p>
    {preparation.handoff.links.map(({ url, label }) => <p key={url}><a href={url} target="_blank" rel="noreferrer">{label}</a></p>)}
  </section>;
}
