# 1. Segment and target companies

## Where I'd start

US software companies with 50 to 500 people that sell to banks, credit unions, lenders and insurers, and that publish their own SOC 2 Type II.

Their customers are regulated and have to check their vendors. US banking regulators' [2023 guidance on third-party relationships](https://www.federalregister.gov/documents/2023/06/09/2023-12340/interagency-guidance-on-third-party-relationships-risk-management) covers due diligence before a contract and monitoring after it. So questionnaires should arrive with new deals and come back later, which is what a $12,000 a year product needs.

The sign I trust most is a live job post on the company's own board that says the role answers security questionnaires. It shows the company has the work now and is ready to pay a person to do it.

**What I'd watch.** The regulators have [proposed changes](https://www.stinson.com/newsroom-publications-banking-agencies-propose-revisions-to-third-party-risk-management-guidance) that would let banks scale their vendor checks to the risk. Comments closed on November 16, 2026. I'd read the final version before scaling past the pilot.

## Who I'd leave out

- Companies that sell questionnaire, compliance or vendor-risk tools, such as Vanta, Conveyor, Loopio, Whistic and Ncontracts.
- Companies with SOC 2 Type I only, or an audit still in progress.
- Companies that only mention their hosting provider's SOC 2.
- Anyone outside the US or outside 50 to 500 people, and companies that have been acquired.

A job post that names a tool like Loopio moves a company down the list. It doesn't remove it, because the post may only be describing useful experience.

## The 18 companies

I checked every SOC 2 statement on December 17, 2026. For 10 companies the script found a full sentence on their own site. The other 8 were confirmed in a browser, on trust pages that load with JavaScript or show the report as a badge or heading. [data/companies.csv](data/companies.csv) has the same list with source dates and how each one was checked.

### Tier A: recent job post shows the work

| # | Company | US HQ and size | SOC 2 Type II, in their words | Fact that set the priority | Why this rank |
|---|---|---|---|---|---|
| 1 | **Casca**<br>cascading.ai | San Francisco, CA<br>[51-200; about 59 staff per TipRanks](https://www.linkedin.com/company/cascading-ai) | ["SOC 2 Type 2"](https://trust.cascading.ai/) | [Security engineer post says every bank customer sends control questionnaires before go-live](https://jobs.ashbyhq.com/casca/2019ea63-f6a4-4d89-9e69-bdf765e0a959) (2026-09-16) | Clearest statement in the list that questionnaires come with every customer |
| 2 | **Prelim**<br>prelim.com | San Francisco, CA<br>[51-200; 49 to 56 in one other source](https://www.linkedin.com/company/prelimsolutions) | ["Prelim-2026-Type 2 SOC 2-Final Report.pdf"](https://trust.prelim.com/) | [First security hire will own security questionnaires and vendor risk assessments](https://jobs.ashbyhq.com/prelim/7d46d026-aadc-4560-96ea-0cbe63f7d984) (2026-09-16) | The work exists and has no dedicated owner yet |
| 3 | **Federato**<br>federato.ai | San Francisco, CA<br>[51-200](https://www.linkedin.com/company/federato) | ["providing SOC 2 Type II auditing reports"](https://www.federato.ai/security-standards) | [Pre-sales engineer leads RFP and security questionnaire completion](https://job-boards.greenhouse.io/federato/jobs/5465127008) (2026-10-27) | Questionnaires take time from people who sell |
| 4 | **Finix**<br>finix.com | San Francisco, CA<br>[51-200; 156 per Built In](https://www.linkedin.com/company/finix-payments) | ["PCI DSS Level 1 (the highest tier) and SOC 2 Type II audited"](https://finix.com/industry/healthcare-providers) | [Compliance program manager answers customer questionnaires and partner due diligence](https://jobs.lever.co/finix/39280a0e-898b-41be-aa4c-c15a066d3a31) (2026-11-12) | Recent post, and the role also runs the SOC 2 program |
| 5 | **Lumin Digital**<br>lumindigital.com | San Ramon, CA<br>[201-500; 336 per PitchBook](https://www.linkedin.com/company/lumindigital) | ["Lumin Digital completes a SOC 2 Type 2 audit"](https://trust.lumindigital.com/certifications/soc2type_2) | [Client Trust Specialist runs due diligence questionnaires as a full role](https://jobs.ashbyhq.com/lumin-digital/6cd53815-8cc9-44b9-8c69-083f93374410) (2026-11-18) | Strongest proof of volume, ranked fifth because the post names Loopio |

### Tier B: the post is older, or the role only helps

| # | Company | US HQ and size | SOC 2 Type II, in their words | Fact that set the priority | Why this rank |
|---|---|---|---|---|---|
| 6 | **Oscilar**<br>oscilar.com | Palo Alto, CA<br>[201-500; 217 on LinkedIn, 86 per PitchBook](https://www.linkedin.com/company/oscilar-inc) | ["SOC2 Type 2"](https://oscilar.com/security) | [Forward deployed engineer helps with RFPs and security questionnaires](https://jobs.ashbyhq.com/oscilar/fe6c4251-cba0-4185-a0e1-66cea6e38b61) (2026-12-04) | Newest post, but the role only assists and is based in the UK |
| 7 | **Nova Credit**<br>novacredit.com | San Francisco, CA<br>[51-200; 106 per Revelio](https://www.linkedin.com/company/nova-credit-inc-) | ["ISO 27001 certification and SOC 2 Type II attestation"](https://www.novacredit.com/privacy) | [Auto partnerships manager handles security and compliance questionnaires](https://job-boards.greenhouse.io/novacredit/jobs/4483312009) (2026-11-06) | Questionnaires sit with a partnerships role, one business line only |
| 8 | **Clutch**<br>withclutch.com | San Francisco, CA<br>[51-200; 280 per Apollo](https://www.linkedin.com/company/withclutch) | ["SOC 2 Type 2 Report, Period September 30, 2024 to September 29, 2025"](https://trust.withclutch.com/) | [Internal IT Manager post lists security questionnaires, handled with Legal and Finance](https://jobs.ashbyhq.com/withclutch/acd4981f-c58e-458b-be60-8306e1c3c3f5) (2026-11-24) | Recent post and every customer is a credit union, but questionnaires are one line of an IT role |
| 9 | **January**<br>january.com | New York, NY<br>[51-200](https://www.linkedin.com/company/januarytechnologies) | ["SOC 2 Type II. Annual third-party penetration testing."](https://www.january.com/) | [Security engineer post says bank and fintech clients send due diligence questionnaires](https://jobs.ashbyhq.com/january/625fa8a5-0427-4d0e-9b49-fdcfaa7123a6) (2025-11-18) | Same wording as tier A, but the post is 13 months old |

### Tier C: right fit, no job post found

| # | Company | US HQ and size | SOC 2 Type II, in their words | Fact that set the priority | Why this rank |
|---|---|---|---|---|---|
| 10 | **interface.ai**<br>interface.ai | San Francisco, CA<br>[51-200; 189 on LinkedIn](https://www.linkedin.com/company/interface-ai) | ["We have successfully completed our SOC2 Type2 annual attestation"](https://trust.interface.ai/) | [Trust center names nine credit unions and a bank among its reviewers](https://trust.interface.ai/) (2026-12-17) | Best tier C evidence that institutions review it |
| 11 | **Posh AI**<br>posh.ai | Boston, MA<br>[51-200](https://www.linkedin.com/company/poshai) | ["updated reports for the period ending Jan 2026 ... SOC 2 Type II"](https://security.posh.ai/) | [Trust center publishes answers to vendor questions on FFIEC and GLBA](https://security.posh.ai/) (2026-12-17) | Already writes answers for bank reviewers |
| 12 | **Baker Hill**<br>bakerhill.com | Carmel, IN<br>[51-200](https://www.linkedin.com/company/baker-hill-solutions) | ["SOC 2 Type 2 reports, ISO 27001 and ISO 42001 certifications"](https://bakerhill.com/trust-center) | [Runs a due diligence library for customers' vendor review teams](https://bakerhill.com/trust-center) (2026-12-17) | Invests in vendor review support |
| 13 | **Hummingbird**<br>hummingbird.co | San Francisco, CA<br>[51-200](https://www.linkedin.com/company/hummingbird-regtech) | ["independently audited under SOC 2 Type II and PCI DSS"](https://trust.hummingbird.co/) | [Compliance software with a bank customer quoted on its homepage](https://www.hummingbird.co/) (2026-12-17) | Buyers are bank compliance teams |
| 14 | **Alloy**<br>alloy.com | New York, NY<br>[201-500](https://www.linkedin.com/company/alloy-apis) | ["Our company is SOC 2 Type 2 certified"](https://www.alloy.com/security) | [Says over 900 financial institutions and fintechs use it](https://www.alloy.com/) (2026-12-17) | Large regulated customer base |
| 15 | **Unit21**<br>unit21.ai | San Francisco, CA<br>[51-200](https://www.linkedin.com/company/unit21) | ["compliance with SOC 2 Type I and Type II stringent standards"](https://www.unit21.ai/security) | [Sells fraud and anti-money-laundering software to financial institutions](https://www.unit21.ai/) (2026-12-17) | Handles sensitive data for regulated buyers |
| 16 | **Sixfold**<br>sixfold.ai | New York, NY<br>[51-200](https://www.linkedin.com/company/sixfold-ai) | ["SOC 2 Type 2"](https://trust.sixfold.ai/) | [Homepage quotes executives at Guardian and Zurich North America](https://www.sixfold.ai/) (2026-12-17) | Sells to large insurers |
| 17 | **Bankjoy**<br>bankjoy.com | Royal Oak, MI<br>[51-200](https://www.linkedin.com/company/bankjoy) | ["SOC 2 Type II is a rigorous security audit that evaluates our internal controls"](https://www.bankjoy.com/security) | [Digital banking for credit unions and community banks](https://www.bankjoy.com/) (2026-12-17) | Right buyers, no sign of urgency |
| 18 | **Tyfone**<br>tyfone.com | Portland, OR<br>[51-200 band; 290 on LinkedIn, 198 per PitchBook](https://www.linkedin.com/company/tyfone) | ["Our security includes SOC 2 Type 2 certification"](https://tyfone.com/security/) | [Uses its security page to sell against other digital banking vendors](https://tyfone.com/security/) (2026-12-17) | Right buyers, no sign of urgency |
## Contacts for the top five

| Company | Contact | Work email | Why this person |
|---|---|---|---|
| Casca | **Adlon Adams**, Chief Operating Officer<br>[source](https://www.cascading.ai/team/adlon-adams), [second source](https://finovate.com/making-small-business-lending-faster-and-fairer-our-qa-with-adlon-adams-of-casca) | adlon@cascading.ai<br>Valid, catch-all domain | Runs operations and has led revenue. Bank reviews hold up both. The Head of Security & Compliance job is still open, so there may be no security lead to write to. |
| Prelim | **Chris Blaser**, Co-founder and CEO, former CTO<br>[source](https://www.linkedin.com/in/christopherblaser), [second source](https://prelim.com/about) | chris@prelim.com<br>Valid | Ran technology until this year and is hiring the first person to own questionnaires. |
| Federato | **Drew Buckman**, Director of Infrastructure and Security<br>[source](https://www.linkedin.com/in/drew-buckman-58070b4), title also in Apollo | drew.buckman@federato.ai<br>Valid | Owns security. The pre-sales post says questionnaires are done with the security team. |
| Finix | **Javier Robles**, Head of Compliance and Regulatory Counsel<br>[source](https://www.linkedin.com/in/javier-robles-04b4a2), [second source](https://jobs.lever.co/finix/85b80fb5-2732-48cd-8a22-2538da5379f4) |  | Most senior compliance person found. The open role answers questionnaires and partner reviews. |
| Lumin Digital | **Cassandra Brown**, Business Information Security Officer<br>[source](https://www.linkedin.com/in/cassandra-brown-038460227), title also in Apollo |  | The Client Trust Specialist post says the role reports to this position. |
Each email came from an email finder lookup matched to the contact's LinkedIn profile, and was verified on December 18, 2026. Source and status for each are in [data/contacts.csv](data/contacts.csv). Every address gets verified again right before launch.

## Assumptions

- A job post that mentions questionnaires means the work is happening now. A company may also be planning ahead.
- Banks and insurers send more questionnaires than other buyers do. The job posts point that way, and the first calls will measure it.
- LinkedIn's size band is good enough for a 50 to 500 filter. I checked it against a second source where I found one.
- A published SOC 2 Type II statement is still current unless the page says otherwise.

## Unknowns

For every company, I don't know how many questionnaires arrive each month, how long they take, or what tool is used today. The first call has to answer those.

| Company | Not confirmed |
|---|---|
| Casca | Close to the 50-person floor. Trust center runs on SafeBase; questionnaire tool in use not known |
| Prelim | Close to the 50-person floor. Post is three months old and may be filled |
| Federato | Security page last revised September 2024; current report period not shown |
| Finix | Sells mainly to software platforms; share of bank and lender customers not known |
| Lumin Digital | Whether Loopio is in use or only useful experience |
| Oscilar | Headcount sources disagree; both fit the range |
| Nova Credit | Careers page gives New York as the main office; both are in the US |
| Clutch | Headcount sources disagree; both fit the range. Next report not shown; the listed period ended in September 2025 |
| January | Whether the role was filled |
| interface.ai | Runs SafeBase; may already have questionnaire help |
| Posh AI | Public answers may have cut the volume it receives |
| Baker Hill | The library may already answer most requests |
| Hummingbird | No public sign of questionnaire volume |
| Alloy | SOC 2 page dates from 2021. 30 open jobs, none naming questionnaires |
| Unit21 | Page gives no report date |
| Sixfold | Trust center shows a SOC 2 Type 2 badge; report date not shown |
| Bankjoy | Page gives no report date |
| Tyfone | Headcount sources disagree; all fit the range |
## Close, but not counted

- **Versana** is hiring a junior analyst who prepares due diligence responses, with AI tools. The only SOC 2 Type II wording I found is in the [job post](https://jobs.lever.co/Versana/db3aae12-bf72-4909-9956-8fff464c2794), and it describes work to be done. I'd ask them.
- **Salient** is hiring a security lead, but the security pages I tried returned errors, so there's no proof to cite.
- **Socotra** shows a SOC 2 Type 2 badge that is greyed out as in progress, so it stays out until the audit is finished.
