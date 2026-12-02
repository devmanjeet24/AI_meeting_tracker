// Small helpers for the dashboard (times are shown in the viewer's timezone).
export function useCountdownText(m, now) {
  if (!m) return null
  const start = new Date(m.scheduled_at), end = new Date(start.getTime() + (m.duration_min || 30) * 60000)
  if (now >= start && now <= end) return { text: "Live now", hot: true }
  const mins = Math.round((start - now) / 60000)
  if (mins < 1) return { text: "Starting now", hot: true }
  if (mins < 60) return { text: `in ${mins} min`, hot: mins <= 10 }
  const h = Math.floor(mins / 60)
  if (h < 24) return { text: `in ${h}h ${mins % 60}m`, hot: false }
  const d = Math.round(h / 24)
  return { text: d === 1 ? "tomorrow" : `in ${d} days`, hot: false }
}

// text + tone for a task's due date. `due_in_days` comes from the server.
export function dueChip(a) {
  const d = a.due_in_days
  if (a.overdue) return { text: d != null ? `Overdue ${Math.abs(d)}d` : "Overdue", tone: "text-red-300 bg-red-400/10 ring-red-300/25" }
  if (d == null) return { text: a.deadline || "No date", tone: "text-emerald-100/55 bg-white/5 ring-white/10" }
  if (d === 0) return { text: "Today", tone: "text-amber-300 bg-amber-400/10 ring-amber-300/25" }
  if (d === 1) return { text: "Tomorrow", tone: "text-amber-300 bg-amber-400/10 ring-amber-300/25" }
  if (d <= 7) return { text: `in ${d} days`, tone: "text-sky-300 bg-sky-400/10 ring-sky-300/25" }
  const dt = new Date(a.deadline)
  return { text: isNaN(dt) ? a.deadline : dt.toLocaleDateString(undefined, { month: "short", day: "numeric" }), tone: "text-emerald-100/55 bg-white/5 ring-white/10" }
}

export const PRIORITY_DOT = { High: "bg-red-400", Medium: "bg-amber-400", Low: "bg-sky-400" }

export const shortDay = (iso) => new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" })
