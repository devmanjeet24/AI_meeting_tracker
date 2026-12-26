// Initials in a soft colour that is the same for the same name every time.
function initials(name = "") {
  const parts = String(name).trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return "?"
  return ((parts[0][0] || "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase()
}

function hue(name = "") {
  let h = 0
  for (const c of String(name)) h = (h * 31 + c.charCodeAt(0)) % 360
  return h
}

export default function Avatar({ name, size = 28, className = "", ring = false }) {
  return (
    <span
      className={`avatar ${ring ? "avatar-ring" : ""} ${className}`}
      style={{ "--h": hue(name), width: size, height: size, fontSize: Math.max(10, Math.round(size * 0.38)) }}
      title={name || undefined}
      aria-label={name || undefined}
    >
      {initials(name)}
    </span>
  )
}

export function AvatarStack({ names = [], max = 4, size = 28 }) {
  const shown = names.slice(0, max)
  const extra = names.length - shown.length
  return (
    <span className="inline-flex items-center">
      {shown.map((n, i) => <Avatar key={n + i} name={n} size={size} ring className={i ? "-ml-2" : ""} />)}
      {extra > 0 && <span className="avatar avatar-ring -ml-2 !bg-white/10 !text-emerald-100/70" style={{ width: size, height: size, fontSize: 11 }}>+{extra}</span>}
    </span>
  )
}
