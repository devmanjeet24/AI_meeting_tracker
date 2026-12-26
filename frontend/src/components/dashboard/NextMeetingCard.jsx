import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { CalendarDays, Clock, Users, ArrowUpRight, Plus } from "lucide-react"
import { AvatarStack } from "../Avatar"
import JoinButton from "../JoinButton"
import { fmtTime, endOf } from "../../lib/time"
import { useCountdownText } from "../../lib/dash"
import { btnPrimary } from "../../lib/ui"

function Rings() {
  // decorative concentric rings, slowly turning
  return (
    <svg aria-hidden viewBox="0 0 200 200" className="pointer-events-none absolute -right-10 -top-10 h-72 w-72 opacity-60 md:-right-6 md:-top-6 md:h-80 md:w-80">
      <g className="rings-spin" style={{ transformOrigin: "100px 100px" }} fill="none" stroke="currentColor">
        <circle cx="100" cy="100" r="92" strokeWidth="0.6" strokeDasharray="2 6" className="text-emerald-300/35" />
        <circle cx="100" cy="100" r="70" strokeWidth="0.8" className="text-emerald-300/20" />
        <circle cx="100" cy="100" r="48" strokeWidth="0.8" strokeDasharray="1 5" className="text-emerald-300/30" />
        <circle cx="100" cy="30" r="3.2" className="text-emerald-300" fill="currentColor" stroke="none" />
        <circle cx="168" cy="118" r="2.2" className="text-sky-300/80" fill="currentColor" stroke="none" />
      </g>
    </svg>
  )
}

export default function NextMeetingCard({ meeting, names = [], canSchedule }) {

  const [now, setNow] = useState(() => new Date())
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 30000); return () => clearInterval(t) }, [])
  const cd = useCountdownText(meeting, now)

  if (!meeting) {
    return (
      <section className="hero-card rise relative flex min-h-[18rem] flex-col justify-center min-w-0 overflow-hidden rounded-3xl p-7 md:p-9 lg:col-span-8" style={{ "--i": 1 }}>
        <Rings />
        <p className="mb-3 text-xs font-semibold uppercase tracking-[0.18em] text-emerald-300">Next meeting</p>
        <h2 className="font-display text-3xl text-emerald-50 md:text-4xl">Your calendar is clear</h2>
        <p className="mt-3 max-w-md text-sm leading-relaxed text-emerald-100/65">
          Nothing is scheduled. {canSchedule ? "Schedule a meeting and your team gets an invite with the join link." : "When a meeting is scheduled for you, it shows up here."}
        </p>
        {canSchedule && <div className="mt-6"><Link to="/schedule" className={btnPrimary}><Plus size={16} /> Schedule a meeting</Link></div>}
      </section>
    )
  }

  return (
    <section className="hero-card rise relative flex min-h-[18rem] flex-col min-w-0 overflow-hidden rounded-3xl p-7 md:p-9 lg:col-span-8" style={{ "--i": 1 }}>

      <Rings />

      <div className="relative mb-5 flex flex-wrap items-center gap-2.5">
        <span className="text-xs font-semibold uppercase tracking-[0.18em] text-emerald-300">Next meeting</span>
        {cd && (
          <span className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-semibold ring-1 ${cd.hot ? "bg-emerald-400/15 text-emerald-200 ring-emerald-300/40" : "bg-white/[0.06] text-emerald-100/80 ring-white/10"}`}>
            {cd.hot && <span className="pulse-dot" />}
            {cd.text}
          </span>
        )}
      </div>

      <Link to={`/meetings/${meeting._id}`} className="group relative max-w-xl">
        <h2 className="font-display text-3xl leading-tight text-emerald-50 transition group-hover:text-emerald-200 md:text-[2.6rem]">{meeting.title}</h2>
      </Link>

      <div className="relative mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-emerald-100/75">
        <span className="inline-flex items-center gap-2"><CalendarDays size={15} className="text-emerald-300" />{new Date(meeting.scheduled_at).toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" })}</span>
        <span className="inline-flex items-center gap-2"><Clock size={15} className="text-emerald-300" />{fmtTime(meeting.scheduled_at)} – {fmtTime(endOf(meeting))}</span>
        {names.length > 0 && <span className="inline-flex items-center gap-2"><Users size={15} className="text-emerald-300" />{names.length} attending</span>}
      </div>

      {meeting.agenda && <p className="relative mt-4 line-clamp-2 max-w-xl text-sm leading-relaxed text-emerald-100/60">{meeting.agenda}</p>}

      <div className="relative mt-auto flex flex-wrap items-center gap-4 pt-7">
        {names.length > 0 && <AvatarStack names={names} size={34} />}
        <div className="ml-auto flex items-center gap-2.5">
          <Link to={`/meetings/${meeting._id}`} className="inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2.5 text-sm font-medium text-emerald-100/80 ring-1 ring-white/12 transition hover:bg-white/5 hover:text-emerald-50">
            Details <ArrowUpRight size={15} />
          </Link>
          <JoinButton meeting={meeting} />
        </div>
      </div>

    </section>
  )
}
