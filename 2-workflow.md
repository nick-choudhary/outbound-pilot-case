# 2. Workflow and working prototype

## The whole workflow

| Step | What happens | Done by |
|---|---|---|
| 1. Discover | Search for software vendors to banks, credit unions, lenders and insurers | Pipeline, with Exa |
| 2. Check size and HQ | Confirm US headquarters and 50 to 500 people | Pipeline, with Apollo or the list's own size column |
| **3. Check fit** | **Find the company's own SOC 2 Type II statement and any questionnaire job post** | **Script, then a browser step for JavaScript pages** |
| 4. Check segment | Find the sentence on its site that names a regulated buyer | Pipeline |
| 5. Prioritise | Sort into tiers by the job post and its date | Pipeline |
| 6. Pick contacts | Choose up to two people by a title ladder | Pipeline, with Apollo and Sales Navigator |
| 7. Get emails | Reveal and verify addresses, then check the do-not-contact list | Pipeline, with Apollo and BounceBan |
| 8. Write | Build both emails from the templates and the stored fact | Pipeline |
| 9. Launch gate | Run the launch checklist and write the campaign file only if it passes | Pipeline. The client approves the templates once |

I built step 3 first, because a wrong answer there puts a false claim in an email. It is the prototype below. I then built the rest around it as one command, described in [6. The unattended pipeline](6-pipeline.md).

## Run it

You need Python 3. There's nothing to install and no API key.

```bash
python3 verify_fit.py data/candidates.csv data/results.csv
python3 -m unittest discover tests
```

It reads live pages, so counts can change from day to day.

**Input:** [data/candidates.csv](data/candidates.csv), one row per company. `us_50_500` is `yes`, `no` or blank and comes from step 2. `ats` and `ats_slug` point to the company's Greenhouse, Lever or Ashby job board. `urls` holds any pages you already know about.

**Output:** [data/results.csv](data/results.csv), with a decision, the sentence found, its link and the time checked, plus the job post and its date. The sentence is also saved in [evidence](evidence).

| Decision | Meaning |
|---|---|
| PASS | A full SOC 2 Type II sentence on the company's own site, and size and HQ confirmed |
| REVIEW | Something is there, but a person has to look |
| NOT_FOUND | No SOC 2 statement on the pages it could read |
| SIZE_OR_HQ_FAIL | Outside the US or the size range |

A REVIEW row gets a second look in a browser. The [pipeline](6-pipeline.md) does that second look itself: it re-reads those rows in a headless browser and holds whatever it still can't confirm.

## Quality checks

- Duplicate domains are dropped.
- "In progress", "working toward" and similar wording goes to REVIEW. So does a SOC 2 that may belong to a hosting provider, and a page that redirects to another company.
- A bare badge goes to REVIEW, because a trust center can show a SOC 2 Type 2 badge while the audit is still in progress.
- A claim found only in a job post goes to REVIEW, because it may describe future work.
- Job dates use the first published date, because an edit makes an old post look new.
- The script follows robots.txt on company sites.
- Six tests cover these rules in the script, and 25 more cover the pipeline.

## Limits

- This script reads plain HTML. The [pipeline](6-pipeline.md) adds a headless browser for pages that need JavaScript, such as Lumin Digital's and Prelim's.
- NOT_FOUND means the script didn't find it. It doesn't mean the company has no SOC 2.
- It reads three job board systems and only open posts.
- Discovery and headcount are separate pipeline stages.

## Cost for 1,000 companies

**Measured on December 18, 2026:** fit, segment and tiers for 79 companies took 3 minutes 22 seconds on one machine and cost $0 in API or data fees.

**Estimated from list prices**

| Item | Assumption | Cost |
|---|---|---|
| Discovery | 30 Exa searches of 100 results, about $0.10 each | $3 |
| Size and HQ | 1,000 Apollo credits at $0.02 | $20 |
| Fit, segment, tiers, writing | About 45 minutes on one machine | $0 |
| Finding contacts | Apollo people search uses no credits | $0 |
| Email addresses | 250 companies, 2 people each: 500 credits at $0.02 | $10 |
| Verification | 500 BounceBan credits at $0.004 | $2 |
| **Total** | | **about $35** |

That's about 4 cents for each company screened and 14 cents for each one ready to contact. The Apollo subscription and the Sales Navigator seat are monthly costs on top, shared across clients.

**What the estimate rests on**

- 250 of 1,000 reach a tier. That share is my assumption. At 10%, the total is about $28 and each company ready to contact costs about 28 cents.
- Exa's price is from its pricing page on December 18, 2026. The Apollo and BounceBan credit prices are my assumptions until a plan is chosen.
- Email lookup and verification volumes get confirmed on the first live batch, which the spending caps keep small.
