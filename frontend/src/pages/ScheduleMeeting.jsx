import { useEffect, useState } from "react"
import { useNavigate, Link } from "react-router-dom"
import { CalendarPlus, ShieldAlert, ExternalLink } from "lucide-react"
import API from "../api/api"
import DashboardLayout from "../Layout/DashboardLayout"
import Field from "../components/fx/Field"
import EmptyState from "../components/EmptyState"
import AttendeePicker from "../components/AttendeePicker"
import { useToast } from "../components/fx/Toast"
import useUser from "../hooks/useUser"
import { isManagerUp } from "../lib/roles"
import { toLocalInput, localTimezone } from "../lib/time"
import { labelCls, btnPrimary, errorBox, errorMessage } from "../lib/ui"

const TYPES = ["Standup", "Planning", "Review", "Retro", "1:1", "Client call"]
const DURATIONS = [15, 30, 45, 60, 90, 120]

export default function ScheduleMeeting() {

  const navigate = useNavigate()
  const toast = useToast()
  const [user] = useUser()
  const [members, setMembers] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [gcal, setGcal] = useState(null)        // { available, connected }

  const soon = new Date(Date.now() + 3600000); soon.setMinutes(0, 0, 0)
  const [f, setF] = useState({ title: "", type: "Planning", when: toLocalInput(soon), duration: 30, link: "", agenda: "", attendees: [], repeat: "none", count: 8, makeMeet: false })
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  useEffect(() => { API.get("/workspace").then(r => setMembers(r.data.members)).catch(() => {}) }, [])
  useEffect(() => { API.get("/google/calendar/status").then(r => setGcal(r.data)).catch(() => setGcal(null)) }, [])

  if (user && !isManagerUp(user.role)) {
    return (
      <DashboardLayout title="Schedule meeting">
        <EmptyState icon={ShieldAlert} title="Managers only" text="Your role cannot schedule meetings. Ask a manager or the owner." actionLabel="Back to calendar" actionTo="/calendar" />
      </DashboardLayout>
    )
  }

  const submit = async (e) => {
    e.preventDefault(); setError("")
    if (!f.title.trim()) return setError("Please enter a title.")
    if (!f.when) return setError("Please choose a date and time.")
    setBusy(true)
    try {
      const res = await API.post("/meetings/schedule", {
        title: f.title.trim(), type: f.type, agenda: f.agenda, meet_link: f.makeMeet ? "" : f.link.trim(), create_meet: f.makeMeet || undefined,
        duration_min: Number(f.duration), attendee_ids: f.attendees,
        scheduled_at: new Date(f.when).toISOString(),      // absolute UTC instant, so every timezone agrees
        timezone: localTimezone(),
        ...(f.repeat !== "none" ? { recurrence: { freq: f.repeat, count: Number(f.count) } } : {}),
      })
      if (res.data.meet_error) toast(`Scheduled, but the Google Meet link could not be created: ${res.data.meet_error} You can paste a link on the meeting page.`, "error")
      else toast(f.repeat !== "none" ? `${f.count} meetings scheduled` : "Meeting scheduled")
      navigate(`/meetings/${res.data._id}`)
    } catch (err) {
      setError(errorMessage(err, "Could not schedule the meeting."))
      setBusy(false)
    }
  }

  return (
    <DashboardLayout title="Schedule meeting" subtitle="Pick a time, add a link and invite your team. They get a notification and a calendar invite.">

      <form onSubmit={submit} className="glass max-w-3xl space-y-6 p-6 md:p-8">

        <div className="grid gap-5 sm:grid-cols-2">

          <div className="sm:col-span-2">
            <label htmlFor="title" className={labelCls}>Title</label>
            <Field id="title" value={f.title} onChange={set("title")} placeholder="e.g. Sprint planning" />
          </div>

          <div>
            <label htmlFor="when" className={labelCls}>Date and time (your timezone: {localTimezone()})</label>
            <Field id="when" type="datetime-local" min={toLocalInput(new Date())} value={f.when} onChange={set("when")} />
          </div>

          <div>
            <label htmlFor="dur" className={labelCls}>Duration</label>
            <Field as="select" id="dur" value={f.duration} onChange={set("duration")}>
              {DURATIONS.map(d => <option key={d} value={d}>{d} minutes</option>)}
            </Field>
          </div>

          <div>
            <label htmlFor="repeat" className={labelCls}>Repeat</label>
            <Field as="select" id="repeat" value={f.repeat} onChange={set("repeat")}>
              <option value="none">Does not repeat</option>
              <option value="daily">Every day</option>
              <option value="weekly">Every week</option>
              <option value="biweekly">Every 2 weeks</option>
              <option value="monthly">Every month</option>
            </Field>
          </div>

          {f.repeat !== "none" ? (
            <div>
              <label htmlFor="count" className={labelCls}>Number of meetings (2-26)</label>
              <Field id="count" type="number" min={2} max={26} value={f.count} onChange={set("count")} />
            </div>
          ) : <div className="hidden sm:block" />}

          {f.repeat !== "none" && (
            <p className="sm:col-span-2 -mt-2 text-xs text-emerald-100/45">
              This creates {f.count || "?"} separate meetings at the same local time. Attendees get one email with all the dates, and you can cancel one meeting or all the following ones later.
            </p>
          )}

          <div className="sm:col-span-2">
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="link" className="text-xs font-medium uppercase tracking-wider text-emerald-100/60">Meeting link (optional)</label>
              <a href="https://meet.new" target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-xs text-emerald-300 hover:underline">
                Create a Google Meet <ExternalLink size={11} />
              </a>
            </div>
            {gcal?.available && gcal.connected && (
              <label className="mb-2 flex cursor-pointer items-center gap-2 text-sm text-emerald-100/80">
                <input type="checkbox" checked={f.makeMeet} onChange={(e) => setF({ ...f, makeMeet: e.target.checked, link: e.target.checked ? "" : f.link })} className="h-4 w-4 accent-emerald-400" />
                Create a Google Meet link for me
              </label>
            )}
            <Field id="link" type="url" value={f.link} onChange={set("link")} disabled={f.makeMeet} placeholder={f.makeMeet ? "Google will create the link" : "https://meet.google.com/abc-defg-hij"} />
            <p className="mt-1.5 text-xs text-emerald-100/40">
              {gcal?.available && !gcal.connected
                ? <>Tip: <Link to="/profile" className="text-emerald-300 hover:underline">connect Google Calendar</Link> and this page can create the Meet link for you. Until then, click &ldquo;Create a Google Meet&rdquo;, copy the link and paste it here.</>
                : f.makeMeet ? "The link is created on your Google Calendar when you press Schedule." : "Click \u201cCreate a Google Meet\u201d, copy the link it gives you and paste it here."}
            </p>
          </div>

          <div className="sm:col-span-2">
            <span className={labelCls}>Type</span>
            <div className="flex flex-wrap gap-2">
              {TYPES.map(t => (
                <button type="button" key={t} onClick={() => setF({ ...f, type: t })}
                  className={`rounded-full px-4 py-1.5 text-sm transition ${f.type === t ? "bg-emerald-400/15 text-emerald-200 ring-1 ring-emerald-300/40" : "text-emerald-100/55 ring-1 ring-white/10 hover:bg-white/5"}`}>{t}</button>
              ))}
            </div>
          </div>

          <div className="sm:col-span-2">
            <span className={labelCls}>Attendees</span>
            <AttendeePicker members={members} value={f.attendees} onChange={(a) => setF({ ...f, attendees: a })} excludeId={user?.id} />
          </div>

          <div className="sm:col-span-2">
            <label htmlFor="agenda" className={labelCls}>Agenda (optional)</label>
            <Field as="textarea" id="agenda" rows={4} value={f.agenda} onChange={set("agenda")} placeholder="What should we cover?" />
          </div>

        </div>

        {error && <p role="alert" className={errorBox}>{error}</p>}

        <button className={btnPrimary} disabled={busy}><CalendarPlus size={16} /> {busy ? "Scheduling..." : "Schedule meeting"}</button>

      </form>

    </DashboardLayout>
  )
}
