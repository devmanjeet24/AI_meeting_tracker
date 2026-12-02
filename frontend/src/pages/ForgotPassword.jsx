import { useState } from "react"
import { Link } from "react-router-dom"
import { ArrowRight, MailCheck } from "lucide-react"
import API from "../api/api"
import AuthLayout from "../components/AuthLayout"
import Field from "../components/fx/Field"
import { errorMessage } from "../lib/ui"

export default function ForgotPassword() {

  const [email, setEmail] = useState("")
  const [loading, setLoading] = useState(false)
  const [done, setDone] = useState(false)
  const [error, setError] = useState("")

  const submit = async (e) => {
    e.preventDefault(); setError(""); setLoading(true)
    try {
      await API.post("/auth/forgot", { email: email.trim() })
      setDone(true)
    } catch (err) {
      setError(errorMessage(err, "Could not send the request. Please try again."))
    } finally { setLoading(false) }
  }

  return (
    <AuthLayout>

      <h2 className="font-display text-3xl">Forgot your password?</h2>
      <p className="mb-7 mt-1.5 text-[15px] text-[#4B5F55]">Enter your email and we will send you a link to choose a new one.</p>

      {done ? (
        <div role="status" className="a-ok flex items-start gap-3">
          <MailCheck size={20} className="mt-0.5 shrink-0" />
          <p>If that email has an account, a reset link is on its way. It works once and expires in an hour. Check your spam folder too.</p>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-5">
          <div>
            <label htmlFor="email" className="a-label">Email</label>
            <Field id="email" type="email" required autoComplete="email" placeholder="you@company.com" value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          {error && <p role="alert" className="a-err">{error}</p>}
          <button type="submit" disabled={loading} className="a-btn">
            {loading ? <><span className="a-spin" />Sending...</> : <>Send reset link <ArrowRight size={17} /></>}
          </button>
        </form>
      )}

      <p className="mt-7 text-center text-sm text-[#4B5F55]"><Link to="/" className="a-link">Back to sign in</Link></p>

    </AuthLayout>
  )
}
