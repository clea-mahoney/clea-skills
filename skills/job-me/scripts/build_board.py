"""Render matches.csv into board.html: a filterable job board.

Status mapping (case-insensitive prefix matching):
  skip*                              -> hidden (excluded from board.html)
  applied*, interviewing*            -> open (submitted/active applications; never in discovery)
  closed*, declined*, withdrawn*     -> closed (finished applications; never in discovery)
  apply*                             -> asap (chosen to apply, not yet submitted)
  new*, maybe*, or blank             -> strong (if title matches strong_terms) else maybe

Usage: python3 scripts/build_board.py   (paths are relative to the job-me folder)
"""
import csv
import datetime as dt
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

DEFAULT_STATUS_GROUPS = {
    "hidden_prefixes": ["skip"],
    "apply_prefixes": ["apply"],
    "open_prefixes": ["applied", "interviewing"],
    "closed_prefixes": ["closed", "declined", "withdrawn"],
}


def _matches_prefix(status_low, prefixes):
    return any(status_low.startswith(p.lower()) for p in prefixes)


def classify_tier(status, title, board_cfg):
    """Return tier ('asap', 'strong', 'maybe', 'open', 'closed') or None if hidden."""
    s = (status or "").strip().lower()
    hidden = board_cfg.get("hidden_prefixes", DEFAULT_STATUS_GROUPS["hidden_prefixes"])
    if _matches_prefix(s, hidden):
        return None
    open_p = board_cfg.get("open_prefixes", DEFAULT_STATUS_GROUPS["open_prefixes"])
    if _matches_prefix(s, open_p):
        return "open"
    closed_p = board_cfg.get("closed_prefixes", DEFAULT_STATUS_GROUPS["closed_prefixes"])
    if _matches_prefix(s, closed_p):
        return "closed"
    apply_p = board_cfg.get("apply_prefixes")
    if apply_p is None:
        apply_p = [board_cfg.get("apply_status_prefix", "apply")]
    if _matches_prefix(s, apply_p):
        return "asap"
    t = (title or "").lower()
    if any(term.lower() in t for term in board_cfg.get("strong_terms", [])):
        return "strong"
    return "maybe"


HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="claude:viewport-fit-sides" content="cover">
<title>Job Apply Board</title>
<style>
:root {
  --bg: #f6f5f1; --surface: #ffffff; --fg: #1d1c19; --muted: #6b6860;
  --line: #e2dfd6; --accent: #2f5d50; --asap: #b5452b; --strong: #2f5d50;
  --maybe: #8a6d1f; --open: #2b5c8a; --closed: #6b6860;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #161614; --surface: #201f1c; --fg: #ecebe6; --muted: #9b988f;
    --line: #34322d; --accent: #7fb8a5; --asap: #e8806a; --strong: #7fb8a5;
    --maybe: #d2b465; --open: #7db1e0; --closed: #9b988f;
    color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --bg: #161614; --surface: #201f1c; --fg: #ecebe6; --muted: #9b988f;
  --line: #34322d; --accent: #7fb8a5; --asap: #e8806a; --strong: #7fb8a5;
  --maybe: #d2b465; --open: #7db1e0; --closed: #9b988f;
  color-scheme: dark;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--fg);
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  padding-left: max(16px, env(safe-area-inset-left, 0px));
  padding-right: max(16px, env(safe-area-inset-right, 0px));
  padding-block: 20px 40px;
}
header { max-width: 860px; margin: 0 auto 16px; }
h1 { font-size: 22px; margin: 0 0 4px; letter-spacing: -0.01em; }
.meta { color: var(--muted); font-size: 13px; }
.controls { max-width: 860px; margin: 0 auto 16px; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
input[type="search"] {
  flex: 1 1 220px; min-width: 0; padding: 9px 12px; border-radius: 8px;
  border: 1px solid var(--line); background: var(--surface); color: var(--fg); font: inherit;
}
.chips { display: flex; gap: 6px; flex-wrap: wrap; }
.chip {
  padding: 7px 12px; border-radius: 999px; border: 1px solid var(--line);
  background: var(--surface); color: var(--fg); font: inherit; cursor: pointer;
}
.chip[aria-pressed="true"] { border-color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); }
.count { color: var(--muted); font-size: 13px; }
ul {
  list-style: none; margin: 0 auto; padding: 0; max-width: 860px;
  display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
}
li { min-width: 0; }
a.tile {
  display: flex; flex-direction: column; gap: 6px; height: 100%; min-width: 0;
  background: var(--surface); border: 1px solid var(--line); border-radius: 10px;
  padding: 12px 14px; color: var(--fg); text-decoration: none;
}
a.tile:hover, a.tile:focus-visible { border-color: var(--accent); }
.pill {
  align-self: flex-start; font-size: 10px; font-weight: 600; letter-spacing: 0.05em; text-transform: uppercase;
  padding: 2px 7px; border-radius: 999px; border: 1px solid currentColor; white-space: nowrap;
}
.t-asap { color: var(--asap); }
.t-strong { color: var(--strong); }
.t-maybe { color: var(--maybe); }
.t-open { color: var(--open); }
.t-closed { color: var(--closed); }
.title { font-weight: 600; font-size: 14px; line-height: 1.3; overflow-wrap: anywhere; }
.company { color: var(--muted); font-size: 13px; overflow-wrap: anywhere; }
.status-note { color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
.facts { margin-top: auto; color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
.empty { color: var(--muted); text-align: center; padding: 30px 0; }
[hidden] { display: none !important; }
</style>
</head>
<body>
<header>
  <h1>Job Apply Board</h1>
  <div class="meta">To review shows undecided roles only. Open and Closed sit in their own filters; skipped roles are hidden. Updated __STAMP__ from matches.csv.</div>
</header>
<div class="controls">
  <input type="search" id="q" placeholder="Search title, company, location" aria-label="Search roles">
  <div class="chips" role="group" aria-label="Status filter">
    <button class="chip" data-tier="discovery" aria-pressed="true">To review</button>
    <button class="chip" data-tier="asap" aria-pressed="false">Apply ASAP</button>
    <button class="chip" data-tier="strong" aria-pressed="false">Strong fit</button>
    <button class="chip" data-tier="maybe" aria-pressed="false">Maybe</button>
    <button class="chip" data-tier="open" aria-pressed="false">Open</button>
    <button class="chip" data-tier="closed" aria-pressed="false">Closed</button>
  </div>
  <div class="count" id="count"></div>
</div>
<ul id="list"></ul>
<div class="empty" id="empty" hidden>No roles match these filters.</div>
<script>
const ROWS = __DATA__;
const DISCOVERY = new Set(["asap", "strong", "maybe"]);
const LABEL = { asap: "Apply ASAP", strong: "Strong fit", maybe: "Maybe", open: "Open", closed: "Closed" };
const list = document.getElementById("list");
const q = document.getElementById("q");
const count = document.getElementById("count");
const empty = document.getElementById("empty");
let tier = "discovery";

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

function card(r) {
  const li = el("li");
  const a = el("a", "tile");
  a.href = r.url; a.target = "_blank"; a.rel = "noopener";
  a.setAttribute("aria-label", r.title + " at " + r.company);
  const facts = el("div", "facts", [r.location, r.salary].filter(Boolean).join(" · "));
  const parts = [el("span", "pill t-" + r.tier, LABEL[r.tier]),
                 el("div", "title", r.title), el("div", "company", r.company)];
  if ((r.tier === "open" || r.tier === "closed") && r.status) {
    parts.push(el("div", "status-note", r.status));
  }
  parts.push(facts);
  a.append(...parts);
  li.append(a);
  return li;
}

function render() {
  const term = q.value.trim().toLowerCase();
  const shown = ROWS.filter(r =>
    (tier === "discovery" ? DISCOVERY.has(r.tier) : r.tier === tier) &&
    (!term || (r.title + " " + r.company + " " + r.location + " " + r.status).toLowerCase().includes(term)));
  list.replaceChildren(...shown.map(card));
  count.textContent = shown.length + " of " + ROWS.length + " roles";
  empty.hidden = shown.length > 0;
}

document.querySelectorAll(".chip").forEach(b => b.addEventListener("click", () => {
  tier = b.dataset.tier;
  document.querySelectorAll(".chip").forEach(c => c.setAttribute("aria-pressed", String(c === b)));
  render();
}));
q.addEventListener("input", render);
render();
</script>
</body>
</html>
"""


def build_board(base_dir=HERE):
    base = Path(base_dir)
    board_cfg = json.loads((base / "config.json").read_text(encoding="utf-8")).get("board", {})
    src = base / "matches.csv"
    out = base / "board.html"

    rows = []
    if src.exists():
        with src.open(newline="", encoding="utf-8") as handle:
            for r in csv.DictReader(handle):
                t = classify_tier(r.get("status", ""), r.get("title", ""), board_cfg)
                if t is None:
                    continue
                rows.append({
                    "company": r.get("company", ""),
                    "title": r.get("title", ""),
                    "location": r.get("location", ""),
                    "salary": r.get("salary", ""),
                    "posted": r.get("posted", ""),
                    "first_seen": r.get("first_seen", ""),
                    "url": r.get("url", ""),
                    "status": r.get("status", ""),
                    "tier": t,
                })

    order = {"asap": 0, "strong": 1, "maybe": 2, "open": 3, "closed": 4}
    rows.sort(key=lambda x: x["posted"] or "0000", reverse=True)
    rows.sort(key=lambda x: order[x["tier"]])

    # "</" is escaped so the JSON cannot close the script tag early
    data = json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    out.write_text(HTML.replace("__DATA__", data).replace("__STAMP__", stamp), encoding="utf-8")

    counts = {k: sum(r["tier"] == k for r in rows) for k in ("asap", "strong", "maybe", "open", "closed")}
    discovery_count = counts["asap"] + counts["strong"] + counts["maybe"]
    print(f"wrote {out.name}: {discovery_count} to review "
          f"(asap {counts['asap']}, strong {counts['strong']}, maybe {counts['maybe']}), "
          f"open {counts['open']}, closed {counts['closed']}")
    return rows


if __name__ == "__main__":
    build_board()
