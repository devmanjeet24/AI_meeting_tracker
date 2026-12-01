import { useEffect, useRef, useState } from "react"
import { Mic, Square, UploadCloud, Loader2 } from "lucide-react"
import API from "../api/api"
import { useToast } from "./fx/Toast"
import { btnSecondary, errorMessage } from "../lib/ui"

const MAX_BYTES = 25 * 1024 * 1024          // Groq's free-tier limit per file
const MAX_SECONDS = 60 * 60                 // one hour per recording keeps it comfortably under 25 MB
const TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]
const LANGS = [["", "Auto-detect language"], ["en", "English"], ["hi", "Hindi"]]

const extFor = (type = "") =>
  type.includes("webm") ? ".webm" : type.includes("mp4") ? ".m4a" : type.includes("ogg") ? ".ogg" : type.includes("wav") ? ".wav" : type.includes("mpeg") ? ".mp3" : ".webm"

const clock = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`

// Turns speech into text. The text goes into the notes box so a person can fix names and numbers before analysing.
export default function AudioNotes({ onText }) {

  const toast = useToast()
  const [phase, setPhase] = useState("idle")        // idle | recording | working
  const [language, setLanguage] = useState("")
  const [seconds, setSeconds] = useState(0)
  const [error, setError] = useState("")
  const fileRef = useRef(null)
  const rec = useRef({ recorder: null, stream: null, chunks: [], bytes: 0, timer: null, gone: false })

  const cleanup = () => {
    const r = rec.current
    clearInterval(r.timer); r.timer = null
    r.stream?.getTracks().forEach(t => t.stop()); r.stream = null
  }
  // `gone` tells late results (a transcript arriving after the page was left) to be ignored. It must be switched back
  // off on every mount: React's dev mode mounts, cleans up and mounts again, which would otherwise leave it stuck on.
  useEffect(() => {
    rec.current.gone = false
    return () => { rec.current.gone = true; cleanup() }
  }, [])

  const send = async (blob, filename) => {
    if (blob.size > MAX_BYTES) return setError("That recording is over 25 MB. Record a shorter part or upload a lower-quality file.")
    setPhase("working"); setError("")
    try {
      const fd = new FormData()
      fd.append("file", blob, filename)
      if (language) fd.append("language", language)
      const res = await API.post("/upload/audio", fd, { timeout: 130000 })   // transcribing can take a while
      if (rec.current.gone) return
      onText(res.data.notes)
      const mins = Math.max(1, Math.round(res.data.seconds / 60))
      toast(`Transcribed about ${mins} min of audio. Check names and numbers before analysing.`)
    } catch (err) {
      if (!rec.current.gone) setError(errorMessage(err, "Could not transcribe this audio. Please try again."))
    }
    if (!rec.current.gone) setPhase("idle")
  }

  const pickFile = (file) => {
    if (!file) return
    if (file.size > MAX_BYTES) return setError(`That file is ${(file.size / 1048576).toFixed(1)} MB. The limit is 25 MB.`)
    send(file, file.name)
  }

  const start = async () => {
    setError("")
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      return setError("This browser cannot record audio. Upload an audio file instead.")
    }
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
    } catch (err) {
      return setError(err?.name === "NotFoundError" ? "No microphone was found." : "Microphone access was blocked. Allow it in the browser's address bar and try again.")
    }
    const mimeType = TYPES.find(t => MediaRecorder.isTypeSupported?.(t))
    const recorder = new MediaRecorder(stream, { ...(mimeType ? { mimeType } : {}), audioBitsPerSecond: 24000 })   // about 11 MB per hour
    const r = rec.current
    Object.assign(r, { recorder, stream, chunks: [], bytes: 0 })

    recorder.ondataavailable = (e) => {
      if (!e.data?.size) return
      r.chunks.push(e.data); r.bytes += e.data.size
      if (r.bytes > MAX_BYTES - 1048576 && recorder.state === "recording") recorder.stop()      // stop before the limit
    }
    recorder.onstop = () => {
      const type = recorder.mimeType || mimeType || "audio/webm"
      const blob = new Blob(r.chunks, { type })
      cleanup(); setSeconds(0)
      send(blob, "recording" + extFor(type))
    }

    recorder.start(10000)
    setSeconds(0); setPhase("recording")
    r.timer = setInterval(() => setSeconds(s => {
      if (s + 1 >= MAX_SECONDS && recorder.state === "recording") recorder.stop()
      return s + 1
    }), 1000)
  }

  const stop = () => { const r = rec.current.recorder; if (r && r.state === "recording") r.stop() }

  return (
    <div className="rounded-2xl border border-white/10 bg-black/20 p-4" aria-label="Audio to notes">

      <div className="flex flex-wrap items-center gap-3">
        <span className="text-xs font-medium uppercase tracking-wider text-emerald-100/60">Audio to notes</span>

        {phase === "recording" ? (
          <>
            <span className="flex items-center gap-2 text-sm text-red-300" role="status"><span className="h-2 w-2 animate-pulse rounded-full bg-red-400" />Recording {clock(seconds)}</span>
            <button type="button" onClick={stop} className={btnSecondary}><Square size={14} /> Stop and transcribe</button>
          </>
        ) : phase === "working" ? (
          <span className="flex items-center gap-2 text-sm text-emerald-100/70" role="status"><Loader2 size={15} className="animate-spin" />Transcribing... this can take a minute</span>
        ) : (
          <>
            <button type="button" onClick={start} className={btnSecondary}><Mic size={14} /> Record</button>
            <button type="button" onClick={() => fileRef.current?.click()} className={btnSecondary}><UploadCloud size={14} /> Upload audio</button>
            <input ref={fileRef} type="file" aria-label="Audio file" className="hidden" accept=".mp3,.m4a,.wav,.webm,.ogg,.flac,.mp4,.mpeg,.mpga,audio/*"
              onChange={(e) => { pickFile(e.target.files[0]); e.target.value = "" }} />
            <select value={language} onChange={(e) => setLanguage(e.target.value)} aria-label="Spoken language" className="field-input !w-auto !py-1.5 !text-xs">
              {LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </>
        )}
      </div>

      <p className="mt-2 text-xs text-emerald-100/40">Up to 25 MB per file (a one-hour recording is about 11 MB). The audio is sent to Groq's speech-to-text service, then discarded; you review the text before it is analysed.</p>
      {error && <p role="alert" className="mt-2 text-sm text-red-300">{error}</p>}

    </div>
  )
}
