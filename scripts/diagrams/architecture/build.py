"""Builds docs/architecture-scenarios.html.

Sources: scenes.py, stacks.py, layout.py, icons/ and engine.html.

Usage (from the repository root):
    python scripts/diagrams/architecture/build.py            write the page
    python scripts/diagrams/architecture/build.py --check    exit 1 when the committed page is not
                                                             what the sources give
    python scripts/diagrams/architecture/build.py --out FILE write the page somewhere else

Before writing, the data is checked against the real CloudFormation templates: every resource of
aws/cloudformation/certificates.yaml, template.yaml and the nested templates of the root
(Fn::ForEach expanded with the parameter files) must have one row in stacks.py (and no row may
name a resource that does not exist), every condition needs a plain explanation, no template may
have an Export or an Fn::ImportValue, a nested output passed by the root must be drawn, the SSM
pointers drawn in the Stacks scene are read from the templates and the registry names from
aws/scripts/edge_inputs.py, and the scenes must be consistent (nodes and edges of the scene, at
most 14 nodes and 9 steps, box texts that fit, known icons, no private data). Needs PyYAML
(python3 -m pip install pyyaml when it is missing).
"""

from __future__ import annotations

import argparse
import ast
import base64
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from layout import NODE, SIZE, ZONES
from scenes import EDGES, NODES, SCENES
from stacks import CONDITIONS, NESTED, OTHER, RESOURCES, STACKS

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PAGE = REPO / "docs" / "architecture-scenarios.html"
AS_OF = "2026-12-08"
SOURCES = (
    "aws/cloudformation/ (certificates.yaml, template.yaml, nested/, parameters/, "
    "PARITY-REPORT.md), aws/terraform/ (modules certificates and api-hostname, units "
    "edge/certificates and edge/api-hostname), .github/workflows/*.yml, "
    ".github/actions/front-checks, aws/scripts/ (cert_gate, contract_publisher, "
    "changeset_guard, edge_inputs, plan_guard, post_destroy_check), README.md, "
    "docs/architecture.md, docs/dns-contract.md, docs/migrations/ (working tree of the spec "
    "006 branch)"
)
LIMITS = {"nodes": 14, "steps": 9, "title": 18}
PRIVACY = (
    (r"(?<!\d)\d{12}(?!\d)", "12-digit number"),
    (r"[\w.+-]+@[\w-]+\.\w{2,}", "email"),
    (r"arn:aws[\w-]*:[\w-]*:[\w-]*:\d+", "ARN with an account"),
)
KINDS = {
    "call": "synchronous call",
    "event": "event, trust or SSM contract",
    "data": "data, alias or metric",
    "control": "control plane or deployment",
    "alert": "alert or deny",
}
ICON_BY_TYPE = {
    "AWS::CertificateManager::Certificate": "certificate-manager",
    "AWS::SSM::Parameter": "ssm-parameter-store",
    "AWS::SNS::Topic": "sns-topic",
    "AWS::SNS::TopicPolicy": "sns-topic",
    "AWS::SNS::Subscription": "sns-email-notification",
    "AWS::CloudWatch::Alarm": "cw-alarm",
    "AWS::CloudFormation::Stack": "cfn-stack",
}
GROUP_BY_SERVICE = {
    "CertificateManager": "Certificate Manager",
    "SSM": "Systems Manager Parameter Store",
    "SNS": "SNS",
    "CloudWatch": "CloudWatch alarms",
    "CloudFormation": "CloudFormation nested stacks",
}
NAME_KEYS = ("Name", "TopicName", "AlarmName")
EDGE_INPUTS = "aws/scripts/edge_inputs.py"


# ---------------------------------------------------------------- template
class CfnLoader(yaml.SafeLoader):
    """Safe loader that keeps the CloudFormation short tags as {"Fn::X": value}."""


def _tag(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Any:
    name = "Ref" if suffix == "Ref" else f"Fn::{suffix}"
    if isinstance(node, yaml.ScalarNode):
        value: Any = loader.construct_scalar(node)
        if suffix == "GetAtt":
            value = str(value).split(".", 1)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)  # type: ignore[arg-type]
    return {name: value}


CfnLoader.add_multi_constructor("!", _tag)


def _substitute(x: Any, var: str, value: str) -> Any:
    """Replaces ${var} in strings and {"Ref": var} by value (the Fn::ForEach loop variable)."""
    if isinstance(x, dict):
        if x == {"Ref": var}:
            return value
        return {_substitute(k, var, value): _substitute(v, var, value) for k, v in x.items()}
    if isinstance(x, list):
        return [_substitute(v, var, value) for v in x]
    if isinstance(x, str):
        return x.replace("${" + var + "}", value)
    return x


def expand(resources: dict[str, Any], params: dict[str, str], err: list[str]) -> dict[str, Any]:
    """Resources after Fn::ForEach (AWS::LanguageExtensions).

    The collection of each loop is taken from the parameter values.
    """
    out: dict[str, Any] = {}
    for key, body in resources.items():
        if not key.startswith("Fn::ForEach::"):
            out[key] = body
            continue
        var, coll, frag = body
        if isinstance(coll, dict) and "Ref" in coll:
            raw = params.get(coll["Ref"])
            if raw is None:
                err.append(f"{key}: parameter {coll['Ref']} has no value in the parameter files")
                continue
            items = [s.strip() for s in raw.split(",")]
        elif isinstance(coll, list):
            items = [str(s) for s in coll]
        else:
            err.append(f"{key}: collection {coll} not understood; extend expand() in build.py")
            continue
        for item in items:
            for tkey, tbody in frag.items():
                out[tkey.replace("${" + var + "}", item)] = _substitute(tbody, var, item)
    return out


def load_template(repo: Path, path: str) -> dict[str, Any]:
    text = (repo / path).read_text(encoding="utf-8")
    return yaml.load(text, Loader=CfnLoader)  # noqa: S506 - CfnLoader is a SafeLoader


def param_values(repo: Path, files: dict[str, str]) -> dict[str, dict[str, str]]:
    values: dict[str, dict[str, str]] = {}
    for env, path in files.items():
        raw = json.loads((repo / path).read_text(encoding="utf-8"))
        values[env] = {p["ParameterKey"]: p["ParameterValue"] for p in raw}
    return values


def read_stacks(repo: Path, err: list[str]) -> list[dict[str, Any]]:
    """Every stack of the table: the two deployed stacks and the nested stacks of the root.

    Each record: key (stack id, or the logical id of a nested stack in the root), template
    path, parsed template, resources (Fn::ForEach expanded with the dev values), dev values
    used for the names, the
    condition of the nested stack resource (if any) and the root record for nested stacks.
    """
    out: list[dict[str, Any]] = []
    for st in STACKS:
        template = load_template(repo, st["template"])
        if st["name"] not in (repo / st["template"]).read_text(encoding="utf-8"):
            err.append(
                f"stack name {st['name']} is not in {st['template']}: update STACKS in stacks.py"
            )
        defaults = {k: str(v.get("Default", "")) for k, v in template.get("Parameters", {}).items()}
        values = param_values(repo, st["params"])
        expanded = {
            env: expand(template.get("Resources", {}), {**defaults, **v}, err)
            for env, v in values.items()
        }
        if set(expanded["dev"]) != set(expanded["prod"]):
            err.append(
                f"{st['template']}: Fn::ForEach gives different resources in dev and prod: "
                f"{sorted(set(expanded['dev']) ^ set(expanded['prod']))}"
            )
        root = {
            "key": st["id"],
            "def": st,
            "path": st["template"],
            "template": template,
            "resources": expanded["dev"],
            "values": {**defaults, **values["dev"]},
            "cond": None,
        }
        out.append(root)
        for logical, body in expanded["dev"].items():
            if body["Type"] != "AWS::CloudFormation::Stack":
                continue
            props = body.get("Properties", {}) or {}
            path = str(Path(st["template"]).parent / props["TemplateURL"])
            if not (repo / path).is_file():
                err.append(f"{logical}: nested template {path} missing")
                continue
            child = load_template(repo, path)
            literal = {
                k: v for k, v in (props.get("Parameters") or {}).items() if isinstance(v, str)
            }
            cdefaults = {
                k: str(v.get("Default", "")) for k, v in child.get("Parameters", {}).items()
            }
            out.append(
                {
                    "key": logical,
                    "path": path,
                    "template": child,
                    "resources": expand(child.get("Resources", {}), {**cdefaults, **literal}, err),
                    "values": {**cdefaults, **root["values"], **literal},
                    "cond": body.get("Condition"),
                    "root": root,
                }
            )
    return out


def walk_keys(x: Any, key: str) -> list[Any]:
    found: list[Any] = []
    if isinstance(x, dict):
        for k, v in x.items():
            if k == key:
                found.append(v)
            found += walk_keys(v, key)
    elif isinstance(x, list):
        for v in x:
            found += walk_keys(v, key)
    return found


def resource_name(props: dict[str, Any], values: dict[str, str]) -> str:
    """Deployed name with <env> and <web domain>.

    "" when CloudFormation or the service chooses the name.
    """
    raw: Any = None
    for key in NAME_KEYS:
        if key in props:
            raw = props[key]
            break
    if raw is None:
        tags = props.get("Tags")
        if isinstance(tags, list):
            raw = next(
                (t.get("Value") for t in tags if isinstance(t, dict) and t.get("Key") == "Name"),
                None,
            )
        elif isinstance(tags, dict):
            raw = tags.get("Name")
    if isinstance(raw, dict) and isinstance(raw.get("Fn::Sub"), str):
        raw = raw["Fn::Sub"]
    if not isinstance(raw, str):
        return ""
    subs = {k: values[k] for k in ("StrippedRegion", "Context", "HostLabel") if k in values}
    subs |= {
        "EnvironmentType": "<env>",
        "WebDomainName": "<web domain>",
        "AWS::AccountId": "<account-id>",
    }
    name = re.sub(r"\$\{([^}]+)\}", lambda m: subs.get(m.group(1), m.group(0)), raw)
    return "" if "${" in name else name


def registry_names(repo: Path, err: list[str]) -> list[str]:
    """Backend names the contract builder reads under api-backends/ (aws/scripts/edge_inputs.py)."""
    tree = ast.parse((repo / EDGE_INPUTS).read_text(encoding="utf-8"))
    found: dict[str, list[str]] = {}
    for item in tree.body:
        if isinstance(item, ast.Assign) and isinstance(item.value, ast.Tuple):
            for target in item.targets:
                if isinstance(target, ast.Name) and target.id in (
                    "WEIGHTED_BACKENDS",
                    "SIMPLE_HOSTS",
                ):
                    found[target.id] = [ast.literal_eval(e) for e in item.value.elts]
    if len(found) != 2:
        err.append(f"{EDGE_INPUTS}: WEIGHTED_BACKENDS or SIMPLE_HOSTS not found; update build.py")
    return sorted(n for v in found.values() for n in v)


# ---------------------------------------------------------------- stacks scene and table
def build_stacks(
    repo: Path, stacks: list[dict[str, Any]], edges: dict[str, Any], err: list[str]
) -> tuple[dict[str, list[str]], list[dict[str, Any]]]:
    """Checks the contracts drawn in the Stacks scene and builds the STACKS table.

    Returns the names to write into the Stacks scene steps (fill: pointers | registry) and
    the table.
    """
    for rec in stacks:
        t = rec["template"]
        exports = [
            k for k, o in t.get("Outputs", {}).items() if isinstance(o, dict) and "Export" in o
        ]
        imports = walk_keys(t, "Fn::ImportValue")
        if exports or imports:
            err.append(
                f"{rec['path']} now has exports {exports} or imports {imports}: "
                "draw them in the Stacks scene"
            )
    labels = {e.get("label") for e in edges.values() if e["scene"] == "stacks"}
    for rec in stacks:
        for ref in walk_keys(rec["template"], "Fn::GetAtt"):
            if isinstance(ref, list) and len(ref) == 2 and str(ref[1]).startswith("Outputs."):
                output = str(ref[1]).split(".", 1)[1]
                if output not in labels:
                    err.append(
                        f"{rec['path']} passes the nested output {output}: "
                        "draw it as an edge label in the Stacks scene"
                    )

    # SSM pointers written by the templates and registry names read by the contract builder.
    written: dict[str, str] = {}
    for rec in stacks:
        for body in rec["resources"].values():
            if body["Type"] == "AWS::SSM::Parameter":
                name = resource_name(body["Properties"], rec["values"])
                written[name.rsplit("/", 1)[-1]] = name
    registry = registry_names(repo, err)
    drawn_p = sorted(w for o in OTHER.values() for w in o["pointers"])
    drawn_r = sorted(r for o in OTHER.values() for r in o["registry"])
    if drawn_p != sorted(written):
        err.append(f"stacks.py OTHER pointers {drawn_p} but the templates write {sorted(written)}")
    if drawn_r != registry:
        err.append(f"stacks.py OTHER registry {drawn_r} but {EDGE_INPUTS} reads {registry}")
    fill = {
        "pointers": [
            " Written by the certificates template: "
            + ", ".join(written[k] for k in sorted(written))
            + "."
        ],
        "registry": [
            " Names read by the contract builder ("
            + EDGE_INPUTS
            + "): "
            + ", ".join(registry)
            + "."
        ],
    }

    table: list[dict[str, Any]] = []
    used_conditions: set[str] = set()
    for rec in stacks:
        key = rec["key"]
        described = RESOURCES.get(key, {})
        res = rec["resources"]
        missing, extra = sorted(set(res) - set(described)), sorted(set(described) - set(res))
        if missing:
            err.append(
                f"stacks.py RESOURCES[{key}] lacks {missing}: "
                f"describe every resource of {rec['path']}"
            )
        if extra:
            err.append(
                f"stacks.py RESOURCES[{key}] names resources that are not in {rec['path']}: {extra}"
            )
        rows: list[dict[str, Any]] = []
        for logical, body in res.items():
            if logical not in described:
                continue
            rtype = body["Type"]
            desc, where = described[logical]
            for cond in (body.get("Condition"), rec["cond"]):
                if not cond:
                    continue
                used_conditions.add(cond)
                if cond not in CONDITIONS:
                    err.append(
                        f"{key}.{logical}: condition {cond} has no line in stacks.py CONDITIONS"
                    )
                else:
                    desc = f"{desc} {CONDITIONS[cond]}"
            icon = ICON_BY_TYPE.get(rtype)
            if not icon:
                err.append(f"{key}.{logical}: no icon for type {rtype}; add it to ICON_BY_TYPE")
                continue
            service = rtype.split("::")[1]
            row: dict[str, Any] = {
                "group": GROUP_BY_SERVICE.get(service, service),
                "icon": icon,
                "logical": logical,
                "type": rtype,
                "desc": desc,
            }
            name = resource_name(body.get("Properties", {}) or {}, rec["values"])
            if name:
                row["name"] = name
            if where:
                row["node"] = where
            rows.append(row)
        order = list(dict.fromkeys(r["group"] for r in rows))
        rows.sort(key=lambda r: order.index(r["group"]))
        if "root" in rec:
            if key not in NESTED:
                err.append(f"stacks.py NESTED lacks the nested stack {key}")
                continue
            desc, node = NESTED[key]
            if rec["cond"] and rec["cond"] in CONDITIONS:
                desc = f"{desc} {CONDITIONS[rec['cond']]}"
            entry = {
                "id": f"stk-{key.lower()}",
                "title": f"{key} (nested)",
                "name": f"{rec['root']['def']['name']}-{key}-<generated>",
                "desc": desc + " Name generated by CloudFormation.",
                "node": node,
            }
        else:
            d = rec["def"]
            entry = {
                "id": d["id"],
                "title": d["title"],
                "name": d["name"],
                "desc": d["desc"],
                "node": d["node"],
            }
        table.append(
            {
                "id": entry["id"],
                "title": entry["title"],
                "tool": "CFN",
                "icon": "cfn-stack",
                "name": entry["name"],
                "desc": entry["desc"],
                "node": entry["node"],
                "scene": "stacks",
                "resources": rows,
            }
        )
    unused = sorted(set(CONDITIONS) - used_conditions)
    if unused:
        err.append(f"stacks.py CONDITIONS explains conditions no resource uses: {unused}")
    nested_extra = sorted(set(NESTED) - {r["key"] for r in stacks if "root" in r})
    if nested_extra:
        err.append(
            f"stacks.py NESTED names nested stacks that the root does not have: {nested_extra}"
        )
    return fill, table


# ---------------------------------------------------------------- scenes
def check_and_states(
    nodes: dict[str, Any],
    edges: dict[str, Any],
    scenes: list[dict[str, Any]],
    table: list[dict[str, Any]],
    err: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Validates the scenes; returns STATES and the SCENES of the page (without build-only keys)."""
    zones = {z["id"] for z in ZONES}
    for nid, n in nodes.items():
        w = n.get("w", NODE[0])
        room = w - (58 if n.get("icon") else 20)
        if len(n["title"]) > LIMITS["title"] or len(n["title"]) * 7.8 > room:
            err.append(
                f"node {nid}: title '{n['title']}' does not fit a {w} wide box; "
                "shorten it or widen the box"
            )
        for line in str(n.get("sub", "")).split("\n"):
            if len(line) * 6.6 > room:
                err.append(f"node {nid}: sub '{line}' does not fit a {w} wide box")
        if n.get("zone") and n["zone"] not in zones:
            err.append(f"node {nid}: unknown zone {n['zone']}")
        if not n.get("detail"):
            err.append(f"node {nid}: detail missing")
    for eid, e in edges.items():
        for end in ("from", "to"):
            if e[end] not in nodes:
                err.append(f"edge {eid}: {end} {e[end]} is not a node")
            elif nodes[e[end]]["scene"] != e["scene"]:
                err.append(f"edge {eid}: {end} {e[end]} belongs to another scene")
        if e["kind"] not in KINDS:
            err.append(f"edge {eid}: unknown kind {e['kind']}")
    states: dict[str, Any] = {}
    out: list[dict[str, Any]] = []
    ids = [s["id"] for s in scenes]
    if len(set(ids)) != len(ids):
        err.append(f"duplicate scene ids: {ids}")
    for sc in scenes:
        sid = sc["id"]
        mine_n = {k for k, n in nodes.items() if n["scene"] == sid}
        mine_e = {k for k, e in edges.items() if e["scene"] == sid}
        if len(sc["steps"]) > LIMITS["steps"]:
            err.append(f"scene {sid}: {len(sc['steps'])} steps (limit {LIMITS['steps']})")
        if len(mine_n) > LIMITS["nodes"]:
            err.append(f"scene {sid}: {len(mine_n)} nodes (limit {LIMITS['nodes']})")
        start: dict[str, Any] = {
            "nodes": {k: {"mode": "hidden"} for k in nodes if k not in mine_n},
            "edges": {k: "off" for k in edges if k not in mine_e or k in sc["late"]},
            "labels": {},
        }
        for k, v in sc["startDelta"].get("nodes", {}).items():
            start["nodes"][k] = {**start["nodes"].get(k, {}), **v}
        start["edges"].update(sc["startDelta"].get("edges", {}))
        states[sid] = start
        used: set[str] = set()
        for i, st in enumerate(sc["steps"]):
            tag = f"scene {sid} step {i + 1}"
            refs_n = set(st.get("nodes", {})) | set(st.get("pulse", [])) | set(st.get("alarm", []))
            refs_e = set(st.get("edges", {})) | set(st.get("labels", {}))
            for item in st.get("flow", []):
                for raw in item if isinstance(item, list) else [item]:
                    refs_e.add(raw.lstrip("~!"))
            for k in refs_n - mine_n:
                err.append(f"{tag}: node {k} is not a node of this scene")
            for k in refs_e - mine_e:
                err.append(f"{tag}: edge {k} is not an edge of this scene")
            used |= refs_e
            if not st.get("title") or not st.get("text"):
                err.append(f"{tag}: title and text are required")
        for k in sorted(mine_e - used):
            err.append(f"scene {sid}: edge {k} is never used by a step")
        out.append(
            {k: v for k, v in sc.items() if k not in ("late", "startDelta")} | {"start": sid}
        )
    first_scene: dict[str, str] = {}
    for sc in scenes:
        for k, n in nodes.items():
            if n["scene"] == sc["id"]:
                first_scene.setdefault(k, sc["id"])
    for st in table:
        for r in st["resources"]:
            if r.get("node"):
                if r["node"] not in nodes:
                    err.append(f"table {st['id']}.{r['logical']}: node {r['node']} does not exist")
                else:
                    r["scene"] = first_scene[r["node"]]
            elif r.get("zone") and r["zone"] not in zones:
                err.append(f"table {st['id']}.{r['logical']}: zone {r['zone']} does not exist")
    return states, out


# ---------------------------------------------------------------- output
def js(value: Any) -> str:
    """JavaScript literal: identifier keys unquoted (the checker sees `icon:"key"`), JSON values."""
    if isinstance(value, dict):
        parts = []
        for k, v in value.items():
            key = k if re.fullmatch(r"[A-Za-z_$][\w$]*", k) else json.dumps(k)
            parts.append(f"{key}:{js(v)}")
        return "{" + ", ".join(parts) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(js(v) for v in value) + "]"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return json.dumps(value, ensure_ascii=False)


def block(name: str, value: dict[str, Any] | list[Any]) -> str:
    items = value.items() if isinstance(value, dict) else enumerate(value)
    lines = []
    for k, v in items:
        lines.append(f"  {js(v)}," if isinstance(value, list) else f"  {js({k: v})[1:-1]},")
    o, c = ("[", "]") if isinstance(value, list) else ("{", "}")
    return f"const {name} = {o}\n" + "\n".join(lines) + f"\n{c};\n"


def render(repo: Path) -> tuple[bytes, list[str], str]:
    err: list[str] = []
    stacks = read_stacks(repo, err)
    nodes = dict(NODES)
    edges = dict(EDGES)
    fill, table = build_stacks(repo, stacks, edges, err)
    scenes = json.loads(json.dumps(SCENES))  # a private copy: the fill texts are added to it
    for sc in scenes:
        for st in sc["steps"]:
            key = st.pop("fill", None)
            if key:
                st["text"] += "".join(fill[key])
    states, page_scenes = check_and_states(nodes, edges, scenes, table, err)

    used_icons = {n["icon"] for n in nodes.values()} | {z["icon"] for z in ZONES if z.get("icon")}
    used_icons |= {st["icon"] for st in table} | {
        r["icon"] for st in table for r in st["resources"]
    }
    icons: dict[str, str] = {}
    for key in sorted(used_icons):
        f = HERE / "icons" / f"{key}.svg"
        if not f.is_file():
            err.append(
                f"icon {key}: {f.relative_to(repo)} missing "
                "(copy it from the official pack, see README)"
            )
            continue
        icons[key] = "data:image/svg+xml;base64," + base64.b64encode(f.read_bytes()).decode("ascii")
    extra = sorted(p.stem for p in (HERE / "icons").glob("*.svg") if p.stem not in used_icons)
    if extra:
        err.append(f"icons not used by the page (remove them): {extra}")

    meta = {
        "title": "Shared resources: scenarios of the API edge",
        "subtitle": (
            "What this repository provides to the backends (host names, certificates, the weights "
            "of the DNS contract), what it reads from them, how it is deployed and torn down. "
            "Since "
            "spec 006 the DNS records belong to the DNS repository in the shared-services account. "
            "GitHub and Terraform have no official AWS icon: generic AWS icons are used and named "
            "in each box."
        ),
        "asOf": AS_OF,
        "source": SOURCES,
        "envs": list(STACKS[0]["params"]),
        "size": SIZE,
        "node": NODE,
    }
    strip = ("scene",)
    data = "".join(
        [
            block("META", meta),
            block("ICONS", icons),
            block(
                "KINDS",
                {k: v for k, v in KINDS.items() if any(e["kind"] == k for e in edges.values())},
            ),
            block("ZONES", ZONES),
            block(
                "NODES",
                {k: {a: b for a, b in v.items() if a not in strip} for k, v in nodes.items()},
            ),
            block(
                "EDGES",
                {k: {a: b for a, b in v.items() if a not in strip} for k, v in edges.items()},
            ),
            block("STATES", states),
            block("SCENES", page_scenes),
            block("STACKS", table),
        ]
    )
    text_only = data.split("const ICONS", 1)[0] + data.split("const KINDS", 1)[1]
    for pattern, what in PRIVACY:
        found = re.search(pattern, text_only)
        if found:
            err.append(f"privacy: {what} found: {found.group()}")

    engine = (HERE / "engine.html").read_text(encoding="utf-8")
    start = engine.index("\nconst META = {") + 1
    end = engine.index("/* =====", engine.index("// STACKS (optional)"))
    head = engine[:start].replace(
        "<title>Scenario animation</title>", f"<title>{meta['title']}</title>"
    )
    note = (
        "// Generated by scripts/diagrams/architecture/build.py "
        "from scenes.py, stacks.py and the templates.\n"
    )
    html = head + note + data + "\n" + engine[end:]
    summary = (
        f"scenes={len(page_scenes)} steps={sum(len(s['steps']) for s in page_scenes)} "
        f"nodes={len(nodes)} edges={len(edges)} stacks={len(table)} "
        f"resources={sum(len(s['resources']) for s in table)} icons={len(icons)}"
    )
    return html.replace("\r\n", "\n").encode("utf-8"), err, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--out", type=Path, default=PAGE, help="where to write the page (default: %(default)s)"
    )
    parser.add_argument(
        "--check", action="store_true", help="compare with the committed page instead of writing"
    )
    args = parser.parse_args(argv)
    page, err, summary = render(REPO)
    if err:
        print("\n".join("FAIL " + e for e in err))
        return 1
    if args.check:
        if PAGE.is_file() and PAGE.read_bytes() == page:
            print(f"OK {PAGE.relative_to(REPO)} is up to date ({summary})")
            return 0
        print(
            f"FAIL {PAGE.relative_to(REPO)} is stale: "
            "run python scripts/diagrams/architecture/build.py"
        )
        return 1
    args.out.write_bytes(page)
    print(f"OK {args.out} {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
