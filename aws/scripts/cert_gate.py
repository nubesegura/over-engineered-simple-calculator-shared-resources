#!/usr/bin/env python3
"""Certificate gate of the edge: fail fast, locate the certificates, wait for their validation.

check   Main deploy. Every needed host must have its SSM pointer and an ISSUED certificate, or the
        run stops naming the host and the next step. On success the ARNs are written as step
        outputs (masked in the log, never printed to the job summary).
locate  Certificates workflow. Finds each certificate (stack resource first, ACM by domain and
        Name tag as fallback; several candidates only when their validation record is identical)
        and writes the validation records for the contract publisher.
wait    Polls the stack until it completes (bounded by --minutes, 1-50), checks the pointers and
        prints the green message; on timeout names the pending host and the record to create.

Nothing here prints a certificate ARN except the `::add-mask::` command of `check`, which the
runner redacts. Exit code 0 or 1; no AWS call outside the adapter of aws_cli.py.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Callable, Sequence
from typing import Protocol

import aws_cli
import edge_inputs

POLL_SECONDS = 30
RECORD_ATTEMPTS = 12
RECORD_SECONDS = 10
MIN_MINUTES = 1
MAX_MINUTES = 50
DEFAULT_MINUTES = 45
DEFAULT_REGION = "us-east-2"
CERTIFICATE_HOSTS = edge_inputs.CERTIFICATE_HOSTS
STACK_COMPLETE = ("CREATE_COMPLETE", "UPDATE_COMPLETE")

_ARN = re.compile(r"arn:aws:acm:\S+")
_STACK = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,127}")

Record = dict[str, str]


class GateError(Exception):
    """The gate stops the run; the message is safe to print."""


class GateApi(Protocol):
    def pointer(self, name: str) -> str | None: ...
    def certificate_status(self, arn: str) -> str: ...
    def certificate_records(self, arn: str) -> list[Record]: ...
    def stack_status(self, stack: str) -> str | None: ...
    def stack_certificate_arn(self, stack: str, host: str) -> str | None: ...
    def find_certificate_arns(self, domain: str, name_tag: str) -> list[str]: ...


class AwsGateApi:
    """The gate ports on top of the AWS CLI adapters."""

    def __init__(
        self, ssm: aws_cli.SsmCli, cfn: aws_cli.CloudFormationCli, acm: aws_cli.AcmCli
    ) -> None:
        self._ssm = ssm
        self._cfn = cfn
        self._acm = acm

    def pointer(self, name: str) -> str | None:
        try:
            return str(self._ssm.get_parameter(name))
        except aws_cli.AwsNotFoundError:
            return None

    def certificate_status(self, arn: str) -> str:
        return str(self._acm.describe_certificate(arn).get("Status", "UNKNOWN"))

    def certificate_records(self, arn: str) -> list[Record]:
        certificate = self._acm.describe_certificate(arn)
        records: list[Record] = []
        for option in certificate.get("DomainValidationOptions", []):
            found = option.get("ResourceRecord")
            if option.get("DomainName") != certificate.get("DomainName") or not found:
                continue
            records.append({"name": found["Name"], "type": found["Type"], "value": found["Value"]})
        return records

    def stack_status(self, stack: str) -> str | None:
        return self._cfn.stack_status(stack)

    def stack_certificate_arn(self, stack: str, host: str) -> str | None:
        default = f"{host.capitalize()}Certificate"
        logical_id = edge_inputs.CERTIFICATE_LOGICAL_IDS.get(host, default)
        return self._cfn.stack_resources(stack).get(logical_id)

    def find_certificate_arns(self, domain: str, name_tag: str) -> list[str]:
        arns = [
            item["CertificateArn"]
            for item in self._acm.list_certificates()
            if item.get("DomainName") == domain
        ]
        return sorted(arn for arn in arns if self._acm.tags(arn).get("Name") == name_tag)


def pointer_name(env: str, host: str) -> str:
    return f"/{edge_inputs.CONTEXT}/{env}/{host}-certificate-arn"


def next_step(env: str) -> str:
    return f"run Certificates {env.upper()} and the DNS repository first"


def _normal(record: Record) -> tuple[str, str, str]:
    return tuple(  # type: ignore[return-value]
        record[key].strip().lower().rstrip(".") for key in ("name", "type", "value")
    )


def _valid_arn(value: str | None) -> str | None:
    return value if value is not None and _ARN.fullmatch(value) else None


def verify_pointers(
    api: GateApi, env: str, hosts: Sequence[str]
) -> tuple[dict[str, str], list[str]]:
    """ARN by host from the pointers, plus one message per host that is not ready."""
    arns: dict[str, str] = {}
    problems: list[str] = []
    for host in hosts:
        value = api.pointer(pointer_name(env, host))
        if value is None:
            problems.append(f"{host}: the certificate pointer does not exist")
            continue
        arn = _valid_arn(value)
        if arn is None:
            problems.append(f"{host}: the certificate pointer does not hold a certificate ARN")
            continue
        status = api.certificate_status(arn)
        if status != "ISSUED":
            problems.append(f"{host}: the certificate status is {status}, not ISSUED")
            continue
        arns[host] = arn
    return arns, problems


def _report_problems(problems: list[str], env: str) -> None:
    for problem in problems:
        print(f"::error::{problem}; {next_step(env)}")


def _append(path: str, text: str) -> None:
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def cmd_check(args: argparse.Namespace, api: GateApi, sleep: Callable[[float], None]) -> int:
    arns, problems = verify_pointers(api, args.env, args.hosts)
    if problems:
        _report_problems(problems, args.env)
        return 1
    for arn in arns.values():
        print(f"::add-mask::{arn}")
    if args.github_output:
        _append(
            args.github_output,
            "".join(f"{host}_certificate_arn={arn}\n" for host, arn in arns.items()),
        )
    if args.summary_file:
        rows = "".join(f"| {host} | ISSUED |\n" for host in arns)
        _append(args.summary_file, f"| Host | Certificate |\n|---|---|\n{rows}")
    print(f"Certificates ready for: {', '.join(arns)}")
    return 0


def fetch_records(api: GateApi, arn: str, sleep: Callable[[float], None]) -> list[Record]:
    """The validation records of a certificate; ACM publishes them a few seconds after creation."""
    for attempt in range(RECORD_ATTEMPTS):
        records = api.certificate_records(arn)
        if records:
            return records
        if attempt < RECORD_ATTEMPTS - 1:
            sleep(RECORD_SECONDS)
    return []


def _fallback_records(
    api: GateApi, args: argparse.Namespace, host: str, sleep: Callable[[float], None]
) -> list[Record]:
    domain = f"{edge_inputs.host_label(host)}.{args.web_domain}"
    name_tag = f"acm-{args.region.replace('-', '')}-{edge_inputs.CONTEXT}-{host}-{args.env}"
    candidates = api.find_certificate_arns(domain, name_tag)
    if not candidates:
        raise GateError(f"{domain}: no certificate found for the host")
    found = [fetch_records(api, arn, sleep) for arn in candidates]
    if len({tuple(sorted(_normal(r) for r in records)) for records in found}) != 1:
        raise GateError(f"{domain}: several certificates with different validation records")
    return found[0]


def _located_arn(api: GateApi, args: argparse.Namespace, host: str) -> str | None:
    if args.arn:
        arn: str | None = args.arn.get(host)
        return arn
    return api.stack_certificate_arn(args.stack, host) if args.stack else None


def cmd_locate(args: argparse.Namespace, api: GateApi, sleep: Callable[[float], None]) -> int:
    if not args.stack and not args.arn:
        raise GateError("locate needs --stack or --arn")
    entries: list[dict[str, str]] = []
    for host in args.hosts:
        domain = f"{edge_inputs.host_label(host)}.{args.web_domain}"
        arn = _located_arn(api, args, host)
        if arn is not None and _valid_arn(arn) is None:
            raise GateError(f"{domain}: the certificate identifier is not a certificate ARN")
        records = (
            fetch_records(api, arn, sleep) if arn else _fallback_records(api, args, host, sleep)
        )
        if not records:
            raise GateError(f"{domain}: the validation record is not available yet")
        entries += [{"host": domain, **record} for record in records]
    with open(args.records_out, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(entries, handle, indent=2)
        handle.write("\n")
    print("| Host | Type | Name | Value |\n|---|---|---|---|")
    for entry in entries:
        print(f"| {entry['host']} | {entry['type']} | {entry['name']} | {entry['value']} |")
    return 0


def _pending_message(api: GateApi, args: argparse.Namespace) -> list[str]:
    messages = []
    for host in args.hosts:
        arn = _valid_arn(api.stack_certificate_arn(args.stack, host))
        if arn is not None and api.certificate_status(arn) == "ISSUED":
            continue
        domain = f"{edge_inputs.host_label(host)}.{args.web_domain}"
        records = api.certificate_records(arn) if arn else []
        if not records:
            messages.append(f"{domain} is not validated and its record is not available yet")
        for record in records:
            name, value = record["name"].rstrip("."), record["value"].rstrip(".")
            messages.append(f"{domain} is not validated: create {record['type']} {name} -> {value}")
    return messages


def cmd_wait(args: argparse.Namespace, api: GateApi, sleep: Callable[[float], None]) -> int:
    polls = args.minutes * 60 // POLL_SECONDS
    status: str | None = None
    for poll in range(polls + 1):
        status = api.stack_status(args.stack)
        if status in STACK_COMPLETE:
            return _finish(api, args)
        if status is None or not status.endswith("_IN_PROGRESS"):
            raise GateError(f"stack {args.stack} ended in status {status or 'missing'}")
        if poll < polls:
            sleep(POLL_SECONDS)
    pending = _pending_message(api, args)
    for message in pending:
        print(f"::error::{message}")
    print(
        f"::error::Stack {args.stack} is still {status} after {args.minutes} minutes; "
        f"apply the DNS repository, then run Certificates {args.env.upper()} again"
    )
    return 1


def _finish(api: GateApi, args: argparse.Namespace) -> int:
    _, problems = verify_pointers(api, args.env, args.hosts)
    if problems:
        _report_problems(problems, args.env)
        return 1
    env = args.env.upper()
    print(f"::notice::Certificates {env} are issued and published: run Deploy {env} now")
    return 0


def _minutes(text: str) -> int:
    if not text.isdigit() or not MIN_MINUTES <= int(text) <= MAX_MINUTES:
        raise argparse.ArgumentTypeError(f"minutes must be {MIN_MINUTES}-{MAX_MINUTES}")
    return int(text)


def _hosts(text: str) -> list[str]:
    hosts = text.split(",")
    if not all(h in CERTIFICATE_HOSTS for h in hosts) or len(set(hosts)) != len(hosts):
        raise argparse.ArgumentTypeError("hosts must be a unique list of api, ws, ai")
    return hosts


def _stack(text: str) -> str:
    if not _STACK.fullmatch(text):
        raise argparse.ArgumentTypeError("not a stack name")
    return text


def _arn_option(text: str) -> tuple[str, str]:
    host, _, arn = text.partition("=")
    if host not in CERTIFICATE_HOSTS or _valid_arn(arn) is None:
        raise argparse.ArgumentTypeError("--arn needs host=<certificate ARN>")
    return host, arn


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "locate", "wait"):
        sub = commands.add_parser(name)
        sub.add_argument("--env", required=True)
        sub.add_argument("--hosts", required=True, type=_hosts)
        sub.add_argument("--region", default=DEFAULT_REGION)
        sub.add_argument("--profile")
        if name != "check":
            sub.add_argument("--stack", type=_stack)
            sub.add_argument("--web-domain", required=True)
    check = commands.choices["check"]
    check.add_argument("--github-output")
    check.add_argument("--summary-file")
    locate = commands.choices["locate"]
    locate.add_argument("--records-out", required=True)
    locate.add_argument("--arn", action="append", type=_arn_option, default=[])
    wait = commands.choices["wait"]
    wait.add_argument("--minutes", type=_minutes, default=DEFAULT_MINUTES)
    return parser


def default_api(region: str, profile: str | None) -> GateApi:
    return AwsGateApi(
        aws_cli.SsmCli(region, profile),
        aws_cli.CloudFormationCli(region, profile),
        aws_cli.AcmCli(region, profile),
    )


def main(
    argv: Sequence[str] | None = None,
    api: GateApi | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 1
    args.arn = dict(args.arn) if getattr(args, "arn", None) else {}
    try:
        edge_inputs.check_environment(args.env)
        if args.command != "check":
            edge_inputs.check_hosts(args.web_domain, [])
        if args.command == "wait" and not args.stack:
            raise GateError("wait needs --stack")
        gate = api if api is not None else default_api(args.region, args.profile)
        handler = {"check": cmd_check, "locate": cmd_locate, "wait": cmd_wait}[args.command]
        return handler(args, gate, sleep)
    except (GateError, edge_inputs.InputError, aws_cli.AwsError) as exc:
        print(f"::error::{exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
