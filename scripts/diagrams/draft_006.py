"""Draft diagrams of the planned spec 006 design.

DNS applied by a separate DNS repository from a DNS contract.

Usage (from the repository root): python3 scripts/diagrams/draft_006.py docs [--png]
Writes docs/architect_components.drawio and docs/drafts/006/architect_layers_006.drawio (and the
PNGs with --png). Drafts of the design stage: the polished diagrams (architecture.drawio,
layers.drawio) are rebuilt at closing from the implemented IaC, and these drafts are then folded
into them. Needs drawio_lib.py next to this file.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drawio_lib import GREY, LINE_NOTE, Diagram  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = args[0] if args else "."
PNG = "--png" in sys.argv
SPEC = "spec 006"

# =================================================================================================
# 1. AWS components
# =================================================================================================
W = 2720
d = Diagram("shared resources components (spec 006 draft)", W, 2000, cloud="aws")
d.title_bar(
    "Shared resources - AWS components after spec 006 (one environment: new dev or prod account)",
    draft=SPEC,
)

# containers
d.container(
    "acct",
    380,
    120,
    1430,
    1040,
    "Workload account (new dev or prod) - no VPC, no Route 53",
    kind="account",
)
d.container("region", 410, 170, 1370, 960, "Region us-east-2", kind="region")
d.container(
    "cstack",
    450,
    300,
    760,
    260,
    "Certificates stack stk-useast2-oecalc-certificates-&lt;env&gt;",
    kind="stack",
)
d.container(
    "mstack",
    450,
    620,
    760,
    300,
    "Root stack stk-useast2-oecalc-api-hostname-&lt;env&gt; (nested: alerts, monitoring per host)",
    kind="stack",
)
d.container(
    "ss",
    1850,
    120,
    810,
    360,
    "Shared-services account (DNS repository, not this repository)",
    kind="external",
)
d.container(
    "bk", 1850, 760, 810, 220, "Backends (other repositories, workload account)", kind="external"
)

# external actors
d.box(
    "gha",
    60,
    380,
    260,
    440,
    "GitHub Actions<br>OIDC deploy role<br><br>Certificates &lt;ENV&gt;<br>(publishes "
    "validation<br>records, waits)<br><br>Deploy &lt;ENV&gt;<br>(fail fast, package,<br>nested "
    "change set,<br>"
    "publishes aliases)",
    fill="#f1f5f9",
    stroke="#334155",
    valign="middle",
    align="center",
    bold=False,
    fs=13,
)
d.box(
    "email",
    850,
    1190,
    300,
    90,
    "Email subscriber<br>(SUPPORT_EMAIL)",
    fill="#f1f5f9",
    stroke="#334155",
    valign="middle",
    align="center",
    bold=False,
    fs=13,
)
d.box(
    "dnsrepo",
    1890,
    200,
    320,
    110,
    "DNS repository<br>pinned allowlist, read-only role<br>writes the records",
    fill="#fafafa",
    stroke=GREY,
    dashed=True,
    valign="middle",
    align="center",
    bold=False,
    fs=13,
)
d.icon("r53", 2470, 255, "route_53", "net", "Route 53 hosted zone<br>validation CNAMEs, aliases")
d.box(
    "backends",
    1890,
    830,
    600,
    100,
    "sls, ecs, eks, instance, WebSocket, AI<br>custom domains (API Gateway or ALB)",
    fill="#fafafa",
    stroke=GREY,
    dashed=True,
    valign="middle",
    align="center",
    bold=False,
    fs=13,
)
d.icon("client", 2600, 1150, "users", "user", "Clients<br>browser and apps")

# stacks content
d.icon("acm", 580, 430, "certificate_manager_3", "sec", "ACM certificates<br>api; ws, ai in dev")
d.icon("ptr", 1000, 430, "systems_manager", "mgmt", "SSM pointers<br>after ISSUED")
d.icon("alarms", 580, 760, "cloudwatch_2", "mgmt", "Expiry alarms<br>30 and 7 days")
d.icon("sns", 1000, 760, "sns", "integ", "Alerts topic<br>email", lab="right")

# outside the stacks
d.icon(
    "contract", 1480, 430, "systems_manager", "mgmt", "DNS contract<br>dns-contract/*", lab="right"
)
d.icon("registry", 1480, 760, "systems_manager", "mgmt", "Backend registry<br>api-backends/*")
d.icon(
    "bucket", 500, 1060, "s3", "storage", "Packaging bucket<br>(baseline repository)", lab="right"
)

# arrows
d.edge("gha", "cstack", (1, 0.125), (0, 0.5), num=1, kind="control")
d.edge(
    "gha", "contract", (0.5, 0), (0, 0.5), [(190, 250), (1380, 250), (1380, 430)], num=2, lp=-0.6
)
d.edge("acm", "ptr", (1, 0.5), (0, 0.5), num=3)
d.edge("gha", "mstack", (1, 0.8636), (0, 0.4667), num=4, kind="control")
d.edge("gha", "bucket", (0.2692, 1), (0, 0.5), [(130, 1060)], num=5, kind="control")
d.edge("registry", "contract", (0.5, 0), (0.5, 1), num=6, kind="event")
d.edge("alarms", "sns", (1, 0.5), (0, 0.5), num=7, kind="alert")
d.edge("sns", "email", (0.5, 1), (0.5, 0), num=8, kind="alert")
d.edge(
    "ptr",
    "backends",
    (1, 0.5),
    (0.4667, 1),
    [(1300, 430), (1300, 1090), (2170, 1090)],
    num=9,
    kind="event",
    lp=0.3,
)
d.edge(
    "backends",
    "registry",
    (0, 0.5),
    (1, 0.5),
    [(1620, 880), (1620, 760)],
    num=10,
    kind="event",
    lp=-0.4,
)
d.edge("dnsrepo", "contract", (0, 0.8), (0.5, 0), [(1480, 288)], num=11, kind="external", lp=-0.5)
d.edge("dnsrepo", "r53", (1, 0.5), (0, 0.5), num=12, kind="external")
d.edge("client", "r53", (0.5, 0), (1, 0.5), [(2600, 255)], num=13, lp=0.5)
d.edge("client", "backends", (0, 0.5), (0.6833, 1), [(2300, 1150)], num=14)

bottom = d.legend(
    40,
    1320,
    W - 80,
    [
        (
            1,
            "Certificates &lt;ENV&gt;: change set (no rollback), guard, execute; reads each "
            "validation record from ACM; "
            "waits up to 45 min inside the 1 h session.",
        ),
        (
            2,
            "The publisher writes the contract: validation records (Certificates) and alias "
            "records (Deploy), each kind "
            "with its manifest and hash, written last.",
        ),
        (
            3,
            "The certificates stack creates each pointer only after ISSUED (backend contract, "
            "unchanged).",
        ),
        (
            4,
            "Deploy &lt;ENV&gt;: fails fast if a certificate is not ISSUED; nested change set, "
            "guard, execute; alarms get "
            "the certificate ARN from the pointer.",
        ),
        (5, "Nested templates are packaged to the baseline bucket (repository prefix)."),
        (
            6,
            "The Deploy publisher reads the registry (any read error: fail, publish nothing) to "
            "build alias records.",
        ),
        (7, "An alarm at 30 or 7 days publishes to the alerts topic."),
        (8, "The topic emails the support address."),
        (9, "Each backend reads its certificate ARN and attaches it to its custom domain."),
        (10, "Each backend publishes its DNS name and hosted zone id."),
        (
            11,
            "The DNS repository reads the contract (read-only role), checks hashes and its pinned "
            "allowlist.",
        ),
        (
            12,
            "The DNS repository writes validation CNAMEs and aliases (weighted api; simple ws, "
            "ai).",
        ),
        (13, "Clients resolve api., ws., ai.&lt;web domain&gt; in the shared-services zone."),
        (14, "Clients call the chosen backend over HTTPS."),
    ],
    notes=[
        "No Route 53 call or zone here. Certificates are deleted with their stack (owner "
        "decision). A pending "
        "certificate makes Certificates end red with the record to create: apply the DNS "
        "repository, run it again, then Deploy.",
        "Contract parameters live outside both stacks. Terraform (later) has the same two units, "
        "without ai.",
    ],
)
d.h = bottom + 40
d.write(OUT, "architect_components", png=PNG, strict=False)

# =================================================================================================
# 2. Layers
# =================================================================================================
W2 = 2500
L = Diagram("shared resources layers (spec 006 draft)", W2, 1700, cloud="aws")
L.title_bar("Shared resources - layered view after spec 006 (one environment)", draft=SPEC)
LANES = [
    ("Clients and owner", "user"),
    ("DNS (shared-services account)", ("#fafafa", GREY)),
    ("SSM contracts (workload account)", "integ"),
    ("TLS and monitoring (this repository)", "sec"),
    ("Other repositories", ("#fafafa", GREY)),
    ("Deployment (GitHub Actions)", "compute"),
]
TOP, LANE_H, GAP = 110, 180, 20
COL = {"A": 380, "B": 920, "C": 1460, "D": 2000}
BW, BH = 400, 100


def lane_y(i):
    return TOP + i * (LANE_H + GAP)


stroke = [L.lane(f"lane{i}", lane_y(i), LANE_H, name, tint) for i, (name, tint) in enumerate(LANES)]


def node(cid, lane, col, title, role, other=False):
    L.node(
        cid,
        COL[col],
        lane_y(lane) + (LANE_H - BH) / 2,
        BW,
        BH,
        title,
        role,
        stroke=GREY if other else stroke[lane],
        dashed=other,
    )


node("client", 0, "A", "Browser or client", "api., ws., ai.&lt;web domain&gt;")
node("owner", 0, "D", "Owner", "runs the DNS repository after a hash change")
node("zone", 1, "A", "Route 53 zone and records", "validation CNAMEs, aliases", other=True)
node("dnsrepo", 1, "C", "DNS repository", "read-only contract role; writer role", other=True)
node("contract", 2, "C", "DNS contract", "records/*, manifests (two kinds)")
node("ptrs", 2, "B", "Certificate pointers", "in the certificates stack")
node("registry", 2, "D", "Backend registry", "api-backends/&lt;name&gt;/*", other=True)
node("certs", 3, "B", "Certificates stack", "ACM certificates, deleted with it")
node("alarms", 3, "C", "Main root stack (nested)", "alerts topic; alarms 30 and 7 days")
node("backends", 4, "A", "Backends", "sls, ecs, eks, instance, WebSocket, AI", other=True)
node("deploy", 5, "B", "Certificates workflow", "validation records, waits up to 45 min")
node("bucket", 5, "A", "Packaging bucket", "baseline repository", other=True)
node("deployw", 5, "D", "Deploy workflow", "fail fast, package, nested change set")
node("publisher", 5, "C", "Contract publisher", "fails on registry errors; per-kind hash")

cx = {k: v + BW / 2 for k, v in COL.items()}
L.edge("client", "zone", (0.5, 1), (0.5, 0), num=1)
L.edge("zone", "backends", (0.5, 1), (0.5, 0), num=2)
L.edge("deploy", "certs", (0.5, 0), (0.5, 1), [], num=3, kind="control", lp=-0.5)
L.edge("certs", "ptrs", (0.5, 0), (0.5, 1), num=4, kind="event")
L.edge(
    "ptrs",
    "backends",
    (0, 0.5),
    (0.8, 0),
    [(860, lane_y(2) + 90), (860, lane_y(4) + 20), (COL["A"] + BW * 0.8, lane_y(4) + 20)],
    num=5,
    kind="event",
    lp=0.3,
)
L.edge(
    "backends",
    "registry",
    (1, 0.5),
    (0.5, 1),
    [(cx["D"], lane_y(4) + 90)],
    num=6,
    kind="event",
    lp=-0.3,
)
L.edge(
    "publisher",
    "contract",
    (1, 0.3),
    (1, 0.5),
    [(1940, lane_y(5) + 70), (1940, lane_y(2) + 90)],
    num=7,
    lp=-0.6,
)
L.edge("dnsrepo", "contract", (0.5, 1), (0.5, 0), num=8, kind="external")
L.edge(
    "registry",
    "publisher",
    (0.75, 1),
    (1, 0.8),
    [(COL["D"] + BW * 0.75, lane_y(5) + 20), (1900, lane_y(5) + 20), (1900, lane_y(5) + 120)],
    num=11,
    kind="event",
    lp=-0.6,
)
L.edge(
    "deployw",
    "bucket",
    (0.5, 1),
    (0.5, 1),
    [(cx["D"], lane_y(5) + 165), (cx["A"], lane_y(5) + 165)],
    num=12,
    kind="control",
    lp=0.4,
)
L.edge("dnsrepo", "zone", (0, 0.5), (1, 0.5), num=9, kind="external")
L.edge(
    "deployw",
    "alarms",
    (0.25, 0),
    (1, 0.5),
    [(COL["D"] + BW * 0.25, lane_y(3) + 90)],
    num=10,
    kind="control",
)

bottom = L.legend(
    40,
    lane_y(len(LANES)) + 10,
    W2 - 80,
    [
        (1, "The client resolves the host in the shared-services zone."),
        (
            2,
            "The answer is a backend alias (weighted for api); the client calls the backend over "
            "HTTPS.",
        ),
        (
            3,
            "The certificates workflow requests the certificates and waits for ISSUED (Terraform "
            "later).",
        ),
        (4, "An ISSUED certificate gets its pointer."),
        (5, "Backends read the pointer and attach the certificate."),
        (6, "Backends publish their target in the registry."),
        (
            7,
            "The publisher writes validation records (certificates workflow) and alias records "
            "from the registry and weights (deploy workflow).",
        ),
        (8, "The DNS repository reads the contract (read-only, hash checked)."),
        (9, "The DNS repository writes the records in its zone."),
        (
            10,
            "Deploy fails fast unless every certificate is ISSUED, then updates the nested stacks "
            "(alarms get the ARN from the pointer).",
        ),
        (11, "The publisher reads the backend registry (any read error: fail, publish nothing)."),
        (12, "Deploy uploads the packaged nested templates to the baseline bucket."),
    ],
    notes=[
        "Grey dashed boxes belong to other repositories or accounts. No arrow from this "
        "repository reaches the zone.",
        LINE_NOTE.replace("Orange box: stack.", "Orange lane: deployment."),
    ],
    title="Flow legend and notes",
    semantics=False,
)
L.h = bottom + 40
# The layers draft lives apart from docs/architect_layers.drawio, which architect_layers.py owns
# and the CI checks byte for byte.
L.write(Path(OUT) / "drafts" / "006", "architect_layers_006", png=PNG, strict=False)
print("ok")
