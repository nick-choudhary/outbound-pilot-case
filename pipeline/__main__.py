"""Unattended outbound pipeline: company list in, launch-ready campaign file out.

  python3 -m pipeline run --seed data/candidates.csv         # free stages only
  python3 -m pipeline run --discover --cap exa=20 --cap apollo=2000 --cap bounceban=1500 --campaign campaign.json
  python3 -m pipeline run --sizes-csv apollo_sizes.csv --contacts-csv salesnav.csv --contacts-csv apollo_emails.csv
  python3 -m pipeline salesnav-urls                         # searches for an agent to run in Sales Navigator
  python3 -m pipeline status
  python3 -m pipeline preview --n 3

Every paid provider has a spending cap that starts at 0. Nothing is spent unless a cap is passed.
A run can be stopped and started again at any point; finished work is not repeated or paid for twice.
Exit code 0 means the campaign file was written; 2 means the launch gate blocked it.
"""
import argparse
import csv
import json
import os
import pathlib
import sys
import time
import urllib.parse

from . import gate, spintax, stages
from .providers import Apollo, BounceBan, Exa, OverBudget
from .store import Store, age_days, now

ALWAYS = ("prioritise", "personalise")  # cheap, and they depend on facts that may have been refreshed


def load_env(path=".env"):
    """Read KEY=value lines into the environment, so a scheduled run needs no shell setup. Set variables win."""
    file = pathlib.Path(path)
    if file.exists():
        for line in file.read_text().splitlines():
            name, sep, value = line.partition("=")
            if sep and not name.strip().startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def load_json(path):
    return json.loads(pathlib.Path(path).read_text())


def load_templates(folder):
    folder = pathlib.Path(folder)
    templates = {"first_email": (folder / "first_email.txt").read_text(), "follow_up": (folder / "follow_up.txt").read_text()}
    for name, text in templates.items():
        found = spintax.problems(text)
        if found:
            raise SystemExit(f"templates/{name}: {'; '.join(found)}")
    return templates


def seed(store, path, checked_on):
    added = 0
    with open(path, newline="") as handle:
        for row in csv.DictReader(handle):
            extra = {"ats": row.get("ats", "").strip(), "ats_slug": row.get("ats_slug", "").strip(),
                     "urls": [url.strip() for url in row.get("urls", "").split(";") if url.strip()]}
            answer, people = row.get("us_50_500", "").strip().lower(), row.get("employees", "").strip()
            if answer in ("yes", "no"):
                extra["size_sources"] = [{"name": "seed list", "in_range": answer == "yes", "date": checked_on}]
            elif people.isdigit():
                extra["size_sources"] = [{"name": "seed list", "employees": int(people), "hq_country": row.get("hq_country", ""), "date": checked_on}]
            if row.get("linkedin_company_id", "").strip():
                extra["linkedin_id"] = row["linkedin_company_id"].strip()
            added += store.add(row.get("domain", ""), row.get("company", ""), f"seed: {row.get('found_via') or path}", **extra)
    return added


def sizes(store, path):
    """Headcount, HQ, parent and LinkedIn company id from a data source an agent queried, such as Apollo
    through its connector. Columns: domain, employees, hq_country, hq_city, hq_state, parent,
    linkedin_company_id, source, date. A company with new facts has its size judged again."""
    updated = 0
    with open(path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            row = {(key or "").strip().lower(): (value or "").strip() for key, value in row.items()}
            company = store.get(row.get("domain", "").lower().removeprefix("www."))
            if not company or company["status"] == "dropped":
                continue
            name = row.get("source") or "Apollo"
            fact = {"name": name, "employees": int(row["employees"]) if row.get("employees", "").isdigit() else 0,
                    "hq_country": row.get("hq_country", ""), "parent": row.get("parent", ""),
                    "hq": ", ".join(part for part in (row.get("hq_city", ""), row.get("hq_state", "")) if part),
                    "date": row.get("date") or now()[:10]}
            company["size_sources"] = [source for source in company.get("size_sources", []) if source["name"] != name] + [fact]
            company["linkedin_id"] = row.get("linkedin_company_id") or company.get("linkedin_id", "")
            company["done"].pop("firmographics", None)
            store.save(company)
            updated += 1
    return updated


def salesnav_urls(store, icp, per_search=5):
    """Sales Navigator people searches for companies that still need contacts: exact companies by LinkedIn
    id, titles from the ICP. Returns the URLs and the companies left out for lack of an id."""
    waiting = [company for company in sorted(store.all(), key=lambda c: -c.get("score", 0))
               if company["status"] != "dropped" and "tier" in company and not company.get("contacts")]
    ready = [company for company in waiting if company.get("linkedin_id")]

    def inner(text):
        return urllib.parse.quote(str(text), safe="-_.~")
    titles = inner(" OR ".join(f'"{title}"' for title in icp["contacts"]["search_titles"]))
    urls = []
    for start in range(0, len(ready), per_search):
        group = ready[start:start + per_search]
        firms = ",".join(f"(id:{inner('urn:li:organization:' + str(c['linkedin_id']))},text:{inner(c['name'])},selectionType:INCLUDED)" for c in group)
        query = f"(filters:List((type:CURRENT_COMPANY,values:List({firms})),(type:CURRENT_TITLE,values:List((text:{titles},selectionType:INCLUDED)))))"
        urls.append((urllib.parse.quote(query, safe="()"), [c["domain"] for c in group]))
    return [(f"https://www.linkedin.com/sales/search/people?query={query}&viewAllFilters=true", domains) for query, domains in urls], \
        [company["domain"] for company in waiting if not company.get("linkedin_id")]


def discover(store, exa, queries):
    added = 0
    for query in queries:
        try:
            for found in exa.companies(query):
                extra = {}
                if found["employees"]:
                    extra["size_sources"] = [{"name": "Exa", "employees": found["employees"], "hq_country": found["hq_country"], "date": now()[:10]}]
                added += store.add(found["domain"], found["name"], f"Exa: {query}", **extra)
        except OverBudget as error:
            print(f"  discovery stopped: {error}")
            break
        except Exception as error:  # one failed query must not stop the run
            store.log("", "discover", "error", f"{type(error).__name__}: {error}")
    return added


def due(company, stage, freshness):
    """A stage is due when every earlier stage is done and this one is not, or its facts have aged out."""
    done = company.get("done", {})
    limits = {"firmographics": freshness["size"], "fit": min(freshness["soc2"], freshness["job_post"]),
              "segment": freshness["segment"], "contacts": freshness["contacts"], "emails": freshness["email_verification"]}

    def fresh(name):
        return name in done and age_days(done[name]) <= limits.get(name, 10 ** 6)
    earlier = stages.STAGES[:stages.STAGES.index(stage)]
    return company["status"] != "dropped" and all(fresh(name) for name in earlier) and (stage in ALWAYS or not fresh(stage))


def run(args):
    icp, campaign = load_json(args.icp), load_json(args.campaign)
    templates = load_templates(args.templates)
    out = pathlib.Path(args.out)
    pathlib.Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    evidence = pathlib.Path(args.db).parent / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    store = Store(args.db)
    caps = dict(pair.split("=") for pair in args.cap)
    providers = {"exa": Exa(store, float(caps.get("exa", 0))), "apollo": Apollo(store, float(caps.get("apollo", 0))),
                 "bounceban": BounceBan(store, float(caps.get("bounceban", 0)))}
    for name, provider in providers.items():  # a provider with no budget is treated as switched off
        if provider.cap <= store.spent(name):
            provider.key = ""
    ctx = stages.Context(store, icp, campaign, providers, evidence, templates, args.contacts_csv, args.workers)
    started = time.time()
    if args.seed:
        print(f"seed: {seed(store, args.seed, args.seed_date or now()[:10])} new companies")
    for path in args.sizes_csv:
        print(f"sizes: {sizes(store, path)} companies updated from {path}")
    if args.discover:
        print(f"discover: {discover(store, providers['exa'], icp['discovery_queries'])} new companies" if providers["exa"].ready()
              else "discover: skipped (set EXA_API_KEY and --cap exa=N)")
    for stage in stages.STAGES:
        todo = [company for company in store.all() if due(company, stage, icp["freshness_days"])][:args.limit]
        if stage == "fit":
            for start in range(0, len(todo), args.batch):  # saved batch by batch, so a stop loses little
                stages.fit(todo[start:start + args.batch], ctx)
        else:
            stages.each(todo, ctx, stage, getattr(stages, stage), workers=1 if stage in ALWAYS else min(4, args.workers))
        after = {company["domain"]: company for company in store.all()}
        outcome = [after[company["domain"]] for company in todo]
        print(f"{stage:<14} {len(todo):>5} in  {sum(c['status'] == 'active' for c in outcome):>5} passed  "
              f"{sum(c['status'] == 'held' for c in outcome):>5} held  {sum(c['status'] == 'dropped' for c in outcome):>5} dropped")
    audit(store, out)
    wanted = emails_wanted(store, out)
    clear, blocked, exported = gate.run(store, icp, campaign, templates, out, live=not args.offline)
    spend = ", ".join(f"{name} {store.spent(name):g}/{provider.cap:g}" for name, provider in providers.items())
    print(f"\nspend (units used / cap): {spend}")
    print(f"time: {time.time() - started:.0f}s    audit file: {out / 'companies.csv'}    gate report: {out / 'gate_report.md'}")
    if wanted:
        print(f"{wanted} chosen contacts have no email yet: {out / 'emails_wanted.csv'}")
    if clear:
        print(f"LAUNCH GATE: CLEAR. {exported} contacts written to {out / 'campaign.csv'}")
        return 0
    print(f"LAUNCH GATE: BLOCKED. {exported} contacts passed their own checks; no campaign file written.")
    for reason in blocked:
        print(f"  - {reason}")
    return 2


def audit(store, out):
    """One row per company: where it stands, and the source behind every fact."""
    out.mkdir(parents=True, exist_ok=True)
    fields = ["company", "domain", "status", "stage", "reason", "tier", "tier_reason", "size_sources", "soc2_label", "soc2_how",
              "soc2_url", "soc2_quote", "segment_buyer", "segment_url", "segment_quote", "job_title", "job_date", "job_url",
              "job_quote", "contacts_verified", "found_via"]
    with open(out / "companies.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for company in sorted(store.all(), key=lambda c: (c["status"] != "active", -c.get("score", 0), c["domain"])):
            soc2, seg, job = company.get("soc2") or {}, company.get("segment") or {}, company.get("job") or {}
            writer.writerow({
                "company": company["name"], "domain": company["domain"], "status": company["status"], "stage": company["stage"],
                "reason": company["reason"], "tier": company.get("tier", ""), "tier_reason": company.get("tier_reason", ""),
                "size_sources": "; ".join(f"{s['name']} ({s.get('date', '')}): {s.get('employees') or ('in range' if s.get('in_range') else 'out of range')}"
                                          for s in company.get("size_sources", [])),
                "soc2_label": soc2.get("label", ""), "soc2_how": soc2.get("how", ""), "soc2_url": soc2.get("url", ""), "soc2_quote": soc2.get("quote", ""),
                "segment_buyer": seg.get("buyer", ""), "segment_url": seg.get("url", ""), "segment_quote": seg.get("quote", ""),
                "job_title": job.get("title", ""), "job_date": job.get("date", ""), "job_url": job.get("url", ""), "job_quote": job.get("quote", ""),
                "contacts_verified": sum(1 for person in company.get("contacts", []) if person.get("verification") and not person.get("rejected")),
                "found_via": company["source"]})


def emails_wanted(store, out):
    """The chosen contacts that still lack an email, best title first, for whoever looks them up."""
    rows = [{"domain": company["domain"], "company": company["name"], "linkedin_company_id": company.get("linkedin_id", ""),
             "first_name": person.get("first_name", ""), "last_name": person.get("last_name", ""), "title": person.get("title", ""),
             "ladder_rank": person.get("ladder_rank", ""), "source": person.get("source", "")}
            for company in store.all() if company["status"] != "dropped"
            for person in company.get("contacts", []) if not person.get("email")]
    with open(out / "emails_wanted.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["domain", "company", "linkedin_company_id", "first_name", "last_name", "title", "ladder_rank", "source"])
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def searches(args):
    urls, no_id = salesnav_urls(Store(args.db), load_json(args.icp))
    for url, domains in urls:
        print(f"# {', '.join(domains)}\n{url}\n")
    print(f"{len(urls)} searches. {len(no_id)} companies have no LinkedIn company id yet"
          + (f": {', '.join(no_id)}" if no_id else "") + ".")
    return 0


def status(args):
    store = Store(args.db)
    companies = store.all()
    print(f"{len(companies)} companies")
    counts = {}
    for company in companies:
        key = (company["status"], company["stage"] or "-", company["reason"].split(":")[0].split("(")[0].strip()[:70])
        counts[key] = counts.get(key, 0) + 1
    for (state, stage, reason), count in sorted(counts.items(), key=lambda item: (item[0][0], -item[1])):
        print(f"  {count:>5}  {state:<8} {stage:<14} {reason}")
    for name in ("exa", "apollo", "bounceban"):
        print(f"  spend {name}: {store.spent(name):g}")
    return 0


def preview(args):
    """Show finished emails. Before contacts exist, show them with a stand-in contact; those are never exported."""
    icp, campaign, store = load_json(args.icp), load_json(args.campaign), Store(args.db)
    ctx = stages.Context(store, icp, campaign, {}, templates=load_templates(args.templates))
    shown = 0
    for company in sorted(store.all(), key=lambda c: -c.get("score", 0)):
        if shown >= args.n or company["status"] == "dropped" or "tier" not in company or "segment" not in company:
            continue
        real = [person for person in company.get("contacts", []) if person.get("message")]
        if not real:
            company = dict(company, contacts=[{"first_name": "[first name]", "email": f"preview@{company['domain']}"}])
            stages.personalise(company, ctx)
            real = company["contacts"]
        message = real[0]["message"]
        print("=" * 78)
        print(f"{company['name']}  (tier {company['tier']}: {company['tier_reason']})")
        print(f"fact source: {message['fact_source']['url']}\n  \"{message['fact_source']['quote']}\"\n")
        print(f"Subject: {message['subject']}\n\n{message['body']}\n")
        if args.follow_up:
            print(f"--- follow-up ---\nSubject: {message['follow_up_subject']}\n\n{message['follow_up_body']}\n")
        shown += 1
    return 0


def approve(args):
    """Print the fingerprint of the current templates, for the client approval entry in the campaign file."""
    print(gate.templates_sha(load_templates(args.templates)))
    return 0


def main():
    parser = argparse.ArgumentParser(prog="python3 -m pipeline", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["run", "status", "preview", "fingerprint", "salesnav-urls"])
    parser.add_argument("--icp", default="icp/security-questionnaires-finserv.json")
    parser.add_argument("--campaign", default="campaign.example.json")
    parser.add_argument("--templates", default="templates")
    parser.add_argument("--db", default="run/pipeline.db")
    parser.add_argument("--out", default="output")
    parser.add_argument("--seed", help="CSV of companies: company, domain, and optionally us_50_500 or employees, ats, ats_slug, urls")
    parser.add_argument("--seed-date", help="date the seed list's size column was checked (default: today)")
    parser.add_argument("--discover", action="store_true", help="find companies with Exa from the ICP's queries")
    parser.add_argument("--contacts-csv", action="append", default=[], help="contacts from another source, such as a Sales Navigator export; repeatable")
    parser.add_argument("--sizes-csv", action="append", default=[], help="headcount, HQ and LinkedIn company id per domain, such as Apollo data an agent fetched; repeatable")
    parser.add_argument("--cap", action="append", default=[], metavar="PROVIDER=N", help="most units to spend, e.g. apollo=500")
    parser.add_argument("--limit", type=int, default=None, help="most companies per stage in this run")
    parser.add_argument("--batch", type=int, default=40)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--offline", action="store_true", help="skip the gate's live lookups (DNS, job board)")
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--follow-up", action="store_true")
    args = parser.parse_args()
    load_env()
    sys.exit({"run": run, "status": status, "preview": preview, "fingerprint": approve, "salesnav-urls": searches}[args.command](args))


if __name__ == "__main__":
    main()
