import { useEffect, useRef, useState } from "react";
import { transcribeRecording, voiceStatus } from "./api.js";
import { regional, useLocale } from "./locale.jsx";

const sampleRate = 16000;

function wav(chunks, nativeRate) {
  const samples = new Float32Array(chunks.reduce((length, chunk) => length + chunk.length, 0));
  let offset = 0;
  for (const chunk of chunks) { samples.set(chunk, offset); offset += chunk.length; }
  const count = Math.min(sampleRate * 20, Math.floor(samples.length * sampleRate / nativeRate));
  const file = new DataView(new ArrayBuffer(44 + count * 2));
  const text = (start, value) => [...value].forEach((char, index) => file.setUint8(start + index, char.charCodeAt(0)));
  text(0, "RIFF"); file.setUint32(4, 36 + count * 2, true); text(8, "WAVE"); text(12, "fmt ");
  file.setUint32(16, 16, true); file.setUint16(20, 1, true); file.setUint16(22, 1, true);
  file.setUint32(24, sampleRate, true); file.setUint32(28, sampleRate * 2, true);
  file.setUint16(32, 2, true); file.setUint16(34, 16, true); text(36, "data"); file.setUint32(40, count * 2, true);
  for (let i = 0; i < count; i++) {
    const index = i * nativeRate / sampleRate;
    const left = Math.floor(index);
    const fraction = index - left;
    const sample = samples[left] * (1 - fraction) + (samples[left + 1] ?? samples[left]) * fraction;
    file.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sample)) * 32767, true);
  }
  return new Blob([file.buffer], { type: "audio/wav" });
}

function release(capture) {
  if (!capture) return;
  window.clearTimeout(capture.timer);
  capture.stream?.getTracks().forEach((track) => track.stop());
  capture.node?.disconnect();
  if (capture.context?.state !== "closed") capture.context?.close().catch(() => {});
}

export function VoiceInput({ disabled, onUse, maxLength = 3000 }) {
  const { locale, t } = useLocale();
  const [available, setAvailable] = useState(false);
  const [phase, setPhase] = useState("idle");
  const [recording, setRecording] = useState(null);
  const [transcript, setTranscript] = useState("");
  const [original, setOriginal] = useState("");
  const [critical, setCritical] = useState([]);
  const [reviewed, setReviewed] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [error, setError] = useState("");
  const active = useRef(null);
  const request = useRef(null);

  useEffect(() => {
    let mounted = true;
    voiceStatus().then((result) => { if (mounted) setAvailable(result.available); }).catch(() => {});
    return () => { mounted = false; release(active.current); active.current = null; request.current?.abort(); };
  }, []);

  function stop() {
    const capture = active.current;
    if (!capture?.node) return;
    active.current = null;
    setRecording(wav(capture.chunks, capture.context.sampleRate));
    release(capture);
    setPhase("recorded");
  }

  async function start() {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext || !window.AudioWorkletNode) {
      setError("Microphone unavailable. You can continue by typing.");
      return;
    }
    const capture = { chunks: [] };
    active.current = capture;
    setPhase("opening");
    try {
      capture.context = new AudioContext();
      capture.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 }, video: false });
      if (active.current !== capture) { release(capture); return; }
      await capture.context.audioWorklet.addModule(new URL("./pcm-worklet.js", import.meta.url));
      if (active.current !== capture) { release(capture); return; }
      await capture.context.resume();
      if (active.current !== capture) { release(capture); return; }
      capture.node = new AudioWorkletNode(capture.context, "loksetu-pcm");
      capture.node.port.onmessage = (event) => { if (active.current === capture) capture.chunks.push(event.data); };
      const silent = capture.context.createGain();
      silent.gain.value = 0;
      capture.context.createMediaStreamSource(capture.stream).connect(capture.node).connect(silent).connect(capture.context.destination);
      capture.timer = window.setTimeout(stop, 20_000);
      setPhase("recording");
    } catch {
      release(capture);
      if (active.current !== capture) return;
      active.current = null; setPhase("idle");
      setError("Microphone unavailable. You can continue by typing.");
    }
  }

  function reset() {
    release(active.current); active.current = null;
    request.current?.abort();
    setPhase("idle"); setRecording(null); setTranscript(""); setError("");
    setOriginal(""); setCritical([]); setReviewed(false);
  }

  async function submit() {
    const controller = new AbortController();
    request.current = controller;
    setError(""); setPhase("transcribing");
    try {
      const result = await transcribeRecording(recording, locale, controller.signal);
      if (controller.signal.aborted) return;
      setOriginal(result.text); setCritical(result.critical_values || []); setReviewed(false);
      setTranscript(result.text); setUncertain(result.uncertain); setPhase("review"); setRecording(null);
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(err.message); setPhase("recorded");
      }
    } finally { if (request.current === controller) request.current = null; }
  }

  if (!available) return null;
  return <div className="voice-controls">
    {phase === "idle" && <button type="button" disabled={disabled} onClick={start}>{t("Record voice")}</button>}
    {phase === "opening" && <button type="button" onClick={reset}>{t("Discard recording")}</button>}
    {phase === "recording" && <button type="button" onClick={stop}>{t("Stop recording")}</button>}
    {phase === "recorded" && <>
      <p>{t("The recording will be sent to OpenAI for transcription. Avoid personal details.")}</p>
      <button type="button" disabled={disabled} onClick={submit}>{t("Transcribe recording")}</button>
      <button type="button" onClick={reset}>{t("Discard recording")}</button>
    </>}
    {phase === "transcribing" && <>
      <p role="status">{t("Transcribing recording…")}</p>
      <button type="button" onClick={reset}>{t("Discard recording")}</button>
    </>}
    {phase === "review" && <>
      <label>{t("Review transcript")}<textarea aria-label={t("Review transcript")} autoFocus rows={3} maxLength={maxLength} value={transcript}
        onChange={(event) => { setTranscript(event.target.value); setReviewed(false); }} /></label>
      {transcript !== original && <details><summary>Original transcript</summary><p>{original}</p></details>}
      {critical.length > 0 && <div className="case-rule">
        <p>Check the values heard in the recording before continuing.</p>
        <ul>{critical.map((item, index) => <li key={index}>
          {item.field}: {item.value ?? "Could not resolve. Type the intended value."}<small> · {item.original}</small>
        </li>)}</ul>
        <label className="case-check"><input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} />
          I checked the names, dates, years and amounts in my text.
        </label>
      </div>}
      {uncertain && <p role="status">{t("The transcript may be incomplete. Edit it or type your question.")}</p>}
      <p>{t("Review names, dates, amounts and identifiers before continuing.")}</p>
      <button type="button" disabled={disabled || !transcript.trim() || transcript.length > maxLength || (critical.length > 0 && !reviewed)}
        onClick={() => { onUse(transcript); reset(); }}>{t("Use reviewed transcript")}</button>
      <button type="button" onClick={reset}>{t("Cancel transcript")}</button>
    </>}
    {error && <p role="alert">{t(error)}</p>}
  </div>;
}

export function ReadAloud({ text, language }) {
  const { t } = useLocale();
  const [speaking, setSpeaking] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const owned = useRef(false);
  useEffect(() => () => {
    if (owned.current) window.speechSynthesis?.cancel();
  }, []);
  function play() {
    if (speaking) { window.speechSynthesis.cancel(); owned.current = false; setSpeaking(false); return; }
    const voices = window.speechSynthesis?.getVoices() || [];
    const voice = voices.filter((item) => item.localService).find((item) => item.lang.toLowerCase() === regional[language].toLowerCase())
      || voices.filter((item) => item.localService).find((item) => item.lang.split(/[-_]/)[0] === language);
    if (!voice || !window.SpeechSynthesisUtterance) { setUnavailable(true); return; }
    const utterance = new window.SpeechSynthesisUtterance(text);
    utterance.lang = regional[language]; utterance.voice = voice;
    utterance.onend = () => { owned.current = false; setSpeaking(false); };
    utterance.onerror = () => { owned.current = false; setSpeaking(false); setUnavailable(true); };
    window.speechSynthesis.cancel();
    owned.current = true;
    setUnavailable(false); setSpeaking(true);
    window.speechSynthesis.speak(utterance);
  }
  return <div className="voice-controls">
    <button type="button" onClick={play}>{t(speaking ? "Stop playback" : "Read answer aloud")}</button>
    {unavailable && <p role="status">{t("A device voice is unavailable for this language. Read the answer below.")}</p>}
  </div>;
}
