# Rawi: backend

The Rawi website backend has three portals: **organisers** (festival committee), **businesses** (farms, craft makers, guides) and **young creators** (students). There are also public pages for storefronts, guardian consent and certificate verification.

The stack is FastAPI, PostgreSQL 16 (local Docker or Supabase), SQLAlchemy 2 and Alembic. The pages in `/web` are a throwaway UI that only exercises the API.

- API docs (Swagger): http://localhost:8000/docs
- Throwaway UI: http://localhost:8000

---

## 1. Set it up (team with Supabase)

The whole team shares **one Supabase database**. Each person runs the API on their own computer with Docker, and it connects to that shared database.

Windows commands are shown first. On Mac/Linux, use the `make` version in brackets, e.g. `.\tasks.ps1 up` (`make up`). Run every command from the project folder (the one with this README, e.g. `TATWEER` after `git clone https://github.com/Marwakhot/TATWEER`): on Windows in **PowerShell** (in File Explorer, open the folder, type `powershell` in the address bar and press Enter), on Mac/Linux in Terminal.

### Step 1: install Docker (everyone, once)

Install **Docker Desktop** (https://www.docker.com/products/docker-desktop/) and start it. Wait until it says it's running. You don't need Python or Postgres on your computer.

### Step 2: create the Supabase database (ONE person, once)

1. In Supabase, click **New project**.
   - For the **database password**, use only letters and numbers. Symbols like `@ # / :` break the connection string.
   - Wait a minute or two for the project to finish setting up.
2. Click **Connect** at the top of the project page, then choose **Session pooler**. Don't use "Direct connection": it needs IPv6, which Docker often doesn't have.
3. Copy the connection string. It looks like:
   ```
   postgresql://postgres.abcdefgh:[YOUR-PASSWORD]@aws-0-eu-central-1.pooler.supabase.com:5432/postgres
   ```
4. Turn it into the line Rawi needs, with three changes:
   - `postgresql://` becomes **`postgresql+psycopg://`**,
   - `[YOUR-PASSWORD]` becomes your real password (no brackets),
   - **`?sslmode=require`** is added at the end.
   ```
   DATABASE_URL=postgresql+psycopg://postgres.abcdefgh:MyPassword123@aws-0-eu-central-1.pooler.supabase.com:5432/postgres?sslmode=require
   ```
5. Send this line to your teammates **privately** (a direct message, not a public channel and not GitHub). It contains the database password.

### Step 3: create your `.env` file (everyone)

1. Run `.\tasks.ps1 env` (`make env`). This creates a `.env` file with a random secret in it.
2. Open `.env` in any text editor and replace the `DATABASE_URL=...` line with the line from step 2. Save it.

`.env` is private and is never committed to git. Everyone has their own.

### Step 4: create the tables and demo data (ONE person, once)

```
.\tasks.ps1 migrate      (make migrate)
.\tasks.ps1 seed         (make seed)
```

The first run downloads and builds things, so it can take a few minutes. `seed` prints the demo logins at the end.

Only do this once for the whole team. If `seed` says *"Database already has data"*, someone already did it and you can skip this step.

### Step 5: start it (everyone)

```
.\tasks.ps1 up           (make up)
```

Open **http://localhost:8000** and log in as `organiser@rawi.test` with password `demo1234` (other logins in section 2). Interactive API docs are at http://localhost:8000/docs.

To stop it, run `.\tasks.ps1 down` (`make down`). Next time, just run step 5 again.

### All commands

| Command (Windows) | Mac / Linux | What it does |
|---|---|---|
| `.\tasks.ps1 env` | `make env` | Creates `.env` (only if it doesn't exist) |
| `.\tasks.ps1 up` | `make up` | Builds and starts the API at http://localhost:8000 |
| `.\tasks.ps1 down` | `make down` | Stops it |
| `.\tasks.ps1 migrate` | `make migrate` | Creates or updates the tables (safe to re-run) |
| `.\tasks.ps1 seed` | `make seed` | Loads demo data into an empty database |
| `.\tasks.ps1 logs` | `make logs` | Shows the API logs. Notifications (e.g. guardian consent links) are printed here, since nothing is really sent. |
| `.\tasks.ps1 test` | `make test` | Runs the tests. They always use a separate local test database, never Supabase. |
| `.\tasks.ps1 demo` | `make demo` | Runs the whole demo story through the API (see section 3). It changes the demo data. |
| `.\tasks.ps1 reset` | `make reset` | ⚠️ **Deletes everything** and reloads the demo data. On Supabase this wipes the data for the whole team, so it asks you to type `WIPE` first. |

### If something goes wrong

| Problem | Fix |
|---|---|
| *"running scripts is disabled on this system"* | Run `Set-ExecutionPolicy -Scope Process Bypass` in that PowerShell window, then try again. |
| *"docker: command not found"* or *"cannot connect to the Docker daemon"* | Start Docker Desktop and wait until it's running. |
| *"password authentication failed"* | Wrong password in `DATABASE_URL`, or `[YOUR-PASSWORD]` still in it. You can reset the password in Supabase under Project Settings → Database. |
| *"could not translate host name"* / *"Network is unreachable"* | You copied the "Direct connection" string. Use the **Session pooler** one (step 2). |
| *"Tenant or user not found"* | The user part must be `postgres.<project-ref>` exactly as Supabase shows it for the pooler. |
| *"port is already allocated"* (8000) | Something else is using port 8000. Stop it, or run `.\tasks.ps1 down` first. |
| Login works but pages look empty | Nobody has run step 4 yet (`migrate`, then `seed`). |

### Working without Supabase (optional)

To run everything on your own computer only, skip step 2 and leave the `DATABASE_URL` that `env` created (it points at a local database in Docker). Then run:

```
.\tasks.ps1 env
.\tasks.ps1 up
.\tasks.ps1 reset
```

### Good to know

- **Supabase is locked down.** The migrations turn on Row Level Security for every table, with no policies, and remove access for Supabase's `anon` and `authenticated` roles. Supabase's auto-generated API and its anon key can read nothing. Everything goes through this API, which does its own login and permission checks.
- **Uploaded images and documents** are stored by the API on the computer running it (a Docker volume), not in Supabase. So a file uploaded on one teammate's computer won't show on another's. When you deploy, give the API server a persistent disk.
- **Deploying behind https:** set `APP_BASE_URL=https://your-domain` in `.env`. Links in consent messages, share links and certificate links then use that domain, and cookies are marked secure.

---

## 2. Demo logins

The password for every account is **`demo1234`**. All seed data is fictional.

| Role | Email | Notes |
|---|---|---|
| Organiser | `organiser@rawi.test` | also `organiser2@rawi.test` (Arabic UI preference) |
| Business | `farm@rawi.test` | Nakheel Al Waha Farm: products, a stall with a QR code, gigs, events, orders |
| Business | `biz02@rawi.test` … `biz12@rawi.test` | farms, a craft workshop, 2 tour guides and more |
| Student (adult) | `student@rawi.test` | collaborations, codes, earnings, verified hours, a certificate; **Youth Ambassador for Liwa** |
| Student (under 18) | `minor@rawi.test` | approved guardian consent; the minor safeguarding rules apply; interning at the farm now |
| Pending approval | `pending-biz1@rawi.test`, `pending-biz2@rawi.test` | businesses waiting for the organiser |
| Pending approval | `stu14@rawi.test`, `stu15@rawi.test` | adult students waiting for the organiser |
| Pending approval | `stu08@rawi.test` | a minor whose guardian consent is still pending, so the organiser can't approve them yet |

A certificate to verify is at http://localhost:8000/verify/RAWI-DEMO-CERT, and a completed internship at http://localhost:8000/verify/RAWI-DEMO-INTERN.

**A visitor with a discount:** with `DEMO_MODE=true` in `.env`, open http://localhost:8000/demo/passport. It puts the seeded demo visitor's passport in your browser (7 stamps: Explorer, 10% off) and opens the calendar. Without it you're a new visitor with no stamps. Leave `DEMO_MODE` off anywhere real.

**Internships and Youth Ambassadors in the seed:** the farm has two open internships funded by the committee (Sara is interning on one, with logged hours; Hessa has applied), Umm Saif Kitchen has one waiting for the organiser's approval, and Shamma has completed a Sadu marketing internship. Mariam (`student@rawi.test`) is Youth Ambassador for Liwa and has endorsed Sara and Hessa; Omar is ambassador for Ruwais.

---

## 3. Demo script

This is the full loop: **organiser approves → business posts a gig → student applies → story session → deliverable approved → order through the creator code → earnings marked paid → dashboard updates.**

**Automated:** run `.\tasks.ps1 demo` (`make demo`) on freshly seeded data. This runs every step below through the real API and prints what happened, ending with the dashboard numbers before and after.

**By hand in the browser** (on freshly seeded data; use a private window per account, or log out between steps):

1. **Organiser approves a student.** Log in as `organiser@rawi.test` and open **Approvals**. Approve `stu14@rawi.test` (Fatima). Then try `stu08@rawi.test`: it's refused with *"guardian consent required"*.
   - Before you start, note these on the **Dashboard** tab (overview section): *active students* and *youth earnings*.
2. **Business posts a gig.** Log in as `farm@rawi.test` and open **Gigs**.
   - Create a gig with skills `video`, fee 400 and commission 10, then click **Open**.
3. **Student applies.** Log in as `stu14@rawi.test` and open the **Gig board**. Filter on `video` and click **Apply**.
4. **Business accepts.** As the farm, open **Gigs → Applicants** and click **Accept**.
   - This creates the collaboration, the creator code and a message thread in one transaction.
   - Any other applicants are rejected automatically.
5. **Story session.** As the student, open **Collaborations** and schedule the session (public place, supervisor). Then **Submit notes** with heritage topics.
   - As the farm, open **Collaborations** and click **Confirm**.
   - The session completes and badges are awarded (`storyteller_1`, `heritage_*`).
6. **Deliverable.** As the student, submit an https post link. As the farm, click **Approve**. Approval creates:
   - the gig fee earning (owed),
   - a content post on the farm's public page,
   - a portfolio item.
7. **Order through the creator code.** As the student, open **Codes** and copy the share link (`/r/<CODE>`). Open it in a fresh private window and place an order on the storefront.
   - No code is typed: the `rawi_ref` cookie attributes the order.
   - As the farm, open **Orders** and click **Confirm**. A commission earning is created.
8. **Earnings marked paid.** As the organiser, open **Payments**, filter `owed`, select the student's earnings and mark them paid (funding source `committee`). The audit log records it.
   - A business can also mark its own earnings paid from its **Payments** tab.
9. **Dashboard updates.** Back on the **Dashboard** tab, *active students* has gone up by 1, and youth earnings paid have gone up by the fee plus the commission.

> **Dashboard note: current edition vs past edition.** The dashboard defaults to the **current** festival edition, and in the seed data that edition is happening now (its dates span today). Metrics defined as "after the festival ended" are therefore zero for it by definition: return visits and post-festival orders, and the return rate built from them.
>
> The seed puts rich after-festival data on the **past** edition. Pick it in the Dashboard tab's edition selector, or call `GET /api/v1/organiser/dashboard/returns?edition_id=<past edition id>`. It shows a return rate of about 28%, about 30 post-festival orders and the creator-code share. The visitor loop funnel (stamps → follows → orders) is populated for the current edition.

---

## 4. For the front-end build

- **Auth.**
  - `POST /api/v1/auth/login` returns `access_token` (a JWT valid for 15 minutes) and the user.
  - Keep the access token in memory and send it as `Authorization: Bearer …`.
  - The refresh token is set as an httpOnly `SameSite=Strict` cookie scoped to `/api/v1/auth`.
  - Call `POST /api/v1/auth/refresh` (no body) to get a new access token. Each refresh rotates the cookie, which is valid for 7 days.
  - Reusing an old refresh token revokes every session for that user.
  - `web/api.js` shows the whole pattern in about 70 lines.
- **Errors** are always `{"error": {"code": "SOME_CODE", "message": "…"}}`.
  - The message is localised (en/ar) from the user's `preferred_lang`, or `Accept-Language` when logged out.
  - Validation errors (422) add `details`.
  - Write UI logic against `code`, not `message`.
- **Lists** take `?page=&page_size=` (max 100) and return `{items, total, page, page_size}`.
- **Numbers.** Money, hours, percentages and ratios are **decimal strings** (`"300.00"`), never floats.
  - Datetimes are ISO 8601 UTC.
  - Day boundaries (e.g. "today", dashboard days) use Asia/Dubai.
- **Bilingual content** comes as `*_en` / `*_ar` pairs. At least one of each pair is required.
- **Statuses.** `pending` and `rejected` accounts can only use their profile, notifications and `POST /api/v1/me/resubmit` (after rejection). `GET /api/v1/me` shows `status` and the organiser's `status_note`.
- **Uploads.** `POST /api/v1/uploads` (multipart: `kind`=`image`|`private_doc`, `file`):
  - 5 MB limit; jpg, png or webp (private documents may also be pdf);
  - the type is checked from the file's bytes, and images are re-encoded with metadata stripped.
  - Images are public at `/uploads/…`.
  - Private documents (enrolment proof) are served from `/api/v1/files/{id}` to the owner and organisers only.
- **Stall QR.** `GET /api/v1/business/stalls/{id}/qr/current` returns the rotating token, `scan_url`, its PNG and `expires_in`. Poll it about every 5 seconds. The QR encodes `scan_url` (`{APP_BASE_URL}/s/{token}`), so a phone camera opens it on the website.
- **Visitors (no login).** The first scan or save gives the browser a signed `rawi_passport` cookie (anonymous passport holder). `GET /api/v1/public/producers`, `GET /api/v1/public/passport`, `POST`/`DELETE /api/v1/public/passport/saved/{business_id}`. Scanning a stall records a stamp and a follow; saving without scanning is a manual follow.
- **Public pages** to rebuild:
  - `/producers` (Meet the producers: directory, search by what they sell, the visitor's saved producers),
  - `/stories` (Stories of Al Dhafra: public heritage notes from story sessions; `GET /api/v1/public/stories`),
  - `/plan` (trip planner: dates, group with children's ages and older family members, interests, where they stay and a budget give a day-by-day plan from real events and producers open then; swap activities, share the plan as a link, book its events together; `GET /api/v1/public/planner`),
  - `/map` (the Al Dhafra map: producers and upcoming events as pins, filters by type, interest and dates, the visitor's businesses highlighted; `GET /api/v1/public/map`. This page alone loads Leaflet from unpkg with integrity hashes and OpenStreetMap tiles, and its security policy allows only those two hosts),
  - `/calendar` (What's on: year-round events at the visitor's own price, booking, their tickets; `GET /api/v1/public/calendar`),
  - `/youth` (Youth of Al Dhafra: Youth Ambassadors by first name and open internships; `GET /api/v1/public/youth`),
  - `/b/{business_id}` (storefront and order form),
  - `/s/{token}` (what the stall QR opens: stamps the visitor's passport, follows the producer, redirects to `/b/{id}`),
  - `/r/{code}` (sets the attribution cookie and redirects),
  - `/consent/{token}` (guardian decision),
  - `/verify/{code}` (certificate check).

---

## 5. What is enforced in the API

- **Roles and status.** Every portal router returns 403 `WRONG_ROLE` for the wrong role and 403 `ACCOUNT_NOT_ACTIVE` for pending or rejected accounts (except the profile endpoints).
  - Suspended accounts can't log in, and an account's status is re-checked on every request.
  - Organisers can't self-register.
- **Minors** (computed from date of birth, Asia/Dubai):
  - Guardian consent goes through a one-time link that expires in 7 days; only its hash is stored. An organiser can't approve a minor without approved consent.
  - Revoking consent returns the account to `pending` and withdraws open applications.
  - Story sessions must be in a public place with a named supervisor.
  - The guardian is notified (through the outbox) on collaboration acceptance, story session scheduling and volunteer approval.
  - Creator codes for minors don't contain their name.
- **Public heritage stories.** Story-session notes are public only when the session is completed, the student ticked `share_publicly` when submitting notes, the business hasn't hidden it (`hide_story` / `show_story`), and both accounts are active. Students appear by first name only, and contact details are removed with the under-18 rules for everyone.
- **Calendar and booking (visitors, no login).** `GET /api/v1/public/calendar` lists published events that haven't ended (filters: `from`, `to`, `type`, `area`, `interest`, `family`, `business_id`) with `your_price_aed` (the base price less the visitor's stamp-level discount), `seats_left`, `min_tier`/`locked` for events kept for a higher level, and `my_booking`. `POST /api/v1/public/events/{id}/bookings` (`party_size` 1–10, optional `name` for the host's list) returns a `TK-…` ticket code; the first booking creates the passport cookie. Rules: the event must be published and not started, the visitor's level must reach `min_tier`, one active booking per visitor per event, and party sizes can't exceed the places left (the event row is locked while booking). The price and discount are fixed at booking. Booking follows the host. `GET /api/v1/public/passport/bookings` lists the visitor's tickets; `POST …/passport/bookings/{id}/cancel` frees the places before the event starts. The host checks the code in **Events → Attendees**, which adds a stamp and turns the follow into a stamp follow.
- **Internships.** A business creates an internship (track: documenting, marketing, guiding, hosting or operations; a named supervisor; a stipend) as a draft and submits it. The organiser approves it and sets who funds the stipend (`committee`, `business` or `other`), or rejects it with a note. Students apply; the business accepts within the seats. Interns log hours (a date inside the internship, not in the future, at most 12 h); the business verifies each log. Completing needs verified hours: it records the stipend as an `owed` earning (type `stipend`, shown in Payments) and issues a `RAWI-…` code checked on `/verify`. Guardians of under-18 interns are told on acceptance and completion.
- **Youth Ambassadors.** The organiser appoints a student for an area (`GET /api/v1/organiser/ambassadors/candidates` ranks students by gigs, stories, volunteer hours and internships). An ambassador sees students and interns in their area (no contact details; interns with no log for a week are flagged), and endorses students from their area, never themselves. Businesses see endorsements on `GET /api/v1/business/students` and on internship applicants. Ending the role hides the endorsements.
- **Messages.** Contact details are redacted: phones (Western and Arabic-Indic digits, spaced or dashed), emails, @handles, wa.me / t.me / Instagram / Snapchat links, and numbers of 7+ digits written out in words.
  - For adults, only phones and emails are redacted.
  - Redactions are flagged on the message and written to the audit log.
- **Privacy.**
  - Businesses never receive a student's phone, email, date of birth, enrolment proof or guardian details; separate response schemas do this.
  - `qr_secret`, password hashes and token hashes never leave the server.
- **Reports.** 3 or more open reports flag a user in the organiser's queue. Nobody is ever suspended automatically.
- **Audit log.** Approvals, rejections, suspensions, consent changes, payment marking, report resolutions and redactions are all audited.
- **Money.**
  - Order totals are computed from database prices, never from the client.
  - A creator code is only honoured for its own business.
  - Confirming an order creates the commission; cancelling it voids any unpaid commission.
  - Acceptance, order confirmation, deliverable approval and check-in each run as one transaction.
- **Hardening.**
  - argon2 passwords.
  - Login lockout after 5 failures per email in 15 minutes, with uniform timing for unknown emails.
  - In-memory rate limits on login, register, refresh, orders, consent, verify and uploads.
  - Strict security headers and CSP (only `/docs` is looser).
  - CSV exports are protected against formula injection.
  - Row Level Security is enabled on every table.

---

## 6. Decisions not covered by the brief

These were either confirmed with the product owner or are small calls made during the build.

| Topic | Decision |
|---|---|
| Uploads | Local disk volume. Images are public; enrolment proof is private. 5 MB limit, jpg/png/webp/pdf, checked by content. |
| Refresh token | httpOnly cookie (also returned in the JSON body for non-browser clients) |
| Minimum student age | 13 |
| Accepting an applicant | Other pending applications and invitations for the gig are rejected automatically, and those students are notified |
| Editing a published event | Goes back to `pending` for re-approval |
| Rejected accounts | Can log in, see the organiser's note, edit their profile and resubmit |
| Business payouts | A business can mark its **own** creators' earnings paid; this is audited |
| Story session completion | Completes once the student has submitted notes **and** the business has confirmed, in either order |
| Gig deadlines | Gigs past their deadline are hidden from the board and can't be applied to |
| Repeat guardian request | Sending a new consent request replaces a pending one; the old link stops working |
| Certificates | A snapshot of all hours verified up to the issue time. Asking again without new hours returns the same certificate. The PDF is regenerated if it goes missing. |
| Creator codes | One per student and business, reused across gigs; it carries the latest gig's commission rate |

---

## 7. Layout and tests

```
app/
  main.py            app, error envelope, security headers, page routes, outbox worker
  config.py, db.py, errors.py, ratelimit.py, i18n/{en,ar}.json
  auth/              hashing, JWT, role/status dependencies
  models/            SQLAlchemy models (all of brief §5)
  schemas/           request/response models (separate per audience)
  services/          all business logic (routers only validate, call services, shape responses)
  routers/           auth, shared (threads/reports), files, public, organiser/, business/, creator/
alembic/             migrations (initial schema + RLS lockdown)
scripts/seed.py      demo data;  scripts/demo_flow.py  the end-to-end demo
tests/               pytest + httpx AsyncClient against a real Postgres (rawi_test)
web/                 throwaway UI
```

`.\tasks.ps1 test` (`make test`) runs the full suite. It covers:
- auth and permissions on every router;
- approvals and consent;
- QR rotation and tampering;
- the gig flow end to end, including the minor rules;
- attribution and commissions;
- redaction;
- privacy of business-facing student data;
- events and idempotent check-in;
- volunteering, certificates, verification and badge thresholds;
- dashboard numbers against hand-computed fixtures;
- RLS on every table, and a translation for every error code.
