# 6. The unattended pipeline

The brief asks for one working stage. This is the whole workflow as one command: a company list goes in, and a campaign file comes out only if every launch check passes. Nobody reviews rows in between.

```bash
python3 -m pipeline run --seed data/candidates.csv
```

## How it stays right without a person

- **No guessing.** Every fact in an email is a phrase copied from the company's own page or job post, stored with its link and the date it was read. No language model writes or judges a claim.
- **Two exits, and neither waits for anyone.** A company that fails the ICP is *dropped*. A company the pipeline can't confirm today is *held* and checked again on the next run. Nothing unconfirmed moves forward.
- **One company can't stop the run.** Each is handled on its own, with retries. Progress is saved after every company, so a stopped run picks up where it left off and never pays twice for the same lookup.
- **Spending has a ceiling.** Each paid provider has a cap that starts at zero. Without a cap and a key, that provider stays off.

## The stages

| Stage | What it does | Source | Passes when |
|---|---|---|---|
| Discover | Finds companies from plain-language descriptions of the segment | Exa | The domain is new to the list |
| Size and HQ | Confirms US headquarters and 50 to 500 people | Apollo, or the list you supply | The sources agree. A single source close to the 50 or 500 limit is held, and so is a company whose source lists a parent, until ownership is checked |
| Fit | Finds the SOC 2 Type II statement | The company's own site and trust center. Plain HTTP first, then a headless browser for JavaScript pages | A sentence on its own site says so. "In progress", a hosting provider's report, a how-to article or a badge alone does not pass |
| Segment | Confirms it sells to banks, credit unions, lenders or insurers | The company's own site | One sentence names the buyer and says it serves them. Competitors and excluded domains are dropped |
| Prioritise | Sets the tier | The company's own job board | A: open post naming questionnaires, under 120 days old. B: under 400 days. C: none |
| Contacts | Picks up to two people by a title ladder: security, compliance, operations, sales engineering, founders | Apollo search and Sales Navigator | Title is on the ladder. A Sales Navigator row is matched on the LinkedIn company id, never on the company name |
| Emails | Reveals the address, then verifies it | Apollo, then BounceBan | Still employed there, address at the company's domain, verified deliverable |
| Personalise | Writes both emails from the templates and the stored fact | [templates](templates), [ICP file](icp/security-questionnaires-finserv.json) | No empty field, within length, no banned claim |
| Launch gate | Runs the checklist below | Stored facts, DNS, the job board | Every hard check passes |

The pipeline sets tiers by the post's age alone. The ranking in [part 1](1-segment-and-companies.md) also weighs whether the role owns the work, so Nova Credit and Clutch sit in tier B there.

Facts age out and get re-checked: size after 90 days, SOC 2 and segment after 30, job posts and email verification after 7.

The segment, buyers, title ladder, limits and search queries all sit in the [ICP file](icp/security-questionnaires-finserv.json). A second client is a second ICP file and its own templates, with no code change.

## The launch checklist

The gate reads the ICP file and checks every contact against it, then checks the campaign. It writes a report either way. The campaign file exists only when the decision is clear.

**For each contact** (a failing contact is left out, with the reason written down)

| Area | Check |
|---|---|
| ICP | Size and HQ have a dated source, and every source puts the company in the US and in range |
| ICP | SOC 2 Type II stated by the company itself, with the sentence and link stored, read in the last 30 days |
| ICP | Its own site names a regulated buyer |
| ICP | Not on the excluded list. Tier is set |
| Do not contact | Company and address are not on the suppression list |
| Contact | Title is on the ladder. First name is usable in a greeting |
| Email | At the company's own domain. Verified deliverable in the last 7 days. Not a role, free or disposable address |
| Message | Written, within the word and subject limits, has the opt-out line |
| Message | No empty field, bracket or leftover spintax. No banned claim, such as a guarantee or an invented customer |
| Message | Every quoted phrase appears in the stored source. The buyer it names is in the stored sentence |
| Signal | A quoted job post was read in the last 7 days and is still open today |

**For the campaign** (any failure blocks the whole export)

| Check |
|---|
| Sender name, company and postal address are filled in |
| The client approved these exact templates. Approval is tied to a fingerprint of the text, so any edit needs a new approval |
| An inbox test reached Gmail and Microsoft in the last 3 days |
| Sending domains are listed, and each has SPF and DMARC records today |
| No address appears twice |
| Total sends, follow-ups included, fit the mailboxes and sending days |

It also reports whether each test group has at least 40 companies, so the job-post group and the rest can be compared.

## The emails

The first email has 576 wordings, and the fact sentence has 27 more for a job post or 18 for a site fact. Each contact always gets the same wording, so a re-run doesn't change an email that was approved. Company names, quoted phrases and the offer never vary.

The fact comes from the company's own pages:

> I noticed that Clutch's Internal IT Manager post lists "security questionnaires" as part of the role.

> I noticed that Alloy works with credit unions, and vendor reviews come with those deals.

Six full emails with follow-ups are in [data/pipeline-run/email-previews.txt](data/pipeline-run/email-previews.txt).

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium-headless-shell

# Free stages: fit, segment, tiers, emails previewed with a stand-in contact
.venv/bin/python -m pipeline run --seed data/candidates.csv --seed-date 2026-12-17
.venv/bin/python -m pipeline status
.venv/bin/python -m pipeline preview --n 3 --follow-up

# Full run on a schedule: keys in .env, every provider called by the script
#   EXA_API_KEY=...  APOLLO_API_KEY=...  BOUNCEBAN_API_KEY=...
.venv/bin/python -m pipeline run --discover \
    --cap exa=30 --cap apollo=1500 --cap bounceban=500 --campaign campaign.json

# Full run with an agent: Apollo and Sales Navigator through their connectors
.venv/bin/python -m pipeline run --sizes-csv run/apollo_sizes.csv      # size, HQ, LinkedIn company id
.venv/bin/python -m pipeline salesnav-urls                             # searches for the agent to run
.venv/bin/python -m pipeline run --contacts-csv run/imports/salesnav.csv \
    --contacts-csv run/imports/emails.csv --cap bounceban=500 --campaign campaign.json

.venv/bin/python -m unittest discover -s tests
```

- The core needs only Python 3. The browser is optional, and without it JavaScript pages are held.
- `campaign.json` is a copy of [campaign.example.json](campaign.example.json) with the sender, sending domains, inbox test and client approval filled in. `python -m pipeline fingerprint` prints the value the approval has to carry.
- `--contacts-csv` takes a Sales Navigator export as it comes, or any list with columns such as "First Name", "Job Title" and "Company Website". It can be passed more than once.
- Each run writes `output/emails_wanted.csv`: the chosen contacts that still need an email.
- Exit code 0 means the campaign file was written. Exit code 2 means the gate blocked it, so a scheduler can alert on it.
- With the example campaign file as it is, the gate blocks the export, because the sender, sending domains, inbox test and approval are blank.
- 31 tests cover the rules. They include a full run with stand-in providers: a clear run, an undeliverable address, an edited template, a spending cap that is reached, and contacts and emails arriving as files from an agent.

## Keys or connectors

Each data source runs one of two ways, and the pipeline applies the same rules either way.

| Source | On a schedule | With an agent |
|---|---|---|
| Exa | API key | API key |
| Apollo | API key | Its connector. The agent fetches the records and hands them over as a file |
| Sales Navigator | No API. It needs a logged-in seat | Its connector, which drives that seat |
| BounceBan | API key | API key |

The agent's steps are a skill in this repo: [run-outbound-pipeline](.claude/skills/run-outbound-pipeline/SKILL.md). It fetches and hands over files. Who fits, who is chosen and whether the campaign launches is still decided by the pipeline.

## Running thousands

The state is one SQLite file and the code is plain Python, so it runs on a laptop, a server or a disposable VM with Python and Chromium. At the measured speed, 1,000 companies take about 45 minutes on one machine. Past that, split the list across machines by domain and merge the audit files. It uses an honest user agent and follows robots.txt, and a site that refuses automated reading is held.

The cost for 1,000 companies is in [part 2](2-workflow.md#cost-for-1000-companies).
