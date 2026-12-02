import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  ClipboardList,
  Clock3,
  ExternalLink,
  FileCheck2,
  History,
  Loader2,
  Search,
  Send,
  ShieldCheck
} from "lucide-react";
import { listServices, sendChat, trackApplication } from "./api.js";
import QueryWorkspace from "./QueryWorkspace.jsx";
const DemoReplay = lazy(() => import("./DemoReplay.jsx"));

const emptyProfile = {
  full_name: "Fictional Demo Applicant",
  state: "Maharashtra",
  district: "Pune",
  age: 22,
  annual_income: 240000,
  category: "OBC",
  gender: "male",
  occupation: "student",
  is_student: true,
  has_bank_account: true,
  residence_area: "urban",
  employment_status: "unemployed",
  bank_account_last4: "4321",
  aadhaar_last4: "6789"
};

const starterPrompts = [
  "I need an income certificate in Maharashtra",
  "Am I eligible for a scholarship as a student?",
  "Track application LS-20260902-DEMO0001",
  "What documents are needed for Karnataka caste certificate?"
];

function App() {
  const [view, setView] = useState("query");
  const [recorded, setRecorded] = useState(window.location.hash === "#recorded-replay");
  useEffect(() => {
    const update = () => setRecorded(window.location.hash === "#recorded-replay");
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  if (recorded) return <Suspense fallback={null}><DemoReplay /></Suspense>;
  return view === "query" ? <QueryWorkspace onOpenSimulation={() => setView("simulation")} /> : <LegacyWorkbench onOpenQueries={() => setView("query")} />;
}

function LegacyWorkbench({ onOpenQueries }) {
  const [profile, setProfile] = useState(emptyProfile);
  const [message, setMessage] = useState("");
  const [sessionId, setSessionId] = useState(null);
  const [messages, setMessages] = useState([
    { role: "assistant", content: "Tell me the service, scheme, certificate, benefit, or application status you need." }
  ]);
  const [services, setServices] = useState([]);
  const [selectedServiceId, setSelectedServiceId] = useState(null);
  const [lastResponse, setLastResponse] = useState(null);
  const [formValues, setFormValues] = useState({});
  const [trackId, setTrackId] = useState("");
  const [tracking, setTracking] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    listServices()
      .then((data) => setServices(data.services || []))
      .catch(() => setServices([]));
  }, []);

  const selectedService = useMemo(() => {
    return (
      lastResponse?.selected_service ||
      services.find((service) => service.id === selectedServiceId) ||
      null
    );
  }, [lastResponse, selectedServiceId, services]);

  useEffect(() => {
    if (!lastResponse?.form?.fields) return;
    const nextValues = {};
    lastResponse.form.fields.forEach((field) => {
      nextValues[field.id] = field.value ?? "";
    });
    setFormValues((current) => ({ ...nextValues, ...current }));
  }, [lastResponse]);

  async function handleSend(nextMessage = message, options = {}) {
    const trimmed = nextMessage.trim();
    if (!trimmed) return;
    setLoading(true);
    setError("");
    setMessages((items) => [...items, { role: "user", content: trimmed }]);
    setMessage("");
    try {
      const response = await sendChat({
        message: trimmed,
        session_id: sessionId,
        selected_service_id: options.serviceId || selectedServiceId,
        profile: normalizeProfile(profile),
        form: formValues,
        submit: options.submit || false
      });
      setSessionId(response.session_id);
      setLastResponse(response);
      if (response.selected_service?.id) setSelectedServiceId(response.selected_service.id);
      if (response.tracking) setTracking(response.tracking);
      if (response.application?.application_id) {
        setTrackId(response.application.application_id);
        setTracking({ ...response.application, created_at: new Date().toISOString() });
      }
      setMessages((items) => [...items, { role: "assistant", content: response.answer }]);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleTrack() {
    if (!trackId.trim()) return;
    setLoading(true);
    setError("");
    try {
      const response = await trackApplication(trackId.trim());
      setTracking(response);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="app-shell">
      <aside className="profile-panel">
        <button type="button" className="query-back" onClick={onOpenQueries}><Search size={16} />Query assistance</button>
        <div className="brand-row">
          <div className="brand-mark">LS</div>
          <div>
            <h1>LokSetu</h1>
            <p>Government service workflow</p>
          </div>
        </div>

        <section className="profile-grid">
          <TextInput label="Name" value={profile.full_name} onChange={(value) => setProfileValue(setProfile, "full_name", value)} />
          <SelectInput label="State" value={profile.state} options={["Maharashtra", "Karnataka", "Delhi", "Odisha", "Kerala", "Uttar Pradesh"]} onChange={(value) => setProfileValue(setProfile, "state", value)} />
          <TextInput label="District" value={profile.district} onChange={(value) => setProfileValue(setProfile, "district", value)} />
          <TextInput label="Age" type="number" value={profile.age} onChange={(value) => setProfileValue(setProfile, "age", value)} />
          <TextInput label="Annual income" type="number" value={profile.annual_income} onChange={(value) => setProfileValue(setProfile, "annual_income", value)} />
          <SelectInput label="Category" value={profile.category} options={["General", "SC", "ST", "OBC", "VJNT", "SBC", "SEBC", "Category 1", "2A", "2B", "3A", "3B"]} onChange={(value) => setProfileValue(setProfile, "category", value)} />
          <SelectInput label="Gender" value={profile.gender} options={["male", "female", "woman"]} onChange={(value) => setProfileValue(setProfile, "gender", value)} />
          <SelectInput label="Occupation" value={profile.occupation} options={["student", "farmer", "street vendor", "worker", "self-employed"]} onChange={(value) => setProfileValue(setProfile, "occupation", value)} />
          <SelectInput label="Area" value={profile.residence_area} options={["urban", "rural"]} onChange={(value) => setProfileValue(setProfile, "residence_area", value)} />
          <SelectInput label="Employment" value={profile.employment_status} options={["employed", "unemployed", "student", "self-employed"]} onChange={(value) => setProfileValue(setProfile, "employment_status", value)} />
        </section>

        <div className="toggle-row">
          <label>
            <input type="checkbox" checked={profile.is_student} onChange={(event) => setProfileValue(setProfile, "is_student", event.target.checked)} />
            Student
          </label>
          <label>
            <input type="checkbox" checked={profile.has_bank_account} onChange={(event) => setProfileValue(setProfile, "has_bank_account", event.target.checked)} />
            Bank account
          </label>
        </div>
      </aside>

      <section className="workbench">
        <div className="chat-column">
          <div className="prompt-row">
            {starterPrompts.map((prompt) => (
              <button key={prompt} type="button" onClick={() => handleSend(prompt)} title={prompt}>
                <Search size={15} />
                <span>{prompt}</span>
              </button>
            ))}
          </div>

          <div className="chat-log">
            {messages.map((item, index) => (
              <div key={`${item.role}-${index}`} className={`message ${item.role}`}>
                {item.content}
              </div>
            ))}
            {loading && (
              <div className="message assistant loading">
                <Loader2 size={16} />
                Working
              </div>
            )}
          </div>

          <form className="composer" onSubmit={(event) => { event.preventDefault(); handleSend(); }}>
            <input value={message} onChange={(event) => setMessage(event.target.value)} placeholder="Ask about a scheme, certificate, documents, eligibility, or status" />
            <button type="submit" disabled={loading} title="Send">
              <Send size={18} />
            </button>
          </form>

          {error && <div className="error-strip">{error}</div>}
        </div>

        <div className="inspector">
          <Panel title="Service Candidates" icon={<ClipboardList size={18} />}>
            {(lastResponse?.services || services.slice(0, 6)).slice(0, 6).map((service) => (
              <button
                type="button"
                className={`service-row ${selectedService?.id === service.id ? "active" : ""}`}
                key={service.id}
                onClick={() => {
                  setSelectedServiceId(service.id);
                  handleSend(`Check eligibility and documents for ${service.title}`, { serviceId: service.id });
                }}
              >
                <span>{service.title}</span>
                <small>{service.state || "Central"} · {service.kind}</small>
              </button>
            ))}
          </Panel>

          <Panel title="Eligibility" icon={<ShieldCheck size={18} />}>
            {lastResponse?.eligibility ? (
              <div>
                <StatusPill status={lastResponse.eligibility.status} />
                <p className="compact-text">{lastResponse.eligibility.summary}</p>
                <div className="check-list">
                  {lastResponse.eligibility.checks.map((check) => (
                    <span key={`${check.field}-${check.status}`} className={`check ${check.status}`}>
                      {check.field}: {check.status}
                    </span>
                  ))}
                </div>
              </div>
            ) : (
              <p className="muted">No eligibility result yet.</p>
            )}
          </Panel>

          <Panel title="Documents" icon={<FileCheck2 size={18} />}>
            {lastResponse?.documents?.length ? (
              <ul className="document-list">
                {lastResponse.documents.map((doc) => <li key={doc}>{doc}</li>)}
              </ul>
            ) : (
              <p className="muted">No document checklist yet.</p>
            )}
          </Panel>

          <Panel title="Application Draft" icon={<CheckCircle2 size={18} />}>
            {lastResponse?.form?.fields?.length ? (
              <div className="form-grid">
                {lastResponse.form.fields.map((field) => (
                  <TextInput
                    key={field.id}
                    label={field.label}
                    type={field.type === "number" ? "number" : field.type === "date" ? "date" : "text"}
                    value={formValues[field.id] ?? ""}
                    onChange={(value) => setFormValues((current) => ({ ...current, [field.id]: value }))}
                  />
                ))}
                <button className="primary-action" type="button" disabled={!selectedService || loading} onClick={() => handleSend(`Submit application for ${selectedService?.title}`, { submit: true })}>
                  <Send size={16} />
                  Submit Simulation
                </button>
              </div>
            ) : (
              <p className="muted">No form draft yet.</p>
            )}
          </Panel>

          <Panel title="Tracking" icon={<Clock3 size={18} />}>
            <div className="track-row">
              <input value={trackId} onChange={(event) => setTrackId(event.target.value)} placeholder="Application ID" />
              <button type="button" onClick={handleTrack} disabled={loading} title="Track">
                <Search size={16} />
              </button>
            </div>
            {tracking?.timeline && <Timeline items={tracking.timeline} />}
          </Panel>

          <Panel title="Citations + Audit" icon={<History size={18} />}>
            <div className="citation-list">
              {(lastResponse?.citations || []).map((source) => (
                <a key={source.url} href={source.url} target="_blank" rel="noreferrer">
                  {source.title}
                  <ExternalLink size={13} />
                </a>
              ))}
            </div>
            <div className="audit-list">
              {(lastResponse?.audit_events || []).map((event, index) => (
                <code key={`${event.event_type}-${index}`}>{event.event_type}</code>
              ))}
            </div>
          </Panel>
        </div>
      </section>
    </main>
  );
}

function Panel({ title, icon, children }) {
  return (
    <section className="panel">
      <header>
        {icon}
        <h2>{title}</h2>
      </header>
      {children}
    </section>
  );
}

function TextInput({ label, value, onChange, type = "text" }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input type={type} value={value ?? ""} onChange={(event) => onChange(type === "number" ? event.target.valueAsNumber || 0 : event.target.value)} />
    </label>
  );
}

function SelectInput({ label, value, onChange, options }) {
  return (
    <label className="field">
      <span>{label}</span>
      <select value={value ?? ""} onChange={(event) => onChange(event.target.value)}>
        {options.map((option) => <option key={option} value={option}>{option}</option>)}
      </select>
    </label>
  );
}

function StatusPill({ status }) {
  return <span className={`status-pill ${status}`}>{status.replaceAll("_", " ")}</span>;
}

function Timeline({ items }) {
  return (
    <ol className="timeline">
      {items.map((item) => (
        <li key={item.key} className={item.status}>
          <span />
          {item.label}
        </li>
      ))}
    </ol>
  );
}

function setProfileValue(setProfile, key, value) {
  setProfile((current) => ({ ...current, [key]: value }));
}

function normalizeProfile(profile) {
  return {
    ...profile,
    age: Number(profile.age || 0),
    annual_income: Number(profile.annual_income || 0)
  };
}

export default App;
