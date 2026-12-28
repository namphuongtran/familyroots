# Vercel Hobby and Supabase Free for a one-clan pilot (research for #470)

1. **Who may use Hobby.** Vercel's terms say "You shall only use the Services under a Hobby plan for your personal or non-commercial use." The sentence is certain (docs). Its reach is open: no Vercel page read today defines "personal" or "non-commercial", and the Fair Use Guidelines page says nothing about who may use Hobby (ran).
2. **What Hobby limits.** A function stops at 300 s, a cron job runs at most once per day and fires anywhere in its scheduled UTC hour, a rollback reaches only the immediately previous deployment, Fast Data Transfer is "First 100 GB", and a team past its included usage is paused and "doesn't resume on its own". The terms also let Vercel train models on a Hobby team's content unless the team opts out. Pro is "$20/month" with one deploying seat and "$20/month in usage credit" (all docs).
3. **What Supabase Free limits.** A project with low activity over a 7-day period is paused, and can be resumed by hand from the dashboard for up to 1 year. Free has no automatic backups and no point-in-time recovery. Quotas are 500 MB of database per project, 1 GB of file storage and 5 GB of egress. Auth email is 2 per hour on the built-in sender on every plan, and 30 per hour once custom SMTP is enabled in the Dashboard (all docs).
4. **What Supabase Pro changes.** It costs "$25/month" and brings no pausing, daily backups kept 7 days, an 8 GB disk, 100 GB of file storage and 250 GB of egress. Point-in-time recovery is a separate add-on from "~$100" a month (all docs).
5. **The repository's record.** No sentence checked in the four files is contradicted by the providers today. One reference is stale: the cron docs moved, and Vercel now calls Cron Jobs "a legacy feature". One open question in `docs/ops/backup-restore.md` is now answered. The four files say nothing about who may use Hobby, about pausing, or about quotas (code, ran).

## Vercel

**How to read both provider sections.** Every page was fetched on 2026-12-28, and each source line repeats the date. A tag follows each claim: **docs** (the sentence is on the cited page), **ran** (a command result from this session), **code** (a file of this repository at commit `5f1edd7`), **inference** (my reading, which no sentence states). Vercel's docs pages were read in the Markdown rendering Vercel serves at the page address plus `.md`. The terms and both pricing pages were read as HTML with the tags removed. In a quote, link targets and bold markers are dropped, a table row sits between ticks with `|` between its cells, and `[...]` separates fragments that are not adjacent on the page.

Hobby is Vercel's free plan and Pro is its first paid plan.

### Who may use Hobby, and for what

**V1. The terms restrict Hobby to personal or non-commercial use, and keep the right to end it.** (docs)

> You shall only use the Services under a Hobby plan for your personal or non-commercial use.
>
> We may change the features, limitations, or other conditions applicable to the Hobby plan or discontinue offering the Hobby plan at any time.
>
> We may shut down and terminate projects or deployments using the Hobby plan without notice for any reason or no reason.

Source: https://vercel.com/legal/terms, section "4. Hobby Plan", page stamped "Last Updated October 19, 2026", read 2026-12-28.

**V2. The Fair Use Guidelines page does not say who may use Hobby.** (ran) The word commercial does not occur in either rendering of that page, nor in the Hobby plan page, the plans overview, the Pro plan page, the limits page, the docs pricing page or the pricing page. In Vercel's full documentation dump at https://vercel.com/docs/llms-full.txt (317,523 lines) it occurs on 7 lines, none about a plan: one data licence, four lines on VPN traffic, one beta agreement and one weather API example. What the page does say (docs):

> Vercel usage is subject to these fair use guidelines across plans and usage-based resources.
>
> Circumventing or otherwise misusing Vercel's limits or usage guidelines is a violation of our fair use guidelines.

The same page lists "Functions that query DBs or APIs" under "Examples of fair use". Under "Never fair use" it lists "Proxies and VPNs", "Media hosting for hot-linking", "Scrapers", "Crypto Mining", "Load Testing without authorization" and "Penetration testing". Source: https://vercel.com/docs/limits/fair-use-guidelines, front matter `lastUpdated: 2026-12-15`, read 2026-12-28.

**V3. The plans overview says who Pro is for.** (docs)

> The Pro plan is designed for professional developers, freelancers, and businesses who need enhanced features and team collaboration.

Source: https://vercel.com/docs/plans, read 2026-12-28.

**V4. On Hobby the terms allow model training on the team's content, with an opt-out.** (docs)

> In addition, if you are on a Hobby plan or trial Pro plan, you agree that we may use Your Content to train our artificial intelligence (“AI”) and machine learning models, and we may share Your Content with third parties for the purpose of developing and improving their products, including training and improving their AI and machine learning models (collectively, “Model Training”). If you are on a paid Pro plan, Model Training is not enabled by default and you may opt in to Model Training. You may opt-out of Model Training at any time by adjusting your Team account settings or by upgrading to an Enterprise plan.
>
> You are solely responsible for all software, code, data, information, feedback, suggestions, text, input, content, and other materials that you upload, post, deliver, provide or otherwise transmit or store (hereafter "submit(ting)") in connection with or relating to the Services ("Your Content").

Source: https://vercel.com/legal/terms, section "3. Your Content", read 2026-12-28. Which parts of this project fall under "Your Content" is inference: the application database is in Supabase, while the code, the environment variables, the logs and the requests the functions handle are on Vercel.

### The limits that bind this project

Vercel's pages do not use the word bandwidth. The row that corresponds is Fast Data Transfer (inference).

| Limit | Hobby | Pro | Evidence |
|---|---|---|---|
| Function maximum duration | 300 s, default and maximum | 300 s default, 800 s maximum | V5 |
| Cron frequency | once per day | once per minute | V6 |
| Cron timing | anywhere in the scheduled UTC hour | per minute | V6 |
| Rollback reach | the immediately previous deployment | any eligible deployment | V7 |
| Fast Data Transfer | first 100 GB a month | Flat Rate CDN tier with 1 TB a month | V8 |
| Builds | 45 minutes per deployment, 100 deployments a day, one at a time, Basic machine included | 45 minutes per deployment, 6000 deployments a day, billed per CPU minute | V9 |
| Past the included usage | the team is paused and does not resume on its own | billed on demand after the monthly credit | V10 |
| Runtime logs kept | 1 hour | 1 day | V11 |

**V5. Function duration.** (docs)

> `| | Default | Maximum | Extended maximum |` [...] `| Hobby | 300s (5 minutes) | 300s (5 minutes) | - |` [...] `| Pro | 300s (5 minutes) | 800s | 1800s (30 minutes) Beta |`

Source: https://vercel.com/docs/functions/limitations, section "Max duration", read 2026-12-28.

> The default duration for Node.js, Bun, and Python functions with Fluid compute is 300 seconds on every plan.

Source: https://vercel.com/docs/functions/configuring-functions/duration, read 2026-12-28.

**V6. Cron frequency and timing.** (docs)

> `| Plan | Number of cron jobs per project | Minimum interval | Scheduling precision |` [...] `| Hobby | 100 cron jobs | Once per day | Within the scheduled UTC hour |` [...] `| Pro | 100 cron jobs | Once per minute | Per-minute |`
>
> Hobby accounts are limited to cron jobs that run once per day. Cron expressions that would run more frequently will fail during deployment.
>
> Timing precision: Vercel cannot assure a timely cron job invocation. For example, a cron job configured as `0 1 * * *` (every day at 1 am) will trigger anywhere between 1:00 am and 1:59 am.
>
> Cron Jobs are a legacy feature and will be migrated to Schedules in the future.

Source: https://vercel.com/docs/schedules/cron-jobs/usage-and-pricing, front matter `lastUpdated: 2026-11-05`, read 2026-12-28. A request for the older address https://vercel.com/docs/cron-jobs/usage-and-pricing.md ended at this one (ran).

> Second, Vercel may invoke these cron jobs at any point within the specified hour to help distribute load across all accounts. For example, an expression like `0 8 * * *` could trigger an invocation anytime between `08:00:00` and `08:59:59`.
>
> Cron job delivery is best effort.
>
> Cron delivery can also occasionally invoke the same scheduled run more than once.
>
> Vercel will not retry an invocation if a cron job fails.

Source: https://vercel.com/docs/schedules/cron-jobs/manage-cron-jobs, read 2026-12-28.

**V7. Rollback reach.** (docs)

> For teams on a Pro or Enterprise plan, all deployments previously aliased to a production domain are eligible to roll back. Hobby users can roll back to the immediately previous deployment.
>
> After a rollback, Vercel turns off auto-assignment of production domains.
>
> An eligible deployment remains available as an Instant Rollback target only while Vercel keeps it.

Source: https://vercel.com/docs/instant-rollback, read 2026-12-28.

**V8. Data transfer and the other monthly allowances.** (docs)

> `| Resource | Included (Pro) | Included (Hobby) |` [...] `| Fast Data Transfer | Flat Rate CDN | First 100 GB |` [...] `| Function Invocations | Usage-based | First 1,000,000 |` [...] `| Fast Origin Transfer | Usage-based | First 10 GB |` [...] `| Active CPU | Usage-based | 4 hours |`

Source: https://vercel.com/docs/limits/fair-use-guidelines, table "Typical monthly usage guidelines", read 2026-12-28.

> Flat Rate CDN: Pro includes the lowest capacity tier at no extra cost, with a capacity of 1 million CDN requests and 1 TB of data transfer each month.

Source: https://vercel.com/docs/plans/pro-plan, read 2026-12-28.

**V9. Builds.** (docs) No page read gives Hobby a monthly allowance of build minutes. See the section Not found.

> `| | Hobby | Pro | Enterprise |` [...] `| Deployments Created per Day | 100 | 6000 | Custom |` [...] `| Build Time per Deployment (Minutes) | 45 | 45 | 45 |` [...] `| Concurrent Deployments | 1 | Up to 500* | Custom |`
>
> You are able to build 100 Deployments every 3600 seconds (1 hour).

Source: https://vercel.com/docs/limits, sections "General limits" and "Builds per hour (Hobby)", read 2026-12-28.

> If the build step exceeds 45 minutes, Vercel stops the build and the deployment fails.

Source: https://vercel.com/docs/builds, read 2026-12-28.

> Basic build machines are included with Hobby. For paid teams, build usage starts at $0.0035 per CPU minute.

Source: https://vercel.com/docs/pricing, read 2026-12-28.

**V10. What happens past the included usage.** (docs)

> Vercel can pause a Hobby team that exceeds its included usage limits. In most cases, a Hobby team must wait until 30 days have passed before it can use the feature whose limit it exceeded, as described in Hobby billing cycle, and a paused Hobby team doesn't resume on its own when that period ends.

Source: https://vercel.com/docs/limits/fair-use-guidelines, read 2026-12-28.

> Hobby plans will be paused when they exceed the included free tier usage

Source: https://vercel.com/docs/plans, read 2026-12-28.

> Once you have used your monthly credit, Vercel bills additional usage on-demand.

Source: https://vercel.com/docs/plans/pro-plan, read 2026-12-28.

**V11. Runtime logs.** (docs)

> Runtime logs are stored for 1 hour on Hobby, 1 day on Pro, and for 3 days on Enterprise accounts.

Source: https://vercel.com/docs/limits, read 2026-12-28.

### What Pro costs

**V12. A flat fee with one seat and a usage credit, then usage.** (docs)

> $20/month Pro platform fee [...] 1 deploying team seat included [...] $20/month in usage credit
>
> The Pro plan is billed monthly based on the number of deploying team seats, paid add-ons, and any on-demand usage during the billing period.
>
> Additional paid seats (Owner or Member roles) for $20/month each

Source: https://vercel.com/docs/plans/pro-plan, read 2026-12-28.

The pricing page shows the same as card text: "$0/mo." under Hobby, and "$20/mo." with "$20 of included usage credit" under Pro. The Pro card also carries a promotional tab whose footnote reads "Holiday Bundle renews at $25/month until canceled, plus additional usage and taxes." Source: https://vercel.com/pricing, read 2026-12-28. That the bundle is a different product from plain Pro is inference from the card layout. The plan belongs to the team, so the API project and the web project, which share one team, would share one fee (inference from the billing sentence above).

## Supabase

Supabase pages were read as HTML with the tags removed. Free is the free plan and Pro is the first paid plan. PITR is point-in-time recovery.

### When a Free project pauses, and what brings it back

**S1. Low activity over a week pauses it, and a click in the dashboard resumes it for up to a year.** (docs)

> Supabase pauses Free Plan projects that show low activity over a 7-day period to save server resources.
>
> A Free plan project is considered inactive if it does not receive sufficient user database activity over the past week. Projects with too few user queries during that window are the clearest candidates for pausing. While you may be actively using the project, it's possible that usage is not enough to exclude it from automatic pausing. Typically a few user requests to the database each day over the previous week is enough to keep the project from being paused.
>
> A warning email roughly one week before the pause takes effect.
>
> You can restore a paused project for up to 1 year after it was paused: [...] Click Resume project and confirm [...] The project will return to its previous state, including data and configurations.
>
> To prevent future automatic pausing, upgrade to the Pro Plan from Billing Settings. Paid projects cannot be paused and are not subject to pausing for inactivity.

Source: https://supabase.com/docs/guides/platform/free-project-pausing, page stamped "Updated Sep 22, 2026", read 2026-12-28.

The pricing page says the same as card text: "Free projects are paused after 1 week of inactivity." and "Limit of 2 active projects." Source: https://supabase.com/pricing, read 2026-12-28. (docs)

### Backups and point-in-time recovery by plan

| | Free | Pro | Team | Enterprise |
|---|---|---|---|---|
| Automatic daily backups | not included | the last 7 days | the last 14 days | up to 30 days |
| Point-in-time recovery | not included | paid add-on, about 100 US dollars a month for 7 days | paid add-on | paid add-on |

**S2. Free has neither. Pro has daily backups, and PITR only as an add-on.** (docs)

> We automatically back up all Pro, Team, and Enterprise Plan projects on a daily basis.
>
> Pro Plan projects can access the last 7 days of daily backups. Team Plan projects can access the last 14 days of daily backups, while Enterprise Plan projects can access up to 30 days of daily backups.
>
> We recommend that free tier plan projects regularly export their data using the Supabase CLI db dump command and maintain off-site backups.
>
> Database backups do not include objects you store via the Storage API, as the database only includes metadata about these objects.
>
> Pro, Team and Enterprise Plan projects can enable PITR as an add-on. [...] PITR is available on all compute sizes.
>
> If you enable PITR, we will no longer take Daily Backups.
>
> `| Recovery Retention Period in Days | Hourly Price USD | Monthly Price USD |` [...] `| 7 | $0.137 | ~$100 |` [...] `| 14 | $0.274 | ~$200 |` [...] `| 28 | $0.55 | ~$400 |`

Source: https://supabase.com/docs/guides/platform/backups, page stamped "Updated Nov 12, 2026", read 2026-12-28.

The pricing page's comparison marks, in the Free column, "Automatic backups" and "Point in time recovery" each as "Not included in free". It lists the add-on as "Starts from $100/month", and the Pro card says "Daily backups stored for 7 days". Source: https://supabase.com/pricing, read 2026-12-28. (docs)

> Point-In-Time Recovery add-on is not covered by the Spend Cap.

Source: https://supabase.com/docs/guides/platform/manage-your-usage/point-in-time-recovery, read 2026-12-28. The Spend Cap is Supabase's switch that blocks charges beyond the plan's quota. It is on by default on Pro (S7).

### Quotas: database size, storage, egress

| Item | Free | Pro |
|---|---|---|
| Database size | 500 MB per project | 8 GB disk per project included, then $0.125 per GB |
| Disk | fixed 2 GB, no autoscaling | 8 GB, autoscaling |
| File storage | 1 GB | 100 GB included |
| Egress | 5 GB, and 5 GB cached | 250 GB, and 250 GB cached |
| Monthly active users | 50,000 | 100,000 included |

**S3. The quota table.** (docs)

> `| Usage Item | Free | Pro/Team | Enterprise |` [...] `| Egress | 5 GB | 250 GB included, then $0.09 per GB | Custom |` [...] `| Database Size | 500 MB per project | 8 GB disk per project included, then $0.125 per GB | Custom |` [...] `| Monthly Active Users | 50,000 MAU | 100,000 MAU included, then $0.00325 per MAU | Custom |` [...] `| Storage Size | 1 GB | 100 GB included, then $0.021 per GB | Custom |`
>
> The quota is applied to your entire organization, independent of how many projects you launch within that organization.

Source: https://supabase.com/docs/guides/platform/billing-on-supabase, read 2026-12-28.

**S4. What happens at the database limits.** (docs)

> Free Plan projects have a fixed disk size of 2 GB. The disk does not autoscale.
>
> When disk usage reaches 95%, Supabase puts your database into read-only mode.
>
> If the disk becomes full, Postgres shuts down. It stays down until you upgrade to the Pro Plan.
>
> Read-only mode depends on disk usage. The 500 MB database size quota does not trigger it. The database size quota is a billing quota for your organization.
>
> Separate from the per-project read-only mode above, your organization can be placed under a Fair Use service restriction (requests return a 402 status code) when its database size exceeds the plan quota. This quota is evaluated per organization, summing the database size across all of your projects.
>
> To resolve it, upgrade your plan or disable your Spend Cap to lift the restriction immediately.
>
> Upgrade to the Pro Plan to get an 8 GB disk that autoscales.

Source: https://supabase.com/docs/guides/platform/database-size, read 2026-12-28.

**S5. Egress and storage.** (docs)

> `| Plan | Egress Quota (Uncached / Cached) | Over-Usage per month (Uncached / Cached) |` [...] `| Free | 5 GB / 5 GB | - |` [...] `| Pro | 250 GB / 250 GB | $0.09 per GB / $0.03 per GB |`
>
> When you are exceeding your quotas while being on a Free Plan or having Spend Cap enabled, you will get a notification to your billing email address and put under a grace period.

Source: https://supabase.com/docs/guides/platform/manage-your-usage/egress, read 2026-12-28.

> `| Plan | Quota in GB | Over-Usage per GB | Quota in GB-Hrs | Over-Usage per GB-Hr |` [...] `| Free | 1 | - | 744 | - |` [...] `| Pro | 100 | $0.0213 | 74,400 | $0.00002919 |`
>
> While your organization is restricted for Storage size, you can still list and delete objects and buckets through the Storage API and S3 protocol. Uploads and downloads return a 402 status code until the restriction lifts.

Source: https://supabase.com/docs/guides/platform/manage-your-usage/storage-size, read 2026-12-28.

### Auth email

**S6. The limit follows the sender, not the plan.** (docs)

> 2 emails per hour with the built-in email provider, on every plan.
>
> The three email limits use one setting, smtp_max_frequency, which is Minimum interval per user in the Dashboard. You can change it only when you use custom SMTP.

Source: https://supabase.com/docs/guides/auth/rate-limits, read 2026-12-28.

> This server imposes a few important restrictions and is not meant for production use.
>
> Send messages only to pre-authorized addresses.
>
> To maintain the health and reputation of the default SMTP sending service, the number of messages your project can send is limited and can change without notice. Currently this value is set to 2 messages per hour.
>
> This limit is the same on every plan, so upgrading your plan doesn't raise it. To send more messages, set up custom SMTP or the Send Email hook. Both work on the Free Plan.
>
> When you enable custom SMTP in the Dashboard, the email rate limit changes to 30 messages per hour.

Source: https://supabase.com/docs/guides/auth/auth-smtp, read 2026-12-28.

The root `CLAUDE.md` lists a custom SMTP sender for Supabase Auth email (code), so the limit of 2 per hour should not be the one in force (inference). The limit set in the project today was not read.

### What Pro costs

**S7. A flat fee per organization that covers one small project.** (docs)

> Paid plans include $10/mo in compute credits, enough to cover one Micro instance.
>
> The Pro Plan has a spend cap enabled by default to keep costs under control.

Source: https://supabase.com/pricing, read 2026-12-28. Card text on the same page, Pro: "From", "$25", "/ month", "First project included.", "Additional from $10/mo.", "100,000 monthly active users", "8 GB disk size per project", "250 GB egress", "100 GB file storage", "Daily backups stored for 7 days", "7-day log retention". The estimator on the same page shows "$25/month". Free: "$0", "50,000 monthly active users", "500 MB database size", "5 GB egress", "5 GB cached egress", "1 GB file storage".

> You unlock the benefits of the paid plan for all projects within your organization

Source: https://supabase.com/docs/guides/platform/billing-on-supabase, read 2026-12-28.

## Where the repository's docs disagree

The four files are `docs/ops/deployment.md` (the deploy runbook), `docs/ops/backup-restore.md` (the backup runbook), ADR-065 (the decision record that put the backend on Vercel Functions) and ADR-066 (the decision record that put the application database in the Supabase project). They were read at commit `5f1edd7`.

**No sentence checked is contradicted by the providers today.** What the files already state:

| Point | What the file says (code) | Evidence | Verdict |
|---|---|---|---|
| Function duration | `docs/ops/deployment.md:179`, of `maxDuration` `300`: "The Hobby maximum." ADR-065 line 93: "Hobby's maximum duration is 300 s." | V5 | agrees |
| Cron frequency | `docs/ops/deployment.md:181` declares two jobs, at `0 0 * * *` and `30 0 * * *`, each once a day | V6 | within the Hobby limit |
| Cron timing | `docs/ops/deployment.md:186`: "Hobby fires anywhere in the named hour." | V6 | agrees |
| Cron delivery | `docs/ops/deployment.md:190-191`: "Delivery is best effort." and "Vercel does not retry a failed run." | V6 | agrees |
| Rollback reach | `docs/ops/deployment.md:279`: "Hobby rolls back to the immediately previous deployment only" | V7 | agrees |
| Rollback and domains | `docs/ops/deployment.md:281-282`: "turns off auto-assignment of production domains" | V7 | agrees |
| Supabase backups and PITR | `docs/ops/backup-restore.md:860-861`: "Whether the project's plan keeps backups of its own, and for how long, has not been read." Lines 953 to 955 ask the same of point-in-time recovery. | S2 | open in the file, answered by S2 |

**Stale, with a quote from each side: where the cron docs live, and what Vercel calls the feature.**

- Repository (code): ADR-065 line 99 cites "vercel.com/docs/cron-jobs", and `docs/ops/deployment.md:183` says the guarantees were "read in Vercel's cron docs on 2026-10-10". Neither file mentions Schedules, and neither calls Vercel Cron legacy (ran).
- Provider today (docs): the page's front matter reads `url: "https://vercel.com/docs/schedules/cron-jobs/usage-and-pricing"` and `lastUpdated: 2026-11-05`, and its first block says "Cron Jobs are a legacy feature and will be migrated to Schedules in the future." The limits and the timing rule match what the files record (V6).

**Not stated in any of the four files** (ran: a search of the four files for commercial, fair use, bandwidth, data transfer, build minutes, model training, free plan, pro plan and pause returns nothing):

- who may use Hobby and for what (V1), and the model training clause (V4);
- Fast Data Transfer, the build limits and what happens past the included usage (V8, V9, V10);
- which plan the Supabase project is on, pausing (S1), the quotas (S3 to S5) and the auth email limits (S6).

ADR-066 states none of the points in this ticket (ran).

**Not compared.** `docs/ops/deployment.md:177` says "Hobby allows one region". That is outside the ticket's list and was not checked against Vercel today.

## What this means for the plans decision

Limited to what the quotes above support.

- **The Hobby question is the reading of one sentence, and no page settles it.** The rule is V1. A pilot that is free and by invitation takes no payment, but no page read says whether that makes it "personal or non-commercial" (inference). The doubt goes away by asking Vercel, or by moving the team to Pro at "$20/month" (V12).
- **What Hobby adds beyond the limits the runbook already records.** Vercel "may shut down and terminate projects or deployments using the Hobby plan without notice" (V1). A team past its included usage is paused and "doesn't resume on its own" (V10). Runtime logs are kept 1 hour (V11). Model training on the team's content is allowed unless it is switched off in the team settings (V4).
- **On Supabase Free the project's own dump is the only backup.** Free has no automatic backups and no PITR, and Supabase's advice to free projects is to "maintain off-site backups" (S2). `docs/ops/backup-restore.md:858` records that "The database and its backups now share one project." Pro adds daily backups kept 7 days. On no plan do they cover Storage objects (S2).
- **Pausing depends on activity, not on a quota.** It turns on "user database activity" over a week, and a paused project comes back by hand from the dashboard (S1). Whether this project's scheduled jobs count as that activity is in the section Not found.
- **Auth email does not change with the plan.** The built-in sender's limit is "the same on every plan", and the custom SMTP limit is a project setting (S6).
- **Cost of leaving both free plans, before usage.** "$20/month" for Vercel Pro (V12) and "$25/month" for Supabase Pro, with one Micro instance covered by the included compute credit (S7). That is 45 US dollars a month (inference: my sum of the two quoted prices). PITR would add about 100 more (S2).

## Not found

- **A definition of "personal", "non-commercial" or commercial use on any Vercel page read.** V2 lists where it was looked for. A web search limited to vercel.com returned, besides the terms and the pricing page, only threads on Vercel's community forum. Those are not policy and were not read.
- **Whether a free, invitation-only pilot for one family clan is "personal or non-commercial use".** No sentence settles it.
- **A monthly allowance of build minutes on Hobby.** The pages give 45 minutes per deployment, 100 deployments a day, 100 builds an hour and one build at a time (V9), and no monthly figure.
- **How far back in time a Pro rollback reaches.** V7 says an eligible deployment stays a target "only while Vercel keeps it". The deployment retention page was not read.
- **Whether queries from scheduled jobs count as "user database activity" for the pausing rule.** The pausing page does not say. This project runs two daily cron endpoints and a nightly dump (`docs/ops/deployment.md:181` and `:46`).
- **What happens to a paused Free project after the 1-year restore window.** The pausing page does not say.
- **How long Supabase's grace period lasts once a Free quota is exceeded.** S5 names the grace period and points to a Fair Use Policy that was not read.

Not checked, because it needs a dashboard or lies outside the ticket: which plan the Supabase organization is on today, the Vercel team's Model Training setting, the email rate limit set in the Supabase project, the limits of the SMTP sender itself, Hobby's single function region, and Supabase's own terms of service.
