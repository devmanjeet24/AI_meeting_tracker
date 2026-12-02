import CountUp from "../fx/CountUp"

export default function KpiTile({ label, value, icon: Icon, tone, foot, i = 0, alert = false }) {
  return (
    <div className={`kpi rise relative overflow-hidden p-5 ${alert ? "kpi-alert" : ""}`} style={{ "--i": i }}>
      <div className="mb-4 flex items-center justify-between">
        <span className="text-xs font-medium uppercase tracking-wider text-emerald-100/55">{label}</span>
        <span className={`flex h-9 w-9 items-center justify-center rounded-xl ${tone}`}><Icon size={17} /></span>
      </div>
      <p className="font-display text-4xl tabular-nums text-emerald-50"><CountUp value={value} /></p>
      {foot && <p className="mt-1.5 text-xs text-emerald-100/50">{foot}</p>}
    </div>
  )
}
