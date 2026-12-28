"""Offline regression tests for job-me (scan.py, build_board.py, and skill docs).

Uses fictional companies and mocked HTTP responses only; makes zero live network calls.
Run: python3 -m unittest discover -s skills/job-me/scripts -p "test_*.py" -v
"""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
sys.path.insert(0, str(SCRIPTS_DIR))

import build_board  # noqa: E402
import scan  # noqa: E402


def _mock_greenhouse_payload(jobs):
    return {"jobs": jobs}


class JobMeRegressionTests(unittest.TestCase):
    def setUp(self):
        self.base_cfg = json.loads((SKILL_DIR / "config.json").read_text(encoding="utf-8"))

    def test_status_mapping_and_board_filtering(self):
        """Applied and Closed must stay in Open/Closed, never in Strong fit discovery; skip* is hidden."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            (tmp_dir / "config.json").write_text(json.dumps(self.base_cfg), encoding="utf-8")

            matches_path = tmp_dir / "matches.csv"
            rows = [
                ("2027-01-10", "new", "Acme Learn", "Customer Education Manager", "Remote - US", "yes", "$120K", "2027-01-09", "https://example.test/jobs/1", "Greenhouse"),
                ("2027-01-10", "Applied 2027-01-10", "Beta Labs", "Customer Education Manager", "Remote - US", "yes", "$130K", "2027-01-09", "https://example.test/jobs/2", "Greenhouse"),
                ("2027-01-10", "Closed (employer declined)", "Gamma Co", "Customer Education Manager", "Remote - US", "yes", "$125K", "2027-01-09", "https://example.test/jobs/3", "Greenhouse"),
                ("2027-01-10", "skip (gone 2027-01-10)", "Delta Inc", "Customer Education Manager", "Remote - US", "yes", "$115K", "2027-01-09", "https://example.test/jobs/4", "Greenhouse"),
                ("2027-01-10", "apply", "Epsilon Tech", "Learning Experience Designer", "Remote - US", "yes", "$128K", "2027-01-09", "https://example.test/jobs/5", "Greenhouse"),
            ]
            with matches_path.open("w", newline="", encoding="utf-8") as handle:
                w = csv.writer(handle)
                w.writerow(scan.FIELDS)
                w.writerows(rows)

            rendered = build_board.build_board(tmp_dir)
            by_company = {r["company"]: r["tier"] for r in rendered}

            self.assertNotIn("Delta Inc", by_company, "skip* rows must be hidden")
            self.assertEqual(by_company["Acme Learn"], "strong")
            self.assertEqual(by_company["Epsilon Tech"], "asap")
            self.assertEqual(by_company["Beta Labs"], "open", "Applied must map to open, not strong")
            self.assertEqual(by_company["Gamma Co"], "closed", "Closed must map to closed, not strong")

            discovery = [r["company"] for r in rendered if r["tier"] in ("asap", "strong", "maybe")]
            self.assertEqual(set(discovery), {"Acme Learn", "Epsilon Tech"})

            html = (tmp_dir / "board.html").read_text(encoding="utf-8")
            self.assertIn('data-tier="discovery" aria-pressed="true"', html)
            self.assertIn('data-tier="open"', html)
            self.assertIn('data-tier="closed"', html)

    def test_same_day_repeat_scan_shortlist_excludes_earlier_and_decided_rows(self):
        """Second scan on the same day adds 0 rows and returns empty shortlist; third scan returns only the newly added row."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            (tmp_dir / "config.json").write_text(json.dumps(self.base_cfg), encoding="utf-8")
            with (tmp_dir / "companies.csv").open("w", newline="", encoding="utf-8") as handle:
                w = csv.writer(handle)
                w.writerow(["platform", "slug", "company", "api_url"])
                w.writerow(["Greenhouse", "acme", "Acme Learn", "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"])

            batch_1 = _mock_greenhouse_payload([
                {"title": "Customer Education Manager", "location": {"name": "Remote - US"}, "content": "100% remote", "updated_at": "2026-12-27T12:00:00Z", "absolute_url": "https://example.test/acme/1"},
                {"title": "AI Enablement Lead", "location": {"name": "Remote - US"}, "content": "100% remote", "updated_at": "2026-12-27T12:00:00Z", "absolute_url": "https://example.test/acme/2"},
            ])
            batch_3 = _mock_greenhouse_payload(batch_1["jobs"] + [
                {"title": "Learning Experience Designer", "location": {"name": "Remote - US"}, "content": "100% remote", "updated_at": "2026-12-28T08:00:00Z", "absolute_url": "https://example.test/acme/3"},
            ])

            matches_path = tmp_dir / "matches.csv"
            report_path = tmp_dir / "last_scan_report.json"

            with mock.patch.object(scan, "HERE", tmp_dir), \
                 mock.patch.object(scan, "MATCHES", matches_path), \
                 mock.patch.object(scan, "CFG", self.base_cfg), \
                 mock.patch.object(sys, "argv", ["scan.py"]):

                # Run 1: appends 2 new roles
                with mock.patch.object(scan, "fetch", return_value=batch_1):
                    scan.main()
                shortlist_1 = scan.select_shortlist_rows(matches_path, report_path)
                self.assertEqual({r["url"] for r in shortlist_1}, {"https://example.test/acme/1", "https://example.test/acme/2"})

                # Mark one row skipped between same-day scans
                with matches_path.open(newline="", encoding="utf-8") as handle:
                    all_rows = list(csv.DictReader(handle))
                all_rows[0]["status"] = "skip (not a fit)"
                with matches_path.open("w", newline="", encoding="utf-8") as handle:
                    w = csv.DictWriter(handle, fieldnames=scan.FIELDS)
                    w.writeheader()
                    w.writerows(all_rows)

                # Run 2 (same day, same board): 0 new rows -> empty shortlist
                with mock.patch.object(scan, "fetch", return_value=batch_1):
                    scan.main()
                report_2 = json.loads(report_path.read_text(encoding="utf-8"))
                self.assertEqual(report_2["new_matches"], 0)
                self.assertEqual(report_2["new_match_urls"], [])
                self.assertEqual(scan.select_shortlist_rows(matches_path, report_path), [])

                # Run 3 (same day, 1 fresh role): shortlist contains ONLY the newly added role
                with mock.patch.object(scan, "fetch", return_value=batch_3):
                    scan.main()
                shortlist_3 = scan.select_shortlist_rows(matches_path, report_path)
                self.assertEqual([r["url"] for r in shortlist_3], ["https://example.test/acme/3"])

    def test_configurable_country_eligibility_canada_vs_us(self):
        """Canada-only search must keep Canadian remote roles and suppress US-only listings."""
        ca_cfg = {**self.base_cfg, "eligible_countries": ["CA"]}
        us_cfg = {**self.base_cfg, "eligible_countries": ["US"]}
        any_cfg = {**self.base_cfg, "eligible_countries": ["any"]}

        def make_job(location):
            return {
                "title": "Customer Education Manager",
                "location": location,
                "remote": True,
                "salary_top": None,
                "posted": "2026-12-27T12:00:00Z",
                "url": "https://example.test/job",
            }

        # Canada-only
        self.assertTrue(scan.keep(make_job("Remote - Canada"), ca_cfg))
        self.assertTrue(scan.keep(make_job("Remote (Toronto, ON)"), ca_cfg))
        self.assertTrue(scan.keep(make_job("Remote"), ca_cfg))
        self.assertFalse(scan.keep(make_job("Remote - US"), ca_cfg))
        self.assertFalse(scan.keep(make_job("Remote (United States)"), ca_cfg))
        self.assertFalse(scan.keep(make_job("Remote - Austin, TX"), ca_cfg))
        self.assertFalse(scan.keep(make_job("Remote - San Francisco, CA"), ca_cfg))
        self.assertFalse(scan.keep(make_job("Remote - UK"), ca_cfg))

        # US-only
        self.assertTrue(scan.keep(make_job("Remote - US"), us_cfg))
        self.assertTrue(scan.keep(make_job("Remote - Austin, TX"), us_cfg))
        self.assertTrue(scan.keep(make_job("Remote"), us_cfg))
        self.assertFalse(scan.keep(make_job("Remote - Canada"), us_cfg))
        self.assertFalse(scan.keep(make_job("Remote (Toronto, ON)"), us_cfg))
        self.assertFalse(scan.keep(make_job("Remote - UK"), us_cfg))

        # Any
        self.assertTrue(scan.keep(make_job("Remote - Canada"), any_cfg))
        self.assertTrue(scan.keep(make_job("Remote - US"), any_cfg))
        self.assertTrue(scan.keep(make_job("Remote - UK"), any_cfg))

    def test_skill_docs_cover_unverified_jd_and_non_zip_chat_tools(self):
        """SKILL.md (and README.md when present) cover pasted JDs without URLs and non-ZIP chat tools."""
        skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Unverified (no live link checked)", skill_text)
        self.assertIn("new_match_urls", skill_text)
        self.assertIn("eligible_countries", skill_text)

        readme_path = SKILL_DIR / "README.md"
        if readme_path.exists():
            readme_text = readme_path.read_text(encoding="utf-8")
            self.assertIn("Unzip `job-me.zip`", readme_text)


if __name__ == "__main__":
    unittest.main()
