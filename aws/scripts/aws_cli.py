"""Thin AWS CLI adapter: SSM parameters (contract, registry, pointers), CloudFormation stacks, ACM.

One subprocess call per operation: an argument list, no shell, a timeout, and errors classified
as "not found" (AwsNotFoundError) or anything else (AwsError). Error text is cut and has account ids
and ARNs masked before it can reach a log or a summary.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Mapping
from typing import Any

TIMEOUT_SECONDS = 60
CONNECT_TIMEOUT_SECONDS = 10
ERROR_LIMIT = 200
_MASKED = re.compile(r"arn:[^\s]*|(?<![0-9])[0-9]{12}(?![0-9])")


class AwsError(RuntimeError):
    """An AWS CLI call failed."""


class AwsNotFoundError(AwsError):
    """The AWS CLI reported that the parameter or path does not exist."""


def _mask(text: str) -> str:
    return _MASKED.sub("<masked>", text.strip())[:ERROR_LIMIT]


class _AwsCli:
    """One AWS CLI service: argument list, no shell, timeouts, classified and masked errors."""

    service = ""
    not_found: tuple[str, ...] = ()

    def __init__(
        self,
        region: str,
        profile: str | None = None,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ) -> None:
        self._region = region
        self._profile = profile
        self._runner = runner

    def _call(self, args: list[str], target: str) -> dict[str, Any]:
        cmd = [
            "aws",
            self.service,
            *args,
            "--region",
            self._region,
            "--output",
            "json",
            "--cli-connect-timeout",
            str(CONNECT_TIMEOUT_SECONDS),
            "--cli-read-timeout",
            str(TIMEOUT_SECONDS),
            "--no-cli-pager",
        ]
        if self._profile:
            cmd += ["--profile", self._profile]
        try:
            result = self._runner(
                cmd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS + 15, check=False
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise AwsError(
                f"aws {self.service} {args[0]} did not run for {target}: {type(exc).__name__}"
            ) from exc
        if result.returncode != 0:
            message = f"aws {self.service} {args[0]} failed for {target}: {_mask(result.stderr)}"
            if any(code in result.stderr for code in self.not_found):
                raise AwsNotFoundError(message)
            raise AwsError(message)
        if not result.stdout.strip():
            return {}
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise AwsError(
                f"aws {self.service} {args[0]} returned unreadable output for {target}"
            ) from exc
        return data if isinstance(data, dict) else {}


class SsmCli(_AwsCli):
    """SSM Parameter Store operations through the AWS CLI."""

    service = "ssm"
    not_found = ("ParameterNotFound", "ResourceNotFoundException")

    def get_parameter(self, name: str) -> str:
        data = self._call(["get-parameter", f"--name={name}"], name)
        return str(data["Parameter"]["Value"])

    def get_parameters_by_path(self, path: str) -> dict[str, str]:
        data = self._call(["get-parameters-by-path", f"--path={path}", "--recursive"], path)
        return {item["Name"]: item["Value"] for item in data.get("Parameters", [])}

    def create_parameter(self, name: str, value: str, tags: Mapping[str, str]) -> None:
        tag_list = [{"Key": key, "Value": val} for key, val in tags.items()]
        self._call(
            [
                *self._put(name, value),
                "--tags",
                json.dumps(tag_list, separators=(",", ":")),
            ],
            name,
        )

    def update_parameter(self, name: str, value: str) -> None:
        self._call([*self._put(name, value), "--overwrite"], name)

    def delete_parameter(self, name: str) -> None:
        self._call(["delete-parameter", f"--name={name}"], name)

    @staticmethod
    def _put(name: str, value: str) -> list[str]:
        return [
            "put-parameter",
            f"--name={name}",
            f"--value={value}",
            "--type",
            "String",
            "--tier",
            "Standard",
        ]


class CloudFormationCli(_AwsCli):
    """Read-only CloudFormation operations."""

    service = "cloudformation"
    not_found = ("does not exist",)

    def stack_status(self, stack: str) -> str | None:
        """Status of the stack, or None when the stack does not exist."""
        try:
            data = self._call(["describe-stacks", f"--stack-name={stack}"], stack)
        except AwsNotFoundError:
            return None
        return str(data["Stacks"][0]["StackStatus"])

    def stack_resources(self, stack: str) -> dict[str, str]:
        """Physical id by logical id of the resources that already have one."""
        data = self._call(["describe-stack-resources", f"--stack-name={stack}"], stack)
        return {
            item["LogicalResourceId"]: item["PhysicalResourceId"]
            for item in data.get("StackResources", [])
            if item.get("PhysicalResourceId")
        }


class AcmCli(_AwsCli):
    """Read-only ACM operations. Targets in errors are labels, never certificate ARNs."""

    service = "acm"
    not_found = ("ResourceNotFoundException",)

    def describe_certificate(self, arn: str) -> dict[str, Any]:
        data = self._call(["describe-certificate", f"--certificate-arn={arn}"], "certificate")
        certificate = data["Certificate"]
        return certificate if isinstance(certificate, dict) else {}

    def list_certificates(self) -> list[dict[str, Any]]:
        data = self._call(
            [
                "list-certificates",
                "--certificate-statuses",
                "PENDING_VALIDATION",
                "ISSUED",
            ],
            "certificates",
        )
        return [item for item in data.get("CertificateSummaryList", []) if isinstance(item, dict)]

    def tags(self, arn: str) -> dict[str, str]:
        data = self._call(["list-tags-for-certificate", f"--certificate-arn={arn}"], "certificate")
        return {item["Key"]: item.get("Value", "") for item in data.get("Tags", [])}
