#!/usr/bin/env python3
"""Qualification step: does a company publicly say it has its own SOC 2 Type II,
and is there a live job post that says someone there answers security questionnaires?

A row passes only if the us_50_500 input column is "yes" and the company's own site says
SOC 2 Type II in a sentence. A bare badge goes to REVIEW, because trust centers show the same
badge, greyed out, for audits still in progress. Everything else ambiguous goes to REVIEW too.

Standard library only, no API keys.
    python3 verify_fit.py data/candidates.csv data/results.csv
"""
import argparse
import csv
import hashlib
import html
import json
import pathlib
import re
import time
import urllib.error
import urllib.request
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlsplit

USER_AGENT = "Mozilla/5.0 (compatible; fit-verifier/1.0)"
TIMEOUT = 15
MAX_BYTES = 3_000_000
GUESSED_PATHS = ["/security", "/trust", "/trust-center", "/compliance", "/security-compliance",
                 "/company/security", "/about", "/"]

TYPE2 = re.compile(r"\bSOC[\s\-]*(?:2|II)\b\W{0,3}(?:\w+\W+){0,6}?type[\s\-]*(?:2|II)\b"
                   r"|\btype[\s\-]*(?:2|II)\b\W{0,3}(?:\w+\W+){0,4}?SOC[\s\-]*(?:2|II)\b", re.I)
ANY_SOC2 = re.compile(r"\bSOC[\s\-]*(?:2|II)\b", re.I)
PENDING = re.compile(r"in progress|in process|working (?:toward|on)|pursuing|preparing for|on track|"
                     r"currently undergoing|observation period|will (?:be|complete|obtain|achieve)|"
                     r"expect(?:s|ed)? to|plan(?:s|ned|ning)? to|roadmap|coming soon", re.I)
THIRD_PARTY = re.compile(r"\bAWS\b|amazon web services|azure|google cloud|\bGCP\b|data cent(?:er|re)s?|"
                         r"hosting provider|cloud provider|subprocessor|sub-processor|our vendors|"
                         r"vendors? (?:must|are required)|partners? (?:must|are required)", re.I)
OWN = re.compile(r"\b(?:we|our|us)\b", re.I)
QUESTIONNAIRE = re.compile(r"security questionnaires?|due diligence questionnaires?|\bDDQs?\b|"
                           r"security assessments? questionnaires?|vendor (?:security |risk )?questionnaires?|"
                           r"information security questionnaires?|client questionnaires?|"
                           r"(?:compliance|security|risk)[\w ,/&-]{0,40} questionnaires?", re.I)
COMPETITORS = re.compile(r"\b(Conveyor|SafeBase|Loopio|Responsive\.io|Vanta Questionnaire|HyperComply|"
                         r"SecurityPal|Whistic|1up|Skypher|Targhee|TrustCloud)\b")

_robots = {}


def allowed(url):
    """Follow robots.txt. No robots.txt, or one we cannot read, counts as allowed."""
    host = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    if host not in _robots:
        parser = urllib.robotparser.RobotFileParser()
        status, body, _ = fetch(host + "/robots.txt", check_robots=False)
        parser.parse(body.splitlines() if status == 200 else [])
        _robots[host] = parser
    return _robots[host].can_fetch(USER_AGENT, url)


def fetch(url, check_robots=True):
    """Return (status, text, final_url). Status 0 is a network error, -1 is blocked by robots.txt."""
    if check_robots and not allowed(url):
        return -1, "", url
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_BYTES)
            return response.status, raw.decode(response.headers.get_content_charset() or "utf-8", "replace"), response.url
    except urllib.error.HTTPError as error:
        return error.code, "", url
    except Exception:
        return 0, "", url


def to_text(markup):
    markup = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", markup)
    markup = re.sub(r"(?i)</(p|div|li|h[1-6]|tr|section|td)>|<br\s*/?>", ". ", markup)
    text = html.unescape(re.sub(r"<[^>]+>", " ", markup)).replace("\u00ae", "").replace("\u2122", "")
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"(?:\s*\.\s*){2,}", ". ", text)


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def excerpt(sentence, pattern, width=240):
    """Short quote around the match, so the CSV stays readable."""
    if len(sentence) <= width:
        return sentence
    middle = pattern.search(sentence).start()
    start = max(0, middle - width // 2)
    return ("..." if start else "") + sentence[start:start + width].strip() + "..."


def classify_soc2(text):
    """Return (label, sentence). Only `type2` can pass without a person deciding."""
    found = {}
    for sentence in sentences(text):
        if TYPE2.search(sentence):
            if PENDING.search(sentence):
                label = "pending"
            elif THIRD_PARTY.search(sentence) and not OWN.search(sentence):
                label = "third_party"
            elif THIRD_PARTY.search(sentence):
                label = "unclear_owner"
            elif len(sentence.split()) <= 6:
                label = "badge_only"
            else:
                label = "type2"
            found.setdefault(label, sentence)
        elif ANY_SOC2.search(sentence):
            found.setdefault("soc2_type_not_stated", sentence)
    for label in ("type2", "badge_only", "unclear_owner", "pending", "third_party", "soc2_type_not_stated"):
        if label in found:
            return label, found[label]
    return "none", ""


def job_feed(ats, slug):
    """Yield (title, url, updated, text) from the company's own public job board."""
    if ats == "greenhouse":
        status, body, _ = fetch(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", False)
        for job in json.loads(body)["jobs"] if status == 200 else []:
            yield job["title"], job["absolute_url"], (job.get("first_published") or job.get("updated_at") or "")[:10], to_text(html.unescape(job.get("content") or ""))
    elif ats == "lever":
        status, body, _ = fetch(f"https://api.lever.co/v0/postings/{slug}?mode=json", False)
        for job in json.loads(body) if status == 200 else []:
            lists = " ".join(f"{item['text']}. {item['content']}" for item in job.get("lists", []))
            created = datetime.fromtimestamp(job["createdAt"] / 1000, timezone.utc).date().isoformat()
            yield job["text"], job["hostedUrl"], created, to_text(f"{job.get('description', '')} {lists} {job.get('additional', '')}")
    elif ats == "ashby":
        status, body, _ = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", False)
        for job in json.loads(body)["jobs"] if status == 200 else []:
            yield job["title"], job["jobUrl"], (job.get("publishedAt") or "")[:10], to_text(job.get("descriptionHtml") or "")


def find_job_signal(ats, slug):
    """Job posts that name questionnaires (most mentions first), and any post that names SOC 2 Type II."""
    hits = []
    soc2 = None
    open_jobs = 0
    for title, url, date, text in job_feed(ats, slug):
        open_jobs += 1
        if soc2 is None and classify_soc2(text)[0] == "type2":
            soc2 = (url, classify_soc2(text)[1])
        matches = [s for s in sentences(text) if QUESTIONNAIRE.search(s)]
        if matches:
            tool = COMPETITORS.search(text)
            hits.append((len(matches), title, url, date, excerpt(matches[0], QUESTIONNAIRE), tool.group(1) if tool else ""))
    return open_jobs, sorted(hits, key=lambda hit: (-hit[0], hit[1])), soc2


def same_site(url, domain):
    host = urlsplit(url).netloc.lower().split(":")[0]
    return host == domain or host.endswith("." + domain) or domain.split(".")[0] in host


def check_company(row, evidence_dir):
    domain = row["domain"].strip().lower()
    given = [u for u in row.get("urls", "").split(";") if u.strip()]
    guessed = [f"https://{domain}{path}" for path in GUESSED_PATHS] + [f"https://trust.{domain}/", f"https://security.{domain}/"]
    best = {"label": "none", "sentence": "", "url": "", "sha": ""}
    order = ["none", "soc2_type_not_stated", "third_party", "pending", "other_site", "unclear_owner", "badge_only", "type2"]
    read = blocked = 0
    for url in given + guessed:
        status, body, final_url = fetch(url.strip())
        if status != 200:
            blocked += status in (-1, 401, 403, 429)
            continue
        read += 1
        text = to_text(body)
        label, sentence = classify_soc2(text)
        if label == "type2" and not same_site(final_url, domain):
            label = "other_site"
        if order.index(label) > order.index(best["label"]):
            best = {"label": label, "sentence": sentence, "url": final_url, "sha": hashlib.sha256(text.encode()).hexdigest()[:12]}
            if evidence_dir:
                (evidence_dir / f"{domain}.txt").write_text(f"{final_url}\n{datetime.now(timezone.utc).isoformat()}\n\n{sentence}\n")
        if label == "type2":
            break
    open_jobs, jobs, job_soc2 = find_job_signal(row["ats"], row["ats_slug"]) if row.get("ats") else (0, [], None)
    if job_soc2 and best["label"] not in ("type2", "badge_only"):
        # A job post is the company's own statement, but it may describe work to come, so a person decides.
        best = {"label": "job_post_only", "sentence": job_soc2[1], "url": job_soc2[0], "sha": ""}
    top = jobs[0] if jobs else (0, "", "", "", "", "")
    size = row.get("us_50_500", "").strip().lower()
    decision = {"type2": "PASS", "none": "NOT_FOUND"}.get(best["label"], "REVIEW")
    if size == "no":
        decision = "SIZE_OR_HQ_FAIL"
    elif size != "yes" and decision == "PASS":
        decision = "REVIEW"
    return {
        "company": row["company"], "domain": domain, "decision": decision, "us_50_500": size or "unknown", "soc2_label": best["label"],
        "soc2_url": best["url"], "soc2_excerpt": excerpt(best["sentence"], ANY_SOC2) if best["sentence"] else "",
        "page_sha": best["sha"], "pages_read": read, "pages_blocked": blocked, "open_jobs": open_jobs,
        "questionnaire_jobs": len(jobs), "job_title": top[1], "job_url": top[2], "job_date": top[3],
        "job_excerpt": top[4], "tool_named_in_job": top[5],
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input")
    parser.add_argument("output")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--evidence", default="evidence", help="folder for matched sentences; empty string turns it off")
    args = parser.parse_args()
    with open(args.input, newline="") as handle:
        rows = list(csv.DictReader(handle))
    seen, unique = set(), []
    for row in rows:
        key = row["domain"].strip().lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(row)
    evidence_dir = pathlib.Path(args.evidence) if args.evidence else None
    if evidence_dir:
        evidence_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(lambda row: check_company(row, evidence_dir), unique))
    if not results:
        raise SystemExit("No rows with a domain in the input file.")
    with open(args.output, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    counts = {d: sum(r["decision"] == d for r in results) for d in ("PASS", "REVIEW", "NOT_FOUND", "SIZE_OR_HQ_FAIL")}
    print(f"{len(results)} companies in {time.time() - started:.0f}s "
          f"({len(rows) - len(unique)} duplicate or blank rows dropped): {counts}; "
          f"{sum(r['questionnaire_jobs'] > 0 for r in results)} with a questionnaire job post")


if __name__ == "__main__":
    main()
