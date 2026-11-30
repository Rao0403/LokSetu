import { useEffect, useState } from "react";
import { caseRequest } from "./api.js";

export default function PreparationPanel({ active, access, busy, perform, onUpdate }) {
  const [fields, setFields] = useState({});
  const [confirmed, setConfirmed] = useState(false);
  const [dirty, setDirty] = useState(false);
  useEffect(() => { setFields(active.preparation.values); setDirty(false); }, [active.id, active.draft?.version]);
  useEffect(() => { setConfirmed(false); }, [active.preparation.input_sha256, active.preparation.status]);

  async function download() {
    const packet = await caseRequest(access, "/packet");
    const url = URL.createObjectURL(new Blob([JSON.stringify(packet, null, 2)], { type: "application/json" }));
    const link = document.createElement("a"); link.href = url; link.download = `LokSetu-${active.id.slice(-6)}-preparation.json`;
    document.body.appendChild(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <section className="case-card"><h3>Application preparation</h3><p>{active.preparation.scope}</p>
    <p>Progress: {active.preparation.status.replaceAll("_", " ")}. {active.draft ? `Saved draft version ${active.draft.version}.` : "No draft saved yet."}</p>
    <form className="case-form" onSubmit={(event) => { event.preventDefault(); perform(async () => onUpdate(await caseRequest(access, "/draft", { expected_revision: active.revision, fields }, "PUT"))); }}>
      {active.preparation.fields.map((spec) => <label key={spec.id}>{spec.label} {spec.required ? "(preparation field)" : ""}<input value={fields[spec.id] || ""} maxLength={spec.max_length} disabled={busy || active.preparation.status === "paused"} onChange={(event) => { setFields({ ...fields, [spec.id]: event.target.value }); setDirty(true); setConfirmed(false); }} /></label>)}
      <button disabled={busy || active.preparation.status === "paused"}>Save progress / corrections</button>
    </form>
    {active.preparation.missing_fields.length > 0 && <p>Missing preparation fields: {active.preparation.missing_fields.join(", ")}. You can save an incomplete draft.</p>}
    {active.draft && <div className="case-actions"><button disabled={busy || dirty} onClick={() => perform(async () => onUpdate(await caseRequest(access, `/draft/${active.preparation.status === "paused" ? "resume" : "pause"}`, { expected_revision: active.revision })))}>{active.preparation.status === "paused" ? "Resume preparation" : "Pause preparation"}</button></div>}
    {dirty && <p>Save your changes before reviewing or downloading.</p>}
    <label className="case-document"><input type="checkbox" checked={confirmed} disabled={busy || dirty || !active.draft || active.preparation.status === "paused" || active.preparation.missing_fields.length > 0} onChange={(event) => setConfirmed(event.target.checked)} />I reviewed the saved fields and understand the unresolved requirements. This does not submit an application.</label>
    <div className="case-actions"><button disabled={busy || dirty || !confirmed || active.preparation.status === "paused"} onClick={() => perform(async () => onUpdate(await caseRequest(access, "/draft/review", { expected_revision: active.revision, confirmed: true })))}>Confirm review</button><button disabled={busy || dirty || !active.preparation.review_valid} onClick={() => perform(download)}>Download preparation sheet</button></div>
    {active.preparation.review_valid ? <p>Your review matches the saved facts, documents and evidence.</p> : active.draft?.reviewed_revision && <p>The saved review is out of date. Review again after checking the changes.</p>}
    {active.draft?.history.length > 0 && <details><summary>Saved correction history</summary>{active.draft.history.map((item) => <div key={item.version}><h4>Draft {item.version}</h4><dl>{Object.entries(item.fields).map(([key, value]) => <div key={key}><dt>{active.preparation.fields.find((spec) => spec.id === key)?.label || key}</dt><dd>{value || "Not provided"}</dd></div>)}</dl></div>)}</details>}
    <h4>Continue on an official portal</h4><p>Confirm current requirements there and enter the final form yourself. LokSetu has not submitted this preparation sheet.</p>
    {active.handoff_urls.map((url) => <p key={url}><a href={url} target="_blank" rel="noreferrer">{new URL(url).hostname}</a></p>)}
  </section>;
}
