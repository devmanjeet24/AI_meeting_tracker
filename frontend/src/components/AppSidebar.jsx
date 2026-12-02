import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { NavLink, useLocation, useNavigate } from "react-router-dom"
import { Sidebar, SidebarContent, SidebarFooter, useSidebar } from "@/components/ui/sidebar"
import { LayoutDashboard, FilePlus2, ListTodo, History, LogOut, UserCircle, Users, ListChecks, ScrollText, CalendarDays, Sparkles, BarChart3 } from "lucide-react"
import Logo from "./Logo"
import useUser from "../hooks/useUser"
import { isManagerUp, ROLE_LABEL, ROLE_STYLE } from "../lib/roles"
import { badgeCls } from "../lib/ui"

const links = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/calendar", label: "Calendar", icon: CalendarDays },
  { to: "/upload", label: "New Meeting", icon: FilePlus2, managerOnly: true },
  { to: "/meetings", label: "Meeting History", icon: History },
  { to: "/my-tasks", label: "My Tasks", icon: ListChecks },
  { to: "/actions", label: "Action Items", icon: ListTodo },
  { to: "/ask", label: "Ask AI", icon: Sparkles },
  { to: "/insights", label: "Insights", icon: BarChart3, managerOnly: true },
  { to: "/team", label: "Team", icon: Users },
  { to: "/activity", label: "Activity", icon: ScrollText, managerOnly: true },
  { to: "/profile", label: "Profile", icon: UserCircle },
]

export default function AppSidebar() {

  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [user] = useUser()
  const { setOpenMobile } = useSidebar()
  const navRef = useRef(null)
  const [ind, setInd] = useState(null)   // the highlight that slides to the active link
  const visibleLinks = links.filter(l => !l.managerOnly || !user || isManagerUp(user.role))

  const isActive = (to) => pathname === to || pathname.startsWith(to + "/")
  const measure = () => {
    const el = navRef.current?.querySelector("[data-active='true']")
    setInd(el ? { top: el.offsetTop, height: el.offsetHeight } : null)
  }
  // measuring the DOM after layout is exactly what an effect is for
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useLayoutEffect(() => { measure() }, [pathname, visibleLinks.length])

  // the shell now stays mounted between pages, so the phone drawer must close itself after you pick a page
  useEffect(() => { setOpenMobile(false) }, [pathname, setOpenMobile])

  const logout = () => {
    localStorage.removeItem("token")
    navigate("/")
    window.location.reload()
  }

  return (

    <Sidebar style={{ "--sidebar": "var(--panel)" }}>

      <SidebarContent className="bg-(--panel)/90 px-3 py-6 backdrop-blur-xl">

        <div className="mb-8 px-2"><Logo /></div>

        {/* only leadership roles get a badge; members see nothing */}
        {isManagerUp(user?.role) && (
          <div className="-mt-4 mb-6 px-2">
            <span className={`${badgeCls} ${ROLE_STYLE[user.role]}`}>{ROLE_LABEL[user.role]}</span>
          </div>
        )}

        <nav ref={navRef} className="relative flex flex-col gap-1">

          {ind && <span aria-hidden className="side-ind pointer-events-none absolute inset-x-0 top-0 rounded-xl" style={{ height: ind.height, transform: `translateY(${ind.top}px)` }} />}

          {visibleLinks.map(({ to, label, icon: Icon }, idx) => (
            <NavLink
              key={to}
              to={to}
              data-active={isActive(to)}
              style={{ "--i": idx }}
              className={`side-item group relative z-10 flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors duration-300 ${
                isActive(to) ? "text-emerald-100" : "text-emerald-100/60 hover:text-emerald-50"
              }`}
            >
              <Icon size={18} className={`transition-all duration-300 ${isActive(to) ? "text-emerald-300" : "group-hover:translate-x-0.5 group-hover:scale-110"}`} />
              {label}
            </NavLink>
          ))}

        </nav>

      </SidebarContent>

      <SidebarFooter className="bg-(--panel)/90 p-3">

        <button
          onClick={logout}
          className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium text-emerald-100/55 transition hover:bg-red-500/10 hover:text-red-300"
        >
          <LogOut size={18} />
          Sign out
        </button>

      </SidebarFooter>

    </Sidebar>

  )

}
