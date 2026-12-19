# Outbound pilot: security questionnaire software

Case study by Naveen Choudhary. Research date: December 17, 2026.

The client sells software that drafts answers to security questionnaires. This is the plan to get its first qualified meetings.

**Start with** US software vendors to banks, credit unions, lenders and insurers. Their customers have to check vendors, so questionnaires should arrive with new deals and come back later.

**Contact first** the ones whose own job posts say someone there answers questionnaires. Casca, Prelim, Federato, Finix and Lumin Digital are the top five.

**Offer** a free test on one finished questionnaire. The prospect holds back the approved answers and compares them with our draft.

**Aim for** six qualified meetings from 200 companies. At $12,000 a year, that pays back a $9,000 pilot, and the first review at 100 companies shows whether it's on pace.

## What's here

1. [Segment and 18 target companies](1-segment-and-companies.md), with contacts for the top five
2. [Workflow and working prototype](2-workflow.md), with how to run it and what 1,000 companies would cost
3. [First email and follow-up](3-messages.md), written for Casca
4. [One-page launch memo](4-launch-memo.md), including running five clients at once
5. [Service economics](5-economics.md), with every assumption listed
6. [The unattended pipeline](6-pipeline.md): the whole workflow as one command, with a launch checklist that blocks the export until every check passes

The data is in [data/companies.csv](data/companies.csv) and [data/contacts.csv](data/contacts.csv). The script is [verify_fit.py](verify_fit.py), and the pipeline is in [pipeline](pipeline), with sample emails in [data/pipeline-run/email-previews.txt](data/pipeline-run/email-previews.txt).

## Status

**Done:** every part of the brief. 18 companies ranked with sources, five contacts with three verified work emails, a script you can re-run, both emails, the memo and the economics.

**Also built:** the pipeline in part 6, which runs the whole workflow as one command, with no row waiting for a person. It takes live data from Exa, Apollo and Sales Navigator.

**Next, before launch**
1. Add the BounceBan key and a small spending cap, and run the first batch of 50 companies.
2. Fill in the campaign file: sender details, sending domains, inbox test and the client's approval of the templates.
3. Run discovery on a broader list, to size the segment.

I used an AI coding agent for the research, the script and the drafts. Every company claim has a link so you can check it.
