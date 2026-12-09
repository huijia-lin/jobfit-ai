import { useEffect, useRef, useState } from "react";

const mimeType = "audio/webm;codecs=opus";
const maxRecordingMs = 120_000;
const maxRecordingBytes = 3 * 1024 * 1024;

type ActiveRecording = { recorder: MediaRecorder; stream: MediaStream; timeout: number };

function release(active: ActiveRecording, discard = false) {
  window.clearTimeout(active.timeout);
  if (discard) {
    active.recorder.onstop = null;
    active.recorder.ondataavailable = null;
    active.recorder.onerror = null;
  }
  if (active.recorder.state !== "inactive") active.recorder.stop();
  if (discard) active.stream.getTracks().forEach((track) => track.stop());
}

function RecordingPlayer({ audio }: { audio: Blob }) {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    const objectUrl = URL.createObjectURL(audio);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [audio]);
  return <audio controls src={url} aria-label="Preview recorded answer" />;
}

export function MockVoiceAnswer({ transcribe, onTranscript }: {
  transcribe: (audio: Blob) => Promise<{ text: string }>;
  onTranscript: (text: string) => void;
}) {
  const [phase, setPhase] = useState<"idle" | "starting" | "recording" | "stopping" | "transcribing">("idle");
  const [clip, setClip] = useState<Blob>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const mounted = useRef(false);
  const active = useRef<ActiveRecording | undefined>(undefined);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (active.current) release(active.current, true);
    };
  }, []);

  async function start() {
    setError("");
    setNotice("");
    setClip(undefined);
    setPhase("starting");
    let stream: MediaStream | undefined;
    try {
      if (!navigator.mediaDevices || typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported(mimeType)) {
        throw new Error("This browser cannot record WebM audio. You can still type an answer.");
      }
      stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      if (!mounted.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const recorder = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 64_000 });
      const mic = stream;
      const chunks: Blob[] = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunks.push(event.data);
      };
      recorder.onerror = () => {
        if (active.current) release(active.current, true);
        active.current = undefined;
        setError("Recording stopped unexpectedly. Try recording again or type your answer.");
        setPhase("idle");
      };
      recorder.onstop = () => {
        mic.getTracks().forEach((track) => track.stop());
        if (active.current) window.clearTimeout(active.current.timeout);
        active.current = undefined;
        if (!mounted.current) return;
        const blob = new Blob(chunks, { type: "audio/webm" });
        if (!blob.size || blob.size > maxRecordingBytes) {
          setError("The recording was empty or too large. Try recording a short answer.");
        } else {
          setClip(blob);
        }
        setPhase("idle");
      };
      recorder.start(250);
      const timeout = window.setTimeout(stop, maxRecordingMs);
      active.current = { recorder, stream, timeout };
      setPhase("recording");
    } catch (failure) {
      stream?.getTracks().forEach((track) => track.stop());
      if (!mounted.current) return;
      if (failure instanceof DOMException && failure.name === "NotAllowedError") {
        setError("Microphone access is unavailable. Open microphone setup in a tab and allow access.");
      } else {
        setError(failure instanceof Error ? failure.message : "Could not start the microphone.");
      }
      setPhase("idle");
    }
  }

  function stop() {
    if (active.current) {
      setPhase("stopping");
      release(active.current);
    }
  }

  async function submitAudio() {
    if (!clip) return;
    setError("");
    setNotice("");
    setPhase("transcribing");
    try {
      const result = await transcribe(clip);
      if (mounted.current) {
        onTranscript(result.text);
        setClip(undefined);
        setNotice("Transcript added to your draft. Review the wording before scoring.");
      }
    } catch (failure) {
      if (mounted.current) setError(failure instanceof Error ? failure.message : "Transcription failed.");
    } finally {
      if (mounted.current) setPhase("idle");
    }
  }

  return <div className="prep-voice">
    <div className="actions">
      {phase === "recording" ? <button type="button" onClick={stop}>Stop recording</button>
        : <button type="button" disabled={phase !== "idle"} onClick={() => void start()}>Record answer</button>}
      <a href="./microphone.html" target="_blank" rel="noreferrer">Microphone setup</a>
    </div>
    {phase === "starting" && <p className="hint" role="status">Requesting microphone access…</p>}
    {phase === "recording" && <p className="hint prep-recording" role="status">Recording · up to 2 minutes</p>}
    {phase === "stopping" && <p className="hint" role="status">Preparing the clip…</p>}
    {phase === "transcribing" && <p className="hint" role="status">Transcribing recording…</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="hint" role="status">{notice}</p>}
    {clip && <>
      <RecordingPlayer audio={clip} />
      <p className="hint">Transcription sends this clip to OpenAI and appends the text to your answer.</p>
      <div className="actions">
        <button type="button" disabled={phase !== "idle"} onClick={() => setClip(undefined)}>Discard clip</button>
        <button type="button" className="primary" disabled={phase !== "idle"}
          onClick={() => void submitAudio()}>Send for transcription</button>
      </div>
    </>}
  </div>;
}
