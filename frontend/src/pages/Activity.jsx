import { useEffect, useState } from "react"
import { ScrollText, ShieldAlert } from "lucide-react"
import API from "../api/api"
import DashboardLayout from "../Layout/DashboardLayout"
import Loader from "../components/Loader"
import EmptyState from "../components/EmptyState"
import useUser from "../hooks/useUser"
import { isManagerUp } from "../lib/roles"
import { errorBox, errorMessage } from "../lib/ui"
import { timeAgo } from "../utils/helpers"

function sentence(r) {
  const what = r.label ? `"${r.label}"` : `a ${r.object_type}`
  switch (r.verb) {
    case "created": return `created ${r.object_type} ${what}`
    case "deleted": return `deleted ${r.object_type} ${what}`
    case "status_changed": return `moved ${what} from ${r.before?.status ?? "?"} to ${r.after?.status ?? "?"}`
    case "updated": return `updated ${what}${r.after ? ` (${Object.keys(r.after).join(", ")})` : ""}`
    case "invited": return `invited ${r.label || "someone"} as ${r.after?.role ?? "member"}`
    case "role_changed": return `changed ${r.label || "a member"} from ${r.before?.role} to ${r.after?.role}`
    case "removed": return `removed ${r.label || "a member"} from the workspace`
    case "left": return "left the workspace"
    case "ownership_transferred": return `transferred ownership to ${r.label || "another member"}`
    default: return `${r.verb.replace(/_/g, " ")} ${what}`
  }
}

export default function Activity() {

  const [user] = useUser()
  const [rows, setRows] = useState(null)
  const [error, setError] = useState("")
  const allowed = user ? isManagerUp(user.role) : null   // null = role not known yet: do not call the API

  useEffect(() => {
    if (!allowed) return
    API.get("/activity").then(r => setRows(r.data)).catch(err => setError(errorMessage(err, "Could not load activity.")))
  }, [allowed])

  if (allowed === null) return <DashboardLayout title="Activity"><Loader /></DashboardLayout>

  if (!allowed) {
    return (
      <DashboardLayout title="Activity">
        <EmptyState icon={ShieldAlert} title="Managers only" text="Your role cannot view the activity log." actionLabel="Back to dashboard" actionTo="/dashboard" />
      </DashboardLayout>
    )
  }

  return (
    <DashboardLayout title="Activity" subtitle="Who changed what in your workspace (latest 100).">
      {error && <p role="alert" className={`${errorBox} mb-6`}>{error}</p>}
      {!rows && !error && <Loader />}
      {rows && rows.length === 0 && <EmptyState icon={ScrollText} title="No activity yet" text="Changes to meetings, tasks and people will be listed here." />}
      {rows && rows.length > 0 && (
        <ul className="glass divide-y divide-white/[0.06]">
          {rows.map(r => (
            <li key={r._id} className="flex items-start gap-3 px-5 py-3.5 text-sm">
              <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-emerald-400/15 text-xs font-semibold text-emerald-200">
                {(r.actor_name || "?")[0].toUpperCase()}
              </div>
              <p className="min-w-0 flex-1 text-emerald-100/75"><b className="font-medium text-emerald-50">{r.actor_name || "Someone"}</b> {sentence(r)}</p>
              <time className="shrink-0 text-xs text-emerald-100/35" title={r.at}>{timeAgo(r.at)}</time>
            </li>
          ))}
        </ul>
      )}
    </DashboardLayout>
  )
}
