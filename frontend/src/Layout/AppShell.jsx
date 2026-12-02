import { useEffect, useRef } from "react"
import { Outlet, useLocation } from "react-router-dom"
import { Search } from "lucide-react"
import { SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar"
import AppSidebar from "../components/AppSidebar"
import CommandPalette from "../components/CommandPalette"
import NotificationBell from "../components/NotificationBell"
import ThemeToggle from "../components/ThemeToggle"
import VerifyBanner from "../components/VerifyBanner"
import Avatar from "../components/Avatar"
import useUser from "../hooks/useUser"

// Lives ABOVE the pages (see App.jsx): the sidebar and header stay put when you change page, so only the
// content animates, and the active-link highlight can slide instead of the whole screen flashing.
export default function AppShell() {

  const [user] = useUser()
  const { pathname } = useLocation()
  const main = useRef(null)

  useEffect(() => { window.scrollTo(0, 0) }, [pathname])

  // Entrance animations (.rise) wait until the element is actually on screen, so cards further down the
  // page animate when you scroll to them instead of finishing out of sight. Late arrivals skip the stagger delay.
  useEffect(() => {
    const root = main.current
    if (!root || !("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return
    root.classList.add("reveal-scope")
    const seen = new WeakSet()
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue
        const el = e.target
        if (performance.now() - (el.__seen || 0) > 600) el.style.animationDelay = "0ms"
        el.classList.add("in-view")
        io.unobserve(el)
      }
    }, { threshold: 0.08, rootMargin: "0px 0px -6% 0px" })
    const watch = (el) => { if (!seen.has(el)) { seen.add(el); el.__seen = performance.now(); io.observe(el) } }
    const scan = (node) => {
      if (node.nodeType !== 1) return
      if (node.matches(".rise")) watch(node)
      node.querySelectorAll?.(".rise").forEach(watch)
    }
    scan(root)
    const mo = new MutationObserver((muts) => muts.forEach((m) => m.addedNodes.forEach(scan)))
    mo.observe(root, { childList: true, subtree: true })
    return () => { io.disconnect(); mo.disconnect(); root.classList.remove("reveal-scope") }
  }, [])

  return (

    <SidebarProvider>

      <div className="relative flex min-h-screen w-full">

        <AppSidebar />

        <div className="flex min-w-0 flex-1 flex-col">

          <header className="app-header sticky top-0 z-20 flex h-16 items-center gap-3 px-4 md:px-8">

            <SidebarTrigger className="rounded-lg p-2 text-emerald-100/70 transition hover:bg-white/5 hover:text-emerald-50" />

            <button
              onClick={() => window.dispatchEvent(new Event("open-palette"))}
              className="search-pill ml-1 hidden flex-1 items-center gap-2 rounded-xl px-3 py-2 text-left text-sm text-emerald-100/50 transition sm:flex sm:max-w-sm"
            >
              <Search size={15} /> Search or jump to...
              <kbd className="ml-auto rounded border border-white/10 px-1.5 text-[10px]">⌘K</kbd>
            </button>

            <div className="ml-auto flex items-center gap-2">
              <ThemeToggle />
              <NotificationBell />
              <span className="ml-1 hidden text-sm text-emerald-100/70 sm:block">{user?.name}</span>
              <Avatar name={user?.name || user?.email} size={34} />
            </div>

          </header>

          <VerifyBanner />

          <main ref={main} className="mx-auto w-full max-w-7xl flex-1 px-4 pb-20 pt-8 md:px-8">
            <Outlet />
          </main>

        </div>

      </div>

      <CommandPalette />

    </SidebarProvider>

  )

}
