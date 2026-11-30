# AI Meeting Tracker — Ideas & Roadmap

Working notes: what the product should become, what is already built, what comes next.
Legend: ✅ built · 🚧 partial · 💡 idea

## 1. Design system ("Emerald Noir")
- ✅ One palette (deep emerald/dark green + mint accent), one font (Geist), one radius scale, glass cards, one motion language.
- ✅ Auth + app share the same floating glass shapes (full strength on auth, ~25% in app).
- ✅ Cursor FX: emerald spotlight, dot + trailing ring, magnetic buttons, 3D tilt on auth card, spotlight inside every glass card.
- ✅ Animated gradient focus border on inputs, staggered entrances, count-up numbers, cinematic login -> dashboard transition.
- ✅ Respects `prefers-reduced-motion` and touch devices (FX disabled there).
- 💡 Light theme toggle, accent colour picker.

## 2. Core features
| Feature | Status |
|---|---|
| Register / login (JWT) | ✅ |
| Paste notes or upload `.txt` -> AI summary, decisions, action items | ✅ |
| AI extras: topics, sentiment, risks/blockers, follow-up email draft | ✅ |
| Meeting detail page (summary / actions / notes / Ask AI / email tabs) | ✅ |
| Ask AI about a meeting (Q&A chat over the notes) | ✅ |
| Regenerate AI analysis for an existing meeting | ✅ |
| Edit title, type, participants, tags | ✅ |
| Pin / favourite meetings | ✅ |
| Tags on meetings + search across title, summary, notes, tags, people | ✅ |
| Export meeting as Markdown, actions as CSV | ✅ |
| Copy summary / follow-up email to clipboard | ✅ |
| Actions: list view + drag-and-drop Kanban board | ✅ |
| Actions: manual create, edit, delete, priority/owner/deadline | ✅ |
| Actions: filter by status/priority, search, sort, overdue flag | ✅ |
| Dashboard analytics: weekly meetings chart, status donut, completion rate, overdue, due soon, top owners, top topics, sentiment | ✅ |
| Profile page: change name, change password | ✅ |
| Command palette (Ctrl/Cmd + K) for navigation + meeting search | ✅ |
| Toast notifications | ✅ |
| Meeting templates (Standup / Planning / Retro / 1:1 / Client call) on the New Meeting page | ✅ |

## 3. Next ideas (not built yet)
- 💡 Audio upload + speech-to-text (Whisper on Groq) so people can drop a recording.
- 💡 `.docx` / `.pdf` / `.vtt` transcript upload.
- 💡 Email the follow-up draft directly (SMTP / Resend) and send deadline reminders.
- 💡 Calendar integration (Google Calendar import, add deadlines as events).
- 💡 Slack / Teams / Notion export of summaries and tasks.
- 💡 Team workspaces: invite members, shared meetings, assign tasks to real users, comments.
- 💡 Recurring meetings: carry over unfinished actions from the previous meeting automatically.
- 💡 Cross-meeting AI search ("what did we decide about pricing last month?") using embeddings.
- 💡 Speaker analytics (talk-time, who owns most tasks).
- 💡 Weekly digest email.
- 💡 Public share links (read-only summary).
- 💡 Password reset by email, Google sign-in, refresh tokens, rate limiting.
- 💡 Automated tests (pytest for API, Playwright for UI) + CI.

## 4. Technical notes
- Backend: Flask + MongoDB (Atlas) + Groq. New blueprints: `/stats`, extended `/meetings`, `/actions`, `/auth/me`, `/auth/password`.
- Deadlines from the AI are free text; the backend parses common date formats (`utils/dates.py`) to compute overdue / due-soon. The AI prompt asks for `YYYY-MM-DD` and now also receives today's date (fixed: before, "10 December" came back as 2024-12-10 because the model had no idea what year it was).
- Cursor spotlight inside cards uses ONE delegated `pointermove` listener writing CSS variables — no per-card React state, so it stays 60fps.
- Troubleshooting: if the backend hangs on login with `SSL handshake failed` to `*.mongodb.net`, the current IP is not on the Atlas Network Access allow-list.

---

# 5. Roadmap v2 — Teams, RBAC, Real Meetings (planning only, nothing below is built)

> Every statement under "Today" is verified against the current code. Anything about an
> external service (Google, Resend, Render) is tagged **[verify]**: confirm in that
> provider's docs before building, do not trust this file for limits/pricing/policies.

## 5.0 Project constraints (decided by the owner)
- **Purpose:** portfolio project. **Total budget: ₹0.** Every feature must work on free tiers; nothing that needs a paid plan, a paid domain, or a credit card on file.
- Consequences for the plan below:
  - Prefer options with no paid dependency: paste-link / `.ics` / Jitsi for meeting links, free SMTP or free email tier for invites, MongoDB Atlas free cluster, Vercel hobby, Render free web service.
  - Features that quietly need money (custom sender domain, always-on servers, paid AI/transcription volume, SMS/WhatsApp) are **deferred or replaced** with a free alternative.
  - Free tiers have limits and can change. Each free service we rely on must be **[verify]**-checked in its current docs before we build on it (email sending limits, Render sleep behaviour, Groq rate limits, Google API quota).
  - Design for the limits: e.g. the free Render service may sleep when idle, so reminders should not depend on an always-running process; Groq free tier is rate-limited, so AI calls need graceful error handling.

## 5.1 Where the product is today (verified in code)
- **Single-user only.** `users` has just `name`, `email`, bcrypt `password`. There is no role, workspace, team, invite, or assignee anywhere in the backend or frontend.
- **Data is owned by one email.** `meetings` and `actions` are filtered with `user_email` (23 references in `backend/routes`). That filter is the *only* thing stopping one user reading another's data, so RBAC must replace it carefully (see 5.3).
- **`owner` on an action is free text** (e.g. "Rahul"). It is not linked to a user, so nobody can log in and update "their" task. This is exactly the problem you described: only the creator can move Pending -> Done.
- **A meeting is only a notes record.** It has `title, notes, participants (free text), tags, type, created_at` and AI fields. No date/time, no link, no status, no organizer. A meeting is created *after* it happened, when notes are pasted.
- **Deadline is a free-text string**, parsed best-effort in `utils/dates.py`.
- **JWT carries only `email`**, expires in 1 day, no refresh, sent as the raw `Authorization` header (no `Bearer`), stored in `localStorage`.
- **No email, no notifications, no background jobs, no database indexes.**
- Small security items seen in code: login returns different errors for unknown user (404) vs wrong password (401), which lets someone discover which emails are registered; CORS falls back to `*` when `CORS_ORIGINS` is unset; no rate limiting.

## 5.2 The big picture: three new concepts
1. **Workspace** (a team/org). The person who creates it is the **Owner**. All meetings and tasks live inside a workspace.
2. **Membership + Role.** A user can belong to a workspace with one role. Role is stored per membership, not per user.
3. **Meeting as a lifecycle**, not a notes record: *Scheduled -> Live -> Completed (notes + AI) -> follow-ups*.

### 5.2.1 Roles (RBAC)
Recommended starting set. Keep it small; add custom roles only if you outgrow this.

| Role | Who | Can do |
|---|---|---|
| **Owner** | Creator of the workspace (exactly one, transferable) | Everything: billing/settings, delete workspace, manage roles, remove anyone |
| **Admin** | Trusted co-manager | Invite/remove members, change roles (except Owner), manage all meetings and tasks |
| **Manager** | Team lead | Schedule meetings, assign/reassign tasks, set deadlines, approve "Done" for their team's tasks |
| **Member** | Normal teammate | See meetings they attend, update *status* of tasks assigned to them, comment, add notes to meetings they attend |
| **Viewer** | Client / stakeholder | Read-only on meetings/tasks they are explicitly shared on |

Permission matrix (✔ allowed, ◐ only on own / assigned items, ✖ not allowed):

| Action | Owner | Admin | Manager | Member | Viewer |
|---|---|---|---|---|---|
| Invite / remove members | ✔ | ✔ | ✖ | ✖ | ✖ |
| Change someone's role | ✔ | ✔ (not Owner) | ✖ | ✖ | ✖ |
| Schedule / edit / cancel meeting | ✔ | ✔ | ✔ | ✖ | ✖ |
| Join meeting (open link) | ✔ | ✔ | ✔ | ✔ (if invited) | ✔ (if invited) |
| Add notes / run AI on a meeting | ✔ | ✔ | ✔ | ◐ (meetings they attended) | ✖ |
| Create task, assign to a member, set deadline/priority | ✔ | ✔ | ✔ | ✖ | ✖ |
| Change task status (Pending / In Progress / Submit) | ✔ | ✔ | ✔ | ◐ **assigned to them** | ✖ |
| Approve task as Done | ✔ | ✔ | ✔ | ✖ | ✖ |
| Edit / delete task | ✔ | ✔ | ✔ | ✖ | ✖ |
| See workload analytics for the whole team | ✔ | ✔ | ✔ | ✖ (sees own) | ✖ |
| Export CSV / Markdown | ✔ | ✔ | ✔ | ◐ own | ✖ |

Design rules that keep RBAC safe (this is where most apps get it wrong):
- **Role is looked up from the database on every request, not stored in the JWT.** Then removing a member or demoting a role takes effect immediately instead of when their token expires (today tokens last 1 day).
- **One central check**, e.g. a decorator `@require_role("manager")` + a helper `can(user, action, resource)`, instead of `if role == ...` scattered through routes.
- **Two layers of checks:** (a) role allows the *action*, (b) the *object* belongs to the same workspace (and for Members, is assigned to them). Missing (b) is the classic bug where changing an ID in the URL shows another team's data.
- **The backend is the authority.** Hiding a button in React is only UX. Every rule above must be enforced in Flask.
- **Deny by default.** A route with no declared permission should refuse, not allow.
- Last Owner cannot be removed or demoted; ownership transfer is an explicit action.

## 5.3 Data model changes (proposal)
New collections:
- `workspaces`: `{_id, name, owner_id, created_at}`
- `memberships`: `{workspace_id, user_id, role, status, joined_at}` with a unique index on `(workspace_id, user_id)`
- `invites`: `{workspace_id, email, role, token_hash, invited_by, expires_at, status}`
- `notifications`: `{user_id, type, payload, read, created_at}`
- `activity_log`: `{workspace_id, actor_id, verb, object_type, object_id, before, after, at}` (audit trail; doubles as "who marked this Done and when")
- `comments`: `{workspace_id, object_type, object_id, author_id, body, created_at}`

Changed collections:
- `actions`: add `workspace_id`, `assignee_id` (a real user), `assigned_by`, `due_date` (real ISO date, keep old `deadline` text for migration), `status` extended (see 5.4), `submitted_at`, `approved_by`. Keep `owner` text as "display name / unregistered assignee".
- `meetings`: add `workspace_id`, `organizer_id`, `scheduled_at` (UTC), `timezone`, `duration_min`, `meet_link`, `status`, `attendees`, `agenda`, `series_id`.
- `users`: add optional `google_id`, `avatar`, `timezone`, `email_verified`.

Migration (existing data must not be lost): for every existing user create a personal workspace where they are Owner, then backfill `workspace_id` on their meetings/actions. After that, replace every `user_email` filter with a `workspace_id` + membership check. Add indexes (`workspace_id`, `assignee_id`, `due_date`, `scheduled_at`), because none exist today.

## 5.4 Feature: assign tasks to real people and let them update progress  (your request #1)
Flow you described: *"I add someone's Gmail, they log in and move their own tasks to In Progress / Done."*

1. **Invite by email.** Owner/Admin enters a Gmail and picks a role. App creates an `invite` (random token, only its hash stored, expires in e.g. 7 days) and emails a link.
2. **Accept.** If the person has an account they just join; if not, they register with the email locked to the invited address. With Google sign-in (5.8) this is one click and the email is already verified.
3. **Assign.** On any task, pick an assignee from members (dropdown, replaces the free-text Owner field). You can also assign to an email that has not joined yet: the task stays "waiting for signup" and attaches automatically when they accept.
4. **"My Tasks" page** for every member: only tasks assigned to them, grouped by Today / This week / Overdue, with one-click Start and Mark done.
5. **Notify.** Assignee gets an in-app notification + email when assigned, when the deadline changes, and before it is due. Assigner gets notified when status changes.
6. **Approval step (recommended for an owner who wants control).** Statuses: `Pending -> In Progress -> In Review -> Done`. A Member can move up to *In Review* ("I finished"); only Owner/Admin/Manager can set *Done* or send it back with a comment. This answers "I decide who does what" and also "did they really finish it". Make it a workspace setting so small teams can turn approval off.
7. **Rules:** a Member can change only the `status` of tasks assigned to them; they cannot edit text, deadline, priority, or reassign. Every change is written to `activity_log`.
8. **AI + assignment:** AI already extracts an `owner` name. Match it to workspace members by name/email and propose the assignee; the organizer confirms before anything is assigned or emailed. Unmatched names stay "Unassigned" for a human to pick. (AI suggests, a person approves; never auto-email people from a model guess.)

## 5.5 Feature: real meetings with a time and one-click Google Meet  (your request #2)
Today there is no way to *plan* a meeting. Proposal: a **Meetings -> Schedule** flow.

Fields: title, agenda, date, start time, duration, timezone, attendees (members and/or external emails), type (reuse templates), recurrence (none / daily / weekly), meeting link.

Lifecycle and status: `Scheduled -> Live -> Completed -> (Cancelled)`.
- **Scheduled** list, a **Calendar view** (week/month), and a **"Join now"** button that opens `meet_link` in a new tab. Show the button prominently from ~10 minutes before start (`Live` is derived from time, no manual toggle needed).
- After it ends: *Add notes / upload transcript or recording* -> existing AI pipeline creates summary, decisions, tasks, email. So the current feature becomes step 3 of a full cycle instead of the only feature.
- Existing meetings are migrated to status `Completed`.
- Store times in **UTC + the meeting's timezone** and render in each viewer's local time. (Server timestamps are already UTC ISO; deadlines are not timezone-aware.)

Ways to get the "click -> Google Meet opens" link, from least to most effort:
| Option | How | Needs Google OAuth? | Notes |
|---|---|---|---|
| A. Paste a link | Organizer pastes any Meet/Zoom/Teams URL when scheduling | No | Ships fastest, link is manual |
| B. `https://meet.new` helper | Button opens Google's "create new meeting" page; user copies the link back | No | **[verify]** behaviour; still manual |
| C. **Auto-create via Google Calendar API** | Backend inserts a Calendar event with `conferenceData.createRequest` (`hangoutsMeet`) and `conferenceDataVersion=1`; response contains the Meet URL; `sendUpdates` can email attendees from Google | **Yes** (Calendar events scope) | Best UX: link appears automatically and attendees get real Google Calendar invites. **[verify]** exact request shape, and that apps in OAuth "Testing" mode are limited to listed test users with short-lived refresh tokens; production use of a sensitive scope needs Google's app verification |
| D. Jitsi room link (`https://meet.jit.si/<random-room>`) | App generates an unguessable room name | No | Free, instant, no account; but it is not Google Meet |
| E. `.ics` calendar invite | Attach an iCalendar file with the link/time to the email | No | Works with Gmail/Outlook/Apple calendars with no API at all |

Recommendation: ship **A + E** first (no Google approval needed), then add **C** behind a "Connect Google Calendar" button. Request calendar permission only when the user clicks connect (incremental consent), not at login.

Extra meeting ideas:
- **RSVP** (Accept / Decline / Maybe) and a "who is coming" list.
- **Pre-meeting brief (AI):** open tasks from the previous meeting in the same series + the agenda, shown on the meeting page. Matches the existing "recurring meetings carry over actions" idea.
- **Agenda item timer / minute-taker mode:** a live notes box during the meeting that feeds straight into AI afterwards.
- **Reminders:** 1 day and 10 minutes before (email + in-app).
- **Meeting -> tasks inline:** create/assign tasks directly on the meeting page while talking.
- **Attendance:** record who joined (manual tick; Google does not expose this to a plain link) **[verify]** if you later use Meet REST API.

## 5.6 More feature ideas worth considering
**Task management**
- Comments + @mentions on tasks and meetings.
- Subtasks / checklist, attachments, labels.
- Task dependencies and "blocked" status with reason.
- Recurring tasks (weekly report).
- Auto-escalation: overdue by N days -> notify the manager.
- Reassign with reason; full history from `activity_log`.

**Owner / manager insight**
- Team workload view: open tasks per member, overdue per member, average time-to-complete (`completed_at` already exists on actions).
- Completion-rate trend per member and per meeting type; "meetings that produce no tasks" flag.
- Weekly digest email to the owner (what got done, what is overdue).
- Decision log: all AI-extracted decisions across meetings, searchable.

**AI**
- Cross-meeting Q&A over a whole workspace with permission filtering (a Member must only get answers from meetings they are allowed to see; the RBAC rules must apply to retrieval too).
- Audio/video upload -> speech-to-text -> existing pipeline (already listed in section 3).
- Detect unresolved items from the last meeting and ask "was this finished?" at the start of the next.
- Sentiment/health trend per team over time (data already collected per meeting).

**Notifications & integrations**
- In-app bell + email; later Slack/Teams webhook, WhatsApp, browser push.
- Google Calendar two-way sync, `.ics` feed per user.
- Public read-only share link with expiry (and revoke).
- Import `.docx` / `.pdf` / `.vtt` transcripts.

**Accounts & security (needed once there are multiple users)**
- Google sign-in (also makes "add their Gmail" natural and gives verified emails).
- Email verification, password reset, optional 2FA for Owner/Admin.
- Fix the items in 5.1: same error for unknown user/wrong password, require `CORS_ORIGINS` in production, rate-limit login/register/AI endpoints (AI calls cost money), consider httpOnly cookie or short-lived access + refresh token instead of long-lived `localStorage` token.
- Invite tokens: random, single use, hashed at rest, expire.
- Per-workspace data export and "delete my data".

**Platform**
- Background jobs for reminders/digests. Reminders cannot run inside a web request. Options: a scheduled job on the host or an external scheduler hitting a protected endpoint. **[verify]** on your Render plan whether the web service sleeps when idle, since a sleeping service would miss reminders.
- Transactional email provider (Resend/SendGrid/SMTP). **[verify]** sender-domain rules: some providers only deliver to your own address until you verify a domain.
- PWA / mobile-friendly "My Tasks" and "Join meeting" screens.
- Tests (pytest + Playwright) before RBAC lands. The permission matrix above should become a table-driven test: for each role x action x ownership case, assert allowed/denied. This is the single best protection against an authorization bug.

## 5.7 Suggested phases
| Phase | Scope | Why this order |
|---|---|---|
| 0 | ✅ Deadline-year bug fixed (AI now gets today's date) | Done |
| 1 | ✅ **BUILT.** Same login error for unknown user/wrong password, rate limiting (login, register, invites, AI), CORS no longer `*`, `Bearer` token accepted, DB indexes, pytest harness (62 tests, in-memory DB) | Cheap, and RBAC needs tests |
| 2 | ✅ **BUILT.** Workspaces, memberships (one per user), roles, central permission layer (`utils/rbac.py`, `require_perm`), row-level scopes (`utils/access.py`), idempotent migration, invite-by-link (copy link, no email yet), Team page, `assignee_id` on tasks, `attendee_ids` on meetings, activity log (written, no UI yet) | Foundation; everything else depends on it |
| 3 | ✅ **BUILT** (on top of Phase 2). Emails via Gmail SMTP (local) or Brevo HTTP API (for Render free, which blocks SMTP ports 25/465/587), in-app notification bell (polls every 60s), **My Tasks** page, Activity page (manager+), reminder endpoint `POST /jobs/reminders` for a free external cron, email on/off preference | Delivers your request #1 |
| 4 | ✅ **BUILT.** Schedule meetings (time, duration, pasted Meet link, agenda, attendees), Join button, `.ics` download and email attachment, Calendar page (up next + month grid), reschedule/cancel, notes + AI after the meeting, 1-hour reminder | Delivers your request #2 (no Google approval needed) |
| 5 | ✅ **BUILT** (approval step was dropped by decision 2). Notifications and email came in Phase 3; Phase 5 added comments with @mentions, team workload insights, and Ask AI across meetings | Makes it feel like a team product |
| 6 | Google sign-in + Google Calendar/Meet auto-link | Needs Google Cloud setup / consent screen |
| 7 | Team analytics, weekly digest, cross-meeting AI, audio transcription | Polish and differentiation |

## 5.8 Decisions needed from you before building
1. ✅ **DECIDED: one workspace per user.** A user belongs to exactly one workspace (Owner of their own, or a member of the one they were invited to). No workspace switcher. The `memberships` collection stays (it is the clean place for the role), but add a rule/unique index on `user_id` so a user can have only one membership. Can be relaxed to multi-workspace later without changing the schema.
2. ✅ **DECIDED: no approval step. Member marks their own task Done directly.** Statuses stay `Pending -> In Progress -> Done` (no `In Review`; `submitted_at` / `approved_by` fields are not needed). Control is kept through RBAC and accountability instead: only the assignee (or Owner/Admin/Manager) can change status, every change is written to `activity_log` (who, when), and a Manager+ can **reopen** a task (Done -> In Progress) if it was marked done wrongly. Update the permission matrix: the "Approve task as Done" row is dropped; a Member's ◐ on status now includes Done.
3. ✅ **DECIDED: keep email + password for now; Google sign-in later (Phase 6).** Invite flow therefore works like this: the invite email contains a link; the invitee registers (or logs in) with the **same email the invite was sent to** (email field locked/validated server-side), and the invite is accepted automatically. Because email is not verified yet, the single-use random invite token is what proves ownership of the address, so it must be random, hashed at rest, single use and expire. Google OAuth (free to set up, **[verify]**) is deferred.
4. ✅ **DECIDED: paste link + `.ics`.** Organizer pastes a Google Meet (or any) URL when scheduling (tip in the UI: "Create one at meet.new, then paste it here"); validate it is a proper `https://` URL. Attendees get an `.ics` invite so the meeting lands in their Google/Outlook/Apple calendar. The **Join** button opens the saved link in a new tab. No Google API, no OAuth, no cost. Google Calendar API auto-create and Jitsi stay as optional later upgrades (5.5 options C and D). `.ics` details to remember: UTC times, a stable `UID` per meeting, bump `SEQUENCE` on reschedule and use `METHOD:CANCEL` on cancel so calendars update instead of duplicating **[verify]** against the iCalendar spec when building.
5. ✅ **DECIDED: Gmail SMTP** (sender = the owner's Gmail + a Google *App Password*, which requires 2-step verification on that account). Credentials go only in env vars (`SMTP_USER`, `SMTP_APP_PASSWORD`), never in git. Costs ₹0, needs no domain. Known risks to check **before building** (not yet verified):
   - Gmail has a low daily sending limit for normal accounts **[verify]**; fine for a demo, so send only invite / assignment / reminder mails, no bulk digests.
   - **Deployment risk:** some free hosts block outbound SMTP ports. I recall Render's free tier may restrict them but have **not confirmed**; **[verify]** in Render's docs. If blocked, fallback options that stay free: (a) in-app **copy invite link** button (always include this anyway so the demo never depends on email), (b) a free HTTP-API email service instead of SMTP.
   - Send mail in a background thread or small queue so a slow SMTP call never blocks the API request (gunicorn timeout is 120s).
   - Emails sent from a personal Gmail can land in spam; mention this in the README demo notes.
6. ✅ **DECIDED: Members see only meetings they attend** (they are in `attendees`, or are the organizer). Owner / Admin / Manager see every meeting in the workspace. Implementation notes: (a) a single query helper `visible_meetings(user, membership)` used by *every* meeting route, search, stats, export and the Ask-AI endpoint, so the rule cannot be forgotten in one place; (b) a task is visible to its assignee even if they did not attend the meeting it came from, but opening the source meeting is denied (show only the meeting title); (c) dashboard stats for a Member are computed only from visible meetings and their own tasks; (d) any future cross-meeting AI search must filter by `visible_meetings` *before* retrieval, never after.
7. ✅ **DECIDED: external people / clients are out of scope for now.** No Viewer UI and no public share links in the first versions. Keep the `Viewer` role in the schema and permission matrix so it can be switched on later without a migration, but do not build screens for it yet.

### 5.9 Decision summary (all 7 answered)
| # | Topic | Decision |
|---|---|---|
| 0 | Budget | ₹0, free tiers only (portfolio project) |
| 1 | Workspaces | One per user |
| 2 | Task completion | Member marks own task Done directly, no approval step; Manager+ can reopen; all changes logged |
| 3 | Login | Email + password now, Google later |
| 4 | Meeting link | Paste link + `.ics` invite, Join button opens link |
| 5 | Email | Gmail SMTP + App Password, with an always-available copy-invite-link fallback |
| 6 | Visibility | Members see only meetings they attend; Owner/Admin/Manager see all |
| 7 | Clients | Later; `Viewer` role reserved in schema only |

Effect on the phase plan in 5.7: Phase 5 no longer includes the *In Review -> Done* approval (decision 2); Phase 6 (Google sign-in / Calendar auto-link) is optional and can be dropped without hurting the portfolio story; invite emails (decision 5) are needed from Phase 3, so Gmail SMTP + copy-link must be ready by then.

**Open items still to verify before coding (all about free tiers):** Gmail SMTP daily limit; whether the free Render service allows outbound SMTP and how it behaves when idle; Groq free-tier rate limits; MongoDB Atlas free-cluster storage; Vercel hobby limits for a portfolio.

## 5.10 Build log: Phases 1 + 2 (done)
**Behaviour as built** (all enforced by the backend; the UI only hides buttons):
- Register creates a workspace and makes you its **Owner**. Existing users and data were migrated automatically at startup (idempotent).
- **Roles:** Owner, Admin, Manager, Member (Viewer reserved, cannot be handed out). Role is read from the DB on every request, so demoting/removing someone applies instantly.
- Owner/Admin invite by email *link* (shown once; only a hash is stored; single use; expires in 7 days; must be used with the invited email). Admin cannot create Admins and cannot touch Owner/Admin. Owner can transfer ownership. Anyone except the Owner can leave.
- Existing account joining a team is allowed only if their own workspace is empty (it is discarded); otherwise the invite is refused with a clear message (one workspace per user).
- **Manager+** create meetings (notes + AI), pick attendees, assign tasks, set deadlines/priority, delete, reopen.
- **Member** sees only meetings they attend/organise and only tasks assigned to them; may change the *status* of their own tasks (including Done); cannot edit anything else; cannot reopen a Done task. Other people's tasks/meetings return 404.
- AI task owners are auto-assigned only on an **exact** (case-insensitive) match with a member's full name or email; anything else stays unassigned with a hint for a manager to pick.
- Every create/assign/status change is written to `activity_log` (who, what, before/after, when).

**Known limits / next steps**
- A member who joins *after* a meeting was analysed is not auto-assigned; a manager assigns the task (dropdown on the task card) and adds them as an attendee.
- Rate-limit counters are in-memory per process (2 gunicorn workers = up to 2x the limit). Set `TRUST_PROXY=1` on Render so real client IPs are used **[verify]** that Render forwards `X-Forwarded-For`.
- No email yet (Phase 3, Gmail SMTP) and no My Tasks page / notification bell / activity screen.
- Tests: `cd backend && pip install -r requirements-dev.txt && python -m pytest -q`.

## 5.11 Build log: Phase 3 (done)
- **Facts checked before building:** Render's free web services block outbound SMTP ports 25, 465 and 587 (official Render changelog), so Gmail SMTP only works locally. The deployed fallback is an HTTP email API (Brevo); its free quota and sender rules are **[verify]** and the Brevo path is **untested** (no key available). Gmail personal accounts are limited to roughly 500 recipients per day (secondary sources, **[verify]**).
- **Email:** `services/mailer.py`. Plain text only (no HTML injection), subjects stripped of CR/LF (header injection), failures never break the request, invite shows `email_status` (queued / sent / failed / disabled). Nothing configured = app works, invite shows copy-link.
- **Notifications** (in-app, plus email when enabled and the user has not opted out): task assigned (manual, reassigned, or AI auto-assign), task completed (to its creator), task reopened (to the assignee), added to a meeting, role changed, ownership transferred. You are never notified about your own action.
- **Reminders:** `POST /jobs/reminders` with header `X-Cron-Secret: $CRON_SECRET`. One "due soon" (deadline today/tomorrow) and one "overdue" reminder per task and deadline. A free scheduler must call it (e.g. GitHub Actions `schedule` or cron-job.org, **[verify]** their free limits), because a sleeping Render free service cannot run timers.
- **Pages:** My Tasks (Overdue / next 7 days / later / done, Start and Done buttons), Activity (manager+), bell in the header.
- Tests: 83 passing (`python -m pytest -q`).

## 5.12 Build log: Phase 4 (done)
- **Model:** a meeting now has `status` (`scheduled` -> `completed` | `cancelled`), `scheduled_at` (stored in UTC), `timezone`, `duration_min`, `meet_link`, `agenda`, `ics_sequence`. Meetings created before this phase have no status and are treated as completed (no data migration needed). Scheduled and cancelled meetings are not counted in dashboard stats.
- **Rules:** Manager+ schedule, reschedule, cancel and add notes. Members see only meetings they attend (calendar, upcoming, `.ics` all use the same visibility filter). Times must include a timezone offset (a naive time is rejected so it can never be read in the wrong zone); the browser sends an absolute UTC instant and every viewer sees their own local time. Meeting links must be http(s) (blocks `javascript:`/`data:`). Cannot schedule in the past; cannot reschedule a finished meeting.
- **Calendar file (`utils/ics.py`):** RFC 5545 text with escaping (a title cannot inject calendar lines), line folding at 75 octets without cutting UTF-8 characters, stable UID, `SEQUENCE` bumped on reschedule/cancel, `METHOD:REQUEST` / `CANCEL` / `PUBLISH`. Attached to the email and downloadable.
- **Email test:** a real invite with the `.ics` attached was sent to the owner's own Gmail (SMTP accepted it). How Gmail *renders* it (the "Add to calendar" card) was not verified by me.
- **Reminders:** `POST /jobs/reminders` now also notifies the organiser and attendees once when a scheduled meeting starts within the next hour.
- **Safety fix found on the way:** tests could read the real `backend/.env` (SMTP credentials) and try to send real mail. `tests/conftest.py` now blanks those variables and blocks delivery.
- **Not built:** recurring meetings, RSVP (accept/decline), Google Calendar sync / auto-created Meet links (needs Google OAuth), members adding notes themselves.
- Tests: 123 passing.

## 5.13 Build log: Phase 5 (done)
- **Comments + @mentions** on tasks and meetings. You can only read or write comments on things you can see (same scopes as everywhere else, so a Member cannot comment on someone else's task or a meeting they did not attend). A mention only notifies people who can actually see the item. The author may delete their own comment; Manager+ may delete any. Comments are removed when their task or meeting is deleted. Text is stored as typed and escaped by React on display.
- **Team insights** (`/stats/team`, `/insights`, Manager+): per person open / in progress / overdue / done in 30 days / average days from creation to done, unassigned open tasks, and tasks completed per week (8 weeks). Members get 403 (the page says "Managers only" without calling the API).
- **Ask AI across meetings** (`POST /ai/ask`, `/ask`): the visibility filter (`meeting_scope()`) runs BEFORE retrieval, so a Member can only get answers from meetings they attended. Retrieval is plain keyword scoring (title, tags, topics, summary, decisions, risks, notes) with light stemming, top 6, no embeddings, so it costs nothing extra. If nothing matches, the AI is not called at all. The prompt marks meeting text as untrusted data. Scheduled and cancelled meetings are not searched. Answers list their source meetings.
- **Known limits:** keyword search can miss synonyms ("cost" vs "price"); only the 300 newest finished meetings are searched; Groq free-tier limits still apply (**[verify]**).
- **Not built:** weekly digest email, audio upload and transcription, Google sign-in, recurring meetings, RSVP.
- Tests: 151 passing. Privacy rules were checked by deliberately breaking them (each break made tests fail).

## 5.14 Build log: Phase 6 (done): account safety and deploy-readiness
- **Forgot / reset password** (`/auth/forgot`, `/auth/reset`, pages `/forgot` and `/reset`): same answer whether or not the email exists (no account discovery), only the SHA-256 of the token is stored, link works once and expires in 60 minutes, a newer request revokes the older link, at most one email per minute per account, rate limited. Needs email to be configured (Gmail locally, Brevo when deployed). For local testing without email set `DEV_LOG_EMAILS=1` and the reset link is printed in the server log (never enable in production: it logs links).
- **Sessions:** tokens carry `iat`; a password reset or change stamps `pwd_changed_at`, so every older token stops working. Changing the password in Profile returns a fresh token so the current device stays signed in.
- **Your data:** `GET /auth/export` (profile, tasks assigned to you, your comments and notifications; no password hash) and `DELETE /auth/me` (needs your password). A member leaves cleanly (tasks unassigned, comments and notifications removed, activity shows "Deleted user"). A solo owner deletes their whole workspace. An owner with teammates is refused until ownership is transferred.
- **Hardening:** security headers, `Cache-Control: no-store`, 3 MB request limit (clean 413), clean JSON for 404/405/500 (no stack traces or internals).
- **A real bug found by booting with gunicorn:** the database client was created at import time, and the `mongodb+srv` DNS lookup timing out made every worker crash on boot (a restart loop on Render). The client is now created on first use; the server always starts, `/` stays healthy, API calls answer 503 "Database is unreachable" until the database is back, and startup tasks (indexes, migration) retry on later requests.
- **Deploy files:** `render.yaml` (FRONTEND_URL, TRUST_PROXY, CRON_SECRET, Brevo), `.github/workflows/tests.yml` (backend tests + frontend build), `.github/workflows/reminders.yml` (free scheduler for reminders), README deployment guide. The workflow files were checked as valid YAML but could not be run from here; the reminder cron behaviour on GitHub is **[verify]**.
- Verified under real gunicorn with 2 workers: headers, JSON errors, CORS (allowed vs evil origin), 413, and rate limiting per client behind the proxy header (about 20 requests allowed because each worker counts separately, then 429).
- Tests: 184 passing, and every security rule above was checked by breaking it on purpose.
- **Not built:** email verification, 2-factor auth, weekly digest, audio transcription, Google sign-in, recurring meetings, RSVP.
- **Frontend build hang found and fixed:** `vite build` never finished on this machine (it sat on "transforming..." for 10+ minutes, with or without my changes; the commit from before this work hung too). Cause: Tailwind v4 crawls the whole project folder for class names. Fix in `frontend/src/index.css`: `@import "tailwindcss" source("../src");` plus `@source "../index.html";`. The production build now takes about 2 seconds and the output CSS contains the classes of every page. This also matters for Vercel's build time.

## 5.15 Build log: Phase 7 (done): meeting series, RSVP, weekly digest, transcript import
- **Repeating meetings:** `recurrence: {freq: daily|weekly|biweekly|monthly, count: 2-26}` on `POST /meetings/schedule` creates that many ordinary meetings linked by `series_id` (`series_index`, `series_total`). Dates are stepped in the meeting's LOCAL time, so a 09:00 meeting stays at 09:00 across daylight-saving changes (checked with New York, 1 / 8 / 15 March 2027); month steps clamp to the last day (31 Jan, 28 Feb, 31 Mar). `tzdata` was added to `requirements.txt` because slim server images ship without a timezone database. Attendees get ONE notification and ONE email whose calendar file holds every date. Cancel with `scope: one | future` (this and all later meetings of the series; one cancellation email). Rescheduling stays per meeting.
- **RSVP:** only people on the attendee list can answer yes / maybe / no for an upcoming meeting; the organiser is notified only when the answer changes. Managers see everyone's answer on the meeting page; an attendee sees only their own; list endpoints never include answers.
- **Pre-meeting brief:** `GET /meetings/<id>/brief` for a meeting in a series returns the most recent earlier meeting that was actually held (cancelled or unfinished ones are skipped), its decisions, and its still-open tasks, filtered by what the caller may see.
- **Weekly digest:** `POST /jobs/digest` (same cron secret as reminders) emails each person their open tasks (overdue first), meetings in the next 7 days that they organise or attend, and tasks finished in the last 7 days. Skips people with nothing to report, never sends twice within 6 days, respects both email switches, and does nothing (and does not mark anyone as sent) when email is not configured. Scheduled by `.github/workflows/digest.yml` (Mondays).
- **Transcript import:** `.txt .md .vtt .srt .docx` through `/upload/notes`. Subtitle files become clean "Speaker: line" text (cue numbers, timestamps, styling and repeated caption lines removed). `.docx` is read with the standard library only; defences: hard cap on the inflated XML size (a tiny zip that expands to 9 MB is refused), entity declarations rejected (XML entity bombs), too many zip entries refused, and any corrupt / encrypted / truncated zip answers a clean 400. Notes over 120,000 characters are refused before the AI is called. `.pdf` is not supported (it would need a new library).
- **Bug found by the tests:** a zip with a broken directory made the docx reader crash with a 500; it now returns 400 "damaged".
- Tests: 243 passing. Each rule above was verified by breaking it on purpose (one first attempt at the daylight-saving mutation was invalid, because Python's aware-datetime arithmetic is already wall-clock; the corrected mutation, doing the arithmetic in UTC, is caught).
- **One unexplained flake:** the first browser run failed to show the "Since last time" card; two later runs (and a dedicated debug run) passed. Cause not found, not reproduced.
- **Not built:** audio transcription (needs Groq Whisper, free-tier limits unverified), PDF transcripts, Google sign-in, email verification, per-person RSVP links inside emails.
