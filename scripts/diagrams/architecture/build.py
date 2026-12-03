"""Builds docs/architecture-scenarios.html.

Sources: scenes.py, stacks.py, layout.py, icons/ and engine.html.

Usage (from the repository root):
    python scripts/diagrams/architecture/build.py            write the page
    python scripts/diagrams/architecture/build.py --check    exit 1 when the committed page is not
                                                             what the sources give
    python scripts/diagrams/architecture/build.py --out FILE write the page somewhere else

Before writing, the data is checked against the real CloudFormation template: every resource of
aws/cloudformation/template.yaml (Fn::ForEach expanded with the parameter files) must have one row
in stacks.py (and no row may name a resource that does not exist), every condition needs a plain
explanation, the template must have no Export and no Fn::ImportValue, the SSM contracts drawn in
the Stacks scene are read from the template, and the scenes must be consistent (nodes and edges of
the scene, at most 14 nodes and 9 steps, box texts that fit, known icons, no private data). Needs
PyYAML (python3 -m pip install pyyaml when it is missing).
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from layout import NODE, SIZE, ZONES
from scenes import EDGES, NODES, SCENES
from stacks import (
    CONDITIONS,
    OTHER,
    PARAMETER_FILES,
    RESOURCES,
    STACK_DESC,
    STACK_NAME,
    STACK_NAME_SOURCE,
    STACK_SLOT,
    STEPS,
    TEMPLATE,
)

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PAGE = REPO / "docs" / "architecture-scenarios.html"
AS_OF = "2026-11-28"
SOURCES = (
    "aws/cloudformation/ (template.yaml, parameters/, PARITY-REPORT.md), .github/workflows/*.yml, "
    "aws/scripts/plan_guard.py, "
    "the git-ignored .github/workflows-local/ scripts, README.md, docs/architecture.md, "
    "docs/technical.md, docs/migrations/"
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
    "AWS::Route53::RecordSet": "route-53",
}
GROUP_BY_SERVICE = {
    "CertificateManager": "Certificate Manager",
    "SSM": "Systems Manager Parameter Store",
    "SNS": "SNS",
    "CloudWatch": "CloudWatch alarms",
    "Route53": "Route 53",
}
NAME_KEYS = ("Name", "TopicName", "AlarmName")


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


def read_template(repo: Path, err: list[str]) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    """The parsed template (resources expanded with the dev values) and each parameter file."""
    text = (repo / TEMPLATE).read_text(encoding="utf-8")
    template = yaml.load(text, Loader=CfnLoader)  # noqa: S506 - CfnLoader is a SafeLoader
    values: dict[str, dict[str, str]] = {}
    for env, path in PARAMETER_FILES.items():
        raw = json.loads((repo / path).read_text(encoding="utf-8"))
        values[env] = {p["ParameterKey"]: p["ParameterValue"] for p in raw}
    defaults = {k: str(v.get("Default", "")) for k, v in template.get("Parameters", {}).items()}
    expanded = {
        env: expand(template["Resources"], {**defaults, **v}, err) for env, v in values.items()
    }
    if set(expanded["dev"]) != set(expanded["prod"]):
        err.append(
            "Fn::ForEach gives different resources in dev and prod: "
            f"{sorted(set(expanded['dev']) ^ set(expanded['prod']))}"
        )
    template["Resources"] = expanded["dev"]
    return template, values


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
    subs = {
        "StrippedRegion": values["StrippedRegion"],
        "Context": values["Context"],
        "EnvironmentType": "<env>",
        "WebDomainName": "<web domain>",
        "AWS::AccountId": "<account-id>",
    }
    name = re.sub(r"\$\{([^}]+)\}", lambda m: subs.get(m.group(1), m.group(0)), raw)
    return "" if "${" in name else name


# ---------------------------------------------------------------- stacks scene and table
def build_stacks(
    repo: Path, template: dict[str, Any], values: dict[str, dict[str, str]], err: list[str]
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Nodes, edges and the scene of the Stacks tab, and the STACKS table."""
    if STACK_NAME not in (repo / STACK_NAME_SOURCE).read_text(encoding="utf-8"):
        err.append(
            f"stack name {STACK_NAME} is not in {STACK_NAME_SOURCE}: update STACK_NAME in stacks.py"
        )
    exports = [
        k for k, o in template.get("Outputs", {}).items() if isinstance(o, dict) and "Export" in o
    ]
    imports = walk_keys(template, "Fn::ImportValue")
    if exports or imports:
        err.append(
            f"the template now has exports {exports} or imports {imports}: "
            "draw them in the Stacks scene"
        )
    res: dict[str, Any] = template["Resources"]

    # SSM contracts, read from the template: parameters it writes, registry names it reads.
    written = {}
    for body in res.values():
        if body["Type"] == "AWS::SSM::Parameter":
            name = resource_name(body["Properties"], values["dev"])
            written[name.rsplit("/", 1)[-1]] = name
    registry = sorted(
        k[: -len("DnsName")].lower()
        for k in template.get("Parameters", {})
        if k.endswith("DnsName")
    )
    drawn_w = [w for o in OTHER.values() for w in o["writes"]]
    drawn_r = [r for o in OTHER.values() for r in o["reads"]]
    if sorted(drawn_w) != sorted(written):
        err.append(
            f"stacks.py OTHER writes {sorted(drawn_w)} but the template writes {sorted(written)}"
        )
    if sorted(drawn_r) != registry:
        err.append(
            f"stacks.py OTHER reads {sorted(drawn_r)} "
            f"but the template reads the registry of {registry}"
        )

    nodes: dict[str, Any] = {
        "s_edge": {
            **STACK_SLOT,
            "kind": "ops",
            "icon": "cfn-stack",
            "title": "API edge stack",
            "sub": "CloudFormation",
            "badge": "CFN",
            "bk": "info",
            "detail": f"{STACK_NAME}\n{STACK_DESC}\nTemplate: {TEMPLATE}.",
            "scene": "stacks",
        }
    }
    edges: dict[str, Any] = {}
    w_ids: list[str] = []
    r_ids: list[str] = []
    for nid, o in OTHER.items():
        nodes[nid] = {**o["slot"], "kind": "client", "icon": o["icon"], "scene": "stacks"}
        nodes[nid].update({k: o[k] for k in ("title", "sub", "detail")})
        ty = o["slot"]["y"]
        common = {
            "kind": "event",
            "scene": "stacks",
            "state": "off",
            "fromSide": "r",
            "toSide": "l",
        }
        edges[f"{nid}_w"] = {
            "from": "s_edge",
            "to": nid,
            **common,
            "label": ", ".join(o["writes"]),
            "fromAt": 0.3,
            "toAt": 0.3,
            "labelAt": 0.7,
        }
        edges[f"{nid}_r"] = {
            "from": nid,
            "to": "s_edge",
            **common,
            "fromSide": "l",
            "toSide": "r",
            "label": "api-backends/*",
            "fromAt": 0.7,
            "toAt": 0.7,
            "labelAt": 0.06,
        }
        if ty != STACK_SLOT["y"]:
            mid_w, mid_r = 520 + 20 * len(w_ids), 1020 + 20 * len(r_ids)
            edges[f"{nid}_w"]["via"] = [[mid_w, STACK_SLOT["y"] + 17], [mid_w, ty + 17]]
            edges[f"{nid}_r"]["via"] = [[mid_r, ty + 39], [mid_r, STACK_SLOT["y"] + 39]]
        w_ids.append(f"{nid}_w")
        r_ids.append(f"{nid}_r")

    steps: list[dict[str, Any]] = []
    for st in STEPS:
        delta: dict[str, Any] = {
            "title": st["title"],
            "text": st["text"],
            "edges": dict.fromkeys(w_ids + r_ids, "off"),
        }
        if st["edges"] in ("writes", "all"):
            delta["edges"].update(dict.fromkeys(w_ids, "on"))
        if st["edges"] in ("reads", "all"):
            delta["edges"].update(dict.fromkeys(r_ids, "on"))
        if st["edges"] == "writes":
            delta["text"] += (
                " Written by the template: " + ", ".join(written[k] for k in sorted(written)) + "."
            )
            delta["flow"] = [w_ids]
        elif st["edges"] == "reads":
            delta["text"] += (
                " Registry names in the template parameters: " + ", ".join(registry) + "."
            )
            delta["flow"] = [r_ids]
        delta["pulse"] = ["s_edge"] + (list(OTHER) if st["edges"] == "all" else [])
        steps.append(delta)
    scene = {
        "id": "stacks",
        "tab": "10. Stacks",
        "desc": (
            "What is deployed: one CloudFormation stack per environment from "
            "aws/cloudformation/template.yaml. "
            "The dashed lines are the SSM contracts with the other repositories; "
            "the table below lists every resource."
        ),
        "steps": steps,
        "late": [],
        "startDelta": {},
    }

    described = set(RESOURCES)
    missing, extra = sorted(set(res) - described), sorted(described - set(res))
    if missing:
        err.append(f"stacks.py RESOURCES lacks {missing}: describe every resource of {TEMPLATE}")
    if extra:
        err.append(f"stacks.py RESOURCES names resources that are not in {TEMPLATE}: {extra}")
    rows: list[dict[str, Any]] = []
    for logical, body in res.items():
        if logical not in RESOURCES:
            continue
        rtype = body["Type"]
        desc, where = RESOURCES[logical]
        cond = body.get("Condition")
        if cond:
            if cond not in CONDITIONS:
                err.append(f"{logical}: condition {cond} has no line in stacks.py CONDITIONS")
            else:
                desc = f"{desc} {CONDITIONS[cond]}"
        icon = ICON_BY_TYPE.get(rtype)
        if not icon:
            err.append(f"{logical}: no icon for type {rtype}; add it to ICON_BY_TYPE")
            continue
        service = rtype.split("::")[1]
        row: dict[str, Any] = {
            "group": GROUP_BY_SERVICE.get(service, service),
            "icon": icon,
            "logical": logical,
            "type": rtype,
            "desc": desc,
        }
        name = resource_name(body.get("Properties", {}) or {}, values["dev"])
        if name:
            row["name"] = name
        if where:
            row["node"] = where
        rows.append(row)
    unused = sorted(set(CONDITIONS) - {b.get("Condition") for b in res.values()})
    if unused:
        err.append(f"stacks.py CONDITIONS explains conditions no resource uses: {unused}")
    order = list(dict.fromkeys(r["group"] for r in rows))
    rows.sort(key=lambda r: order.index(r["group"]))
    table = [
        {
            "id": "stk-api-edge",
            "title": "api-hostname",
            "tool": "CFN",
            "icon": "cfn-stack",
            "name": STACK_NAME,
            "desc": STACK_DESC,
            "node": "s_edge",
            "scene": "stacks",
            "resources": rows,
        }
    ]
    return nodes, edges, scene, table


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
    template, values = read_template(repo, err)
    s_nodes, s_edges, s_scene, table = build_stacks(repo, template, values, err)
    nodes = {**NODES, **s_nodes}
    edges = {**EDGES, **s_edges}
    scenes = [*SCENES, s_scene] if s_scene else list(SCENES)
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
            "What this repository provides to the backends (host names, certificates, "
            "weighted DNS), what it reads from "
            "them, how it is deployed, moved and torn down. GitHub and Terraform have no official "
            "AWS icon: generic AWS "
            "icons are used and named in each box."
        ),
        "asOf": AS_OF,
        "source": SOURCES,
        "envs": list(PARAMETER_FILES),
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
        "from scenes.py, stacks.py and the template.\n"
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
