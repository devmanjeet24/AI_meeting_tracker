import { useEffect, useState, useCallback, useMemo } from "react"
import { Link } from "react-router-dom"
import { CalendarCheck, Clock, CheckCircle2, AlertTriangle, ArrowUpRight, Hash, Flame, Plus } from "lucide-react"
import API from "../api/api"
import MeetingCard from "../components/MeetingCard"
import DashboardLayout from "../Layout/DashboardLayout"
import EmptyState from "../components/EmptyState"
import CountUp from "../components/fx/CountUp"
import { Donut } from "../components/Charts"
import NextMeetingCard from "../components/dashboard/NextMeetingCard"
import KpiTile from "../components/dashboard/KpiTile"
import TaskList from "../components/dashboard/TaskList"
import UpNextList from "../components/dashboard/UpNextList"
import WeekBars from "../components/dashboard/WeekBars"
import Workload from "../components/dashboard/Workload"
import useUser from "../hooks/useUser"
import { isManagerUp } from "../lib/roles"
import { errorBox } from "../lib/ui"

function greeting() {
  const h = new Date().getHours()
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"
}

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`

function Panel({ title, action, children, className = "", i = 0 }) {
  return (
    <section className={`panel rise min-w-0 p-6 ${className}`} style={{ "--i": i }}>
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold tracking-wide text-emerald-50">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

const SeeAll = ({ to, children = "View all" }) => (
  <Link to={to} className="inline-flex items-center gap-1 text-xs font-medium text-emerald-300 transition hover:text-emerald-200">{children} <ArrowUpRight size={13} /></Link>
)

function Skeleton() {
  return (
    <div className="space-y-5" aria-busy="true" aria-label="Loading your dashboard">
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="skeleton h-72 lg:col-span-8" style={{ borderRadius: 24 }} />
        <div className="skeleton h-72 lg:col-span-4" style={{ borderRadius: 24 }} />
      </div>
      <div className="grid grid-cols-2 gap-5 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-32" style={{ borderRadius: 20 }} />)}</div>
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="skeleton h-80 lg:col-span-7" style={{ borderRadius: 24 }} />
        <div className="skeleton h-80 lg:col-span-5" style={{ borderRadius: 24 }} />
      </div>
    </div>
  )
}

export default function Dashboard() {

  const [user] = useUser()
  const [meetings, setMeetings] = useState([])
  const [actions, setActions] = useState([])
  const [stats, setStats] = useState(null)
  const [next, setNext] = useState([])
  const [members, setMembers] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")

  const fetchData = useCallback(async () => {
    try {
      const [m, a, s, u, w] = await Promise.all([
        API.get("/meetings"), API.get("/actions"), API.get("/stats/overview"),
        API.get("/meetings/upcoming").catch(() => ({ data: [] })),
        API.get("/workspace").catch(() => ({ data: { members: [] } })),
      ])
      setMeetings(m.data); setActions(a.data); setStats(s.data); setNext(u.data); setMembers(w.data.members || [])
      setError("")
    } catch {
      setError("Could not load your data. Please check that the server is running.")
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { fetchData() }, [fetchData])

  const manager = isManagerUp(user?.role)
  const first = user?.name?.split(" ")[0]
  const nameOf = useMemo(() => Object.fromEntries(members.map((m) => [m.user_id, m.name])), [members])

  const openActions = useMemo(() => {
    const rank = (a) => (a.overdue ? 0 : 1)
    return actions.filter((a) => a.status !== "Done").sort((a, b) => rank(a) - rank(b) || (a.due_in_days ?? 999) - (b.due_in_days ?? 999))
  }, [actions])
  const recent = useMemo(() => meetings.filter((m) => m.status !== "scheduled" && m.status !== "cancelled").slice(0, 3), [meetings])

  const headline = useMemo(() => {
    if (!stats) return "Here is what is happening across your meetings."
    const parts = []
    if (next.length) parts.push(`${plural(next.length, "meeting")} coming up`)
    if (stats.overdue) parts.push(`${plural(stats.overdue, "overdue task")}`)
    if (parts.length) return `You have ${parts.join(" and ")}.`
    return stats.meetings === 0 && actions.length === 0 ? "Welcome! Create your first meeting to get started." : "You are all caught up. Nice."
  }, [stats, next, actions])

  const nextMeeting = next[0]
  const attendeeNames = nextMeeting ? (nextMeeting.attendee_ids || []).map((id) => nameOf[id]).filter(Boolean) : []

  return (

    <DashboardLayout
      title={`${greeting()}${first ? `, ${first}` : ""}`}
      subtitle={headline}
    >

      {loading ? <Skeleton /> : (

        <div className="space-y-5">

          {error && <p role="alert" className={errorBox}>{error}</p>}

          {stats && (
            <>
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">

                <NextMeetingCard meeting={nextMeeting} names={attendeeNames} canSchedule={manager} />

                <section className="panel rise flex min-w-0 flex-col items-center justify-center p-6 lg:col-span-4" style={{ "--i": 2 }}>
                  <h2 className="mb-5 self-start text-sm font-semibold tracking-wide text-emerald-50">Task completion</h2>
                  <Donut
                    size={168}
                    segments={[
                      { value: stats.done, color: "#34d399" },
                      { value: stats.in_progress, color: "#38bdf8" },
                      { value: stats.pending, color: "#fbbf24" },
                    ]}
                    center={<><span className="font-display text-4xl text-emerald-50"><CountUp value={stats.completion_rate} suffix="%" /></span><span className="text-[10px] uppercase tracking-wider text-emerald-100/45">done</span></>}
                  />
                  <div className="mt-6 flex gap-5 text-xs text-emerald-100/60">
                    <span><i className="mr-1.5 inline-block h-2 w-2 rounded-full bg-emerald-400" />Done {stats.done}</span>
                    <span><i className="mr-1.5 inline-block h-2 w-2 rounded-full bg-sky-400" />Active {stats.in_progress}</span>
                    <span><i className="mr-1.5 inline-block h-2 w-2 rounded-full bg-amber-400" />Pending {stats.pending}</span>
                  </div>
                </section>

              </div>

              <div className="grid grid-cols-2 gap-5 lg:grid-cols-4">
                <KpiTile i={3} label="Meetings" value={stats.meetings} icon={CalendarCheck} tone="bg-emerald-400/15 text-emerald-300" foot="held and summarised" />
                <KpiTile i={4} label="Pending" value={stats.pending} icon={Clock} tone="bg-amber-400/15 text-amber-300" foot="not started yet" />
                <KpiTile i={5} label="Overdue" value={stats.overdue} icon={AlertTriangle} tone="bg-rose-400/15 text-rose-300" foot={stats.overdue ? "need attention" : "nothing late"} alert={stats.overdue > 0} />
                <KpiTile i={6} label="Completed" value={stats.done} icon={CheckCircle2} tone="bg-sky-400/15 text-sky-300" foot={`${stats.completion_rate}% completion rate`} />
              </div>

              <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">

                <Panel i={7} title="Open tasks" className="lg:col-span-7" action={<SeeAll to="/actions" />}>
                  <TaskList actions={openActions.slice(0, 6)} refresh={fetchData} />
                </Panel>

                <Panel i={8} title="Up next" className="flex flex-col lg:col-span-5" action={<SeeAll to="/calendar">Calendar</SeeAll>}>
                  <UpNextList meetings={next.slice(nextMeeting ? 1 : 0, 5)} />
                  {manager && (
                    <Link to="/schedule" className="mt-auto flex items-center justify-center gap-2 rounded-2xl border border-dashed border-white/15 py-3 text-sm font-medium text-emerald-100/60 transition hover:border-emerald-300/40 hover:bg-emerald-400/5 hover:text-emerald-200">
                      <Plus size={15} /> Schedule a meeting
                    </Link>
                  )}
                </Panel>

              </div>

              <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">

                <Panel i={9} title="Meetings per week" className="lg:col-span-7">
                  <WeekBars weeks={stats.weekly} />
                </Panel>

                <div className="grid min-w-0 grid-cols-1 gap-5 lg:col-span-5">
                  <Panel i={10} title="Workload">
                    <Workload owners={stats.top_owners} />
                  </Panel>
                  {(stats.due_soon.length > 0 || stats.top_topics.length > 0) && (
                    <Panel i={11} title="Focus this week">
                      {stats.due_soon.length > 0 && (
                        <ul className="mb-3 space-y-2">
                          {stats.due_soon.map((d) => (
                            <li key={d._id} className="flex items-center gap-2.5 text-sm text-emerald-100/80"><Flame size={14} className="shrink-0 text-amber-300" /><span className="truncate">{d.task}</span><span className="ml-auto shrink-0 text-xs text-amber-300">{d.deadline}</span></li>
                          ))}
                        </ul>
                      )}
                      {stats.top_topics.length > 0 && (
                        <div className="flex flex-wrap gap-2">
                          {stats.top_topics.map((t) => <span key={t.topic} className="inline-flex items-center gap-1 rounded-lg bg-emerald-400/10 px-2.5 py-1 text-xs text-emerald-200"><Hash size={11} />{t.topic} · {t.count}</span>)}
                        </div>
                      )}
                    </Panel>
                  )}
                </div>

              </div>
            </>
          )}

          <section className="pt-2">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-sm font-semibold tracking-wide text-emerald-50">Recent meetings</h2>
              <SeeAll to="/meetings" />
            </div>
            {meetings.length === 0 ? (
              <EmptyState icon={CalendarCheck} title="No meetings yet" text="Create your first meeting and the AI will summarize it and extract action items." actionLabel="Create a meeting" actionTo="/upload" />
            ) : recent.length === 0 ? (
              <p className="panel p-6 text-sm text-emerald-100/55">Meetings you have held will show up here with their AI summary.</p>
            ) : (
              <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
                {recent.map((m, i) => <MeetingCard key={m._id} meeting={m} index={i + 12} />)}
              </div>
            )}
          </section>

        </div>

      )}

    </DashboardLayout>

  )

}
