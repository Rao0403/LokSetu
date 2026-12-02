import { useLocale } from "./locale.jsx";
import { useState } from "react";
import { caseRequest } from "./api.js";

const destinations = {
  "guided-facts": ["guided-facts", "Open guided questions"],
  "case-facts": ["case-facts", "Open your facts"],
  assessment: ["case-assessment", "Open the assessment"],
  documents: ["case-documents", "Open the document checklist"],
  preparation: ["application-preparation", "Open application preparation"],
  policy: ["case-policy", "Open policy and evidence changes"],
  tracking: ["case-tracking", "Open application status"],
};

const phaseNames = {
  case_progress: "Checked saved case progress",
  model_choice: "Model choice",
  specialist: "Specialist check",
  next_step: "Selected a next step",
};

export default function CasePlan({ active, access, busy, perform, modelAvailable }) {
  const { t } = useLocale();
  const [result, setResult] = useState(null);
  const [focus, setFocus] = useState("general");
  const plan = result?.caseView === active ? result.plan : null;
  const changed = plan?.revision != null && plan.revision !== active.revision;
  const destination = plan && destinations[plan.step.destination];

  function requestStep() {
    perform(async () => {
      const nextPlan = await caseRequest(access, "/plan", modelAvailable ? { focus } : undefined);
      setResult({ caseView: active, plan: nextPlan });
    });
  }

  return <div className="case-plan">
    <h4>{t("What should I do next?")}</h4>
    {modelAvailable && <div className="case-form">
      <label>What would you like to focus on?
        <select aria-describedby="case-planning-disclosure" disabled={busy} value={focus} onChange={(event) => setFocus(event.target.value)}>
          <option value="general">Overall next step</option>
          <option value="documents">Documents</option>
          <option value="preparation">{t("Preparation sheet")}</option>
        </select>
      </label>
      <p id="case-planning-disclosure">When more than one step applies, OpenAI receives your selected focus and the available action labels.</p>
    </div>}
    <button disabled={busy} onClick={requestStep}>{t("Get next step")}</button>
    {changed ? <p role="status">Your case changed. Refresh it before getting the next step again.</p> : plan && <>
      <div role="status"><p><strong>{t(plan.step.title)}</strong></p><p>{t(plan.step.detail)}</p></div>
      {plan.step.status !== "try_again" && plan.mode === "model_assisted" && <p>Model-assisted recommendation</p>}
      {plan.step.status !== "try_again" && plan.mode === "local_fallback" && <p>Showing the local recommendation.</p>}
      {destination && <a href={`#${destination[0]}`}>{t(destination[1])}</a>}
      <details>
        <summary>How this step was chosen</summary>
        <ol>{plan.trace.map((item) => <li key={item.phase}>
          {phaseNames[item.phase]}{item.phase === "specialist" && ` (${item.tool})`} · {item.outcome.replaceAll("_", " ")}
        </li>)}</ol>
        {plan.evidence_ids.length > 0 && <p>Reviewed references used: {plan.evidence_ids.length}. Open the linked case section to see the sources.</p>}
      </details>
    </>}
  </div>;
}
