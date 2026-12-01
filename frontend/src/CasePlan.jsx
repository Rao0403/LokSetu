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

export default function CasePlan({ active, access, busy, perform }) {
  const [result, setResult] = useState(null);
  const plan = result?.caseView === active ? result.plan : null;
  const changed = plan?.revision != null && plan.revision !== active.revision;
  const destination = plan && destinations[plan.step.destination];

  return <div className="case-plan">
    <h4>What should I do next?</h4>
    <button disabled={busy} onClick={() => perform(async () => {
      const nextPlan = await caseRequest(access, "/plan");
      setResult({ caseView: active, plan: nextPlan });
    })}>Get next step</button>
    {changed ? <p role="status">Your case changed. Refresh it before getting the next step again.</p> : plan && <>
      <div role="status"><p><strong>{plan.step.title}</strong></p><p>{plan.step.detail}</p></div>
      {destination && <a href={`#${destination[0]}`}>{destination[1]}</a>}
      <details>
        <summary>How this step was chosen</summary>
        <ol>{plan.trace.map((item) => <li key={item.phase}>
          {item.phase === "case_progress" ? "Checked saved case progress" : "Selected a next step"} · {item.outcome.replaceAll("_", " ")}
        </li>)}</ol>
      </details>
    </>}
  </div>;
}
