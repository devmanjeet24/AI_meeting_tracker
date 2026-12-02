import { useState } from "react"
import { LogOut, Save, KeyRound, Download, Trash2 } from "lucide-react"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import API from "../api/api"
import DashboardLayout from "../Layout/DashboardLayout"
import Field from "../components/fx/Field"
import { useToast } from "../components/fx/Toast"
import useUser from "../hooks/useUser"
import { btnPrimary, btnSecondary, btnDanger, labelCls, errorBox, errorMessage } from "../lib/ui"
import { ROLE_LABEL, isManagerUp } from "../lib/roles"
import TwoFactorCard from "../components/TwoFactorCard"
import GoogleCalendarCard from "../components/GoogleCalendarCard"

export default function Profile() {

  const toast = useToast()
  const [user, setUser] = useUser()
  const [draft, setDraft] = useState(null)
  const [pw, setPw] = useState({ current_password: "", new_password: "" })
  const [pwError, setPwError] = useState("")
  const [showDelete, setShowDelete] = useState(false)
  const [delPw, setDelPw] = useState("")
  const [delError, setDelError] = useState("")

  const name = draft ?? user?.name ?? ""
  const setName = setDraft

  const saveName = async (e) => {
    e.preventDefault()
    try {
      await API.patch("/auth/me", { name })
      setUser({ ...user, name: name.trim() })
      toast("Profile updated")
    } catch (err) { toast(errorMessage(err, "Could not update profile."), "error") }
  }

  const toggleEmails = async (e) => {
    const value = e.target.checked
    const before = user
    setUser({ ...user, email_notifications: value })   // optimistic: flips instantly, reverts on failure
    try {
      await API.patch("/auth/me", { email_notifications: value })
      toast(value ? "Email notifications on" : "Email notifications off")
    } catch (err) {
      setUser(before)
      toast(errorMessage(err, "Could not save."), "error")
    }
  }

  const toggleDigest = async (e) => {
    const value = e.target.checked
    const before = user
    setUser({ ...user, email_digest: value })
    try {
      await API.patch("/auth/me", { email_digest: value })
      toast(value ? "Weekly summary on" : "Weekly summary off")
    } catch (err) {
      setUser(before)
      toast(errorMessage(err, "Could not save."), "error")
    }
  }

  const changePassword = async (e) => {
    e.preventDefault()
    setPwError("")
    try {
      const res = await API.post("/auth/password", pw)
      if (res.data.token) localStorage.setItem("token", res.data.token)   // other devices are signed out; this one continues
      setPw({ current_password: "", new_password: "" })
      if (user && user.has_password === false) setUser({ ...user, has_password: true })
      toast(hasPassword ? "Password changed" : "Password created")
    } catch (err) { setPwError(errorMessage(err, "Could not change password.")) }
  }

  const hasPassword = user?.has_password !== false      // a Google-only account starts without one

  const exportData = async () => {
    try {
      const res = await API.get("/auth/export", { responseType: "blob" })
      const url = URL.createObjectURL(res.data)
      const a = document.createElement("a")
      a.href = url; a.download = "my-data.json"; a.click()
      URL.revokeObjectURL(url)
    } catch (err) { toast(errorMessage(err, "Export failed."), "error") }
  }

  const deleteAccount = async (e) => {
    e.preventDefault(); setDelError("")
    try {
      await API.delete("/auth/me", { data: { password: delPw } })
      localStorage.removeItem("token")
      window.location.href = "/"
    } catch (err) { setDelError(errorMessage(err, "Could not delete the account.")) }
  }

  const logout = () => { localStorage.removeItem("token"); window.location.href = "/" }

  return (

    <DashboardLayout title="Profile" subtitle="Manage your account details and security.">

      <div className="grid max-w-4xl gap-5 md:grid-cols-2">

        <form onSubmit={saveName} className="glass rise space-y-5 p-6" style={{ "--i": 0 }}>
          <h2 className="font-display text-xl text-emerald-50">Account</h2>
          <div>
            <label className={labelCls}>Email</label>
            <input value={user?.email || ""} disabled className="field-input opacity-60" />
          </div>
          {user?.role && (
            <div>
              <label className={labelCls}>Workspace and role</label>
              <input value={`${user.workspace?.name || ""} · ${ROLE_LABEL[user.role] || user.role}`} disabled className="field-input opacity-60" />
            </div>
          )}
          <div>
            <label htmlFor="pname" className={labelCls}>Full name</label>
            <Field id="pname" value={name} onChange={(e) => setName(e.target.value)} required />
          </div>
          <label className="flex cursor-pointer items-center gap-3 text-sm text-emerald-100/75">
            <input type="checkbox" checked={user?.email_notifications !== false} onChange={toggleEmails} className="h-4 w-4 accent-emerald-400" />
            Email me about assignments and reminders
          </label>
          <label className="flex cursor-pointer items-center gap-3 text-sm text-emerald-100/75">
            <input type="checkbox" checked={user?.email_digest !== false} onChange={toggleDigest} className="h-4 w-4 accent-emerald-400" />
            Send me a weekly summary (Mondays)
          </label>
          <button className={btnPrimary}><Save size={15} /> Save</button>
        </form>

        <form onSubmit={changePassword} className="glass rise space-y-5 p-6" style={{ "--i": 1 }}>
          <h2 className="font-display text-xl text-emerald-50">{hasPassword ? "Change password" : "Create a password"}</h2>
          {!hasPassword && <p className="text-sm text-emerald-100/55">You sign in with Google, so this account has no password yet. Create one if you also want to sign in with your email, turn on two-step verification, or delete the account.</p>}
          {hasPassword && (
            <div>
              <label htmlFor="cur" className={labelCls}>Current password</label>
              <Field id="cur" type="password" autoComplete="current-password" required value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
            </div>
          )}
          <div>
            <label htmlFor="new" className={labelCls}>New password</label>
            <Field id="new" type="password" autoComplete="new-password" minLength={6} required value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
          </div>
          {pwError && <p role="alert" className={errorBox}>{pwError}</p>}
          <button className={btnPrimary}><KeyRound size={15} /> {hasPassword ? "Update password" : "Create password"}</button>
        </form>

        <div className="glass rise flex items-center justify-between p-6 md:col-span-2" style={{ "--i": 2 }}>
          <div>
            <h2 className="font-display text-xl text-emerald-50">Sign out</h2>
            <p className="text-sm text-emerald-100/50">End your session on this device.</p>
          </div>
          <button onClick={logout} className={btnSecondary}><LogOut size={15} /> Sign out</button>
        </div>

        <TwoFactorCard />

        {isManagerUp(user?.role) && <GoogleCalendarCard />}

        <div className="glass rise space-y-4 p-6 md:col-span-2" style={{ "--i": 4 }}>
          <h2 className="font-display text-xl text-emerald-50">Your data</h2>
          <p className="text-sm text-emerald-100/50">Download a copy of your profile, your tasks, comments and notifications, or delete your account for good.</p>
          <div className="flex flex-wrap gap-3">
            <button onClick={exportData} className={btnSecondary}><Download size={15} /> Download my data</button>
            <button onClick={() => { setDelPw(""); setDelError(""); setShowDelete(true) }} className={`${btnSecondary} hover:!border-red-400/30 hover:!bg-red-500/10 hover:text-red-300`}><Trash2 size={15} /> Delete my account</button>
          </div>
        </div>

      </div>

      <Dialog open={showDelete} onOpenChange={setShowDelete}>
        <DialogContent>
          <form onSubmit={deleteAccount} className="space-y-4">
            <DialogHeader>
              <DialogTitle>Delete your account?</DialogTitle>
              <DialogDescription>This cannot be undone. Your comments and notifications are removed and tasks assigned to you become unassigned. If you are the only person in your workspace, the whole workspace is deleted. Owners with teammates must transfer ownership first.</DialogDescription>
            </DialogHeader>
            <Field type="password" autoComplete="current-password" placeholder="Enter your password to confirm" value={delPw} onChange={(e) => setDelPw(e.target.value)} required aria-label="Password" />
            {delError && <p role="alert" className={errorBox}>{delError}</p>}
            <DialogFooter>
              <button type="button" onClick={() => setShowDelete(false)} className={btnSecondary}>Keep my account</button>
              <button className={btnDanger} disabled={!delPw}>Delete forever</button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

    </DashboardLayout>

  )

}
