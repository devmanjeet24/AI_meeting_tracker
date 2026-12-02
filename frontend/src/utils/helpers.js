export function formatDate(date) {

  if (!date) return ""

  const d = new Date(date)

  if (isNaN(d)) return ""

  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" })

}

export function truncate(text, length = 120) {

  if (!text) return ""

  if (text.length <= length) return text

  return text.substring(0, length).trimEnd() + "..."

}

export function timeAgo(date) {

  const d = new Date(date)
  if (isNaN(d)) return ""

  const s = Math.max(0, Math.floor((Date.now() - d) / 1000))
  if (s < 60) return "just now"
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  if (s < 86400 * 7) return `${Math.floor(s / 86400)}d ago`
  return formatDate(date)

}
