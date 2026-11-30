import { useState } from "react"
import { Link } from "react-router-dom"
import { CalendarDays, User, Trash2, AlertTriangle, MessageSquare } from "lucide-react"
import CommentsPanel from "./CommentsPanel"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import API from "../api/api"
import { useToast } from "./fx/Toast"
import { badgeCls, priorityStyles, statusStyles, btnPrimary, errorMessage } from "../lib/ui"
import useUser from "../hooks/useUser"
import { isManagerUp } from "../lib/roles"

const STATUSES = ["Pending", "In Progress", "Done"]
const PRIORITIES = ["High", "Medium", "Low"]

export default function ActionCard({ action, refresh, index = 0, draggable = false, compact = false, members = [] }) {

  const toast = useToast()
  const [user] = useUser()
  const manage = isManagerUp(user?.role)   // members: status only (the server enforces this too)
  const [deadline, setDeadline] = useState(action.deadline || "")
  const [saving, setSaving] = useState(false)
  const [showComments, setShowComments] = useState(false)

  const changed = deadline !== (action.deadline || "")

  const update = async (payload, msg = "Saved") => {

    setSaving(true)

    try {

      await API.patch(`/actions/${action._id}`, payload)
      toast(msg)
      await refresh()

    } catch (err) {

      toast(errorMessage(err, "Update failed. Please try again."), "error")

    } finally {

      setSaving(false)

    }

  }

  const remove = async () => {

    try {

      await API.delete(`/actions/${action._id}`)
      toast("Action deleted")
      await refresh()

    } catch (err) {

      toast(errorMessage(err, "Could not delete."), "error")

    }

  }

  return (

    <div
      className={`glass glass-lift rise flex flex-col p-4 ${draggable ? "cursor-grab active:cursor-grabbing" : ""}`}
      style={{ "--i": index }}
      draggable={draggable}
      onDragStart={(e) => e.dataTransfer.setData("text/plain", action._id)}
    >

      <div className="mb-2.5 flex flex-wrap items-center gap-2">

        <select
          value={action.priority || "Medium"}
          disabled={saving || !manage}
          onChange={(e) => update({ priority: e.target.value }, "Priority updated")}
          className={`${badgeCls} cursor-pointer appearance-none border-0 outline-none ${priorityStyles[action.priority] || priorityStyles.Low}`}
          aria-label="Priority"
        >
          {PRIORITIES.map((p) => <option key={p} value={p} className="bg-emerald-950">{p}</option>)}
        </select>

        {!compact && (
          <span className={`${badgeCls} ${statusStyles[action.status] || statusStyles.Pending}`}>{action.status}</span>
        )}

        {action.overdue && (
          <span className={`${badgeCls} bg-red-500/15 text-red-300 ring-red-400/30`}><AlertTriangle size={11} className="mr-1" />Overdue</span>
        )}

        {manage && (
          <button onClick={remove} aria-label="Delete action" className="ml-auto text-emerald-100/30 transition hover:text-red-300">
            <Trash2 size={15} />
          </button>
        )}

      </div>

      <h3 className="mb-3 text-sm font-semibold leading-snug text-emerald-50">{action.task}</h3>

      {action.meeting_title && action.meeting_id && (
        action.meeting_accessible === false
          ? <span className="mb-3 truncate text-xs text-emerald-100/40">from {action.meeting_title}</span>
          : <Link to={`/meetings/${action.meeting_id}`} className="mb-3 truncate text-xs text-emerald-300/70 hover:text-emerald-300">from {action.meeting_title}</Link>
      )}

      <div className="space-y-2">

        {manage ? (
          <>
            <label className="flex items-center gap-2">
              <User size={13} className="shrink-0 text-emerald-100/40" />
              <select value={action.assignee_id || ""} disabled={saving} aria-label="Assignee"
                onChange={(e) => update({ assignee_id: e.target.value || null }, e.target.value ? "Assigned" : "Unassigned")}
                className="field-input !py-1.5 !text-xs">
                <option value="">Unassigned</option>
                {members.filter(m => m.role !== "viewer").map(m => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}
              </select>
            </label>
            {!action.assignee_id && action.owner && (
              <p className="pl-5 text-[11px] text-amber-300/80">AI heard &ldquo;{action.owner}&rdquo; but could not match a team member. Pick one above.</p>
            )}

            <label className="flex items-center gap-2">
              <CalendarDays size={13} className="shrink-0 text-emerald-100/40" />
              <input value={deadline} onChange={(e) => setDeadline(e.target.value)} placeholder="No deadline (e.g. 2026-12-01)" className="field-input !py-1.5 !text-xs" />
            </label>

            {changed && (
              <button onClick={() => update({ deadline })} disabled={saving} className={`${btnPrimary} w-full py-1.5`}>
                Save changes
              </button>
            )}
          </>
        ) : (
          <>
            <p className="flex items-center gap-2 text-xs text-emerald-100/70"><User size={13} className="shrink-0 text-emerald-100/40" />{action.assignee_name || action.owner || "Unassigned"}</p>
            <p className="flex items-center gap-2 text-xs text-emerald-100/70"><CalendarDays size={13} className="shrink-0 text-emerald-100/40" />{action.deadline || "No deadline"}</p>
          </>
        )}

      </div>

      <button onClick={() => setShowComments(true)} aria-label={`Comments (${action.comment_count || 0})`}
        className="mt-3 inline-flex items-center gap-1.5 self-start text-xs text-emerald-100/50 transition hover:text-emerald-200">
        <MessageSquare size={13} /> {action.comment_count ? `${action.comment_count} comment${action.comment_count > 1 ? "s" : ""}` : "Comment"}
      </button>

      {!compact && (
        <div className="mt-4 flex rounded-xl bg-black/25 p-1">
          {STATUSES.map((s) => (
            <button
              key={s}
              onClick={() => s !== action.status && update({ status: s }, `Moved to ${s}`)}
              disabled={saving || (!manage && action.status === "Done" && s !== action.status)}
              title={!manage && action.status === "Done" && s !== action.status ? "Only a manager can reopen a completed task" : undefined}
              className={`flex-1 rounded-lg px-2 py-1.5 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${
                action.status === s ? "bg-emerald-400/15 text-emerald-200 shadow-[inset_0_0_0_1px_rgba(52,211,153,0.25)]" : "text-emerald-100/45 hover:text-emerald-100"
              }`}
            >
              {s}
            </button>
          ))}
        </div>
      )}

      <Dialog open={showComments} onOpenChange={setShowComments}>
        <DialogContent>
          <DialogHeader><DialogTitle className="pr-6 leading-snug">{action.task}</DialogTitle></DialogHeader>
          <CommentsPanel objectType="action" objectId={action._id} onChange={refresh} />
        </DialogContent>
      </Dialog>

    </div>

  )

}
