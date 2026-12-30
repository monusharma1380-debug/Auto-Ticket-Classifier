# PRD: Auto-Ticket-Classifier v2

## Instructions for Cursor
- Read the whole repository before changing anything.
- Build one phase at a time. After each phase, list the changed files, explain them in simple words, say how to test, then **stop and wait**.
- Keep Flask, HTML, CSS and vanilla JavaScript. Do not switch to React or Next.js.
- Do not change or retrain the `.pkl` models.
- Never hard-code secrets. Use `.env` locally and environment variables in production.
- Do not invent features, numbers or claims in the UI.

## Goal
A portfolio-quality web app: users sign in, upload support tickets, get category, priority and routing team, see professional dashboards, and reopen past analyses.

## Phase 1: Fix the current app
- Render ticket text with `textContent`, never `innerHTML`.
- Return clear JSON errors (4xx) for: no file, wrong type, no text column, no rows, unreadable file. Show them in the UI.
- Skip empty text rows and report how many were skipped. Handle missing IDs.
- Load models using paths built from the file's location, not the working directory.
- Limit uploads to 4 MB and 2,000 rows.
- Resolve the merge markers in `README.md`.
- Remove unused packages; keep training-only packages in `requirements-train.txt`.
- Add `pytest` tests for the cases above.

## Phase 2: Sign-in
- Sign up, sign in, sign out with email and password.
- Flask-Login, Werkzeug password hashing, Flask-WTF CSRF protection (including the upload request).
- Secure, HttpOnly, SameSite cookies in production.
- All app pages require sign-in. The landing page stays public, with a "Try with sample data" demo that saves nothing.

## Phase 3: Saving data
- Neon Postgres via Flask-SQLAlchemy and `psycopg[binary]`. Use SQLite only for local development.
- `users`: id, email (unique), password_hash, created_at
- `analyses`: id, user_id, filename, total, skipped, created_at
- `tickets`: id, analysis_id, external_id, text, category, priority, route_to
- History page: open, delete, export CSV (protect against spreadsheet formula injection).
- Every query is filtered by the signed-in user. Test that one user cannot read another's data.

## Phase 4: Dashboards
Matplotlib (`Agg` backend) and Seaborn, returned as SVG, one shared dark/light theme, figures closed after use. Set `MPLCONFIGDIR=/tmp`.
- KPI cards: total, high priority %, top category, busiest team
- Donut: priority split
- Horizontal bar: tickets per category
- Heatmap: category × priority
- Stacked bar: team workload by priority
- Line: tickets analysed over time (by upload date)
- Each chart has a title, a one-line takeaway from real data, an empty state and a PNG download.

## Phase 5: UI/UX
- Dark-first design with light mode, one accent color, consistent spacing and type.
- Sidebar: Overview, New analysis, History, Account.
- Drag-and-drop upload, progress and loading skeletons, toast messages.
- Table with search, filter, sort, pagination and priority badges.
- Subtle motion (card entrance, count-up numbers); respect reduced-motion.
- Works on mobile; keyboard accessible.
- Remove the "confidence shown" claim from the landing page, unless real `predict_proba` scores are displayed and labelled as model estimates.

## Phase 6: Deploy on Vercel
- Flask on Vercel's Python runtime, database on Neon.
- Move static files to `public/` (Vercel does not use Flask's static folder) and make links work locally too.
- Environment variables: `SECRET_KEY`, `DATABASE_URL`.
- Write nothing to disk except `/tmp`.
- Update README with screenshots, live link, setup steps and known limitations.

## Done when
- A new user can sign up, upload, view charts, sign out, sign in and still see the history.
- Bad files never cause a 500 error.
- Tests pass and no secrets are in Git.
