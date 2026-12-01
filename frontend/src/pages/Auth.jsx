import { useForm } from "react-hook-form"
import { useNavigate, useLocation } from "react-router-dom"
import { useState, useRef, useEffect } from "react"
import { ArrowRight, Eye, EyeOff } from "lucide-react"
import API from "../api/api"
import AuthLayout from "../components/AuthLayout"
import Field from "../components/fx/Field"
import Magnetic from "../components/fx/Magnetic"
import TwoFactorStep from "../components/TwoFactorStep"
import GoogleButton from "../components/GoogleButton"
import CinematicTransition from "../components/fx/CinematicTransition"
import { errorMessage } from "../lib/ui"

// ONE page, two modes. A single form instance means the email/password
// you typed survive switching between Sign in and Create account.
export default function Auth() {

  const navigate = useNavigate()
  const location = useLocation()
  const btnRef = useRef(null)

  const [mode, setMode] = useState(location.pathname === "/register" ? "register" : "login")
  const inviteToken = new URLSearchParams(location.search).get("invite")
  const [invite, setInvite] = useState(null)
  const [inviteError, setInviteError] = useState("")
  const { register, handleSubmit, getValues, setValue } = useForm({ defaultValues: { name: "", email: "", password: "" } })

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [show, setShow] = useState(false)
  const [origin, setOrigin] = useState(null)
  const [challenge, setChallenge] = useState(null)      // set when the password was right but a 2FA code is still needed

  const isLogin = mode === "login"

  // Opened from an invite link: show who invited you and lock the email to the invited address.
  useEffect(() => {
    if (!inviteToken) return
    API.get(`/auth/invite/${inviteToken}`)
      .then((r) => { setInvite(r.data); setMode("register"); setValue("email", r.data.email) })
      .catch(() => setInviteError("This invite link is invalid or has expired. Ask for a new one."))
  }, [inviteToken, setValue])

  const switchMode = (next) => {
    if (next === mode || loading) return
    setMode(next); setError(""); setNotice("")
    navigate((next === "login" ? "/" : "/register") + location.search, { replace: true })
  }

  // Shared by the password-only sign-in and the 2FA second step.
  const finishLogin = async (token, { skipInvite = false } = {}) => {
    localStorage.setItem("token", token)

    if (!skipInvite && inviteToken && invite) {
      // existing account opened an invite link: join the team before entering the app
      try { await API.post("/workspace/invites/accept", { token: inviteToken }) }
      catch (e) {
        localStorage.removeItem("token")
        setError(errorMessage(e, "Could not join the team with this invite."))
        setChallenge(null)
        setLoading(false)
        return
      }
    }

    const r = btnRef.current?.getBoundingClientRect()
    setOrigin(r ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : { x: window.innerWidth / 2, y: window.innerHeight / 2 })
    // keep the button busy during the transition
  }

  const onGoogle = async (credential) => {
    setError(""); setNotice(""); setLoading(true)
    try {
      const res = await API.post("/auth/google", { credential, invite_token: invite ? inviteToken : undefined })
      if (res.data.requires_2fa) { setChallenge(res.data.challenge); setLoading(false); return }   // the account has app 2FA on
      // a brand-new account with an invite already joined the team on the server
      await finishLogin(res.data.token, { skipInvite: res.data.new_account })
      return
    } catch (err) {
      setError(errorMessage(err, "Google sign-in did not work. Please try again."))
    }
    setLoading(false)
  }

  const onSubmitCode = async (code) => {
    setError(""); setLoading(true)
    try {
      const res = await API.post("/auth/login/2fa", { challenge, code })
      await finishLogin(res.data.token)
      return
    } catch (err) {
      const msg = errorMessage(err, "Could not verify the code. Please try again.")
      if (err.response?.status === 401 && /sign in again|expired/i.test(msg)) setChallenge(null)   // the attempt is over: start again
      setError(msg)
    }
    setLoading(false)
  }

  const onSubmit = async (data) => {

    setError(""); setNotice("")
    setLoading(true)

    try {

      if (isLogin) {

        const res = await API.post("/auth/login", { email: data.email, password: data.password })

        if (res.data.requires_2fa) {          // password was right; ask for the second step
          setChallenge(res.data.challenge)
          setLoading(false)
          return
        }

        await finishLogin(res.data.token)
        return

      }

      const reg = await API.post("/auth/register", { name: data.name, email: data.email, password: data.password, invite_token: invite ? inviteToken : undefined })
      setMode("login")
      navigate("/", { replace: true })
      setNotice(invite ? `Account created. Sign in to join ${invite.workspace_name}.`
        : reg.data.verification_sent ? "Account created. We sent a confirmation link to your email. Sign in to continue."
        : "Account created. Sign in to continue.")

    } catch (err) {

      const base = import.meta.env.VITE_API_BASE_URL
      setError(errorMessage(err,
        err.code === "ECONNABORTED"
          ? "The server took too long to respond. Please try again."
          : `Cannot reach the server at ${base}. Make sure the backend is running on that address.`))

    }

    setLoading(false)

  }

  if (challenge) {
    return (
      <>
        <AuthLayout>
          <TwoFactorStep onSubmit={onSubmitCode} loading={loading} error={error} onBack={() => { setChallenge(null); setError("") }} />
        </AuthLayout>
        {origin && <CinematicTransition origin={origin} onDone={() => navigate("/dashboard")} />}
      </>
    )
  }

  return (

    <>

      <AuthLayout>

        <div className="a-tabs mb-7" role="tablist" aria-label="Authentication mode">
          <button type="button" role="tab" aria-selected={isLogin} onClick={() => switchMode("login")}>Sign in</button>
          <button type="button" role="tab" aria-selected={!isLogin} onClick={() => switchMode("register")}>Create account</button>
        </div>

        <h2 className="font-display text-3xl">{isLogin ? "Welcome back" : "Create your account"}</h2>
        <p className="mb-7 mt-1.5 text-[15px] text-[#4B5F55]">
          {isLogin ? "Sign in to pick up where you left off." : "Start turning meeting notes into action items."}
        </p>

        <form onSubmit={handleSubmit(onSubmit)} noValidate={false} className="space-y-5">

          {invite && <p role="status" className="a-ok">You are invited to join <b>{invite.workspace_name}</b> as {invite.role}. {isLogin ? "Sign in with the invited email to join." : "Create your account to join."}</p>}
          {inviteError && <p role="alert" className="a-err">{inviteError}</p>}
          {notice && <p role="status" className="a-ok">{notice}</p>}

          {!isLogin && (
            <div>
              <label htmlFor="name" className="a-label">Full name</label>
              <Field id="name" required autoComplete="name" placeholder="Jane Doe" {...register("name")} />
            </div>
          )}

          <div>
            <label htmlFor="email" className="a-label">Email</label>
            <Field id="email" type="email" required autoComplete="email" placeholder="you@company.com" readOnly={!!invite} {...register("email")} />
          </div>

          <div>
            <label htmlFor="password" className="a-label">Password</label>
            <div className="relative">
              <Field
                id="password" type={show ? "text" : "password"} required minLength={isLogin ? undefined : 6}
                autoComplete={isLogin ? "current-password" : "new-password"}
                placeholder={isLogin ? "Enter your password" : "At least 6 characters"}
                {...register("password")}
              />
              <button type="button" onClick={() => setShow(s => !s)} aria-label={show ? "Hide password" : "Show password"}
                className="absolute right-3 top-1/2 z-10 -translate-y-1/2 rounded p-1 text-[#4B5F55] hover:text-[#0B1F17]">
                {show ? <EyeOff size={17} /> : <Eye size={17} />}
              </button>
            </div>
          </div>

          {isLogin && (
            <p className="-mt-2 text-right text-sm">
              <button type="button" className="a-link" onClick={() => navigate("/forgot")}>Forgot password?</button>
            </p>
          )}

          {error && <p role="alert" className="a-err">{error}</p>}

          <Magnetic strength={0.2}>
            <button ref={btnRef} type="submit" disabled={loading} className="a-btn" data-cursor-label={isLogin ? "Sign in" : "Create"}>
              {loading
                ? <><span className="a-spin" />{isLogin ? "Signing in..." : "Creating account..."}</>
                : <>{isLogin ? "Sign in" : "Create account"} <ArrowRight size={17} /></>}
            </button>
          </Magnetic>

        </form>

        <GoogleButton onCredential={onGoogle} text={isLogin ? "signin_with" : "signup_with"} />

        <p className="mt-7 text-center text-sm text-[#4B5F55]">
          {isLogin ? "New here? " : "Already have an account? "}
          <button type="button" className="a-link" onClick={() => switchMode(isLogin ? "register" : "login")}>
            {isLogin ? "Create an account" : "Sign in"}
          </button>
        </p>

      </AuthLayout>

      {origin && <CinematicTransition origin={origin} onDone={() => navigate("/dashboard")} />}

    </>

  )

}
