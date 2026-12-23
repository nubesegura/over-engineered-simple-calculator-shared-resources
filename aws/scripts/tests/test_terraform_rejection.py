"""Terraform cannot deploy this repository (spec 008, tasks 1.1 and 1.2).

Workflow side: the tool step of the front checks is extracted from the parsed action and run with
bash, so a weakened script or an extra Terraform step turns these tests red. Root side: the text of
environments/root.hcl is checked always; its behaviour is run with Terragrunt (required in CI) on a
temporary copy, without credentials, with a false bucket name and a closed AWS endpoint.
"""

# pytest asserts; bash, git and terragrunt run with fixed argument lists.
# ruff: noqa: S101, S603, S607

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"
ACTION = ROOT / ".github" / "actions" / "front-checks" / "action.yml"
ROOT_HCL = ROOT / "aws" / "terraform" / "environments" / "root.hcl"
GUARDED = ["certificates.yml", "deploy.yml", "destroy-dev.yml", "drift-check.yml"]
TOOL_STEP = "Resolve the IaC tool"
CREDENTIALS = "aws-actions/configure-aws-credentials"
# ci.yml validates the modules offline; it is the only workflow that may set up Terraform.
TERRAFORM_COMMAND = re.compile(
    r"\bterra(form|grunt)\b[^\n]*?\s(plan|apply|import|destroy|run|run-all|output|show)\b"
)


def load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def action_steps() -> list[dict[str, Any]]:
    return load(ACTION)["runs"]["steps"]


def run_tool_step(tool: str | None, tmp_path: Path) -> tuple[int, str, str]:
    """Run the step as the runner does: an unset variable reaches it as an empty input."""
    step = next(s for s in action_steps() if s.get("name") == TOOL_STEP)
    output = tmp_path / "output"
    output.touch()
    env = {"PATH": "/usr/bin:/bin", "TARGET": "dev", "GITHUB_OUTPUT": str(output)}
    env["IAC_TOOL"] = tool or ""
    result = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    return result.returncode, result.stdout, output.read_text(encoding="utf-8")


@pytest.mark.parametrize("tool", [None, "cloudformation"])
def test_unset_and_cloudformation_select_cloudformation(tool: str | None, tmp_path: Path) -> None:
    code, out, output = run_tool_step(tool, tmp_path)
    assert code == 0
    assert "::error::" not in out
    assert output == "tool=cloudformation\n"


@pytest.mark.parametrize("tool", ["terraform", "Terraform", "CloudFormation", "zz-false-value"])
def test_any_other_tool_is_refused_without_printing_it(tool: str, tmp_path: Path) -> None:
    code, out, output = run_tool_step(tool, tmp_path)
    assert code != 0
    assert "::error::" in out
    # The message names the accepted value; the rejected one is never echoed.
    assert tool == "CloudFormation" or tool.lower() not in out.lower().replace("cloudformation", "")
    assert output == ""


def test_the_tool_is_refused_before_credentials_are_requested() -> None:
    steps = action_steps()
    tool = next(i for i, s in enumerate(steps) if s.get("name") == TOOL_STEP)
    creds = next(i for i, s in enumerate(steps) if CREDENTIALS in s.get("uses", ""))
    assert tool < creds
    assert "if" not in steps[tool]
    assert "continue-on-error" not in steps[tool]
    assert steps[tool]["env"]["IAC_TOOL"] == "${{ inputs.iac-tool }}"


@pytest.mark.parametrize("name", GUARDED)
def test_every_job_goes_through_the_front_checks_with_the_variable(name: str) -> None:
    for job in load(WORKFLOWS / name)["jobs"].values():
        steps = job["steps"]
        front = next(i for i, s in enumerate(steps) if s.get("id") == "front")
        assert steps[front]["uses"] == "./.github/actions/front-checks"
        assert steps[front]["with"]["iac-tool"] == "${{ vars.IAC_TOOL }}"
        assert "if" not in steps[front]
        assert "continue-on-error" not in steps[front]
        for step in steps[:front]:
            assert "aws " not in step.get("run", "")
            assert CREDENTIALS not in step.get("uses", "")


@pytest.mark.parametrize(
    "path",
    sorted((ROOT / ".github" / "actions").glob("*/action.y*ml")),
    ids=lambda p: p.parent.name,
)
def test_no_composite_action_plans_applies_imports_or_destroys(path: Path) -> None:
    for step in load(path)["runs"]["steps"]:
        assert not TERRAFORM_COMMAND.search(step.get("run", "")), step.get("name")


@pytest.mark.parametrize("path", sorted(WORKFLOWS.glob("*.y*ml")), ids=lambda p: p.name)
def test_no_workflow_step_plans_applies_imports_or_destroys_with_terraform(path: Path) -> None:
    for job in load(path).get("jobs", {}).values():
        for step in job.get("steps", []):
            assert not TERRAFORM_COMMAND.search(step.get("run", "")), step.get("name")
            assert "terraform'" not in str(step.get("if", "")), step.get("name")
            if path.name != "ci.yml":
                assert "setup-iac" not in step.get("uses", ""), step.get("name")
                assert "setup-terraform" not in step.get("uses", ""), step.get("name")


def test_the_root_keeps_the_guard_and_the_baseline_state_bucket() -> None:
    lines = ROOT_HCL.read_text(encoding="utf-8").splitlines()
    text = "\n".join(line for line in lines if not line.lstrip().startswith("#"))
    allowed = re.search(r"^\s*offline_commands\s*=\s*\[([^\]]*)\]", text, re.MULTILINE)
    assert allowed
    assert sorted(re.findall(r'"([^"]*)"', allowed.group(1))) == [
        "fmt",
        "init",
        "render",
        "validate",
    ]
    # Both stops, whole expression: an added "|| true" or a plain value in place of tonumber is red.
    assert re.search(
        r"checked_command\s*=\s*\(\s*contains\(local\.offline_commands, get_terraform_command\(\)\)"
        r'\s*\?\s*get_terraform_command\(\)\s*:\s*tonumber\("blocked by spec 008',
        text,
    )
    assert re.search(
        r'checked_state_bucket\s*=\s*\(\s*local\.state_bucket != ""\s*\?\s*local\.state_bucket\s*:'
        r'\s*tonumber\("owner action',
        text,
    )
    assert re.search(r"^\s*bucket\s*=\s*local\.checked_state_bucket$", text, re.MULTILINE)
    assert 'get_env("TG_STATE_BUCKET", "")' in text
    assert re.search(r"^\s*disable_bucket_update\s*=\s*true", text, re.MULTILINE)
    for banned in ("get_aws_account_id", "run_cmd", "s3_bucket_tags", "_hook"):
        assert banned not in text


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Copy of the Terraform tree as its own git repository (the units use get_repo_root)."""
    if not (shutil.which("terragrunt") and shutil.which("terraform")):
        stop = pytest.fail if os.environ.get("CI") else pytest.skip
        stop("terragrunt and terraform are not installed")
    target = tmp_path_factory.mktemp("repo")
    shutil.copytree(
        ROOT / "aws" / "terraform",
        target / "aws" / "terraform",
        ignore=shutil.ignore_patterns(".terraform", ".terragrunt-cache", "secrets.yml"),
    )
    subprocess.run(["git", "init", "-q", str(target)], check=True, timeout=20)
    return target / "aws" / "terraform" / "environments"


def terragrunt(unit: Path, *args: str, bucket: str = "false-bucket-name") -> tuple[int, str]:
    home = unit.parents[5] / "home"
    home.mkdir(exist_ok=True)
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "AWS_CONFIG_FILE": os.devnull,
        "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_ENDPOINT_URL": "http://127.0.0.1:9",
        "TG_NON_INTERACTIVE": "true",
        "TG_STATE_BUCKET": bucket,
    }
    # Plugin cache and git URL rewrites (a mirror of the block repository) of the caller, when set.
    env.update({k: v for k, v in os.environ.items() if k.startswith(("TF_PLUGIN_CACHE", "GIT_"))})
    result = subprocess.run(
        ["terragrunt", *args],
        cwd=unit,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    return result.returncode, result.stdout + result.stderr


UNITS = [
    f"{env}/us-east-2/edge/{name}"
    for env in ("dev", "prod")
    for name in ("certificates", "api-hostname")
]


@pytest.mark.parametrize(
    "command",
    [
        ("plan",),
        ("apply",),
        ("import", "aws_sns_topic.x", "x"),
        ("destroy",),
        ("output",),
        ("show",),
        ("state", "list"),
        ("refresh",),
        ("run", "--", "force-unlock", "x"),
        ("run", "--all", "--", "plan"),
    ],
    ids=" ".join,
)
def test_the_root_stops_a_cloud_command(tree: Path, command: tuple[str, ...]) -> None:
    unit = tree / UNITS[0]
    code, out = terragrunt(unit, *command)
    assert code != 0
    assert "spec 008" in out


@pytest.mark.parametrize("unit", UNITS)
def test_the_root_stops_a_plan_in_every_unit(tree: Path, unit: str) -> None:
    code, out = terragrunt(tree / unit, "plan")
    assert code != 0
    assert "spec 008" in out


def test_an_empty_bucket_name_stops(tree: Path) -> None:
    code, out = terragrunt(tree / UNITS[0], "validate", bucket="")
    assert code != 0
    assert "TG_STATE_BUCKET" in out


@pytest.mark.parametrize("unit", UNITS)
def test_init_without_backend_and_validate_pass(tree: Path, unit: str) -> None:
    code, out = terragrunt(tree / unit, "init", "-backend=false", "-input=false")
    assert code == 0, out
    code, out = terragrunt(tree / unit, "validate", "--no-auto-init")
    assert code == 0, out


def test_render_passes(tree: Path) -> None:
    code, out = terragrunt(tree / UNITS[0], "render")
    assert code == 0, out
    assert "false-bucket-name" in out
