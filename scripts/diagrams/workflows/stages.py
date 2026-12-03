"""Workflow files and stages of the pipeline page: one stage is one job of .github/workflows (or a part of a long job).

Each task names the YAML steps it covers; build.py checks them against the real workflow files.
"""

from typing import Any


def task(
    t: str, do: str, steps: str | list[str], i: str | None = None, always: bool = False
) -> dict[str, Any]:
    d: dict[str, Any] = {"t": t, "do": do, "steps": steps if isinstance(steps, list) else [steps]}
    if i:
        d["if"] = i
    if always:
        d["always"] = True
    return d


def stage(
    file: str, job: str, name: str, meta: str, summary: str, tasks: list[dict[str, Any]]
) -> dict[str, Any]:
    return dict(file=file, job=job, name=name, meta=meta, summary=summary, tasks=tasks)


SETUP = "Runs the composite action .github/actions/setup-iac: Terraform 1.16.2 (no wrapper) and Terragrunt 1.1.5, downloaded and checked against its SHA256SUMS."
LOCK = "IAC_TOOL is terraform or unset"
CRED = "Assumes the role in the ROLE_ARN secret through GitHub OIDC (short-lived credentials, region AWS_REGION)."
ACCT = "aws sts get-caller-identity must return the account in the AWS_ACCOUNT_ID secret; otherwise the job stops."
DEPLOY_META = (
    "ubuntu-latest, environment: dev|prod, concurrency deploy-<env> (never cancels a running one)"
)
DEV_META = "ubuntu-latest, environment: dev, concurrency deploy-dev (shared with Deploy DEV)"
SCAN = "Scan with the custom rules"

stages = {
    "ci_iac": stage(
        "ci.yml",
        "iac",
        "IaC format and standards",
        "ubuntu-latest, no AWS access",
        "Checks the format of the Terraform module and the Terragrunt files, the mandatory tags and the S3 state backend. It reads files only.",
        [
            task(
                "Check out, set up tools",
                "Gets the code and installs the pinned Terraform and Terragrunt. " + SETUP,
                ["Checkout Repository", "Setup IaC Tooling"],
            ),
            task(
                "Check Terraform format",
                "terraform fmt -check -recursive on aws/terraform/modules; any unformatted file fails the job.",
                "Terraform Format",
            ),
            task(
                "Check Terragrunt format",
                "terragrunt hcl fmt --check in aws/terraform/environments.",
                "Terragrunt HCL Format",
            ),
            task(
                "Check mandatory tags",
                "root.hcl must list team-owner, project-name, app-name, repo-name and env-type, and repo-name must equal the repository name.",
                "Validate mandatory tags in root.hcl",
            ),
            task(
                "Check S3 remote state",
                'root.hcl must declare backend = "s3" (not commented out).',
                "Validate S3 remote state",
            ),
        ],
    ),
    "ci_validate": stage(
        "ci.yml",
        "terraform-validate",
        "Terraform validate",
        "ubuntu-latest, no credentials",
        "Initialises the api-hostname module without a backend and validates it. No AWS call.",
        [
            task(
                "Check out, set up tools",
                "Gets the code and installs the pinned Terraform and Terragrunt. " + SETUP,
                ["Checkout Repository", "Setup IaC Tooling"],
            ),
            task(
                "Validate the module",
                "terraform init -backend=false and terraform validate in aws/terraform/modules/api-hostname.",
                "Validate Modules",
            ),
        ],
    ),
    "ci_tests": stage(
        "ci.yml",
        "plan-guard-tests",
        "Python unit tests",
        "ubuntu-latest, Python 3.14, no AWS access",
        "Runs the tests in aws/scripts/tests with pytest: the plan guard rules and the local change set helper (skipped: that helper is git-ignored).",
        [
            task("Check out code", "Gets the code.", "Checkout Repository"),
            task("Set up Python 3.14", "actions/setup-python with Python 3.14.", "Setup Python"),
            task(
                "Install dependencies",
                "pip installs scripts/requirements-dev.txt (pytest, ruff, PyYAML, pinned).",
                "Install test dependencies",
            ),
            task(
                "Run pytest",
                "python -m pytest aws/scripts/tests -v; any failing test fails the job.",
                "Test aws/scripts (plan guard and local helper)",
            ),
        ],
    ),
    "ci_docs": stage(
        "ci.yml",
        "docs",
        "Docs",
        "ubuntu-latest, Python 3.14, no AWS access",
        "Lints the Python of scripts/ and aws/scripts and checks that every committed diagram is what its builder gives.",
        [
            task(
                "Check out, set up Python",
                "Gets the code and Python 3.14 with the pip cache.",
                ["Checkout Repository", "Setup Python"],
            ),
            task(
                "Install dependencies",
                "pip installs scripts/requirements-dev.txt (pytest, ruff, PyYAML, pinned).",
                "Install Dependencies",
            ),
            task(
                "Run ruff lint and format",
                "ruff check and ruff format --check on scripts and aws/scripts.",
                "Ruff (lint and format)",
            ),
            task(
                "Check diagrams are current",
                "pytest scripts/tests runs every diagram builder with --check: the workflows page, the architecture page and docs/architect_layers.drawio must equal what the builders give.",
                "Pytest (diagram builders --check)",
            ),
        ],
    ),
    "r_scan": stage(
        "custom-rules-scan.yml",
        "custom-rules-scan",
        "Custom rules scan",
        "ubuntu-latest, 15 min, rules v1.2.1 (pinned commit), no AWS access",
        "Runs only the organization's custom Checkov controls of the target environment on aws/, with the scan tool of the private rules repository checked out at a pinned commit. No other workflow waits for this job.",
        [
            task(
                "Check out this repository",
                "actions/checkout into the folder app, without keeping the credentials. The folder scanned is aws/ (SCAN_DIRECTORY).",
                "Check out this repository",
            ),
            task(
                "Check out the private rules",
                "actions/checkout of nubesegura-checkov-custom-rules at the pinned commit RULES_COMMIT (v1.2.1) with the CHECKOV_RULES_READ_TOKEN secret (read-only token). A missing or invalid token fails here.",
                "Check out the rules",
            ),
            task(
                "Set up Python 3.12",
                "actions/setup-python with Python 3.12 and the pip cache.",
                "Set up Python",
            ),
            task(
                "Install Checkov 3.4.12",
                "pip install -r requirements.txt of the rules: checkov==3.4.12.",
                "Install Checkov",
            ),
            task(
                "Resolve the environment",
                "Pull request: the target branch; push: the pushed branch. BRANCH_ENVIRONMENTS maps develop = dev and main = prod; any other branch would use dev with a notice.",
                "Resolve the environment",
            ),
            task(
                "Scan the environment controls",
                "Checkov runs only the custom controls of the environment: dev SC-AWS-S3-001 and SC-AWS-S3-003, prod SC-AWS-S3-001 to SC-AWS-S3-004. Built-in checks do not run; a .checkov.yaml at the root of aws/ is set aside. A file Checkov cannot parse stops the scan with an error (fails closed).",
                SCAN,
            ),
            task(
                "Write the job summary",
                "Rules reference v1.2.1, event, deciding branch, environment, the counts PASSED, FAILED, EXCEPTED, REJECTED-SKIP and a table of the blocking and excepted results.",
                SCAN,
            ),
            task(
                "Block or pass",
                "Any FAILED or REJECTED-SKIP (an inline checkov:skip is rejected) without a valid exception in exceptions.yaml of the rules repository fails the job; an expired exception blocks again. No matching resource: green with zero results.",
                SCAN,
            ),
        ],
    ),
    "d_guard": stage(
        "deploy.yml",
        "deploy",
        "Guards and login",
        DEPLOY_META,
        "Part 1 of the single deploy job. The calling job starts it only on a manual run, or on a push when the repository variable DEPLOY_ON_PUSH is 'true'. The branch, the owning IaC tool and the configuration are checked before any AWS call, then the job logs in and checks the account.",
        [
            task(
                "Check out code",
                "Gets the code of the branch that started the run.",
                "Checkout Repository",
            ),
            task(
                "Check branch matches env",
                "dev may only run from refs/heads/develop and prod only from refs/heads/main; any other branch stops the job.",
                "Validate branch for the environment",
            ),
            task(
                "Check IaC tool lock",
                "Reads the GitHub environment variable IAC_TOOL: only terraform (or unset) continues. cloudformation stops the job and points to the local CloudFormation script.",
                "Check the IaC tool of the environment",
            ),
            task(
                "Check configuration",
                "AWS_REGION, ROUTE53_ZONE_ID, the secrets ROLE_ARN, AWS_ACCOUNT_ID, SUPPORT_EMAIL and at least one API_WEIGHT_* must be set; AWS_REGION must equal aws_region in env.hcl.",
                "Validate environment configuration",
            ),
            task("Log in to AWS (OIDC)", CRED, "Configure AWS Credentials"),
            task("Verify target account", ACCT, "Verify target AWS account"),
        ],
    ),
    "d_apply": stage(
        "deploy.yml",
        "deploy",
        "Plan, guard, apply",
        DEPLOY_META,
        "Part 2 of the deploy job: Terragrunt plans the api-hostname unit once, the plan guard reads that saved plan, and the same file is applied.",
        [
            task("Set up Terraform, Terragrunt", SETUP, "Setup IaC Tooling"),
            task(
                "Plan the unit",
                "terragrunt plan -out=tfplan in <env>/us-east-2/edge/api-hostname. The module reads the backend registry in SSM and fails when every published backend has weight 0.",
                "Terragrunt Plan",
            ),
            task(
                "Refuse deletes, replacements",
                "aws/scripts/plan_guard.py check on the plan JSON: any delete or replacement fails, except the pure delete of a weighted record of a backend no longer published, of the ws record, or of a retired 90/60/15 day alarm. Retired items go to the job summary.",
                "Refuse destroys and replacements",
            ),
            task(
                "Apply the saved plan",
                "terragrunt apply tfplan: exactly what the guard checked.",
                "Terragrunt Apply",
            ),
            task(
                "Write the summary",
                "Host name and the weight of every published backend (terragrunt output) in the job summary.",
                "Summary of the API edge",
            ),
        ],
    ),
    "x_guard": stage(
        "destroy-dev.yml",
        "destroy",
        "Guards and login",
        DEV_META + ", 120 min",
        "Part 1 of the destroy job: request, IaC tool lock and configuration are checked before AWS, then the job logs in to the dev account.",
        [
            task(
                "Check out code",
                "Gets the code of the branch that started the run.",
                "Checkout Repository",
            ),
            task(
                "Validate the request",
                "Only refs/heads/develop may run it; mode destroy also needs the repository name typed in confirm.",
                "Validate the request",
            ),
            task(
                "Check IaC tool lock",
                "Only IAC_TOOL terraform (or unset) continues; cloudformation stops and points to the local destroy script.",
                "Check the IaC tool of the environment",
            ),
            task(
                "Check configuration",
                "AWS_REGION, ROLE_ARN and AWS_ACCOUNT_ID must be set, and AWS_REGION must equal aws_region in dev/env.hcl.",
                "Validate environment configuration",
            ),
            task("Log in to AWS (OIDC)", CRED, "Configure AWS Credentials"),
            task(
                "Verify target account",
                "The caller account must equal AWS_ACCOUNT_ID; the account number is masked in the log.",
                "Verify target AWS account",
            ),
        ],
    ),
    "x_run": stage(
        "destroy-dev.yml",
        "destroy",
        "Plan and destroy",
        DEV_META + ", 120 min",
        "Part 2: refuses to destroy while a backend still publishes its target, plans the destruction, and destroys only in mode destroy, then checks that nothing is left.",
        [
            task("Set up Terraform, Terragrunt", SETUP, "Setup IaC Tooling"),
            task(
                "Check no backend published",
                "Lists /oecalc/dev/api-backends in SSM. A published backend is a warning in mode plan and stops mode destroy.",
                "Check that no backend is still published",
            ),
            task(
                "Plan the destruction",
                "terragrunt run --all -- plan -destroy (lock timeout 300 s); the output is kept for the summary.",
                "Plan the destruction",
            ),
            task(
                "Write the summary",
                "Plan lines per unit and up to 150 resources that would be destroyed, in the job summary.",
                "Summary of what would be destroyed",
            ),
            task(
                "Destroy",
                "terragrunt run --all -- destroy -auto-approve.",
                "Destroy",
                "mode is destroy",
            ),
            task(
                "Verify nothing left",
                "aws/scripts/post_destroy_check.py (read only, 4 retries 60 s apart): resources tagged repo-name and env-type=dev, plus untagged kinds by naming convention. Anything left fails the job.",
                "Verify nothing is left behind",
                "mode is destroy",
            ),
        ],
    ),
    "f_guard": stage(
        "drift-check.yml",
        "drift",
        "Guards and login",
        DEV_META,
        "Part 1 of the drift job: always checks out develop, then the same lock, configuration, login and account checks as the deployment.",
        [
            task(
                "Check out develop",
                "Gets the develop branch, whatever branch started the run (scheduled runs use the default branch copy of this file).",
                "Checkout Repository",
            ),
            task(
                "Check IaC tool lock",
                "Only IAC_TOOL terraform (or unset) continues; cloudformation stops the job: the drift check is for Terraform deployments only.",
                "Check the IaC tool of the environment",
            ),
            task(
                "Check configuration",
                "Same checks as the deployment for dev: region, zone, three secrets, at least one API_WEIGHT_*, region equal to env.hcl.",
                "Validate environment configuration",
            ),
            task("Log in to AWS (OIDC)", CRED, "Configure AWS Credentials"),
            task("Verify target account", ACCT, "Verify target AWS account"),
        ],
    ),
    "f_plan": stage(
        "drift-check.yml",
        "drift",
        "Plan only, never apply",
        DEV_META,
        "Part 2: one plan with -detailed-exitcode, classified in the summary. The job fails on drift or on a plan error, so GitHub notifies the owner.",
        [
            task("Set up Terraform, Terragrunt", SETUP, "Setup IaC Tooling"),
            task(
                "Plan (detailed exit code)",
                "terragrunt plan -detailed-exitcode -lock=false; exit code 0 no changes, 2 changes, other error. The step itself always passes.",
                "Terragrunt Plan (detailed exit code)",
            ),
            task(
                "Classify in the summary",
                "0: no drift. 2: plan_guard.py summary classifies backend retired, backend new, weights changed, other drift. Other: the error lines (for example the weights guard).",
                "Summary of the drift",
            ),
            task(
                "Fail on drift or error",
                "Exit code 2 or any error fails the job; 0 passes.",
                "Fail when there is drift or an error",
            ),
        ],
    ),
}

files = {
    "ci.yml": {
        "role": "Quality gates: Terraform format, team standards, module validation, the Python unit tests, and the docs job (lint and diagrams up to date). It never touches AWS. A newer pull request run of the same ref cancels the older one; a run called by a deploy has its own concurrency group and is never cancelled.",
        "triggers": [
            "pull request to develop or main",
            "called by deploy-dev.yml and deploy-prod.yml",
        ],
    },
    "custom-rules-scan.yml": {
        "role": "Runs the organization's custom Checkov rules on aws/ in one local job: it checks out the private rules repository at a pinned commit (v1.2.1) with the read token CHECKOV_RULES_READ_TOKEN and runs its scan tool. A separate workflow: no deploy waits for it; a red scan blocks a merge only if it is a required status check.",
        "triggers": [
            "pull request to develop or main",
            "push to develop or main (no paths filter)",
        ],
    },
    "deploy-dev.yml": {
        "role": "Entry point of dev: runs CI, then the reusable deployment with environment dev. The deploy job runs on a manual run, or on a push only when DEPLOY_ON_PUSH is 'true' (false today, so a push runs CI only).",
        "triggers": [
            "push to develop that changes aws/terraform/environments/**, aws/terraform/modules/**, .github/workflows/** or .github/actions/**",
            "manual (no inputs)",
        ],
    },
    "deploy-prod.yml": {
        "role": "Entry point of prod: runs CI, then the reusable deployment with environment prod. The deploy job runs on a manual run, or on a push only when DEPLOY_ON_PUSH is 'true' (false today, so a push runs CI only).",
        "triggers": [
            "push to main that changes aws/terraform/environments/**, aws/terraform/modules/**, .github/workflows/** or .github/actions/**",
            "manual (no inputs; only main passes the branch check)",
        ],
    },
    "deploy.yml": {
        "role": "The reusable Terragrunt deployment of one environment (one job, shown in two parts).",
        "triggers": ["called by deploy-dev.yml and deploy-prod.yml (input environment)"],
    },
    "destroy-dev.yml": {
        "role": "Manual teardown of dev with Terragrunt: plan by default, typed confirmation to destroy. prod has no destroy workflow.",
        "triggers": ["manual (inputs mode = plan | destroy, confirm), from develop only"],
    },
    "drift-check.yml": {
        "role": "Daily read-only Terraform plan of dev; fails when the plan is not empty or cannot be computed.",
        "triggers": ["schedule 17 6 * * * (daily 06:17 UTC)", "manual (no inputs)"],
    },
}
