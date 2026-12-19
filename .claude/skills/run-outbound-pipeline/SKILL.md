---
name: run-outbound-pipeline
description: Runs the outbound pipeline when Apollo and Sales Navigator are connectors (MCP servers) the agent calls, not API keys the script holds. Use when asked to run the pipeline, find contacts or emails for tiered companies, or prepare a campaign file, and when a run reports companies held for "no size or HQ source", "no contact source" or contacts with no email.
---

# Run the outbound pipeline with connectors

The pipeline is the **judge**: it applies the ICP, ranks titles, verifies and gates. You are the **courier**: you fetch records through a connector, hand them over as a CSV, and run it again. Every decision about who fits stays in `python -m pipeline`, so a run with connectors and a run with API keys give the same answer.

Each step ends by running the pipeline. Its printed stage table and `python -m pipeline status` say what is still held and why; read them before the next step.

## Steps

1. **Free stages.** `python -m pipeline run --seed <list.csv>`. Done when the stage table prints and `status` shows every company as dropped, held with a reason, or tiered.

2. **Size, HQ and LinkedIn company id, from Apollo.** The companies that need it are those held at `firmographics` for "no size or HQ source", plus those `python -m pipeline salesnav-urls` lists as having no LinkedIn company id.
   - State the cost before spending: organization enrichment is 1 credit per matched company. Get a yes for the total, then enrich by domain (`apollo_organizations_bulk_enrich` in the claude.ai Apollo connector, 10 domains a call).
   - Write `run/apollo_sizes.csv` in the [sizes format](#file-formats), one row per matched company, and run `python -m pipeline run --sizes-csv run/apollo_sizes.csv`.
   - Done when `salesnav-urls` reports 0 companies without an id, or names the ones Apollo could not match.

3. **Contacts, from Sales Navigator.** `python -m pipeline salesnav-urls` prints one people search per five companies: the exact companies by LinkedIn id, the titles from the ICP file.
   - `check_session_status` first. For each URL call `search_contacts` with that URL, and call it again until its `status` is `complete`; it resumes from the next page.
   - `export_results` with `format: csv`, then copy each `contacts.csv` into `run/imports/`.
   - Done when every printed URL is complete and has a file in `run/imports/`.

4. **Rank the contacts.** `python -m pipeline run --contacts-csv run/imports/<file>.csv`, repeating `--contacts-csv` once per file. Done when the contacts stage shows companies passed and `output/emails_wanted.csv` lists the chosen people who still need an email.

5. **Emails, from Apollo.** One lookup per row of `output/emails_wanted.csv`, by first name, last name and domain (`apollo_people_match`).
   - State the cost first: 1 credit per matched person. Get a yes for the total. Ask for the standard work email only.
   - Write `run/imports/emails.csv` in the [emails format](#file-formats). Leave out a person Apollo places at another employer.
   - Done when every row of `emails_wanted.csv` is either in `emails.csv` or reported as not found.

6. **Verify and gate.** Run with every file from steps 3 and 5, a verification cap and the real campaign file:
   `python -m pipeline run --contacts-csv ... --contacts-csv run/imports/emails.csv --cap bounceban=<N> --campaign campaign.json`
   BounceBan is an API key in `.env` (`BOUNCEBAN_API_KEY`); the script calls it itself.
   Done when it prints `LAUNCH GATE: CLEAR` or `BLOCKED`. Report the blocking reasons word for word, with the spend line and the count in `emails_wanted.csv`.

## When to stop and report

- **Sales Navigator** answers with HTTP 429, 999 or 403, a login or checkpoint page, or a CAPTCHA. Stop all searches; the saved pages are kept and the same URL resumes later. Budget about 150 requests per seat per day; each results page is one.
- **Credits**: the total would exceed what the user approved.
- **A parent company**: firmographics holds a company when a source lists one. Report it with the source's wording. It clears when a person adds the domain to `ownership_checked` in the ICP file with a link to the evidence.

## File formats

Header names are matched case-insensitively. Files with people in them live in `run/` and `output/`, which git ignores.

**Sizes** (`--sizes-csv`): `domain, employees, hq_country, hq_city, hq_state, parent, linkedin_company_id, source, date`. `parent` is the owner's name when the source lists one, else empty. `source` names the provider, such as `Apollo`.

**Contacts** (`--contacts-csv`): a Sales Navigator export is read as it comes. It has no website column, so each row is matched on `company_id` against the LinkedIn company id from step 2. A row is matched on domain or on that id only; two companies can share a name.

**Emails** (`--contacts-csv`): `domain, first_name, last_name, title, email, source`. The pipeline joins the email to the person already chosen, by name within the domain, then checks that the address is at the company's own domain before verifying it.
