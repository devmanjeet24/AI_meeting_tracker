import { Check } from "lucide-react"

// Toggle chips for workspace members. `value` is a list of user ids.
export default function AttendeePicker({ members = [], value = [], onChange, excludeId }) {

  const list = members.filter(m => m.user_id !== excludeId && m.role !== "viewer")

  if (list.length === 0) {
    return <p className="text-xs text-emerald-100/40">No teammates yet. Invite people from the Team page.</p>
  }

  const toggle = (id) => onChange(value.includes(id) ? value.filter(x => x !== id) : [...value, id])

  return (
    <div className="flex flex-wrap gap-2">
      {list.map(m => {
        const on = value.includes(m.user_id)
        return (
          <button type="button" key={m.user_id} onClick={() => toggle(m.user_id)} aria-pressed={on}
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs transition ${on ? "bg-emerald-400/15 text-emerald-200 ring-1 ring-emerald-300/40" : "text-emerald-100/55 ring-1 ring-white/10 hover:bg-white/5"}`}>
            {on && <Check size={12} />}{m.name}
          </button>
        )
      })}
    </div>
  )
}
