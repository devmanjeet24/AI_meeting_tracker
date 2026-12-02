// Times are stored in UTC on the server and always shown in the viewer's own timezone.
const pad = (n) => String(n).padStart(2, "0")

export const localTimezone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"

// value for <input type="datetime-local"> (local wall-clock time, no offset)
export const toLocalInput = (date) => {
  const d = new Date(date)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export const fmtWhen = (iso) =>
  iso ? new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : ""

export const fmtTime = (iso) => (iso ? new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : "")

export const endOf = (m) => new Date(new Date(m.scheduled_at).getTime() + (m.duration_min || 30) * 60000)

// "soon" = within 10 minutes of the start; "live" = running now; "past" = over
export function phase(m, now = new Date()) {
  const start = new Date(m.scheduled_at)
  if (now > endOf(m)) return "past"
  if (now >= start) return "live"
  if (start - now <= 10 * 60000) return "soon"
  return "upcoming"
}

export const dayKey = (iso) => {
  const d = new Date(iso)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
