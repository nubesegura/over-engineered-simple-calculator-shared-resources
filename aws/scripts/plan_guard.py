#!/usr/bin/env python3
"""Plan guard for the API edge (reads `terraform show -json` output, offline).

check    Owner rule (2026-10-06, spec 006): a plan that deletes or replaces anything is refused,
         with no exception. The Route 53 records are no longer managed here, so there are no
         exceptions. The refusal names certificates and SSM pointers apart from the rest. The
         same guard runs on the plans of both Terraform units (certificates and main).
         Temporary exception (owner decision 2026-12-17, dev only, review and remove by
         2027-01-31): the host move ws.* -> wss.* replaces the ws certificate
         (WSS_MOVE_ADDRESS) and nothing else.
         Exit 0 = allowed, 1 = refused or unreadable plan.
"""

import argparse
import json
import sys

WSS_MOVE_ADDRESS = "aws_acm_certificate.ws[0]"
REPLACE_ACTIONS = (["create", "delete"], ["delete", "create"])


class PlanError(Exception):
    pass


def load_changes(path):
    try:
        with open(path, encoding="utf-8") as handle:
            plan = json.load(handle)
    except (OSError, ValueError) as exc:
        raise PlanError(f"Could not read the saved plan as JSON: {exc}") from exc
    if not isinstance(plan, dict):
        raise PlanError("The plan JSON is not an object")
    changes = plan.get("resource_changes", [])
    if not isinstance(changes, list):
        raise PlanError("resource_changes is not a list")
    for item in changes:
        if not isinstance(item, dict) or not isinstance(item.get("change"), dict):
            raise PlanError("A resource_changes entry has no change object")
        if not isinstance(item["change"].get("actions"), list):
            raise PlanError("A resource_changes entry has no actions list")
    return changes


def offender_group(item):
    """Group of a refused change for the message: certificates, pointers or other."""
    address = str(item.get("address", "?"))
    if str(item.get("type", "")).startswith("aws_acm_certificate"):
        return "certificates"
    if item.get("type") == "aws_ssm_parameter" and "certificate_arn" in address:
        return "pointers"
    return "other"


def check(path):
    changes = load_changes(path)
    groups = {"certificates": [], "pointers": [], "other": []}
    for item in changes:
        if item.get("address") == WSS_MOVE_ADDRESS and item["change"]["actions"] in REPLACE_ACTIONS:
            continue
        if "delete" in item["change"]["actions"]:
            groups[offender_group(item)].append(str(item.get("address", "?")))
    if any(groups.values()):
        parts = [f"{name}: {', '.join(rows)}" for name, rows in groups.items() if rows]
        print(f"::error::The plan deletes or replaces: {'; '.join(parts)}")
        return 1
    print("No delete and no replacement in the saved plan")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["check"])
    parser.add_argument("plan_json")
    args = parser.parse_args(argv)
    try:
        return check(args.plan_json)
    except PlanError as exc:
        print(f"::error::{exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
