import { useCallback, useEffect, useMemo, useState } from "react"
import { Send, Trash2 } from "lucide-react"
import API from "../api/api"
import Field from "./fx/Field"
import { useToast } from "./fx/Toast"
import useUser from "../hooks/useUser"
import { isManagerUp } from "../lib/roles"
import { btnPrimary, errorMessage } from "../lib/ui"
import { timeAgo } from "../utils/helpers"

// Discussion thread for a task or a meeting. Type "@" to mention a teammate.
export default function CommentsPanel({ objectType, objectId, onChange }) {

  const toast = useToast()
  const [user] = useUser()
  const [items, setItems] = useState(null)
  const [members, setMembers] = useState([])
  const [body, setBody] = useState("")
  const [picked, setPicked] = useState({})      // id -> name for mentions chosen from the list
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  const load = useCallback(async () => {
    try {
      const res = await API.get("/comments", { params: { object_type: objectType, object_id: objectId } })
      setItems(res.data); setError("")
    } catch (err) { setError(errorMessage(err, "Could not load comments.")) }
  }, [objectType, objectId])

  useEffect(() => { load() }, [load])
  useEffect(() => { API.get("/workspace").then(r => setMembers(r.data.members)).catch(() => {}) }, [])

  // "@ma" at the end of the text opens suggestions
  const query = useMemo(() => body.match(/(?:^|\s)@([^\s@]{0,20})$/)?.[1], [body])
  const suggestions = useMemo(() => {
    if (query === undefined) return []
    return members.filter(m => m.user_id !== user?.id && m.role !== "viewer" && m.name.toLowerCase().includes(query.toLowerCase())).slice(0, 5)
  }, [query, members, user])

  const choose = (m) => {
    setBody(b => b.replace(/@[^\s@]{0,20}$/, `@${m.name} `))
    setPicked(p => ({ ...p, [m.user_id]: m.name }))
  }

  const send = async (e) => {
    e.preventDefault()
    const text = body.trim()
    if (!text || busy) return
    setBusy(true)
    try {
      const mentions = Object.entries(picked).filter(([, name]) => text.includes(`@${name}`)).map(([id]) => id)
      await API.post("/comments", { object_type: objectType, object_id: objectId, body: text, mentions })
      setBody(""); setPicked({})
      await load(); onChange?.()
    } catch (err) { toast(errorMessage(err, "Could not post the comment."), "error") }
    finally { setBusy(false) }
  }

  const remove = async (id) => {
    try { await API.delete(`/comments/${id}`); await load(); onChange?.() }
    catch (err) { toast(errorMessage(err, "Could not delete the comment."), "error") }
  }

  return (
    <div>
      {error && <p role="alert" className="mb-3 text-sm text-red-300">{error}</p>}

      {items === null && !error && <p className="text-sm text-emerald-100/40">Loading...</p>}
      {items && items.length === 0 && <p className="mb-4 text-sm text-emerald-100/45">No comments yet. Start the discussion.</p>}

      <ul className="mb-4 max-h-80 space-y-4 overflow-y-auto pr-1">
        {(items || []).map(c => (
          <li key={c._id} className="flex gap-3">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-emerald-400/15 text-xs font-semibold text-emerald-200">{(c.author_name || "?")[0].toUpperCase()}</div>
            <div className="min-w-0 flex-1">
              <p className="text-xs text-emerald-100/45"><b className="font-medium text-emerald-50">{c.author_name}</b> · {timeAgo(c.created_at)}</p>
              <p className="mt-0.5 whitespace-pre-wrap break-words text-sm text-emerald-50/85">{c.body}</p>
            </div>
            {(c.author_id === user?.id || isManagerUp(user?.role)) && (
              <button onClick={() => remove(c._id)} aria-label="Delete comment" className="self-start text-emerald-100/25 transition hover:text-red-300"><Trash2 size={14} /></button>
            )}
          </li>
        ))}
      </ul>

      <form onSubmit={send} className="relative">
        {suggestions.length > 0 && (
          <ul role="listbox" aria-label="Mention suggestions" className="absolute bottom-full left-0 mb-2 w-60 overflow-hidden rounded-xl border border-white/10 bg-(--panel-pop)/95 shadow-xl backdrop-blur-xl">
            {suggestions.map(m => (
              <li key={m.user_id}><button type="button" role="option" onClick={() => choose(m)} className="block w-full px-3 py-2 text-left text-sm text-emerald-50 hover:bg-white/5">{m.name}</button></li>
            ))}
          </ul>
        )}
        <Field as="textarea" rows={3} value={body} onChange={(e) => setBody(e.target.value)} placeholder="Write a comment... type @ to mention someone" aria-label="Comment"
          onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && e.key === "Enter") send(e) }} />
        <div className="mt-2 flex items-center justify-between">
          <span className="text-[11px] text-emerald-100/35">{body.length}/2000 · Ctrl+Enter to send</span>
          <button className={btnPrimary} disabled={busy || !body.trim() || body.length > 2000}><Send size={14} /> Comment</button>
        </div>
      </form>
    </div>
  )
}
