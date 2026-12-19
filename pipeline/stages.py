"""The pipeline stages. Each one either confirms a fact with a source, or takes the company out.

Two ways out, and neither needs a person:
  drop  the company fails the ICP (wrong size, wrong country, sells the same thing)
  hold  a fact could not be confirmed this run (page unreadable, no key, cap reached); retried next run
"""
import csv
import hashlib
import os
import pathlib
import re
from concurrent.futures import ThreadPoolExecutor

import verify_fit
from verify_fit import ANY_SOC2, PENDING, QUESTIONNAIRE, TYPE2, classify_soc2, excerpt, fetch, same_site, sentences

from . import spintax, web
from .providers import NoKey, OverBudget
from .store import age_days, now

STAGES = ["firmographics", "fit", "segment", "prioritise", "contacts", "emails", "personalise"]
PASS_LABELS = ("type2", "report_listed", "stated_short")
COMPLETED = re.compile(r"\b(?:audited|certified|compliant|attested|attestation|accredited|completed)\b", re.I)
REPORT_ROW = re.compile(r"\breport\b|\.pdf\b|attestation", re.I)
ATS_LINK = re.compile(r"(?:boards(?:-api)?|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)"
                      r"|jobs\.lever\.co/([\w-]+)|jobs\.ashbyhq\.com/([\w.-]+)", re.I)
NOT_A_STATEMENT = re.compile(r"\?|how to|what is|guide|checklist|webinar|e-?book|your (?:own )?SOC|help(?:s|ing)? you|"
                             r"(?:get|achiev|earn)(?:e|ing)? (?:your |a )?SOC|\bvs\.?\b|template", re.I)
RANK = ["none", "soc2_type_not_stated", "third_party", "other_site", "job_post_only", "unclear_owner", "badge_only",
        "not_a_statement", "stated_short", "report_listed", "pending", "type2"]
FIRST_NAME = re.compile(r"^[A-Z][a-z]+(?:[-' ][A-Z][a-z]+)?$")


class Drop(Exception):
    pass


class Hold(Exception):
    pass


class Context:
    def __init__(self, store, icp, campaign, providers, evidence_dir=None, templates=None, contacts_csv=None, workers=8):
        self.store, self.icp, self.campaign, self.providers = store, icp, campaign, providers
        self.evidence_dir, self.templates, self.contacts_csv, self.workers = evidence_dir, templates or {}, contacts_csv, workers


def settle(store, company, stage, error=None):
    """Record how a stage ended for one company."""
    if error is None:
        company["done"][stage] = now()
        company["status"], company["reason"], company["stage"] = "active", "", stage
        store.log(company["domain"], stage, "ok")
    else:
        kind = "dropped" if isinstance(error, Drop) else "held"
        reason = str(error) if isinstance(error, (Drop, Hold, NoKey, OverBudget)) else f"error: {type(error).__name__}: {error}"
        company["status"], company["reason"], company["stage"] = kind, reason, stage
        store.log(company["domain"], stage, kind, reason)
    store.save(company)


def each(companies, ctx, stage, work, workers=1):
    """Run one stage over many companies. One company failing never stops the others."""
    def safe(company):
        try:
            work(company, ctx)
            return company, None
        except Exception as error:  # every failure becomes a recorded hold or drop
            return company, error
    if workers > 1:
        with ThreadPoolExecutor(workers) as pool:
            for company, error in pool.map(safe, companies):  # saved as each one finishes
                settle(ctx.store, company, stage, error)
    else:
        for company in companies:
            done, error = safe(company)
            settle(ctx.store, done, stage, error)


# 1. Size and headquarters ---------------------------------------------------------------------

def firmographics(company, ctx):
    rules = ctx.icp["constraints"]
    sources = list(company.get("size_sources", []))
    apollo = ctx.providers.get("apollo")
    if apollo and apollo.ready() and not any(source["name"] == "Apollo" for source in sources):
        try:
            found = apollo.company(company["domain"])
            sources.append({"name": "Apollo", "employees": found["employees"], "hq_country": found["hq_country"],
                            "hq": ", ".join(part for part in (found["hq_city"], found["hq_state"]) if part),
                            "parent": found["parent"], "date": now()[:10]})
            company["linkedin_id"] = company.get("linkedin_id") or found["linkedin_id"]
        except OverBudget:
            pass  # judge on the sources already held
    if not sources:
        raise Hold("no size or HQ source: Apollo is off (needs APOLLO_API_KEY and --cap apollo=N) and the seed list has no size column")
    low, high = rules["employees_min"], rules["employees_max"]
    verdicts = []
    for source in sources:
        if source.get("parent") and company["domain"] not in ctx.icp.get("ownership_checked", {}):
            raise Hold(f"{source['name']} lists a parent company ({source['parent']}): "
                       "confirm ownership, then add the domain to ownership_checked in the ICP")
        if "in_range" in source:
            verdicts.append(bool(source["in_range"]))
            continue
        people, country = source.get("employees"), (source.get("hq_country") or "").strip().lower()
        if country and country not in rules["hq_countries"]:
            raise Drop(f"HQ in {source['hq_country']} per {source['name']}")
        if people:
            verdicts.append(low <= people <= high)
    if not verdicts:
        raise Hold("sources give no headcount")
    if not any(verdicts):
        raise Drop("outside the size range or the US: " + _sizes(sources))
    if not all(verdicts):
        raise Hold("size sources disagree: " + _sizes(sources))
    counts = [source["employees"] for source in sources if source.get("employees")]
    if len(counts) == 1 and len(sources) == 1:
        edge = rules["edge_margin"]
        if counts[0] < low * (1 + edge) or counts[0] > high * (1 - edge):
            raise Hold(f"one source and within {edge:.0%} of the size limit: {counts[0]}")
    company["size_sources"] = sources


def _sizes(sources):
    return "; ".join(f"{s['name']}: {s.get('employees') or ('in range' if s.get('in_range') else 'out of range')}" for s in sources)


# 2. SOC 2 Type II and the job-post signal ------------------------------------------------------

def classify_rendered(text):
    """Classify a page rendered in a browser, where each visible element is its own line.

    A bare badge never passes: trust centers show the same badge for audits still in progress.
    A listed report document passes, unless anything nearby says the audit is not finished.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    found = {}
    for index, line in enumerate(lines):
        if not TYPE2.search(line):
            continue
        nearby = " ".join(lines[max(0, index - 2):index + 3])
        label = classify_soc2(line)[0]
        if PENDING.search(nearby):
            label = "pending"
        elif label == "badge_only" and REPORT_ROW.search(line):
            label = "report_listed"  # a short line naming the report document itself
        found.setdefault(label, line)
    if "type2" in found:
        return "type2", found["type2"]
    for label in ("pending", "report_listed", "badge_only", "unclear_owner", "third_party"):
        if label in found:
            return label, found[label]
    return "none", ""


def find_ats(domain):
    """Find the company's job board from links on its own site. A guessed board is never used."""
    for path in ("/careers", "/jobs", "/company/careers", "/about/careers", "/"):
        status, body, _ = fetch(f"https://{domain}{path}")
        match = ATS_LINK.search(body) if status == 200 else None
        if match:
            greenhouse, lever, ashby = match.groups()
            slug = greenhouse or lever or ashby
            if slug.lower() not in ("embed", "v1", "boards"):
                return ("greenhouse" if greenhouse else "lever" if lever else "ashby"), slug
    return "", ""


def _static_fit(company, evidence_dir):
    if not company.get("ats"):
        company["ats"], company["ats_slug"] = find_ats(company["domain"])
    row = {"company": company["name"], "domain": company["domain"], "us_50_500": "yes",
           "ats": company.get("ats", ""), "ats_slug": company.get("ats_slug", ""), "urls": ";".join(company.get("urls", []))}
    return verify_fit.check_company(row, evidence_dir)


def fit(companies, ctx):
    """Static pass for every company, then one browser pass for the pages plain HTTP could not settle."""
    results = {}

    def static(company):
        try:
            return company, _static_fit(company, ctx.evidence_dir), None
        except Exception as error:
            return company, None, error
    with ThreadPoolExecutor(ctx.workers) as pool:
        for company, result, error in pool.map(static, companies):
            results[company["domain"]] = (company, result, error)
    wanted = {}
    for company, result, error in results.values():
        if result and result["soc2_label"] not in PASS_LABELS:
            domain = company["domain"]
            urls = company.get("urls", []) + [result["soc2_url"], f"https://trust.{domain}/", f"https://security.{domain}/",
                                              f"https://{domain}/security", f"https://{domain}/trust", f"https://{domain}/trust-center"]
            wanted[domain] = [url for url in dict.fromkeys(urls) if url]
    try:
        rendered = web.render([url for urls in wanted.values() for url in urls], workers=ctx.workers)
    except Exception as error:  # the browser failing must not lose the static results
        rendered = {}
        ctx.store.log("", "fit", "browser_failed", str(error))
    for domain, (company, result, error) in results.items():
        if error is not None:
            settle(ctx.store, company, "fit", error)
            continue
        soc2 = {"label": result["soc2_label"], "url": result["soc2_url"], "quote": result["soc2_excerpt"], "how": "plain HTTP"}
        if soc2["label"] not in PASS_LABELS:
            pages = [rendered[url] for url in wanted.get(domain, []) if url in rendered]
            for final_url, text in pages:
                label, line = classify_rendered(text)
                if label in PASS_LABELS and not same_site(final_url, domain):
                    continue
                if RANK.index(label) > RANK.index(soc2["label"]):
                    soc2 = {"label": label, "url": final_url, "quote": excerpt(line, TYPE2), "how": "headless browser"}
            soc2["pages_rendered"] = len(pages)
        if soc2["label"] == "badge_only" and COMPLETED.search(soc2["quote"]) and not PENDING.search(soc2["quote"]):
            soc2["label"] = "stated_short"  # "SOC 2 Type II audited." says it is done; a bare badge does not
        if soc2["label"] in PASS_LABELS and NOT_A_STATEMENT.search(soc2["quote"]):
            soc2["label"] = "not_a_statement"  # a question or a how-to guide is not the company saying it has the report
        soc2["checked_at"] = now()
        company["soc2"] = soc2
        company["job"] = ({"title": result["job_title"], "url": result["job_url"], "date": result["job_date"],
                           "quote": result["job_excerpt"], "tool_named": result["tool_named_in_job"], "checked_at": now()}
                          if result["job_url"] else {})
        if ctx.evidence_dir and soc2["label"] in PASS_LABELS:
            (pathlib.Path(ctx.evidence_dir) / f"{domain}.txt").write_text(f"{soc2['url']}\n{soc2['checked_at']}\n\n{soc2['quote']}\n")
        outcome = None
        if soc2["label"] not in PASS_LABELS:
            outcome = Hold(f"SOC 2 Type II not confirmed ({soc2['label']})")
        settle(ctx.store, company, "fit", outcome)


# 3. Segment: does the company's own site say it sells to regulated buyers? -------------------

def segment_evidence(text, rules):
    """The shortest sentence that names a regulated buyer as someone the company serves. Returns (buyer, sentence)."""
    best, buyers = None, rules["buyers"]
    relationship, not_buyers = re.compile(rules["relationship"], re.I), re.compile(rules["not_buyers"], re.I)
    for sentence in sentences(text):
        words = len(sentence.split())
        if not 4 <= words <= 40 or "?" in sentence or not relationship.search(sentence) or not_buyers.search(sentence):
            continue
        for buyer in buyers:
            if re.search(rf"\b{re.escape(buyer)}\b", sentence, re.I):
                if best is None or words < best[2]:
                    best = (buyer, sentence, words)
                break
    return (best[0], best[1]) if best else ("", "")


def segment(company, ctx):
    domain, rules = company["domain"], ctx.icp
    if domain in rules["exclusions"]["domains"]:
        raise Drop("on the excluded list")
    same_thing = re.compile(rules["exclusions"]["sells_the_same_thing"], re.I)
    buyers = rules["segment"]["buyers"]
    urls = [f"https://{domain}{path}" for path in rules["segment"]["pages"]]
    pages = [web.static_text(url) for url in urls]
    if sum(len(text) for _, text in pages) < 600:  # the site needs JavaScript: read the home page in a browser as well
        pages += [(final, " ".join(line.strip() + "." for line in text.splitlines() if line.strip()))
                  for final, text in web.render(urls[:1], workers=1).values()]
    for final_url, text in pages:
        hit = same_thing.search(text)
        if hit:
            raise Drop(f"sells the same kind of product: \"{hit.group(0)}\"")
    for final_url, text in pages:
        buyer, sentence = segment_evidence(text, rules["segment"])
        if buyer and same_site(final_url, domain):
            company["segment"] = {"buyer": buyer.lower(), "customer_type": buyers[buyer], "quote": excerpt(sentence, re.compile(re.escape(buyer), re.I)),
                                  "url": final_url, "checked_at": now()}
            return
    raise Hold("own site does not say it sells to banks, credit unions, lenders or insurers")


# 4. Priority ---------------------------------------------------------------------------------------

def prioritise(company, ctx):
    job, signals = company.get("job") or {}, ctx.icp["signals"]
    age = age_days(job.get("date")) if job.get("url") else None
    if age is not None and age <= signals["job_post_fresh_days"]:
        tier, why = "A", "open job post names questionnaires, published in the last %d days" % signals["job_post_fresh_days"]
    elif age is not None and age <= signals["job_post_stale_days"]:
        tier, why = "B", "open job post names questionnaires, but it is older"
    else:
        tier, why = "C", "fits the segment; no open job post names questionnaires"
    if job.get("tool_named"):
        why += f"; post names {job['tool_named']}"
    company["tier"], company["tier_reason"] = tier, why
    company["score"] = {"A": 300, "B": 200, "C": 100}[tier] - (40 if job.get("tool_named") else 0) - min(age or 0, 99) / 100


# 5. Contacts --------------------------------------------------------------------------------------

def ladder_rank(title, rules):
    if not title or re.search(rules["never"], title, re.I):
        return None
    for rank, pattern in enumerate(rules["title_ladder"]):
        if re.search(rf"\b(?:{pattern})\b", title, re.I):
            return rank
    return None


def imported_contacts(paths, company):
    """Contacts from other sources: a Sales Navigator export, or people an agent looked up through Apollo.
    A row belongs to the company when its domain matches, or its LinkedIn company id does. Never on the name:
    two companies can share one."""
    names = {"domain": ("domain", "company_domain", "website", "company_website"), "company_id": ("company_id", "linkedin_company_id"),
             "first_name": ("first_name", "firstname", "first"), "last_name": ("last_name", "lastname", "last"),
             "title": ("title", "job_title", "position", "headline"), "email": ("email", "work_email", "email_address"),
             "linkedin_url": ("linkedin_url", "linkedin", "profile_url", "url"), "source": ("source",)}
    people = []
    for path in [paths] if isinstance(paths, (str, os.PathLike)) else paths or []:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            for raw in csv.DictReader(handle):
                row = {re.sub(r"[^a-z]+", "_", (key or "").strip().lower()).strip("_"): (value or "").strip() for key, value in raw.items()}
                person = {field: next((row[name] for name in options if row.get(name)), "") for field, options in names.items()}
                site = re.sub(r"^https?://(?:www\.)?|/.*$", "", person["domain"].lower())
                same_id = person.pop("company_id") == str(company.get("linkedin_id") or "-")
                if site == company["domain"] or (not site and same_id):
                    origin = person["source"] or ("Sales Navigator" if "salesProfile" in row.get("entity_urn", "") else "import")
                    people.append(dict(person, domain=company["domain"], email=person["email"].lower(), source=origin))
    return people


def _who(person):
    """One key per person. A source that hides the last name falls back to its own id for that person."""
    return person.get("first_name", "").strip().lower(), (person.get("last_name") or person.get("id") or "").strip().lower()


def contacts(company, ctx):
    rules, domain = ctx.icp["contacts"], company["domain"]
    people = imported_contacts(ctx.contacts_csv, company)
    apollo = ctx.providers.get("apollo")
    if apollo and apollo.ready():
        people += [dict(person, source="Apollo") for person in apollo.people(domain, rules["search_titles"])]
    ranked = {}
    for person in people:
        rank = ladder_rank(person.get("title", ""), rules)
        if rank is None:
            continue
        known = ranked.get(_who(person))
        if known:  # the same person from two sources: keep every fact either one has
            known.update({key: value for key, value in person.items() if value and not known.get(key)})
            known["ladder_rank"] = min(known["ladder_rank"], rank)
        else:
            ranked[_who(person)] = dict(person, ladder_rank=rank, found_at=now())
    if not ranked:
        raise Hold("no contact on the title ladder" if people or (apollo and apollo.ready())
                   else "no contact source: Apollo is off (needs APOLLO_API_KEY and --cap apollo=N) and no --contacts-csv row matches")
    chosen = sorted(ranked.values(), key=lambda person: person["ladder_rank"])
    company["contacts"] = chosen[:rules["per_company"] * 2]  # spares, in case an email fails verification


# 6. Emails ----------------------------------------------------------------------------------------

def emails(company, ctx):
    rules, domain = ctx.icp["contacts"], company["domain"]
    apollo, verifier = ctx.providers.get("apollo"), ctx.providers.get("bounceban")
    looked_up = {_who(person): person for person in imported_contacts(ctx.contacts_csv, company) if person["email"]}
    for person in company["contacts"]:
        if not person.get("email") and _who(person) in looked_up:
            person.update(email=looked_up[_who(person)]["email"], email_source=looked_up[_who(person)]["source"])
    if not (verifier and verifier.ready()):
        raise NoKey("email verification is off: needs BOUNCEBAN_API_KEY and --cap bounceban=N")
    kept, stopped = [], ""
    for person in company["contacts"]:
        if len(kept) >= rules["per_company"]:
            break
        person.pop("rejected", None)
        try:
            if _verified(person, domain, apollo, verifier, ctx.icp):
                kept.append(person)
        except OverBudget as error:  # keep what is already verified and paid for
            stopped = str(error)
            break
    company["contacts"] = kept + [person for person in company["contacts"] if person not in kept]
    for person in company["contacts"][len(kept):]:
        person.setdefault("rejected", "not needed" if kept else "not checked")
    if not kept:
        raise Hold(stopped or "no verified work email")


def _verified(person, domain, apollo, verifier, icp):
    rules = icp["contacts"]
    if not person.get("email") and apollo and apollo.ready() and (person.get("id") or person.get("last_name")):
        revealed = apollo.reveal(domain, person.get("id") or "", person.get("first_name", ""), person.get("last_name", ""))
        if revealed["employer_domain"] and revealed["employer_domain"] != domain:
            person["rejected"] = f"now at {revealed['employer_domain']}"
            return False
        person.update({key: value for key, value in revealed.items() if value})
    email = (person.get("email") or "").lower()
    if not email or email.split("@")[-1] != domain:
        person["rejected"] = "no work email at the company's domain"
        return False
    if not person.get("verification") or age_days(person["verification"]["at"]) > icp["freshness_days"]["email_verification"]:
        person["verification"] = dict(verifier.verify(email, domain), at=now())
    check = person["verification"]
    fine = check["result"] == "deliverable" or (check["result"] == "risky" and check["score"] >= rules["accept_risky_score_from"])
    if not fine or check["is_role"] or check["is_free"] or check["is_disposable"]:
        person["rejected"] = f"verification: {check['result']}, score {check['score']}"
        return False
    return True


# 7. Messages --------------------------------------------------------------------------------------

def fact_line(company, icp):
    """The one personal sentence. Everything quoted in it is copied from the company's own page."""
    job, seg = company.get("job") or {}, company["segment"]
    if company["tier"] in ("A", "B") and job.get("quote"):
        phrase = QUESTIONNAIRE.search(job["quote"])
        if phrase:
            return icp["message"]["fact_job"], {"job_title": job["title"].strip(), "phrase": phrase.group(0)}, \
                {"kind": "job post", "url": job["url"], "quote": job["quote"]}
    return icp["message"]["fact_segment"], {"buyer": seg["buyer"]}, {"kind": "own site", "url": seg["url"], "quote": seg["quote"]}


def personalise(company, ctx):
    sender = {key: ctx.campaign.get(key, "") for key in ("sender_name", "sender_company", "postal_address")}
    template, extra, source = fact_line(company, ctx.icp)
    for person in company["contacts"]:
        if person.get("rejected"):
            continue
        seed = hashlib.sha256(person["email"].encode()).hexdigest()
        fields = {"company": company["name"], "first_name": person.get("first_name", ""),
                  "customer_type": company["segment"]["customer_type"], **sender, **extra}
        fields["fact_line"] = spintax.fill(spintax.spin(template, seed), fields)
        first = spintax.fill(spintax.spin(ctx.templates["first_email"], seed), fields)
        subject, _, body = first.partition("\n\n")
        fields["first_subject"] = subject.removeprefix("Subject: ").strip()
        follow = spintax.fill(spintax.spin(ctx.templates["follow_up"], seed), fields)
        person["message"] = {"subject": fields["first_subject"], "body": body.strip(),
                             "follow_up_subject": follow.partition("\n\n")[0].removeprefix("Subject: ").strip(),
                             "follow_up_body": follow.partition("\n\n")[2].strip(),
                             "fact_line": fields["fact_line"], "fact_source": source, "written_at": now()}
