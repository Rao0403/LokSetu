import { useLocale } from "./locale.jsx";
import { VoiceInput } from "./VoiceControls.jsx";
import { useEffect, useState } from "react";
import { caseRequest, goalRequest } from "./api.js";
import { OfficialOptionDetails, taskLabels } from "./AssistantCards.jsx";
const taskStates = {
  completed: "Completed", handed_off: "Handed off", waiting_for_dependency: "Waiting for an earlier step",
  waiting_for_you: "Ready for you", waiting_for_case: "Waiting for case review", blocked: "Needs verification",
  waiting_for_department: "Awaiting simulated review", correction_required: "Synthetic replacement proof requested",
  sandbox_rejected: "Rejected in simulation", sandbox_case_removed: "Linked case was deleted",
  awaiting_receipt: "Simulated receipt pending", sandbox_review_needed: "Review a new fictional packet",
  replacement_needed: "Share the requested synthetic replacement",
  sandbox_documents_needed: "Confirm and share synthetic documents",
  waiting_for_information: "Needs your information", needs_official_verification: "Needs official verification",
  waiting_for_document_review: "Needs document review", waiting_for_preparation: "Missing preparation details",
  document_conflict: "Resolve conflicting document information",
};

const updateLabels = {
  correction_required: "A simulated officer requested replacement income proof.",
  waiting_for_department: "The simulated department received the application.",
  sandbox_rejected: "The simulated department rejected the application.",
  awaiting_receipt: "Check the case for the simulated receipt before trying again.",
  sandbox_review_needed: "Review a new fictional packet to continue.",
  replacement_needed: "Confirm and share replacement income proof in the Revenue case.",
  blocked: "This option needs a verified official route before it can advance.",
  needs_official_verification: "A requirement or evidence change needs review.",
  document_conflict: "A shared document and the saved case record differ. Review them before using the shared fields.",
};

export default function GoalWorkspace({ initialDescription, selectedId, onSelect, onOpenCase, onContinue, onBusy, liveSearch }) {
  const { locale, t } = useLocale();
  const [description, setDescription] = useState(initialDescription);
  const [search, setSearch] = useState(false);
  const [question, setQuestion] = useState("");
  const [goals, setGoals] = useState([]);
  const [goal, setGoal] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);

  useEffect(() => {
    goalRequest().then((result) => setGoals(result.goals)).catch((err) => setError(err.message));
  }, []);
  useEffect(() => {
    if (!selectedId || busy) return;
    let active = true;
    const refresh = () => goalRequest(`/${selectedId}`).then((record) => {
      if (active) setGoal(record);
    }).catch((err) => { if (active) setError(err.message); });
    refresh();
    const timer = window.setInterval(refresh, 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, [selectedId, busy]);

  async function perform(action) {
    if (busy) return;
    setBusy(true); onBusy(true); setError("");
    try { await action(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); onBusy(false); }
  }

  async function start(event) {
    event.preventDefault();
    await perform(async () => {
      const created = await goalRequest("", { description, search_official: search && liveSearch, locale });
      setGoal(created); onSelect(created.id); setDescription("");
      setQuestion("");
      setGoals((await goalRequest()).goals);
    });
  }

  const current = goal?.id === selectedId ? goal : null;
  const active = current?.state === "active";
  const terminal = current?.tasks.every((task) => ["completed", "handed_off"].includes(task.status));
  const departmentTasks = current?.tasks.filter((task) => task.kind === "sandbox_tracking") || [];
  const finished = current?.tasks.filter((task) => ["completed", "handed_off"].includes(task.status)).length || 0;
  const simulationComplete = current?.sandbox_dependencies && departmentTasks.length > 0 && departmentTasks.every((task) => task.observation?.status === "approved");

  return <div className="case-workspace" aria-busy={busy}>
    <header><h2>{t("My goals")}</h2><p>Save what you want to achieve and follow the options that can help.</p></header>
    {error && <p role="alert" className="query-alert">{error}</p>}
    <form className="case-card case-form" onSubmit={start}>
      <label>{t("What is your goal?")}<textarea required maxLength={400} rows={3} value={description} disabled={busy}
        onChange={(event) => setDescription(event.target.value)} /></label>
      {liveSearch && <label className="case-check"><input type="checkbox" checked={search} disabled={busy}
        onChange={(event) => setSearch(event.target.checked)} /> Search official websites for more options. Use public wording without personal details.</label>}
      {description.length > 400 && <p>Shorten the goal to 400 characters to save it.</p>}
      <VoiceInput key={locale} maxLength={400} disabled={busy} onUse={setDescription} />
      <button disabled={busy || !description.trim() || description.length > 400}>{t("Save goal")}</button>
    </form>
    {goals.length > 0 && <section className="case-card"><h3>{t("Saved goals")}</h3><div className="case-actions">
      {goals.map((item) => <button key={item.id} disabled={busy} aria-pressed={selectedId === item.id}
        onClick={() => { setConfirmCancel(false); setQuestion(""); onSelect(item.id); }}>{item.description}</button>)}
    </div></section>}
    {current && <section className="case-card" aria-label={t("Goal progress")}>
      <h3>{current.description}</h3>
      <button type="button" disabled={busy} onClick={() => onContinue(current.id)}>{t("Continue in conversation")}</button>
      <p role="status">{t(active ? terminal ? "All planned steps recorded" : t("Goal active") : `Goal ${current.state}`)}</p>
      <div className="journey-update">
        <label>{t(simulationComplete ? "Overall goal progress" : "Journey progress")} <progress value={finished} max={current.tasks.length || 1}>{finished} / {current.tasks.length}</progress></label>
        <p>{t("{done} of {total} current steps recorded", { done: finished, total: current.tasks.length })}</p>
      </div>
      {simulationComplete && <p>{t("Simulated department journey complete.")}</p>}
      {current.discovery_notice && <p>{current.discovery_notice}</p>}
      {active && !current.sandbox_dependencies && current.sandbox_available &&
        <button disabled={busy} onClick={() => perform(async () => {
          setGoal(await goalRequest(`/${current.id}/sandbox`, { expected_revision: current.revision, confirmed: true }));
        })}>{t("Add simulated department journey")}</button>}
      {current.tasks.some((task) => updateLabels[task.status] || task.observation?.status === "approved") &&
        <section aria-label="Goal updates" aria-live="polite">
          <h4>{t("Updates")}</h4>
          <ul>{current.tasks.filter((task) => updateLabels[task.status] || task.observation?.status === "approved").map((task) =>
            <li key={task.key}>{task.title} · {updateLabels[task.status] || "The simulated department approved the application."}</li>
          )}</ul>
        </section>}
      <div className="case-actions">{[current.state === "paused" ? "resume" : "pause", "cancel"].map((action) => (
        <button key={action} disabled={busy || current.state === "cancelled"} onClick={() => {
          if (action === "cancel" && !confirmCancel) return setConfirmCancel(true);
          perform(async () => {
            setGoal(await goalRequest(`/${current.id}/state`, { action, expected_revision: current.revision }));
            setConfirmCancel(false);
          });
        }}>{t(action === "cancel" && confirmCancel ? t("Confirm cancellation") : `${action[0].toUpperCase()}${action.slice(1)} goal`)}</button>
      ))}</div>
      {current.candidates.map((candidate) => <div className="case-rule" key={candidate.id}>
        <h4>{t(candidate.title)}</h4>
        <p>{t(candidate.source === "reviewed_catalog" ? t("Reviewed service") : candidate.source === "live_official" ? t("Live official guidance") : t("Official guidance still needed"))}</p>
        {candidate.retrieved_at && <p>Source checked {new Date(candidate.retrieved_at).toLocaleDateString()}</p>}
        <OfficialOptionDetails option={candidate} />
        <ol>{current.tasks.filter((task) => task.candidate === candidate.id).map((task) => <li key={task.key}>
          <p>{t(taskLabels[task.kind] || task.kind)} · {t(taskStates[task.status] || task.status.replaceAll("_", " "))}</p>
          {task.status === "waiting_for_dependency" && task.depends_on.map((key) => current.tasks.find((item) => item.key === key))
            .filter((item) => item && item.candidate !== task.candidate).map((item) =>
              <small key={item.key}>{t("Waiting for {service}", { service: item.title })}</small>)}
          {task.observation && <p>Simulated reference <code>{task.observation.application_id}</code></p>}
          {task.case_id && task.kind === "open_case" && <button disabled={busy} onClick={() => perform(async () => onOpenCase(await caseRequest({ id: task.case_id })))}>{t("View guided case")}</button>}
          {active && task.status === "waiting_for_you" && <button disabled={busy} onClick={() => perform(async () => {
            setGoal(await goalRequest(`/${current.id}/tasks/${task.key}/confirm`, { expected_revision: current.revision, confirmed: true }));
          })}>{task.kind === "open_case" ? t("Create guided case") : t("Record official handoff")}</button>}
        </li>)}</ol>
      </div>)}
      {active && current.candidates.length < 6 && <form className="case-form" onSubmit={(event) => {
        event.preventDefault();
        perform(async () => {
          setGoal(await goalRequest(`/${current.id}/research`, { question, expected_revision: current.revision, locale }));
          setQuestion("");
        });
      }}>
        <label>{t("Look for other options")}<textarea required rows={2} maxLength={400} value={question} disabled={busy}
          onChange={(event) => setQuestion(event.target.value)} /></label>
        {liveSearch && <p>This can search official websites. Leave out personal details.</p>}
        <button disabled={busy || !question.trim()}>{t("Find more options")}</button>
      </form>}
      {current.events.length > 0 && <details><summary>{t("Goal activity")}</summary><ol>{current.events.map((event) =>
        <li key={event.revision}><p>{event.kind.startsWith("confirmed:") ? "Task confirmed" : event.kind.replaceAll("_", " ")} · {new Date(event.at).toLocaleString()}</p>
          {event.changes.length > 0 && <ul>{event.changes.map((change) => {
            const task = current.tasks.find((item) => item.key === change.key);
            return <li key={change.key}>{task ? `${task.title} · ${taskLabels[task.kind]}` : "Earlier task"} · {taskStates[change.status]}</li>;
          })}</ul>}
        </li>)}</ol></details>}
    </section>}
  </div>;
}
