---
name: job-me
description: "Interview-driven job search assistant and optional board scanner for L&D, customer education, and adjacent roles. Tier 1 works anywhere with no code (likes/dislikes criteria interview, paste-a-JD fit checker, targeted web search, and adaptable application tracking for Google Sheets, Excel, Notion, or Markdown). Tier 2 adds an optional standard-library Python scanner for public company job boards (Greenhouse, Ashby, Lever, Pinpoint, Rippling, and more) plus a local filterable HTML board. Use when someone says 'job-me', 'job scan', 'find me jobs', 'check job boards', or pastes a job posting to check fit."
---

# Job me

Helps you turn what you liked (and didn't) in past roles into a repeatable job search. You make every apply or skip decision; the AI handles the criteria interview, fit screening, optional board scanning, and tracker prep.

Two standalone tiers share the same criteria. Use Tier 1 by itself in any AI chat (Claude, ChatGPT, or Gemini) with no code, or add Tier 2 if you want to bulk-scan public company career boards locally with Python.

## Files

- `references/criteria-template.md`: starter template for your personal `criteria.md` and tracker columns
- `config.json`: optional title, location, and pay filters for the Tier 2 Python scanner
- `companies.csv`: optional list of company job-board API URLs for Tier 2 (starts with one placeholder row)
- `scripts/scan.py`: optional Tier 2 scanner (standard-library Python, no installs)
- `scripts/build_board.py`: optional Tier 2 script that turns `matches.csv` into a local filterable `board.html`

Keep your populated `criteria.md`, `companies.csv`, `matches.csv`, tracker, and `board.html` private.

## First run: criteria and setup interview

If `criteria.md` does not exist yet (or the user hasn't shared their criteria in this chat), run a short onboarding interview before searching or screening. Ask one focused batch of questions:

1. **What you like and don't like:** Think back over your past roles. Which tasks or environments energized you, and which ones do you never want to repeat? Which corners of L&D or adjacent work do you want to test out (for example: customer education, AI enablement, learning experience design, learning operations, or internal L&D)?
2. **Logistics and dealbreakers:** Remote only, hybrid (which cities?), or onsite? Which countries or states are you eligible to work in? Any pay floor, seniority band, or hard dealbreakers (such as quota-carrying sales enablement, heavy travel, or contract-only work)?
3. **How you want to track roles and applications:** Do you want to track discovered roles and submitted applications in **Google Sheets**, **Excel / CSV**, **Notion**, a **local Markdown table**, or the built-in **`board.html`**?
4. **How you want to find roles:**
   - **Paste-only (Tier 1, no code):** Bring links or job descriptions from communities, LinkedIn, or referrals and get a fast fit check.
   - **Web search (Tier 1, no code):** Run targeted web searches for fresh postings across Greenhouse, Ashby, and Workday.
   - **Local board scanner (Tier 2, optional Python):** Scan public company career-board APIs in bulk. Ask which boards or companies they want to watch. If they aren't sure, recommend starting with **Greenhouse + Ashby** (either by naming 10 to 30 target companies so you can look up their API URLs, or by pulling Greenhouse and Ashby rows from an open CC BY 4.0 directory like [StoreSignal's ATS job boards](https://github.com/storesignalhq/ats-job-boards)) paired with web search for **Workday** (which does not expose a simple public JSON feed).

Save their answers to `criteria.md` using `references/criteria-template.md` (or, in a web chat without local files, give them a clean `criteria.md` block to save or paste into future chats). If they chose Tier 2, update `config.json` (including `eligible_countries` to match the countries or regions they can work in, such as `["US"]`, `["CA"]`, `["UK"]`, or `["any"]`) and `companies.csv` to match their answers before scanning.

## Tier 1: no-code fit checker and web discovery

Works on its own with zero scripts.

### Screen a pasted job description or URL

When the user shares a job posting or URL:

1. **Verify it is live first.** If given a URL, open the employer's actual application page and confirm the matching title and an active Apply button or form. Treat search snippets and aggregators as discovery only. If the page is a 404, redirects to a generic careers page, or says the role is closed, flag it as `skip (gone YYYY-MM-DD)` and stop. If the user pasted job text **without a working URL**, still deliver a provisional fit scorecard clearly labeled **Status: Unverified (no live link checked)** and ask for the employer's live application URL before calling the role open or adding it to `Open`.
2. **Screen the duties, not just the title.** Check the actual day-to-day work against the user's likes, dislikes, and dealbreakers in `criteria.md` (for example, an "Enablement" title that is really sales coaching and quota attainment).
3. **Separate required from preferred qualifications.** Never invent experience the user does not have.
4. **Return a short scorecard:**
   - **Fit:** Strong / Decent / Stretch / Walk Away
   - **Why it fits:** up to 3 specific bullets tied to their background and likes
   - **Gaps or red flags:** up to 3 specific bullets (including pay, location, travel, or hidden duties)
   - **Recommendation:** Go / Go with effort / Skip
   - **Next step:** one concrete action

### Discover roles via web search (no scanner needed)

When the user asks to find roles without running Python:

1. Build targeted searches from their `criteria.md` role families and location rules across high-signal ATS domains (`site:boards.greenhouse.io`, `site:jobs.ashbyhq.com`, and `site:myworkdayjobs.com`).
2. Verify each candidate's live employer Apply page before recommending it.
3. Deduplicate against their tracker and skip any role that matches a previously recorded skip decision.
4. Present the strongest verified matches (at most 10 to 15 at a time) with company, title, location, listed pay (or "pay undisclosed"), live link, and a one-line fit note.

## Tier 2: optional local board scanner

Works on its own or alongside Tier 1 in any environment that can run Python with network access. Standard-library Python only; no installs or paid tools.

### Supported ATS platforms

- **Recommended defaults:** Greenhouse and Ashby (strongest signal for tech, SaaS, and remote L&D roles), supplemented with targeted web search for Workday.
- **Also supported by `scan.py`:** Lever, Pinpoint, Rippling, SmartRecruiters, Workable, Recruitee, Breezy, and Dover.
- **Not scanned by `scan.py`:** Workday, Oracle, Gem, Eightfold, Phenom, BambooHR, and LinkedIn (use Tier 1 web search or paste-a-JD for these).

### Building `companies.csv`

Users should never have to hand-write JSON API URLs. When they name target companies or industries, look up each company's ATS board slug and add rows using these URL formats:

- Greenhouse: `https://boards-api.greenhouse.io/v1/boards/<slug>/jobs?content=true`
- Ashby: `https://api.ashbyhq.com/posting-api/job-board/<slug>?includeCompensation=true`
- Lever: `https://api.lever.co/v0/postings/<slug>?mode=json`
- Pinpoint: `https://<slug>.pinpointhq.com/postings.json`

### Running a scan

1. Run `python3 job-me/scripts/scan.py` from the parent folder of `job-me/` (or `python3 scripts/scan.py` from inside `job-me/`).
   - Check `last_scan_report.json` before summarizing coverage. If interrupted, resume with `--resume`.
   - If boards failed with temporary errors, run one recovery pass with `--resume --retry-transient`. Report any boards still failing.
   - Start a fresh run (without `--resume`) after editing `companies.csv` or `config.json`.
2. Read `new_match_urls` from `last_scan_report.json` and select only rows in `matches.csv` whose URL was appended in this run and whose status is still undecided (`new`). Exclude any row already marked `skip`, `applied`, `interviewing`, `closed`, `declined`, or `withdrawn` so a second scan on the same day never re-surfaces decided or earlier-run rows. Supplement with a quick web search for unsupported boards like Workday.
3. Verify each recommended role's live Apply page and check its description against `criteria.md` before presenting it.
4. Group the shortlist into **Strong fit** and **Maybe** (at most 15 lines; note how many more sit in `matches.csv`).
5. Update `status` in `matches.csv` based on the user's decisions, preserving skip reasons (for example, `skip (too salesy)` or `skip (gone 2027-01-20)`).
6. If the user chose the built-in HTML board, run `python3 scripts/build_board.py` after every scan or status change and open `board.html`.
7. When the user spots a pattern of noisy matches, propose one specific tweak to `config.json` and apply it on their yes.

## Tracking roles and submitted applications

Use one consistent status mapping across `matches.csv`, `board.html`, and any external tracker:

- **To review (discovery):** `new`, `maybe`, `apply` (chosen to apply, not yet submitted). Only these appear as recommendations in `To review`.
- **Open (submitted):** `applied`, `interviewing` (plus dates or notes, e.g. `applied 2027-01-20`). Shown in `Open`, never as discovery recommendations.
- **Closed (finished):** `closed`, `declined`, `withdrawn` (e.g. `closed (employer declined)`). Shown in `Closed`, never as discovery recommendations.
- **Hidden:** `skip` (with reason, e.g. `skip (too salesy)` or `skip (gone 2027-01-20)`). Always hidden from `board.html`.

Adapt all output to the tracker the user picked in onboarding:

- **Google Sheets:** If connected via a Sheets tool or MCP, update their workbook directly; otherwise output clean tab-separated rows ready to paste into `To review`, `Open`, and `Closed` tabs.
- **Excel / CSV:** Maintain a local `tracker.csv` with the standard columns from `references/criteria-template.md`.
- **Notion:** Update via Notion MCP if connected, or output a ready-to-import CSV/table.
- **Markdown table:** Maintain a local `job-tracker.md` right next to `criteria.md`.
- **Built-in `board.html` (Tier 2):** Use `matches.csv` statuses plus `scripts/build_board.py`.

Tracking rules:

- Never mark a role `Applied` until the user confirms they submitted it.
- Keep discovery (`To review`) separate from active applications (`Open`) and finished ones (`Closed`).
- Preserve skip reasons and closed dates so rejected or expired postings do not resurface.
- Never submit an application or send outreach on the user's behalf without their explicit approval of the exact text.
