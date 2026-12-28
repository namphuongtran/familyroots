# What GitHub Actions costs on a public repository

- **Compute costs nothing here.** Standard GitHub-hosted runners are "free and unlimited" on a public repository and do not reduce the plan's included compute usage, and every job in this repository's workflows runs on one, `ubuntu-latest`. Confidence: high, three GitHub pages say it.
- **Billed or capped anyway:** larger runners are billed on public repositories too, and the Actions cache is capped at 10 GB per repository and charged only when that limit is raised. No sentence was found that says artifact storage in a public repository is free: the pages introduce storage allowances with the words "For private repositories". Confidence: high for runners and cache, open for artifacts.
- **Schedules and disabled workflows:** a scheduled run can be delayed or dropped when GitHub is under load, and in a public repository a schedule is disabled after 60 days without repository activity. Whether a workflow in state `disabled_manually` can still be called with `workflow_call` is not found in the official docs.

Research for issue #469. Every block quote is a sentence copied from the docs.github.com page named in the `Source:` line under it, read on 2026-12-28. Each page was fetched once, and the quotes were checked by script against the saved copy. Labels on my own statements: **docs** means a quoted sentence or a named table on the page says it, **code** means a file and line in this repository at `5f1edd7`, **ran** means command output read on 2026-12-28, **inference** means my reading, which no quoted sentence states.

Terms: a **standard runner** is a GitHub-hosted machine picked with a label such as `ubuntu-latest`. A **larger runner** is a GitHub-hosted machine with more cores or a GPU. `disabled_manually` is the state the REST API gives a workflow that someone switched off. `workflow_call` is the trigger that lets a job in one workflow call another workflow, which GitHub calls a reusable workflow.

## 1. Standard runners on a public repository, and which runner types are not free

**Answer.** Standard GitHub-hosted runners cost nothing on a public repository and do not draw from the plan's included compute usage (docs). Self-hosted runners are free as well (docs). The docs name one runner type that is billed on a public repository: the larger runner. It is billed per minute there, and it exists only for organizations and enterprises on GitHub Team or GitHub Enterprise Cloud (docs).

> The following usage remains free independently and does not reduce the included compute usage:
>
> Standard GitHub-hosted runners in public repositories.
>
> Self-hosted runners.
>
> The use of standard GitHub-hosted runners is free:
>
> In public repositories
>
> Larger runners are billed for public repositories.

Source: https://docs.github.com/en/billing/concepts/product-billing/github-actions (read 2026-12-28)

The first three lines are a sentence and the two items of the list under it. The fourth and fifth are a sentence and the first item of its list. The other two items of that list are "For GitHub Pages" and "For Dependabot".

> Use of the standard GitHub-hosted runners is free and unlimited on public repositories.

Source: https://docs.github.com/en/actions/reference/runners/github-hosted-runners (read 2026-12-28)

That sentence sits under the heading "Standard GitHub-hosted runners for public repositories", above a table of workflow labels. The table lists `ubuntu-latest`, other Ubuntu, Windows and macOS labels, and the single-CPU `ubuntu-slim` (docs, table).

> GitHub Actions usage is free for standard GitHub-hosted runners in public repositories, and for self-hosted runners.

Source: https://docs.github.com/en/actions/concepts/billing-and-usage (read 2026-12-28)

> You can choose one of the standard GitHub-hosted runner options or, if you are on the GitHub Team or GitHub Enterprise Cloud plan, you can provision a runner with more cores, or a runner that's powered by a GPU processor. These machines are referred to as "larger runner."

Source: https://docs.github.com/en/actions/concepts/runners/github-hosted-runners (read 2026-12-28)

> Larger runners are only available for organizations and enterprises using the GitHub Team or GitHub Enterprise Cloud plans.
>
> Larger runners are not free for public repositories.

Source: https://docs.github.com/en/billing/reference/actions-runner-pricing (read 2026-12-28)

The same page prices larger runners under three headings: "x64-powered larger runners", "arm64-powered larger runners" and "GPU-powered larger runners" (docs).

> Where available, larger runner costs can draw from the included compute usage for accounts on GitHub Team and GitHub Enterprise Cloud. After the included value is consumed, usage is billed at the per-minute rate. Usage in public repositories is also billed at the per-minute rate.

Source: https://docs.github.com/en/actions/concepts/runners/larger-runners (read 2026-12-28)

## 2. What is metered or capped regardless: larger runners, cache storage, artifact storage

### Larger runners

Billed per minute on public repositories, as quoted in section 1 (docs). One more condition:

> Larger runners require a valid payment method.

Source: https://docs.github.com/en/billing/concepts/product-billing/github-actions (read 2026-12-28)

### Cache storage

**Answer.** Capped, and free up to the cap. The default cap is 10 GB per repository. Entries not accessed for 7 days are removed, and older caches are evicted when the cap is reached. A charge arises only when someone raises the limit above 10 GB and the extra is used (docs). None of these sentences sets a different size rule for public repositories. The one difference stated is the longest cache retention that can be configured (docs). That the size cap covers public repositories too is an inference from the absence of an exception.

> Cache storage: Actions cache storage is a separate allowance of 10 GB per repository. Cache storage is not shared with artifacts or GitHub Packages.
>
> The repository owner will only be charged if the repository cache storage limit has been configured higher than the included usage.

Source: https://docs.github.com/en/billing/concepts/product-billing/github-actions (read 2026-12-28)

> GitHub will remove any cache entries that have not been accessed in over 7 days. There is no limit on the number of caches you can store, but the total size of all caches in a repository is limited. By default, the limit is 10 GB per repository, but this limit can be increased by enterprise owners, organization owners, or repository administrators. Any usage beyond 10 GB is billed to your account. Once a repository has reached its maximum cache storage, the cache eviction policy will create space by deleting the caches in order of last access date, from oldest to most recent.
>
> Increasing the limit beyond the default 10 GB will incur additional costs, if that storage is used.

Source: https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching (read 2026-12-28)

> Cache retention: The number of days to retain caches before automatic deletion. The default is 7 days. You can configure up to 90 days for public repositories or 365 days for private and internal repositories (or up to the limit set by your organization).

Source: https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository (read 2026-12-28)

### Artifact storage

**Answer.** Open. The pages give each plan an artifact storage amount and a price beyond it, and they introduce storage metering with the words "For private repositories" (docs). No sentence read says that artifact storage in a public repository is free, and none says that it counts against the plan: not found in the official docs. What the docs do state for a public repository is retention: 90 days by default, and 90 days at most (docs).

> For private repositories, usage is measured against two parts of your plan:
>
> Storage: Artifact and cache storage have separate allowances. Storage charges accumulate throughout the month based on hourly usage, and your accrued storage charges reset to zero at the start of each billing cycle.
>
> The artifact storage amounts shown are shared with GitHub Packages.

Source: https://docs.github.com/en/billing/concepts/product-billing/github-actions (read 2026-12-28)

The plan table on that page gives GitHub Free `500 MB` of artifact storage and `10 GB` of cache storage per repository. Its price table charges `$0.25 USD` per GB per month for shared storage (artifacts and GitHub Packages) and `$0.07 USD` for Actions cache (docs, tables).

> For private repositories, each GitHub account receives storage and a monthly included compute usage, depending on the account's plan.

Source: https://docs.github.com/en/actions/concepts/billing-and-usage (read 2026-12-28)

> By default, checks, workflow runs, commit statuses, and the artifacts and log files generated by workflows are retained for 90 days before they are automatically deleted.
>
> For public repositories: you can change this retention period to anywhere between 1 day or 90 days.

Source: https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository (read 2026-12-28)

Inference: both sentences that introduce a storage allowance open with "For private repositories", so the likeliest reading is that artifacts in a public repository are not measured against the plan. That is a reading of scope, not a quoted statement. The nearest explicit sentence about public content is about packages, which share the artifact storage amount:

> GitHub Packages usage is free for public packages.

Source: https://docs.github.com/en/billing/concepts/product-billing/github-packages (read 2026-12-28)

### Two more caps that no sentence ties to visibility

> Each job in a workflow can run for up to 6 hours of execution time. If a job reaches this limit, the job is terminated and fails.

Source: https://docs.github.com/en/actions/reference/limits (read 2026-12-28)

The job concurrency table on that page gives a standard GitHub-hosted runner on the Free plan 20 total concurrent jobs, of which at most 5 on macOS (docs, table).

## 3. A scheduled workflow on a quiet repository

**Answer.** The docs tie delay and dropped runs to load on GitHub, not to how quiet the repository is. The one rule about a quiet repository is the automatic disable after 60 days without repository activity, and it is stated for public repositories (docs).

> The schedule event can be delayed during periods of high loads of GitHub Actions workflow runs. High load times include the start of every hour. If the load is sufficiently high enough, some queued jobs may be dropped. To decrease the chance of delay, schedule your workflow to run at a different time of the hour.
>
> In a public repository, scheduled workflows are automatically disabled when no repository activity has occurred in 60 days.
>
> This event will only trigger a workflow run if the workflow file exists on the default branch.
>
> The shortest interval you can run scheduled workflows is once every 5 minutes.
>
> For a deactivated scheduled workflow, if a user with write permissions to the repository makes a commit that changes the cron schedule on the workflow, the workflow will be reactivated, and that user will become the actor associated with any workflow runs.
>
> Notifications for scheduled workflows are sent to the user who last modified the cron syntax in the workflow file.

Source: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule (read 2026-12-28)

> To prevent unnecessary workflow runs, scheduled workflows may be disabled automatically. When a public repository is forked, scheduled workflows are disabled by default. In a public repository, scheduled workflows are automatically disabled when no repository activity has occurred in 60 days.

Source: https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows (read 2026-12-28)

Neither page says how long a delay can last, whether a dropped run is retried or reported, or what counts as "repository activity".

## 4. Can a `disabled_manually` workflow still be called with `workflow_call`

**Answer.** Not found in the official docs. The page on disabling speaks of a workflow no longer "being triggered" and of re-runs being refused. It does not mention reusable workflows. The pages on reusable workflows list the conditions for calling one and do not mention a disabled workflow.

> Disables a workflow and sets the state of the workflow to disabled_manually.

Source: https://docs.github.com/en/rest/actions/workflows#disable-a-workflow (read 2026-12-28)

> Disabling a workflow allows you to stop a workflow from being triggered without having to delete the file from the repo.
>
> Disabling a workflow doesn't cancel its existing runs, but you can't re-run those runs or their jobs while the workflow is disabled. Enable the workflow first to re-run it.

Source: https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows (read 2026-12-28)

> A reusable workflow can be used by another workflow if any of the following is true:
>
> Both workflows are in the same repository.
>
> When a reusable workflow is triggered by a caller workflow, the github context is always associated with the caller workflow.

Source: https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations (read 2026-12-28)

> If you reuse a workflow, billing is always associated with the caller workflow.

Source: https://docs.github.com/en/actions/concepts/billing-and-usage (read 2026-12-28)

Checked by searching the saved page text (ran): the word "disable", in any form, appears nowhere on the three pages about reusable workflows. They are the reference page above, https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows and https://docs.github.com/en/actions/concepts/workflows-and-actions/reusing-workflow-configurations. The words "reusable", "workflow_call" and "called" appear nowhere on the page about disabling.

No community discussion is cited. Four generic searches of GitHub's community discussions on 2026-12-28 returned no thread on this question (ran).

## What this means for the ticket

Only what the quotes support, joined to labelled facts about this repository.

- **"To save Actions minutes" has no compute cost behind it.** The repository is public and owned by a user account (ran). Every `runs-on` line in `.github/workflows/` is `ubuntu-latest` (code: 14 lines in 8 files), a label in the table of standard runners for public repositories, and that use is "free and unlimited" (docs). The seven workflows in state `disabled_manually` (ran) would use no billed minutes if they were switched back on.
- **No billed runner type is within reach as things stand** (inference from two facts). Larger runners are limited to organizations and enterprises on GitHub Team or GitHub Enterprise Cloud (docs), and the owner is a user account (ran).
- **For the decision on which workflows run on every pull request (#361):** minutes on standard runners are not a constraint (docs). The stated caps are 20 concurrent jobs on the Free plan and 6 hours per job (docs). The docs do not say whether the two gates that `release.yml` calls (`.github/workflows/release.yml:54` and `:58`, code) would run while they stay disabled. Release and both gates are disabled today, and the Actions API lists no run of Release (ran), so this repository's history does not answer it either.
- **For a scheduled probe (#401, option 2(c)):** it uses no billed minutes on a standard runner (docs). What the docs do not promise is timing. A run can be delayed or dropped under load, the shortest interval is 5 minutes, and the schedule is disabled after 60 days without repository activity. Notifications go to the user who last modified the cron syntax (docs).
- **For the backup schedule (#258):** the same limits apply. `db-backup.yml` is set to minute 15 of the hour (`.github/workflows/db-backup.yml:4`, code), away from the start of the hour that the docs name as a high load time (docs). It is off because the maintainer disabled it (`docs/ops/backup-restore.md:27-28`, code; state `disabled_manually`, ran).
- **Storage:** the cache cannot produce a charge unless someone raises the 10 GB limit (docs). Artifacts are the one cost question the docs leave open for a public repository.

## Not found

- A sentence on whether a workflow in state `disabled_manually` can be called through `workflow_call`. Not found in the official docs, and no community thread was found either. One test run would settle it: with the called workflow disabled and its caller enabled, trigger the caller and read whether the called jobs run.
- A sentence that artifact storage in a public repository is free, or that it counts against the plan's artifact storage amount. Not found in the official docs. The owner account's billing usage page would show whether any artifact storage is metered.
- A definition of "repository activity" for the 60 day rule.
- A bound on how long a scheduled run can be delayed, and whether a dropped run is retried, reported or notified.
- Whether the free minutes used in a public repository still appear in a usage report.
- Not checked: the plan of the account that owns this repository. The Free plan rows are quoted without confirming that they are the ones that apply.
