import { useState } from "react";
import recording from "./demoReplay.json";

export default function DemoReplay() {
  const [position, setPosition] = useState(0);
  const steps = recording.steps;
  const step = steps[position];

  return <main className="case-workspace demo-replay" lang="en">
    <header>
      <a href="#">Return to LokSetu</a>
      <h1>Recorded replay</h1>
      <p>A recorded run of the fictional Revenue and Education journey. Every receipt, document and department outcome shown here is simulated. Replay makes no API requests and changes no cases.</p>
    </header>
    <section className="case-card" aria-label="Recorded flagship journey">
      <h2>College funding and income proof</h2>
      {step ? <>
        <ol className="demo-replay-steps">{steps.map((item, index) => <li key={item.id}>
          <button type="button" aria-current={position === index ? "step" : undefined}
            onClick={() => setPosition(index)}>{item.title}</button>
        </li>)}</ol>
        <article className="case-rule" aria-live="polite">
          <h3>{step.title}</h3>
          <p>{step.detail}</p>
          <p><strong>Recorded outcome</strong> {step.observation}</p>
        </article>
        <div className="case-actions">
          <button type="button" disabled={position === 0} onClick={() => setPosition(position - 1)}>Previous step</button>
          <button type="button" disabled={position === steps.length - 1} onClick={() => setPosition(position + 1)}>Next step</button>
        </div>
      </> : <p>The recorded journey is unavailable.</p>}
    </section>
  </main>;
}
