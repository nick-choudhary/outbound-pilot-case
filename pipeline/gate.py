"""The launch gate. Nothing is exported unless every hard check passes.

Record checks decide which contacts are exported; a failing record is left out and the reason is
written down. Campaign checks decide whether anything is exported at all.
"""
import csv
import hashlib
import json
import pathlib
import re
import urllib.parse

import verify_fit

from .stages import FIRST_NAME, PASS_LABELS, ladder_rank
from .store import age_days


def templates_sha(templates):
    joined = "\n---\n".join(templates[name] for name in sorted(templates))
    return hashlib.sha256(joined.encode()).hexdigest()


_open_jobs = {}


def job_still_open(company):
    """Ask the company's job board again. A post that has closed must not be quoted."""
    key = (company.get("ats", ""), company.get("ats_slug", ""))
    if key not in _open_jobs:
        _open_jobs[key] = {url for _, url, _, _ in verify_fit.job_feed(*key)}
    return company["job"]["url"] in _open_jobs[key]


def record_checks(company, person, icp, suppressed, live=True):
    """Return [(check, ok, detail)] for one contact at one company."""
    fresh, rules = icp["freshness_days"], icp["constraints"]
    soc2, seg, job = company.get("soc2") or {}, company.get("segment") or {}, company.get("job") or {}
    message, verification = person.get("message") or {}, person.get("verification") or {}
    domain, email = company["domain"], (person.get("email") or "").lower()
    sizes = company.get("size_sources") or []
    counts = [source["employees"] for source in sizes if source.get("employees")]
    body = message.get("body", "")
    text = f"{message.get('subject', '')}\n{body}\n{message.get('follow_up_body', '')}"
    source = message.get("fact_source") or {}
    quoted = re.findall(r"\"([^\"]+)\"", message.get("fact_line", ""))
    checks = [
        ("ICP: size and HQ have a dated source", bool(sizes) and all(age_days(s.get("date")) <= fresh["size"] for s in sizes),
         "; ".join(f"{s['name']} {s.get('date', 'undated')}" for s in sizes) or "no source"),
        ("ICP: every source puts the company in the US and in the size range",
         all(s.get("in_range") or rules["employees_min"] <= (s.get("employees") or 0) <= rules["employees_max"] for s in sizes)
         and all((s.get("hq_country") or "us").strip().lower() in rules["hq_countries"] for s in sizes), str(counts or "range confirmed in the seed list")),
        ("ICP: SOC 2 Type II stated by the company itself", soc2.get("label") in PASS_LABELS and bool(soc2.get("quote")) and bool(soc2.get("url")), soc2.get("label", "missing")),
        ("ICP: SOC 2 statement checked recently", age_days(soc2.get("checked_at")) <= fresh["soc2"], str(soc2.get("checked_at"))),
        ("ICP: own site names a regulated buyer", bool(seg.get("quote")) and bool(seg.get("url")) and age_days(seg.get("checked_at")) <= fresh["segment"], seg.get("buyer", "missing")),
        ("ICP: not on the excluded list", domain not in icp["exclusions"]["domains"], domain),
        ("Priority: tier set", company.get("tier") in ("A", "B", "C"), str(company.get("tier"))),
        ("Suppression: company and address not on the do-not-contact list", domain not in suppressed and email not in suppressed, ""),
        ("Contact: title is on the ladder", ladder_rank(person.get("title", ""), icp["contacts"]) is not None, person.get("title", "")),
        ("Contact: first name is usable in a greeting", bool(FIRST_NAME.match(person.get("first_name", ""))), person.get("first_name", "")),
        ("Email: at the company's own domain", email.endswith("@" + domain), email.split("@")[-1]),
        ("Email: verified deliverable", verification.get("result") == "deliverable" or (verification.get("result") == "risky" and verification.get("score", -1) >= icp["contacts"]["accept_risky_score_from"]), str(verification.get("result"))),
        ("Email: verified recently", age_days(verification.get("at")) <= fresh["email_verification"], str(verification.get("at"))),
        ("Email: not a role, free or disposable address", not (verification.get("is_role") or verification.get("is_free") or verification.get("is_disposable")), ""),
        ("Message: written", bool(body) and bool(message.get("subject")), ""),
        ("Message: no empty field, bracket or spintax left", not re.search(r"\{|\}|\[[^\]]*\]|\bNone\b", text), ""),
        ("Message: length and subject within limits", len(body.split()) <= icp["message"]["max_words"] and len(message.get("subject", "")) <= icp["message"]["max_subject_chars"], f"{len(body.split())} words"),
        ("Message: no banned claim", not re.search(icp["message"]["banned"], text, re.I), ""),
        ("Message: has an opt-out line", "won't write again" in body, ""),
        ("Message: every quoted phrase is in the stored source", bool(source.get("url")) and all(phrase in source.get("quote", "") for phrase in quoted), source.get("kind", "missing")),
        ("Message: the fact sentence is in the email", bool(message.get("fact_line")) and message["fact_line"] in body, ""),
    ]
    if source.get("kind") == "own site":
        checks.append(("Message: the buyer it names is in the stored sentence from the company's site",
                       bool(seg.get("buyer")) and seg["buyer"] in source.get("quote", "").lower() and seg["buyer"] in message.get("fact_line", ""), seg.get("buyer", "")))
    if source.get("kind") == "job post":
        checks.append(("Signal: job post checked recently", age_days(job.get("checked_at")) <= fresh["job_post"], str(job.get("checked_at"))))
        if live:
            checks.append(("Signal: job post is still open today", job_still_open(company), job.get("url", "")))
    return checks


def dns_txt(name):
    """TXT records through DNS over HTTPS. Returns [] when the lookup fails."""
    url = "https://dns.google/resolve?" + urllib.parse.urlencode({"name": name, "type": "TXT"})
    status, body, _ = verify_fit.fetch(url, check_robots=False)
    try:
        return [answer.get("data", "").strip('"') for answer in json.loads(body).get("Answer", [])] if status == 200 else []
    except ValueError:
        return []


def campaign_checks(campaign, icp, templates, exported, live=True):
    approval, inbox, capacity = campaign.get("approval") or {}, campaign.get("inbox_test") or {}, campaign.get("capacity") or {}
    sender = [campaign.get(key, "") for key in ("sender_name", "sender_company", "postal_address")]
    domains = campaign.get("sending_domains") or []
    checks = [
        ("Sender name, company and postal address filled in", all(value and "[" not in value for value in sender), ""),
        ("Client approved these exact templates", bool(approval.get("approved_by")) and approval.get("templates_sha256") == templates_sha(templates),
         "approval is tied to the template text; any edit needs a new approval"),
        ("Inbox test passed in Gmail and Microsoft recently", bool(inbox.get("gmail_inbox")) and bool(inbox.get("microsoft_inbox")) and age_days(inbox.get("date")) <= icp["freshness_days"]["inbox_test"], str(inbox.get("date") or "no test recorded")),
        ("Sending domains listed", bool(domains), ", ".join(domains)),
        ("No address appears twice", len({row["email"] for row in exported}) == len(exported), ""),
        ("Volume fits the mailboxes", 2 * len(exported) <= capacity.get("mailboxes", 0) * capacity.get("sends_per_mailbox_per_day", 0) * capacity.get("sending_days", 0),
         f"{2 * len(exported)} sends including follow-ups"),
    ]
    if live:
        for domain in domains:
            checks.append((f"SPF record on {domain}", any(record.startswith("v=spf1") for record in dns_txt(domain)), ""))
            checks.append((f"DMARC record on {domain}", any(record.startswith("v=DMARC1") for record in dns_txt("_dmarc." + domain)), ""))
    arms = {"with a job post": len({row["domain"] for row in exported if row["tier"] in ("A", "B")}),
            "without": len({row["domain"] for row in exported if row["tier"] == "C"})}
    need = icp["experiment"]["min_companies_per_arm"]
    advisory = [(f"Experiment: at least {need} companies {name}", count >= need, str(count)) for name, count in arms.items()]
    return checks, advisory


def load_suppressed(path):
    if not path or not pathlib.Path(path).exists():
        return set()
    return {line.strip().lower() for line in pathlib.Path(path).read_text().splitlines() if line.strip()}


def run(store, icp, campaign, templates, out_dir, live=True):
    """Check everything, write the report, and export the campaign only if it is safe to send."""
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    suppressed = load_suppressed(campaign.get("suppression_file"))
    companies = store.all()
    ready = [company for company in companies if company["status"] == "active" and company.get("done", {}).get("personalise")]
    exported, rejected = [], []
    for company in sorted(ready, key=lambda c: -c.get("score", 0)):
        for person in company.get("contacts", []):
            if person.get("rejected"):
                continue
            try:
                failed = [(name, detail) for name, ok, detail in record_checks(company, person, icp, suppressed, live) if not ok]
            except Exception as error:  # a check that cannot run counts as a failed check
                failed = [("check could not run", f"{type(error).__name__}: {error}")]
            if not failed and person["email"] in {row["email"] for row in exported}:
                failed = [("Email: already in this campaign", person["email"].split("@")[-1])]
            if failed:
                rejected.append((company["domain"], person.get("email", ""), failed))
                continue
            message = person["message"]
            exported.append({"tier": company["tier"], "company": company["name"], "domain": company["domain"],
                             "first_name": person["first_name"], "last_name": person.get("last_name", ""), "title": person["title"],
                             "email": person["email"], "subject": message["subject"], "body": message["body"],
                             "follow_up_subject": message["follow_up_subject"], "follow_up_body": message["follow_up_body"],
                             "fact_source_url": message["fact_source"]["url"], "soc2_url": company["soc2"]["url"],
                             "verified_at": person["verification"]["at"]})
    hard, advisory = campaign_checks(campaign, icp, templates, exported, live)
    blocked = [name for name, ok, _ in hard if not ok]
    lines = ["# Launch gate report", "", f"ICP: {icp['name']}", "",
             f"**Decision: {'BLOCKED' if blocked or not exported else 'CLEAR TO LOAD'}**", "",
             "## Companies", "", "| State | Count |", "|---|---|"]
    for state in ("active", "held", "dropped"):
        lines.append(f"| {state} | {sum(company['status'] == state for company in companies)} |")
    reasons = {}
    for company in companies:
        if company["status"] != "active":
            key = (company["status"], company["stage"], re.sub(r"[:(\"].*", "", company["reason"]).strip())
            reasons[key] = reasons.get(key, 0) + 1
    lines += ["", "| Taken out at | Why | Count |", "|---|---|---|"]
    lines += [f"| {stage} ({state}) | {why} | {count} |" for (state, stage, why), count in sorted(reasons.items(), key=lambda item: -item[1])]
    lines += ["", "## Campaign checks", "", "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {name} | {'pass' if ok else 'FAIL'} | {detail} |" for name, ok, detail in hard]
    lines += [f"| {name} | {'pass' if ok else 'advisory'} | {detail} |" for name, ok, detail in advisory]
    lines += ["", "## Contacts", "", f"{len(exported)} passed every record check. {len(rejected)} were left out.", ""]
    if rejected:
        lines += ["| Company | Failed check | Detail |", "|---|---|---|"]
        lines += [f"| {domain} | {name} | {detail} |" for domain, _, failed in rejected for name, detail in failed]
    (out_dir / "gate_report.md").write_text("\n".join(lines) + "\n")
    target = out_dir / "campaign.csv"
    if blocked or not exported:
        target.unlink(missing_ok=True)  # a stale export must never sit next to a blocked report
        return False, blocked or ["no contact passed the record checks"], len(exported)
    with open(target, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(exported[0]))
        writer.writeheader()
        writer.writerows(exported)
    return True, [], len(exported)
