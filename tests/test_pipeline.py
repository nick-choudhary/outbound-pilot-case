import csv
import json
import os
import pathlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline import gate, spintax, stages
from pipeline.__main__ import due, emails_wanted, salesnav_urls, sizes
from pipeline.providers import Apollo, BounceBan, Exa, OverBudget, Transient, retry
from pipeline.store import Store, now

ICP = json.loads((ROOT / "icp" / "security-questionnaires-finserv.json").read_text())
TEMPLATES = {"first_email": (ROOT / "templates" / "first_email.txt").read_text(),
             "follow_up": (ROOT / "templates" / "follow_up.txt").read_text()}


def days_ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")


class Spintax(unittest.TestCase):
    def test_same_seed_same_version_and_fields_survive(self):
        text = "{Hi|Hello} {{first_name}}, {a {b|c}|d}."
        self.assertEqual(spintax.spin(text, "x@y.com"), spintax.spin(text, "x@y.com"))
        self.assertIn("{{first_name}}", spintax.spin(text, 1))
        self.assertEqual(spintax.count(text), 6)

    def test_templates_are_clean_and_varied(self):
        for text in list(TEMPLATES.values()) + [ICP["message"]["fact_job"], ICP["message"]["fact_segment"]]:
            self.assertEqual(spintax.problems(text), [])
        self.assertGreaterEqual(spintax.count(TEMPLATES["first_email"]), 500)

    def test_unclosed_block_and_missing_field_are_caught(self):
        self.assertTrue(spintax.problems("{Hi|Hello {{first_name}}"))
        self.assertEqual(spintax.fill("Hi {{first_name}}", {}), "Hi {{first_name}}")


class RenderedSoc2(unittest.TestCase):
    cases = [
        ("Compliance\nSOC 2 Type II\nISO 27001", "badge_only"),
        ("Documents\nSOC 2 Type 2 Report\nRequest access", "report_listed"),
        ("SOC 2 Type II Report\nIn progress\nISO 27001", "pending"),
        ("Roadmap\nSOC 2 Type II\nGDPR", "pending"),
        ("We completed our SOC 2 Type II audit with an independent auditor in March.", "type2"),
        ("Our hosting provider maintains a SOC 2 Type II report for its facilities.", "unclear_owner"),
        ("Encryption at rest\nSingle sign-on", "none"),
    ]

    def test_labels(self):
        for text, label in self.cases:
            self.assertEqual(stages.classify_rendered(text)[0], label, text)

    def test_a_short_line_passes_only_with_a_word_that_says_it_is_done(self):
        self.assertTrue(stages.COMPLETED.search("SOC 2 Type II audited."))
        self.assertFalse(stages.COMPLETED.search("SOC 2 Type 2"))

    def test_a_how_to_guide_is_not_a_statement(self):
        self.assertTrue(stages.NOT_A_STATEMENT.search("How to prepare your team for a SOC 2 Type II audit"))
        self.assertFalse(stages.NOT_A_STATEMENT.search("SOC 2 Type II certified since 2020, with no incidents."))


class Segment(unittest.TestCase):
    def test_needs_a_named_buyer_and_a_selling_relationship(self):
        rules = ICP["segment"]
        self.assertEqual(stages.segment_evidence("The digital banking platform built for credit unions. We are hiring.", rules)[0], "credit unions")
        self.assertEqual(stages.segment_evidence("Our software helps food banks track donations every week.", rules)[0], "")
        self.assertEqual(stages.segment_evidence("Several banks closed early on Friday last week.", rules)[0], "")
        self.assertEqual(stages.segment_evidence("Do banks trust your product enough to buy for it?", rules)[0], "")


class Firmographics(unittest.TestCase):
    def check(self, sources):
        company = {"domain": "acme.com", "size_sources": sources}
        stages.firmographics(company, stages.Context(None, ICP, {}, {}))

    def test_rules(self):
        self.check([{"name": "seed list", "in_range": True}])
        self.check([{"name": "A", "employees": 120, "hq_country": "United States"}, {"name": "B", "employees": 140}])
        with self.assertRaises(stages.Drop):
            self.check([{"name": "A", "employees": 900, "hq_country": "United States"}])
        with self.assertRaises(stages.Drop):
            self.check([{"name": "A", "employees": 120, "hq_country": "Germany"}])
        with self.assertRaises(stages.Hold):
            self.check([{"name": "A", "employees": 120}, {"name": "B", "employees": 620}])
        with self.assertRaises(stages.Hold):
            self.check([{"name": "A", "employees": 52, "hq_country": "US"}])  # one source, right at the edge
        with self.assertRaises(stages.Hold):
            self.check([])

    def test_a_listed_parent_holds_until_ownership_is_checked(self):
        company = {"domain": "acme.com", "size_sources": [{"name": "Apollo", "employees": 210, "hq_country": "United States", "parent": "BigCo"},
                                                          {"name": "seed list", "in_range": True}]}
        with self.assertRaisesRegex(stages.Hold, "BigCo"):
            stages.firmographics(company, stages.Context(None, ICP, {}, {}))
        checked = dict(ICP, ownership_checked={"acme.com": "BigCo is an investor: https://acme.com/news"})
        stages.firmographics(company, stages.Context(None, checked, {}, {}))


class TitleLadder(unittest.TestCase):
    def test_ranks(self):
        rules = ICP["contacts"]
        self.assertEqual(stages.ladder_rank("Chief Information Security Officer", rules), 0)
        self.assertEqual(stages.ladder_rank("GRC Manager", rules), 1)
        self.assertIsNone(stages.ladder_rank("Security Intern", rules))
        self.assertIsNone(stages.ladder_rank("Account Executive", rules))


class ImportedContacts(unittest.TestCase):
    def file(self, text):
        path = pathlib.Path(tempfile.mkdtemp()) / "contacts.csv"
        path.write_text(text)
        return path

    def test_a_file_with_a_website_column_is_matched_on_domain(self):
        path = self.file("First Name,Last Name,Job Title,Email,Company Website\n"
                         "Dana,Lee,Head of Security,Dana@Acme.com,https://www.acme.com/about\n"
                         "Pat,Voss,CISO,,other.com\n")
        for given in (path, str(path), [path]):
            people = stages.imported_contacts(given, {"domain": "acme.com"})
            self.assertEqual([(p["first_name"], p["title"], p["email"]) for p in people], [("Dana", "Head of Security", "dana@acme.com")])

    def test_a_sales_navigator_export_is_matched_on_company_id_never_on_name(self):
        path = self.file("first_name,last_name,title,company_name,company_id,entity_urn\n"
                         "Dana,Lee,Head of Security,Acme,4242,urn:li:fs_salesProfile:(a1)\n"
                         "Pat,Voss,CISO,Acme,9999,urn:li:fs_salesProfile:(b2)\n")
        people = stages.imported_contacts(path, {"domain": "acme.com", "name": "Acme", "linkedin_id": "4242"})
        self.assertEqual([(p["first_name"], p["source"], p["domain"]) for p in people], [("Dana", "Sales Navigator", "acme.com")])
        self.assertEqual(stages.imported_contacts(path, {"domain": "acme.com", "name": "Acme"}), [])  # no id on file: nobody attaches


class AgentFiles(unittest.TestCase):
    """What an agent hands the pipeline after using the Apollo and Sales Navigator connectors."""

    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.store = Store(":memory:")
        self.store.add("acme.com", "Acme & Co", "test", size_sources=[{"name": "seed list", "in_range": True}])
        self.store.add("gone.com", "Gone", "test")
        gone = self.store.get("gone.com")
        gone["status"] = "dropped"
        self.store.save(gone)

    def test_a_sizes_file_adds_a_source_and_has_size_judged_again(self):
        company = self.store.get("acme.com")
        company["done"]["firmographics"] = now()
        self.store.save(company)
        path = self.folder / "sizes.csv"
        path.write_text("domain,employees,hq_country,hq_city,hq_state,parent,linkedin_company_id,source,date\n"
                        "www.acme.com,210,United States,Austin,Texas,,4242,Apollo,2026-12-18\n"
                        "gone.com,90,United States,,,,7,Apollo,2026-12-18\nunknown.com,90,United States,,,,8,Apollo,2026-12-18\n")
        self.assertEqual((sizes(self.store, path), sizes(self.store, path)), (1, 1))  # dropped and unknown companies are left alone
        company = self.store.get("acme.com")
        self.assertEqual(company["linkedin_id"], "4242")
        self.assertNotIn("firmographics", company["done"])
        self.assertEqual([(s["name"], s.get("employees"), s.get("hq")) for s in company["size_sources"]],
                         [("seed list", None, None), ("Apollo", 210, "Austin, Texas")])  # read twice, held once

    def test_sales_navigator_searches_name_exact_companies(self):
        for domain, tier, linkedin_id in (("acme.com", "A", "4242"), ("gone.com", "A", "7")):
            company = dict(self.store.get(domain), tier=tier, linkedin_id=linkedin_id)
            self.store.save(company)
        self.store.add("noid.com", "No Id", "test")
        self.store.save(dict(self.store.get("noid.com"), tier="C"))
        urls, no_id = salesnav_urls(self.store, {"contacts": {"search_titles": ["CISO", "Head of Security"]}})
        self.assertEqual(([domains for _, domains in urls], no_id), ([["acme.com"]], ["noid.com"]))
        url = urls[0][0]
        self.assertTrue(url.startswith("https://www.linkedin.com/sales/search/people?query=(filters%3AList((type%3ACURRENT_COMPANY"))
        self.assertIn("id%3Aurn%253Ali%253Aorganization%253A4242%2Ctext%3AAcme%2520%2526%2520Co%2CselectionType%3AINCLUDED", url)
        self.assertIn("type%3ACURRENT_TITLE", url)
        self.assertIn("%2522CISO%2522%2520OR%2520%2522Head%2520of%2520Security%2522", url)


class Providers(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        os.environ.update(EXA_API_KEY="k", APOLLO_API_KEY="k", BOUNCEBAN_API_KEY="k")

    def test_cap_is_a_hard_stop(self):
        calls = []
        verifier = BounceBan(self.store, 1, lambda *request: calls.append(request) or {"result": "deliverable", "score": 99})
        self.assertEqual(verifier.verify("a@acme.com")["result"], "deliverable")
        with self.assertRaises(OverBudget):
            verifier.verify("b@acme.com")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][2], {"Authorization": "k"})

    def test_retries_then_gives_up(self):
        attempts = []

        def flaky():
            attempts.append(1)
            if len(attempts) < 3:
                raise Transient("HTTP 429")
            return "ok"
        self.assertEqual(retry(flaky, sleep=lambda seconds: None), "ok")
        with self.assertRaises(Transient):
            retry(lambda: (_ for _ in ()).throw(Transient("HTTP 503")), sleep=lambda seconds: None)

    def test_responses_are_read_into_plain_fields(self):
        apollo = Apollo(self.store, 9, lambda *request: {"organization": {
            "name": "Acme", "estimated_num_employees": 210, "country": "United States", "owned_by_organization": {"name": "BigCo"}}})
        self.assertEqual((apollo.company("acme.com")["employees"], apollo.company("acme.com")["parent"]), (210, "BigCo"))
        exa = Exa(self.store, 9, lambda *request: {"results": [{"url": "https://www.acme.com/x", "title": "Acme", "entities": [
            {"type": "company", "properties": {"name": "Acme Inc", "workforce": {"total": 180}, "headquarters": {"country": "US"}}}]}]})
        self.assertEqual(exa.companies("q"), [{"domain": "acme.com", "name": "Acme Inc", "employees": 180, "hq_country": "US"}])


class EndToEnd(unittest.TestCase):
    """Contacts, verification, writing and the gate, with stand-in providers. No network."""

    def setUp(self):
        os.environ.update(APOLLO_API_KEY="k", BOUNCEBAN_API_KEY="k")
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.store = Store(str(self.folder / "run.db"))
        self.verdict = {"result": "deliverable", "score": 98}

        def apollo(method, url, headers, body=None):
            if url.endswith("api_search"):
                return {"people": [{"id": "p1", "first_name": "Dana", "last_name": "Lee", "title": "Director of Security"},
                                   {"id": "p2", "first_name": "Sam", "last_name": "Roe", "title": "Account Executive"}]}
            return {"person": {"email": "dana@acme.com", "first_name": "Dana", "last_name": "Lee",
                               "title": "Director of Security", "organization": {"primary_domain": "acme.com"}}}
        providers = {"apollo": Apollo(self.store, 50, apollo), "bounceban": BounceBan(self.store, 50, lambda *request: self.verdict)}
        self.campaign = {"sender_name": "Alex Kim", "sender_company": "Northwind", "postal_address": "1 Main St, Austin, TX",
                         "sending_domains": ["trynorthwind.com"],
                         "approval": {"approved_by": "client", "templates_sha256": gate.templates_sha(TEMPLATES)},
                         "inbox_test": {"date": now(), "gmail_inbox": True, "microsoft_inbox": True},
                         "capacity": {"mailboxes": 4, "sends_per_mailbox_per_day": 25, "sending_days": 10}}
        self.ctx = stages.Context(self.store, ICP, self.campaign, providers, templates=TEMPLATES)
        self.store.add("acme.com", "Acme", "test", size_sources=[{"name": "seed list", "in_range": True, "date": now()[:10]}],
                       soc2={"label": "type2", "url": "https://acme.com/security", "quote": "We hold a SOC 2 Type II report.", "checked_at": now()},
                       segment={"buyer": "credit unions", "customer_type": "credit union", "url": "https://acme.com/",
                                "quote": "Digital banking built for credit unions.", "checked_at": now()},
                       job={"title": "Sales Engineer", "url": "https://jobs.example/1", "date": days_ago(20)[:10], "tool_named": "",
                            "quote": "You will complete security questionnaires and RFPs for prospects.", "checked_at": now()})

    def finish(self):
        company = self.store.get("acme.com")
        for name in ("firmographics", "fit", "segment"):
            company["done"][name] = now()
        self.store.save(company)
        for name in ("prioritise", "contacts", "emails", "personalise"):
            company = self.store.get("acme.com")
            if due(company, name, ICP["freshness_days"]):  # the same rule the real run uses
                stages.each([company], self.ctx, name, getattr(stages, name))
        return self.store.get("acme.com")

    def test_clear_run_writes_a_campaign_with_a_checkable_fact(self):
        company = self.finish()
        self.assertEqual((company["status"], company["tier"]), ("active", "A"))
        clear, blocked, exported = gate.run(self.store, ICP, self.campaign, TEMPLATES, self.folder / "out", live=False)
        self.assertEqual((clear, blocked, exported), (True, [], 1))
        row = next(csv.DictReader(open(self.folder / "out" / "campaign.csv")))
        self.assertEqual((row["email"], row["first_name"], row["title"]), ("dana@acme.com", "Dana", "Director of Security"))
        self.assertIn('"security questionnaires"', row["body"])  # copied from the job post, word for word
        self.assertIn("Acme's Sales Engineer post", row["body"])
        self.assertNotRegex(row["body"] + row["subject"] + row["follow_up_body"], r"[{}\[\]]")
        self.assertEqual(self.store.spent("apollo"), 1)  # the search is free; one reveal was paid for
        self.assertEqual(self.store.spent("bounceban"), 1)

    def test_no_job_post_falls_back_to_the_company_site(self):
        company = self.store.get("acme.com")
        company["job"] = {}
        self.store.save(company)
        message = [p for p in self.finish()["contacts"] if p.get("message")][0]["message"]
        self.assertEqual(message["fact_source"]["kind"], "own site")
        self.assertIn("credit unions", message["fact_line"])

    def test_undeliverable_email_holds_the_company(self):
        self.verdict = {"result": "undeliverable", "score": 3}
        company = self.finish()
        self.assertEqual((company["status"], company["stage"]), ("held", "emails"))
        self.assertFalse(gate.run(self.store, ICP, self.campaign, TEMPLATES, self.folder / "out", live=False)[0])

    def test_example_campaign_is_blocked_and_leaves_no_file(self):
        self.finish()
        out = self.folder / "out"
        self.assertTrue(gate.run(self.store, ICP, self.campaign, TEMPLATES, out, live=False)[0])
        example = json.loads((ROOT / "campaign.example.json").read_text())
        clear, blocked, exported = gate.run(self.store, ICP, example, TEMPLATES, out, live=False)
        self.assertFalse(clear)
        self.assertFalse((out / "campaign.csv").exists())
        self.assertIn("BLOCKED", (out / "gate_report.md").read_text())

    def test_editing_a_template_cancels_the_approval(self):
        self.finish()
        edited = dict(TEMPLATES, first_email=TEMPLATES["first_email"].replace("free", "risk-free"))
        clear, blocked, _ = gate.run(self.store, ICP, self.campaign, edited, self.folder / "out", live=False)
        self.assertFalse(clear)
        self.assertIn("Client approved these exact templates", blocked)

    def test_stale_or_wrong_records_are_left_out(self):
        company = self.finish()
        person = company["contacts"][0]
        suppressed = set()
        failed = lambda: [name for name, ok, _ in gate.record_checks(company, person, ICP, suppressed, live=False) if not ok]
        self.assertEqual(failed(), [])
        person["verification"]["at"] = days_ago(9)
        self.assertEqual(failed(), ["Email: verified recently"])
        person["verification"]["at"] = now()
        company["soc2"]["label"] = "badge_only"
        self.assertEqual(failed(), ["ICP: SOC 2 Type II stated by the company itself"])
        company["soc2"]["label"] = "type2"
        for part in ("body", "fact_line"):
            person["message"][part] = person["message"][part].replace('"security questionnaires"', '"vendor audits"')
        self.assertEqual(failed(), ["Message: every quoted phrase is in the stored source"])
        suppressed.add("acme.com")
        self.assertIn("Suppression: company and address not on the do-not-contact list", failed())

    def test_two_agent_files_give_the_person_and_then_the_email(self):
        """Sales Navigator names the person; a later lookup file adds the email. No Apollo key in use."""
        self.ctx.providers["apollo"].key = ""
        company = dict(self.store.get("acme.com"), linkedin_id="4242")
        self.store.save(company)
        people, looked_up = self.folder / "salesnav.csv", self.folder / "emails.csv"
        people.write_text("first_name,last_name,title,company_name,company_id,entity_urn\n"
                          "Dana,Lee,Director of Security,Acme,4242,urn:li:fs_salesProfile:(a1)\n"
                          "Robin,Park,CISO,Acme,9999,urn:li:fs_salesProfile:(b2)\n")  # same name, another company
        self.ctx.contacts_csv = [str(people)]
        self.ctx.providers["bounceban"].key = ""
        company = self.finish()
        self.assertEqual((company["status"], company["stage"]), ("held", "emails"))
        self.assertEqual([(p["first_name"], p["source"]) for p in company["contacts"]], [("Dana", "Sales Navigator")])
        self.assertEqual(emails_wanted(self.store, self.folder), 1)
        wanted = next(csv.DictReader(open(self.folder / "emails_wanted.csv")))
        self.assertEqual((wanted["domain"], wanted["first_name"], wanted["linkedin_company_id"]), ("acme.com", "Dana", "4242"))
        looked_up.write_text("domain,first_name,last_name,title,email,source\nacme.com,Dana,Lee,Director of Security,Dana@acme.com,Apollo\n")
        self.ctx.contacts_csv = [str(people), str(looked_up)]
        self.ctx.providers["bounceban"].key = "k"
        company = self.finish()
        person = company["contacts"][0]
        self.assertEqual((company["status"], person["email"], person["email_source"], person["source"]),
                         ("active", "dana@acme.com", "Apollo", "Sales Navigator"))
        self.assertEqual((self.store.spent("apollo"), self.store.spent("bounceban"), emails_wanted(self.store, self.folder)), (0, 1, 0))

    def test_a_cap_stops_spending_and_holds_the_rest(self):
        self.ctx.providers["bounceban"].cap = 0
        company = self.finish()
        self.assertEqual((company["status"], company["stage"]), ("held", "emails"))
        self.assertEqual(self.store.spent("bounceban"), 0)


if __name__ == "__main__":
    unittest.main()
