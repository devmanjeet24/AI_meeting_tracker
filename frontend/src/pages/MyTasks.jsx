import { useEffect, useState, useCallback, useMemo } from "react"
import { Link } from "react-router-dom"
import { CheckCircle2, Play, RotateCcw, CalendarDays, AlertTriangle, ListChecks } from "lucide-react"
import API from "../api/api"
import DashboardLayout from "../Layout/DashboardLayout"
import Loader from "../components/Loader"
import EmptyState from "../components/EmptyState"
import { useToast } from "../components/fx/Toast"
import useUser from "../hooks/useUser"
import { isManagerUp } from "../lib/roles"
import { badgeCls, priorityStyles, statusStyles, btnPrimary, btnSecondary, errorBox, errorMessage } from "../lib/ui"

const SECTIONS = [
  ["overdue", "Overdue", "text-red-300"],
  ["week", "Due in the next 7 days", "text-amber-300"],
  ["later", "Later or no deadline", "text-emerald-100/70"],
  ["done", "Done", "text-emerald-300"],
]

function bucket(a) {
  if (a.status === "Done") return "done"
  if (a.overdue || (a.due_in_days !== null && a.due_in_days < 0)) return "overdue"
  if (a.due_in_days !== null && a.due_in_days <= 7) return "week"
  return "later"
}

export default function MyTasks() {

  const toast = useToast()
  const [user] = useUser()
  const [tasks, setTasks] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState("")

  const load = useCallback(async () => {
    try {
      const res = await API.get("/actions?mine=1")
      setTasks(res.data); setError("")
    } catch (err) {
      setError(errorMessage(err, "Could not load your tasks."))
    } finally { setLoading(false) }
  }, [])

  useEffect(() => { load() }, [load])

  const move = async (a, status) => {
    setBusy(a._id)
    try {
      await API.patch(`/actions/${a._id}`, { status })
      toast(status === "Done" ? "Nice, marked as done" : `Moved to ${status}`)
      await load()
    } catch (err) {
      toast(errorMessage(err, "Could not update the task."), "error")
    } finally { setBusy("") }
  }

  const grouped = useMemo(() => {
    const g = { overdue: [], week: [], later: [], done: [] }
    tasks.forEach(a => g[bucket(a)].push(a))
    g.week.sort((a, b) => a.due_in_days - b.due_in_days)
    return g
  }, [tasks])

  const open = tasks.filter(a => a.status !== "Done").length

  return (
    <DashboardLayout title="My tasks" subtitle={loading ? "" : `${open} open · ${grouped.overdue.length} overdue`}>

      {loading ? <Loader /> : (
        <>
          {error && <p role="alert" className={`${errorBox} mb-6`}>{error}</p>}

          {tasks.length === 0 && !error ? (
            <EmptyState icon={ListChecks} title="Nothing assigned to you" text="When someone assigns you a task it shows up here and you get a notification." />
          ) : (
            <div className="space-y-8">
              {SECTIONS.map(([key, label, tone]) => grouped[key].length > 0 && (
                <section key={key}>
                  <h2 className={`mb-3 text-sm font-semibold ${tone}`}>{label} <span className="ml-1 opacity-60">{grouped[key].length}</span></h2>
                  <ul className="space-y-3">
                    {grouped[key].map(a => (
                      <li key={a._id} className="glass flex flex-col gap-3 p-4 sm:flex-row sm:items-center">

                        <div className="min-w-0 flex-1">
                          <p className={`text-sm font-semibold ${a.status === "Done" ? "text-emerald-100/50 line-through" : "text-emerald-50"}`}>{a.task}</p>
                          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-emerald-100/55">
                            <span className={`${badgeCls} ${priorityStyles[a.priority] || priorityStyles.Low}`}>{a.priority}</span>
                            <span className={`${badgeCls} ${statusStyles[a.status] || statusStyles.Pending}`}>{a.status}</span>
                            <span className="inline-flex items-center gap-1"><CalendarDays size={12} />{a.deadline || "No deadline"}</span>
                            {a.overdue && <span className="inline-flex items-center gap-1 text-red-300"><AlertTriangle size={12} />Overdue</span>}
                            {a.meeting_title && (a.meeting_accessible === false
                              ? <span>from {a.meeting_title}</span>
                              : <Link to={`/meetings/${a.meeting_id}`} className="text-emerald-300/70 hover:text-emerald-300">from {a.meeting_title}</Link>)}
                          </div>
                        </div>

                        <div className="flex shrink-0 gap-2">
                          {a.status === "Pending" && (
                            <button disabled={busy === a._id} onClick={() => move(a, "In Progress")} className={btnSecondary}><Play size={14} /> Start</button>
                          )}
                          {a.status !== "Done" && (
                            <button disabled={busy === a._id} onClick={() => move(a, "Done")} className={btnPrimary}><CheckCircle2 size={15} /> Done</button>
                          )}
                          {a.status === "Done" && isManagerUp(user?.role) && (
                            <button disabled={busy === a._id} onClick={() => move(a, "In Progress")} className={btnSecondary}><RotateCcw size={14} /> Reopen</button>
                          )}
                        </div>

                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </div>
          )}
        </>
      )}

    </DashboardLayout>
  )
}
