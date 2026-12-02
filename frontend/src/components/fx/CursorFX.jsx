import { useEffect } from "react"

// Soft emerald spotlight that follows the pointer (fine pointers, no reduced-motion only).
// The native cursor is left alone: a replacement cursor with a trailing ring felt laggy.
//  - page spotlight with spring lag, exposed as --mx/--my on <html>
//  - per-card spotlight (CSS vars --sx/--sy) on .glass, .panel, .kpi and .hero-card
// One rAF loop, no React state.
export default function CursorFX() {

  useEffect(() => {
    const fine = window.matchMedia("(pointer: fine)").matches
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    if (!fine || reduced) return

    const root = document.documentElement
    let x = window.innerWidth / 2, y = window.innerHeight / 2
    let gx = x, gy = y, raf = 0, moving = false

    const onMove = (e) => {
      x = e.clientX; y = e.clientY
      const card = e.target.closest?.(".glass, .panel, .kpi, .hero-card")
      if (card) {
        const r = card.getBoundingClientRect()
        card.style.setProperty("--sx", `${e.clientX - r.left}px`)
        card.style.setProperty("--sy", `${e.clientY - r.top}px`)
      }
      if (!moving) { moving = true; raf = requestAnimationFrame(tick) }
    }

    const tick = () => {
      gx += (x - gx) * 0.09; gy += (y - gy) * 0.09
      root.style.setProperty("--mx", `${gx.toFixed(1)}px`)
      root.style.setProperty("--my", `${gy.toFixed(1)}px`)
      if (Math.abs(x - gx) + Math.abs(y - gy) > 0.5) raf = requestAnimationFrame(tick)   // stop when it has caught up: no idle work
      else moving = false
    }

    window.addEventListener("pointermove", onMove, { passive: true })
    return () => { cancelAnimationFrame(raf); window.removeEventListener("pointermove", onMove) }
  }, [])

  return <div className="spotlight-glow" aria-hidden />
}
