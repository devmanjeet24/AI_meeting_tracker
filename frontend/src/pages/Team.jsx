import { useEffect, useState, useCallback } from "react"
import { Copy, Check, Trash2, Crown, UserPlus, LogOut, Link2, X, ShieldOff } from "lucide-react"
import API from "../api/api"
import DashboardLayout from "../Layout/DashboardLayout"
import Loader from "../components/Loader"
import Field from "../components/fx/Field"
import { useToast } from "../components/fx/Toast"
import { btnPrimary, btnSecondary, errorBox, errorMessage, badgeCls, labelCls } from "../lib/ui"
import { ROLE_LABEL, ROLE_HELP, ROLE_STYLE, assignableRoles, canManageTarget, isAdminUp } from "../lib/roles"

export default function Team() {

  const toast = useToast()
  const [ws, setWs] = useState(null)
  const [error, setError] = useState("")
  const [email, setEmail] = useState("")
  const [role, setRole] = useState("member")
  const [busy, setBusy] = useState(false)
  const [link, setLink] = useState(null)
  const [copied, setCopied] = useState(false)

  const load = useCallback(async () => {
    try {
      const res = await API.get("/workspace")
      setWs(res.data); setError("")
    } catch (err) {
      setError(errorMessage(err, "Could not load the team."))
    }
  }, [])

  useEffect(() => { load() }, [load])

  const me = ws?.role
  const roles = assignableRoles(me)

  const act = async (fn, okMsg) => {
    try { await fn(); toast(okMsg); await load() }
    catch (err) { toast(errorMessage(err, "That did not work."), "error") }
  }

  const invite = async (e) => {
    e.preventDefault()
    if (!email.trim()) return
    setBusy(true)
    try {
      const res = await API.post("/workspace/invites", { email: email.trim(), role })
      setLink(res.data); setEmail(""); setCopied(false)
      toast("Invite created")
      await load()
    } catch (err) {
      toast(errorMessage(err, "Could not create the invite."), "error")
    } finally { setBusy(false) }
  }

  const copy = async () => {
    try { await navigator.clipboard.writeText(link.invite_url); setCopied(true); toast("Link copied") }
    catch { toast("Copy failed. Select the link and copy it manually.", "error") }
  }

  return (

    <DashboardLayout
      title="Team"
      subtitle={ws ? `${ws.name} · you are ${ROLE_LABEL[me]}` : "People and roles in your workspace."}
      actions={me && me !== "owner" && (
        <button className={btnSecondary} onClick={() => {
          if (window.confirm("Leave this workspace? You will get your own empty workspace.")) {
            act(async () => { await API.post("/workspace/leave"); window.location.href = "/dashboard" }, "You left the workspace")
          }
        }}><LogOut size={15} /> Leave</button>
      )}
    >

      {!ws && !error && <Loader />}
      {error && <p role="alert" className={`${errorBox} mb-6`}>{error}</p>}

      {ws && (
        <div className="grid gap-6 xl:grid-cols-[1fr_20rem]">

          <div className="space-y-6">

            {isAdminUp(me) && (
              <form onSubmit={invite} className="glass space-y-4 p-5">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-emerald-50"><UserPlus size={16} /> Invite someone</h2>
                <div className="grid gap-3 sm:grid-cols-[1fr_10rem_auto]">
                  <Field type="email" required placeholder="teammate@gmail.com" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email" />
                  <Field as="select" value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role">
                    {roles.map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                  </Field>
                  <button className={btnPrimary} disabled={busy}>{busy ? "Creating..." : "Create invite"}</button>
                </div>
                <p className="text-xs text-emerald-100/45">If email is set up on the server we also email the invite. Either way you can copy the link and send it yourself. It works once and expires in 7 days.</p>

                {link && (
                  <div className="rounded-xl border border-emerald-300/25 bg-emerald-400/[0.06] p-3.5">
                    <p className="mb-2 flex items-center gap-2 text-xs text-emerald-200"><Link2 size={13} /> Invite for {link.email} as {ROLE_LABEL[link.role]}. This link is shown only once.</p>
                    <p className="mb-2 text-xs text-emerald-100/55">{link.email_enabled ? `Email to ${link.email}: sending... (check Pending invites for the result)` : "Email is not set up on the server, so copy the link and send it yourself."}</p>
                    <div className="flex gap-2">
                      <input readOnly value={link.invite_url} onFocus={(e) => e.target.select()} className="field-input !py-2 !text-xs" aria-label="Invite link" />
                      <button type="button" onClick={copy} className={btnSecondary}>{copied ? <Check size={15} /> : <Copy size={15} />}{copied ? "Copied" : "Copy"}</button>
                    </div>
                  </div>
                )}
              </form>
            )}

            <section className="glass p-5">
              <h2 className="mb-4 text-sm font-semibold text-emerald-50">Members ({ws.members.length})</h2>
              <ul className="divide-y divide-white/[0.06]">
                {ws.members.map(m => {
                  const manageable = canManageTarget(me, m.role)
                  return (
                    <li key={m.user_id} className="flex flex-wrap items-center gap-3 py-3">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-emerald-300 to-emerald-600 text-sm font-semibold text-emerald-950">
                        {(m.name || m.email)[0].toUpperCase()}
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium text-emerald-50">{m.name}</p>
                        <p className="truncate text-xs text-emerald-100/45">{m.email}</p>
                      </div>

                      {manageable && roles.includes(m.role) ? (
                        <select value={m.role} aria-label={`Role of ${m.name}`}
                          onChange={(e) => act(() => API.patch(`/workspace/members/${m.user_id}`, { role: e.target.value }), "Role updated")}
                          className="field-input !w-32 !py-1.5 !text-xs">
                          {roles.map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                        </select>
                      ) : (
                        <span className={`${badgeCls} ${ROLE_STYLE[m.role]}`}>{ROLE_LABEL[m.role]}</span>
                      )}

                      {manageable && m.two_factor && (
                        <button title="Reset two-step verification" aria-label={`Reset two-step verification for ${m.name}`} className="text-emerald-100/35 transition hover:text-amber-300"
                          onClick={() => window.confirm(`Turn off two-step verification for ${m.name}? Only do this if they lost their phone and recovery codes. They will be signed out everywhere.`) &&
                            act(() => API.post(`/workspace/members/${m.user_id}/reset-2fa`), "Two-step verification was reset")}>
                          <ShieldOff size={16} />
                        </button>
                      )}
                      {me === "owner" && m.role !== "owner" && (
                        <button title="Make owner" aria-label={`Make ${m.name} the owner`} className="text-emerald-100/35 transition hover:text-amber-300"
                          onClick={() => window.confirm(`Make ${m.name} the owner? You will become an Admin.`) &&
                            act(() => API.post("/workspace/transfer", { user_id: m.user_id }), "Ownership transferred")}>
                          <Crown size={16} />
                        </button>
                      )}
                      {manageable && (
                        <button title="Remove" aria-label={`Remove ${m.name}`} className="text-emerald-100/35 transition hover:text-red-300"
                          onClick={() => window.confirm(`Remove ${m.name} from the workspace?`) &&
                            act(() => API.delete(`/workspace/members/${m.user_id}`), "Member removed")}>
                          <Trash2 size={16} />
                        </button>
                      )}
                    </li>
                  )
                })}
              </ul>
            </section>

            {isAdminUp(me) && ws.invites.length > 0 && (
              <section className="glass p-5">
                <h2 className="mb-3 text-sm font-semibold text-emerald-50">Pending invites</h2>
                <ul className="divide-y divide-white/[0.06]">
                  {ws.invites.map(i => (
                    <li key={i.id} className="flex items-center gap-3 py-2.5 text-sm">
                      <span className="min-w-0 flex-1 truncate text-emerald-50">{i.email}</span>
                      <span className={`${badgeCls} ${ROLE_STYLE[i.role]}`}>{ROLE_LABEL[i.role]}</span>
                      <span className="hidden text-xs text-emerald-100/40 md:block">{{ sent: "email sent", failed: "email failed, copy link", queued: "emailing...", disabled: "link only" }[i.email_status] || ""}</span>
                      <span className="hidden text-xs text-emerald-100/40 sm:block">expires {i.expires_at.slice(0, 10)}</span>
                      <button aria-label={`Revoke invite for ${i.email}`} className="text-emerald-100/35 hover:text-red-300"
                        onClick={() => act(() => API.delete(`/workspace/invites/${i.id}`), "Invite revoked")}><X size={16} /></button>
                    </li>
                  ))}
                </ul>
              </section>
            )}

          </div>

          <aside className="glass h-fit p-5">
            <h2 className="mb-3 text-sm font-semibold text-emerald-50">Roles</h2>
            <dl className="space-y-3">
              {Object.keys(ROLE_HELP).map(r => (
                <div key={r}>
                  <dt><span className={`${badgeCls} ${ROLE_STYLE[r]}`}>{ROLE_LABEL[r]}</span></dt>
                  <dd className="mt-1 text-xs leading-relaxed text-emerald-100/55">{ROLE_HELP[r]}</dd>
                </div>
              ))}
            </dl>
            <p className={`${labelCls} mt-5 !mb-0 normal-case tracking-normal`}>Permissions are enforced on the server, not just in this UI.</p>
          </aside>

        </div>
      )}

    </DashboardLayout>

  )

}
