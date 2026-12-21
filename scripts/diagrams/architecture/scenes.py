"""Scenes of the architecture page: nodes, edges and the steps of each scenario, drawn from what is built.

Each node and edge belongs to one scene (its id starts with the scene prefix). build.py hides everything else at
the start of a scene, so every scene can place its own nodes in the shared zones of layout.py.
Every claim in a caption must be traceable to aws/cloudformation/, aws/terraform/, .github/, aws/scripts/ or docs/;
the README lists the sources. A step with "fill" gets names that build.py reads from the templates or the scripts.
"""

from typing import Any

from layout import DNS, LANE_X, OTH, OUT, X
from stacks import OTHER

NODES: dict[str, dict[str, Any]] = {}
EDGES: dict[str, dict[str, Any]] = {}
SCENES: list[dict[str, Any]] = []
_scene = ""


def begin(scene_id: str) -> None:
    global _scene
    _scene = scene_id


def node(
    nid: str,
    slot: dict[str, int],
    kind: str,
    icon: str,
    title: str,
    sub: str,
    detail: str,
    **kw: Any,
) -> None:
    if nid in NODES:
        raise ValueError(f"duplicate node {nid}")
    NODES[nid] = {
        **slot,
        "kind": kind,
        "icon": icon,
        "title": title,
        "sub": sub,
        "detail": detail,
        "scene": _scene,
        **kw,
    }


def edge(eid: str, a: str, b: str, kind: str, label: str = "", **kw: Any) -> None:
    if eid in EDGES:
        raise ValueError(f"duplicate edge {eid}")
    e: dict[str, Any] = {"from": a, "to": b, "kind": kind, "scene": _scene, **kw}
    if label:
        e["label"] = label
    EDGES[eid] = e


def scene(
    tab: str,
    desc: str,
    steps: list[dict[str, Any]],
    late: tuple[str, ...] = (),
    start: dict[str, Any] | None = None,
) -> None:
    SCENES.append(
        {
            "id": _scene,
            "tab": tab,
            "desc": desc,
            "steps": steps,
            "late": list(late),
            "startDelta": start or {},
        }
    )


def step(title: str, text: str, **kw: Any) -> dict[str, Any]:
    return {"title": title, "text": text, **kw}


def cx(slot: dict[str, int]) -> float:
    """Centre x of a slot."""
    return slot["x"] + slot["w"] / 2


def at(slot: dict[str, int], f: float) -> float:
    """x of a point at fraction f along the top or bottom side of a slot."""
    return slot["x"] + slot["w"] * f


def mid(slot: dict[str, int], f: float = 0.5) -> float:
    """y of a point at fraction f along the left or right side of a slot (nodes are 56 high)."""
    return slot["y"] + 56 * f


GENERIC = " No official icon for it: generic AWS application icon."
GH = " No official icon for GitHub: generic Git repository icon."
CERTS = "Stack stk-useast2-oecalc-certificates-<env> (aws/cloudformation/certificates.yaml)."
ROOT = "Root stack stk-useast2-oecalc-api-hostname-<env> (aws/cloudformation/template.yaml) with nested stacks."
DNSREPO = "The DNS repository (another repository) reads the contract of this account with a pinned allowlist and applies it in the hosted zone of the shared-services account (docs/dns-contract.md, docs/architecture.md)."
APIGW_DOC = "Endpoint type from docs/architecture.drawio; that repository owns it."
DEV = {"badge": "DEV", "bk": "info"}

# =====================================================================================================
# 1. API request
# =====================================================================================================
begin("request")
S_BR, S_REC, S_CON, S_CERT = OUT(300), DNS(640), X(640, 470), X(560, 250)
BACK = {"sls": OTH(80), "ecs": OTH(200), "eks": OTH(320), "instance": OTH(440)}
node(
    "q_browser",
    S_BR,
    "client",
    "client-light",
    "Browser",
    "web page user",
    "The calculator web page of the webpage repository, running in a browser. It only knows the host name api.<web domain>.",
)
node(
    "q_rec",
    S_REC,
    "edge",
    "route-53",
    "api.<web domain>",
    "weighted A aliases",
    "Weighted A alias records in the hosted zone of the web domain, one per backend in the contract: set identifier = backend name, weight 0 to 255, target health evaluation off. Owned and applied by the DNS repository, not by this repository. "
    + DNSREPO,
)
node(
    "q_con",
    S_CON,
    "data",
    "ssm-parameter-store",
    "DNS contract",
    "alias-api-<name>",
    "SSM parameters /oecalc/<env>/dns-contract/records/alias-api-<backend> and manifests/alias, written by the workflow Deploy <ENV> with aws/scripts/contract_publisher.py. Outside the stacks.",
)
node(
    "q_cert",
    S_CERT,
    "auth",
    "certificate-manager",
    "api certificate",
    "ACM, regional",
    "ApiCertificate: regional ACM certificate for api.<web domain>, RSA 2048, DNS validated, renewed by ACM. Each backend attaches it to its own custom domain. "
    + CERTS,
)
node(
    "q_sls",
    BACK["sls"],
    "compute",
    "api-gateway",
    "sls backend",
    "API Gateway domain",
    "Serverless version, other repository. Its API Gateway custom domain is the alias target of the sls record. "
    + APIGW_DOC,
)
node(
    "q_ecs",
    BACK["ecs"],
    "compute",
    "alb",
    "ecs backend",
    "load balancer, HTTPS",
    "ECS Fargate version, other repository. Its Application Load Balancer is the alias target of the ecs record. "
    + APIGW_DOC,
)
node(
    "q_eks",
    BACK["eks"],
    "compute",
    "generic-application-light",
    "eks backend",
    "same contract",
    "EKS version, other repository. It gets a record as soon as it publishes its target under /oecalc/<env>/api-backends/eks/."
    + GENERIC,
)
node(
    "q_instance",
    BACK["instance"],
    "compute",
    "generic-application-light",
    "instance backend",
    "same contract, later",
    "Instance version, planned in the README. It gets a record only once it publishes its target under /oecalc/<env>/api-backends/instance/."
    + GENERIC,
)
edge("q_br_rec", "q_browser", "q_rec", "call", "DNS", fromSide="b", toSide="l", labelAt=0.75)
edge("q_con_rec", "q_con", "q_rec", "event", "read, apply", fromSide="b", toSide="t", labelAt=0.3)
for i, b in enumerate(BACK):
    f = 0.3 + 0.2 * i
    vx = 900 + 40 * i
    edge(
        f"q_rec_{b}",
        "q_rec",
        f"q_{b}",
        "data",
        "weight" if b == "sls" else "",
        fromSide="r",
        toSide="l",
        fromAt=f,
        via=[[vx, mid(S_REC, f)], [vx, mid(BACK[b])]],
        labelAt=0.9,
    )
edge(
    "q_br_sls",
    "q_browser",
    "q_sls",
    "call",
    "HTTPS 443",
    fromSide="t",
    toSide="t",
    via=[[cx(S_BR), 52], [cx(BACK["sls"]), 52]],
    labelAt=0.5,
)
edge(
    "q_cert_sls",
    "q_cert",
    "q_sls",
    "data",
    "certificate",
    fromSide="r",
    toSide="l",
    toAt=0.8,
    via=[[LANE_X, mid(S_CERT)], [LANE_X, mid(BACK["sls"], 0.8)]],
    labelAt=0.3,
)
scene(
    "1. API request",
    "How a calculation finds its backend. This repository owns the certificate and publishes the weights; the DNS records belong to the DNS repository and the backends to their own repositories.",
    [
        step(
            "The browser looks up the API name",
            "The web page calls api.<web domain>. The DNS question reaches the hosted zone of the web domain in the shared-services account, where the DNS repository keeps one weighted record per backend.",
            flow=["q_br_rec", "~q_br_rec"],
        ),
        step(
            "The records come from the contract",
            "Deploy <ENV> of this repository publishes one alias-api-<backend> record per published backend, with its target and weight, in SSM. The DNS repository reads and applies them; this repository makes no Route 53 call.",
            flow=["q_con_rec"],
        ),
        step(
            "Route 53 answers by weight",
            "Each record has a weight from 0 to 255 (API_WEIGHT_<NAME>), so the answers split in that ratio. Weight 0 gets no traffic; a backend that never published its target has no record at all.",
            flow=[["q_rec_sls", "q_rec_ecs", "q_rec_eks", "q_rec_instance"]],
        ),
        step(
            "No health check on purpose",
            "evaluate_target_health is always false in the contract: a failing backend keeps its share instead of being hidden silently. Moving traffic away is a weight change (scene 6).",
            pulse=["q_rec"],
        ),
        step(
            "HTTPS straight to the backend",
            "Say the answer was the sls alias. The browser opens HTTPS to that backend's custom domain; this repository is not on the request path.",
            flow=["q_br_sls"],
        ),
        step(
            "The backend shows the shared certificate",
            "The sls custom domain presents the api certificate issued here, so every backend answers with the same name and certificate. Scene 3 shows how a backend gets it.",
            flow=["q_cert_sls"],
        ),
        step(
            "The answer comes back",
            "The response goes from the backend to the browser. A weight change only affects new DNS answers, after the DNS repository applied the contract.",
            flow=["~q_br_sls"],
        ),
    ],
)

# =====================================================================================================
# 2. ws and ai hosts
# =====================================================================================================
begin("hosts")
H_BR, H_WS, H_AI = OUT(300), DNS(420), DNS(760)
H_WSC, H_AIC, H_WSB, H_AIB, H_REG = X(560, 160), X(560, 420), OTH(120), OTH(300), OTH(470)
node(
    "h_browser",
    H_BR,
    "client",
    "client-light",
    "Client",
    "browser or app",
    "A client of the WebSocket host or of the AI host. Both host names are public.",
)
node(
    "h_ws",
    H_WS,
    "edge",
    "route-53",
    "ws.<web domain>",
    "simple A alias",
    "One simple A alias (no weight) to the API Gateway regional domain published by the WebSocket backend, from the contract record alias-ws. Applied by the DNS repository. "
    + DNSREPO,
    **DEV,
)
node(
    "h_ai",
    H_AI,
    "edge",
    "route-53",
    "ai.<web domain>",
    "simple A alias",
    "One simple A alias to the API Gateway regional domain published by the AI backend, from the contract record alias-ai (CloudFormation path only). Applied by the DNS repository.",
    **DEV,
)
node(
    "h_wscert",
    H_WSC,
    "auth",
    "certificate-manager",
    "ws certificate",
    "ACM, regional",
    "WssCertificate: regional ACM certificate for wss.<web domain>, DNS validated. Condition IsWsHostEnabled (true in dev, false in prod). "
    + CERTS,
    **DEV,
)
node(
    "h_aicert",
    H_AIC,
    "auth",
    "certificate-manager",
    "ai certificate",
    "ACM, regional",
    "AiCertificate: regional ACM certificate for ai.<web domain>. Only in CloudFormation (no Terraform twin, deviation D1). Condition IsAiHostEnabled (true in dev, false in prod). "
    + CERTS,
    **DEV,
)
node(
    "h_wsb",
    H_WSB,
    "compute",
    "api-gateway",
    "WebSocket backend",
    "API Gateway WebSocket",
    "WebSocket repository (other repository). Its API Gateway custom domain ws.<web domain> uses the ws certificate.",
)
node(
    "h_aib",
    H_AIB,
    "compute",
    "api-gateway",
    "AI backend",
    "API Gateway, REST",
    "AI repository (other repository): a REST API behind the custom domain ai.<web domain>.",
)
node(
    "h_reg",
    H_REG,
    "data",
    "ssm-parameter-store",
    "ai target in SSM",
    "none while disabled",
    "/oecalc/<env>/api-backends/ai/dns-name and hosted-zone-id, written by the AI backend. They hold the literal none while its custom domain is disabled.",
)
edge(
    "h_br_ws", "h_browser", "h_ws", "call", "DNS", fromSide="b", toSide="l", fromAt=0.3, labelAt=0.8
)
edge(
    "h_br_ai",
    "h_browser",
    "h_ai",
    "call",
    "DNS",
    fromSide="b",
    toSide="b",
    fromAt=0.7,
    via=[[at(H_BR, 0.7), 780], [cx(H_AI), 780]],
    labelAt=0.85,
)
edge(
    "h_ws_wsb",
    "h_ws",
    "h_wsb",
    "data",
    "alias",
    fromSide="t",
    toSide="l",
    toAt=0.3,
    labelAt=0.9,
)
edge(
    "h_ai_aib",
    "h_ai",
    "h_aib",
    "data",
    "alias",
    fromSide="t",
    toSide="l",
    toAt=0.85,
    labelAt=0.9,
)
edge(
    "h_br_wsb",
    "h_browser",
    "h_wsb",
    "call",
    "WSS 443",
    fromSide="t",
    toSide="t",
    via=[[cx(H_BR), 52], [cx(H_WSB), 52]],
    labelAt=0.5,
)
edge(
    "h_br_aib",
    "h_browser",
    "h_aib",
    "call",
    "HTTPS 443",
    fromSide="r",
    toSide="l",
    fromAt=0.5,
    toAt=0.5,
    labelAt=0.12,
)
edge(
    "h_wscert_wsb",
    "h_wscert",
    "h_wsb",
    "data",
    "certificate",
    fromSide="r",
    toSide="l",
    toAt=0.8,
    via=[[LANE_X, mid(H_WSC)], [LANE_X, mid(H_WSB, 0.8)]],
    labelAt=0.3,
)
edge(
    "h_aicert_aib",
    "h_aicert",
    "h_aib",
    "data",
    "certificate",
    fromSide="r",
    toSide="l",
    toAt=0.15,
    via=[[LANE_X, mid(H_AIC)], [LANE_X, mid(H_AIB, 0.15)]],
    labelAt=0.3,
)
edge(
    "h_reg_ai",
    "h_reg",
    "h_ai",
    "event",
    "none: no alias-ai",
    fromSide="l",
    toSide="r",
    via=[[1060, mid(H_REG)], [1060, mid(H_AI)]],
    labelAt=0.45,
)
scene(
    "2. ws and ai hosts",
    "The two single-backend hosts of dev: ws.<web domain> for the WebSocket API and ai.<web domain> for the AI API. Same pattern as api, without weights; the records are applied by the DNS repository.",
    [
        step(
            "ws.<web domain> resolves",
            "The client asks for the WebSocket host. alias-ws is a simple alias in the contract: there is one WebSocket backend, so no weights.",
            flow=["h_br_ws", "~h_br_ws", "h_ws_wsb"],
        ),
        step(
            "Secure WebSocket to the backend",
            "The client connects to the WebSocket backend's custom domain, which presents the ws certificate issued here.",
            flow=["h_br_wsb", "h_wscert_wsb"],
        ),
        step(
            "ai.<web domain> resolves",
            "Same for the AI host: alias-ai points to the regional API Gateway domain of the AI backend. It is never part of the weighted api set.",
            flow=["h_br_ai", "~h_br_ai", "h_ai_aib"],
        ),
        step(
            "HTTPS with the ai certificate",
            "The AI backend presents the ai certificate issued here.",
            flow=["h_br_aib", "h_aicert_aib"],
        ),
        step(
            "none means no record",
            "While its custom domain is disabled the AI backend publishes none. The contract builder (aws/scripts/edge_inputs.py) treats none or an empty value as not published, so the contract has no alias-ai record.",
            flow=["!h_reg_ai"],
            nodes={"h_ai": {"mode": "standby", "badge": "NO RECORD", "bk": "idle"}},
        ),
        step(
            "dev only, ai CloudFormation only",
            "WsHostEnabled and AiHostEnabled are true in the dev parameters files and false in prod, so prod has neither host, certificate nor alarm. The Terraform path has a ws switch but no ai host (deviation D1).",
            nodes={"h_ai": {"mode": "normal", "badge": "DEV", "bk": "info"}},
            pulse=["h_ws", "h_ai", "h_wscert", "h_aicert"],
        ),
    ],
)

# =====================================================================================================
# 3. Certificates, validation and the SSM pointers
# =====================================================================================================
begin("contract")
C_GH, C_ST, C_CON, C_DNS = OUT(300), X(290, 300), X(290, 500), DNS(290)
C_CERT = {"api": X(560, 120), "ws": X(560, 300), "ai": X(560, 480)}
C_PAR = {"api": X(830, 120), "ws": X(830, 300), "ai": X(830, 480)}
C_BACK = {"api": OTH(120), "ws": OTH(300), "ai": OTH(480)}
node(
    "c_gh",
    C_GH,
    "ops",
    "git-repository-light",
    "Certificates DEV",
    "workflow, manual",
    "certificates-dev.yml (or certificates-prod.yml) calls the reusable certificates.yml. Manual only; branch, IAC_TOOL, configuration and account are checked first."
    + GH,
)
node("c_stack", C_ST, "ops", "cfn-stack", "Certificates", "CloudFormation stack", CERTS)
node(
    "c_con",
    C_CON,
    "data",
    "ssm-parameter-store",
    "DNS contract",
    "validation-<host>",
    "SSM parameters /oecalc/<env>/dns-contract/records/validation-<host> and manifests/validation, written by the certificates workflow with contract_publisher.py. Each record is a CNAME marked permanent: it must stay for automatic renewal.",
)
node(
    "c_dns",
    C_DNS,
    "edge",
    "route-53-hosted-zone",
    "DNS repository",
    "applies the contract",
    DNSREPO,
)
TITLES = {
    "api": "",
    "ws": " (condition IsWsHostEnabled)",
    "ai": " (condition IsAiHostEnabled; CloudFormation only)",
}
BACKS = {
    "api": (
        "API backends",
        "sls, ecs, eks, instance",
        "generic-application-light",
        "Backend repositories of api.<web domain>. Each reads the api pointer at its own deploy and attaches the certificate to its custom domain."
        + GENERIC,
    ),
    "ws": (
        "WebSocket backend",
        "custom domain ws",
        "api-gateway",
        "WebSocket repository: reads ws-certificate-arn for its custom domain.",
    ),
    "ai": (
        "AI backend",
        "custom domain ai",
        "api-gateway",
        "AI repository: reads ai-certificate-arn for its custom domain.",
    ),
}
for i, h in enumerate(("api", "ws", "ai")):
    big = h.capitalize()
    extra = DEV if h != "api" else {}
    node(
        f"c_{h}",
        C_CERT[h],
        "auth",
        "certificate-manager",
        f"{h} certificate",
        "ACM, RSA 2048" if h == "api" else "ACM, dev only",
        f"{big}Certificate for {h}.<web domain>{TITLES[h]}: DNS validation without DomainValidationOptions (no zone in this account), so it stays PENDING_VALIDATION until its validation record exists. DeletionPolicy Delete.",
        **extra,
    )
    node(
        f"c_p{h}",
        C_PAR[h],
        "data",
        "ssm-parameter-store",
        f"{h} pointer",
        f"{h}-certificate-arn",
        f"{big}CertificateArnParameter: /oecalc/<env>/{h}-certificate-arn, String, Standard tier. Its value is the Ref of the certificate, so it is created only once the certificate is ISSUED. An identifier, not a secret.",
        **extra,
    )
    t, s, icon, d = BACKS[h]
    node(f"c_b{h}", C_BACK[h], "compute", icon, t, s, d)
    if h == "ws":
        edge(f"c_st_{h}", "c_stack", f"c_{h}", "control", "creates", fromSide="r", toSide="l")
    else:
        f0, vx0 = (0.2, 520) if h == "api" else (0.8, 535)
        edge(
            f"c_st_{h}",
            "c_stack",
            f"c_{h}",
            "control",
            "",
            fromSide="r",
            toSide="l",
            fromAt=f0,
            via=[[vx0, mid(C_ST, f0)], [vx0, mid(C_CERT[h])]],
        )
    edge(
        f"c_{h}_par",
        f"c_{h}",
        f"c_p{h}",
        "data",
        "ARN" if h == "api" else "",
        fromSide="r",
        toSide="l",
        fromAt=0.3,
        toAt=0.3,
    )
    edge(
        f"c_{h}_back",
        f"c_p{h}",
        f"c_b{h}",
        "event",
        "read at deploy" if h == "api" else "",
        fromSide="r",
        toSide="l",
        labelAt=0.4,
    )
    vx = 773 + 15 * i
    f = 0.3 + 0.2 * i
    edge(
        f"c_dns_{h}",
        "c_dns",
        f"c_{h}",
        "event",
        "validation CNAME" if h == "ai" else "",
        fromSide="r",
        toSide="r",
        fromAt=f,
        toAt=0.8,
        via=[[vx, mid(C_DNS, f)], [vx, mid(C_CERT[h], 0.8)]],
        labelAt=0.2,
    )
edge("c_gh_st", "c_gh", "c_stack", "control", "change set", fromSide="r", toSide="l", fromAt=0.5)
edge("c_gh_con", "c_gh", "c_con", "data", "publish", fromSide="b", toSide="l", labelAt=0.7)
edge("c_con_dns", "c_con", "c_dns", "event", "read, apply", fromSide="b", toSide="t", labelAt=0.25)
scene(
    "3. Certificates",
    "What this repository provides to the backends: a regional certificate per host name and an SSM pointer with its ARN. Since spec 006 the validation records go through the DNS contract to the DNS repository.",
    [
        step(
            "The owner runs Certificates DEV",
            "Manual only, from develop (main for prod). The front checks pass, the job assumes the deployment role and creates a change set of the certificates stack; the change-set guard refuses any removal or replacement.",
            flow=["c_gh_st"],
        ),
        step(
            "The stack requests the certificates",
            "api, and ws and ai in dev: regional, DNS validated, RSA 2048. No zone lives in this account, so each certificate waits in PENDING_VALIDATION.",
            flow=[["c_st_api", "c_st_ws", "c_st_ai"]],
        ),
        step(
            "Validation records to the contract",
            "cert_gate.py locate finds the certificates and their validation CNAMEs; contract_publisher.py writes validation-<host> and the validation manifest. A changed manifest says: contract changed, apply the DNS repository.",
            flow=["c_gh_con"],
        ),
        step(
            "The DNS repository applies them",
            "The owner applies the DNS repository, which creates the CNAMEs in the hosted zone; ACM sees them and issues the certificates. They stay there: renewal needs them.",
            flow=["c_con_dns", ["c_dns_api", "c_dns_ws", "c_dns_ai"]],
        ),
        step(
            "Issued, then the pointer",
            "Each pointer's value is the Ref of its certificate, so CloudFormation creates it only after ISSUED. The job waits up to CERT_WAIT_MINUTES (default 45) and ends with 'run Deploy DEV now'.",
            flow=[["c_api_par", "c_ws_par", "c_ai_par"]],
        ),
        step(
            "Backends read the pointers",
            "sls, ecs, the WebSocket and the AI backends read their pointer when they deploy and attach the certificate to their own custom domain. Nothing here calls them.",
            flow=[["c_api_back", "c_ws_back", "c_ai_back"]],
        ),
        step(
            "A timeout loses nothing",
            "If the DNS repository is not applied in time the job is red and names the pending record. The stack keeps waiting; the next run resumes it without a new change set.",
            pulse=["c_stack", "c_con"],
        ),
        step(
            "SSM, not exports",
            "The certificates template has outputs with the host names but no Export, so no other stack can lock it. Consumers read SSM only.",
            pulse=["c_papi", "c_pws", "c_pai"],
        ),
    ],
)

# =====================================================================================================
# 4. Backend registry and the DNS contract
# =====================================================================================================
begin("registry")
G_OWN, G_GH, G_CON, G_DNS, G_REC = OUT(120), OUT(300), X(680, 300), DNS(680), DNS(960)
G_B = {"bapi": OTH(80), "bws": OTH(200), "bai": OTH(320)}
G_REG = OTH(460)
node(
    "g_owner",
    G_OWN,
    "client",
    "user-light",
    "Owner",
    "runs Deploy DEV",
    "The owner of the repository.",
)
node(
    "g_gh",
    G_GH,
    "ops",
    "git-repository-light",
    "Deploy DEV",
    "deploy.yml",
    "deploy-dev.yml runs CI, then the reusable deploy.yml; the contract steps run with either tool."
    + GH,
)
node(
    "g_con",
    G_CON,
    "data",
    "ssm-parameter-store",
    "DNS contract",
    "alias records",
    "/oecalc/<env>/dns-contract/records/alias-api-<backend>, alias-ws, alias-ai and manifests/alias (schema version 1, SHA-256 per kind). Not a stack resource: written by aws/scripts/contract_publisher.py, tagged with this repository.",
)
node("g_dns", G_DNS, "edge", "route-53-hosted-zone", "DNS repository", "reader, allowlist", DNSREPO)
node(
    "g_rec",
    G_REC,
    "edge",
    "route-53",
    "Alias records",
    "api, ws, ai",
    "The records the DNS repository creates from the alias kind of the contract, in the hosted zone of the web domain.",
)
node(
    "g_bapi",
    G_B["bapi"],
    "compute",
    "generic-application-light",
    "API backends",
    "sls, ecs, eks, instance",
    "Each writes /oecalc/<env>/api-backends/<name>/dns-name and hosted-zone-id when it deploys its custom domain or load balancer."
    + GENERIC,
)
node(
    "g_bws",
    G_B["bws"],
    "compute",
    "api-gateway",
    "WebSocket backend",
    "writes api-backends/ws",
    "Writes /oecalc/<env>/api-backends/ws/dns-name and hosted-zone-id.",
)
node(
    "g_bai",
    G_B["bai"],
    "compute",
    "api-gateway",
    "AI backend",
    "writes api-backends/ai",
    "Writes /oecalc/<env>/api-backends/ai/dns-name and hosted-zone-id (none while its custom domain is disabled).",
)
node(
    "g_reg",
    G_REG,
    "data",
    "ssm-parameter-store",
    "Backend registry",
    "api-backends/<name>/*",
    "SSM parameters under /oecalc/<env>/api-backends/, written by the backends, read by the deploy workflow. The only input this repository takes from other repositories.",
)
for i, b in enumerate(G_B):
    lx = 1120 + 8 * i
    edge(
        f"g_{b}_reg",
        f"g_{b}",
        "g_reg",
        "data",
        "publish" if i == 0 else "",
        fromSide="l",
        toSide="l",
        toAt=0.25 + 0.25 * i,
        via=[[lx, mid(G_B[b])], [lx, mid(G_REG, 0.25 + 0.25 * i)]],
        labelAt=0.2,
    )
edge("g_own_gh", "g_owner", "g_gh", "control", "runs", fromSide="b", toSide="t")
edge(
    "g_reg_gh",
    "g_reg",
    "g_gh",
    "call",
    "get-parameters-by-path",
    fromSide="b",
    toSide="b",
    via=[[cx(G_REG), 596], [cx(G_GH), 596]],
    labelAt=0.3,
)
edge("g_gh_con", "g_gh", "g_con", "data", "publish alias", fromSide="r", toSide="l")
edge("g_con_dns", "g_con", "g_dns", "event", "read", fromSide="b", toSide="t", labelAt=0.5)
edge("g_dns_rec", "g_dns", "g_rec", "control", "apply", fromSide="r", toSide="l")
scene(
    "4. DNS contract",
    "What this repository reads from the others and what it hands to the DNS repository: each backend publishes where it answers, the next deploy turns that into alias records of the contract, and the DNS repository applies them.",
    [
        step(
            "Backends publish their target",
            "Each backend writes the DNS name and hosted zone id of its endpoint under /oecalc/<env>/api-backends/<name>/. The AI backend writes none while its custom domain is off.",
            flow=[["g_bapi_reg", "g_bws_reg", "g_bai_reg"]],
        ),
        step(
            "The owner runs Deploy DEV",
            "A manual run (a push deploys only when DEPLOY_ON_PUSH is 'true'). A published target alone changes nothing until a deploy runs.",
            flow=["g_own_gh"],
        ),
        step(
            "The deploy reads the whole registry",
            "Before any write: get-parameters-by-path on /oecalc/<env>/api-backends. A read error stops the run; none or an empty value means not published; a malformed name or zone id stops it.",
            flow=["g_reg_gh", "~g_reg_gh"],
        ),
        step(
            "Weights come from GitHub",
            "API_WEIGHT_SLS, _ECS, _EKS, _INSTANCE of the GitHub environment, 0 to 255, unset = 0. If every published backend has weight 0 the run stops.",
            pulse=["g_gh"],
        ),
        step(
            "Only what changed is written",
            "Last step of the deploy: contract_publisher.py writes the changed alias records, deletes stale alias ids and writes the manifest last, so a reader never sees half a set.",
            flow=["g_gh_con"],
        ),
        step(
            "The DNS repository applies it",
            "It reads the contract with a pinned allowlist (names, CNAME targets, zone ids, web domain), checks the manifest hash and rejects the whole set on any violation. Then it creates the records.",
            flow=["g_con_dns", "g_dns_rec"],
        ),
        step(
            "A lost registry erases nothing",
            "An empty registry while aliases are published fails the publish, unless the GitHub variable ALLOW_EMPTY_ALIASES is exactly 'true'.",
            pulse=["g_reg"],
        ),
        step(
            "Same contract with Terraform",
            "With IAC_TOOL terraform the deploy runs the same registry check and publish; it has no ai host, so it never publishes alias-ai.",
            pulse=["g_con"],
        ),
    ],
)

# =====================================================================================================
# 5. Certificate expiry alerts
# =====================================================================================================
begin("alerts")
A_GH, A_DNSV, A_TOP, A_SUB, A_OWN = OUT(60), DNS(240), X(860, 290), X(860, 540), OUT(540)
for h, y in (("api", 120), ("ws", 290), ("ai", 460)):
    dev = DEV if h != "api" else {}
    big = h.capitalize()
    node(
        f"a_{h}",
        X(320, y),
        "auth",
        "certificate-manager",
        f"{h} certificate",
        "DaysToExpiry metric",
        f"{big}Certificate. ACM publishes the metric AWS/CertificateManager DaysToExpiry for it every day.",
        **dev,
    )
    node(
        f"a_al{h}",
        X(580, y),
        "ops",
        "cw-alarm",
        f"{h} expiry alarms",
        "30 and 7 days",
        f"CertExpiry30dAlarm and CertExpiry7dAlarm of the nested stack {big}MonitoringStack (alrm-useast2-oecalc-{h}-cert-expiry-<days>d-<env>): minimum of DaysToExpiry over 1 day at or below 30, or 7; missing data is not breaching. Alarm and OK actions go to the alerts topic.",
        **dev,
    )
    edge(f"a_{h}_al", f"a_{h}", f"a_al{h}", "data", "", fromSide="r", toSide="l")
    if h == "api":
        edge(
            f"a_al{h}_top",
            f"a_al{h}",
            "a_topic",
            "alert",
            "alarm",
            fromSide="r",
            toSide="t",
            labelAt=0.3,
        )
    elif h == "ws":
        edge(
            f"a_al{h}_top",
            f"a_al{h}",
            "a_topic",
            "alert",
            "",
            fromSide="r",
            toSide="l",
            toAt=0.35,
            fromAt=0.35,
        )
    else:
        edge(
            f"a_al{h}_top",
            f"a_al{h}",
            "a_topic",
            "alert",
            "",
            fromSide="r",
            toSide="l",
            toAt=0.75,
            via=[[820, y + 28], [820, mid(A_TOP, 0.75)]],
        )
node(
    "a_gh",
    A_GH,
    "ops",
    "git-repository-light",
    "Deploy DEV",
    "ARN from pointer",
    "The deploy reads every pointer (cert_gate.py check) and passes the ARNs as parameters of the root stack; each monitoring stack gets its certificate ARN. Never from a file."
    + GH,
)
node(
    "a_dnsv",
    A_DNSV,
    "edge",
    "route-53",
    "Validation CNAMEs",
    "permanent records",
    "The validation records of the contract (validation-<host>, permanent true), applied by the DNS repository in its hosted zone. ACM needs them to renew a DNS-validated certificate.",
)
node(
    "a_topic",
    A_TOP,
    "ops",
    "sns-topic",
    "Alerts topic",
    "CloudWatch only, TLS",
    "AlertsTopic sns-useast2-oecalc-api-alerts-<env> in the nested stack AlertsStack, no customer key (an AWS managed key would block CloudWatch). AlertsTopicPolicy allows sns:Publish only from CloudWatch of the same account and denies any publish without TLS.",
)
node(
    "a_sub",
    A_SUB,
    "ops",
    "sns-email-notification",
    "Email subscriber",
    "SUPPORT_EMAIL",
    "AlertsEmailSubscription, protocol email. The address comes from the SUPPORT_EMAIL secret as the NoEcho parameter SupportEmail; it is never written in a file of the repository.",
)
node(
    "a_owner",
    A_OWN,
    "client",
    "user-light",
    "Owner",
    "reads the email",
    "The support address of the GitHub environment. The recipient must confirm the subscription once.",
)
edge(
    "a_gh_al",
    "a_gh",
    "a_alapi",
    "control",
    "certificate ARN",
    fromSide="r",
    toSide="t",
    labelAt=0.3,
)
edge(
    "a_dnsv_api",
    "a_dnsv",
    "a_api",
    "event",
    "renewal",
    fromSide="t",
    toSide="l",
    fromAt=0.3,
    via=[[at(A_DNSV, 0.3), 148]],
    labelAt=0.5,
)
edge("a_top_sub", "a_topic", "a_sub", "alert", "publish", fromSide="b", toSide="t")
edge("a_sub_own", "a_sub", "a_owner", "alert", "email", fromSide="l", toSide="r", labelAt=0.5)
scene(
    "5. Expiry alerts",
    "The alarm path: a certificate close to expiry sends an email. DNS-validated certificates renew by themselves, so an alarm means the renewal is stuck. Topic and alarms live in nested stacks of the root stack.",
    [
        step(
            "ACM reports the days left",
            "Every day ACM publishes DaysToExpiry for each certificate. Each alarm looks at the minimum over one day.",
            flow=[["a_api_al", "a_ws_al", "a_ai_al"]],
        ),
        step(
            "Each alarm watches its pointer",
            "Deploy DEV reads the pointers and passes each certificate ARN to its monitoring stack. The daily drift check compares every alarm's CertificateArn with its pointer.",
            flow=["a_gh_al"],
        ),
        step(
            "30 days left: first alarm",
            "The 30 day alarm of the api certificate goes into ALARM and notifies the alerts topic. With no data it stays OK.",
            flow=["a_alapi_top"],
            nodes={"a_alapi": {"badge": "ALARM", "bk": "bad"}},
        ),
        step(
            "The topic accepts only CloudWatch",
            "The topic policy lets only CloudWatch of the same account publish and denies any publish without TLS.",
            pulse=["a_topic"],
        ),
        step(
            "An email to the support address",
            "The email subscription delivers the alarm. It works only after the recipient confirmed the subscription email once.",
            flow=["a_top_sub", "a_sub_own"],
            alarm=["a_owner"],
        ),
        step(
            "Why it fires",
            "ACM renews a DNS-validated certificate on its own while its validation record exists. The record now lives in the DNS repository: check that it is still applied there.",
            flow=["a_dnsv_api"],
        ),
        step(
            "7 days: second alarm, then OK",
            "If nothing is done the 7 day alarm follows. When the renewed certificate is reported, both alarms return to OK and the topic sends that too.",
            nodes={"a_alapi": {"badge": "OK", "bk": "ok"}},
            flow=["a_alapi_top"],
        ),
        step(
            "ws and ai alarms (dev)",
            "WsMonitoringStack and AiMonitoringStack hold the same two alarms on the same topic; no extra subscription.",
            flow=[["a_alws_top", "a_alai_top"]],
        ),
    ],
)

# =====================================================================================================
# 6. Weights, retired backends and drift
# =====================================================================================================
begin("weights")
W_OWN, W_GH, W_DR = OUT(80), OUT(240), OUT(480)
W_CON, W_ST, W_DNS, W_REC = X(680, 240), X(240, 400), DNS(680), DNS(960)
W_OK, W_GONE, W_REG = OTH(120), OTH(280), OTH(440)
node(
    "w_owner",
    W_OWN,
    "client",
    "user-light",
    "Owner",
    "decides the split",
    "The owner changes the weights; no other repository changes them.",
)
node(
    "w_gh",
    W_GH,
    "ops",
    "git-repository-light",
    "Deploy DEV",
    "run by hand",
    "deploy-dev.yml. The weights are GitHub environment variables API_WEIGHT_<NAME>; unset counts as 0."
    + GH,
)
node(
    "w_drift",
    W_DR,
    "ops",
    "git-repository-light",
    "Drift check DEV",
    "daily 06:17 UTC",
    "drift-check.yml: read only, never applies. Its steps follow IAC_TOOL." + GH,
)
node(
    "w_con",
    W_CON,
    "data",
    "ssm-parameter-store",
    "DNS contract",
    "alias-api-<name>",
    "The alias records of the contract with their weights, written by the deploy.",
)
node(
    "w_stacks",
    W_ST,
    "ops",
    "cfn-stack",
    "Stacks",
    "certificates, root",
    "The certificates stack and the root stack with its nested stacks. Weights are not stack parameters.",
)
node(
    "w_dns",
    W_DNS,
    "edge",
    "route-53-hosted-zone",
    "DNS repository",
    "applies the contract",
    DNSREPO,
)
node(
    "w_rec",
    W_REC,
    "edge",
    "route-53",
    "api records",
    "weighted",
    "The weighted alias records of api.<web domain> in the DNS repository's hosted zone.",
)
node(
    "w_bok",
    W_OK,
    "compute",
    "generic-application-light",
    "Live backend",
    "still published",
    "A backend that keeps its registry parameters." + GENERIC,
)
node(
    "w_bgone",
    W_GONE,
    "compute",
    "generic-application-light",
    "Retired backend",
    "destroyed",
    "A backend repository that was destroyed: its registry parameters are gone." + GENERIC,
)
node(
    "w_reg",
    W_REG,
    "data",
    "ssm-parameter-store",
    "Backend registry",
    "api-backends/<name>/*",
    "/oecalc/<env>/api-backends/, written by the backends.",
)
edge("w_own_gh", "w_owner", "w_gh", "control", "API_WEIGHT_*", fromSide="b", toSide="t")
edge("w_gh_con", "w_gh", "w_con", "data", "publish", fromSide="r", toSide="l")
edge("w_con_dns", "w_con", "w_dns", "event", "read", fromSide="b", toSide="t", labelAt=0.5)
edge("w_dns_rec", "w_dns", "w_rec", "control", "apply", fromSide="r", toSide="l")
for i, nid in enumerate(("w_bok", "w_bgone")):
    f = 0.3 + 0.4 * i
    edge(
        f"w_rec_{nid[3:]}",
        "w_rec",
        nid,
        "data",
        "alias",
        fromSide="t",
        toSide="l",
        fromAt=f,
        labelAt=0.9,
    )
edge("w_gone_reg", "w_bgone", "w_reg", "data", "removes target", fromSide="b", toSide="t")
edge(
    "w_drift_st",
    "w_drift",
    "w_stacks",
    "control",
    "detect drift",
    fromSide="r",
    toSide="b",
    labelAt=0.4,
)
edge(
    "w_drift_con",
    "w_drift",
    "w_con",
    "control",
    "diff",
    fromSide="r",
    toSide="l",
    fromAt=0.2,
    toAt=0.85,
    via=[[480, mid(W_DR, 0.2)], [480, mid(W_CON, 0.85)]],
    labelAt=0.5,
)
scene(
    "6. Weights and drift",
    "Day-to-day operations: moving traffic between backends, retiring a destroyed backend, and the daily drift check.",
    [
        step(
            "The owner sets a weight",
            "A weight is a GitHub environment variable, not a file: API_WEIGHT_SLS, _ECS, _EKS or _INSTANCE, from 0 to 255. Then Deploy DEV (or PROD) is run by hand.",
            flow=["w_own_gh"],
        ),
        step(
            "The deploy rewrites the weighted records",
            "The stacks have nothing to change (empty change set or plan); the publish rewrites only the alias records whose weight changed.",
            flow=["w_gh_con"],
        ),
        step(
            "The DNS repository applies, traffic follows",
            "After the DNS repository applied the contract, new DNS answers follow the new weights.",
            flow=["w_con_dns", "w_dns_rec", ["w_rec_ok", "w_rec_gone"]],
        ),
        step(
            "A backend is destroyed",
            "Its repository removes its registry parameters with it. Its record still points to a target that no longer exists until this repository deploys again and the DNS repository applies.",
            flow=["w_gone_reg"],
            nodes={"w_bgone": {"mode": "down", "badge": "GONE", "bk": "bad"}},
        ),
        step(
            "The next deploy drops its record",
            "The backend is no longer published, so the contract has no alias-api-<name> for it: the publisher deletes that stale id and the DNS repository removes the record.",
            flow=["w_gh_con", "w_con_dns", "w_dns_rec"],
            edges={"w_rec_gone": "off"},
        ),
        step(
            "Never all zero",
            "If the remaining published backends all have weight 0, the contract builder refuses the run before any write. Raise a remaining weight first.",
            pulse=["w_gh"],
        ),
        step(
            "Daily drift check, both tools",
            "CloudFormation: drift detection on the certificates, root and nested stacks, the contract compared with the current inputs, and every alarm compared with its pointer. Terraform: plans of both units and the same contract comparison. Every comparison runs even after an earlier one fails; any difference fails the job.",
            flow=[["w_drift_st", "w_drift_con"]],
            alarm=["w_drift"],
        ),
    ],
)

# =====================================================================================================
# 7. Deploy with CloudFormation (dev today)
# =====================================================================================================
begin("release")
R_OWN, R_GH = OUT(80), OUT(260)
R_ROLE, R_REG, R_BKT = OTH(80), OTH(220), OTH(360)
R_PTR, R_CS, R_ST, R_AL, R_MON, R_CON = (
    X(300, 100),
    X(300, 300),
    X(600, 300),
    X(900, 180),
    X(900, 420),
    X(600, 500),
)
node(
    "r_owner",
    R_OWN,
    "client",
    "user-light",
    "Owner",
    "branch develop",
    "The owner runs Deploy DEV by hand from develop.",
)
node(
    "r_gh",
    R_GH,
    "ops",
    "git-repository-light",
    "GitHub Actions",
    "Deploy DEV, CFN",
    "deploy-dev.yml runs CI, then the reusable deploy.yml; IAC_TOOL cloudformation selects its CloudFormation steps. One run at a time per environment (concurrency group iac-dev)."
    + GH,
)
node(
    "r_role",
    R_ROLE,
    "auth",
    "iam-role",
    "Deployment role",
    "OIDC, foundation",
    "Role in the ROLE_ARN secret of the GitHub environment, assumed through OpenID Connect for 3600 seconds. Created by the account foundation, not here.",
)
node(
    "r_ptr",
    R_PTR,
    "data",
    "ssm-parameter-store",
    "Pointers",
    "certificate ARNs",
    "/oecalc/<env>/{api,ws,ai}-certificate-arn, written by the certificates stack. Read by cert_gate.py check.",
)
node(
    "r_reg",
    R_REG,
    "data",
    "ssm-parameter-store",
    "Backend registry",
    "api-backends/<name>/*",
    "Written by the backends; read recursively.",
)
node(
    "r_bucket",
    R_BKT,
    "data",
    "s3-bucket",
    "Packaging bucket",
    "add-on, one per account",
    "The SAM artifacts bucket of the account add-ons. The name is read at run time from the SSM parameter /addons/org/sam-artifacts/bucket-name and masked in the log.",
)
node(
    "r_cs",
    R_CS,
    "ops",
    "cfn-change-set",
    "Change set",
    "root and nested",
    "create-change-set with --include-nested-stacks and CAPABILITY_AUTO_EXPAND; parameters from the versioned file plus SUPPORT_EMAIL and the three certificate ARNs.",
)
node("r_stack", R_ST, "ops", "cfn-stack", "Main root stack", "api-hostname-<env>", ROOT)
node(
    "r_alerts",
    R_AL,
    "ops",
    "sns-topic",
    "Alerts stack",
    "nested: topic, email",
    "AlertsStack (nested/alerts.yaml): topic, topic policy and email subscription. Output AlertsTopicArn.",
)
node(
    "r_mon",
    R_MON,
    "ops",
    "cw-alarm",
    "Monitoring stacks",
    "nested, per host",
    "ApiMonitoringStack, and WsMonitoringStack and AiMonitoringStack in dev (nested/monitoring.yaml): two expiry alarms each.",
)
node(
    "r_con",
    R_CON,
    "data",
    "ssm-parameter-store",
    "DNS contract",
    "alias records",
    "Alias records under /oecalc/<env>/dns-contract, read by the DNS repository.",
)
edge("r_own_gh", "r_owner", "r_gh", "control", "runs", fromSide="b", toSide="t")
edge(
    "r_gh_role",
    "r_gh",
    "r_role",
    "event",
    "OIDC",
    fromSide="t",
    toSide="t",
    fromAt=0.8,
    via=[[at(R_GH, 0.8), 52], [cx(R_ROLE), 52]],
    labelAt=0.5,
)
edge(
    "r_gh_ptr",
    "r_gh",
    "r_ptr",
    "call",
    "fail fast",
    fromSide="r",
    toSide="l",
    fromAt=0.15,
    via=[[250, mid(R_GH, 0.15)], [250, mid(R_PTR)]],
    labelAt=0.45,
)
edge(
    "r_gh_reg",
    "r_gh",
    "r_reg",
    "call",
    "read registry",
    fromSide="r",
    toSide="l",
    fromAt=0.4,
    via=[[1110, mid(R_GH, 0.4)], [1110, mid(R_REG)]],
    labelAt=0.45,
)
edge(
    "r_gh_bkt",
    "r_gh",
    "r_bucket",
    "data",
    "package",
    fromSide="b",
    toSide="b",
    fromAt=0.3,
    via=[[at(R_GH, 0.3), 596], [cx(R_BKT), 596]],
    labelAt=0.75,
)
edge("r_gh_cs", "r_gh", "r_cs", "control", "create", fromSide="r", toSide="l", fromAt=0.8, toAt=0.5)
edge("r_cs_st", "r_cs", "r_stack", "control", "execute", fromSide="r", toSide="l")
edge("r_st_al", "r_stack", "r_alerts", "control", "", fromSide="r", toSide="l", fromAt=0.25)
edge("r_st_mon", "r_stack", "r_mon", "control", "", fromSide="r", toSide="l", fromAt=0.75)
edge(
    "r_al_mon", "r_alerts", "r_mon", "data", "AlertsTopicArn", fromSide="b", toSide="t", labelAt=0.5
)
edge(
    "r_gh_con",
    "r_gh",
    "r_con",
    "data",
    "publish last",
    fromSide="b",
    toSide="l",
    fromAt=0.7,
    labelAt=0.75,
)
scene(
    "7. Deploy (CloudFormation)",
    "How dev is deployed today: Deploy DEV with IAC_TOOL cloudformation. Everything is checked before the first write, the root stack is changed through one guarded change set with its nested stacks, and the alias records come last.",
    [
        step(
            "The owner starts it on develop",
            "Run workflow of Deploy DEV. CI runs first; the deploy needs it green. A push deploys only when DEPLOY_ON_PUSH is 'true' (false today).",
            flow=["r_own_gh"],
        ),
        step(
            "Front checks, short-lived credentials",
            "Branch develop for dev, IAC_TOOL, configuration and the host rule are checked before AWS; then the role is assumed through OIDC and the account must equal AWS_ACCOUNT_ID.",
            flow=["r_gh_role", "~r_gh_role"],
        ),
        step(
            "Certificates first",
            "cert_gate.py check: every needed pointer must exist and its certificate must be ISSUED, otherwise the run stops with 'run Certificates DEV and the DNS repository first'.",
            flow=["r_gh_ptr", "~r_gh_ptr"],
        ),
        step(
            "Registry and contract checked",
            "The registry is read and the alias contract is built in memory; any read error or bad value stops the run before the first write.",
            flow=["r_gh_reg", "~r_gh_reg"],
        ),
        step(
            "Nested templates packaged",
            "head-bucket first proves the baseline bucket belongs to this account; then aws cloudformation package uploads nested/alerts.yaml and nested/monitoring.yaml under the prefix of this repository and environment.",
            flow=["r_gh_bkt"],
        ),
        step(
            "One change set, nested included",
            "The mode follows the stack status (create, update; dev recreates a rolled-back first creation, prod stops). The change set includes the nested stacks.",
            flow=["r_gh_cs"],
        ),
        step(
            "Guard over root and nested",
            "changeset_guard.py reads the root and every nested change set: any removal or replacement, a child stack that goes away or one modified without a nested change set is refused and the change set deleted.",
            pulse=["r_cs"],
        ),
        step(
            "Execute and wait",
            "The change set runs; the alerts stack passes AlertsTopicArn to the monitoring stacks. The wait is bounded to 40 minutes; a failed status lists the first failed events.",
            flow=["r_cs_st", ["r_st_al", "r_st_mon"], "r_al_mon"],
        ),
        step(
            "Alias records last",
            "contract_publisher.py publishes the changed alias records, also when the change set was empty. The artifact dns-contract-dev keeps a copy for 30 days.",
            flow=["r_gh_con"],
        ),
    ],
)

# =====================================================================================================
# 8. Terraform path (same workflows, IAC_TOOL terraform)
# =====================================================================================================
begin("pipeline")
P_REV, P_GH = OUT(80), OUT(300)
P_ROLE, P_STATE = OTH(80), OTH(440)
P_CU, P_MU, P_GD, P_CERT, P_ALM, P_CON = (
    X(300, 160),
    X(300, 400),
    X(600, 280),
    X(900, 160),
    X(900, 400),
    X(600, 520),
)
node(
    "p_rev",
    P_REV,
    "client",
    "user-light",
    "Reviewer",
    "if configured",
    "Required reviewers of the prod GitHub environment: deploy-prod.yml and certificates-prod.yml say it should have them; whether they are configured is not in the repository.",
)
node(
    "p_gh",
    P_GH,
    "ops",
    "git-repository-light",
    "GitHub Actions",
    "both workflows",
    "The same workflows as scene 7: with IAC_TOOL terraform (or unset) they run their Terraform steps."
    + GH,
)
node(
    "p_role",
    P_ROLE,
    "auth",
    "iam-role",
    "Deployment role",
    "OIDC, foundation",
    "Role in the ROLE_ARN secret, assumed through OpenID Connect. Created by the account foundation.",
)
node(
    "p_state",
    P_STATE,
    "data",
    "s3-bucket",
    "State bucket",
    "one key per unit",
    "bckt-useast2-tf-state-<env>-<account-id>, keys over-engineered-simple-calculator-shared-resources/<env>/us-east-2/edge/{certificates,api-hostname}/terraform.tfstate (root.hcl). Account foundation.",
)
node(
    "p_cu",
    P_CU,
    "ops",
    "generic-application-light",
    "Certificates unit",
    "edge/certificates",
    "aws/terraform/environments/<env>/us-east-2/edge/certificates with the module certificates: api and ws certificates, their validation (waits for ISSUED) and the pointers. No ai (deviation D1)."
    + GENERIC,
)
node(
    "p_mu",
    P_MU,
    "ops",
    "generic-application-light",
    "Main unit",
    "edge/api-hostname",
    "aws/terraform/environments/<env>/us-east-2/edge/api-hostname with the module api-hostname: topic, policy, subscription and the expiry alarms. Reads the ARNs through its dependency on the certificates unit."
    + GENERIC,
)
node(
    "p_guard",
    P_GD,
    "ops",
    "generic-application-light",
    "plan_guard.py",
    "refuses deletes",
    "aws/scripts/plan_guard.py check on the plan JSON: any delete or replacement is refused, with no exception; certificates and pointers are named apart."
    + GENERIC,
)
node(
    "p_certs",
    P_CERT,
    "auth",
    "certificate-manager",
    "Certificates",
    "api, ws, pointers",
    "aws_acm_certificate api and ws, aws_acm_certificate_validation, aws_ssm_parameter pointers (value from the validation resource, so only after ISSUED).",
)
node(
    "p_alarm",
    P_ALM,
    "ops",
    "cw-alarm",
    "Topic and alarms",
    "api, ws",
    "aws_sns_topic, policy, email subscription and aws_cloudwatch_metric_alarm for 30 and 7 days of each certificate.",
)
node(
    "p_con",
    P_CON,
    "data",
    "ssm-parameter-store",
    "DNS contract",
    "validation, alias",
    "The same contract parameters as with CloudFormation.",
)
edge("p_rev_gh", "p_rev", "p_gh", "control", "approve", fromSide="b", toSide="t")
edge(
    "p_gh_role",
    "p_gh",
    "p_role",
    "event",
    "OIDC",
    fromSide="t",
    toSide="t",
    fromAt=0.8,
    via=[[at(P_GH, 0.8), 52], [cx(P_ROLE), 52]],
    labelAt=0.5,
)
edge(
    "p_gh_cu",
    "p_gh",
    "p_cu",
    "control",
    "Certificates",
    fromSide="r",
    toSide="l",
    fromAt=0.2,
    labelAt=0.6,
)
edge(
    "p_gh_mu",
    "p_gh",
    "p_mu",
    "control",
    "Deploy",
    fromSide="r",
    toSide="l",
    fromAt=0.8,
    labelAt=0.6,
)
edge("p_cu_mu", "p_cu", "p_mu", "data", "ARNs", fromSide="b", toSide="t", labelAt=0.5)
edge("p_cu_gd", "p_cu", "p_guard", "control", "plan JSON", fromSide="r", toSide="l", toAt=0.3)
edge("p_mu_gd", "p_mu", "p_guard", "control", "", fromSide="r", toSide="l", toAt=0.7)
edge("p_gd_cert", "p_guard", "p_certs", "control", "apply", fromSide="r", toSide="l", fromAt=0.3)
edge("p_gd_alm", "p_guard", "p_alarm", "control", "apply", fromSide="r", toSide="l", fromAt=0.7)
edge(
    "p_mu_state",
    "p_mu",
    "p_state",
    "data",
    "state",
    fromSide="r",
    toSide="l",
    fromAt=0.8,
    via=[[560, mid(P_MU, 0.8)], [560, 480], [LANE_X, 480], [LANE_X, mid(P_STATE, 0.7)]],
    toAt=0.7,
    labelAt=0.6,
)
edge("p_gh_con", "p_gh", "p_con", "data", "publish", fromSide="b", toSide="l", labelAt=0.75)
scene(
    "8. Terraform path",
    "The same workflows with IAC_TOOL terraform (or unset): two Terragrunt units instead of two stacks, the plan guard instead of the change-set guard, the same DNS contract. dev uses CloudFormation; the tool of prod is not written in the repository.",
    [
        step(
            "Same workflows, other steps",
            "The front checks resolve IAC_TOOL. terraform or unset runs the Terraform steps of Certificates, Deploy, the drift check and Destroy DEV.",
            pulse=["p_gh"],
        ),
        step(
            "Approval, if configured",
            "Deploy PROD and Certificates PROD use the prod GitHub environment. If required reviewers are configured there, the job waits for an approval before it starts.",
            flow=["p_rev_gh"],
        ),
        step(
            "Short-lived credentials",
            "The job assumes the deployment role through OIDC and stops if the account is not AWS_ACCOUNT_ID.",
            flow=["p_gh_role", "~p_gh_role"],
        ),
        step(
            "Certificates: two applies",
            "Certificates <ENV> plans and applies only the certificates, publishes their validation records, then applies the full unit, which waits for ISSUED (CERT_WAIT_MINUTES, at most 40 minutes) and creates the pointers. Each plan passes the guard.",
            flow=["p_gh_cu", "p_cu_gd", "p_gd_cert"],
        ),
        step(
            "The main unit reads the ARNs",
            "Deploy <ENV> checks the pointers first; the main unit gets the certificate ARNs through its Terragrunt dependency on the certificates unit.",
            flow=["p_cu_mu"],
        ),
        step(
            "One saved plan, guarded",
            "terragrunt plan -out=tfplan of the main unit against its state; plan_guard.py refuses any delete or replacement.",
            flow=["p_gh_mu", "p_mu_state", "p_mu_gd"],
        ),
        step(
            "Apply the same file",
            "terragrunt apply tfplan applies exactly what the guard checked: topic and alarms.",
            flow=["p_gd_alm"],
        ),
        step(
            "Alias records last",
            "Same publish as with CloudFormation, without ai (Terraform has no ai host, deviation D1).",
            flow=["p_gh_con"],
        ),
        step(
            "prod: one manual check first",
            "prod was never deployed. Before the first run, a read-only listing of the prod state bucket must show nothing at the old state key (README); it has not been run yet.",
            pulse=["p_state"],
        ),
    ],
)

# =====================================================================================================
# 9. Migrations and teardown
# =====================================================================================================
begin("moves")
M_OWN, M_GH = OUT(80), OUT(300)
M_WEB, M_BACK, M_STATE = OTH(80), OTH(220), OTH(360)
M_TF, M_ROOT, M_CERT, M_CON, M_DNS = X(300, 120), X(300, 300), X(300, 460), X(700, 380), DNS(700)
node(
    "m_owner",
    M_OWN,
    "client",
    "user-light",
    "Owner",
    "decides the tool",
    "Only the owner switches tools or destroys an environment.",
)
node(
    "m_gh",
    M_GH,
    "ops",
    "git-repository-light",
    "Destroy DEV",
    "plan, then destroy",
    "destroy-dev.yml: manual, develop only, mode plan by default, mode destroy needs the repository name typed. prod has no destroy workflow. Its steps follow IAC_TOOL."
    + GH,
)
node(
    "m_web",
    M_WEB,
    "client",
    "git-repository-light",
    "Web page repo",
    "old owner of the edge",
    "over-engineered-simple-calculator-webpage held the API edge in its Terraform state until 2026-10-07."
    + GH,
)
node(
    "m_back",
    M_BACK,
    "compute",
    "generic-application-light",
    "Backends",
    "destroyed first",
    "The backend repositories that read the certificates and publish targets." + GENERIC,
)
node(
    "m_state",
    M_STATE,
    "data",
    "s3-bucket",
    "State bucket",
    "Terraform states",
    "Account foundation. Holds the Terraform states of the units (none for dev today).",
)
node(
    "m_tf",
    M_TF,
    "ops",
    "generic-application-light",
    "Terraform units",
    "certificates, main",
    "aws/terraform/environments/<env>/us-east-2/edge/certificates and edge/api-hostname." + GENERIC,
)
node("m_root", M_ROOT, "ops", "cfn-stack", "Main root stack", "and nested stacks", ROOT)
node("m_cert", M_CERT, "ops", "cfn-stack", "Certificates", "stack and pointers", CERTS)
node(
    "m_con",
    M_CON,
    "data",
    "ssm-parameter-store",
    "Contract params",
    "own tag only",
    "Parameters under /oecalc/dev/dns-contract: only those tagged repo-name of this repository are deleted; any other is kept with a warning.",
)
node("m_dns", M_DNS, "edge", "route-53-hosted-zone", "DNS repository", "keeps its records", DNSREPO)
edge(
    "m_web_tf",
    "m_web",
    "m_tf",
    "event",
    "import, 2026-10-07",
    fromSide="l",
    toSide="t",
    via=[[cx(M_TF), mid(M_WEB)]],
    labelAt=0.4,
)
edge(
    "m_tf_state",
    "m_tf",
    "m_state",
    "data",
    "state keys",
    fromSide="r",
    toSide="l",
    fromAt=0.7,
    via=[[LANE_X - 10, mid(M_TF, 0.7)], [LANE_X - 10, mid(M_STATE)]],
    labelAt=0.5,
)
edge("m_own_gh", "m_owner", "m_gh", "control", "runs", fromSide="b", toSide="t")
edge(
    "m_back_gh",
    "m_back",
    "m_gh",
    "event",
    "none published?",
    fromSide="l",
    toSide="t",
    toAt=0.85,
    via=[[1080, mid(M_BACK)], [1080, 270], [at(M_GH, 0.85), 270]],
    labelAt=0.3,
)
edge("m_gh_root", "m_gh", "m_root", "control", "1. delete", fromSide="r", toSide="l", fromAt=0.5)
edge(
    "m_gh_cert",
    "m_gh",
    "m_cert",
    "control",
    "2. delete",
    fromSide="r",
    toSide="l",
    fromAt=0.85,
    labelAt=0.6,
)
edge(
    "m_gh_con",
    "m_gh",
    "m_con",
    "control",
    "3. own params",
    fromSide="b",
    toSide="l",
    fromAt=0.5,
    labelAt=0.7,
)
edge("m_con_dns", "m_con", "m_dns", "event", "records stay", fromSide="b", toSide="t", labelAt=0.4)
scene(
    "9. Migrations, teardown",
    "How ownership of the edge moved into this repository and between tools, and how Destroy DEV takes it down in order.",
    [
        step(
            "2026-10-07: the edge moves here",
            "The API edge left the Terraform state of the web page repository: this repository imported every resource (docs/migrations/001-move-api-edge) with a plan that had no delete and no replacement; the old owner only forgot them.",
            flow=["m_web_tf"],
        ),
        step(
            "One state key per unit",
            "Spec 006 split the Terraform edge into the units edge/certificates and edge/api-hostname, each with its own key in the state bucket of the environment. dev has no Terraform state today.",
            flow=["m_tf_state"],
        ),
        step(
            "One tool at a time",
            "IAC_TOOL of the GitHub environment decides which steps every workflow runs: cloudformation (dev) or terraform. Both tools create the same names, so switching is destroy with one tool, then deploy with the other; the certificate ARNs change.",
            flow=["m_own_gh"],
            nodes={"m_tf": {"mode": "standby", "badge": "NOT IN DEV", "bk": "idle"}},
        ),
        step(
            "Teardown: backends first",
            "Order across repositories: the backends, then the web page, then this repository. Destroy DEV refuses mode destroy while any backend is still published in the registry.",
            flow=["m_back_gh"],
            nodes={"m_back": {"mode": "down", "badge": "DESTROYED", "bk": "bad"}},
        ),
        step(
            "Mode plan first",
            "The default mode only lists what would be deleted: the root stack with its nested stacks, the certificates stack and the contract parameters (logical ids and types only).",
            pulse=["m_gh"],
        ),
        step(
            "Root stack, then certificates",
            "Mode destroy deletes the root stack first (topic and alarms go with the nested stacks), then the certificates stack with its pointers, and checks that every pointer is gone.",
            flow=["m_gh_root", "m_gh_cert"],
        ),
        step(
            "Own contract parameters, not DNS",
            "It deletes the contract parameters tagged with this repository. DNS records are not touched: the DNS repository owns them and removes them when it applies.",
            flow=["m_gh_con", "m_con_dns"],
        ),
        step(
            "Leftovers and the final check",
            "Unused dev certificates of this repository that no stack removed are deleted (one in use fails the job); post_destroy_check.py then looks for anything tagged with this repository and dev.",
            pulse=["m_cert"],
        ),
    ],
)

# =====================================================================================================
# 10. Stacks
# =====================================================================================================
begin("stacks")
S_WF, S_CERT, S_ROOT, S_AL, S_MON, S_CON, S_REG, S_DNS = (
    OUT(300),
    X(300, 100),
    X(300, 360),
    X(640, 300),
    X(640, 440),
    X(640, 520),
    OTH(480),
    DNS(640),
)
node(
    "s_wf",
    S_WF,
    "ops",
    "git-repository-light",
    "GitHub workflows",
    "Certificates/Deploy",
    "Certificates <ENV> deploys the certificates stack, Deploy <ENV> the root stack; both publish their kind of the DNS contract."
    + GH,
)
node("s_cert", S_CERT, "ops", "cfn-stack", "Certificates", "stack, own workflow", CERTS)
node("s_root", S_ROOT, "ops", "cfn-stack", "Main root stack", "api-hostname", ROOT)
node(
    "s_alerts",
    S_AL,
    "ops",
    "cfn-stack",
    "Alerts",
    "nested stack",
    "AlertsStack from nested/alerts.yaml: topic, policy, email subscription.",
)
node(
    "s_mon",
    S_MON,
    "ops",
    "cfn-stack",
    "Monitoring",
    "nested, one per host",
    "ApiMonitoringStack (and WsMonitoringStack, AiMonitoringStack in dev) from nested/monitoring.yaml: two expiry alarms each.",
)
node(
    "s_con",
    S_CON,
    "data",
    "ssm-parameter-store",
    "DNS contract",
    "not in a stack",
    "/oecalc/<env>/dns-contract/records/* and manifests/*, written by the workflows with contract_publisher.py, outside every stack and state.",
)
node(
    "s_reg",
    S_REG,
    "data",
    "ssm-parameter-store",
    "Backend registry",
    "api-backends/<name>/*",
    "Written by the backends below, read by the deploy workflow (not by a stack).",
)
node(
    "s_dns", S_DNS, "edge", "route-53-hosted-zone", "DNS repository", "reads the contract", DNSREPO
)
for i, (nid, o) in enumerate(OTHER.items()):
    node(nid, OTH(o["y"]), "client", o["icon"], o["title"], o["sub"], o["detail"])
    vx = 980 + 30 * i
    edge(
        f"{nid}_p",
        "s_cert",
        nid,
        "event",
        ", ".join(o["pointers"]),
        fromSide="r",
        toSide="l",
        fromAt=0.25 + 0.25 * i,
        toAt=0.3,
        via=[[vx, mid(S_CERT, 0.25 + 0.25 * i)], [vx, mid(OTH(o["y"]), 0.3)]],
        labelAt=0.85,
    )
    edge(
        f"{nid}_r",
        nid,
        "s_reg",
        "data",
        "api-backends/*" if i == 0 else "",
        fromSide="l",
        toSide="l",
        fromAt=0.75,
        toAt=0.25 + 0.25 * i,
        via=[[1120 + 6 * i, mid(OTH(o["y"]), 0.75)], [1120 + 6 * i, mid(S_REG, 0.25 + 0.25 * i)]],
        labelAt=0.15,
    )
edge(
    "s_wf_cert",
    "s_wf",
    "s_cert",
    "control",
    "Certificates",
    fromSide="t",
    toSide="l",
    fromAt=0.5,
    labelAt=0.3,
)
edge(
    "s_wf_root",
    "s_wf",
    "s_root",
    "control",
    "Deploy",
    fromSide="r",
    toSide="l",
    fromAt=0.5,
    toAt=0.4,
)
edge("s_root_al", "s_root", "s_alerts", "control", "nests", fromSide="r", toSide="l", fromAt=0.25)
edge("s_root_mon", "s_root", "s_mon", "control", "", fromSide="r", toSide="l", fromAt=0.75)
edge(
    "s_al_mon", "s_alerts", "s_mon", "data", "AlertsTopicArn", fromSide="b", toSide="t", labelAt=0.5
)
edge(
    "s_reg_wf",
    "s_reg",
    "s_wf",
    "call",
    "read at deploy",
    fromSide="b",
    toSide="b",
    via=[[cx(S_REG), 600], [cx(S_WF), 600]],
    labelAt=0.3,
)
edge(
    "s_wf_con",
    "s_wf",
    "s_con",
    "data",
    "publish",
    fromSide="b",
    toSide="l",
    fromAt=0.75,
    labelAt=0.8,
)
edge("s_con_dns", "s_con", "s_dns", "event", "read, apply", fromSide="b", toSide="t", labelAt=0.4)
POINTER_EDGES = [f"{n}_p" for n in OTHER]
REGISTRY_EDGES = [f"{n}_r" for n in OTHER]
scene(
    "10. Stacks",
    "What is deployed with CloudFormation per environment: two stacks, the root with nested stacks. The dashed lines are the SSM contracts with the other repositories; the table below lists every resource.",
    [
        step(
            "Two stacks per environment",
            "stk-useast2-oecalc-certificates-<env> (workflow Certificates <ENV>) and stk-useast2-oecalc-api-hostname-<env> (workflow Deploy <ENV>). No transform; the root needs CAPABILITY_AUTO_EXPAND for its nested stacks. The Terraform units are not stacks and are not counted.",
            flow=["s_wf_cert", "s_wf_root"],
        ),
        step(
            "The root only nests",
            "AlertsStack and one monitoring stack per host (ws and ai only in dev). The topic ARN goes from the alerts stack to the monitoring stacks as a nested output, not an export. Nested stack names are generated by CloudFormation.",
            flow=[["s_root_al", "s_root_mon"], "s_al_mon"],
        ),
        step(
            "What it publishes",
            "No output is exported: the backends read the SSM pointers of the certificates stack.",
            flow=[POINTER_EDGES],
            fill="pointers",
        ),
        step(
            "What it reads",
            "The backends publish their targets in the registry; the deploy workflow reads it to build the contract. No stack reads it.",
            flow=[REGISTRY_EDGES, "s_reg_wf"],
            fill="registry",
        ),
        step(
            "The contract is outside the stacks",
            "The DNS contract parameters are written by the workflows, not by a stack, and read by the DNS repository in the shared-services account.",
            flow=["s_wf_con", "s_con_dns"],
        ),
        step(
            "The whole set",
            "dev: 3 certificates, 3 pointers, the topic set, 6 alarms, 4 nested stacks. prod: 1 certificate, 1 pointer, the topic set, 2 alarms, 2 nested stacks (docs/architecture.md). List one with aws cloudformation list-stack-resources.",
            pulse=["s_cert", "s_root", "s_alerts", "s_mon"],
        ),
    ],
)
