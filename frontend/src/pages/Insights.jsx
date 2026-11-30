import { useEffect, useState } from "react"
import { BarChart3, ShieldAlert, AlertTriangle, CheckCircle2, ListTodo } from "lucide-react"
import API from "../api/api"
import DashboardLayout from "../Layout/DashboardLayout"
import Loader from "../components/Loader"
import EmptyState from "../components/EmptyState"
import { BarChart } from "../components/Charts"
import useUser from "../hooks/useUser"
import { isManagerUp, ROLE_LABEL, ROLE_STYLE } from "../lib/roles"
import { badgeCls, errorBox, errorMessage } from "../lib/ui"

function Tile({ icon: Icon, label, value, tone }) {
  return (
    <div className="glass p-5">
      <div className={`mb-3 flex h-9 w-9 items-center justify-center rounded-xl ${tone}`}><Icon size={18} /></div>
      <p className="text-3xl font-semibold text-emerald-50">{value}</p>
      <p className="text-xs text-emerald-100/50">{label}</p>
    </div>
  )
}

export default function Insights() {

  const [user] = useUser()
  const [data, setData] = useState(null)
  const [error, setError] = useState("")
  const allowed = user ? isManagerUp(user.role) : null     // null = role not known yet: do not call the API

  useEffect(() => {
    if (!allowed) return
    API.get("/stats/team").then(r => setData(r.data)).catch(err => setError(errorMessage(err, "Could not load insights.")))
  }, [allowed])

  if (allowed === null) return <DashboardLayout title="Team insights"><Loader /></DashboardLayout>

  if (!allowed) {
    return (
      <DashboardLayout title="Team insights">
        <EmptyState icon={ShieldAlert} title="Managers only" text="Your role cannot view team workload." actionLabel="Back to dashboard" actionTo="/dashboard" />
      </DashboardLayout>
    )
  }

  const maxOpen = Math.max(1, ...(data?.members || []).map(m => m.open))

  return (
    <DashboardLayout title="Team insights" subtitle="Who is carrying what, and how fast work gets done.">

      {error && <p role="alert" className={`${errorBox} mb-6`}>{error}</p>}
      {!data && !error && <Loader />}

      {data && (
        <div className="space-y-8">

          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Tile icon={ListTodo} label="Open tasks" value={data.totals.open} tone="bg-sky-400/15 text-sky-300" />
            <Tile icon={AlertTriangle} label="Overdue" value={data.totals.overdue} tone="bg-red-400/15 text-red-300" />
            <Tile icon={CheckCircle2} label="Done in 30 days" value={data.totals.done_30d} tone="bg-emerald-400/15 text-emerald-300" />
            <Tile icon={BarChart3} label="Unassigned open" value={data.unassigned_open} tone="bg-amber-400/15 text-amber-300" />
          </div>

          <section className="glass overflow-x-auto p-5">
            <h2 className="mb-4 text-sm font-semibold text-emerald-50">Workload by person</h2>
            <table className="w-full min-w-[40rem] text-left text-sm">
              <thead className="text-xs uppercase tracking-wider text-emerald-100/45">
                <tr><th className="pb-3 font-medium">Person</th><th className="pb-3 font-medium">Open</th><th className="pb-3 font-medium">In progress</th><th className="pb-3 font-medium">Overdue</th><th className="pb-3 font-medium">Done (30d)</th><th className="pb-3 font-medium">Avg days to finish</th></tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {data.members.map(m => (
                  <tr key={m.user_id}>
                    <td className="py-3"><span className="font-medium text-emerald-50">{m.name}</span> <span className={`${badgeCls} ml-2 ${ROLE_STYLE[m.role]}`}>{ROLE_LABEL[m.role]}</span></td>
                    <td className="py-3">
                      <div className="flex items-center gap-2"><span className="w-5 text-emerald-50">{m.open}</span>
                        <div className="h-1.5 w-24 rounded-full bg-white/10"><div className="h-full rounded-full bg-emerald-400" style={{ width: `${(m.open / maxOpen) * 100}%` }} /></div></div>
                    </td>
                    <td className="py-3 text-emerald-100/70">{m.in_progress}</td>
                    <td className={`py-3 ${m.overdue ? "font-semibold text-red-300" : "text-emerald-100/70"}`}>{m.overdue}</td>
                    <td className="py-3 text-emerald-100/70">{m.done_30d}</td>
                    <td className="py-3 text-emerald-100/70">{m.avg_days_to_complete ?? "n/a"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section className="glass p-5">
            <h2 className="mb-4 text-sm font-semibold text-emerald-50">Tasks completed per week</h2>
            <BarChart data={data.completed_by_week.map(w => ({ label: w.week.slice(5), value: w.completed }))} />
          </section>

        </div>
      )}

    </DashboardLayout>
  )
}
