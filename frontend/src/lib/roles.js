// Mirror of backend/utils/rbac.py. The backend is the authority; this only decides what to SHOW.
export const ROLE_LABEL = { owner: "Owner", admin: "Admin", manager: "Manager", member: "Member", viewer: "Viewer" }

export const ROLE_HELP = {
  owner: "Full control. Manages people, roles and everything else.",
  admin: "Invites and removes people, manages meetings and tasks.",
  manager: "Creates meetings, assigns tasks, sets deadlines.",
  member: "Sees meetings they attend and updates their own tasks.",
}

export const ROLE_STYLE = {
  owner: "bg-amber-400/10 text-amber-300 ring-amber-300/25",
  admin: "bg-violet-400/10 text-violet-300 ring-violet-300/25",
  manager: "bg-sky-400/10 text-sky-300 ring-sky-300/25",
  member: "bg-emerald-400/10 text-emerald-300 ring-emerald-300/25",
  viewer: "bg-white/5 text-slate-300 ring-white/15",
}

export const isManagerUp = (r) => ["owner", "admin", "manager"].includes(r)
export const isAdminUp = (r) => ["owner", "admin"].includes(r)

export const assignableRoles = (r) =>
  r === "owner" ? ["admin", "manager", "member"] : r === "admin" ? ["manager", "member"] : []

export const canManageTarget = (actor, target) =>
  actor === "owner" ? target !== "owner" : actor === "admin" ? ["manager", "member", "viewer"].includes(target) : false
