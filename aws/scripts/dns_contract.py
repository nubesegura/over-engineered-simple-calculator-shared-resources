"""Builder of the DNS contract, schema version 1.

Pure functions from validated inputs (edge_inputs) to records, manifests and the full contract
document. The output is deterministic: records sorted by id, canonical JSON (sorted keys,
compact separators), SHA-256 per record kind. Nothing here reads the environment or calls AWS.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from typing import Any, cast

from edge_inputs import AliasInputs, Target, ValidationInput, host_label

SCHEMA_VERSION = 1
PRODUCER = "shared-resources"
VALIDATION_TTL = 300
MAX_PARAMETER_BYTES = 4096
KINDS = ("alias", "validation")

_SENSITIVE = re.compile(r"(?<![0-9])[0-9]{12}(?![0-9])|arn:|@", re.IGNORECASE)

Record = dict[str, Any]


class ContractError(ValueError):
    """A value must not enter the contract (account id, ARN, email) or a record is too large."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _walk_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _walk_strings(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _walk_strings(item)


def ensure_safe(value: Any, label: str) -> Any:
    """Refuse values that look like an account id, an ARN or an email."""
    for text in _walk_strings(value):
        if _SENSITIVE.search(text):
            raise ContractError(f"{label}: a value looks like an account id, ARN or email")
    return value


def _checked(value: Any, label: str) -> Any:
    """ensure_safe plus the size limit of one SSM Standard parameter."""
    ensure_safe(value, label)
    if len(canonical_json(value).encode("utf-8")) > MAX_PARAMETER_BYTES:
        raise ContractError(f"{label}: larger than {MAX_PARAMETER_BYTES} bytes")
    return value


def build_validation_records(entries: Iterable[ValidationInput]) -> list[Record]:
    """One permanent CNAME record per certificate validation entry."""
    records = [
        _checked(
            {
                "id": f"validation-{entry.host.split('.')[0]}",
                "kind": "validation",
                "name": entry.name,
                "type": "CNAME",
                "value": entry.value,
                "ttl": VALIDATION_TTL,
                "validates": entry.host,
                "permanent": True,
            },
            f"validation record of {entry.host}",
        )
        for entry in entries
    ]
    return sorted(records, key=lambda record: record["id"])


def _alias(target: Target) -> dict[str, Any]:
    return {
        "dns_name": target.dns_name.lower().rstrip("."),
        "hosted_zone_id": target.hosted_zone_id,
        "evaluate_target_health": False,
    }


def build_alias_records(inputs: AliasInputs) -> list[Record]:
    """Weighted `api` records per published backend and simple records for `ws` and `ai`."""
    records: list[Record] = [
        {
            "id": f"alias-api-{target.name}",
            "kind": "alias",
            "name": f"api.{inputs.web_domain}",
            "type": "A",
            "alias": _alias(target),
            "routing": "weighted",
            "set_identifier": target.name,
            "weight": weight,
        }
        for target, weight in inputs.weighted
    ]
    for target in (inputs.ws, inputs.ai):
        if target is not None:
            records.append(
                {
                    "id": f"alias-{target.name}",
                    "kind": "alias",
                    "name": f"{host_label(target.name)}.{inputs.web_domain}",
                    "type": "A",
                    "alias": _alias(target),
                    "routing": "simple",
                }
            )
    return sorted((_checked(r, f"alias record {r['id']}") for r in records), key=lambda r: r["id"])


def kind_hash(records: list[Record]) -> str:
    """SHA-256 of the canonical content of one kind, records in id order."""
    ordered = sorted(records, key=lambda record: record["id"])
    return hashlib.sha256(canonical_json(ordered).encode("utf-8")).hexdigest()


def build_manifest(
    kind: str, records: list[Record], env: str, web_domain: str, producer: str = PRODUCER
) -> Record:
    ordered = sorted(records, key=lambda record: record["id"])
    manifest: Record = {
        "schema_version": SCHEMA_VERSION,
        "producer": producer,
        "environment": env,
        "web_domain": web_domain,
        "kind": kind,
        "record_ids": [record["id"] for record in ordered],
        "sha256": kind_hash(ordered),
    }
    return cast(Record, _checked(manifest, f"manifest {kind}"))


def build_contract(
    env: str,
    web_domain: str,
    validations: Iterable[ValidationInput] | None,
    alias_inputs: AliasInputs | None,
) -> Record:
    """Full contract document for the summary and the artifact (kinds with inputs only)."""
    by_kind: dict[str, list[Record]] = {}
    if validations is not None:
        by_kind["validation"] = build_validation_records(validations)
    if alias_inputs is not None:
        by_kind["alias"] = build_alias_records(alias_inputs)
    manifests = {
        kind: build_manifest(kind, records, env, web_domain) for kind, records in by_kind.items()
    }
    document = {
        "schema_version": SCHEMA_VERSION,
        "producer": PRODUCER,
        "environment": env,
        "web_domain": web_domain,
        "manifests": manifests,
        "records": [record for kind in sorted(by_kind) for record in by_kind[kind]],
    }
    for text in (env, web_domain):
        _checked(text, "contract header")
    return document
