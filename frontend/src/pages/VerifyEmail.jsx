import { useEffect, useRef, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { MailCheck, MailX } from "lucide-react"
import API from "../api/api"
import AuthLayout from "../components/AuthLayout"
import { errorMessage } from "../lib/ui"

export default function VerifyEmail() {

  const token = useSearchParams()[0].get("token") || ""
  const [state, setState] = useState(token ? "working" : "missing")   // working | done | failed | missing
  const [error, setError] = useState("")
  const ran = useRef(false)                                            // React strict mode would otherwise use the one-time link twice
  const signedIn = !!localStorage.getItem("token")

  useEffect(() => {
    if (!token || ran.current) return
    ran.current = true
    API.post("/auth/verify", { token })
      .then(() => setState("done"))
      .catch((err) => { setError(errorMessage(err, "Could not confirm your email.")); setState("failed") })
  }, [token])

  return (
    <AuthLayout>

      <h2 className="font-display text-3xl">Confirm your email</h2>

      {state === "working" && <p className="mt-4 text-[15px] text-[#4B5F55]" role="status">Checking your link...</p>}

      {state === "done" && (
        <div role="status" className="a-ok mt-6 flex items-start gap-3">
          <MailCheck size={20} className="mt-0.5 shrink-0" />
          <p>Your email is confirmed. Thank you!</p>
        </div>
      )}

      {(state === "failed" || state === "missing") && (
        <div role="alert" className="a-err mt-6 flex items-start gap-3">
          <MailX size={20} className="mt-0.5 shrink-0" />
          <p>{state === "missing" ? "This link is incomplete." : error} {signedIn ? "Open the dashboard and use Resend to get a new link." : "Sign in and use Resend to get a new link."}</p>
        </div>
      )}

      <p className="mt-7 text-sm">
        <a className="a-link" href={signedIn ? "/dashboard" : "/"}>{signedIn ? "Go to the dashboard" : "Go to sign in"}</a>
      </p>

    </AuthLayout>
  )
}
