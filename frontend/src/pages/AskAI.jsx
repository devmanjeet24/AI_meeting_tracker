import { useEffect, useRef, useState } from "react"
import { Link } from "react-router-dom"
import { Sparkles, Send, FileText } from "lucide-react"
import API from "../api/api"
import DashboardLayout from "../Layout/DashboardLayout"
import Field from "../components/fx/Field"
import useUser from "../hooks/useUser"
import { isManagerUp } from "../lib/roles"
import { btnPrimary, errorMessage } from "../lib/ui"

const IDEAS = ["What did we decide about pricing?", "Which risks keep coming up?", "What happened in our last planning meeting?"]

export default function AskAI() {

  const [user] = useUser()
  const [chat, setChat] = useState([])
  const [q, setQ] = useState("")
  const [busy, setBusy] = useState(false)
  const end = useRef(null)

  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }) }, [chat, busy])

  const ask = async (e, preset) => {
    e?.preventDefault()
    const question = (preset || q).trim()
    if (!question || busy) return
    const history = chat.map(c => ({ role: c.role, content: c.content }))
    setChat(c => [...c, { role: "user", content: question }])
    setQ(""); setBusy(true)
    try {
      const res = await API.post("/ai/ask", { question, history })
      setChat(c => [...c, { role: "assistant", content: res.data.answer, sources: res.data.sources }])
    } catch (err) {
      setChat(c => [...c, { role: "assistant", content: errorMessage(err, "Sorry, I could not answer that."), sources: [] }])
    } finally { setBusy(false) }
  }

  return (
    <DashboardLayout title="Ask AI" subtitle={isManagerUp(user?.role) ? "Ask questions across every meeting in your workspace." : "Ask questions across the meetings you attended."}>

      <div className="glass flex h-[32rem] max-w-3xl flex-col p-4">

        <div className="flex-1 space-y-4 overflow-y-auto p-2">

          {chat.length === 0 && (
            <div className="flex h-full flex-col items-center justify-center gap-4 text-center">
              <Sparkles size={28} className="text-emerald-300" />
              <p className="max-w-sm text-sm text-emerald-100/55">Answers come only from meeting notes you are allowed to see, and each answer names the meetings it used.</p>
              <div className="flex flex-wrap justify-center gap-2">
                {IDEAS.map(s => <button key={s} onClick={() => ask(null, s)} className="rounded-full border border-white/10 px-3 py-1.5 text-xs text-emerald-100/70 transition hover:border-emerald-300/30 hover:bg-white/5">{s}</button>)}
              </div>
            </div>
          )}

          {chat.map((c, i) => (
            <div key={i} className={`flex ${c.role === "user" ? "justify-end" : "justify-start"}`}>
              <div className={`max-w-[88%] rounded-2xl px-4 py-2.5 text-sm ${c.role === "user" ? "bg-emerald-400/20 text-emerald-50" : "bg-white/[0.06] text-emerald-50/85"}`}>
                <p className="whitespace-pre-line">{c.content}</p>
                {c.sources?.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2 border-t border-white/10 pt-2.5">
                    {c.sources.map(s => (
                      <Link key={s.id} to={`/meetings/${s.id}`} className="inline-flex items-center gap-1 rounded-md bg-white/5 px-2 py-1 text-[11px] text-emerald-200 hover:bg-white/10">
                        <FileText size={11} />{s.title}{s.date ? ` · ${s.date}` : ""}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}

          {busy && <div className="flex gap-1.5 px-2 py-3" aria-label="Thinking">{[0, 1, 2].map(i => <span key={i} className="h-2 w-2 animate-bounce rounded-full bg-emerald-300" style={{ animationDelay: `${i * 120}ms` }} />)}</div>}
          <div ref={end} />
        </div>

        <form onSubmit={ask} className="mt-3 flex gap-2">
          <Field value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about your meetings..." aria-label="Question" maxLength={500} />
          <button className={btnPrimary} disabled={busy || !q.trim()}><Send size={16} /></button>
        </form>

      </div>

    </DashboardLayout>
  )
}
