import { useState } from "react"
import { MailWarning } from "lucide-react"
import API from "../api/api"
import { useToast } from "./fx/Toast"
import useUser from "../hooks/useUser"
import { errorMessage } from "../lib/ui"

// Shown to people who have not confirmed their email yet. They can still use the app; the app just does not email them.
export default function VerifyBanner() {

  const toast = useToast()
  const [user] = useUser()
  const [busy, setBusy] = useState(false)

  if (!user || user.email_verified !== false) return null

  const resend = async () => {
    setBusy(true)
    try {
      const res = await API.post("/auth/verify/resend")
      toast(res.data.message)
    } catch (err) { toast(errorMessage(err, "Could not send the link."), "error") }
    finally { setBusy(false) }
  }

  return (
    <div role="status" className="border-b border-amber-300/20 bg-amber-400/10 px-4 py-2.5 text-sm text-amber-100 md:px-8">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 gap-y-1">
        <MailWarning size={16} className="shrink-0 text-amber-300" />
        <span>Please confirm <b className="font-medium">{user.email}</b>. Until then we will not send you email, and you cannot invite people.</span>
        <button onClick={resend} disabled={busy} className="ml-auto font-medium text-amber-200 underline underline-offset-2 hover:text-white disabled:opacity-60">
          {busy ? "Sending..." : "Resend link"}
        </button>
      </div>
    </div>
  )
}
