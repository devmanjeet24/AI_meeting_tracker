import { useState } from "react"
import { QRCodeSVG } from "qrcode.react"
import { ShieldCheck, ShieldOff, Copy, Download, KeyRound } from "lucide-react"
import API from "../api/api"
import Field from "./fx/Field"
import { useToast } from "./fx/Toast"
import useUser from "../hooks/useUser"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { btnPrimary, btnSecondary, btnDanger, errorBox, errorMessage } from "../lib/ui"

// Authenticator-app login (TOTP). Steps for turning it on: password -> scan QR + enter a code -> save recovery codes.
export default function TwoFactorCard() {

  const toast = useToast()
  const [user, setUser] = useUser()
  const [dialog, setDialog] = useState(null)       // "password" | "scan" | "codes" | "disable" | "regen"
  const [password, setPassword] = useState("")
  const [code, setCode] = useState("")
  const [setup, setSetup] = useState(null)         // { secret, otpauth_uri }
  const [codes, setCodes] = useState([])
  const [saved, setSaved] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  const on = !!user?.totp_enabled
  const close = () => { setDialog(null); setPassword(""); setCode(""); setSetup(null); setCodes([]); setSaved(false); setError("") }
  const open = (name) => { setPassword(""); setCode(""); setError(""); setDialog(name) }

  const call = async (fn) => {
    setBusy(true); setError("")
    try { await fn() } catch (err) { setError(errorMessage(err, "That did not work. Please try again.")) }
    setBusy(false)
  }

  const startSetup = (e) => { e.preventDefault(); call(async () => {
    const res = await API.post("/auth/2fa/setup", { password })
    setSetup(res.data); setPassword(""); setDialog("scan")
  }) }

  const enable = (e) => { e.preventDefault(); call(async () => {
    const res = await API.post("/auth/2fa/enable", { code })
    localStorage.setItem("token", res.data.token)            // other devices were signed out; this one continues
    setCodes(res.data.recovery_codes); setUser({ ...user, totp_enabled: true, recovery_codes_left: res.data.recovery_codes.length })
    setCode(""); setDialog("codes")
  }) }

  const disable = (e) => { e.preventDefault(); call(async () => {
    const res = await API.post("/auth/2fa/disable", { password, code })
    localStorage.setItem("token", res.data.token)
    setUser({ ...user, totp_enabled: false, recovery_codes_left: 0 })
    toast("Two-step verification is off"); close()
  }) }

  const regenerate = (e) => { e.preventDefault(); call(async () => {
    const res = await API.post("/auth/2fa/recovery-codes", { password, code })
    setCodes(res.data.recovery_codes); setUser({ ...user, recovery_codes_left: res.data.recovery_codes.length })
    setPassword(""); setCode(""); setDialog("codes")
  }) }

  const copyCodes = async () => {
    try { await navigator.clipboard.writeText(codes.join("\n")); toast("Codes copied") } catch { toast("Copy failed", "error") }
  }
  const downloadCodes = () => {
    const url = URL.createObjectURL(new Blob([`AI Meeting Tracker recovery codes for ${user?.email}\nEach code works once.\n\n${codes.join("\n")}\n`], { type: "text/plain" }))
    const a = document.createElement("a"); a.href = url; a.download = "recovery-codes.txt"; a.click(); URL.revokeObjectURL(url)
  }

  const passwordCodeForm = (onSubmit, label, danger) => (
    <form onSubmit={onSubmit} className="space-y-4">
      <Field type="password" autoComplete="current-password" placeholder="Your password" value={password} onChange={(e) => setPassword(e.target.value)} required aria-label="Password" />
      <Field autoComplete="one-time-code" placeholder="6-digit code or a recovery code" value={code} onChange={(e) => setCode(e.target.value)} required aria-label="Code" />
      {error && <p role="alert" className={errorBox}>{error}</p>}
      <DialogFooter>
        <button type="button" onClick={close} className={btnSecondary}>Cancel</button>
        <button className={danger ? btnDanger : btnPrimary} disabled={busy || !password || !code}>{busy ? "Checking..." : label}</button>
      </DialogFooter>
    </form>
  )

  return (
    <div className="glass rise space-y-4 p-6 md:col-span-2" style={{ "--i": 3 }}>

      <div className="flex flex-wrap items-center gap-3">
        {on ? <ShieldCheck size={22} className="text-emerald-300" /> : <ShieldOff size={22} className="text-emerald-100/40" />}
        <h2 className="font-display text-xl text-emerald-50">Two-step verification</h2>
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${on ? "bg-emerald-400/10 text-emerald-300 ring-emerald-300/25" : "bg-white/5 text-slate-300 ring-white/15"}`}>{on ? "On" : "Off"}</span>
      </div>

      <p className="text-sm text-emerald-100/55">
        {on ? `When you sign in with your password you also enter a 6-digit code from your authenticator app. ${user.recovery_codes_left} recovery code${user.recovery_codes_left === 1 ? "" : "s"} left.`
            : "Add a second step to sign-in: a 6-digit code from an authenticator app (Google Authenticator, Authy, Microsoft Authenticator). Even if someone learns your password they cannot get in."}
      </p>

      <div className="flex flex-wrap gap-3">
        {on ? (
          <>
            <button onClick={() => open("regen")} className={btnSecondary}><KeyRound size={15} /> New recovery codes</button>
            <button onClick={() => open("disable")} className={`${btnSecondary} hover:!border-red-400/30 hover:!bg-red-500/10 hover:text-red-300`}><ShieldOff size={15} /> Turn off</button>
          </>
        ) : <button onClick={() => open("password")} className={btnPrimary}><ShieldCheck size={15} /> Turn on</button>}
      </div>

      <Dialog open={dialog !== null} onOpenChange={(o) => { if (!o && dialog !== "codes") close() }}>
        <DialogContent>

          {dialog === "password" && (
            <form onSubmit={startSetup} className="space-y-4">
              <DialogHeader><DialogTitle>Turn on two-step verification</DialogTitle>
                <DialogDescription>Confirm it is you. Turning this on signs you out of your other devices.</DialogDescription></DialogHeader>
              <Field type="password" autoComplete="current-password" placeholder="Your password" value={password} onChange={(e) => setPassword(e.target.value)} required aria-label="Password" />
              {error && <p role="alert" className={errorBox}>{error}</p>}
              <DialogFooter>
                <button type="button" onClick={close} className={btnSecondary}>Cancel</button>
                <button className={btnPrimary} disabled={busy || !password}>{busy ? "Checking..." : "Continue"}</button>
              </DialogFooter>
            </form>
          )}

          {dialog === "scan" && setup && (
            <form onSubmit={enable} className="space-y-4">
              <DialogHeader><DialogTitle>Scan this with your authenticator app</DialogTitle>
                <DialogDescription>Open the app, add an account, scan the picture, then type the 6-digit code it shows.</DialogDescription></DialogHeader>
              <div className="flex justify-center rounded-xl bg-white p-3"><QRCodeSVG value={setup.otpauth_uri} size={176} aria-label="QR code" /></div>
              <p className="text-center text-xs text-emerald-100/50">Cannot scan? Enter this key by hand:<br /><code className="select-all break-all text-emerald-200" aria-label="Setup key">{setup.secret.match(/.{1,4}/g).join(" ")}</code></p>
              <Field autoComplete="one-time-code" inputMode="numeric" maxLength={7} placeholder="123456" value={code} onChange={(e) => setCode(e.target.value)} required aria-label="Code" />
              {error && <p role="alert" className={errorBox}>{error}</p>}
              <DialogFooter>
                <button type="button" onClick={close} className={btnSecondary}>Cancel</button>
                <button className={btnPrimary} disabled={busy || code.replace(/\D/g, "").length !== 6}>{busy ? "Checking..." : "Turn on"}</button>
              </DialogFooter>
            </form>
          )}

          {dialog === "codes" && (
            <div className="space-y-4">
              <DialogHeader><DialogTitle>Save your recovery codes</DialogTitle>
                <DialogDescription>If you lose your phone, each of these codes lets you sign in once. They are shown only now. Keep them somewhere safe, not on the same phone.</DialogDescription></DialogHeader>
              <ul className="grid grid-cols-2 gap-2 rounded-xl bg-black/30 p-4 font-mono text-sm text-emerald-100" aria-label="Recovery codes">
                {codes.map(c => <li key={c}>{c}</li>)}
              </ul>
              <div className="flex gap-2">
                <button type="button" onClick={copyCodes} className={btnSecondary}><Copy size={14} /> Copy</button>
                <button type="button" onClick={downloadCodes} className={btnSecondary}><Download size={14} /> Download</button>
              </div>
              <label className="flex cursor-pointer items-center gap-2 text-sm text-emerald-100/75">
                <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} className="h-4 w-4 accent-emerald-400" /> I have saved these codes
              </label>
              <DialogFooter><button onClick={close} disabled={!saved} className={btnPrimary}>Done</button></DialogFooter>
            </div>
          )}

          {dialog === "disable" && (<>
            <DialogHeader><DialogTitle>Turn off two-step verification?</DialogTitle>
              <DialogDescription>Enter your password and a current code (or a recovery code). You will be signed out of your other devices.</DialogDescription></DialogHeader>
            {passwordCodeForm(disable, "Turn off", true)}
          </>)}

          {dialog === "regen" && (<>
            <DialogHeader><DialogTitle>Get new recovery codes</DialogTitle>
              <DialogDescription>Your old codes stop working. Enter your password and a current code.</DialogDescription></DialogHeader>
            {passwordCodeForm(regenerate, "Get new codes", false)}
          </>)}

        </DialogContent>
      </Dialog>

    </div>
  )
}
