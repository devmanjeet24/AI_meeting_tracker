import { shortDay } from "../../lib/dash"

// Plain HTML bars (no stretched SVG): crisp at any width, animate on load, label on hover.
export default function WeekBars({ weeks }) {
  const max = Math.max(1, ...weeks.map((w) => w.meetings))
  const total = weeks.reduce((s, w) => s + w.meetings, 0)
  return (
    <div>
      <div className="grid-lines relative flex h-44 items-end gap-2.5 sm:gap-4" role="img" aria-label={`Meetings per week, ${total} in total`}>
        {weeks.map((w, i) => {
          const h = w.meetings ? Math.max(10, (w.meetings / max) * 100) : 0
          return (
            <div key={w.week} className="group relative flex h-full flex-1 flex-col items-center justify-end" title={`${shortDay(w.week)}: ${w.meetings} meeting${w.meetings === 1 ? "" : "s"}`}>
              {w.meetings > 0 && <span className="mb-1.5 text-xs font-semibold tabular-nums text-emerald-100/80 opacity-0 transition group-hover:opacity-100">{w.meetings}</span>}
              {w.meetings > 0
                ? <span className="bar-grow w-full max-w-[44px] rounded-t-lg bg-gradient-to-t from-emerald-600 to-emerald-300" style={{ height: `${h}%`, animationDelay: `${i * 70}ms` }} />
                : <span className="h-1 w-full max-w-[44px] rounded-full bg-white/[0.07]" />}
            </div>
          )
        })}
      </div>
      <div className="mt-2.5 flex gap-2.5 sm:gap-4">
        {weeks.map((w, i) => <span key={w.week} className={`min-w-0 flex-1 truncate text-center text-[10px] text-emerald-100/45 sm:text-[11px] ${i % 2 ? "invisible sm:visible" : ""}`}>{shortDay(w.week)}</span>)}
      </div>
    </div>
  )
}
