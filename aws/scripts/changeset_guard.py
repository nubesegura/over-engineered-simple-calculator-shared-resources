#!/usr/bin/env python3
"""Change set guard for the CloudFormation stacks (reads `describe-change-set` JSON, offline).

Reads the root change set description and every nested one (change sets created with
IncludeNestedStacks) from JSON files. Modes:

main, certificates  Refuse any Remove, any Replacement True or Conditional, in the root or in any
                    nested change set, including the removal of a child stack (assumption A9).
                    Certificate and SSM pointer changes are named as such in the message.
destroy             Removals and replacements are allowed (destroy-dev only).

A child stack that is modified without a nested change set (nothing inside can be reviewed) is
refused too. An empty change set is success. Output: a markdown table for the job summary
(logical ids and types only, never a change set id or a physical id) and exit code 0 or 1.

Runs on Python 3.12 or newer (CI uses 3.14).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from typing import Any

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_NESTED = 20
MODES = ("main", "certificates", "destroy")
CERTIFICATE_TYPE = "AWS::CertificateManager::Certificate"
CHILD_STACK_TYPE = "AWS::CloudFormation::Stack"
POINTER_TYPE = "AWS::SSM::Parameter"
_SAFE = re.compile(r"[A-Za-z0-9:_.-]{1,255}")
_REFUSED_REPLACEMENT = ("True", "Conditional")
# Temporary exception (owner decision 2026-12-17, dev only, review and remove by 2027-01-31): the host
# moves from ws.* to wss.*, so ACM must replace the ws certificate (DomainName cannot change in place).
# Only this logical id, only a Modify with Replacement True, never a Remove.
WSS_MOVE_CERTIFICATE = "WsCertificate"


class GuardError(Exception):
    """A change set file is unreadable or has an unexpected shape."""


@dataclass(frozen=True)
class Change:
    source: str
    action: str
    logical_id: str
    resource_type: str
    replacement: str
    unreviewed_child: bool = False

    @property
    def kind(self) -> str:
        if self.resource_type == CERTIFICATE_TYPE:
            return "certificate"
        if self.resource_type == POINTER_TYPE:
            return "pointer"
        return "resource"

    @property
    def wss_move(self) -> bool:
        return (
            self.resource_type == CERTIFICATE_TYPE
            and self.logical_id == WSS_MOVE_CERTIFICATE
            and self.action == "Modify"
            and self.replacement == "True"
        )

    @property
    def refused(self) -> bool:
        if self.wss_move:
            return False
        return (
            self.action == "Remove"
            or self.replacement in _REFUSED_REPLACEMENT
            or self.unreviewed_child
        )


def _safe(value: Any) -> str:
    """Logical ids and types are echoed in the output: anything unusual is replaced."""
    return value if isinstance(value, str) and _SAFE.fullmatch(value) else "<unreadable>"


def read_changes(path: str, source: str) -> list[Change]:
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise GuardError(f"{source}: could not read the change set file ({exc.strerror})") from exc
    if len(raw) > MAX_FILE_BYTES:
        raise GuardError(f"{source}: the change set file is larger than {MAX_FILE_BYTES} bytes")
    try:
        document = json.loads(raw)
    except ValueError as exc:
        raise GuardError(f"{source}: the change set file is not valid JSON") from exc
    if not isinstance(document, dict) or not isinstance(document.get("Changes", []), list):
        raise GuardError(f"{source}: no Changes list in the change set description")
    return [_change(item, source) for item in document.get("Changes", [])]


def _change(item: Any, source: str) -> Change:
    detail = item.get("ResourceChange") if isinstance(item, dict) else None
    if not isinstance(detail, dict) or item.get("Type") != "Resource":
        raise GuardError(f"{source}: a change entry is not a resource change")
    action = detail.get("Action")
    if not isinstance(action, str) or not action:
        raise GuardError(f"{source}: a resource change has no Action")
    unreviewed_child = (
        action == "Modify"
        and detail.get("ResourceType") == CHILD_STACK_TYPE
        and not detail.get("ChangeSetId")
    )
    return Change(
        source,
        _safe(action),
        _safe(detail.get("LogicalResourceId")),
        _safe(detail.get("ResourceType")),
        _safe(detail.get("Replacement")) if "Replacement" in detail else "-",
        unreviewed_child,
    )


def render_table(changes: list[Change]) -> str:
    if not changes:
        return "No changes in the change set"
    lines = ["| Change set | Action | Resource | Type | Replacement |", "|---|---|---|---|---|"]
    lines += [
        f"| {c.source} | {c.action} | {c.logical_id} | {c.resource_type} | {c.replacement} |"
        for c in changes
    ]
    return "\n".join(lines)


def refusal(changes: list[Change], mode: str) -> str | None:
    if mode == "destroy":
        return None
    refused = [c for c in changes if c.refused]
    if not refused:
        return None
    parts = []
    for c in refused:
        if c.unreviewed_child:
            parts.append(
                f"{c.source} modifies child stack {c.logical_id} but no nested change set "
                "is available, so its changes cannot be reviewed"
            )
            continue
        what = "replaces" if c.action != "Remove" else "removes"
        label = f"{c.kind} " if c.kind != "resource" else ""
        parts.append(f"{c.source} {what} {label}{c.logical_id} ({c.action}, {c.replacement})")
    return "The change set cannot be approved: " + "; ".join(parts)


def evaluate(root: str, nested: list[str], mode: str) -> tuple[int, str, str | None]:
    changes = read_changes(root, "root")
    for index, path in enumerate(nested, start=1):
        changes += read_changes(path, f"nested {index}")
    message = refusal(changes, mode)
    return (1 if message else 0), render_table(changes), message


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--root", required=True, help="root change set description (JSON file)")
    parser.add_argument("--nested", action="append", default=[], help="nested change set file")
    args = parser.parse_args(argv)
    if len(args.nested) > MAX_NESTED:
        print(f"::error::More than {MAX_NESTED} nested change set files")
        return 1
    try:
        code, table, message = evaluate(args.root, args.nested, args.mode)
    except GuardError as exc:
        print(f"::error::{exc}")
        return 1
    print(table)
    if message:
        print(f"::error::{message}")
    return code


if __name__ == "__main__":
    sys.exit(main())
