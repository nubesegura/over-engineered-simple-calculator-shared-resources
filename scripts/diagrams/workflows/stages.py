"""Workflow files and stages of the pipeline page: one stage is one job of .github/workflows (or a part of a long job).

Each task names the YAML steps it covers; build.py checks them against the real workflow files. The composite
action .github/actions/front-checks is one YAML step ("Front checks"); its seven checks are shown as tasks.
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
FRONT = "Front checks"
CFN = "IAC_TOOL is cloudformation"
TF = "IAC_TOOL is terraform or unset"
DEPLOY_META = "ubuntu-latest, 60 min, environment: dev|prod, concurrency iac-<env> (set by the caller, never cancels a running one)"
CERT_META = (
    "ubuntu-latest, 60 min, environment: dev|prod, concurrency iac-<env> (set by the caller)"
)
DEV_META = (
    "ubuntu-latest, environment: dev, concurrency iac-dev (shared with every workflow of dev)"
)
SCAN = "Scan with the custom rules"


def front(email: bool, branch: str) -> list[dict[str, Any]]:
    """The checks of the composite action .github/actions/front-checks, in their order."""
    conf = "AWS_REGION and the secrets ROLE_ARN and AWS_ACCOUNT_ID must be set"
    if email:
        conf += ", and SUPPORT_EMAIL (alarm notifications)"
    conf += "; aws/cloudformation/parameters/<env>-<AWS_REGION>.json must exist. Nothing is called in AWS yet."
    return [
        task("Check branch matches env", branch, FRONT),
        task(
            "Resolve the IaC tool",
            "Reads the GitHub environment variable IAC_TOOL: cloudformation runs the CloudFormation steps, terraform or unset the Terraform steps; any other value stops the job.",
            FRONT,
        ),
        task("Check configuration", conf, FRONT),
        task(
            "Check hosts are subdomains",
            "Sets up Python 3.14, then aws/scripts/edge_inputs.py checks that api (and ws, ai when switched on in the parameters file) are lowercase subdomains of the web domain.",
            FRONT,
        ),
        task(
            "Log in to AWS (OIDC)",
            "Assumes the role in the ROLE_ARN secret through GitHub OIDC, 3600-second session, region AWS_REGION.",
            FRONT,
        ),
        task(
            "Verify target account",
            "aws sts get-caller-identity must return the account in the AWS_ACCOUNT_ID secret (masked in the log); otherwise the job stops before any write.",
            FRONT,
        ),
    ]


BRANCH = "dev may only run from refs/heads/develop and prod only from refs/heads/main; any other branch stops the job before a role is assumed."
HELPERS = "Writes small bash functions with bounded loops (stack status, wait for a change set or a delete); no step uses aws cloudformation wait."
MODE = "No stack: CREATE. Complete stack: UPDATE. ROLLBACK_COMPLETE: dev deletes and recreates it, prod stops (owner action). Any other status stops red."
PUBLISH_ALIAS = "aws/scripts/contract_publisher.py publish --kind alias: writes only the changed alias records under /oecalc/<env>/dns-contract/ (manifest last) and deletes stale alias ids. Runs even when nothing else changed. An empty registry that would remove published aliases fails unless ALLOW_EMPTY_ALIASES is 'true'."
UPLOAD = "Uploads dns-contract.json as the artifact dns-contract-<env> (30 days), unless the run was cancelled; nothing to upload when the publish did not run."
REGISTRY = "Reads /oecalc/<env>/api-backends recursively, then contract_publisher.py build checks names, zone ids, weights (API_WEIGHT_*, 0-255, not all 0) and hosts. A read error or a bad value stops the run; nothing is written."
GATE = "aws/scripts/cert_gate.py check: every needed SSM pointer /oecalc/<env>/<host>-certificate-arn must exist and its certificate must be ISSUED, otherwise the run stops with 'run Certificates <ENV> and the DNS repository first'."
CS_GUARD = "aws/scripts/changeset_guard.py refuses any Remove or any replacement True or Conditional; the message starts 'The change set cannot be approved: ' and names certificates and pointers. Only logical ids and types go to the job summary."
TAGS = "Stack tags: team-owner, project-name, app-name and repo-name read from mandatory_tags of root.hcl (a missing one stops the step), env-type from the environment."
LEFTOVER = "dev only: ACM certificates tagged with this repository and env-type dev that no stack removed are deleted when nothing uses them; a certificate still in use fails the job."
CONTRACT_DEL = "Deletes the parameters under /oecalc/dev/dns-contract that carry the tag repo-name of this repository; any other parameter is kept with a warning."
POINTERS = "The pointers /oecalc/dev/{api,ws,ai}-certificate-arn must all be gone (ParameterNotFound); one left fails the job."
POST = "aws/scripts/post_destroy_check.py (read only, 4 retries 60 s apart): resources tagged repo-name and env-type=dev, plus untagged kinds by naming convention. Anything left fails the job."
BACKENDS = "Lists /oecalc/dev/api-backends in SSM. A published backend is a warning in mode plan and stops mode destroy (destroy the backends first)."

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
        "Initialises the certificates and api-hostname modules without a backend and validates them. No AWS call.",
        [
            task(
                "Check out, set up tools",
                "Gets the code and installs the pinned Terraform and Terragrunt. " + SETUP,
                ["Checkout Repository", "Setup IaC Tooling"],
            ),
            task(
                "Validate both modules",
                "terraform init -backend=false and terraform validate in aws/terraform/modules/certificates, then api-hostname.",
                "Validate Modules",
            ),
        ],
    ),
    "ci_tests": stage(
        "ci.yml",
        "plan-guard-tests",
        "Python unit tests",
        "ubuntu-latest, Python 3.14, no AWS access",
        "Runs the tests in aws/scripts/tests with pytest: plan guard, change-set guard, certificate gate, contract builder and publisher, edge inputs, CloudFormation and Terraform parity, template rules, and the local change set helper (skipped: that helper is git-ignored).",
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
}

new_stages = {
    "ci_cfn": stage(
        "ci.yml",
        "cloudformation",
        "CloudFormation lint",
        "ubuntu-latest, Python 3.14, no AWS access",
        "Lints the three templates, checks the template rules and the packaging, and refuses any Route 53, hosted zone, IAM or RAM reference in the templates, the Terraform code, the workflows, the actions and aws/scripts.",
        [
            task(
                "Check out, set up Python",
                "Gets the code and Python 3.14 with the pip cache.",
                ["Checkout Repository", "Setup Python"],
            ),
            task(
                "Install dependencies",
                "pip installs scripts/requirements-dev.txt and cfn-lint 1.50.0.",
                "Install Dependencies",
            ),
            task(
                "Lint the templates",
                "cfn-lint on template.yaml, nested/*.yaml and certificates.yaml; W3002 (local TemplateURL) is ignored because the deploy packages them.",
                "cfn-lint (root, nested and certificates templates)",
            ),
            task(
                "Check rules and packaging",
                "pytest aws/scripts/tests/test_templates.py: template rules, and every TemplateURL is a local file.",
                "Template rules and packaging check (every TemplateURL is a local file)",
            ),
            task(
                "Refuse Route 53, IAM, RAM",
                "First a negative test: four planted references (Terraform record, template record set, record change in a workflow and in a script) must each be caught. Then grep on aws/cloudformation, aws/terraform, .github/workflows, .github/actions (any Route 53, hosted zone, IAM or RAM reference) and aws/scripts (record changes, a Route 53 client, ROUTE53_ZONE_ID); tests, fixtures and ci.yml are left out. A hit fails the job.",
                "No Route 53 and no IAM or RAM resource",
            ),
        ],
    ),
    "ci_wf": stage(
        "ci.yml",
        "workflows",
        "Workflow lint",
        "ubuntu-latest, no AWS access",
        "Lints the workflow files with actionlint 1.7.7 and the versioned shell scripts with shellcheck.",
        [
            task("Check out code", "Gets the code.", "Checkout Repository"),
            task(
                "Run actionlint",
                "Downloads actionlint 1.7.7 with its install script and runs it on .github/workflows.",
                "actionlint",
            ),
            task(
                "Run shellcheck",
                "shellcheck on every versioned *.sh file (git ls-files); none today, so it only says so.",
                "shellcheck (versioned shell scripts)",
            ),
        ],
    ),
    "d_guard": stage(
        "deploy.yml",
        "deploy",
        "Guards and login",
        DEPLOY_META,
        "Part 1 of the single deploy job. The calling job starts it only on a manual run, or on a push when DEPLOY_ON_PUSH is 'true'. The composite action front-checks checks branch, tool, configuration and hosts, then logs in and checks the account.",
        [
            task(
                "Check out code",
                "Gets the code of the branch that started the run.",
                "Checkout Repository",
            )
        ]
        + front(True, BRANCH),
    ),
    "d_cfn_chk": stage(
        "deploy.yml",
        "deploy",
        "CloudFormation: checks",
        DEPLOY_META,
        "Part 2 (IAC_TOOL cloudformation): everything is checked before the first write: certificates, registry and contract, packaging and the stack status.",
        [
            task(
                "Read the parameters",
                "parameters/<env>-<region>.json: EnvironmentType must match; hosts and switches come from WsHostEnabled and AiHostEnabled; stack stk-useast2-oecalc-api-hostname-<env>. "
                + HELPERS,
                ["Read the versioned parameters", "Shell helpers"],
                CFN,
            ),
            task(
                "Check the certificates",
                GATE + " The ARNs become masked step outputs.",
                "Check the certificates (fail fast)",
                CFN,
            ),
            task(
                "Check registry, build contract",
                REGISTRY,
                "Check the registry and build the contract",
                CFN,
            ),
            task(
                "Package nested templates",
                "The bucket name is read from SSM (a missing parameter stops the run); then s3api head-bucket with --expected-bucket-owner: a bucket that is missing or owned by another account stops the run, nothing packaged. Then aws cloudformation package uploads nested/alerts.yaml and nested/monitoring.yaml to the add-on SAM artifacts bucket (name read from SSM /addons/org/sam-artifacts/bucket-name and masked), prefix of this repository and <env>.",
                "Package the nested templates",
                CFN,
            ),
            task("Choose the mode", MODE, "Choose the mode from the stack status", CFN),
            task(
                "Delete rolled-back stack",
                "dev only: the stack of a rolled-back first creation holds nothing; it is deleted (bounded wait) and created again.",
                "Delete the empty rolled-back stack (dev)",
                "mode is recreate",
            ),
        ],
    ),
    "d_cfn_run": stage(
        "deploy.yml",
        "deploy",
        "CloudFormation: change set",
        DEPLOY_META,
        "Part 3 (IAC_TOOL cloudformation): one change set with the nested stacks, the guard over root and nested change sets, the execution, and the alias records published last.",
        [
            task(
                "Create the change set",
                "Parameters file plus SUPPORT_EMAIL and the three certificate ARNs (never in files); CAPABILITY_AUTO_EXPAND and --include-nested-stacks. "
                + TAGS
                + " A change set with no changes means nothing to execute.",
                "Create the change set (nested stacks included)",
                CFN,
            ),
            task(
                "Refuse removals, replacements",
                "Describes the root and every nested change set (at most 20). "
                + CS_GUARD
                + " A child stack that goes away, or one modified without a nested change set to review, is refused too.",
                "Refuse removals and replacements (change-set guard)",
                "the change set has changes",
            ),
            task(
                "Delete the refused change set",
                "Only after the guard refused: the change set is deleted, nothing was executed.",
                "Delete the refused change set",
                "the guard refused",
                always=True,
            ),
            task(
                "Execute and wait",
                "execute-change-set, then a bounded wait of 40 minutes; any status other than CREATE_COMPLETE or UPDATE_COMPLETE fails and lists the first failed events.",
                "Execute the change set",
                "the change set has changes",
            ),
            task("Publish the alias records", PUBLISH_ALIAS, "Publish the alias records", CFN),
            task(
                "Upload the DNS contract",
                UPLOAD,
                "Upload the DNS contract",
                "not cancelled",
                always=True,
            ),
        ],
    ),
    "d_tf_chk": stage(
        "deploy.yml",
        "deploy",
        "Terraform: checks",
        DEPLOY_META,
        "Part 2 (IAC_TOOL terraform or unset): the same fail-fast checks as CloudFormation, before any plan.",
        [
            task(
                "Read the configuration",
                "AWS_REGION must equal aws_region in <env>/env.hcl; web domain from env.hcl, context from root.hcl; ws switch from env.hcl (Terraform has no ai host).",
                "Read the Terraform configuration",
                TF,
            ),
            task(
                "Check the certificates", GATE, "Check the certificates (fail fast, Terraform)", TF
            ),
            task(
                "Check registry, build contract",
                REGISTRY,
                "Check the registry and build the contract (Terraform)",
                TF,
            ),
            task("Set up Terraform, Terragrunt", SETUP, "Setup IaC Tooling", TF),
        ],
    ),
    "d_tf_run": stage(
        "deploy.yml",
        "deploy",
        "Terraform: plan and apply",
        DEPLOY_META,
        "Part 3 (IAC_TOOL terraform or unset): Terragrunt plans the main unit once, the plan guard reads that saved plan, the same file is applied, and the alias records are published last.",
        [
            task(
                "Plan the main unit",
                "terragrunt plan -out=tfplan in <env>/us-east-2/edge/api-hostname (topic and alarms). The certificate ARNs come from its dependency on the certificates unit.",
                "Terragrunt Plan",
                TF,
            ),
            task(
                "Refuse deletes, replacements",
                "aws/scripts/plan_guard.py check on the plan JSON: any delete or replacement is refused, with no exception; certificates and pointers are named apart.",
                "Refuse destroys and replacements",
                TF,
            ),
            task(
                "Apply the saved plan",
                "terragrunt apply tfplan: exactly what the guard checked.",
                "Terragrunt Apply",
                TF,
            ),
            task(
                "Publish the alias records",
                PUBLISH_ALIAS,
                "Publish the alias records (Terraform)",
                TF,
            ),
            task(
                "Write the summary",
                "Host name of the API edge (terragrunt output) in the job summary.",
                "Summary of the API edge",
                TF,
            ),
            task(
                "Upload the DNS contract",
                UPLOAD,
                "Upload the DNS contract",
                "not cancelled",
                always=True,
            ),
        ],
    ),
    "c_guard": stage(
        "certificates.yml",
        "certificates",
        "Guards and login",
        CERT_META,
        "Part 1 of the single certificates job: the same front checks as the deploy (SUPPORT_EMAIL not needed), then login and account check.",
        [
            task(
                "Check out code",
                "Gets the code of the branch that started the run.",
                "Checkout Repository",
            )
        ]
        + front(False, BRANCH),
    ),
    "c_cfn1": stage(
        "certificates.yml",
        "certificates",
        "CloudFormation: change set",
        CERT_META,
        "Part 2 (IAC_TOOL cloudformation): a change set of the certificates stack, guarded and executed. The certificates then wait for their validation records.",
        [
            task(
                "Read the parameters",
                "parameters/certificates-<env>-<region>.json: EnvironmentType must match; hosts from WsHostEnabled and AiHostEnabled; stack stk-useast2-oecalc-certificates-<env>. "
                + HELPERS,
                ["Read the versioned parameters", "Shell helpers"],
                CFN,
            ),
            task(
                "Choose the mode",
                "No stack: create. Complete or failed stack: update. ROLLBACK_COMPLETE: dev recreates, prod stops. A stack still in progress: resume (no new change set). Delete states stop.",
                "Choose the mode from the stack status",
                CFN,
            ),
            task(
                "Delete rolled-back stack",
                "dev only: the empty stack of a rolled-back first creation is deleted, then created again.",
                "Delete the empty rolled-back stack (dev)",
                "mode is recreate",
            ),
            task(
                "Create the change set",
                "certificates.yaml with the parameters file. "
                + TAGS
                + " CREATE uses --on-stack-failure DO_NOTHING, so a failed creation keeps its resources and the next run retries.",
                "Create the change set",
                "mode is create, update or recreate",
            ),
            task(
                "Refuse removals, replacements",
                "changeset_guard.py --mode certificates on the change set. " + CS_GUARD,
                "Refuse removals and replacements (change-set guard)",
                "the change set has changes",
            ),
            task(
                "Delete the refused change set",
                "Only after the guard refused: the change set is deleted.",
                "Delete the refused change set",
                "the guard refused",
                always=True,
            ),
            task(
                "Execute the change set",
                "execute-change-set without waiting; an UPDATE uses --disable-rollback so a pending certificate is not lost.",
                "Execute the change set",
                "the change set has changes",
            ),
        ],
    ),
    "c_cfn2": stage(
        "certificates.yml",
        "certificates",
        "CloudFormation: validation",
        CERT_META,
        "Part 3 (IAC_TOOL cloudformation): the validation records go to the DNS contract, then the job waits until the DNS repository has applied them and ACM issued the certificates.",
        [
            task(
                "Locate the certificates",
                "cert_gate.py locate (up to 10 tries, 15 s apart): stack resource first, ACM lookup by domain and Name tag as fallback; writes the validation records for the publisher.",
                "Locate the certificates",
                CFN,
            ),
            task(
                "Publish validation records",
                "contract_publisher.py publish --kind validation: records/validation-<host> and manifests/validation under /oecalc/<env>/dns-contract; only changed parameters are written.",
                "Publish the validation records",
                CFN,
            ),
            task(
                "Wait for the certificates",
                "cert_gate.py wait polls the stack for CERT_WAIT_MINUTES (default 45, 1-50), then checks the pointers. Green says 'run Deploy <ENV> now'; on timeout it names the pending host and the record to create.",
                "Wait for the certificates",
                CFN,
            ),
            task(
                "Upload the validation contract",
                "Uploads dns-contract.json as certificates-contract-<env> (30 days), unless the run was cancelled.",
                "Upload the validation contract",
                "not cancelled",
                always=True,
            ),
        ],
    ),
    "c_tf1": stage(
        "certificates.yml",
        "certificates",
        "Terraform: certificates",
        CERT_META,
        "Part 2 (IAC_TOOL terraform or unset): a first apply limited to the certificates, so their validation data exists, then the validation records go to the DNS contract.",
        [
            task(
                "Read the configuration",
                "AWS_REGION must equal aws_region in env.hcl; CERT_WAIT_MINUTES must be 1 to 50 when set; web domain and ws switch from env.hcl.",
                "Read the Terraform configuration",
                TF,
            ),
            task("Set up Terraform, Terragrunt", SETUP, "Setup IaC Tooling", TF),
            task(
                "Plan the certificates only",
                "terragrunt plan with -target on aws_acm_certificate.api (and .ws) in <env>/us-east-2/edge/certificates.",
                "Plan the certificates only (Terraform)",
                TF,
            ),
            task(
                "Refuse deletes, replacements",
                "plan_guard.py check on that plan: any delete or replacement is refused.",
                "Refuse destroys and replacements (certificates only)",
                TF,
            ),
            task(
                "Apply the certificates",
                "terragrunt apply of that saved plan.",
                "Apply the certificates only (Terraform)",
                TF,
            ),
            task(
                "Locate the certificates",
                "The ARNs come from the state of the unit (masked); cert_gate.py locate (up to 10 tries) writes the validation records.",
                "Locate the certificates (Terraform)",
                TF,
            ),
            task(
                "Publish validation records",
                "contract_publisher.py publish --kind validation (api and ws only).",
                "Publish the validation records (Terraform)",
                TF,
            ),
        ],
    ),
    "c_tf2": stage(
        "certificates.yml",
        "certificates",
        "Terraform: wait, pointers",
        CERT_META,
        "Part 3 (IAC_TOOL terraform or unset): the full plan of the unit, whose apply waits for issuance and then creates the SSM pointers.",
        [
            task(
                "Plan the full unit",
                "terragrunt plan -out=tfplan of the certificates unit.",
                "Plan the full unit (Terraform)",
                TF,
            ),
            task(
                "Refuse deletes, replacements",
                "plan_guard.py check on the full plan.",
                "Refuse destroys and replacements (full unit)",
                TF,
            ),
            task(
                "Apply and wait",
                "terragrunt apply tfplan under a timeout of CERT_WAIT_MINUTES (default 45), capped at 40 minutes so the apply ends inside the job and the role session; the validation resources (create timeout 40 min) wait for ISSUED, then the pointers are created. A timeout says: apply the DNS repository, then run again.",
                "Apply and wait for the certificates (Terraform)",
                TF,
            ),
            task(
                "Check the pointers",
                "cert_gate.py check: every pointer exists and its certificate is ISSUED; the summary says 'run Deploy <ENV> now'.",
                "Check the pointers (Terraform)",
                TF,
            ),
            task(
                "Upload the validation contract",
                "Uploads dns-contract.json as certificates-contract-<env> (30 days), unless the run was cancelled.",
                "Upload the validation contract",
                "not cancelled",
                always=True,
            ),
        ],
    ),
    "x_guard": stage(
        "destroy-dev.yml",
        "destroy",
        "Guards and login",
        DEV_META + ", 120 min",
        "Part 1 of the destroy job: the request is checked, then the front checks for dev, login and account check.",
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
        ]
        + front(False, "Always environment dev: only refs/heads/develop passes."),
    ),
    "x_cfn": stage(
        "destroy-dev.yml",
        "destroy",
        "CloudFormation: teardown",
        DEV_META + ", 120 min",
        "Part 2 (IAC_TOOL cloudformation): main root stack first (its nested stacks go with it), then the certificates stack, the pointer check, the contract parameters and leftover certificates. Mode plan only lists.",
        [
            task(
                "Refuse if a backend is live",
                BACKENDS,
                "Refuse while a backend is still published (CloudFormation)",
                CFN,
            ),
            task(
                "Plan the destruction",
                "Read only: lists the resources of the root stack, of each nested stack and of the certificates stack (logical ids and types), and the contract parameters, in the job summary.",
                "Plan the destruction (CloudFormation)",
                CFN,
            ),
            task(
                "Delete the root stack",
                "delete-stack stk-useast2-oecalc-api-hostname-dev (topic, subscription and alarms go with the nested stacks); bounded wait of 60 minutes.",
                "Destroy (CloudFormation)",
                "mode is destroy",
            ),
            task(
                "Delete the certificates stack",
                "delete-stack stk-useast2-oecalc-certificates-dev: certificates and pointers are deleted with it; same bounded wait.",
                "Destroy (CloudFormation)",
                "mode is destroy",
            ),
            task(
                "Check the pointers are gone",
                POINTERS,
                "Destroy (CloudFormation)",
                "mode is destroy",
            ),
            task(
                "Delete own contract params",
                CONTRACT_DEL,
                "Destroy (CloudFormation)",
                "mode is destroy",
            ),
            task(
                "Delete leftover certificates",
                LEFTOVER,
                "Destroy (CloudFormation)",
                "mode is destroy",
            ),
            task(
                "Verify nothing left",
                POST,
                "Verify nothing is left behind (CloudFormation)",
                "mode is destroy",
            ),
        ],
    ),
    "x_tf": stage(
        "destroy-dev.yml",
        "destroy",
        "Terraform: teardown",
        DEV_META + ", 120 min",
        "Part 2 (IAC_TOOL terraform or unset): Terragrunt destroys the main unit, then the certificates unit; then the same pointer, contract and leftover certificate steps as CloudFormation.",
        [
            task(
                "Check region, set up tools",
                "AWS_REGION must equal aws_region in dev/env.hcl. " + SETUP,
                ["Validate Terraform configuration", "Setup IaC Tooling"],
                TF,
            ),
            task(
                "Refuse if a backend is live",
                BACKENDS,
                "Check that no backend is still published",
                TF,
            ),
            task(
                "Plan the destruction",
                "terragrunt run --all -- plan -destroy (lock timeout 300 s): main unit first, certificates unit after it.",
                "Plan the destruction",
                TF,
            ),
            task(
                "Write the summary",
                "Plan lines per unit and up to 150 resources that would be destroyed, in the job summary.",
                "Summary of what would be destroyed",
                TF,
            ),
            task(
                "Destroy",
                "terragrunt run --all -- destroy -auto-approve.",
                "Destroy",
                "mode is destroy",
            ),
            task(
                "Check the pointers are gone",
                POINTERS,
                "Check the pointers (Terraform)",
                "mode is destroy",
            ),
            task(
                "Delete own contract params",
                CONTRACT_DEL,
                "Delete the contract parameters of this repository (Terraform)",
                "mode is destroy",
            ),
            task(
                "Delete leftover certificates",
                LEFTOVER,
                "Delete leftover certificates (Terraform)",
                "mode is destroy",
            ),
            task("Verify nothing left", POST, "Verify nothing is left behind", "mode is destroy"),
        ],
    ),
    "f_guard": stage(
        "drift-check.yml",
        "drift",
        "Guards and login",
        DEV_META,
        "Part 1 of the drift job: always checks out develop, then the same front checks as the deployment for dev.",
        [
            task(
                "Check out develop",
                "Gets the develop branch, whatever branch started the run (scheduled runs use the default branch copy of this file).",
                "Checkout Repository",
            )
        ]
        + front(
            True, "The ref passed is always refs/heads/develop, so this check passes for every run."
        ),
    ),
    "f_cfn": stage(
        "drift-check.yml",
        "drift",
        "CloudFormation: drift",
        DEV_META,
        "Part 2 (IAC_TOOL cloudformation), read only: stack drift, the DNS contract against the current inputs, and the alarm dimensions against the pointers. Both comparisons run even when an earlier step failed.",
        [
            task(
                "Read the dev parameters",
                "parameters/certificates-dev-us-east-2.json: hosts, web domain, ws and ai switches.",
                "Read the dev parameters",
                CFN,
            ),
            task(
                "Detect stack drift",
                "detect-stack-drift on the certificates stack, the root stack and every nested stack (bounded polling); any stack not IN_SYNC fails the step.",
                "Detect stack drift",
                CFN,
            ),
            task(
                "Compare the DNS contract",
                "cert_gate.py locate, then contract_publisher.py diff: exit code 2 when the published contract differs from what the current inputs would publish.",
                "Compare the DNS contract",
                CFN + ", not cancelled",
                always=True,
            ),
            task(
                "Compare alarm dimensions",
                "The CertificateArn dimension of every 30 and 7 day alarm must be the certificate its pointer names (masked).",
                "Compare alarm dimensions with the certificate pointers",
                CFN + ", not cancelled",
                always=True,
            ),
        ],
    ),
    "f_tf": stage(
        "drift-check.yml",
        "drift",
        "Terraform: drift",
        DEV_META,
        "Part 2 (IAC_TOOL terraform or unset): plans of both units with -detailed-exitcode, never an apply, and the same contract comparison.",
        [
            task(
                "Read the configuration",
                "AWS_REGION must equal env.hcl; web domain and ws switch from env.hcl.",
                "Read the Terraform configuration",
                TF,
            ),
            task("Set up Terraform, Terragrunt", SETUP, "Setup IaC Tooling", TF),
            task(
                "Plan both units",
                "terragrunt plan -detailed-exitcode -lock=false for certificates, then api-hostname; 0 no changes, 2 changes, other error. The step itself always passes.",
                "Terragrunt plans (detailed exit code)",
                TF,
            ),
            task(
                "Write the summary",
                "Per unit: no drift, the changed addresses (run Certificates DEV or Deploy DEV after review), or the error lines.",
                "Summary of the drift",
                TF + ", not cancelled",
                always=True,
            ),
            task(
                "Compare the DNS contract",
                "ARNs from the outputs of the certificates unit, cert_gate.py locate, then contract_publisher.py diff (exit code 2 = difference).",
                "Compare the DNS contract (Terraform)",
                TF + ", not cancelled",
                always=True,
            ),
            task(
                "Fail on drift or error",
                "Exit code 2 or any error of either plan fails the job; 0 for both passes. Runs unless the run was cancelled.",
                "Fail when there is drift or an error",
                TF + ", not cancelled",
                always=True,
            ),
        ],
    ),
}

stages.update(new_stages)

files = {
    "ci.yml": {
        "role": "Quality gates: Terraform format and standards, module validation, CloudFormation lint and rules, workflow lint, the Python unit tests, and the docs job (lint and diagrams up to date). It never touches AWS. A newer pull request run of the same ref cancels the older one; a run called by a deploy has its own concurrency group and is never cancelled.",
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
    "certificates-dev.yml": {
        "role": "Entry point of the certificates of dev: calls the reusable certificates.yml with environment dev and passes the secrets ROLE_ARN and AWS_ACCOUNT_ID by name. No CI run. Concurrency group iac-dev, shared with every workflow of dev.",
        "triggers": ["manual only (no inputs; only develop passes the branch check)"],
    },
    "certificates-prod.yml": {
        "role": "Entry point of the certificates of prod: calls the reusable certificates.yml with environment prod and passes the secrets ROLE_ARN and AWS_ACCOUNT_ID by name. Concurrency group iac-prod. The prod GitHub environment should have required reviewers.",
        "triggers": ["manual only (no inputs; only main passes the branch check)"],
    },
    "certificates.yml": {
        "role": "The reusable certificates workflow of one environment (one job, shown in parts): requests or updates the ACM certificates with the tool in IAC_TOOL, publishes their validation records in the DNS contract and waits until they are issued and their SSM pointers exist.",
        "triggers": [
            "called by certificates-dev.yml and certificates-prod.yml (input environment; required secrets ROLE_ARN, AWS_ACCOUNT_ID)"
        ],
    },
    "deploy-dev.yml": {
        "role": "Entry point of dev: runs CI, then the reusable deployment with environment dev, passing the secrets ROLE_ARN, AWS_ACCOUNT_ID and SUPPORT_EMAIL by name. The deploy job runs on a manual run, or on a push only when DEPLOY_ON_PUSH is 'true' (false today, so a push runs CI only). Concurrency group iac-dev.",
        "triggers": [
            "push to develop that changes aws/terraform/environments/**, aws/terraform/modules/**, aws/cloudformation/**, aws/scripts/**, .github/workflows/** or .github/actions/**",
            "manual (no inputs)",
        ],
    },
    "deploy-prod.yml": {
        "role": "Entry point of prod: runs CI, then the reusable deployment with environment prod, passing the secrets ROLE_ARN, AWS_ACCOUNT_ID and SUPPORT_EMAIL by name. The deploy job runs on a manual run, or on a push only when DEPLOY_ON_PUSH is 'true' (false today, so a push runs CI only). Concurrency group iac-prod.",
        "triggers": [
            "push to main that changes aws/terraform/environments/**, aws/terraform/modules/**, aws/cloudformation/**, aws/scripts/**, .github/workflows/** or .github/actions/**",
            "manual (no inputs; only main passes the branch check)",
        ],
    },
    "deploy.yml": {
        "role": "The reusable deployment of one environment (one job, shown in parts): the main CloudFormation root stack with its nested stacks, or the Terraform main unit, as IAC_TOOL says, then the alias records of the DNS contract.",
        "triggers": [
            "called by deploy-dev.yml and deploy-prod.yml (input environment; required secrets ROLE_ARN, AWS_ACCOUNT_ID, SUPPORT_EMAIL)"
        ],
    },
    "destroy-dev.yml": {
        "role": "Manual teardown of dev with the tool in IAC_TOOL: plan by default, typed confirmation to destroy. prod has no destroy workflow. DNS records are not touched: the DNS repository owns them.",
        "triggers": ["manual (inputs mode = plan | destroy, confirm), from develop only"],
    },
    "drift-check.yml": {
        "role": "Daily read-only drift check of dev with the tool in IAC_TOOL: stack drift or Terraform plans, plus the DNS contract comparison; fails when something differs or cannot be computed.",
        "triggers": ["schedule 17 6 * * * (daily 06:17 UTC)", "manual (no inputs)"],
    },
}
