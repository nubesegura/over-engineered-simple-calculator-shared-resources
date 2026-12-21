"""Inputs of the DNS contract: backend registry, weights, switches and value checks.

Pure functions, no AWS call and no environment access: the callers pass the registry read
result (a mapping of parameter name to value, or READ_FAILED), the variables and the switches.
Every error names the source parameter or variable and never echoes a value.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

CONTEXT = "oecalc"
WEIGHTED_BACKENDS = ("ecs", "eks", "instance", "sls")
SIMPLE_HOSTS = ("ai", "ws")
NOT_PUBLISHED = "none"
MAX_WEIGHT = 255
VALIDATION_VALUE_SUFFIX = ".acm-validations.aws"

_ZONE_ID = re.compile(r"Z[A-Z0-9]+")
_WEIGHT = re.compile(r"[0-9]{1,3}")
_ENVIRONMENT = re.compile(r"[a-z][a-z0-9]{1,15}")
_DOMAIN = re.compile(r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
CERTIFICATE_HOSTS = ("ai", "api", "ws")
# DNS label of a host when it differs from its name (the name keeps the SSM paths, pointers and
# logical ids; the DNS label is what users and the backends see). Dev moved ws.* to wss.*
# (2026-12-17).
HOST_LABELS = {"ws": "wss"}
# Logical id of the certificate resource in certificates.yaml when it is not <Host>Certificate.
CERTIFICATE_LOGICAL_IDS = {"ws": "WssCertificate"}


def host_label(host: str) -> str:
    return HOST_LABELS.get(host, host)


class InputError(ValueError):
    """An input is missing, malformed or unsafe: the run stops before any AWS write."""


class ReadFailed:
    """Marker for a registry read that failed with any error other than "not found"."""

    def __repr__(self) -> str:
        return "READ_FAILED"


READ_FAILED = ReadFailed()


@dataclass(frozen=True)
class Target:
    """A published backend target: where the alias record points."""

    name: str
    dns_name: str
    hosted_zone_id: str


@dataclass(frozen=True)
class AliasInputs:
    """Validated inputs of the alias records."""

    env: str
    web_domain: str
    weighted: tuple[tuple[Target, int], ...]
    ws: Target | None
    ai: Target | None


@dataclass(frozen=True)
class ValidationInput:
    """One certificate validation CNAME as ACM reports it, normalised."""

    host: str
    name: str
    value: str


def registry_path(env: str) -> str:
    return f"/{CONTEXT}/{env}/api-backends/"


def check_environment(env: str) -> None:
    """The environment name goes into SSM paths: lowercase letters and digits only."""
    if not _ENVIRONMENT.fullmatch(env):
        raise InputError("the environment name must be 2-16 lowercase letters or digits")


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _published(value: str) -> bool:
    return value not in ("", NOT_PUBLISHED)


def normalise_registry(raw: Mapping[str, str] | ReadFailed, env: str) -> dict[str, Target]:
    """Turn the registry read result into the published targets by backend name."""
    if isinstance(raw, ReadFailed):
        raise InputError(f"the backend registry {registry_path(env)} could not be read")
    targets: dict[str, Target] = {}
    for name in (*WEIGHTED_BACKENDS, *SIMPLE_HOSTS):
        dns_key = f"{registry_path(env)}{name}/dns-name"
        zone_key = f"{registry_path(env)}{name}/hosted-zone-id"
        dns_name = _clean(raw.get(dns_key))
        zone_id = _clean(raw.get(zone_key))
        if not (_published(dns_name) and _published(zone_id)):
            continue
        if "." not in dns_name:
            raise InputError(f"{dns_key}: a DNS name must contain a dot")
        if not _ZONE_ID.fullmatch(zone_id):
            raise InputError(f"{zone_key}: a hosted zone id is Z followed by capitals or digits")
        targets[name] = Target(name, dns_name, zone_id)
    return targets


def _weight(environ: Mapping[str, Any], backend: str) -> int:
    variable = f"API_WEIGHT_{backend.upper()}"
    text = str(environ.get(variable) or "")
    if text == "":
        return 0
    if not _WEIGHT.fullmatch(text) or int(text) > MAX_WEIGHT:
        raise InputError(f"{variable}: the weight must be an integer from 0 to {MAX_WEIGHT}")
    return int(text)


def weighted_targets(
    targets: Mapping[str, Target], environ: Mapping[str, Any]
) -> list[tuple[Target, int]]:
    """Published weighted backends with their weights, in name order."""
    weights = {backend: _weight(environ, backend) for backend in WEIGHTED_BACKENDS}
    published = [(targets[b], weights[b]) for b in WEIGHTED_BACKENDS if b in targets]
    if published and all(weight == 0 for _, weight in published):
        raise InputError(
            "every published backend has weight 0: set at least one API_WEIGHT_* variable"
        )
    return published


def check_hosts(web_domain: str, hosts: Iterable[str]) -> None:
    """String check: every host is lowercase, has no trailing dot and ends with the web domain."""
    if not _DOMAIN.fullmatch(web_domain):
        raise InputError(
            "the web domain must be lowercase DNS labels with a dot and no trailing dot"
        )
    for host in hosts:
        if host != host.lower() or not host.endswith(f".{web_domain}"):
            raise InputError(f"host {host} is not a subdomain of the web domain")


def resolve_alias_inputs(
    env: str,
    web_domain: str,
    raw_registry: Mapping[str, str] | ReadFailed,
    environ: Mapping[str, Any],
    ws_enabled: bool,
    ai_enabled: bool,
) -> AliasInputs:
    """Validate everything the alias records need; raises InputError before any write."""
    targets = normalise_registry(raw_registry, env)
    weighted = weighted_targets(targets, environ)
    ws = targets.get("ws") if ws_enabled else None
    ai = targets.get("ai") if ai_enabled else None
    hosts = ["api", *(["ws"] if ws else []), *(["ai"] if ai else [])]
    check_hosts(web_domain, [f"{label}.{web_domain}" for label in hosts])
    return AliasInputs(env, web_domain, tuple(weighted), ws, ai)


def _strip_dot(text: str) -> str:
    return text.strip().lower().rstrip(".")


def resolve_validation_inputs(web_domain: str, entries: Iterable[Any]) -> list[ValidationInput]:
    """Normalise and check the validation records reported for the certificates."""
    check_hosts(web_domain, [])
    resolved: list[ValidationInput] = []
    for entry in entries:
        if len(resolved) >= len(CERTIFICATE_HOSTS):
            raise InputError("more validation entries than certificate hosts")
        if not isinstance(entry, Mapping) or not all(
            isinstance(entry.get(key), str) for key in ("host", "name", "value")
        ):
            raise InputError("a validation entry needs the text fields host, name and value")
        host = entry["host"]
        check_hosts(web_domain, [host])
        if host.removesuffix(f".{web_domain}") not in {host_label(h) for h in CERTIFICATE_HOSTS}:
            raise InputError(f"host {host} is not one of the certificate hosts")
        if any(item.host == host for item in resolved):
            raise InputError(f"validation record of {host} appears twice")
        name = _strip_dot(entry["name"])
        value = _strip_dot(entry["value"])
        if not name.startswith("_") or not name.endswith(f".{host}"):
            raise InputError(f"validation record of {host}: the name must be _<token>.{host}")
        if not value.endswith(VALIDATION_VALUE_SUFFIX):
            raise InputError(f"validation record of {host}: unexpected value target")
        resolved.append(ValidationInput(host, name, value))
    if not resolved:
        raise InputError("no validation entries: refusing to publish an empty validation set")
    return resolved
