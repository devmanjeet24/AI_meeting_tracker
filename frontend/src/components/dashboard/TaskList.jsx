import { useState } from "react"
import { Link } from "react-router-dom"
import { Check, ListTodo } from "lucide-react"
import API from "../../api/api"
import Avatar from "../Avatar"
import { useToast } from "../fx/Toast"
import { dueChip, PRIORITY_DOT } from "../../lib/dash"
import { badgeCls, errorMessage } from "../../lib/ui"

export default function TaskList({ actions, refresh }) {

  const toast = useToast()
  const [busy, setBusy] = useState(null)
  const [leaving, setLeaving] = useState(null)

  const complete = async (a) => {
    setBusy(a._id)
    try {
      await API.patch(`/actions/${a._id}`, { status: "Done" })
      setLeaving(a._id)
      toast("Marked as done")
      setTimeout(async () => { await refresh(); setLeaving(null) }, 520)
    } catch (err) {
      toast(errorMessage(err, "Could not update the task."), "error")
    } finally {
      setBusy(null)
    }
  }

  if (actions.length === 0) {
    return (
      <div className="flex flex-col items-center gap-2 py-10 text-center">
        <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-emerald-400/10 text-emerald-300"><ListTodo size={20} /></span>
        <p className="text-sm font-medium text-emerald-50">All caught up</p>
        <p className="text-xs text-emerald-100/50">Open tasks from your meetings will appear here.</p>
      </div>
    )
  }

  return (
    <ul className="-mx-2 divide-y divide-white/[0.06]">
      {actions.map((a) => {
        const due = dueChip(a)
        return (
          <li key={a._id} className={`task-row group flex items-center gap-3 rounded-xl px-2 py-3 transition-all duration-500 ease-[cubic-bezier(.16,1,.3,1)] ${leaving === a._id ? "leaving" : ""}`}>

            <button onClick={() => complete(a)} disabled={busy === a._id} aria-label={`Mark "${a.task}" as done`}
              className="check-btn flex h-6 w-6 shrink-0 items-center justify-center rounded-full ring-1 ring-white/25 transition hover:bg-emerald-400/20 hover:ring-emerald-300">
              <Check size={13} className="text-emerald-300 opacity-0 transition group-hover:opacity-70" />
            </button>

            <span className={`h-2 w-2 shrink-0 rounded-full ${PRIORITY_DOT[a.priority] || PRIORITY_DOT.Low}`} title={`${a.priority || "Low"} priority`} />

            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-emerald-50">{a.task}</p>
              {a.meeting_title && (
                a.meeting_accessible === false || !a.meeting_id
                  ? <p className="truncate text-xs text-emerald-100/45">{a.meeting_title}</p>
                  : <Link to={`/meetings/${a.meeting_id}`} className="truncate text-xs text-emerald-100/45 hover:text-emerald-200">{a.meeting_title}</Link>
              )}
            </div>

            {a.status === "In Progress" && <span className={`${badgeCls} bg-sky-400/10 text-sky-300 ring-sky-300/25 max-sm:hidden`}>In progress</span>}
            <span className={`${badgeCls} shrink-0 ${due.tone}`}>{due.text}</span>
            {(a.assignee_name || a.owner) && <span className="hidden sm:inline-flex"><Avatar name={a.assignee_name || a.owner} size={26} /></span>}

          </li>
        )
      })}
    </ul>
  )
}
