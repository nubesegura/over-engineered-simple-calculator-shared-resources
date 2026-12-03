"""Scenarios of the pipeline page: which stages run, in which order and how each one ends, per trigger.

Failure scenarios are deduced from the YAML and the scripts it calls, not observed in a run.
"""

from typing import Any

from stages import files, stages

sc: list[dict[str, Any]] = []
CI_IDS = ["iac", "val", "tst", "docs"]


def ci(
    via: str,
    fail: str | None = None,
    at: int | None = None,
    note: str | None = None,
    canceled: str | None = None,
) -> list[dict[str, Any]]:
    """The four parallel jobs of ci.yml; one may fail at task `at`, or all are cancelled."""
    out: list[dict[str, Any]] = []
    jobs = (("iac", "ci_iac", 0), ("val", "ci_validate", 1), ("tst", "ci_tests", 2))
    for i, s, lane in (*jobs, ("docs", "ci_docs", 3)):
        d: dict[str, Any] = {"id": i, "stage": s, "lane": lane, "via": via}
        if i == fail:
            d.update(outcome="failed", failAt=at, note=note)
        elif canceled:
            d.update(outcome="canceled", note=canceled)
        out.append(d)
    return out


def dep(
    via: str,
    fail: str | None = None,
    at: int | None = None,
    note: str | None = None,
    ci_failed: bool = False,
    approval: str | None = None,
    rejected: bool = False,
    ok_note: str | None = None,
    gated: bool = False,
) -> list[dict[str, Any]]:
    """The two parts of the deploy job of deploy.yml, after the four CI jobs."""
    g: dict[str, Any] = {
        "id": "dg",
        "stage": "d_guard",
        "lane": 0,
        "after": list(CI_IDS),
        "via": via,
    }
    a: dict[str, Any] = {"id": "da", "stage": "d_apply", "lane": 0, "after": ["dg"], "via": via}
    if approval:
        g["approval"] = approval
    if gated:
        g.update(
            outcome="skipped",
            note="Skipped: on a push the deploy job runs only when the repository variable DEPLOY_ON_PUSH is 'true'.",
        )
        a.update(outcome="skipped", note="Never starts.")
    elif ci_failed:
        g.update(outcome="skipped", note="Skipped: deploy needs ci, and a CI job failed.")
        a.update(outcome="skipped", note="Never starts.")
    elif rejected:
        g.update(
            outcome="rejected", note="The reviewer rejects the deployment: the job never starts."
        )
        a.update(outcome="skipped", note="Never starts.")
    elif fail == "dg":
        g.update(outcome="failed", failAt=at, note=note)
        a.update(outcome="skipped", note="Never starts: part 1 of the same job failed.")
    elif fail == "da":
        g["note"] = "Branch, IaC tool, configuration and account checks pass."
        a.update(outcome="failed", failAt=at, note=note)
    else:
        g["note"] = "Branch, IaC tool, configuration and account checks pass."
        if ok_note:
            a["note"] = ok_note
    return [g, a]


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
    "All four gates green. Nothing is deployed.",
    ci("ci.yml"),
)
c(
    "ci-fmt",
    "Unformatted Terraform",
    "A .tf file of the module is not formatted.",
    "The CI run is red; the other three jobs still finish.",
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
    "A Terraform error in aws/terraform/modules/api-hostname (unknown variable, bad reference).",
    "Red; the other jobs still finish.",
    ci("ci.yml", "val", 1, "terraform validate fails."),
)
c(
    "ci-test",
    "A unit test fails",
    "A plan guard rule changed without its test.",
    "Red; the other jobs still finish.",
    ci("ci.yml", "tst", 3, "pytest reports a failure."),
)
c(
    "ci-pip",
    "Test tools cannot be installed",
    "pip cannot download the pinned tools of scripts/requirements-dev.txt (for example the package index is unreachable).",
    "Red; no unit test runs. The other jobs still finish (the docs job fails the same way).",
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

# ------------------------------------------------------------------------------------------------ Deploy DEV
LOCKCF = "IAC_TOOL = cloudformation"
LOCKTF = "IAC_TOOL = terraform (or unset)"
DOP_OFF = "DEPLOY_ON_PUSH = false (repository variable, today)"
DOP_ON = "DEPLOY_ON_PUSH = true"


def dv(
    id: str,
    title: str,
    desc: str,
    res: str,
    st: list[dict[str, Any]],
    manual: bool = False,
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
        inputs or ([LOCKTF] if manual else [DOP_ON, LOCKTF]),
        "deploy-dev.yml",
        st,
    )


dv(
    "dev-cfn",
    "Manual run, dev is CloudFormation (today)",
    "Today dev is deployed with CloudFormation from the owner's machine (stack oecalc-shared-api-hostname-dev) and IAC_TOOL is cloudformation in the dev GitHub environment. A manual run always reaches the deploy job.",
    "Red by design, before any AWS call. Nothing is planned or applied; dev is changed only with the local CloudFormation script.",
    ci("deploy-dev.yml")
    + dep(
        "deploy-dev.yml", "dg", 2, "The IaC tool lock stops the job: IAC_TOOL is cloudformation."
    ),
    manual=True,
    inputs=[LOCKCF],
)
dv(
    "dev-push-ci",
    "Push to develop: CI only (today)",
    "A push to develop that changes the Terraform files or the workflows. DEPLOY_ON_PUSH is false, so the deploy job is skipped. Changes under aws/cloudformation, aws/scripts or docs only do not match the paths filter and start nothing.",
    "Green after CI; nothing is deployed. Run the workflow by hand to deploy.",
    ci("deploy-dev.yml") + dep("deploy-dev.yml", gated=True),
    inputs=[DOP_OFF],
)
dv(
    "dev-push",
    "Push to develop, DEPLOY_ON_PUSH true",
    "A push to develop that matches the paths filter while the repository variable DEPLOY_ON_PUSH is 'true' and IAC_TOOL is terraform or unset.",
    "dev is planned, checked by the guard and applied; the summary lists the weights.",
    ci("deploy-dev.yml")
    + dep(
        "deploy-dev.yml",
        ok_note="The plan has no delete or replacement; the same saved plan is applied.",
    ),
)
dv(
    "dev-weight",
    "Manual run after a weight change",
    "The owner changed API_WEIGHT_<NAME> in the dev environment and runs Deploy DEV by hand from develop (a weight is a variable, not a file, so no push happens).",
    "The weighted records are updated in place; the summary shows the new weights.",
    ci("deploy-dev.yml")
    + dep(
        "deploy-dev.yml", ok_note="Only in-place weight updates in the plan; the guard allows them."
    ),
    manual=True,
)
dv(
    "dev-retire",
    "Retire a destroyed backend",
    "A backend repository was destroyed, so its SSM registry parameters are gone and its weighted record must go.",
    "Green. The record is deleted and listed under Retired in the job summary.",
    ci("deploy-dev.yml")
    + dep(
        "deploy-dev.yml",
        ok_note="The plan only deletes aws_route53_record.api[<name>] of a backend no longer published: the one delete the guard allows.",
    ),
    manual=True,
)
dv(
    "dev-guard",
    "Guard refuses a delete",
    "The plan deletes or replaces something else: the certificate, an alarm of 30 or 7 days, the subscription (a new SUPPORT_EMAIL replaces it) or a record that stays published.",
    "Red; nothing applied. The change needs a reviewed manual run outside the CI.",
    ci("deploy-dev.yml")
    + dep(
        "deploy-dev.yml",
        "da",
        2,
        "plan_guard.py check refuses the plan; apply and summary do not run.",
    ),
    manual=True,
)
dv(
    "dev-zero",
    "Every weight is 0",
    "Every published backend has weight 0 (for example after retiring the only backend with traffic).",
    "Red at plan time; nothing applied. Raise a remaining weight first.",
    ci("deploy-dev.yml")
    + dep(
        "deploy-dev.yml", "da", 1, "The weights guard precondition of the module fails the plan."
    ),
    manual=True,
)
dv(
    "dev-conf",
    "Missing configuration",
    "A variable, a secret or every API_WEIGHT_* is missing in the dev environment, or AWS_REGION differs from env.hcl.",
    "Red before AWS; the missing names are printed.",
    ci("deploy-dev.yml")
    + dep("deploy-dev.yml", "dg", 3, "The configuration check lists what is missing."),
    manual=True,
)
dv(
    "dev-acct",
    "Wrong AWS account",
    "The ROLE_ARN secret points to a role in another account.",
    "Red; nothing planned.",
    ci("deploy-dev.yml")
    + dep("deploy-dev.yml", "dg", 5, "The caller account differs from AWS_ACCOUNT_ID."),
    manual=True,
)
dv(
    "dev-branch",
    "Manual run from another branch",
    "Run workflow is started from a feature branch. CI runs, then the branch check refuses dev.",
    "Red; the role is never assumed.",
    ci("deploy-dev.yml") + dep("deploy-dev.yml", "dg", 1, "Only develop may deploy dev."),
    manual=True,
    ref="feature branch",
)
dv(
    "dev-ci",
    "CI fails on the pushed commit",
    "A push to develop whose commit breaks a CI gate.",
    "Red; the deployment never starts.",
    ci("deploy-dev.yml", "iac", 1, "terraform fmt -check fails.")
    + dep("deploy-dev.yml", ci_failed=True),
)

# ------------------------------------------------------------------------------------------------ Deploy PROD
APPROVAL = "Required reviewers of the prod environment, if they are configured (the comment of deploy-prod.yml says it should have them)"


def pv(
    id: str,
    title: str,
    desc: str,
    res: str,
    st: list[dict[str, Any]],
    manual: bool = False,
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
        inputs or ([LOCKTF] if manual else [DOP_ON, LOCKTF]),
        "deploy-prod.yml",
        st,
    )


pv(
    "prod-push-ci",
    "Push to main: CI only (today)",
    "A merge to main that changes the Terraform files or the workflows. DEPLOY_ON_PUSH is false, so the deploy job is skipped.",
    "Green after CI; prod is not touched. Run Deploy PROD by hand from main to deploy.",
    ci("deploy-prod.yml") + dep("deploy-prod.yml", gated=True),
    inputs=[DOP_OFF],
)
pv(
    "prod-run",
    "Manual run from main, approved",
    "Run workflow of Deploy PROD from main (a push deploys only when DEPLOY_ON_PUSH is 'true'). prod has never been deployed: the README asks for a read-only listing of the old state key before the first run (a manual check, not in the YAML).",
    "prod is planned, guarded and applied with Terraform.",
    ci("deploy-prod.yml")
    + dep(
        "deploy-prod.yml",
        approval=APPROVAL,
        ok_note="The same saved plan is applied after the guard.",
    ),
    manual=True,
)
pv(
    "prod-reject",
    "Approval rejected",
    "A reviewer of the prod environment rejects the deployment.",
    "Nothing runs in AWS; the run ends as rejected.",
    ci("deploy-prod.yml") + dep("deploy-prod.yml", approval=APPROVAL, rejected=True),
    manual=True,
)
pv(
    "prod-guard",
    "prod plan refused by the guard",
    "The prod plan deletes or replaces a protected resource.",
    "Red; nothing applied in prod.",
    ci("deploy-prod.yml")
    + dep("deploy-prod.yml", "da", 2, "plan_guard.py check refuses the plan.", approval=APPROVAL),
    manual=True,
)
pv(
    "prod-branch",
    "Manual run not from main",
    "Run workflow of Deploy PROD from develop or a feature branch.",
    "Red at the branch check; the prod role is never assumed.",
    ci("deploy-prod.yml")
    + dep("deploy-prod.yml", "dg", 1, "Only main may deploy prod.", approval=APPROVAL),
    manual=True,
    ref="develop",
)

# ------------------------------------------------------------------------------------------------ Destroy DEV


def ds(
    id: str,
    title: str,
    desc: str,
    res: str,
    mode: str,
    confirm: str,
    lock: str = LOCKTF,
    fail: tuple[str, int, str] | None = None,
    run_note: str | None = None,
) -> None:
    g: dict[str, Any] = {"id": "xg", "stage": "x_guard", "lane": 0, "via": "destroy-dev.yml"}
    r: dict[str, Any] = {
        "id": "xr",
        "stage": "x_run",
        "lane": 0,
        "after": ["xg"],
        "via": "destroy-dev.yml",
    }
    if mode == "plan":
        r["skip"] = [4, 5]
    if fail and fail[0] == "xg":
        g.update(outcome="failed", failAt=fail[1], note=fail[2])
        r.update(outcome="skipped", note="Never starts: part 1 of the same job failed.")
        r.pop("skip", None)
    else:
        g["note"] = "Request, lock, configuration and account checks pass."
        if fail:
            r.update(outcome="failed", failAt=fail[1], note=fail[2])
        elif run_note:
            r["note"] = run_note
    add(
        id,
        "Destroy DEV",
        title,
        desc,
        res,
        "manual",
        "Run workflow",
        "develop",
        [f"mode = {mode}", f"confirm = {confirm}", lock],
        "destroy-dev.yml",
        [g, r],
    )


ds(
    "x-cfn",
    "dev owned by CloudFormation (today)",
    "The workflow is run while IAC_TOOL is cloudformation, which is the case today.",
    "Red before AWS; the stack is destroyed only with the local destroy script.",
    "destroy",
    "repository name",
    LOCKCF,
    ("xg", 2, "The IaC tool lock stops the job."),
)
ds(
    "x-plan",
    "Mode plan (default)",
    "The first, safe run: shows what Terragrunt would destroy.",
    "Green; nothing destroyed. The summary lists the resources.",
    "plan",
    "(empty)",
    run_note="Destroy and the final check are skipped in mode plan.",
)
ds(
    "x-destroy",
    "Mode destroy, confirmed",
    "No backend publishes its target any more and the repository name is typed in confirm.",
    "dev of this repository is destroyed and the read-only check finds nothing left.",
    "destroy",
    "repository name",
    run_note="Destroy, then post_destroy_check.py finds nothing.",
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
    "x-backend",
    "A backend is still published",
    "Mode destroy while a backend (ecs, sls...) still publishes under /oecalc/dev/api-backends.",
    "Red; nothing destroyed. Destroy the backends first.",
    "destroy",
    "repository name",
    fail=("xr", 1, "Destroy the backends first, then run again."),
)
ds(
    "x-left",
    "Something is left behind",
    "The destroy finished but the read-only check still finds a resource of this repository (deletes can lag; it retries 4 times).",
    "Red; the summary lists what is left.",
    "destroy",
    "repository name",
    fail=("xr", 5, "post_destroy_check.py exits 1."),
)

# ------------------------------------------------------------------------------------------------ Drift check


def dr(
    id: str,
    title: str,
    desc: str,
    res: str,
    ttype: str = "schedule",
    lock: str = LOCKTF,
    fail: tuple[str, int, str] | None = None,
    note: str | None = None,
) -> None:
    g: dict[str, Any] = {"id": "fg", "stage": "f_guard", "lane": 0, "via": "drift-check.yml"}
    p: dict[str, Any] = {
        "id": "fp",
        "stage": "f_plan",
        "lane": 0,
        "after": ["fg"],
        "via": "drift-check.yml",
    }
    if fail and fail[0] == "fg":
        g.update(outcome="failed", failAt=fail[1], note=fail[2])
        p.update(outcome="skipped", note="Never starts: part 1 of the same job failed.")
    else:
        g["note"] = "Lock, configuration and account checks pass."
        if fail:
            p.update(outcome="failed", failAt=fail[1], note=fail[2])
        elif note:
            p["note"] = note
    add(
        id,
        "Drift check DEV",
        title,
        desc,
        res,
        ttype,
        "Daily 06:17 UTC" if ttype == "schedule" else "Run workflow",
        "develop (always checked out)",
        [lock],
        "drift-check.yml",
        [g, p],
    )


dr(
    "f-cfn",
    "dev owned by CloudFormation (today)",
    "The daily run while IAC_TOOL is cloudformation, which is the case today.",
    "Red every day by design; GitHub notifies the owner. It does not check the CloudFormation stack.",
    lock=LOCKCF,
    fail=("fg", 1, "The IaC tool lock stops the job."),
)
dr(
    "f-none",
    "No drift",
    "Terraform owns dev and the plan is empty.",
    "Green.",
    note="Exit code 0: no drift.",
)
dr(
    "f-drift",
    "Drift found",
    "A backend was destroyed or published, a weight variable changed, or something changed outside Terraform.",
    "Red; the summary classifies the change. Run Deploy DEV after reviewing it.",
    fail=("fp", 3, "Exit code 2: the summary classifies the change, then the job fails."),
)
dr(
    "f-error",
    "Plan error",
    "The plan cannot be computed, for example the weights guard fails because every published backend has weight 0.",
    "Red; the error lines are in the summary.",
    fail=("fp", 3, "Any other exit code: the summary shows the error lines, then the job fails."),
)
dr(
    "f-manual",
    "Manual run, no drift",
    "Run workflow by hand from any branch: it still plans develop.",
    "Green.",
    ttype="manual",
    note="Exit code 0.",
)

DATA: dict[str, Any] = {
    "title": "Shared resources: GitHub Actions pipelines",
    "subtitle": "Seven workflows: CI, the custom rules scan, Deploy DEV, Deploy PROD, the reusable deployment, Destroy DEV and the daily drift check. The deployments drive Terraform; dev is CloudFormation today, deployed from the owner's machine.",
    "asOf": "2026-12-03",
    "source": ".github/workflows/*.yml, .github/actions/setup-iac, aws/scripts/plan_guard.py and post_destroy_check.py (working tree, develop); behaviour of the scan tool from the documentation and code of nubesegura-checkov-custom-rules at v1.2.1",
    "files": files,
    "stages": stages,
    "scenarios": sc,
}
