"""Layers diagram of the shared resources (the API edge of the calculator).

Usage (from the repository root):
    python scripts/diagrams/architect_layers.py [<docs-dir> [<html-dir>]] [--png]
    python scripts/diagrams/architect_layers.py --check    exit 1 when the committed file is stale
Writes <docs-dir>/architect_layers.drawio (default: docs/ of the repository), the viewer page in
<html-dir> (a temporary folder, never the repository) and, with --png,
<docs-dir>/architect_layers.png.
Drawn from aws/cloudformation/template.yaml (what is built), the workflows and the local deploy
described in docs/technical.md and .github/workflows-local/README.md. Needs drawio_lib.py next to
this file.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drawio_lib import GREY, LINE_NOTE, Diagram  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
W = 2500
d = Diagram("shared resources layers", W, 1700, cloud="aws")
d.title_bar(
    "Shared resources - the API edge of the calculator, layered view (one environment, one account)"
)

LANES = [
    ("Clients and owner", "user"),
    ("DNS and TLS", "net"),
    ("SSM contracts", "integ"),
    ("Other repositories", (("#fafafa", GREY))),
    ("Monitoring", "sec"),
    ("Deployment (platform)", "compute"),
]
TOP, LANE_H, GAP = 110, 180, 20
COL = {"A": 380, "B": 920, "C": 1460, "D": 2000}
BW, BH = 400, 100


def lane_y(i):
    return TOP + i * (LANE_H + GAP)


def mid(i):
    return lane_y(i) + LANE_H / 2


stroke = [d.lane(f"lane{i}", lane_y(i), LANE_H, name, tint) for i, (name, tint) in enumerate(LANES)]


def node(cid, lane, col, title, role, **kw):
    other = kw.pop("other", False)
    d.node(
        cid,
        COL[col],
        lane_y(lane) + (LANE_H - BH) / 2,
        kw.pop("w", BW),
        BH,
        title,
        role,
        stroke=GREY if other else kw.pop("stroke", stroke[lane]),
        dashed=other,
    )


# ---- nodes ---------------------------------------------------------------------------------
node("browser", 0, "A", "Browser or client", "knows only api., ws. and ai.&lt;web domain&gt;")
node("owner", 0, "D", "Owner", "support address of the environment")
node("records", 1, "A", "Route 53 records", "api weighted per backend; ws, ai simple")
node("zone", 1, "B", "Hosted zone", "account foundation, not this repository", other=True)
node("certs", 1, "C", "ACM certificates", "api; ws and ai in dev only; DNS validated")
node(
    "params",
    2,
    "B",
    "Certificate ARN parameters",
    "/oecalc/&lt;env&gt;/{api,ws,ai}-certificate-arn",
)
node(
    "registry",
    2,
    "C",
    "Backend registry",
    "api-backends/&lt;name&gt;/*, written by backends",
    other=True,
)
node("backends", 3, "A", "Backends", "sls, ecs, eks, instance, WebSocket, AI", other=True)
node("alarms", 4, "C", "Expiry alarms", "30 and 7 days per certificate")
node("topic", 4, "D", "Alerts topic", "SNS, CloudWatch only, TLS only; email")
node("local", 5, "A", "Local CloudFormation deploy", "dev today: change set, guard, typed yes")
node("gha", 5, "B", "GitHub Actions (Terraform)", "prod path; stops in dev (IAC_TOOL)")
node("guards", 5, "C", "Guards", "no delete or replacement; weights not all 0")
node("state", 5, "D", "Terraform state bucket", "account foundation", other=True)

# ---- arrows, in the order of the story -----------------------------------------------------
UP = -0.5
cx = {k: v + BW / 2 for k, v in COL.items()}
d.edge("browser", "records", (0.5, 1), (0.5, 0), num="auto", lp=UP)
d.edge("records", "backends", (0.5, 1), (0.5, 0), num="auto", lp=0.3)
d.edge("certs", "zone", (0, 0.5), (1, 0.5), num="auto", kind="event")
d.edge(
    "certs",
    "params",
    (0, 0.85),
    (1, 0.3),
    [(1380, lane_y(1) + 125), (1380, lane_y(2) + 70)],
    num="auto",
    kind="event",
    lp=0.2,
)
d.edge(
    "params",
    "backends",
    (0, 0.5),
    (1, 0.2),
    [(850, mid(2)), (850, lane_y(3) + 60)],
    num="auto",
    kind="event",
    lp=-0.2,
)
d.edge(
    "backends",
    "registry",
    (1, 0.7),
    (0, 0.7),
    [(1400, lane_y(3) + 110), (1400, lane_y(2) + 110)],
    num="auto",
    kind="event",
    lp=-0.5,
)
# Arrow 7 leaves the registry downwards, turns left below arrow 6 and runs through the empty
# column A of the monitoring lane: it crosses no other arrow.
d.edge(
    "registry",
    "local",
    (0.1, 1),
    (0.5, 0),
    [(1500, lane_y(3) + 150), (1040, lane_y(3) + 150), (1040, mid(4)), (cx["A"], mid(4))],
    num="auto",
    kind="event",
    lp=-0.2,
)
d.edge(
    "certs",
    "alarms",
    (1, 0.5),
    (0.9, 0),
    [(1930, mid(1)), (1930, lane_y(4) + 15), (COL["C"] + BW * 0.9, lane_y(4) + 15)],
    num="auto",
    lp=0.3,
)
d.edge("alarms", "topic", (1, 0.5), (0, 0.5), num="auto", kind="alert")
d.edge(
    "topic", "owner", (1, 0.5), (1, 0.5), [(2440, mid(4)), (2440, mid(0))], num="auto", kind="alert"
)

# ---- legend --------------------------------------------------------------------------------
bottom = d.legend(
    40,
    lane_y(len(LANES)) + 10,
    W - 80,
    [
        (1, "The client resolves api. (or ws., ai.) &lt;web domain&gt; in the hosted zone."),
        (
            2,
            "Route 53 answers with a backend alias: by weight for api, the single target for ws "
            "and ai. The client then calls that backend over HTTPS.",
        ),
        (
            3,
            "CloudFormation writes the DNS validation record of each certificate in the hosted "
            "zone.",
        ),
        (4, "The ARN of each issued certificate is written to SSM."),
        (
            5,
            "Each backend reads its certificate ARN at its own deploy and attaches it to its "
            "custom domain.",
        ),
        (6, "Each backend publishes its DNS name and hosted zone id in the registry."),
        (
            7,
            "The next deploy (local CloudFormation or Terraform) reads the registry: a backend "
            "with both values gets a record.",
        ),
        (8, "ACM reports DaysToExpiry of each certificate every day."),
        (9, "An alarm at 30 or 7 days publishes to the alerts topic."),
        (10, "The topic emails the support address (the subscription must be confirmed once)."),
    ],
    notes=[
        "Grey dashed boxes belong to other repositories or to the account foundation. "
        "Deployment boxes are wired only by arrow 7: "
        "one CloudFormation stack (oecalc-shared-api-hostname-&lt;env&gt;) creates everything in "
        "the coloured lanes; "
        "the Terraform twin in aws/terraform creates the same resources except the ai host.",
        "The components view (architect_components.drawio) and the scenario page "
        "(architecture-scenarios.html) show the same "
        "system in more detail.",
        LINE_NOTE.replace("Orange box: stack.", "Orange lane: deployment tooling."),
    ],
    title="Flow legend and notes",
    semantics=False,
)
d.h = bottom + 40

REPO = Path(__file__).resolve().parents[2]
PAGE = REPO / "docs" / "architect_layers.drawio"
if "--check" in sys.argv:
    # Compare what the builder gives with the committed diagram; writes nothing.
    fresh = d.xml().replace("\r\n", "\n").encode("utf-8")  # same order as Diagram.write
    errors = [f for f in d.validate() if f[0] == "ERROR"]
    if errors or not PAGE.is_file() or PAGE.read_bytes() != fresh:
        print(
            f"FAIL docs/architect_layers.drawio is stale or invalid {errors}: "
            "run python scripts/diagrams/architect_layers.py docs <tmp> --png"
        )
        sys.exit(1)
    print("OK docs/architect_layers.drawio is up to date")
    sys.exit(0)
d.write(
    args[0] if args else REPO / "docs",
    "architect_layers",
    png="--png" in sys.argv,
    html_dir=args[1] if len(args) > 1 else None,
)
print("ok", "arrows", sorted(set(d.numbers)))
