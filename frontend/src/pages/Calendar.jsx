import { useEffect, useMemo, useState } from "react"
import { Link } from "react-router-dom"
import { ChevronLeft, ChevronRight, CalendarPlus, CalendarDays, Clock } from "lucide-react"
import API from "../api/api"
import DashboardLayout from "../Layout/DashboardLayout"
import Loader from "../components/Loader"
import EmptyState from "../components/EmptyState"
import JoinButton from "../components/JoinButton"
import useUser from "../hooks/useUser"
import { isManagerUp } from "../lib/roles"
import { fmtWhen, fmtTime, dayKey, phase } from "../lib/time"
import { btnPrimary, btnSecondary, badgeCls, errorBox, errorMessage } from "../lib/ui"

const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
const key = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`

function Row({ m }) {
  const cancelled = m.status === "cancelled"
  return (
    <li className="glass flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <Link to={`/meetings/${m._id}`} className={`text-sm font-semibold hover:text-emerald-200 ${cancelled ? "text-emerald-100/40 line-through" : "text-emerald-50"}`}>{m.title}</Link>
        <p className="mt-1 flex items-center gap-1.5 text-xs text-emerald-100/55"><Clock size={12} />{fmtWhen(m.scheduled_at)} · {m.duration_min || 30} min</p>
      </div>
      {cancelled ? <span className={`${badgeCls} bg-rose-400/10 text-rose-300 ring-rose-300/25`}>Cancelled</span>
        : m.status === "scheduled" ? <JoinButton meeting={m} /> : null}
    </li>
  )
}

export default function Calendar() {

  const [user] = useUser()
  const [cursor, setCursor] = useState(() => { const d = new Date(); d.setDate(1); d.setHours(0, 0, 0, 0); return d })
  const [upcoming, setUpcoming] = useState(null)
  const [monthMeetings, setMonthMeetings] = useState([])
  const [selected, setSelected] = useState(key(new Date()))
  const [error, setError] = useState("")

  // 6 weeks starting on Monday, so every month fits the same grid
  const days = useMemo(() => {
    const first = new Date(cursor)
    const offset = (first.getDay() + 6) % 7
    const start = new Date(first); start.setDate(first.getDate() - offset)
    return Array.from({ length: 42 }, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return d })
  }, [cursor])

  useEffect(() => {
    API.get("/meetings/upcoming").then(r => setUpcoming(r.data)).catch(err => setError(errorMessage(err, "Could not load meetings.")))
  }, [])

  useEffect(() => {
    const from = new Date(days[0]); from.setHours(0, 0, 0, 0)
    const to = new Date(days[41]); to.setHours(23, 59, 59, 0)
    API.get("/meetings/calendar", { params: { from: from.toISOString(), to: to.toISOString() } })
      .then(r => setMonthMeetings(r.data)).catch(() => setMonthMeetings([]))
  }, [days])

  const byDay = useMemo(() => {
    const g = {}
    monthMeetings.forEach(m => { (g[dayKey(m.scheduled_at)] ||= []).push(m) })
    return g
  }, [monthMeetings])

  const shift = (n) => setCursor(c => new Date(c.getFullYear(), c.getMonth() + n, 1))
  const today = key(new Date())
  const label = cursor.toLocaleDateString(undefined, { month: "long", year: "numeric" })
  const dayList = byDay[selected] || []

  return (
    <DashboardLayout
      title="Calendar"
      subtitle="Upcoming meetings and your month at a glance."
      actions={isManagerUp(user?.role) && <Link to="/schedule" className={btnPrimary}><CalendarPlus size={16} /> Schedule meeting</Link>}
    >

      {error && <p role="alert" className={`${errorBox} mb-6`}>{error}</p>}

      <section className="mb-10">
        <h2 className="mb-3 font-display text-2xl text-emerald-50">Up next</h2>
        {!upcoming ? <Loader /> : upcoming.length === 0 ? (
          <EmptyState icon={CalendarDays} title="No upcoming meetings"
            text={isManagerUp(user?.role) ? "Schedule one and your team gets a notification with a calendar invite." : "When you are invited to a meeting it shows up here."}
            actionLabel={isManagerUp(user?.role) ? "Schedule a meeting" : undefined} actionTo={isManagerUp(user?.role) ? "/schedule" : undefined} />
        ) : (
          <ul className="space-y-3">{upcoming.slice(0, 5).map(m => <Row key={m._id} m={m} />)}</ul>
        )}
      </section>

      <section>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-display text-2xl text-emerald-50">{label}</h2>
          <div className="flex gap-2">
            <button onClick={() => shift(-1)} className={btnSecondary} aria-label="Previous month"><ChevronLeft size={16} /></button>
            <button onClick={() => { const d = new Date(); setCursor(new Date(d.getFullYear(), d.getMonth(), 1)); setSelected(today) }} className={btnSecondary}>Today</button>
            <button onClick={() => shift(1)} className={btnSecondary} aria-label="Next month"><ChevronRight size={16} /></button>
          </div>
        </div>

        <div className="glass overflow-hidden">
          <div className="grid grid-cols-7 border-b border-white/[0.07] text-center text-xs text-emerald-100/45">
            {DOW.map(d => <div key={d} className="py-2">{d}</div>)}
          </div>
          <div className="grid grid-cols-7">
            {days.map(d => {
              const k = key(d), list = byDay[k] || [], inMonth = d.getMonth() === cursor.getMonth()
              return (
                <button key={k} onClick={() => setSelected(k)} aria-label={`${k}${list.length ? `, ${list.length} meetings` : ""}`}
                  className={`min-h-16 border-b border-r border-white/[0.04] p-1.5 text-left align-top transition hover:bg-white/[0.04] ${selected === k ? "bg-emerald-400/10" : ""} ${inMonth ? "" : "opacity-35"}`}>
                  <span className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-xs ${k === today ? "bg-emerald-400 font-bold text-emerald-950" : "text-emerald-100/70"}`}>{d.getDate()}</span>
                  {list.slice(0, 2).map(m => (
                    <span key={m._id} className={`mt-0.5 block truncate rounded px-1 text-[10px] ${m.status === "cancelled" ? "bg-rose-400/10 text-rose-300/80 line-through" : "bg-emerald-400/15 text-emerald-200"}`}>{fmtTime(m.scheduled_at)} {m.title}</span>
                  ))}
                  {list.length > 2 && <span className="mt-0.5 block text-[10px] text-emerald-100/45">+{list.length - 2} more</span>}
                </button>
              )
            })}
          </div>
        </div>

        <div className="mt-5">
          <h3 className="mb-3 text-sm font-semibold text-emerald-100/70">{new Date(selected + "T00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</h3>
          {dayList.length === 0 ? <p className="text-sm text-emerald-100/40">No meetings on this day.</p> : <ul className="space-y-3">{dayList.map(m => <Row key={m._id} m={m} />)}</ul>}
        </div>
      </section>

    </DashboardLayout>
  )
}
