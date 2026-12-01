import { useEffect, useState } from "react"
import { Sun, Moon, Monitor } from "lucide-react"
import { MODES, getMode, setMode, applyTheme } from "../lib/theme"

const META = {
  system: { icon: Monitor, label: "Theme: follows your device" },
  light: { icon: Sun, label: "Theme: light" },
  dark: { icon: Moon, label: "Theme: dark" },
}

export default function ThemeToggle() {
  const [mode, setLocal] = useState(getMode)

  // while on "system", follow the device when it switches (e.g. at sunset)
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: light)")
    const onChange = () => { if (getMode() === "system") applyTheme("system") }
    mq.addEventListener("change", onChange)
    return () => mq.removeEventListener("change", onChange)
  }, [])

  const next = MODES[(MODES.indexOf(mode) + 1) % MODES.length]
  const { icon: Icon, label } = META[mode]

  return (
    <button
      type="button"
      onClick={() => { setMode(next); setLocal(next) }}
      title={`${label}. Click for ${next}.`}
      aria-label={`${label}. Click to switch to ${next}.`}
      data-theme-mode={mode}
      className="flex h-9 w-9 items-center justify-center rounded-full text-emerald-100/70 transition hover:bg-white/5 hover:text-emerald-50"
    >
      <Icon size={17} />
    </button>
  )
}
