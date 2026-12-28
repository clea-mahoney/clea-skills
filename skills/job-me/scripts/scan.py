#!/usr/bin/env python3
"""Scan public company job boards for roles that fit your search.

Reads companies.csv and config.json, saves new matches, and records board progress.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, quote

HERE = Path(__file__).resolve().parent.parent
CFG = json.loads((HERE / "config.json").read_text())
MATCHES = HERE / "matches.csv"
FIELDS = ["first_seen", "status", "company", "title", "location", "remote", "salary", "posted", "url", "platform"]
NOW = dt.datetime.now(dt.timezone.utc)


def fetch(url):
    parts = urlsplit(url)
    url = urlunsplit((parts.scheme, parts.netloc, quote(parts.path, safe="/%:@"),
                      quote(parts.query, safe="=&%:+,"), parts.fragment))
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (job-me)", "Accept": "application/json"})
    for attempt in range(2):
        try:
            with urlopen(req, timeout=12) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt:
                raise
        except (URLError, TimeoutError, ConnectionError):
            if attempt:
                raise
        time.sleep(0.5)


def parse_date(v):
    if v in (None, ""):
        return None
    try:
        if isinstance(v, (int, float)):
            return dt.datetime.fromtimestamp(v / 1000 if v > 1e11 else v, dt.timezone.utc)
        d = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")[:25])
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


def money(lo, hi, cur="USD"):
    if not (lo or hi):
        return "", None
    top = hi or lo
    return f"{cur} {int(lo or 0):,}-{int(top):,}", float(top)


def salary_from_text(s):
    """Best-effort yearly top of a salary string, e.g. '$120K - $150K' or '$45 - $80 per hour'."""
    if not s:
        return None
    hourly = bool(re.search(r"per hour|/\s*hr|/\s*hour|hourly", str(s), re.I))
    nums = []
    for n, k in re.findall(r"\$?\s?(\d[\d,\.]*)\s*([kK])?", str(s)):
        try:
            v = float(n.replace(",", ""))
        except ValueError:
            continue
        v = v * 1000 if k else v
        v = v * 2080 if hourly and v < 1000 else v
        if v >= 20000:
            nums.append(v)
    return max(nums) if nums else None


def jobs_for(platform, slug, data):
    """Yield dicts with title, location, remote, salary, salary_top, posted, url."""
    if platform == "Ashby":
        for j in data.get("jobs", []):
            comp = (j.get("compensation") or {}).get("compensationTierSummary") or ""
            yield dict(title=j.get("title"), location="; ".join(filter(None, [j.get("location"),
                           ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry")])),
                       remote=(j.get("workplaceType") == "Remote") if j.get("workplaceType") else bool(j.get("isRemote")),
                       salary=comp, salary_top=salary_from_text(comp),
                       posted=j.get("publishedAt"), url=j.get("jobUrl"))
    elif platform == "Pinpoint":
        for j in data.get("data", []):
            loc = (j.get("location") or {}).get("name") or ""
            salary, salary_top = "", None
            if j.get("compensation_visible"):
                lo, hi = j.get("compensation_minimum"), j.get("compensation_maximum")
                if lo or hi:
                    salary, salary_top = money(float(lo or 0), float(hi or 0), j.get("compensation_currency") or "")
                    frequency = j.get("compensation_frequency") or ""
                    if frequency:
                        salary += " / " + frequency
                    if (j.get("compensation_currency") or "").upper() != "USD" or frequency.lower() not in {
                        "year", "yearly", "annual", "annually", "per year", "per_year",
                    }:
                        salary_top = None
            yield dict(title=j.get("title"), location=loc,
                       remote=j.get("workplace_type") == "remote" or "remote" in loc.lower(),
                       salary=salary, salary_top=salary_top, posted=None, url=j.get("url"))
    elif platform == "Greenhouse":
        for j in data.get("jobs", []):
            loc = (j.get("location") or {}).get("name") or ""
            yield dict(title=j.get("title"), location=loc, remote="remote" in loc.lower() or bool(re.search(
                           r"(?:100%|fully) remote|(?:position|role) is remote|#LI[-_ ]Remote\b",
                           j.get("content") or "", re.I)),
                       salary="", posted=j.get("updated_at"), url=j.get("absolute_url"))
    elif platform == "Lever":
        for j in data if isinstance(data, list) else []:
            cat = j.get("categories") or {}
            sr = j.get("salaryRange") or {}
            sal, top = money(sr.get("min"), sr.get("max"), sr.get("currency") or "USD")
            loc = cat.get("location") or ""
            yield dict(title=j.get("text"), location=loc,
                       remote=j.get("workplaceType") == "remote" or "remote" in loc.lower(),
                       salary=sal, salary_top=top, posted=j.get("createdAt"), url=j.get("hostedUrl"))
    elif platform == "Breezy":
        for j in data if isinstance(data, list) else []:
            loc = j.get("location") or {}
            name = loc.get("name", "") if isinstance(loc, dict) else str(loc)
            sal = j.get("salary") or ""
            yield dict(title=j.get("name"), location=name,
                       remote=bool(isinstance(loc, dict) and loc.get("is_remote")) or "remote" in name.lower(),
                       salary=sal, salary_top=salary_from_text(sal), posted=j.get("published_date"), url=j.get("url"))
    elif platform == "Workable":
        for j in data.get("jobs", []):
            loc = ", ".join(x for x in [j.get("city"), j.get("state"), j.get("country")] if x)
            yield dict(title=j.get("title"), location=loc, remote=bool(j.get("telecommuting")),
                       salary="", posted=j.get("published_on"), url=j.get("url"))
    elif platform == "SmartRecruiters":
        for j in data.get("content", []):
            loc = j.get("location") or {}
            yield dict(title=j.get("name"), location=loc.get("fullLocation") or loc.get("city") or "",
                       remote=bool(loc.get("remote")), salary="", posted=j.get("releasedDate"),
                       url=f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}")
    elif platform == "Recruitee":
        for j in data.get("offers", []):
            s = j.get("salary") or {}
            sal, top = money(s.get("min"), s.get("max"), s.get("currency") or "USD")
            yield dict(title=j.get("title"), location=j.get("location") or "", remote=bool(j.get("remote")),
                       salary=sal, salary_top=top, posted=j.get("published_at"), url=j.get("careers_url"))
    else:  # Rippling, Dover and anything else: best-effort generic reader
        items = data if isinstance(data, list) else next(
            (v for v in data.values() if isinstance(v, list)), None) if isinstance(data, dict) else None
        if items is None:
            raise ValueError(f"{platform} response has no job list")
        for j in items:
            if not isinstance(j, dict):
                continue
            loc = j.get("location") or j.get("workLocation") or ""
            if isinstance(loc, dict):
                loc = loc.get("name") or loc.get("label") or ""
            if isinstance(loc, list):
                loc = "; ".join(str(x.get("name", x) if isinstance(x, dict) else x) for x in loc)
            yield dict(title=j.get("title") or j.get("name"), location=str(loc),
                       remote="remote" in str(loc).lower(), salary="",
                       posted=j.get("created_at") or j.get("publishedAt"),
                       url=j.get("url") or j.get("absolute_url") or j.get("hostedUrl") or "")


US_STATE = re.compile(r",\s*(A[LKZR]|C[AOT]|D[EC]|FL|GA|HI|I[DLNA]|K[SY]|LA|M[EDAINSOT]|N[EVHJMYCD]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[TA]|W[AVIY])\b")
CA_PROVINCE = re.compile(r",\s*(ON|BC|QC|AB|MB|SK|NS|NB|NL|PE|NT|YT|NU)\b")
NEUTRAL = re.compile(r"^[\s\-/,()|]*(remote|anywhere|fully remote|distributed|virtual|work from home|wfh|hybrid)?[\s\-/,()|]*$", re.I)

REGION_PATTERNS = {
    "US": re.compile(r"\bunited states\b|\bu\.?s\.?a?\b|\bnorth america\b|\bamericas\b", re.I),
    "CA": re.compile(r"\bcanada\b|\bcanadian\b|\btoronto\b|\bvancouver\b|\bmontreal\b|\bottawa\b|\bcalgary\b|\bedmonton\b|\bwinnipeg\b|\bhalifax\b|\bontario\b|\bbritish columbia\b|\bquebec\b|\balberta\b|\bnorth america\b|\bamericas\b", re.I),
    "UK": re.compile(r"\bunited kingdom\b|\bu\.?k\.?\b|\bengland\b|\bscotland\b|\bwales\b|\blondon\b|\bmanchester\b|\bedinburgh\b|\bbristol\b|\bemea\b", re.I),
    "EU": re.compile(r"\beurope\b|\beu\b|\bemea\b|\bgermany\b|\bberlin\b|\bfrance\b|\bparis\b|\bspain\b|\bnetherlands\b|\bamsterdam\b|\bireland\b|\bdublin\b|\bpoland\b|\bportugal\b|\bsweden\b|\bitaly\b", re.I),
    "AU": re.compile(r"\baustralia\b|\bsydney\b|\bmelbourne\b|\bbrisbane\b|\bapac\b", re.I),
}

COUNTRY_ALIASES = {
    "us": "US", "usa": "US", "united states": "US",
    "ca": "CA", "canada": "CA",
    "uk": "UK", "united kingdom": "UK", "gb": "UK",
    "eu": "EU", "europe": "EU",
    "au": "AU", "australia": "AU",
    "any": "ANY", "global": "ANY", "worldwide": "ANY",
}


def _matches_region(code, raw):
    if code == "US":
        return bool(REGION_PATTERNS["US"].search(raw) or US_STATE.search(raw))
    if code == "CA":
        return bool(REGION_PATTERNS["CA"].search(raw) or CA_PROVINCE.search(raw))
    pat = REGION_PATTERNS.get(code)
    if pat:
        return bool(pat.search(raw))
    return bool(re.search(r"\b" + re.escape(code.lower()) + r"\b", raw.lower()))


def region_ok(raw, cfg=None):
    """Remote role open to at least one configured eligible country (defaults to US)."""
    cfg = CFG if cfg is None else cfg
    eligible_raw = cfg.get("eligible_countries", ["US"])
    eligible = [COUNTRY_ALIASES.get(str(c).strip().lower(), str(c).strip().upper()) for c in eligible_raw if str(c).strip()]
    if not eligible:
        eligible = ["US"]
    if "ANY" in eligible:
        return True
    if any(_matches_region(code, raw) for code in eligible):
        return True
    low = " " + raw.lower() + " "
    for other in REGION_PATTERNS:
        if other not in eligible and _matches_region(other, raw):
            return False
    if "US" in eligible and any(m in low for m in cfg.get("non_us_markers", [])):
        return False
    return bool(NEUTRAL.match(raw))


def us_ok(raw):
    """Backwards-compatible US remote check."""
    return region_ok(raw, {**CFG, "eligible_countries": ["US"]})


def keep(j, cfg=None):
    cfg = CFG if cfg is None else cfg
    t = (j.get("title") or "").lower()
    if not t or not any(k in t for k in cfg["title_include"]):
        return False
    if any(k in t for k in cfg["title_exclude"]):
        return False
    raw = j.get("location") or ""
    loc = " " + raw.lower()
    if any(c in loc for c in cfg.get("location_exclude", [])):
        return False
    near = any(h in loc for h in cfg["hybrid_locations"])
    remote = cfg["remote_ok"] and (j.get("remote") or "remote" in loc)
    if not (remote or near):
        return False
    if remote and not near and not region_ok(raw, cfg):
        return False
    if cfg.get("salary_min_usd") and j.get("salary_top") and j["salary_top"] < cfg["salary_min_usd"]:
        return False
    posted = parse_date(j.get("posted"))
    if posted and (NOW - posted).days > cfg["max_age_days"]:
        return False
    return True


def select_shortlist_rows(matches_path=MATCHES, report_path=None):
    """Return only undecided ('new') rows appended during the latest scan run."""
    matches_path = Path(matches_path)
    report_path = Path(report_path) if report_path else matches_path.parent / "last_scan_report.json"
    if not matches_path.exists() or not report_path.exists():
        return []
    report = json.loads(report_path.read_text(encoding="utf-8"))
    new_urls = set(report.get("new_match_urls", []))
    if not new_urls:
        return []
    out = []
    with matches_path.open(newline="", encoding="utf-8") as handle:
        for r in csv.DictReader(handle):
            if r.get("url") in new_urls and (r.get("status") or "").strip().lower() == "new":
                out.append(r)
    return out


def fetch_board(platform, url):
    if platform != "SmartRecruiters":
        return fetch(url)
    parts = urlsplit(url)
    params = dict(parse_qsl(parts.query))
    params.update(limit="100", offset="0")
    jobs, total, page_signatures = [], None, set()
    while total is None or len(jobs) < total:
        params["offset"] = str(len(jobs))
        page_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))
        page = fetch(page_url)
        if not isinstance(page, dict) or not isinstance(page.get("content"), list) or "totalFound" not in page:
            raise ValueError("SmartRecruiters response missing content or totalFound")
        total = int(page["totalFound"])
        batch = page["content"]
        if not batch and len(jobs) < total:
            raise ValueError("SmartRecruiters returned an incomplete page")
        signature = tuple(str(job.get("id", "")) for job in batch)
        if batch and signature in page_signatures:
            raise ValueError("SmartRecruiters repeated a page")
        page_signatures.add(signature)
        jobs.extend(batch)
    return {"content": jobs}


def scan_one(row):
    if any(x in (row["company"] + row["slug"]).lower() for x in CFG.get("company_exclude", [])):
        return row, [], "excluded by company filter"
    try:
        url = row["api_url"]
        if row["platform"] == "Greenhouse" and "content=" not in url:
            url += ("&" if "?" in url else "?") + "content=true"
        data = fetch_board(row["platform"], url)
        expected_fields = {"Pinpoint": "data", "Ashby": "jobs", "Greenhouse": "jobs",
                           "Workable": "jobs", "Recruitee": "offers", "SmartRecruiters": "content"}
        field = expected_fields.get(row["platform"])
        if field and (not isinstance(data, dict) or not isinstance(data.get(field), list)):
            raise ValueError(f"{row['platform']} response has no {field} list")
        if row["platform"] in ("Lever", "Breezy") and not isinstance(data, list):
            raise ValueError(f"{row['platform']} response is not a list")
        return row, [j for j in jobs_for(row["platform"], row["slug"], data) if keep(j)], None
    except Exception as e:
        return row, [], f"{type(e).__name__}: {str(e)[:180]}"


def board_key(row):
    return row["platform"].lower() + ":" + row["slug"].lower()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="Scan at most this many unique boards")
    parser.add_argument("--resume", action="store_true", help="Resume the last saved scan")
    retries = parser.add_mutually_exclusive_group()
    retries.add_argument("--retry-transient", action="store_true", help="Retry temporary failures")
    retries.add_argument("--retry-failed", action="store_true", help="Retry all failed boards")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 0:
        parser.error("--limit must be zero or greater")
    if (args.retry_transient or args.retry_failed) and not args.resume:
        parser.error("retry flags require --resume")

    boards = {}
    with (HERE / "companies.csv").open(newline="") as company_file:
        for row in csv.DictReader(company_file):
            boards.setdefault(board_key(row), row)
    rows = list(boards.values())[:args.limit]
    seen = set()
    if MATCHES.exists():
        with MATCHES.open(newline="") as matches_file:
            for r in csv.DictReader(matches_file):
                seen |= {r["url"], (r["company"].lower(), r["title"].strip().lower(), r["location"].strip().lower())}
    fingerprint = hashlib.sha256(json.dumps({"boards": rows, "filters": CFG}, sort_keys=True).encode()).hexdigest()
    completed_keys, errors, excluded, previous_new, previous_new_urls, retry_history = set(), [], 0, 0, [], []
    report_path = HERE / "last_scan_report.json"
    if args.resume:
        if not report_path.exists():
            raise SystemExit("No saved scan to resume")
        prior = json.loads(report_path.read_text())
        if prior["source_fingerprint"] != fingerprint:
            raise SystemExit("Board list, scan limit or filters changed; start a fresh scan or restore the original inputs")
        completed_keys = set(prior["completed_keys"])
        errors = prior["errors"]
        retry_history = prior["retry_history"]
        excluded = prior["excluded"]
        previous_new = prior["new_matches"]
        previous_new_urls = list(prior.get("new_match_urls", []))
        if args.retry_failed or args.retry_transient:
            retry = [
                item for item in errors
                if args.retry_failed or not re.search(r"HTTP Error (400|401|403|404|410):", item["error"])
            ]
            if retry:
                retry_history.append({"started_at": dt.datetime.now(dt.timezone.utc).isoformat(), "errors": retry})
                retry_keys = {item["board_key"] for item in retry}
                completed_keys -= retry_keys
                errors = [item for item in errors if item["board_key"] not in retry_keys]
    pending = [row for row in rows if board_key(row) not in completed_keys]
    new, start = [], time.time()

    def save_report(completed, finished, interrupted=False):
        report = {"status": (("complete_with_failures" if errors else "complete") if finished
                             else ("interrupted" if interrupted else "in_progress")),
                  "limit": args.limit, "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                  "source_fingerprint": fingerprint, "completed_keys": sorted(completed_keys),
                  "boards_planned": len(rows), "boards_completed": completed,
                  "planned_by_platform": dict(Counter(row['platform'] for row in rows)),
                  "completed_by_platform": dict(Counter(key.split(':', 1)[0] for key in completed_keys)),
                  "successful": completed - len(errors) - excluded, "excluded": excluded,
                  "failed": len(errors), "failed_by_platform": dict(Counter(e["platform"] for e in errors)),
                  "errors": errors, "retry_history": retry_history,
                  "new_matches": previous_new + len(new),
                  "new_match_urls": previous_new_urls + [r["url"] for r in new],
                  "elapsed_seconds": round(time.time() - start)}
        tmp = report_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(report, indent=2) + "\n")
        tmp.replace(report_path)

    save_report(len(completed_keys), False)
    write_header = not MATCHES.exists() or MATCHES.stat().st_size == 0
    with open(MATCHES, "a", newline="") as matches, ExitStack() as stack:
        pools = {platform: stack.enter_context(ThreadPoolExecutor(max_workers=4))
                 for platform in {row['platform'] for row in pending}}
        writer = csv.DictWriter(matches, fieldnames=FIELDS)
        if write_header:
            writer.writeheader()
            matches.flush()
        futures = [pools[r['platform']].submit(scan_one, r) for r in pending]
        try:
            for i, fut in enumerate(as_completed(futures), 1):
                row, jobs, err = fut.result()
                for j in jobs:
                    key = (row["company"].lower(), (j["title"] or "").strip().lower(), (j["location"] or "").strip().lower())
                    if j["url"] and j["url"] not in seen and key not in seen:
                        seen |= {j["url"], key}
                        p = parse_date(j.get("posted"))
                        new.append(dict(first_seen=NOW.date().isoformat(), status="new", company=row["company"],
                                        title=j["title"].strip(), location=j["location"], remote="yes" if j["remote"] else "",
                                        salary=j["salary"], posted=p.date().isoformat() if p else "",
                                        url=j["url"], platform=row["platform"]))
                        writer.writerow(new[-1])
                        matches.flush()
                if err == "excluded by company filter":
                    excluded += 1
                elif err:
                    errors.append({"board_key": board_key(row), "platform": row["platform"],
                                   "company": row["company"], "url": row["api_url"], "error": err})
                completed_keys.add(board_key(row))
                if i % 25 == 0 or i == len(pending):
                    save_report(len(completed_keys), False)
                if i % 100 == 0 or i == len(pending):
                    print(f"  {len(completed_keys)}/{len(rows)} boards checked, {len(errors)} failed, {previous_new + len(new)} new matches saved", flush=True)
        except KeyboardInterrupt:
            for future in futures:
                future.cancel()
            save_report(len(completed_keys), False, interrupted=True)
            print("Scan interrupted; saved progress. Resume with --resume.", flush=True)
            return
    save_report(len(completed_keys), True)
    print(f"Done in {time.time() - start:.0f}s: {len(rows)} boards, {len(errors)} failed, {len(new)} new matches -> matches.csv")
    for r in sorted(new, key=lambda r: r["posted"], reverse=True)[:40]:
        print(f"- {r['title']} | {r['company']} | {r['location'] or '-'} | {r['salary'] or 'salary n/a'} | {r['url']}")


if __name__ == "__main__":
    main()
