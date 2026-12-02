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

---

# 6. Phase 8 plan: accounts, Google, audio, PDF, themes, browser tests (PLAN ONLY, nothing below is built)

All of it must stay free (portfolio project, budget ₹0). Facts below are tagged **verified** (seen in official docs or in the code) or **[verify]** (seen only in secondary sources, or not checked). Build in the order given; each step ends with tests, and only then the next one starts.

## 6.0 What each item is, in one line
| # | Item | What the user gets | Free? |
|---|---|---|---|
| 1 | Email verification | An account must prove it owns its email before the app emails it anything | Yes (uses the existing email setup) |
| 2 | Two-factor login (2FA) | Optional 6-digit code from an authenticator app at login, plus recovery codes | Yes (TOTP is an open standard, no service) |
| 3 | Google sign-in | "Sign in with Google" button; one click, email already verified | Yes **[verify]** quotas; needs a free Google Cloud project |
| 4 | PDF transcripts | Upload a text PDF as meeting notes | Yes (`pypdf`, open source) |
| 5 | Audio to notes | Upload an audio file or record in the browser, get a transcript to edit and analyse | Free tier exists **[verify]** limits |
| 6 | Google Meet link auto-created | Tick "Create Google Meet" while scheduling instead of pasting a link | Free API **[verify]** works for personal Gmail |
| 7 | Light theme | A light look with a toggle (and "follow my device") | Yes |
| 8 | Browser (Playwright) tests | A robot that opens the real app in Chrome and clicks through it, run automatically on every push | Yes (open source) |

## 6.1 Facts checked before planning
- **Groq speech-to-text, file size (verified in Groq's docs):** 25 MB per file on the free tier, 100 MB on the paid dev tier. https://console.groq.com/docs/speech-to-text
- **Groq speech-to-text, free-tier rate limits (NOT verified):** only a third-party comparison lists 20 requests/min, 2,000/day, 7,200 audio-seconds/hour and 28,800 audio-seconds/day. Re-check in the Groq console before building; design so a rate-limit answer from Groq shows a clear message instead of an error.
- **Google Meet via Calendar API (verified mechanics):** `events.insert` with `conferenceData.createRequest` (`conferenceSolutionKey.type = "hangoutsMeet"`) and the query parameter `conferenceDataVersion=1`; the Meet link may appear asynchronously, so poll the request status. https://developers.google.com/workspace/calendar/v3/reference/events/insert
- **Google Meet for a personal @gmail.com account (NOT verified):** nothing I found confirms it works outside paid Workspace. Step 6 therefore starts with a 30-minute spike using the owner's real Gmail; if it fails, step 6 is dropped and "paste a link" stays.
- **Google OAuth in Testing mode (secondary sources only, [verify]):** refresh tokens for test users expire after 7 days; publishing the app removes that, and sensitive scopes may require Google's verification. Consequence for the design: sign-in (basic scopes only) and Calendar access (sensitive scope) are two separate connections, so a Calendar problem can never block login, and an expired Calendar token just shows "Reconnect Google Calendar".

## 6.2 Order of work and design

### Round 1: accounts
**Step 1: Email verification**
- Register sends a verification link (hashed single-use token, 24 h, same pattern as password reset). Verified flag lives on the user.
- Why: today anyone can register with someone else's address and the app will then email that person (invites, notifications, digest). Rule: **the app only sends email to verified addresses**, and an unverified user sees a banner with "Resend". They can still use the app (so nothing is locked if email is down).
- Users who joined through an invite link are verified automatically (the link proved the address). Existing accounts are marked verified once, at upgrade (they were created by the owner themselves); this is a documented one-time grandfathering.
- If no email provider is configured, verification is skipped (flag `REQUIRE_EMAIL_VERIFICATION` defaults to on only when email is configured).

**Step 2: 2FA (TOTP)**
- Standard RFC 6238 codes (works with Google Authenticator, Authy, Microsoft Authenticator). Implemented with the standard library (`hmac`), no paid service. QR code drawn in the browser by a small open-source package.
- Profile: Enable 2FA -> scan QR -> enter a code to confirm -> 10 recovery codes shown once (stored hashed). Disable needs password + a code.
- Login becomes two steps when 2FA is on: password OK -> short-lived (5 min) challenge -> code or recovery code -> session token. Wrong codes are limited per challenge (5 tries) and per IP, so 6 digits cannot be brute-forced. A password reset never bypasses 2FA.
- The TOTP secret is stored encrypted (Fernet from the `cryptography` package that is already installed), with its own `DATA_ENCRYPTION_KEY` setting.
- Accounts that sign in with Google rely on Google's own 2-step verification (documented, not duplicated).

**Step 3: Google sign-in**
- Browser gets a Google ID token; the backend verifies the signature against Google's public keys (PyJWT's built-in JWKS client, no new library), the audience (our client ID), issuer, expiry and `email_verified`.
- Account linking rule that prevents "pre-hijacking" (someone registers a victim's email with a password first): when Google signs in to an existing **unverified** password account, the old password is removed and the account becomes verified; for an already verified account Google is simply linked.
- New Google user -> own workspace as Owner, no password (can set one through "Forgot password"). With an invite link, the Google email must equal the invited email.
- The button only appears when `VITE_GOOGLE_CLIENT_ID` is set, so the app keeps working without Google.
- **You must do (free, ~10 min):** Google Cloud Console -> new project -> OAuth consent screen -> create an OAuth client of type "Web application" -> add `http://localhost:5173` and your Vercel URL as authorized JavaScript origins -> copy the client ID into `GOOGLE_CLIENT_ID` (backend) and `VITE_GOOGLE_CLIENT_ID` (frontend).

### Round 2: content and Google Meet
**Step 4: PDF transcripts**
- `pypdf` (pure Python). Limits: 2 MB file (existing), 200 pages, 1,000,000 characters of output, encrypted PDFs refused, any parser error is a clean 400. Scanned (image-only) PDFs say "No text found; scanned PDFs are not supported" (OCR would need a paid or heavy tool).

**Step 5: Audio to notes**
- `POST /upload/audio` (manager+). Accepts mp3, m4a, wav, webm, ogg, flac, mp4 audio up to 25 MB (Groq's free limit); the file type is checked by its first bytes, not its name; nothing is written to disk; sent to Groq's transcription API with the key already used for the AI. Result goes into the notes box so a person can fix it before running the analysis (human in the loop).
- **In-browser recorder** (browser `MediaRecorder`, microphone permission, low bitrate Opus about 24 kbps, roughly 11 MB per hour) so a normal meeting fits under 25 MB without any server-side audio tools.
- Per-user hourly cap on audio requests to protect the free quota; Groq's rate-limit answer is turned into a readable message.
- Larger audio is refused with advice (record at lower quality or split); automatic chunking needs `ffmpeg` and is out of scope.

**Step 6: Google Meet link, auto-created (after the spike in 6.1)**
- Separate "Connect Google Calendar" button (OAuth code flow on the backend, scope `calendar.events`, incremental consent). Refresh token stored encrypted; `invalid_grant` marks it disconnected and shows "Reconnect".
- Scheduling gets a checkbox "Create Google Meet". The backend creates the Calendar event on the organiser's calendar, polls until the Meet link exists, stores it as `meet_link` plus `google_event_id`; rescheduling and cancelling update or delete that event. Our own emails and `.ics` files stay as they are. If anything fails, scheduling still succeeds without a link and says so.
- Attendees need no Calendar access; the Meet link is just a URL. External guests may need the host to admit them (Meet behaviour).
- **You must do:** in the same Google Cloud project enable "Google Calendar API", create (or reuse) the OAuth client with `GOOGLE_CLIENT_SECRET` and the redirect URI of the backend, and add yourself as a test user.

### Round 3: look and quality
**Step 7: Light theme**
- The app hard-codes a dark palette in about 40 files. Instead of editing every file, Tailwind v4 exposes colours as CSS variables, so a `[data-theme="light"]` block can remap the emerald, white and black scales for the whole app. Toggle in the header, default follows the device setting, choice remembered.
- Risk, stated honestly: remapping can leave a few low-contrast spots. Checks: a script computes the contrast ratio (WCAG) of every text and background pair on each page in both themes and fails below 4.5:1 for normal text. I cannot rely on screenshots on this machine (taking one hangs), so I will lean on computed styles; your own eyes at the end are still the final check.

**Step 8: Browser (Playwright) tests** (explained in plain words in 6.3)
- Folder `e2e/` with tests for: register and login, invite and join, schedule a meeting and join link, assign and complete a task as a member, role restrictions (a member cannot see manager pages), forgot/reset password, 2FA login, light/dark toggle.
- Tests run against a throw-away backend started with `MONGO_URI=mock` (in-memory database) and a **fake AI** switch that only works in that mock mode, so no keys, no cost, no flakiness from the network.
- GitHub Actions workflow runs them on every push **[verify]** free minutes for your repo type.

## 6.3 Playwright in plain words
Today I check the app by driving a browser by hand each time. Playwright makes that permanent: the same clicks and checks are saved as test files in the repo. One command (`npx playwright test`) opens a real headless Chrome, registers a user, logs in, creates a meeting, clicks buttons and checks the screen shows the right thing, then prints pass or fail. The existing 243 backend tests prove the server rules; Playwright proves the *screens* still work together with it. It is free and open source (it downloads its own browsers, about 150 MB). The benefit for a portfolio: a green "tests" badge and proof that the whole app, not just the API, is tested.

## 6.4 Assumptions made (change any you disagree with before step 1)
1. Unverified accounts can still use the app, but receive no email.
2. 2FA is optional per user (not forced), with recovery codes.
3. A Google-only account has no password until it uses "Forgot password".
4. The light theme follows the device by default; the toggle overrides it.
5. Audio is limited to 25 MB per file; longer meetings use the in-browser recorder or lower-quality audio.
6. If the Meet spike fails, step 6 is dropped rather than replaced by a paid route.

## 6.5 What stays your job
Create the Google Cloud project and OAuth client (steps 3 and 6), add the environment variables listed above on Render and Vercel, and do the final manual test. Google sign-in and the Calendar link cannot be fully automated because they need a real Google login; I will test the signature checking, linking rules and token handling with locally generated keys, and you will do the one real click-through.

## 6.6 Build log: Phase 8, step 1: email verification (done)
- **Rule:** the app only emails verified addresses. Applies to notifications, meeting invites (`.ics`), the weekly digest, and to the person who invites others (an unverified account cannot send invitation emails, so nobody can use the app to mail strangers). Exceptions on purpose: the verification mail itself and password-reset mail (they are how you prove the address; a completed reset also verifies the account).
- **Flow:** register -> link `/verify?token=...` (hashed, single use, 24 h). Banner on every page until confirmed, with Resend (1 per minute). Unverified users can still use the whole app. Invite-link sign-ups are verified instantly (the link proved the address).
- **Existing accounts:** no `email_verified` field means verified, so no migration was needed and nobody was locked out. `email_verified: false` is only written for new sign-ups.
- **When it applies:** only when email can really be delivered (Gmail/Brevo configured) or `DEV_LOG_EMAILS=1`; otherwise everyone is verified on sign-up. `REQUIRE_EMAIL_VERIFICATION=0` switches it off.
- **Tests:** 266 backend tests; six rules were broken on purpose and every break was caught. Browser run: register through the form, banner, blocked invite (403), resend cooldown (429), confirm via the link, banner gone, invite now works (201), link cannot be reused.
- **Next:** step 2, two-factor login (TOTP).

## 6.7 Build log: Phase 8, step 2: two-step login with an authenticator app (done)
- **Standard:** TOTP (RFC 6238), 6 digits, 30 s, written with the standard library only. Checked against the official RFC 4226 / 6238 test vectors, and in the browser test the codes were produced by a second, independent implementation (JavaScript) and accepted by the Python server.
- **Setup (Profile):** password -> QR code (drawn in the browser by `qrcode.react`, ISC licence) plus the key to type by hand -> enter a code -> 10 recovery codes shown once (copy / download, and "I saved them" must be ticked). Turning it on or off signs out every other device.
- **Sign-in:** a correct password with 2FA on gives NO session, only a `challenge`: a random id stored in the database (not a token, so it can never be used as one; tokens tagged with a `purpose` are also refused by the session check). Second step accepts the current code +-1 step, or a recovery code. Each code works once (replay protection), a challenge allows 5 tries and lives 5 minutes, and an account has at most 10 wrong codes per 15 minutes in total, so starting new challenges cannot brute-force 6 digits.
- **Secrets at rest:** the TOTP secret is encrypted with Fernet using `DATA_ENCRYPTION_KEY` (or a key derived from `JWT_SECRET`); recovery codes are stored only as keyed hashes. A wrong password never reveals whether 2FA is on.
- **Lost phone:** an Owner/Admin can reset a teammate's 2FA from the Team page (same hierarchy as removing someone; the person is notified and signed out). For the person running the server, `python scripts/reset_2fa.py <email>`.
- **Password reset does not bypass 2FA.** Sign-in with Google (step 3) will rely on Google's own two-step verification.
- **Tests:** 319 backend tests. Ten rules were broken on purpose; three of those did NOT fail the tests at first: two were "equivalent mutants" (MongoDB's `modified_count` already blocked replay and reuse, a second layer), and one revealed a weak test (a forged token was refused for the wrong reason, a missing `iat`, not the purpose tag). The test was fixed and the stronger mutations are all caught now.
- **Next:** step 3, Google sign-in (needs a Google Cloud OAuth client from you).

## 6.8 Build log: Phase 8, step 3: Google sign-in (done)
- **How it works:** the browser gets a Google ID token (Google's own button); `POST /auth/google` verifies the RS256 signature with Google's published keys (PyJWT's JWKS client, no new library), our audience, Google as issuer, expiry, and `email_verified`. The algorithm is pinned to RS256 (forged HS256 and "none" tokens are refused). The feature is off, and the button hidden, until `GOOGLE_CLIENT_ID` / `VITE_GOOGLE_CLIENT_ID` are set.
- **Account matching:** stable Google `sub` first, then verified email. A person with a confirmed password account is linked and keeps their password. **Pre-hijack defence:** if the existing account was never confirmed (someone may have registered the victim's address), signing in with Google deletes that password, ends every old session, wipes any 2FA set on it and revokes pending reset links. One email cannot be claimed by two different Google accounts (409).
- **App 2FA is honoured:** if the account turned two-step verification on, Google sign-in still asks for the code (a change from the plan, which first said Google would be trusted alone).
- **Invites:** a new Google user with a matching invite joins the team directly (no stray personal workspace); a mismatched or expired invite creates nothing.
- **Accounts without a password** (Google-only): password login is a clean 401 (this crashed before the helper `password_matches`), Profile offers "Create a password" with no current-password field, and 2FA setup and account deletion say "Create a password first". Forgot-password also gives them one.
- **Tests:** 352 backend tests using locally generated RSA keys as a stand-in for Google; 11 rules were broken on purpose and all were caught. Browser run (Google's script replaced by a stub that sends a real signed token): new user, create password, same account again, token for another app refused, existing account linked, 2FA still asked, invite via Google, wrong-address invite refused, button hidden without a client id.
- **What this does NOT prove:** the real Google button and a real Google login. That needs your OAuth client; it is part of your final manual test.
- **Test-only backdoor, guarded:** `GOOGLE_TEST_JWKS_FILE` swaps Google's keys for a local file, but only when `MONGO_URI=mock` (the in-memory database), so it cannot be switched on in a real deployment.
- **Two things I learned about my own test tooling:** `page.evaluate` runs in a separate JavaScript world from the page, so values must be passed through the DOM; and a long-running mock backend keeps state between runs (restart it).
- **Next:** step 4, PDF transcripts.

## 6.9 Build log: Phase 8, step 4: PDF transcripts (done)
- **What it does:** `.pdf` joins `.txt .md .vtt .srt .docx` in `/upload/notes`, the New Meeting page and the "after the meeting" panel. Text is extracted page by page with `pypdf` 7.2.0 (BSD licence, pure Python, pinned in `requirements.txt`).
- **Refused with a readable reason:** not a PDF (the `%PDF-` header must appear in the first 1,024 bytes, as the spec allows), password-protected (a PDF that is only locked against editing, with an empty user password, still opens), scanned / image-only (no OCR: it would need a paid or heavy tool), more than 200 pages, more than 1,000,000 characters, damaged or unreadable (any parser failure becomes a clean 400, never a 500 or a stack trace).
- **Hostile-file defences:** the 2 MB upload limit; pypdf's own ceilings lowered while we read (8 MB per decoded stream, 32 MB of decoding work, 5,000 page-tree entries, 2,000 annotations per page) through pypdf's request-scoped `apply_configuration`; a 10 second hard stop (an alarm signal in a server worker, plus a per-page clock check where alarms are unavailable, such as the threaded dev server). `/upload/notes` also had NO rate limit; it now allows 20 uploads a minute per person.
- **A real mistake caught by the tests, twice:** (1) my first attempt set pypdf's old module-level constants; pypdf 7 removed them and then raised an error on EVERY PDF, so nothing could be read. (2) My second attempt set values on `Configuration` itself, which pypdf silently ignores (its configuration is an immutable per-request object), so the "lower" limits did nothing. A measurement in a fresh process proved it: a 39 KB PDF that inflates to 40 MB took 10 s and about 660 MB of memory (the free Render server has 512 MB). With `apply_configuration` the same file is refused in 0.09 s using about 54 MB. A test now checks that the limits are in force while reading and restored afterwards.
- **Tests:** 375 backend tests. Nine rules were broken on purpose (limits not applied, page cap, password detection, hard time limit, per-page deadline, header check, scanned detection, catch-all error handling, upload rate limit) and every break was caught. Browser run: a normal PDF fills the box and title and produces a real AI meeting; scanned, locked, fake-named and bomb PDFs are refused with messages in 0-0.1 s; a scheduled meeting accepts the PDF as its transcript.
- **Known limits:** text order follows the file's internal order, so multi-column layouts can read oddly; no OCR; tables become plain text.
- **Next:** step 5, audio to notes (Groq speech-to-text; its free-tier rate limits are still unverified).
- **An intermittent local build hang (cause NOT proven):** later the same day `vite build` sat on "transforming..." again (about 10 attempts in a row, also from a clean copy in `/tmp`, also calling `node` directly, and with Tailwind's native threads idle in a stack sample), then started working again by itself (6 of 6 attempts at 1.8 s), with no code change. My first guess (Tailwind's thread count) was DISPROVED by a control run with 8 threads, so no workaround was added. What is known: during the bad period macOS's iCloud processes (`cloudd`, `fileproviderd`) were busy, and the project, including `node_modules` with its native `.node` files, lives in the iCloud-synced `Documents` folder; earlier the Python virtual environment was also slow for the same reason. Recommendation: move the project out of iCloud Drive (for example to `~/dev/AI_meeting_tracker`), which also protects the `.git` folder from sync conflicts. A clean server (Vercel, GitHub Actions) does not have this setup.

## 6.10 Build log: Phase 8, step 5: audio to notes (done)
- **What it does:** on the New Meeting page and on a scheduled meeting's "after the meeting" box there is now an "Audio to notes" panel: **Record** (browser microphone) or **Upload audio** (mp3, m4a, wav, webm, ogg, flac, mp4, mpeg, mpga; up to 25 MB), with a language choice (auto-detect, English, Hindi). The speech becomes text in the notes box (appended after anything already there) so a person fixes names and numbers BEFORE the AI analyses it.
- **Groq facts used (from Groq's own docs, read for this step):** endpoint `/openai/v1/audio/transcriptions` (called through the Groq SDK already installed, so no header guessing); models `whisper-large-v3-turbo` (default, cheaper and faster) and `whisper-large-v3`; accepted types flac, mp3, mp4, mpeg, mpga, m4a, ogg, wav, webm; 25 MB on the free tier; Groq downsamples to 16 kHz mono and bills at least 10 s per request. The rate-limit table in the docs (20 requests/min, 2K/day, 7.2K audio seconds/hour, 28.8K audio seconds/day) is labelled as the Developer plan's base limits, and exact free-plan figures are only in the Groq console (**[verify] there**). Groq's limits are per organisation, i.e. shared by everybody using this app's one key.
- **Protecting that shared quota:** 6 audio uploads per hour per person, a daily allowance per workspace (2 h) and for the whole app (6 h, below the 8 h figure seen), counted from the duration Groq reports (or, if missing, estimated on the high side). A failed or silent request is not charged. Groq's own rate-limit answer becomes "the speech service is busy, try again in a minute".
- **Safety of the upload:** the file name and the browser's content type are not trusted; the first bytes must match a real audio container (a text file or program renamed `.mp3` is refused); the name sent to Groq is our own (`audio.wav`), not the user's; manager-and-above only; the body-size allowance is raised for this ONE route (25 MB + form overhead) while every other route keeps its 3 MB cap; Groq errors (including authentication problems) never show their details to the user. Honest note: the web framework keeps a big upload in a temporary file while the request runs, so it is "not stored", not "never on disk".
- **Recording in the browser:** `MediaRecorder` at 24 kbps Opus, about 11 MB per hour, so a normal meeting fits under 25 MB; stops by itself at one hour or before the size limit; microphone refusal and "no microphone" give readable messages; a recording over 25 MB or a file over 25 MB is refused in the browser before anything is uploaded.
- **Bugs the browser test found in MY code:** the component's "was the page left?" flag was switched on by React's dev-mode double mount and never switched off, so a finished transcript was silently thrown away (the server had answered 200 with real text). Fixed by resetting it on every mount.
- **Test-tool limits I hit (not app bugs):** adding an init script makes this browser tool block localhost requests (Chrome's local-network check), so the fake microphone is injected as a `<script>` tag instead; a headless browser has no microphone, so recording was tested with a stand-in recorder that returns real speech audio; and the tool cannot read multipart bodies directly, so the language and file name were verified by intercepting the request.
- **Tests:** 424 backend tests; 13 rules were broken on purpose and all are caught (one first needed a sharper test). Browser run with REAL Groq: a spoken file made with the Mac's `say` command was transcribed correctly in about 1 s ("We decided to launch the beta on Friday. Mia will finish the onboarding flow by the 18th of December."); recording (stand-in recorder) appended a second paragraph; a renamed text file was refused by the server; a 26 MB file was refused in the browser without any request; microphone-denied showed its message; the transcript then produced a real meeting through the AI; the box also appears on a scheduled meeting.
- **Not verified:** a real microphone and a real long meeting; Groq's free-plan limits (see above); Render's own request time limit for slow transcriptions (**[verify]**; gunicorn here allows 120 s and the Groq call is capped at 100 s).
- **Next:** step 6, Google Meet link made automatically (starts with a spike to see if a personal Gmail can create Meet links).

## 6.11 Build log: Phase 8, step 6: Google Meet link made automatically (done)
- **Spike first, as planned: YES.** A real personal Gmail account created a Meet link through the Calendar API (checked with `backend/scripts/meet_spike.py` and Google's OAuth Playground; the test event was deleted again). Without that answer the whole step would have been wasted.
- **How it works:** "Connect Google Calendar" (Profile, managers and above) runs the OAuth authorisation-code flow on the SERVER: scope `calendar.events` only, `access_type=offline`, a one-time `state` bound to the user (CSRF) and PKCE. The refresh token is stored encrypted (Fernet) and never leaves the server. Scheduling gets a tick-box; the server creates an event on the organiser's primary calendar with `conferenceData.createRequest` (type `hangoutsMeet`), `sendUpdates=none` and NO guests, waits briefly for the link (Google makes it asynchronously), stores it in `meet_link`, and the app's normal emails and `.ics` carry it.
- **A Google problem never blocks a meeting:** failed, slow, refused or expired -> HTTP 201, meeting scheduled without a link, `meet_error` explains why (toast in the app). An event that came back without a link is deleted again. An expired/revoked permission turns the card into "Reconnect needed".
- **Who may touch the Google event:** only the organiser (their calendar holds it). A reschedule, cancel or delete by another manager does NOT call Google (the event stays; the link in the app is still right). Reschedule shows a warning if the sync failed.
- **Repeating series:** one event creates one link that all occurrences share; that anchor event is left alone, so cancelling one meeting can never break the link of the others (it stays on the organiser's calendar as the link's home).
- **Callback safety:** the browser lands on a fixed page with a fixed word (`connected`, `denied`, `scope`, `error`); nothing from the query string is reflected; the state is single use and expires in 10 minutes; a missing calendar permission (box unticked) or a missing refresh token stores nothing. Disconnect and account deletion revoke the permission at Google.
- **Tests:** 479 backend tests (47 for this feature, with a fake Google that records every call). Seventeen rules were broken on purpose; all are caught after two fixes: one mutation was malformed, and "another manager may delete the organiser's event" first slipped through because the other manager had no token (a second layer), so the test now connects them too. Browser run (real app and database logic, only Google's network calls faked): consent request had the right scope, offline access, `prompt=consent` and PKCE; connect shows "Connected as ..."; the tick-box disables the link field; the meeting shows "Google Meet" and a working Join link; the event sent to Google had a Meet request, `sendUpdates=none` and no guests; reschedule sent a PATCH, cancel a DELETE; a Google failure still scheduled the meeting with a clear warning and no Join button; disconnect revoked; a refused consent gave a calm message.
- **What I could NOT test:** the real Google consent screen and a real Meet link through the app. That needs your OAuth client with the Calendar API enabled, the scope added, the redirect URI and the client secret in `backend/.env`; it is part of your final manual test.
- **Security incident during setup (worth knowing):** a masking command of mine printed the client secret because it was on a line with no `KEY=` (the masking only handled `KEY=value`). Nothing used it, but it has appeared in this conversation, so reset it in Google Cloud (Clients > your client > reset secret) and store the new one as `GOOGLE_CLIENT_SECRET=...`. Also remove the `GOOGLE_ACCESS_TOKEN` line you added (it expires in about an hour and is no longer needed).
- **Known limits:** guests who are outside your Google organisation may need the host to admit them in Meet; Google's testing mode can expire the permission after about 7 days **[verify]**; the event title and agenda are copied to the organiser's Google Calendar, which is the point but worth knowing.
- **Next:** step 7, light theme.

## 6.12 Build log: Phase 8, step 7: light theme (done)
- **How:** Tailwind v4 colours are CSS variables, so `html.light` in `index.css` remaps them once instead of touching ~40 files: emerald 50-200 (light text on dark) become dark ink, emerald 300 becomes a deep green (`#18794e`, 5.5:1), red/amber/rose/sky/violet/orange 100-400 become darker shades, and `white`/`black` (used as translucent overlays like `bg-white/5`) become a dark-ink tint. The shadcn variables, glass cards, inputs, skeletons and cursor effects have light versions too. A few hard-coded colours (sidebar/header/pop-up panels, chart tracks, the red button's white text) became variables or fixed values.
- **Toggle:** a button in the header cycles **device -> light -> dark**. Default is "device" (follows the OS, and switches live when the OS does). The choice is saved in `localStorage` (`theme`). A tiny script in `index.html` sets the class before the first paint, so there is no dark flash on load. Logic in `src/lib/theme.js`, button in `components/ThemeToggle.jsx`.
- **Faint text:** text like `text-emerald-100/40` is fine as light-on-dark but too weak as dark-on-light, so in light mode every alpha'd emerald-100 text is raised to 74% (inside the `utilities` layer with `:where()`, so hover states still win).
- **Checked by measurement, not by eye** (screenshots do not work on this machine): a script walked every text element on 11 pages + a meeting page + the bell dropdown + the command palette, composited each background up its ancestors, tested gradient buttons against every colour stop, and applied WCAG (4.5:1, 3:1 for large text). Before the fix: 15-36 failures per page. After: **0 on every page**. The only leftover hits were checker false positives (verified by reading the real computed colours).
- **Not done / for your eyes in the final test:** the final judgement of how it looks (spacing of shadows, how the gradients feel); the login page is untouched (it already has its own light design). The dark theme has a few older low-contrast spots (the 40% faint text, about 3.5:1) that were there before; not changed.
- **Caveat:** `vite build` could not be re-run at the end: this iCloud-synced folder stalled (the same stall that made earlier builds hang, and git itself printed "mmap failed: Operation timed out"). The dev server compiled and served everything fine.

## 6.13 Final check before manual testing (bugs found and fixed)
How: the whole backend test-suite, then a **fuzz run**: every route (69) was sent every field it might read (about 50 names) with 16 wrong values each (numbers, lists, objects, `{"$ne": null}`, 5000 characters, ...) and non-object bodies (`"x"`, `5`, `[1]`), as owner and as member; after each accepted change every read page was loaded to see if the stored data broke reading. Result before the fixes: **231 server errors (500)**; after: **0**.
- **A body that is not a JSON object** (`"x"`, `5`, `[1]`) gave a 500 on ~25 routes, including public ones (login, register, forgot password). Fixed once in `utils/payload.py` (`json_body()`, `text()`, `raw_text()`), used by all routes.
- **A number/list/object where text was expected** (name, email, notes, question, task, token, password...) gave a 500. `text()` treats anything that is not a string as empty, so the normal "... is required" message appears.
- **Passwords longer than 72 bytes gave a 500 on register, login, change password and reset** (bcrypt 5 refuses them). Now: setting one gives "Password is too long (at most 72 bytes)", trying one at login is just "Invalid email or password". Bytes, not letters: 36 accented letters = 72 bytes.
- **Meeting edit could store a list/object as title, notes, summary or type**, which broke Ask-AI (500) and could break the page. Now they must be text (and have length limits).
- **Creating an action with a bad `assignee_id`, `role` or comment `mentions`** (list/object) gave a 500. Fixed. `deadline`, `owner`, `task` must be text; an action's `meeting_id` must be a meeting of YOUR workspace (before, any made-up text was accepted).
- **Proof the tests are real:** `tests/test_robustness.py` (161 tests). With the old route code 129 of them fail, with the fix all pass.
- **Frontend:** `vite build` OK (4 s); ESLint: 20 messages, none a behaviour bug (unused variables, React-compiler hints, one false positive from react-hook-form). Real-browser pass: owner and member, light and dark, 14 pages each (meeting detail, repeating series, 404 page): no blank page, no "undefined/NaN/[object Object]", no failed request from our app.
- **Environment finding (important for you):** the project folder is in iCloud Drive, which had turned ~18,000 of the 19,000 `node_modules` files into "online only" placeholders. That is what made `vite build`, ESLint and pytest hang or time out, in this and earlier sessions. In a normal folder the same build takes 4 s. **Move the project out of Documents (for example to `~/Projects/`) before you keep working.**

## 6.14 Redesign after sign-in (clean, professional, animated)
Reference: a premium dark dashboard (one big hero card, glass tiles). Ideas taken, nothing copied.
- **The sidebar stays** (first attempt replaced it with a top pill bar; you asked for the sidebar back, so it is back exactly as it was: same links, role badge, Sign out). What is new: the highlight now **slides** from link to link, and the links glide in once on first load.
- **Persistent layout (the real animation fix):** before, every page built its own sidebar + header, so on every click they vanished and re-appeared and all animations restarted. Now `Layout/AppShell.jsx` sits above the pages (routes in `App.jsx`), so only the content changes. Verified in a real browser: after navigating, the sidebar and header are the SAME DOM elements, the highlight was caught mid-slide, the page scrolls back to the top, and on a phone the drawer closes itself after you pick a page.
- **Entrance animations wait for the screen:** cards further down used to finish animating while out of sight. Now they are paused until they scroll into view (IntersectionObserver), late ones start with no stagger delay, and reduced-motion shows everything at once. Checked: below-fold cards paused and hidden at first, none stuck hidden after scrolling the whole page.
- **Native cursor is back.** The custom dot + trailing ring hid the real pointer and lagged behind it; removed. What remains: a soft spotlight that follows the pointer (and stops its animation loop when idle) and a spotlight inside cards.
- **Other motion:** springier easing, shorter stagger, counters, ring/bars drawing in, pulsing live dot, slow turning rings and an occasional sheen on the hero card, hover lifts, a completed task collapses smoothly (height + fade), login transition shortened (1.25 s -> 1.0 s). `prefers-reduced-motion` switches it all off. Frame pacing while scrolling in a headless browser: 16.7 ms median, 0 frames over 50 ms.
- **Look:** clean sans-serif headings, quieter surfaces, a slowly drifting aurora background, a colour-per-person avatar (`components/Avatar.jsx`).
- **Dashboard rebuilt around what matters:** big **Next meeting** card (live countdown, attendees, Join), completion ring, four KPI tiles (overdue glows red when something is late), compact **task list** (tick the circle to mark done), **Up next** with date blocks, weekly bars, workload with avatars, focus-this-week. Recent meetings shows only held meetings (upcoming ones appeared twice before). Friendly empty states for new users and skeletons while loading.
- **Bug found while doing it:** on the old dashboard every action card showed "Unassigned" (the dashboard never passed the member list to the card, so the dropdown had one option; changing it there could have un-assigned the task). The new compact list does not have that problem.
- **Checked by looking, not guessing:** screenshots of every page in dark and light at 1440 px, the dashboard at 390 px, a new user's empty dashboard. Contrast script: 0 failing texts in dark; in light only a false positive (today's date circle is white on rgb(22,122,80), 5.3:1). The faintest dark texts (3.5-4.2:1) were lifted to 4.5:1. Overflow script: 4 widths x 8 pages, no sideways scroll.
- **Known tool quirk (not an app bug):** a full-page screenshot of a page taller than the browser window makes the headless browser resize, and for that moment the sidebar links are not painted. With the window as tall as the page they all show. In a real browser they are always there (checked in the DOM: right colour, on top, opacity 1).
- **Not done:** how the motion FEELS can only be judged by you (I can check that it runs, when, and how smoothly, not watch it). Pages other than the dashboard keep their own layouts and only picked up the shell, fonts and surfaces.
