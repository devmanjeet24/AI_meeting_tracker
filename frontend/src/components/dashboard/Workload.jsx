import Avatar from "../Avatar"

export default function Workload({ owners }) {
  if (owners.length === 0) return <p className="py-4 text-sm text-emerald-100/50">No assigned tasks yet.</p>
  const max = Math.max(1, ...owners.map((o) => o.open))
  return (
    <ul className="space-y-3.5">
      {owners.map((o) => (
        <li key={o.owner} className="flex items-center gap-3">
          <Avatar name={o.owner} size={30} />
          <div className="min-w-0 flex-1">
            <div className="mb-1.5 flex items-baseline justify-between gap-2">
              <span className="truncate text-sm text-emerald-50">{o.owner}</span>
              <span className="shrink-0 text-xs tabular-nums text-emerald-100/55">{o.open} open</span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.08]">
              <div className="bar-x h-full rounded-full bg-gradient-to-r from-emerald-300 to-emerald-500" style={{ width: `${(o.open / max) * 100}%` }} />
            </div>
          </div>
        </li>
      ))}
    </ul>
  )
}
