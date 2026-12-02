import { useEffect, useRef, useState } from "react"

// "Sign in with Google" (Google Identity Services). Renders nothing unless VITE_GOOGLE_CLIENT_ID is set,
// so the app works exactly as before without Google.
const CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID

let scriptPromise = null
function loadGoogleScript() {
  if (window.google?.accounts?.id) return Promise.resolve()
  scriptPromise ||= new Promise((resolve, reject) => {
    const s = document.createElement("script")
    s.src = "https://accounts.google.com/gsi/client"
    s.async = true; s.defer = true
    s.onload = resolve
    s.onerror = () => { scriptPromise = null; reject(new Error("Google script blocked")) }
    document.head.appendChild(s)
  })
  return scriptPromise
}

export default function GoogleButton({ onCredential, text = "continue_with" }) {

  const box = useRef(null)
  const latest = useRef(onCredential)
  const [failed, setFailed] = useState(false)
  latest.current = onCredential           // the Google callback is registered once, so always call the newest handler

  useEffect(() => {
    if (!CLIENT_ID) return
    let cancelled = false
    loadGoogleScript().then(() => {
      if (cancelled || !box.current) return
      window.google.accounts.id.initialize({ client_id: CLIENT_ID, callback: (r) => latest.current(r.credential), cancel_on_tap_outside: true })
      window.google.accounts.id.renderButton(box.current, { type: "standard", theme: "outline", size: "large", shape: "pill", text, width: 320 })
    }).catch(() => setFailed(true))
    return () => { cancelled = true }
  }, [text])

  if (!CLIENT_ID) return null

  return (
    <div className="mt-6">
      <div className="mb-4 flex items-center gap-3 text-xs text-[#4B5F55]"><span className="h-px flex-1 bg-current opacity-20" />or<span className="h-px flex-1 bg-current opacity-20" /></div>
      {failed
        ? <p className="text-center text-sm text-[#4B5F55]">Google sign-in is not available right now. You can still use your email and password.</p>
        : <div ref={box} className="flex min-h-[44px] justify-center" aria-label="Sign in with Google" />}
    </div>
  )
}
