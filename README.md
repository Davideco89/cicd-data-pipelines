# CI/CD for Data Pipelines

This project uses synthetic customer and order data to test changes to a BigQuery
revenue mart, an Airflow DAG and Terraform infrastructure. Five of six orders are
completed, including one for zero euros. Together they contribute €250 in revenue.

## Scope and requirements

The [DataSkew project brief](https://dataskew.io/projects/cicd-data-pipelines/)
calls for local quality checks, pull request tests, Terraform deployments,
protected branches and contributor documentation. This implementation focuses on
those requirements. Optional notifications and data diff checks are out of scope.

## Architecture and data flow

Pull requests to `main` trigger four workflows. The dbt and Airflow checks
independently read the same orders fixture. The Terraform dataset is separate
from both the developer dataset and temporary CI datasets.

| Workflow | Checks |
| --- | --- |
| [Code quality](.github/workflows/pre-commit-check.yml) | Runs file checks, Black, yamllint and SQLFluff on all tracked files. Also runs on pushes to `main`. |
| [dbt CI](.github/workflows/dbt-ci.yml) | Lints SQL and builds two CSV seeds, two staging views and `fct_daily_revenue` in BigQuery EU. Tests reconcile daily counts and cents against completed orders. |
| [Airflow](.github/workflows/airflow-tests.yml) | Loads the DAG with DagBag and checks task dependencies, validation and daily totals against the same orders fixture. |
| [Terraform](.github/workflows/terraform-deploy.yml) | Checks formatting, validates configuration and plans dev, staging and prod against separate remote states. |

The [Airflow DAG](dags/order_revenue.py) reads orders only at task execution.
It recomputes totals without external writes. Each task has a two-minute timeout
and one retry after 30 seconds. CI tests the DAG without running a scheduler.

## Repository structure

```text
.
├── .github/workflows/          GitHub Actions definitions
├── .pre-commit-config.yaml     Local and CI hooks
├── .sqlfluff                  BigQuery SQL rules
├── dags/order_revenue.py      Airflow tasks
├── dbt_project/
│   ├── seeds/                 Synthetic CSV inputs and tests
│   ├── models/                Staging views, revenue mart and tests
│   ├── tests/                 Amount and reconciliation checks
│   └── profiles.yml           Development and CI targets
├── terraform/
│   ├── environments/          dev, staging and prod variable files
│   ├── backend.tf             Remote workspace mapping
│   └── main.tf                Dataset and safeguards
├── tests/test_order_revenue.py
├── requirements-dev.txt
├── requirements-dbt.txt
├── setup.ps1
├── setup.bat
└── setup.sh
```

Git ignores the local `.venv`, dbt's generated `target/` and `logs/` directories,
Terraform working directories and saved plans.

## Data contract

Each build processes the full [CSV snapshot](dbt_project/seeds/) for January 1–3,
2026. Dates are calendar dates without a time zone. All input fields are required.

| Relation | Grain and key | Fields and rules |
| --- | --- | --- |
| `raw_customers` → `stg_customers` | One row per `customer_id` (STRING) | Four customers with a `customer_name` (STRING). Three have orders. |
| `raw_orders` → `stg_orders` | One row per `order_id` (STRING) | `customer_id` (STRING) must exist in customers. `order_date` is a DATE, `status` (STRING) is `completed` or `cancelled`, and `amount_cents` is a nonnegative INT64 in EUR cents. |
| `fct_daily_revenue` | One row per `order_date` with completed orders | `completed_order_count` counts all completed rows. `revenue_cents` sums their amounts. Both are INT64. |

The staging views retain cancelled orders. The [mart](dbt_project/models/marts/fct_daily_revenue.sql)
filters them out before aggregation. Each full build replaces the unpartitioned
mart table. Data test failures fail the build. The [reconciliation test](dbt_project/tests/assert_daily_revenue_reconciles.sql)
compares both metrics against raw orders and detects missing or extra dates.

## Local setup

Install Git, Python 3.13 with venv support (CI uses 3.13.14) and Docker running
Linux containers. Setup creates or verifies `.venv`, installs both requirements
files, checks dependencies and installs the Git pre-commit hook. These checks
download dependencies and need no cloud credentials. Use separate clones for
Windows and Unix environments because their virtual environments differ.

We verified the PowerShell setup and Command Prompt launcher on Windows using
`pwsh`, and the Bash setup in a Debian Bookworm Linux container. The macOS
instructions are documented but untested. GitHub Actions runs its own setup
steps on Ubuntu independently of these scripts.

### Windows PowerShell

Setup uses `py -3.13` or falls back to `python` on PATH. From Command Prompt,
run `setup.bat` in the clone to launch the same setup. It prefers `pwsh.exe`
on PATH and falls back to `powershell.exe` if unavailable. The selected shell's
execution policy must allow local scripts. If it blocks setup, contact your
administrator.

```powershell
git clone https://github.com/Davideco89/cicd-data-pipelines.git
Set-Location cicd-data-pipelines
.\setup.ps1
.\.venv\Scripts\pre-commit.exe run --all-files --show-diff-on-failure
.\.venv\Scripts\sqlfluff.exe lint dbt_project/models dbt_project/tests
$env:DBT_GCP_PROJECT = 'example-project'
.\.venv\Scripts\dbt.exe parse --project-dir dbt_project --profiles-dir dbt_project --target dev
```

Parsing checks the project locally. Only a build exercises BigQuery. Run Airflow
tests from the same directory with read-only mounts and a disposable container.

```powershell
docker run --rm --entrypoint python `
  -v "${PWD}/dags:/workspace/dags:ro" `
  -v "${PWD}/tests:/workspace/tests:ro" `
  -v "${PWD}/dbt_project/seeds:/workspace/dbt_project/seeds:ro" `
  -w /workspace apache/airflow:slim-3.4.1 `
  -B -m unittest discover -s tests -v
```

### Bash on Linux or macOS

Setup uses `python3.13` by default. To specify another Python 3.13 executable,
replace the setup line with `PYTHON_BIN="/path/to/python3.13" bash setup.sh`.

```bash
git clone https://github.com/Davideco89/cicd-data-pipelines.git
cd cicd-data-pipelines
bash setup.sh
.venv/bin/pre-commit run --all-files --show-diff-on-failure
.venv/bin/sqlfluff lint dbt_project/models dbt_project/tests
export DBT_GCP_PROJECT='example-project'
.venv/bin/dbt parse --project-dir dbt_project --profiles-dir dbt_project --target dev
docker run --rm --entrypoint python \
  -v "${PWD}/dags:/workspace/dags:ro" \
  -v "${PWD}/tests:/workspace/tests:ro" \
  -v "${PWD}/dbt_project/seeds:/workspace/dbt_project/seeds:ro" \
  -w /workspace apache/airflow:slim-3.4.1 \
  -B -m unittest discover -s tests -v
```

### Optional BigQuery Sandbox build

For a development build, install the Google Cloud CLI and use an authorized
BigQuery Sandbox project with billing disabled. The following commands write
to `cicd_dev` in the EU. Choose your shell and replace the placeholder with
your own project ID.

**PowerShell**

```powershell
$env:DBT_GCP_PROJECT = 'your-sandbox-project-id'
gcloud auth application-default login
.\.venv\Scripts\dbt.exe build --project-dir dbt_project --profiles-dir dbt_project --target dev
```

**Bash**

```bash
export DBT_GCP_PROJECT='your-sandbox-project-id'
gcloud auth application-default login
.venv/bin/dbt build --project-dir dbt_project --profiles-dir dbt_project --target dev
```

Keep the [profile](dbt_project/profiles.yml) on `dev` locally. CI sets
`DBT_CI_DATASET` for the `ci` target, creates a fresh dataset per attempt and
checks the exact name before cleanup. Inspect `manifest.json` and `run_results.json`
in the run's `dbt-<dataset>` artifact, including after a failed test.

## Validation and observed results

| Check | Historical evidence | Observed result | Date / environment |
| --- | --- | --- | --- |
| Local dbt build | Recorded build results | Two seeds and three models built, 28 tests passed. | 2026-11-12, BigQuery EU |
| Manual mart reconciliation | Daily counts and revenue compared with completed orders | Five completed orders, 25,000 cents across three dates. | 2026-11-12, BigQuery EU |
| Airflow and branch protection | [PR #5](https://github.com/Davideco89/cicd-data-pipelines/pull/5) | An incorrect expected count blocked merging. Restoring five passed all eight checks. | 2026-12-21, GitHub Actions |
| Terraform drift check | [Follow-up plan](https://github.com/Davideco89/cicd-data-pipelines/actions/runs/50876570569) | No changes after aligning expiration defaults. | 2026-12-21, GitHub Actions, dev |

The project notes proposed a single-threaded build. The exact historical command
was not confirmed. To reproduce that configuration from `dbt_project/`, run
`dbt build --profiles-dir . --target dev --threads 1` with the development
environment configured as above and its virtual environment active.

The daily reconciliation produced the following results.

| Order date | Completed orders | Revenue (EUR cents) |
| --- | ---: | ---: |
| 2026-01-01 | 2 | 15,000 |
| 2026-01-02 | 1 | 7,500 |
| 2026-01-03 | 2 | 2,500 |

After a development build, use this separate query in the same project and EU
location to check the overall totals. It does not verify the daily breakdown.

```sql
SELECT
    SUM(completed_order_count) AS completed_orders,
    SUM(revenue_cents) AS total_cents
FROM `cicd_dev.fct_daily_revenue`
```

## Local Airflow scheduler acceptance

The DAG has `schedule=None`. Manual triggers exercise the live scheduler without
testing a recurring timetable. This local procedure is separate from the CI unit
tests. Keep the timestamped report in the clone root as evidence. Git ignores
`*.log` files.

Run from the repository root with Docker in Linux container mode. The image must
already be cached locally. Use a fresh log filename for each test.
The three mounts are read-only. The container uses loopback only, publishes no
ports and keeps its SQLite metadata, credentials and raw logs in temporary storage.

### PowerShell

```powershell
$report = "airflow-$(Get-Date -Format yyyyMMdd-HHmmss).log"
docker run --rm --pull never --network none --entrypoint bash `
  -v "${PWD}/scripts:/checks:ro" `
  -v "${PWD}/dags:/source/dags:ro" `
  -v "${PWD}/dbt_project/seeds:/source/seeds:ro" `
  apache/airflow:slim-3.4.1 /checks/airflow_acceptance.sh |
  Tee-Object -FilePath $report
if ($LASTEXITCODE -ne 0) { throw 'Airflow acceptance failed' }
```

### Bash

```bash
set -o pipefail
docker run --rm --pull never --network none --entrypoint bash \
  -v "${PWD}/scripts:/checks:ro" \
  -v "${PWD}/dags:/source/dags:ro" \
  -v "${PWD}/dbt_project/seeds:/source/seeds:ro" \
  apache/airflow:slim-3.4.1 /checks/airflow_acceptance.sh |
  tee "airflow-$(date +%Y%m%d-%H%M%S).log"
```

### Reading the evidence

Require exit code zero and a final `PASS` record. The API server, DAG processor
and scheduler run together with LocalExecutor. The script triggers three manual
runs through the Airflow CLI and reads the resulting states and XComs from the
local metadata database. It never calls the task functions directly.

1. Baseline and restored runs must each return six orders, five completed including
   one zero-value order, and daily totals of 15,000, 7,500 and 2,500 cents.
2. Between those runs the private fixture changes O005 from zero to −1 cent.
   Expect a retry, a failed validation task, an `upstream_failed` aggregation
   and the same amount validation error in both `read_and_validate` attempt logs.

The report includes run IDs, UTC observation times, task states, log references,
the matched error and successful task payloads for this synthetic fixture.
Raw log paths are internal to the disposable container. Only the captured
report survives removal. A timeout or missing evidence fails the check.

The [local run from 2026-12-24](docs/evidence/airflow-scheduler-2026-12-24.jsonl)
records the successful baseline, the two failed validation attempts with the
downstream task blocked, and the successful run after fixture restoration.
The baseline and restored runs returned the same daily totals through XCom.

## CI prerequisites and contribution workflow

The following infrastructure is provisioned separately. A clone alone cannot
run the authenticated workflows.

1. Enable GitHub Actions. Configure Google Cloud Workload Identity Federation
   for GitHub OIDC using pool `github-cicd` and provider `github`. Restrict trust
   to repository ID `1426770713` and owner ID `188321134`. Allow this identity to
   impersonate `cicd-dbt-ci@arctic-keyword-507413-c8.iam.gserviceaccount.com`
   with `roles/iam.workloadIdentityUser`. Never store service account keys in GitHub.
2. Verify BigQuery job, dataset and table access, including cleanup of CI datasets,
   and access to read project billing information. The dev Terraform job requires
   disabled billing and no linked account. Keep Sandbox quotas and expiration
   limits in mind. The dbt workflow has no separate billing check.
3. In HCP Terraform organization `davideco89-data-engineering`, use project
   `cicd-data-pipelines` with three Local execution workspaces named
   `cicd-data-pipelines-dev`, `cicd-data-pipelines-staging` and `cicd-data-pipelines-prod`.
   Set GitHub Actions secret `TF_API_TOKEN` for project and workspace lookup,
   state access and locking. The runner executes Terraform 1.13.5 with Google
   provider 7.16.0. The [remote backend](terraform/backend.tf) uses `TF_WORKSPACE`
   as the workspace suffix. CI selects the matching [variable file](terraform/environments/).

Start a feature branch from current `main`, run the local checks and review the diff.
Fork PRs cannot pass authenticated CI. The dbt build accepts same-repository PRs.
Terraform also requires the repository owner as author, actor and rerun initiator.
Contributors should have the maintainer inspect changes before running them on a
trusted branch. Restrict write access because branch code can use CI credentials.

## Deployment and recovery

After a merge, Terraform checks that the push SHA belongs to a merged PR and
regenerates the dev plan at that revision. Only creation or no change for the EU
dataset `cicd_pipeline_dev` is allowed. The workflow checks the current `main` SHA
before applying the saved plan. PR plans stay on their runners. Staging and prod
are plan-only. Deployment covers infrastructure only.

If deployment fails, check whether apply already succeeded. Compare the latest
remote state, actual dataset and plan before retrying. A follow-up plan exits
with 0 for no changes, 1 for an error and 2 for pending changes. Resolve drift
through a reviewed PR. For a transient failure, rerun only the current merge after
checking for active locks. Reverting code cannot restore deleted data or state.

## Implementation decisions and deviations

| Brief or reference | Choice | Reason | Verification |
| --- | --- | --- | --- |
| dbt PR build | Full build in an isolated dataset per attempt | The small fixture fits a full build without a production manifest. | Inspect the run artifact and cleanup log. |
| Terraform environments | Plan all three, apply only dev | Limit writes in the shared Sandbox project. | Review the environment plans and dev follow-up plan. |
| PR review | Require checks and resolved conversations with zero approvals | A sole maintainer cannot independently approve their own PR. | [Branch protection](#branch-protection) and PR #5. |

## Known limitations

The three-day fixture tests correctness at small scale. The DAG passes the full
list of orders between tasks through XCom, so larger inputs would need a different
handoff. Airflow tests in CI do not exercise a live scheduler. Staging and production
plans do not prove that deployments in those environments would succeed.

## Troubleshooting

### Pre-commit reports `failed to build image pip` on Windows

Point virtualenv at a short, writable directory under your user profile and retry.
This workaround applies to the current PowerShell session. The root cause remains
unconfirmed.

```powershell
$env:VIRTUALENV_OVERRIDE_APP_DATA = Join-Path $HOME 'venv-cache'
.\.venv\Scripts\pre-commit.exe run --all-files --show-diff-on-failure
```

### The bq CLI reports `TimeoutError 10060`

The CLI timeout remains unresolved. To verify the data, we ran the same read-only
`SELECT` in the BigQuery web editor with the processing location set to EU.
Check the original job status before retrying anything that writes data.

### BigQuery returns 403 when CI creates a dataset

Check which service account authenticated and verify its project permissions.
Granting `roles/bigquery.user` to `cicd-dbt-ci` on the Sandbox project resolved
the missing dataset creation permission. The existing WIF setup stayed in place.

### The dev billing check returns 403 with `SERVICE_DISABLED`

Enabling the Cloud Billing API (`cloudbilling.googleapis.com`) allowed the
workflow to read billing information. Billing remained disabled and no billing
account was linked.

### A dbt CI dataset remains after a run

The cleanup step uses `always()` after successful dataset creation, even if dbt fails.
Runner loss, a timeout or a failed delete can still leave a dataset behind.
A rerun uses a new attempt number and leaves earlier datasets untouched.

1. In GitHub Actions, confirm the attempt has ended. Check the creation and cleanup
   logs for that attempt. The dataset name is `ci_pr_<pr_number>_<run_id>_<run_attempt>`.
   For example, PR 42, run 123456789, attempt 2 uses `ci_pr_42_123456789_2`.
2. Inspect the exact dataset with this read-only command, replacing the example name.

   ```sh
   bq show --format=prettyjson arctic-keyword-507413-c8:ci_pr_42_123456789_2
   ```

3. Match the project, dataset ID, EU location and creation time to that attempt.
   If ownership is uncertain or jobs are still running, stop. Otherwise, an authorized
   operator can manually remove only that confirmed dataset in the BigQuery console.
   Never remove `cicd_dev` or select datasets by prefix alone.
4. Repeat the same command and confirm `Not found`. An access error leaves the
   outcome unverified.

As CI volume grows, track leftover datasets by run and attempt so operators can
investigate older failures independently of the latest green build.

### Terraform reports expiration drift after creating the dev dataset

After PR #3 merged into `main` at `f5e2e11`,
[run 50871933192](https://github.com/Davideco89/cicd-data-pipelines/actions/runs/50871933192)
added one dataset. The follow-up `terraform plan -detailed-exitcode` exited with code 2.
It proposed one in-place update changing both `default_table_expiration_ms` and
`default_partition_expiration_ms` from `5184000000` to `null`. That update was never applied.

Inspect the dataset with this read-only command.

```sh
bq show --format=prettyjson arctic-keyword-507413-c8:cicd_pipeline_dev
```

Both `defaultTableExpirationMs` and `defaultPartitionExpirationMs` showed `5184000000`
milliseconds. BigQuery Sandbox had set its 60-day defaults for tables and partitions.
PR #4 declared both defaults explicitly in [terraform/main.tf](terraform/main.tf)
and kept the deletion safeguards in place.

On `main` at `e8215e8`,
[run 50876570569](https://github.com/Davideco89/cicd-data-pipelines/actions/runs/50876570569)
preserved the dataset. Terraform reported `0 added, 0 changed, 0 destroyed` and
the follow-up plan returned `No changes`.

## Branch protection

The GitHub API confirmed that [Protect main](https://github.com/Davideco89/cicd-data-pipelines/rules/30152862)
is active. Ruleset `30152862` blocks deletion and force pushes to `main` and allows
no bypasses. Changes require a pull request with all review conversations resolved.
As a deviation from the DataSkew review requirement, this single-maintainer repository
requires zero approving reviews.

The branch must be up to date with `main` and pass all eight required GitHub Actions checks.

- `dbt build`
- `terraform (prod)`
- `terraform (staging)`
- `terraform (dev)`
- `DAG validation and unit tests`
- `SQLFluff`
- `Pre-commit checks`
- `trust`

[PR #5](https://github.com/Davideco89/cicd-data-pipelines/pull/5) tested enforcement.
An intentionally wrong completed-order count at `0af931b` caused
[Airflow to fail](https://github.com/Davideco89/cicd-data-pipelines/actions/runs/50885380759)
and GitHub reported `BLOCKED`. Restoring the assertion at `84e0281` produced a
[passing Airflow run](https://github.com/Davideco89/cicd-data-pipelines/actions/runs/50886071894),
eight green checks and `CLEAN`. The test PR was closed without merging.

## Credits and licence

DataSkew supplied the project brief. The synthetic CSV fixtures were created for
this repository. GitHub Actions, pre-commit, SQLFluff, dbt, Apache Airflow,
Docker, Google Cloud and Terraform remain subject to their respective upstream
licences or service terms. This repository's original code is released under
the [MIT licence](LICENSE).
