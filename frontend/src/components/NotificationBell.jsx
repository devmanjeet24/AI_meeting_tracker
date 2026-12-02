import { useCallback, useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router-dom"
import { Bell } from "lucide-react"
import API from "../api/api"
import { timeAgo } from "../utils/helpers"

// Polls once a minute. No websockets, so it costs nothing to host.
export default function NotificationBell() {

  const navigate = useNavigate()
  const box = useRef(null)
  const [open, setOpen] = useState(false)
  const [data, setData] = useState({ items: [], unread: 0 })

  const load = useCallback(() => {
    API.get("/notifications").then((r) => setData(r.data)).catch(() => {})
  }, [])

  useEffect(() => {
    load()
    const t = setInterval(load, 60000)
    return () => clearInterval(t)
  }, [load])

  useEffect(() => {
    if (!open) return
    const away = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false) }
    document.addEventListener("mousedown", away)
    return () => document.removeEventListener("mousedown", away)
  }, [open])

  const toggle = () => { if (!open) load(); setOpen(o => !o) }

  const openItem = async (n) => {
    setOpen(false)
    if (!n.read) {
      setData(d => ({ unread: Math.max(0, d.unread - 1), items: d.items.map(x => x._id === n._id ? { ...x, read: true } : x) }))
      API.post(`/notifications/${n._id}/read`).catch(() => {})
    }
    if (n.link) navigate(n.link)
  }

  const readAll = async () => {
    setData(d => ({ unread: 0, items: d.items.map(x => ({ ...x, read: true })) }))
    API.post("/notifications/read-all").catch(() => {})
  }

  return (
    <div className="relative" ref={box}>

      <button onClick={toggle} aria-label={`Notifications${data.unread ? `, ${data.unread} unread` : ""}`}
        className="relative rounded-xl p-2 text-emerald-100/70 transition hover:bg-white/5 hover:text-emerald-50">
        <Bell size={19} />
        {data.unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-emerald-400 px-1 text-[10px] font-bold text-emerald-950">
            {data.unread > 9 ? "9+" : data.unread}
          </span>
        )}
      </button>

      {open && (
        <div role="dialog" aria-label="Notifications"
          className="absolute right-0 top-12 z-50 w-80 overflow-hidden rounded-2xl border border-white/10 bg-(--panel-pop)/95 shadow-2xl backdrop-blur-xl">
          <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-3">
            <span className="text-sm font-semibold text-emerald-50">Notifications</span>
            {data.unread > 0 && <button onClick={readAll} className="text-xs text-emerald-300 hover:underline">Mark all read</button>}
          </div>
          <ul className="max-h-96 overflow-y-auto">
            {data.items.length === 0 && <li className="px-4 py-8 text-center text-sm text-emerald-100/40">You are all caught up.</li>}
            {data.items.map(n => (
              <li key={n._id}>
                <button onClick={() => openItem(n)}
                  className={`flex w-full gap-3 px-4 py-3 text-left transition hover:bg-white/5 ${n.read ? "opacity-60" : ""}`}>
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.read ? "bg-transparent" : "bg-emerald-400"}`} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-emerald-50">{n.title}</span>
                    {n.body && <span className="block truncate text-xs text-emerald-100/55">{n.body.split("\n")[0]}</span>}
                    <span className="mt-0.5 block text-[11px] text-emerald-100/35">{timeAgo(n.created_at)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

    </div>
  )
}
