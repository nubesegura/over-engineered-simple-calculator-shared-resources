#!/usr/bin/env python3
"""Build, publish and compare the DNS contract kept in SSM Parameter Store.

Subcommands (all values come from files, flags and the environment; AWS only through aws_cli):
  build    offline: print the contract JSON built from --registry-file and --validations.
  publish  --kind validation|alias: write the records of that kind under
           /oecalc/<env>/dns-contract/records/<id>, the manifest last; only changed parameters are
           written and only stale ids of the same kind are deleted.
  diff     rebuild and compare with what is published (drift check).

Exit code 0 on success, 1 on any error (nothing is written when the registry cannot be read),
2 when `diff` finds a difference. Needs the weights API_WEIGHT_SLS|ECS|EKS|INSTANCE in the
environment.
Runs on Python 3.12 or newer (CI uses 3.14).
An empty registry fails the alias publish when aliases exist, unless ALLOW_EMPTY_ALIASES=true.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import dns_contract
import edge_inputs
from aws_cli import AwsError, AwsNotFoundError, SsmCli

DEFAULT_REGION = "us-east-2"
MAX_INPUT_BYTES = 65536
RECORD_PREFIX = {"validation": "validation-", "alias": "alias-"}
MANDATORY_TAGS = {
    "team-owner": "nube-segura",
    "project-name": "over-engineered-calculator",
    "app-name": "calc-shared",
    "repo-name": "over-engineered-simple-calculator-shared-resources",
}
CHANGED_MESSAGE = "contract changed, apply the DNS repository"


ALLOW_EMPTY_ALIASES = "ALLOW_EMPTY_ALIASES"


class PublishError(RuntimeError):
    """Publishing, reading the published contract or an output file failed."""


class ParameterStore(Protocol):
    def get_parameters_by_path(self, path: str) -> dict[str, str]: ...
    def create_parameter(self, name: str, value: str, tags: Mapping[str, str]) -> None: ...
    def update_parameter(self, name: str, value: str) -> None: ...
    def delete_parameter(self, name: str) -> None: ...


def base_path(env: str) -> str:
    return f"/{edge_inputs.CONTEXT}/{env}/dns-contract"


class GuardedStore:
    """Allows writes only to records and manifests of the contract path, never a pointer."""

    def __init__(self, store: ParameterStore, env: str) -> None:
        self._store = store
        self._allowed = re.compile(rf"{re.escape(base_path(env))}/(records|manifests)/[a-z0-9-]+")

    def _check(self, name: str) -> None:
        if not self._allowed.fullmatch(name) or name.endswith("-certificate-arn"):
            raise PublishError(f"refusing to change {name}: outside the DNS contract records")

    def get_parameters_by_path(self, path: str) -> dict[str, str]:
        return self._store.get_parameters_by_path(path)

    def create_parameter(self, name: str, value: str, tags: Mapping[str, str]) -> None:
        self._check(name)
        self._store.create_parameter(name, value, tags)

    def update_parameter(self, name: str, value: str) -> None:
        self._check(name)
        self._store.update_parameter(name, value)

    def delete_parameter(self, name: str) -> None:
        self._check(name)
        self._store.delete_parameter(name)


@dataclass
class Write:
    name: str
    value: str
    tag_id: str
    create: bool


@dataclass
class Plan:
    kind: str
    writes: list[Write] = field(default_factory=list)
    deletes: list[str] = field(default_factory=list)
    manifest: Write | None = None
    disappeared: list[str] = field(default_factory=list)

    def empty(self) -> bool:
        return not (self.writes or self.deletes or self.manifest)

    def names(self) -> list[str]:
        written = [w.name for w in self.writes] + ([self.manifest.name] if self.manifest else [])
        return sorted(written + self.deletes)


def read_json_file(path: str, label: str) -> Any:
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read(MAX_INPUT_BYTES + 1)
        if len(text) > MAX_INPUT_BYTES:
            raise edge_inputs.InputError(f"{label}: file larger than {MAX_INPUT_BYTES} bytes")
        return json.loads(text)
    except (OSError, ValueError, RecursionError) as exc:
        if isinstance(exc, edge_inputs.InputError):
            raise
        raise edge_inputs.InputError(f"{label}: cannot read {path} as JSON") from exc


def read_registry(store: ParameterStore, env: str) -> Mapping[str, str] | edge_inputs.ReadFailed:
    """The registry, an empty one when not found, READ_FAILED on any other error."""
    try:
        return store.get_parameters_by_path(edge_inputs.registry_path(env).rstrip("/"))
    except AwsNotFoundError:
        return {}
    except AwsError:
        return edge_inputs.READ_FAILED


def read_contract(store: ParameterStore, env: str) -> dict[str, str]:
    try:
        return store.get_parameters_by_path(base_path(env))
    except AwsNotFoundError:
        return {}
    except AwsError as exc:
        raise PublishError(f"cannot read the published contract {base_path(env)}/: {exc}") from exc


def tags_for(env: str, tag_id: str) -> dict[str, str]:
    name = f"ssmp-useast2-oecalc-dns-contract-{tag_id}-{env}"
    return {"Name": name, **MANDATORY_TAGS, "env-type": env}


def plan_kind(current: Mapping[str, str], env: str, kind: str, document: dict[str, Any]) -> Plan:
    """What must change in the store so that this kind equals the document."""
    base = base_path(env)
    plan = Plan(kind)
    desired = {
        f"{base}/records/{r['id']}": (r["id"], dns_contract.canonical_json(r))
        for r in document["records"]
        if r["kind"] == kind
    }
    for name, (record_id, value) in sorted(desired.items()):
        if current.get(name) != value:
            plan.writes.append(Write(name, value, record_id, name not in current))
    own = f"{base}/records/{RECORD_PREFIX[kind]}"
    plan.deletes = sorted(n for n in current if n.startswith(own) and n not in desired)
    manifest_name = f"{base}/manifests/{kind}"
    manifest_value = dns_contract.canonical_json(document["manifests"][kind])
    if current.get(manifest_name) != manifest_value:
        plan.manifest = Write(
            manifest_name, manifest_value, f"manifest-{kind}", manifest_name not in current
        )
    plan.disappeared = _disappeared_ids(current.get(manifest_name), document["manifests"][kind])
    return plan


def _disappeared_ids(previous_text: str | None, manifest: Mapping[str, Any]) -> list[str]:
    """Ids of the previous manifest that the new one no longer lists."""
    if previous_text is None:
        return []
    try:
        previous = json.loads(previous_text)["record_ids"]
    except (ValueError, KeyError, TypeError):
        return []
    if not isinstance(previous, list) or not all(isinstance(i, str) for i in previous):
        return []
    return sorted(set(previous) - set(manifest["record_ids"]))


def apply_plan(store: ParameterStore, env: str, plan: Plan) -> None:
    """Records first, stale ids next, the manifest last; the first failure stops the run."""
    for write in plan.writes:
        _put(store, env, write)
    for name in plan.deletes:
        with contextlib.suppress(_AlreadyGone):
            _delete(store, name)
    if plan.manifest:
        _put(store, env, plan.manifest)


class _AlreadyGone(Exception):  # noqa: N818 - control flow marker, never escapes apply_plan
    """The parameter to delete does not exist any more: the goal is reached."""


def _delete(store: ParameterStore, name: str) -> None:
    try:
        store.delete_parameter(name)
    except AwsNotFoundError as exc:
        raise _AlreadyGone(name) from exc
    except (AwsError, PublishError) as exc:
        raise PublishError(f"cannot write {name}: {exc}") from exc


def _guarded_call(name: str, call: Callable[..., None], *args: Any) -> None:
    try:
        call(*args)
    except (AwsError, PublishError) as exc:
        raise PublishError(f"cannot write {name}: {exc}") from exc


def _put(store: ParameterStore, env: str, write: Write) -> None:
    if write.create:
        _guarded_call(
            write.name, store.create_parameter, write.name, write.value, tags_for(env, write.tag_id)
        )
    else:
        _guarded_call(write.name, store.update_parameter, write.name, write.value)


def _parsed(name: str, value: str) -> dict[str, Any]:
    try:
        data = json.loads(value)
    except ValueError as exc:
        raise PublishError(f"unreadable contract parameter {name}") from exc
    if not isinstance(data, dict):
        raise PublishError(f"unexpected content in contract parameter {name}")
    return data


def _check_record(name: str, data: dict[str, Any]) -> None:
    texts = all(isinstance(data.get(k), str) for k in ("kind", "id", "name", "type"))
    target = data.get("value") if data.get("type") == "CNAME" else (data.get("alias") or {})
    ok = texts and (
        isinstance(target, str)
        or (isinstance(target, dict) and isinstance(target.get("dns_name"), str))
    )
    if not ok:
        raise PublishError(f"unexpected content in contract parameter {name}")


def _check_manifest(name: str, data: dict[str, Any]) -> None:
    ids = data.get("record_ids")
    if not (
        isinstance(ids, list)
        and all(isinstance(i, str) for i in ids)
        and isinstance(data.get("sha256"), str)
    ):
        raise PublishError(f"unexpected content in contract parameter {name}")


def published_contract(current: Mapping[str, str], env: str, web_domain: str) -> dict[str, Any]:
    """The contract as it is in the store; foreign content is a PublishError naming the path."""
    base = base_path(env)
    manifests: dict[str, Any] = {}
    records: list[Any] = []
    for name, value in sorted(current.items()):
        if name.startswith(f"{base}/manifests/"):
            data = _parsed(name, value)
            _check_manifest(name, data)
            manifests[name.rsplit("/", 1)[1]] = data
        elif name.startswith(f"{base}/records/"):
            data = _parsed(name, value)
            _check_record(name, data)
            records.append(data)
    return {
        "schema_version": dns_contract.SCHEMA_VERSION,
        "producer": dns_contract.PRODUCER,
        "environment": env,
        "web_domain": web_domain,
        "manifests": manifests,
        "records": sorted(records, key=lambda r: (r["kind"], r["id"])),
    }


def render_summary(
    published: Mapping[str, Any], changed: Sequence[str], warnings: Sequence[str]
) -> str:
    lines = [
        f"### DNS contract ({published['environment']})",
        "",
        "| kind | name | type | value or alias target | weight |",
        "|---|---|---|---|---|",
    ]
    for record in published["records"]:
        target = record["value"] if record["type"] == "CNAME" else record["alias"]["dns_name"]
        weight = str(record.get("weight", ""))
        lines.append(
            f"| {record['kind']} | {record['name']} | {record['type']} | {target} | {weight} |"
        )
    lines += ["", "| manifest | records | sha256 |", "|---|---|---|"]
    for kind, manifest in sorted(published["manifests"].items()):
        lines.append(f"| {kind} | {len(manifest['record_ids'])} | {manifest['sha256']} |")
    lines.append("")
    lines += [f"**{CHANGED_MESSAGE}** ({kind})" for kind in changed]
    lines += [f"WARNING: {warning}" for warning in warnings]
    return "\n".join(lines) + "\n"


def _write_file(path: str, text: str, mode: str) -> None:
    dns_contract.ensure_safe(text, path)
    try:
        with open(path, mode, encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except OSError as exc:
        raise PublishError(f"cannot write {path}") from exc


def _alias_document(
    args: argparse.Namespace, raw_registry: Any, environ: Mapping[str, Any]
) -> dict[str, Any]:
    inputs = edge_inputs.resolve_alias_inputs(
        args.env, args.web_domain, raw_registry, environ, args.ws, args.ai
    )
    return dns_contract.build_contract(args.env, args.web_domain, None, inputs)


def _validation_document(args: argparse.Namespace) -> dict[str, Any]:
    entries = edge_inputs.resolve_validation_inputs(
        args.web_domain, _list(read_json_file(args.validations, "validations"))
    )
    return dns_contract.build_contract(args.env, args.web_domain, entries, None)


def _list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise edge_inputs.InputError("validations: the file must hold a JSON list")
    return value


def cmd_build(args: argparse.Namespace, environ: Mapping[str, Any]) -> int:
    if not (args.registry_file or args.validations):
        raise edge_inputs.InputError("build needs --registry-file and/or --validations")
    entries = None
    alias_inputs = None
    if args.validations:
        entries = edge_inputs.resolve_validation_inputs(
            args.web_domain, _list(read_json_file(args.validations, "validations"))
        )
    if args.registry_file:
        raw = read_json_file(args.registry_file, "registry")
        if not isinstance(raw, dict):
            raise edge_inputs.InputError("registry: the file must hold a JSON object")
        alias_inputs = edge_inputs.resolve_alias_inputs(
            args.env, args.web_domain, raw, environ, args.ws, args.ai
        )
    document = dns_contract.build_contract(args.env, args.web_domain, entries, alias_inputs)
    print(dns_contract.canonical_json(document))
    return 0


def _document_for(
    args: argparse.Namespace, kind: str, store: ParameterStore, environ: Mapping[str, Any]
) -> dict[str, Any]:
    if kind == "alias":
        return _alias_document(args, read_registry(store, args.env), environ)
    if not args.validations:
        raise edge_inputs.InputError("publishing the validation kind needs --validations")
    return _validation_document(args)


def _refuse_empty_aliases(
    kind: str, document: Mapping[str, Any], plan: Plan, environ: Mapping[str, Any]
) -> None:
    """An empty registry must not silently remove published aliases (opt in by variable)."""
    if kind != "alias" or document["manifests"]["alias"]["record_ids"] or not plan.disappeared:
        return
    if str(environ.get(ALLOW_EMPTY_ALIASES) or "") == "true":
        return
    raise PublishError(
        f"the backend registry is empty but {len(plan.disappeared)} alias record(s) are published: "
        f"nothing was written; set {ALLOW_EMPTY_ALIASES}=true to remove them"
    )


def cmd_publish(args: argparse.Namespace, store: ParameterStore, environ: Mapping[str, Any]) -> int:
    document = _document_for(args, args.kind, store, environ)
    current = read_contract(store, args.env)
    published_contract(current, args.env, args.web_domain)
    plan = plan_kind(current, args.env, args.kind, document)
    _refuse_empty_aliases(args.kind, document, plan, environ)
    apply_plan(store, args.env, plan)
    warnings = [f"record {i} of the previous manifest disappeared" for i in plan.disappeared]
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    published = published_contract(read_contract(store, args.env), args.env, args.web_domain)
    if args.artifact:
        _write_file(args.artifact, dns_contract.canonical_json(published) + "\n", "w")
    if args.summary:
        text = render_summary(published, [args.kind] if plan.manifest else [], warnings)
        _write_file(args.summary, text, "a")
    changed = len(plan.writes) + len(plan.deletes) + (1 if plan.manifest else 0)
    print(f"{args.kind}: {changed} parameter(s) changed under {base_path(args.env)}/")
    return 0


def cmd_diff(args: argparse.Namespace, store: ParameterStore, environ: Mapping[str, Any]) -> int:
    current = read_contract(store, args.env)
    documents = {"alias": _document_for(args, "alias", store, environ)}
    if args.validations:
        documents["validation"] = _document_for(args, "validation", store, environ)
    differences = sorted(
        name
        for kind, document in documents.items()
        for name in plan_kind(current, args.env, kind, document).names()
    )
    for name in differences:
        print(f"differs: {name}")
    return 2 if differences else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "publish", "diff"):
        command = sub.add_parser(name)
        command.add_argument("--env", required=True)
        command.add_argument("--web-domain", required=True)
        command.add_argument("--ws", action="store_true", help="the ws switch is on")
        command.add_argument("--ai", action="store_true", help="the ai switch is on")
        command.add_argument("--validations", help="JSON list of host, name and value")
        if name == "build":
            command.add_argument("--registry-file", help="JSON object of registry parameters")
        else:
            command.add_argument("--region", default=DEFAULT_REGION)
            command.add_argument("--profile")
        if name == "publish":
            command.add_argument("--kind", choices=sorted(RECORD_PREFIX), required=True)
            command.add_argument("--summary", help="Markdown file the table is appended to")
            command.add_argument("--artifact", help="file the contract JSON is written to")
    return parser


def main(
    argv: Sequence[str] | None = None,
    store: ParameterStore | None = None,
    environ: Mapping[str, Any] | None = None,
) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 1
    environment = os.environ if environ is None else environ
    try:
        edge_inputs.check_environment(args.env)
        if args.command == "build":
            return cmd_build(args, environment)
        backend = store if store is not None else SsmCli(args.region, args.profile)
        guarded = GuardedStore(backend, args.env)
        if args.command == "publish":
            return cmd_publish(args, guarded, environment)
        return cmd_diff(args, guarded, environment)
    except (edge_inputs.InputError, dns_contract.ContractError, PublishError, AwsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
