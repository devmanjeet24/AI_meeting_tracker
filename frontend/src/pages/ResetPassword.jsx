import { useState } from "react"
import { Link, useSearchParams, useNavigate } from "react-router-dom"
import { ArrowRight, Eye, EyeOff } from "lucide-react"
import API from "../api/api"
import AuthLayout from "../components/AuthLayout"
import Field from "../components/fx/Field"
import { errorMessage } from "../lib/ui"

export default function ResetPassword() {

  const navigate = useNavigate()
  const token = useSearchParams()[0].get("token") || ""
  const [pw, setPw] = useState("")
  const [show, setShow] = useState(false)
  const [loading, setLoading] = useState(false)
  const [done, setDone] = useState(false)
  const [error, setError] = useState("")

  const submit = async (e) => {
    e.preventDefault(); setError("")
    if (pw.length < 6) return setError("Password must be at least 6 characters.")
    setLoading(true)
    try {
      await API.post("/auth/reset", { token, new_password: pw })
      localStorage.removeItem("token")      // every old session was ended by the server anyway
      setDone(true)
      setTimeout(() => navigate("/"), 2500)
    } catch (err) {
      setError(errorMessage(err, "Could not reset the password."))
    } finally { setLoading(false) }
  }

  return (
    <AuthLayout>

      <h2 className="font-display text-3xl">Choose a new password</h2>
      <p className="mb-7 mt-1.5 text-[15px] text-[#4B5F55]">Use at least 6 characters. You will be signed out everywhere else.</p>

      {!token ? (
        <p role="alert" className="a-err">This reset link is incomplete. Request a new one from the sign-in page.</p>
      ) : done ? (
        <p role="status" className="a-ok">Password updated. Taking you to sign in...</p>
      ) : (
        <form onSubmit={submit} className="space-y-5">
          <div>
            <label htmlFor="password" className="a-label">New password</label>
            <div className="relative">
              <Field id="password" type={show ? "text" : "password"} required minLength={6} autoComplete="new-password"
                placeholder="At least 6 characters" value={pw} onChange={(e) => setPw(e.target.value)} />
              <button type="button" onClick={() => setShow(s => !s)} aria-label={show ? "Hide password" : "Show password"}
                className="absolute right-3 top-1/2 z-10 -translate-y-1/2 rounded p-1 text-[#4B5F55] hover:text-[#0B1F17]">
                {show ? <EyeOff size={17} /> : <Eye size={17} />}
              </button>
            </div>
          </div>
          {error && <p role="alert" className="a-err">{error}</p>}
          <button type="submit" disabled={loading} className="a-btn">
            {loading ? <><span className="a-spin" />Saving...</> : <>Update password <ArrowRight size={17} /></>}
          </button>
        </form>
      )}

      <p className="mt-7 text-center text-sm text-[#4B5F55]"><Link to="/forgot" className="a-link">Need a new link?</Link> · <Link to="/" className="a-link">Sign in</Link></p>

    </AuthLayout>
  )
}
