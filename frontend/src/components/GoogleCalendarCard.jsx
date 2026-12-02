import { useCallback, useEffect, useState } from "react"
import { CalendarCheck, Link2Off } from "lucide-react"
import API from "../api/api"
import { useToast } from "./fx/Toast"
import { btnPrimary, btnSecondary, errorMessage } from "../lib/ui"

const RETURN_MESSAGES = {
  connected: ["Google Calendar connected. You can now create Google Meet links when you schedule.", "success"],
  denied: ["You did not allow access, so Google Calendar was not connected.", "error"],
  scope: ["Google Calendar needs the calendar permission box ticked. Please try again and keep it ticked.", "error"],
  error: ["Could not connect Google Calendar. Please try again.", "error"],
}

// Lets a manager connect their own Google Calendar so scheduling can create a Google Meet link for them.
export default function GoogleCalendarCard() {

  const toast = useToast()
  const [info, setInfo] = useState(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => API.get("/google/calendar/status").then(r => setInfo(r.data)).catch(() => setInfo({ available: false })), [])

  useEffect(() => {
    load()
    // Google sends the browser back here with ?google_calendar=<outcome> (a fixed word, never free text)
    const q = new URLSearchParams(window.location.search)
    const outcome = q.get("google_calendar")
    if (outcome && RETURN_MESSAGES[outcome]) {
      toast(...RETURN_MESSAGES[outcome])
      q.delete("google_calendar")
      window.history.replaceState({}, "", window.location.pathname + (q.toString() ? "?" + q : ""))
    }
  }, [load, toast])

  if (!info?.available) return null          // the server has no Google client secret: hide the whole card

  const connect = async () => {
    setBusy(true)
    try {
      const res = await API.post("/google/calendar/connect")
      window.location.href = res.data.url      // Google's consent screen; it returns to /profile afterwards
    } catch (err) { toast(errorMessage(err, "Could not start the connection."), "error"); setBusy(false) }
  }

  const disconnect = async () => {
    setBusy(true)
    try { await API.post("/google/calendar/disconnect"); toast("Google Calendar disconnected"); await load() }
    catch (err) { toast(errorMessage(err, "Could not disconnect."), "error") }
    setBusy(false)
  }

  return (
    <div className="glass rise space-y-4 p-6 md:col-span-2" style={{ "--i": 3 }}>

      <div className="flex flex-wrap items-center gap-3">
        <CalendarCheck size={22} className={info.connected ? "text-emerald-300" : "text-emerald-100/40"} />
        <h2 className="font-display text-xl text-emerald-50">Google Calendar</h2>
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${info.connected ? "bg-emerald-400/10 text-emerald-300 ring-emerald-300/25" : info.needs_reconnect ? "bg-amber-400/10 text-amber-300 ring-amber-300/25" : "bg-white/5 text-slate-300 ring-white/15"}`}>
          {info.connected ? "Connected" : info.needs_reconnect ? "Reconnect needed" : "Not connected"}
        </span>
      </div>

      <p className="text-sm text-emerald-100/55">
        {info.connected
          ? <>Connected{info.email ? <> as <b className="font-medium text-emerald-100/80">{info.email}</b></> : null}. When you schedule a meeting you can tick &ldquo;Create a Google Meet link&rdquo;. The app only creates and updates those meetings on your calendar; it never invites anyone through Google and cannot read your other events.</>
          : info.needs_reconnect
            ? "Google no longer allows access (it was removed or expired). Reconnect to keep creating Meet links."
            : "Connect your Google account so scheduling can create a Google Meet link for you automatically. You choose this for each meeting; you can also still paste any link by hand."}
      </p>

      <div className="flex flex-wrap gap-3">
        {info.connected
          ? <button onClick={disconnect} disabled={busy} className={`${btnSecondary} hover:!border-red-400/30 hover:!bg-red-500/10 hover:text-red-300`}><Link2Off size={15} /> Disconnect</button>
          : <button onClick={connect} disabled={busy} className={btnPrimary}><CalendarCheck size={15} /> {info.needs_reconnect ? "Reconnect Google Calendar" : "Connect Google Calendar"}</button>}
      </div>

    </div>
  )
}
