import { Link } from "react-router-dom"
import { Video } from "lucide-react"
import { fmtTime } from "../../lib/time"

export default function UpNextList({ meetings }) {
  if (meetings.length === 0) return <p className="mb-4 py-6 text-center text-sm text-emerald-100/50">No more meetings scheduled.</p>
  return (
    <ul className="space-y-1">
      {meetings.map((m) => {
        const d = new Date(m.scheduled_at)
        return (
          <li key={m._id}>
            <Link to={`/meetings/${m._id}`} className="group flex items-center gap-3.5 rounded-2xl p-2.5 transition hover:bg-white/[0.05]">
              <span className="flex h-12 w-12 shrink-0 flex-col items-center justify-center rounded-xl bg-white/[0.06] ring-1 ring-white/10 transition group-hover:bg-emerald-400/10 group-hover:ring-emerald-300/30">
                <span className="text-[10px] font-semibold uppercase leading-none tracking-wider text-emerald-300">{d.toLocaleDateString(undefined, { month: "short" })}</span>
                <span className="mt-0.5 font-display text-lg leading-none text-emerald-50">{d.getDate()}</span>
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-emerald-50">{m.title}</span>
                <span className="block text-xs text-emerald-100/50">{d.toLocaleDateString(undefined, { weekday: "short" })} · {fmtTime(m.scheduled_at)} · {m.duration_min || 30} min</span>
              </span>
              {m.meet_link && <Video size={16} className="shrink-0 text-emerald-100/35 transition group-hover:text-emerald-300" />}
            </Link>
          </li>
        )
      })}
    </ul>
  )
}
