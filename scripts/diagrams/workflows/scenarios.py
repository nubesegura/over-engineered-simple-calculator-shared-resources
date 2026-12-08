"""Scenarios of the pipeline page: which stages run, in which order and how each one ends, per trigger.

Failure scenarios are deduced from the YAML and the scripts it calls, not observed in a run.
"""

from typing import Any

from stages import files, stages

sc: list[dict[str, Any]] = []
CI_JOBS = (
    ("iac", "ci_iac"),
    ("val", "ci_validate"),
    ("cfn", "ci_cfn"),
    ("wf", "ci_wf"),
    ("tst", "ci_tests"),
    ("docs", "ci_docs"),
)
CI_IDS = [i for i, _ in CI_JOBS]
NEVER = "Never starts: an earlier part of the same job failed."


def ci(
    via: str,
    fail: str | None = None,
    at: int | None = None,
    note: str | None = None,
    canceled: str | None = None,
) -> list[dict[str, Any]]:
    """The six parallel jobs of ci.yml; one may fail at task `at`, or all are cancelled."""
    out: list[dict[str, Any]] = []
    for lane, (i, s) in enumerate(CI_JOBS):
        d: dict[str, Any] = {"id": i, "stage": s, "lane": lane, "via": via}
        if i == fail:
            d.update(outcome="failed", failAt=at, note=note)
        elif canceled:
            d.update(outcome="canceled", note=canceled)
        out.append(d)
    return out


def chain(
    parts: list[tuple[str, str]],
    via: str,
    first_after: list[str] | None = None,
    fail: tuple[str, int, str] | None = None,
    notes: dict[str, str] | None = None,
    skips: dict[str, list[int]] | None = None,
    approval: str | None = None,
) -> list[dict[str, Any]]:
    """The parts of one long job, in lane 0; the part named in `fail` fails, the later ones never start."""
    out: list[dict[str, Any]] = []
    failed = False
    prev: list[str] | None = first_after
    for pid, stage in parts:
        d: dict[str, Any] = {"id": pid, "stage": stage, "lane": 0, "via": via}
        if prev:
            d["after"] = list(prev)
        if failed:
            d.update(outcome="skipped", note=NEVER)
        else:
            if skips and skips.get(pid):
                d["skip"] = skips[pid]
            if fail and fail[0] == pid:
                d.update(outcome="failed", failAt=fail[1], note=fail[2])
                failed = True
            elif notes and pid in notes:
                d["note"] = notes[pid]
        out.append(d)
        prev = [pid]
    if approval:
        out[0]["approval"] = approval
    return out


def add(
    id: str,
    group: str,
    title: str,
    desc: str,
    res: str,
    ttype: str,
    tt: str,
    ref: str,
    inputs: list[str],
    entry: str,
    st: list[dict[str, Any]],
) -> None:
    sc.append(
        dict(
            id=id,
            group=group,
            title=title,
            desc=desc,
            result=res,
            trigger=dict(type=ttype, title=tt, ref=ref, inputs=inputs, entry=entry),
            stages=st,
        )
    )


# ------------------------------------------------------------------------------------------------ CI
def c(id: str, title: str, desc: str, res: str, st: list[dict[str, Any]]) -> None:
    add(
        id,
        "Pull requests (CI)",
        title,
        desc,
        res,
        "pr",
        "Pull request",
        "to develop or main",
        [],
        "ci.yml",
        st,
    )


c(
    "ci-pr",
    "Pull request, all green",
    "A pull request to develop or main. ci.yml has no push trigger: a push to a feature branch starts nothing, and a push to develop or main starts CI only through the deploy workflows.",
    "All six gates green. Nothing is deployed.",
    ci("ci.yml"),
)
c(
    "ci-fmt",
    "Unformatted Terraform",
    "A .tf file of the module is not formatted.",
    "The CI run is red; the other five jobs still finish.",
    ci(
        "ci.yml",
        "iac",
        1,
        "terraform fmt -check finds an unformatted file; the later tasks of this job do not run.",
    ),
)
c(
    "ci-tags",
    "Mandatory tag missing",
    "root.hcl lost one of the five mandatory tags, or repo-name does not equal the repository name.",
    "Red; the error names the missing tag.",
    ci("ci.yml", "iac", 3, "The tag check stops the job."),
)
c(
    "ci-val",
    "Module does not validate",
    "A Terraform error in aws/terraform/modules/certificates or api-hostname (unknown variable, bad reference).",
    "Red; the other jobs still finish.",
    ci("ci.yml", "val", 1, "terraform validate fails."),
)
c(
    "ci-cfnlint",
    "A template does not lint",
    "cfn-lint finds an error in template.yaml, a nested template or certificates.yaml.",
    "Red; the other jobs still finish.",
    ci("ci.yml", "cfn", 2, "cfn-lint fails; the later checks of this job do not run."),
)
c(
    "ci-route53",
    "A Route 53 or IAM reference",
    "A template, the Terraform code, a workflow or an action gains a Route 53, hosted zone, IAM or RAM reference, or a script under aws/scripts changes records. Since spec 006 the DNS records belong to the DNS repository.",
    "Red; the matching lines are printed.",
    ci("ci.yml", "cfn", 4, "The grep finds a forbidden reference."),
)
c(
    "ci-route53-probe",
    "The Route 53 check misses a planted reference",
    "A change to the search patterns or paths makes the check blind: one of the four references planted by the negative test is not found.",
    "Red before the real scan; the message names the planted file the check did not catch.",
    ci("ci.yml", "cfn", 4, "The negative test fails."),
)
c(
    "ci-actionlint",
    "A workflow does not lint",
    "actionlint finds an error in a workflow file (expression, unknown input, shell problem).",
    "Red; shellcheck does not run in this job. The other jobs still finish.",
    ci("ci.yml", "wf", 1, "actionlint reports an error."),
)
c(
    "ci-test",
    "A unit test fails",
    "A rule of aws/scripts (plan guard, change-set guard, contract builder...) changed without its test.",
    "Red; the other jobs still finish.",
    ci("ci.yml", "tst", 3, "pytest reports a failure."),
)
c(
    "ci-pip",
    "Test tools cannot be installed",
    "pip cannot download the pinned tools of scripts/requirements-dev.txt (for example the package index is unreachable).",
    "Red; no unit test runs. The other jobs still finish (the docs and CloudFormation jobs fail the same way).",
    ci("ci.yml", "tst", 2, "pip install fails; the tests do not run."),
)
c(
    "ci-docs",
    "A diagram is stale",
    "A workflow, the template, a scene or the layers builder changed without rebuilding the committed diagram.",
    "Red; the error names the builder to run. The other jobs still finish.",
    ci("ci.yml", "docs", 3, "A builder --check finds the committed output stale."),
)
c(
    "ci-lint",
    "Python lint fails",
    "A file of scripts/ or aws/scripts breaks a ruff rule or is not formatted.",
    "Red; the diagrams are not checked in this run. The other jobs still finish.",
    ci(
        "ci.yml", "docs", 2, "ruff check or ruff format --check fails; the later task does not run."
    ),
)
c(
    "ci-cancel",
    "New push to the pull request",
    "A new commit is pushed to the pull request while its CI run is still running. The concurrency group of ci.yml is shared per ref only for direct pull request runs.",
    "The older run is cancelled; the new run checks the new commit.",
    ci("ci.yml", canceled="Cancelled: a newer run of the same pull request started."),
)

# ------------------------------------------------------------------------------------------------ Custom rules scan
SCAN_IN = ["SCAN_DIRECTORY = aws", "rules v1.2.1 (pinned commit)", "read token secret: set"]
ZERO = "aws/ has no S3 bucket today, so no resource matches the controls: PASSED 0, FAILED 0 (local run of the same scan, 2026-12-02)."
IF_S3 = "Hypothetical: no S3 bucket exists in aws/ today; this happens if one is added without the controls."


def rs(
    id: str,
    title: str,
    desc: str,
    res: str,
    ttype: str,
    ref: str,
    fail: tuple[int, str] | None = None,
    note: str | None = None,
    inputs: list[str] | None = None,
) -> None:
    i: dict[str, Any] = {"id": "scan", "stage": "r_scan", "lane": 0, "via": "custom-rules-scan.yml"}
    if fail:
        i.update(outcome="failed", failAt=fail[0], note=fail[1])
    elif note:
        i["note"] = note
    add(
        id,
        "Custom rules scan",
        title,
        desc,
        res,
        ttype,
        "Pull request" if ttype == "pr" else "Push",
        ref,
        inputs or SCAN_IN,
        "custom-rules-scan.yml",
        [i],
    )


rs(
    "rs-pr-dev",
    "Pull request to develop: dev",
    "A pull request to develop. ci.yml runs at the same time as its own workflow; neither waits for the other. The target branch develop selects the dev controls SC-AWS-S3-001 and SC-AWS-S3-003. A push to develop (the merge) runs the same dev scan again.",
    "Green with zero results. A red scan would block the merge only if the owner makes it a required status check.",
    "pr",
    "to develop",
    note="Environment dev. " + ZERO,
)
rs(
    "rs-pr-main",
    "Pull request to main: prod",
    "A pull request from develop to main. The target branch main selects the prod controls SC-AWS-S3-001 to SC-AWS-S3-004, so the prod-only controls are checked before the merge.",
    "Green with zero results.",
    "pr",
    "to main",
    note="Environment prod. " + ZERO,
)
rs(
    "rs-push-main",
    "Push to main: prod controls",
    "The merge to main (or any push to main, whatever path changed). It runs next to Deploy PROD, which does not wait for it: a red scan does not stop a deployment.",
    "Green with zero results.",
    "push",
    "main",
    note="Environment prod. " + ZERO,
)
rs(
    "rs-fail",
    "Control fails, no exception",
    IF_S3
    + " For example a bucket in a pull request to develop fails SC-AWS-S3-001 and exceptions.yaml of the rules repository has no valid entry for it (or the entry expired).",
    "Red; the summary lists the bucket under the blocking results. Fix the bucket, or request a reviewed exception in the rules repository and move RULES_COMMIT to the release that contains it.",
    "pr",
    "to develop",
    fail=(7, "FAILED 1 without a valid exception: the job fails after writing the summary."),
)
rs(
    "rs-skip",
    "Inline checkov:skip rejected",
    IF_S3 + " The failing bucket carries a checkov:skip comment for the custom control.",
    "Red: the skip counts as REJECTED-SKIP and blocks like a failure. Only a central exception can accept it.",
    "pr",
    "to develop",
    fail=(7, "REJECTED-SKIP 1: an inline skip does not pass the scan."),
)
rs(
    "rs-except",
    "Failure with a valid exception",
    IF_S3
    + " exceptions.yaml of the pinned rules release has an unexpired entry for this repository, branch, control and bucket.",
    "Green; the summary counts the result as EXCEPTED, with the reason and the expiry date. After the expiry date the same result blocks again.",
    "pr",
    "to develop",
    note="EXCEPTED 1, FAILED 0: nothing blocks.",
)
rs(
    "rs-token",
    "Read token missing or invalid",
    "The secret CHECKOV_RULES_READ_TOKEN is not set, has expired or cannot read the private rules repository.",
    "Red before any scan; nothing is checked. Renew the token and run the jobs again.",
    "pr",
    "to develop",
    fail=(1, "The checkout of the rules repository fails: no read access."),
    inputs=[
        "SCAN_DIRECTORY = aws",
        "rules v1.2.1 (pinned commit)",
        "read token secret: missing or invalid",
    ],
)
rs(
    "rs-parse",
    "A file cannot be parsed",
    "A file under aws/ that Checkov cannot parse, for example a broken .tf file.",
    "Red with an error, never a silent pass: an unreadable file could hide a failure. No summary table is written.",
    "pr",
    "to develop",
    fail=(5, "The scan stops with an error (fails closed)."),
)


# ------------------------------------------------------------------------------------------------ Deploy
LOCKCF = "IAC_TOOL = cloudformation"
LOCKTF = "IAC_TOOL = terraform (or unset)"
DOP_OFF = "DEPLOY_ON_PUSH = false (repository variable, today)"
DOP_ON = "DEPLOY_ON_PUSH = true"
CFN_PARTS = [("dg", "d_guard"), ("dcc", "d_cfn_chk"), ("dcr", "d_cfn_run")]
TF_PARTS = [("dg", "d_guard"), ("dtc", "d_tf_chk"), ("dtr", "d_tf_run")]
GUARD_OK = "Branch, tool, configuration, hosts and account checks pass."
CFN_OK_SKIP = {"dcc": [5], "dcr": [2]}


def dep(
    via: str,
    tool: str = "cfn",
    fail: tuple[str, int, str] | None = None,
    notes: dict[str, str] | None = None,
    skips: dict[str, list[int]] | None = None,
    approval: str | None = None,
    gate: str | None = None,
) -> list[dict[str, Any]]:
    """The parts of the deploy job of deploy.yml for one tool, after the six CI jobs."""
    parts = CFN_PARTS if tool == "cfn" else TF_PARTS
    if gate:
        first = {
            "push": (
                "skipped",
                "Skipped: on a push the deploy job runs only when the repository variable DEPLOY_ON_PUSH is 'true'.",
            ),
            "ci": ("skipped", "Skipped: deploy needs ci, and a CI job failed."),
            "rejected": ("rejected", "The reviewer rejects the deployment: the job never starts."),
        }[gate]
        out: list[dict[str, Any]] = []
        prev = CI_IDS
        for n, (pid, stage) in enumerate(parts):
            d: dict[str, Any] = {
                "id": pid,
                "stage": stage,
                "lane": 0,
                "after": list(prev),
                "via": via,
            }
            d.update(outcome=first[0], note=first[1]) if n == 0 else d.update(
                outcome="skipped", note="Never starts."
            )
            out.append(d)
            prev = [pid]
        if approval:
            out[0]["approval"] = approval
        return out
    n = {"dg": GUARD_OK, **(notes or {})}
    s = dict(CFN_OK_SKIP) if tool == "cfn" else {}
    s.update(skips or {})
    return chain(parts, via, CI_IDS, fail, n, s, approval)


def dv(
    id: str,
    title: str,
    desc: str,
    res: str,
    st: list[dict[str, Any]],
    manual: bool = True,
    inputs: list[str] | None = None,
    ref: str = "develop",
) -> None:
    add(
        id,
        "Deploy DEV",
        title,
        desc,
        res,
        "manual" if manual else "push",
        "Run workflow" if manual else "Push to develop",
        ref,
        inputs or [LOCKCF],
        "deploy-dev.yml",
        st,
    )


V = "deploy-dev.yml"
dv(
    "dev-cfn",
    "Manual run, CloudFormation (dev)",
    "Run workflow of Deploy DEV from develop. IAC_TOOL is cloudformation for dev (PARITY-REPORT.md). The certificates were issued earlier by Certificates DEV.",
    "The root stack and its nested stacks are created or updated, and the alias records of the DNS contract are published. The DNS repository then applies them.",
    ci(V)
    + dep(
        V,
        notes={
            "dcr": "The guard finds no removal or replacement; the stack completes; changed alias records are written."
        },
    ),
)
dv(
    "dev-push-ci",
    "Push to develop: CI only (today)",
    "A push to develop that changes aws/terraform, aws/cloudformation, aws/scripts or the workflows. DEPLOY_ON_PUSH is false, so the deploy job is skipped. Changes to docs only start nothing.",
    "Green after CI; nothing is deployed. Run the workflow by hand to deploy.",
    ci(V) + dep(V, gate="push"),
    manual=False,
    inputs=[DOP_OFF],
)
dv(
    "dev-push",
    "Push to develop, DEPLOY_ON_PUSH true",
    "A push to develop that matches the paths filter while the repository variable DEPLOY_ON_PUSH is 'true'.",
    "Same as the manual run: the stacks are updated and the alias records published.",
    ci(V) + dep(V),
    manual=False,
    inputs=[DOP_ON, LOCKCF],
)
dv(
    "dev-weight",
    "Manual run after a weight change",
    "The owner changed API_WEIGHT_<NAME> in the dev environment and runs Deploy DEV by hand (a weight is a variable, not a file). Weights are not stack parameters.",
    "The change set has no changes; only the changed alias records of the contract are rewritten, with 'contract changed, apply the DNS repository' in the summary.",
    ci(V)
    + dep(
        V,
        notes={
            "dcr": "Empty change set: guard and execution are skipped; the publish rewrites the weighted alias records."
        },
        skips={"dcr": [1, 2, 3]},
    ),
)
dv(
    "dev-retire",
    "Retire a destroyed backend",
    "A backend repository was destroyed, so its registry parameters under /oecalc/dev/api-backends are gone.",
    "Its alias-api-<name> record is deleted from the contract (a stale id of the alias kind); the DNS repository removes the DNS record when it applies the contract.",
    ci(V)
    + dep(
        V,
        notes={
            "dcr": "No stack change; the publish deletes the stale alias id and rewrites the alias manifest."
        },
        skips={"dcr": [1, 2, 3]},
    ),
)
dv(
    "dev-nocert",
    "Certificates not issued yet",
    "Deploy DEV runs before Certificates DEV finished, or the DNS repository has not applied the validation records: a pointer is missing or its certificate is not ISSUED.",
    "Red before any write; the message says to run Certificates DEV and the DNS repository first.",
    ci(V) + dep(V, fail=("dcc", 1, "cert_gate.py check stops the run.")),
)
dv(
    "dev-registry",
    "Registry unreadable or invalid",
    "The backend registry cannot be read, holds a malformed name or zone id, or every published backend has weight 0.",
    "Red; nothing written. Fix the registry or raise a weight, then run again.",
    ci(V) + dep(V, fail=("dcc", 2, "The registry check or the contract build stops the run.")),
)
dv(
    "dev-bucket",
    "Packaging bucket not owned",
    "The baseline packaging bucket does not exist in the account, or a bucket of that predictable name belongs to another account.",
    "Red before anything is uploaded; owner action: check the account baseline.",
    ci(V) + dep(V, fail=("dcc", 3, "head-bucket with the expected owner fails; nothing packaged.")),
)
dv(
    "dev-rollback",
    "First creation rolled back (dev)",
    "The previous first creation of the root stack failed and left it in ROLLBACK_COMPLETE.",
    "dev deletes the empty stack and creates it again in the same run.",
    ci(V)
    + dep(
        V,
        notes={"dcc": "Mode recreate: the empty stack is deleted first."},
        skips={"dcc": []},
    ),
)
dv(
    "dev-guard",
    "Change-set guard refuses",
    "The change set removes or replaces something (for example AiHostEnabled switched off removes the ai monitoring child stack), or modifies a child stack without a nested change set to review.",
    "Red with 'The change set cannot be approved: ...'; nothing executed. The refused change set is deleted; the change needs an owner action outside the workflow.",
    ci(V)
    + dep(
        V,
        fail=("dcr", 1, "changeset_guard.py refuses; the change set is deleted."),
        skips={"dcr": []},
    ),
)
dv(
    "dev-stackfail",
    "Stack update fails",
    "The change set passes the guard but the execution ends in a failed or rolled-back status, or takes more than 40 minutes.",
    "Red; the first failed events are listed. The alias records are not published in this run.",
    ci(V)
    + dep(V, fail=("dcr", 3, "The stack does not finish as CREATE_COMPLETE or UPDATE_COMPLETE.")),
)
dv(
    "dev-empty",
    "Empty registry, aliases published",
    "Every backend was destroyed (registry empty) while the alias manifest still lists ids, and ALLOW_EMPTY_ALIASES is not 'true'.",
    "Red at the publish; nothing written, so a lost registry cannot remove the alias records. Set ALLOW_EMPTY_ALIASES to 'true' to remove them on purpose.",
    ci(V)
    + dep(
        V,
        fail=("dcr", 4, "contract_publisher.py refuses the empty alias set."),
        skips={"dcr": [1, 2, 3]},
    ),
)
dv(
    "dev-tf",
    "Manual run, Terraform",
    "Run workflow of Deploy DEV while IAC_TOOL is terraform or unset (not the case for dev today). The certificates unit was applied earlier by Certificates DEV.",
    "The main unit is planned, guarded and applied; the alias records are published.",
    ci(V)
    + dep(
        V,
        "tf",
        notes={"dtr": "The plan has no delete or replacement; the same saved plan is applied."},
    ),
    inputs=[LOCKTF],
)
dv(
    "dev-tf-guard",
    "Plan guard refuses (Terraform)",
    "The plan of the main unit deletes or replaces something, for example a new SUPPORT_EMAIL replaces the subscription.",
    "Red; nothing applied. The change needs a reviewed manual run outside the workflow.",
    ci(V) + dep(V, "tf", fail=("dtr", 1, "plan_guard.py check refuses the plan.")),
    inputs=[LOCKTF],
)
dv(
    "dev-tool",
    "IAC_TOOL has another value",
    "IAC_TOOL of the dev environment is neither cloudformation, terraform nor empty (a typo).",
    "Red before AWS; the role is never assumed.",
    ci(V) + dep(V, fail=("dg", 2, "The tool check stops the job.")),
    inputs=["IAC_TOOL = anything else"],
)
dv(
    "dev-conf",
    "Missing configuration",
    "AWS_REGION, ROLE_ARN, AWS_ACCOUNT_ID or SUPPORT_EMAIL is missing in the dev environment, or there is no parameters file for that region.",
    "Red before AWS; the missing names are printed.",
    ci(V) + dep(V, fail=("dg", 3, "The configuration check lists what is missing.")),
)
dv(
    "dev-acct",
    "Wrong AWS account",
    "The ROLE_ARN secret points to a role in another account.",
    "Red; nothing written.",
    ci(V) + dep(V, fail=("dg", 6, "The caller account differs from AWS_ACCOUNT_ID.")),
)
dv(
    "dev-branch",
    "Manual run from another branch",
    "Run workflow is started from a feature branch. CI runs, then the branch check refuses dev.",
    "Red; the role is never assumed.",
    ci(V) + dep(V, fail=("dg", 1, "Only develop may deploy dev.")),
    ref="feature branch",
)
dv(
    "dev-ci",
    "CI fails on the pushed commit",
    "A push to develop whose commit breaks a CI gate.",
    "Red; the deployment never starts.",
    ci(V, "iac", 1, "terraform fmt -check fails.") + dep(V, gate="ci"),
    manual=False,
    inputs=[DOP_ON, LOCKCF],
)

# ------------------------------------------------------------------------------------------------ Deploy PROD
APPROVAL = "Required reviewers of the prod environment, if they are configured (the comment of deploy-prod.yml says it should have them)"
PROD_TOOL = "IAC_TOOL of prod: not in the repository"


def pv(
    id: str,
    title: str,
    desc: str,
    res: str,
    st: list[dict[str, Any]],
    manual: bool = True,
    ref: str = "main",
    inputs: list[str] | None = None,
) -> None:
    add(
        id,
        "Deploy PROD",
        title,
        desc,
        res,
        "manual" if manual else "push",
        "Run workflow" if manual else "Push to main",
        ref,
        inputs or [LOCKTF],
        "deploy-prod.yml",
        st,
    )


P = "deploy-prod.yml"
pv(
    "prod-push-ci",
    "Push to main: CI only (today)",
    "A merge to main that matches the paths filter. DEPLOY_ON_PUSH is false, so the deploy job is skipped.",
    "Green after CI; prod is not touched. Run Deploy PROD by hand from main to deploy.",
    ci(P) + dep(P, "tf", gate="push"),
    manual=False,
    inputs=[DOP_OFF],
)
pv(
    "prod-tf",
    "Manual run from main, Terraform",
    "Run workflow of Deploy PROD from main with IAC_TOOL unset or terraform. Which tool prod will use is not written in the repository; unset means terraform.",
    "The main unit of prod is planned, guarded and applied; the alias records are published.",
    ci(P)
    + dep(
        P, "tf", approval=APPROVAL, notes={"dtr": "The same saved plan is applied after the guard."}
    ),
    inputs=[LOCKTF, PROD_TOOL],
)
pv(
    "prod-cfn",
    "Manual run from main, CloudFormation",
    "Run workflow of Deploy PROD from main with IAC_TOOL cloudformation. prod has no ws and no ai host, so only the api monitoring child stack exists.",
    "The root stack of prod is created or updated and the alias records are published.",
    ci(P) + dep(P, approval=APPROVAL),
    inputs=[LOCKCF, PROD_TOOL],
)
pv(
    "prod-rollback",
    "First creation rolled back (prod)",
    "The first creation of the prod root stack was rolled back (ROLLBACK_COMPLETE).",
    "Red: prod never deletes a stack by itself. Owner action: check it holds no resources, delete it, run again.",
    ci(P) + dep(P, approval=APPROVAL, fail=("dcc", 4, "ROLLBACK_COMPLETE stops prod.")),
    inputs=[LOCKCF, PROD_TOOL],
)
pv(
    "prod-reject",
    "Approval rejected",
    "A reviewer of the prod environment rejects the deployment.",
    "Nothing runs in AWS; the run ends as rejected.",
    ci(P) + dep(P, "tf", approval=APPROVAL, gate="rejected"),
)
pv(
    "prod-guard",
    "prod plan refused by the guard",
    "The prod plan of the main unit deletes or replaces a resource.",
    "Red; nothing applied in prod.",
    ci(P)
    + dep(P, "tf", approval=APPROVAL, fail=("dtr", 1, "plan_guard.py check refuses the plan.")),
)
pv(
    "prod-branch",
    "Manual run not from main",
    "Run workflow of Deploy PROD from develop or a feature branch.",
    "Red at the branch check; the prod role is never assumed.",
    ci(P) + dep(P, "tf", approval=APPROVAL, fail=("dg", 1, "Only main may deploy prod.")),
    ref="develop",
)

# ------------------------------------------------------------------------------------------------ Certificates
CERT_CFN = [("cg", "c_guard"), ("cc1", "c_cfn1"), ("cc2", "c_cfn2")]
CERT_TF = [("cg", "c_guard"), ("ct1", "c_tf1"), ("ct2", "c_tf2")]
CERT_OK = "Branch, tool, configuration, hosts and account checks pass."


def ce(
    id: str,
    title: str,
    desc: str,
    res: str,
    tool: str = "cfn",
    env: str = "dev",
    fail: tuple[str, int, str] | None = None,
    notes: dict[str, str] | None = None,
    skips: dict[str, list[int]] | None = None,
    inputs: list[str] | None = None,
    ref: str | None = None,
) -> None:
    entry = f"certificates-{env}.yml"
    s = {"cc1": [2, 5]} if tool == "cfn" else {}
    s.update(skips or {})
    st = chain(
        CERT_CFN if tool == "cfn" else CERT_TF,
        entry,
        None,
        fail,
        {"cg": CERT_OK, **(notes or {})},
        s,
        APPROVAL.replace("deploy-prod.yml", "certificates-prod.yml") if env == "prod" else None,
    )
    add(
        id,
        f"Certificates {env.upper()}",
        title,
        desc,
        res,
        "manual",
        "Run workflow",
        ref or ("develop" if env == "dev" else "main"),
        inputs or [LOCKCF if tool == "cfn" else LOCKTF],
        entry,
        st,
    )


ce(
    "cert-cfn",
    "Certificates issued (CloudFormation)",
    "Run Certificates DEV by hand. The change set creates the certificates; the validation records are published; the owner applies the DNS repository while the job waits.",
    "Green: certificates ISSUED, the stack complete, the pointers /oecalc/dev/{api,ws,ai}-certificate-arn exist. The summary says 'run Deploy DEV now'.",
    notes={"cc2": "The DNS repository applied the validation records in time; the pointers exist."},
)
ce(
    "cert-timeout",
    "Still pending after the wait",
    "The DNS repository was not applied within CERT_WAIT_MINUTES (default 45). The validation records are in the job summary and in the contract.",
    "Red, naming the pending host and its record. Apply the DNS repository, then run Certificates DEV again: the stack keeps working meanwhile.",
    fail=("cc2", 2, "cert_gate.py wait times out."),
)
ce(
    "cert-resume",
    "Previous run still in progress",
    "Certificates DEV runs again while the stack of an earlier run is still in progress (waiting for validation).",
    "No new change set: the job publishes the records again and waits for the same stack.",
    notes={"cc1": "Mode resume: no change set is created or executed."},
    skips={"cc1": [2, 3, 4, 5, 6]},
)
ce(
    "cert-guard",
    "Certificate replacement refused",
    "A template change would replace a certificate (for example a new key algorithm) or remove one (a host switched off).",
    "Red; nothing executed and the change set is deleted.",
    fail=("cc1", 4, "changeset_guard.py --mode certificates refuses."),
    skips={"cc1": [2]},
)
ce(
    "cert-prod",
    "prod first run, approved",
    "Run Certificates PROD from main. prod has only the api certificate (ws and ai switched off).",
    "Green once the DNS repository has applied the validation record of api.",
    env="prod",
    inputs=[LOCKCF, PROD_TOOL],
)
ce(
    "cert-prod-rollback",
    "prod stack rolled back",
    "The first creation of the prod certificates stack was rolled back (ROLLBACK_COMPLETE).",
    "Red; owner action: check the stack holds nothing, delete it, run again.",
    env="prod",
    fail=("cc1", 1, "ROLLBACK_COMPLETE stops prod."),
    inputs=[LOCKCF, PROD_TOOL],
)
ce(
    "cert-tf",
    "Certificates issued (Terraform)",
    "Run Certificates DEV while IAC_TOOL is terraform or unset (not the case for dev today). Two applies in one job: the certificates first, then the full unit.",
    "Green: api and ws certificates ISSUED and their pointers created. Terraform has no ai host (deviation D1).",
    tool="tf",
)
ce(
    "cert-tf-timeout",
    "Terraform apply waits too long",
    "The validation records are not applied by the DNS repository before CERT_WAIT_MINUTES (at most 40 minutes in this step).",
    "Red with the same advice: apply the DNS repository, then run again.",
    tool="tf",
    fail=("ct2", 2, "The apply is interrupted after CERT_WAIT_MINUTES."),
)
ce(
    "cert-branch",
    "Run from another branch",
    "Run Certificates DEV from a feature branch.",
    "Red at the branch check; the role is never assumed.",
    fail=("cg", 1, "Only develop may run dev."),
    ref="feature branch",
)

# ------------------------------------------------------------------------------------------------ Destroy DEV


def ds(
    id: str,
    title: str,
    desc: str,
    res: str,
    mode: str,
    confirm: str,
    tool: str = "cfn",
    fail: tuple[str, int, str] | None = None,
    note: str | None = None,
) -> None:
    run = ("xc", "x_cfn") if tool == "cfn" else ("xt", "x_tf")
    skip = (
        {run[0]: list(range(2, 8)) if tool == "cfn" else list(range(4, 9))}
        if mode == "plan"
        else {}
    )
    notes = {"xg": "Request, branch, tool, configuration and account checks pass."}
    if note:
        notes[run[0]] = note
    st = chain([("xg", "x_guard"), run], "destroy-dev.yml", None, fail, notes, skip)
    add(
        id,
        "Destroy DEV",
        title,
        desc,
        res,
        "manual",
        "Run workflow",
        "develop",
        [f"mode = {mode}", f"confirm = {confirm}", LOCKCF if tool == "cfn" else LOCKTF],
        "destroy-dev.yml",
        st,
    )


ds(
    "x-cfn-plan",
    "Mode plan, CloudFormation",
    "The first, safe run: lists what would be deleted (root stack with its nested stacks, certificates stack, contract parameters).",
    "Green; nothing destroyed. The summary lists the resources by logical id and type.",
    "plan",
    "(empty)",
    note="Every delete step and the final check are skipped in mode plan.",
)
ds(
    "x-cfn-destroy",
    "Mode destroy, CloudFormation",
    "No backend publishes its target any more and the repository name is typed in confirm.",
    "Both stacks are deleted, the pointers are gone, the contract parameters of this repository are deleted, and the read-only check finds nothing left. DNS records stay with the DNS repository.",
    "destroy",
    "repository name",
)
ds(
    "x-cfn-backend",
    "A backend is still published",
    "Mode destroy while a backend (ecs, sls...) still publishes under /oecalc/dev/api-backends.",
    "Red; nothing destroyed. Destroy the backends first.",
    "destroy",
    "repository name",
    fail=("xc", 0, "Destroy the backends first, then run again."),
)
ds(
    "x-cfn-inuse",
    "Leftover certificate in use",
    "After both stacks are gone, a certificate of this repository that no stack removed is still attached to a custom domain.",
    "Red; that certificate is kept and named. The read-only check does not run.",
    "destroy",
    "repository name",
    fail=("xc", 6, "A leftover certificate is in use."),
)
ds(
    "x-confirm",
    "Wrong confirmation text",
    "Mode destroy with a confirm that is not the repository name.",
    "Red before AWS.",
    "destroy",
    "anything else",
    fail=("xg", 1, "The request check refuses the confirmation."),
)
ds(
    "x-tf-plan",
    "Mode plan, Terraform",
    "IAC_TOOL is terraform or unset: Terragrunt plans the destruction of both units.",
    "Green; nothing destroyed. The summary lists the plan lines per unit.",
    "plan",
    "(empty)",
    tool="tf",
    note="Destroy and the later steps are skipped in mode plan.",
)
ds(
    "x-tf-destroy",
    "Mode destroy, Terraform",
    "IAC_TOOL is terraform or unset, nothing published, confirmation typed.",
    "Main unit, then certificates unit destroyed; pointers gone, own contract parameters deleted, nothing left.",
    "destroy",
    "repository name",
    tool="tf",
)
ds(
    "x-left",
    "Something is left behind",
    "The destroy finished but the read-only check still finds a resource of this repository (deletes can lag; it retries 4 times).",
    "Red; the summary lists what is left.",
    "destroy",
    "repository name",
    tool="tf",
    fail=("xt", 8, "post_destroy_check.py exits 1."),
)

# ------------------------------------------------------------------------------------------------ Drift check


def dr(
    id: str,
    title: str,
    desc: str,
    res: str,
    tool: str = "cfn",
    ttype: str = "schedule",
    fail: tuple[str, int, str] | None = None,
    note: str | None = None,
) -> None:
    run = ("fc", "f_cfn") if tool == "cfn" else ("ft", "f_tf")
    notes = {"fg": "Front checks pass; the code planned is always develop."}
    if note:
        notes[run[0]] = note
    st = chain([("fg", "f_guard"), run], "drift-check.yml", None, fail, notes)
    add(
        id,
        "Drift check DEV",
        title,
        desc,
        res,
        ttype,
        "Daily 06:17 UTC" if ttype == "schedule" else "Run workflow",
        "develop (always checked out)",
        [LOCKCF if tool == "cfn" else LOCKTF],
        "drift-check.yml",
        st,
    )


dr(
    "f-cfn-none",
    "No drift (CloudFormation, dev)",
    "The daily run while dev is owned by CloudFormation. Every stack is IN_SYNC, the contract matches and every alarm watches its pointer's certificate.",
    "Green.",
    note="Nothing differs.",
)
dr(
    "f-cfn-stack",
    "Stack drift found",
    "A resource of the certificates, root or a nested stack was changed outside CloudFormation.",
    "Red; the summary shows the drift status of each stack. The contract and alarm comparisons still run and report too.",
    fail=("fc", 1, "A stack is not IN_SYNC."),
)
dr(
    "f-cfn-contract",
    "Published contract differs",
    "The contract in SSM is not what the current inputs would publish (a weight, a backend target or a certificate changed since the last run).",
    "Red; the summary lists the differences and says to run Certificates DEV or Deploy DEV.",
    fail=("fc", 2, "contract_publisher.py diff exits 2; the alarm comparison still runs."),
)
dr(
    "f-cfn-alarm",
    "Alarm watches another certificate",
    "An expiry alarm's CertificateArn dimension is not the certificate its pointer names (for example new certificates, Deploy DEV not run yet).",
    "Red; the summary names the alarm.",
    fail=("fc", 3, "Alarm dimension and pointer differ."),
)
dr(
    "f-tf-none",
    "No drift (Terraform)",
    "IAC_TOOL is terraform or unset and both plans are empty.",
    "Green.",
    tool="tf",
    note="Exit code 0 for both units; the contract matches.",
)
dr(
    "f-tf-drift",
    "Plan not empty (Terraform)",
    "Something changed outside Terraform, or a certificates unit still waits for the DNS repository (its pointers show as changes).",
    "Red; the summary lists the changed addresses per unit.",
    tool="tf",
    fail=("ft", 5, "Exit code 2 for a unit: the last step fails the job."),
)
dr(
    "f-tf-contract",
    "Contract differs (Terraform)",
    "Both plans are empty but the published contract differs from the current inputs.",
    "Red; the summary lists the differences.",
    tool="tf",
    fail=("ft", 4, "contract_publisher.py diff exits 2; the final check still runs."),
)
dr(
    "f-manual",
    "Manual run, no drift",
    "Run workflow by hand from any branch: it still checks develop.",
    "Green.",
    ttype="manual",
    note="Nothing differs.",
)

DATA: dict[str, Any] = {
    "title": "Shared resources: GitHub Actions pipelines",
    "subtitle": "Ten workflows: CI, the custom rules scan, Certificates DEV and PROD with the reusable certificates workflow, Deploy DEV and PROD with the reusable deployment, Destroy DEV and the daily drift check. Each deployment workflow runs CloudFormation or Terraform as the GitHub variable IAC_TOOL says (dev: CloudFormation).",
    "asOf": "2026-12-08",
    "source": ".github/workflows/*.yml, .github/actions/front-checks and setup-iac, aws/scripts (cert_gate, contract_publisher, changeset_guard, edge_inputs, plan_guard, post_destroy_check) (working tree of the spec 006 branch, not run); behaviour of the scan tool from the documentation and code of nubesegura-checkov-custom-rules at v1.2.1",
    "files": files,
    "stages": stages,
    "scenarios": sc,
}
