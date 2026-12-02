import { regional, useLocale } from "./locale.jsx";
import { useEffect, useState } from "react";
import { caseRequest } from "./api.js";
import { VoiceInput } from "./VoiceControls.jsx";

export default function FactAssistance({ active, access, busy, perform, onUpdate }) {
  const { t, locale } = useLocale();
  const { question, proposal, reuse, model_available: modelAvailable } = active.fact_assistance;
  const [reply, setReply] = useState("");
  const [allowModel, setAllowModel] = useState(false);
  const [editing, setEditing] = useState(false);
  const [corrected, setCorrected] = useState("");
  const [feedback, setFeedback] = useState("");
  const [skipReuse, setSkipReuse] = useState(null);

  useEffect(() => {
    setReply(""); setAllowModel(false); setEditing(false); setFeedback("");
  }, [question?.field, proposal?.id]);

  function suggest(event) {
    event.preventDefault();
    perform(async () => {
      const result = await caseRequest(access, "/fact-assistance/propose", {
        expected_revision: active.revision, field: question.field, reply: reply.trim(), use_model: allowModel,
      });
      await onUpdate(result.case);
      setFeedback(result.message || "");
    });
  }

  function decide(decision) {
    const data = { expected_revision: active.revision, proposal_id: proposal.id, decision };
    if (decision === "correct") {
      data.value = proposal.type === "boolean" ? corrected === "true" : proposal.type === "number" ? Number(corrected) : corrected.trim();
    }
    perform(async () => { await onUpdate(await caseRequest(access, "/fact-assistance/decide", data)); });
  }

  if (!question && !proposal) return null;
  const display = proposal?.type === "boolean" ? t(proposal.value ? "Yes" : "No") : proposal?.value;
  const offerReuse = reuse && skipReuse !== reuse.id;

  return <section className="case-card" id="guided-facts" tabIndex={-1} aria-label="Guided fact collection">
    <h3>{t("Answer a question about your case")}</h3>
    {question && offerReuse && <div className="case-rule">
      <p>{t(question.question)}</p>
      <p><strong>{t(reuse.value)}</strong></p>
      <p>{t("Confirmed in {service} on {date}.", { service: t(reuse.source_service),
        date: new Date(reuse.source_confirmed_at).toLocaleDateString(regional[locale]) })}</p>
      <p>{t("Use this detail if it applies to the applicant in this case.")}</p>
      <div className="case-actions">
        <button type="button" disabled={busy} onClick={() => perform(async () => {
          await onUpdate(await caseRequest(access, "/fact-assistance/reuse", {
            expected_revision: active.revision, suggestion_id: reuse.id, confirmed: true,
          }));
        })}>{t("Use this detail")}</button>
        <button type="button" disabled={busy} onClick={() => setSkipReuse(reuse.id)}>{t("Enter a different answer")}</button>
      </div>
    </div>}
    {question && !offerReuse && <form className="case-form" onSubmit={suggest}>
      <label>{t(question.question)}<textarea required rows={2} maxLength={400} disabled={busy} value={reply}
        autoFocus={Boolean(reuse && skipReuse === reuse.id)}
        placeholder="Use fictional details while testing" onChange={(event) => { setReply(event.target.value); setFeedback(""); }} /></label>
      {modelAvailable && <label className="case-check"><input type="checkbox" checked={allowModel} disabled={busy}
        onChange={(event) => setAllowModel(event.target.checked)} />Use OpenAI to interpret this reply if needed</label>}
      <VoiceInput maxLength={400} disabled={busy} onUse={setReply} />
      <p>{t("Review the suggested value before it is saved as a confirmed fact.")}</p>
      {feedback && <p role="status">{feedback}</p>}
      <button disabled={busy || !reply.trim()}>{t("Suggest value")}</button>
    </form>}
    {proposal && <>
      <p><strong>Suggested {proposal.label}</strong></p>
      <p>{display} · Awaiting your confirmation</p>
      {editing ? <form className="case-form" onSubmit={(event) => { event.preventDefault(); decide("correct"); }}>
        <label>{t("Corrected value")}{proposal.type === "boolean"
          ? <select value={corrected} onChange={(event) => setCorrected(event.target.value)}><option value="true">{t("Yes")}</option><option value="false">{t("No")}</option></select>
          : <input required maxLength={100} type={proposal.type === "number" ? "number" : "text"} min="0" step="any"
            value={corrected} onChange={(event) => setCorrected(event.target.value)} />}</label>
        <div className="case-actions">
          <button disabled={busy || !corrected.trim()}>{t("Confirm corrected value")}</button>
          <button type="button" disabled={busy} onClick={() => setEditing(false)}>{t("Cancel correction")}</button>
        </div>
      </form> : <div className="case-actions">
        <button type="button" disabled={busy} onClick={() => decide("confirm")}>{t("Confirm value")}</button>
        <button type="button" disabled={busy} onClick={() => { setCorrected(String(proposal.value)); setEditing(true); }}>{t("Correct suggestion")}</button>
        <button type="button" disabled={busy} onClick={() => decide("dismiss")}>{t("Dismiss suggestion")}</button>
      </div>}
    </>}
  </section>;
}
