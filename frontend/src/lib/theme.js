// Theme: "system" (follow the device, default), "light" or "dark". Saved in localStorage.
const KEY = "theme"
export const MODES = ["system", "light", "dark"]

export function getMode() {
  try {
    const v = localStorage.getItem(KEY)
    return MODES.includes(v) ? v : "system"
  } catch { return "system" }
}

export function isLight(mode = getMode()) {
  if (mode === "light") return true
  if (mode === "dark") return false
  return window.matchMedia("(prefers-color-scheme: light)").matches
}

export function applyTheme(mode = getMode()) {
  document.documentElement.classList.toggle("light", isLight(mode))
}

export function setMode(mode) {
  try { localStorage.setItem(KEY, mode) } catch { /* private mode: still applies for this visit */ }
  applyTheme(mode)
  window.dispatchEvent(new Event("theme-change"))
}
