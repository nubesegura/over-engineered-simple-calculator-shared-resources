"""Scenes of the architecture page: nodes, edges and the steps of each scenario, drawn from what is built.

Each node and edge belongs to one scene (its id starts with the scene prefix). build.py hides everything else at
the start of a scene, so every scene can place its own nodes in the shared zones of layout.py.
Every claim in a caption must be traceable to aws/cloudformation/, .github/, aws/scripts/ or docs/; the README lists
the sources and what was left out.
"""

from typing import Any

from layout import LANE_X, OTH, OUT, C, X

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


def cx(slot: dict[str, int]) -> int:
    """Centre x of a slot."""
    return slot["x"] + slot["w"] // 2


GENERIC = " No official icon for it: generic AWS application icon."
STACK = "Stack oecalc-shared-api-hostname-<env> (aws/cloudformation/template.yaml)."
APIGW_DOC = "Endpoint type from docs/architecture.drawio; that repository owns it."

# =====================================================================================================
# 1. API request
# =====================================================================================================
begin("request")
node(
    "q_browser",
    OUT(340),
    "client",
    "client-light",
    "Browser",
    "web page user",
    "The calculator web page of the webpage repository, running in a browser. It only knows the host name api.<web domain>.",
)
node(
    "q_rec",
    C(1, 340),
    "edge",
    "route-53",
    "api.<web domain>",
    "weighted A aliases",
    "Route 53 records ApiRecordSls, ApiRecordEcs, ApiRecordEks and ApiRecordEc2 in the hosted zone of the environment: one weighted A alias per backend that published its target, set identifier = backend name, weight 0 to 255, target health evaluation off. "
    + STACK,
)
node(
    "q_cert",
    C(2, 600),
    "auth",
    "certificate-manager",
    "api certificate",
    "ACM, regional",
    "ApiCertificate: regional ACM certificate for api.<web domain>, RSA 2048, DNS validated, renewed by ACM. Each backend attaches it to its own custom domain. "
    + STACK,
)
node(
    "q_sls",
    OTH(160),
    "compute",
    "api-gateway",
    "sls backend",
    "API Gateway domain",
    "Serverless version, other repository. Its API Gateway custom domain is the alias target of the sls record. "
    + APIGW_DOC,
)
node(
    "q_ecs",
    OTH(280),
    "compute",
    "alb",
    "ecs backend",
    "load balancer, HTTPS",
    "ECS Fargate version, other repository. Its Application Load Balancer is the alias target of the ecs record. "
    + APIGW_DOC,
)
node(
    "q_eks",
    OTH(400),
    "compute",
    "generic-application-light",
    "eks backend",
    "same contract",
    "EKS version, other repository. It gets a record as soon as it publishes its target under /oecalc/<env>/api-backends/eks/."
    + GENERIC,
)
node(
    "q_ec2",
    OTH(520),
    "compute",
    "generic-application-light",
    "ec2 backend",
    "same contract, later",
    "EC2 version, planned in the README. It gets a record only once it publishes its target under /oecalc/<env>/api-backends/ec2/."
    + GENERIC,
)
edge("q_br_rec", "q_browser", "q_rec", "call", "DNS", fromSide="r", toSide="l")
for i, b in enumerate(("sls", "ecs", "eks", "ec2")):
    vx = 900 + 40 * i
    edge(
        f"q_rec_{b}",
        "q_rec",
        f"q_{b}",
        "data",
        "weight" if b == "sls" else "",
        fromSide="r",
        toSide="l",
        fromAt=0.2 + 0.2 * i,
        via=[[vx, 340 + 56 * (0.2 + 0.2 * i)], [vx, 188 + 120 * i]],
        labelAt=0.85,
    )
edge(
    "q_br_sls",
    "q_browser",
    "q_sls",
    "call",
    "HTTPS 443",
    fromSide="t",
    toSide="t",
    via=[[cx(OUT(340)), 100], [cx(OTH(160)), 100]],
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
    fromAt=0.5,
    toAt=0.85,
    via=[[LANE_X, 628], [LANE_X, 208]],
    labelAt=0.3,
)
scene(
    "1. API request",
    "How a calculation finds its backend. This repository owns only the name, the weights and the certificate; the backends are other repositories.",
    [
        step(
            "The browser looks up the API name",
            "The web page calls api.<web domain>. The DNS question reaches the hosted zone of the environment, where this repository keeps one weighted record per backend.",
            flow=["q_br_rec", "~q_br_rec"],
        ),
        step(
            "Route 53 answers by weight",
            "Each record has a weight from 0 to 255 (API_WEIGHT_<NAME>), so the answers split in that ratio. Weight 0 gets no traffic; a backend that never published its target has no record at all.",
            flow=[["q_rec_sls", "q_rec_ecs", "q_rec_eks", "q_rec_ec2"]],
        ),
        step(
            "No health check on purpose",
            "Target health evaluation is off: a failing backend keeps its share instead of being hidden silently. Moving traffic away is a weight change (scene 6).",
            pulse=["q_rec"],
        ),
        step(
            "HTTPS straight to the backend",
            "Say the answer was the sls alias. The browser opens HTTPS to that backend's custom domain; this repository is not on the request path any more.",
            flow=["q_br_sls"],
        ),
        step(
            "The backend shows the shared certificate",
            "The sls custom domain presents the api certificate issued here, so every backend answers with the same name and certificate. Scene 3 shows how a backend gets it.",
            flow=["q_cert_sls"],
        ),
        step(
            "The answer comes back",
            "The response goes from the backend to the browser. A change of weights only affects new DNS answers, after the alias TTL.",
            flow=["~q_br_sls"],
        ),
    ],
)

# =====================================================================================================
# 2. ws and ai hosts
# =====================================================================================================
begin("hosts")
node(
    "h_browser",
    OUT(340),
    "client",
    "client-light",
    "Client",
    "browser or app",
    "A client of the WebSocket host or of the AI host. Both host names are public.",
)
node(
    "h_ws",
    C(1, 200),
    "edge",
    "route-53",
    "ws.<web domain>",
    "simple A alias",
    "WsRecord: one simple A alias (no weight, no set identifier) to the API Gateway regional domain published by the WebSocket backend. Created only when WsHostEnabled is true and both registry values are present. "
    + STACK,
    badge="DEV",
    bk="info",
)
node(
    "h_wscert",
    C(2, 300),
    "auth",
    "certificate-manager",
    "ws certificate",
    "ACM, regional",
    "WsCertificate: regional ACM certificate for ws.<web domain>, DNS validated. Condition IsWsHostEnabled (true in dev, false in prod).",
    badge="DEV",
    bk="info",
)
node(
    "h_wsb",
    OTH(200),
    "compute",
    "api-gateway",
    "WebSocket backend",
    "API Gateway WebSocket",
    "WebSocket repository (other repository). Its API Gateway custom domain ws.<web domain> uses the ws certificate.",
)
node(
    "h_ai",
    C(1, 480),
    "edge",
    "route-53",
    "ai.<web domain>",
    "simple A alias",
    "AiRecord: one simple A alias to the API Gateway regional domain published by the AI backend. Created only when AiHostEnabled is true and both registry values are present and not the literal none. "
    + STACK,
    badge="DEV",
    bk="info",
)
node(
    "h_aicert",
    C(2, 380),
    "auth",
    "certificate-manager",
    "ai certificate",
    "ACM, regional",
    "AiCertificate: regional ACM certificate for ai.<web domain>, DNS validated. Only in the CloudFormation template (no Terraform twin, deviation D1). Condition IsAiHostEnabled (true in dev, false in prod).",
    badge="DEV",
    bk="info",
)
node(
    "h_aib",
    OTH(480),
    "compute",
    "api-gateway",
    "AI backend",
    "API Gateway, REST",
    "AI repository (other repository): a REST API behind the custom domain ai.<web domain> (docs/technical.md).",
)
node(
    "h_reg",
    OTH(640),
    "data",
    "ssm-parameter-store",
    "ai target in SSM",
    "none while disabled",
    "/oecalc/<env>/api-backends/ai/dns-name and hosted-zone-id, written by the AI backend. They hold the literal none while its custom domain is disabled.",
)
edge("h_br_ws", "h_browser", "h_ws", "call", "DNS", fromSide="r", toSide="l", fromAt=0.3)
edge("h_ws_wsb", "h_ws", "h_wsb", "data", "alias", fromSide="r", toSide="l", labelAt=0.8)
edge(
    "h_br_wsb",
    "h_browser",
    "h_wsb",
    "call",
    "WSS 443",
    fromSide="t",
    toSide="t",
    via=[[cx(OUT(340)), 150], [cx(OTH(200)), 150]],
    labelAt=0.5,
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
    via=[[LANE_X, 328], [LANE_X, 245]],
    labelAt=0.3,
)
edge("h_br_ai", "h_browser", "h_ai", "call", "DNS", fromSide="r", toSide="l", fromAt=0.7)
edge("h_ai_aib", "h_ai", "h_aib", "data", "alias", fromSide="r", toSide="l", labelAt=0.8)
edge(
    "h_br_aib",
    "h_browser",
    "h_aib",
    "call",
    "HTTPS 443",
    fromSide="b",
    toSide="b",
    via=[[cx(OUT(340)), 600], [cx(OTH(480)) - 40, 600]],
    toAt=0.32,
    labelAt=0.5,
)
edge(
    "h_aicert_aib",
    "h_aicert",
    "h_aib",
    "data",
    "certificate",
    fromSide="r",
    toSide="l",
    toAt=0.2,
    via=[[LANE_X, 408], [LANE_X, 491]],
    labelAt=0.3,
)
edge(
    "h_reg_ai",
    "h_reg",
    "h_ai",
    "event",
    "read at deploy",
    fromSide="l",
    toSide="b",
    via=[[cx(C(1, 480)), 668]],
    labelAt=0.3,
)
scene(
    "2. ws and ai hosts",
    "The two single-backend hosts of dev: ws.<web domain> for the WebSocket API and ai.<web domain> for the AI API. Same pattern as api, without weights.",
    [
        step(
            "ws.<web domain> resolves",
            "The client asks for the WebSocket host. WsRecord is a simple alias: there is one WebSocket backend, so no weights.",
            flow=["h_br_ws", "~h_br_ws", "h_ws_wsb"],
        ),
        step(
            "Secure WebSocket to the backend",
            "The client connects to the WebSocket backend's custom domain, which presents the ws certificate issued here.",
            flow=["h_br_wsb", "h_wscert_wsb"],
        ),
        step(
            "ai.<web domain> resolves",
            "Same for the AI host: AiRecord points to the regional API Gateway domain of the AI backend. It is never part of the weighted api set.",
            flow=["h_br_ai", "~h_br_ai", "h_ai_aib"],
        ),
        step(
            "HTTPS with the ai certificate",
            "The AI backend presents the ai certificate. The documented check after a deploy: a request without a token gets 401 from the backend.",
            flow=["h_br_aib", "h_aicert_aib"],
        ),
        step(
            "none means no record",
            "While its custom domain is disabled the AI backend publishes none. The deploy treats it as empty and the template condition refuses it too, so no record points to a non-existent target.",
            flow=["!h_reg_ai"],
            nodes={"h_ai": {"mode": "standby", "badge": "NO RECORD", "bk": "idle"}},
        ),
        step(
            "dev only",
            "WsHostEnabled and AiHostEnabled are true in parameters/dev-us-east-2.json and false in prod, so prod has neither host, certificate nor alarm.",
            nodes={"h_ai": {"mode": "normal", "badge": "DEV", "bk": "info"}},
            pulse=["h_ws", "h_ai", "h_wscert", "h_aicert"],
        ),
    ],
)

# =====================================================================================================
# 3. Certificates and the SSM contract
# =====================================================================================================
begin("contract")
node(
    "c_stack",
    X(240, 340),
    "ops",
    "cfn-stack",
    "API edge stack",
    "CloudFormation",
    STACK + " Deployed per environment; dev today, prod not yet.",
)
node(
    "c_api",
    X(500, 160),
    "auth",
    "certificate-manager",
    "api certificate",
    "ACM, RSA 2048",
    "ApiCertificate for api.<web domain>. DomainValidationOptions name the hosted zone, so CloudFormation writes the validation record itself.",
)
node(
    "c_ws",
    X(500, 340),
    "auth",
    "certificate-manager",
    "ws certificate",
    "ACM, dev only",
    "WsCertificate for ws.<web domain> (condition IsWsHostEnabled).",
    badge="DEV",
    bk="info",
)
node(
    "c_ai",
    X(500, 520),
    "auth",
    "certificate-manager",
    "ai certificate",
    "ACM, dev only",
    "AiCertificate for ai.<web domain> (condition IsAiHostEnabled; CloudFormation only).",
    badge="DEV",
    bk="info",
)
node(
    "c_papi",
    X(800, 160),
    "data",
    "ssm-parameter-store",
    "SSM api cert ARN",
    "api-certificate-arn",
    "ApiCertificateArnParameter: /oecalc/<env>/api-certificate-arn, String, Standard tier. Its value is the certificate ARN, an identifier, not a secret.",
)
node(
    "c_pws",
    X(800, 340),
    "data",
    "ssm-parameter-store",
    "SSM ws cert ARN",
    "ws-certificate-arn",
    "WsCertificateArnParameter: /oecalc/<env>/ws-certificate-arn (condition IsWsHostEnabled).",
    badge="DEV",
    bk="info",
)
node(
    "c_pai",
    X(800, 520),
    "data",
    "ssm-parameter-store",
    "SSM ai cert ARN",
    "ai-certificate-arn",
    "AiCertificateArnParameter: /oecalc/<env>/ai-certificate-arn (condition IsAiHostEnabled). It exists only after the certificate is issued.",
    badge="DEV",
    bk="info",
)
node(
    "c_zone",
    OTH(700),
    "edge",
    "route-53-hosted-zone",
    "Hosted zone",
    "account foundation",
    "The public hosted zone of the web domain (GitHub variable ROUTE53_ZONE_ID). Created by the account foundation, not by this repository.",
)
node(
    "c_bapi",
    OTH(160),
    "compute",
    "generic-application-light",
    "API backends",
    "sls, ecs, eks, ec2",
    "Backend repositories of api.<web domain>. Each reads the api certificate ARN at its own deploy and attaches it to its custom domain."
    + GENERIC,
)
node(
    "c_bws",
    OTH(340),
    "compute",
    "api-gateway",
    "WebSocket backend",
    "custom domain ws",
    "WebSocket repository: reads ws-certificate-arn for its custom domain.",
)
node(
    "c_bai",
    OTH(520),
    "compute",
    "api-gateway",
    "AI backend",
    "custom domain ai",
    "AI repository: reads ai-certificate-arn for its custom domain, after checking that the certificate is ISSUED.",
)
for i, (cert, par, back, y) in enumerate(
    (
        ("c_api", "c_papi", "c_bapi", 160),
        ("c_ws", "c_pws", "c_bws", 340),
        ("c_ai", "c_pai", "c_bai", 520),
    )
):
    host = ("api", "ws", "ai")[i]
    if y == 340:
        edge(f"c_st_{host}", "c_stack", cert, "control", "creates", fromSide="r", toSide="l")
    else:
        edge(
            f"c_st_{host}",
            "c_stack",
            cert,
            "control",
            "",
            fromSide="t" if y < 340 else "b",
            toSide="l",
            fromAt=0.5,
        )
    edge(f"c_{host}_par", cert, par, "data", "ARN", fromSide="r", toSide="l", fromAt=0.4)
    edge(
        f"c_{host}_back",
        par,
        back,
        "event",
        "read at deploy" if i == 0 else "",
        fromSide="r",
        toSide="l",
        labelAt=0.4,
    )
    vx = 1030 + 20 * i
    edge(
        f"c_{host}_zone",
        cert,
        "c_zone",
        "event",
        "validation CNAME" if i == 2 else "",
        fromSide="b",
        toSide="l",
        fromAt=0.85,
        toAt=0.3 + 0.2 * i,
        via=[[500 + 167, y + 90], [vx, y + 90], [vx, 711 + 11 * i]],
        labelAt=0.3,
    )
scene(
    "3. Certificates and SSM",
    "What this repository provides to the backends: a regional certificate per host name and an SSM parameter with its ARN. No CloudFormation export: the contract is SSM.",
    [
        step(
            "The stack asks ACM for api.<web domain>",
            "ApiCertificate is a regional, DNS-validated RSA 2048 certificate. A DNS-validated certificate renews by itself as long as its validation record stays.",
            flow=["c_st_api"],
        ),
        step(
            "Validation record in the hosted zone",
            "Because the certificate names the hosted zone, CloudFormation writes the validation CNAME there and the resource completes only once the certificate is ISSUED. The record is not a stack resource.",
            flow=["c_api_zone"],
        ),
        step(
            "The ARN goes to SSM",
            "ApiCertificateArnParameter stores the ARN at /oecalc/<env>/api-certificate-arn. It is the only thing a backend needs from this repository.",
            flow=["c_api_par"],
        ),
        step(
            "Backends read it at their deploy",
            "sls, ecs and the later backends read the parameter when they deploy and attach the certificate to their own custom domain. Nothing here calls them.",
            flow=["c_api_back"],
        ),
        step(
            "ws host, same pattern (dev)",
            "WsCertificate, its validation record and /oecalc/<env>/ws-certificate-arn for the WebSocket backend.",
            flow=["c_st_ws", "c_ws_zone", "c_ws_par", "c_ws_back"],
        ),
        step(
            "ai host, same pattern (dev)",
            "AiCertificate and /oecalc/<env>/ai-certificate-arn. The AI backend deploys its custom domain only after checking that the certificate is ISSUED, which avoids a circular wait.",
            flow=["c_st_ai", "c_ai_zone", "c_ai_par", "c_ai_back"],
        ),
        step(
            "SSM, not exports",
            "The stack outputs (CertificateArn, ApiDomainName, the ws and ai pairs) have no Export, so no other stack can lock this one. Consumers read SSM only; there is no shared state and no cross-account access.",
            pulse=["c_papi", "c_pws", "c_pai"],
        ),
    ],
)

# =====================================================================================================
# 4. Backend registry
# =====================================================================================================
begin("registry")
node(
    "g_owner",
    OUT(160),
    "client",
    "user-light",
    "Owner",
    "runs the deploy",
    "The owner of the repository, on the develop branch of a local clone.",
)
node(
    "g_script",
    OUT(340),
    "ops",
    "client-light",
    "deploy-dev.sh",
    "owner's machine",
    "The local CloudFormation deploy of dev (.github/workflows-local/deploy-dev.sh). The folder is git-ignored: it lives on the owner's machine, not in the repository.",
)
node("g_stack", X(310, 340), "ops", "cfn-stack", "API edge stack", "CloudFormation", STACK)
node(
    "g_rapi",
    X(660, 160),
    "edge",
    "route-53",
    "api records",
    "weighted, up to 4",
    "ApiRecordSls, ApiRecordEcs, ApiRecordEks, ApiRecordEc2: each has a condition IsSlsActive... that is true only when both registry values of that backend are non-empty.",
)
node(
    "g_rws",
    X(660, 340),
    "edge",
    "route-53",
    "ws record",
    "simple, dev",
    "WsRecord: condition IsWsRecordEnabled (switch on and both ws values present).",
    badge="DEV",
    bk="info",
)
node(
    "g_rai",
    X(660, 520),
    "edge",
    "route-53",
    "ai record",
    "simple, dev",
    "AiRecord: condition IsAiRecordEnabled (switch on, both ai values present and not none).",
    badge="DEV",
    bk="info",
)
node(
    "g_bapi",
    OTH(120),
    "compute",
    "generic-application-light",
    "API backends",
    "sls, ecs, eks, ec2",
    "Each writes /oecalc/<env>/api-backends/<name>/dns-name and hosted-zone-id when it deploys its custom domain or load balancer."
    + GENERIC,
)
node(
    "g_bws",
    OTH(260),
    "compute",
    "api-gateway",
    "WebSocket backend",
    "writes api-backends/ws",
    "Writes /oecalc/<env>/api-backends/ws/dns-name and hosted-zone-id.",
)
node(
    "g_bai",
    OTH(400),
    "compute",
    "api-gateway",
    "AI backend",
    "writes api-backends/ai",
    "Writes /oecalc/<env>/api-backends/ai/dns-name and hosted-zone-id (none while its custom domain is disabled) and api-id, which is not read here.",
)
node(
    "g_reg",
    OTH(580),
    "data",
    "ssm-parameter-store",
    "Backend registry",
    "api-backends/<name>/*",
    "SSM parameters under /oecalc/<env>/api-backends/, written by the backends, read here. The only input this repository takes from other repositories.",
)
for i, b in enumerate(("bapi", "bws", "bai")):
    y = (120, 260, 400)[i]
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
        via=[[lx, y + 28], [lx, 594 + 14 * i]],
        labelAt=0.2,
    )
edge("g_own_scr", "g_owner", "g_script", "control", "runs", fromSide="b", toSide="t")
edge(
    "g_reg_scr",
    "g_reg",
    "g_script",
    "call",
    "get-parameters-by-path",
    fromSide="b",
    toSide="b",
    via=[[cx(OTH(580)), 700], [cx(OUT(340)), 700]],
    labelAt=0.5,
)
edge("g_scr_st", "g_script", "g_stack", "control", "parameters", fromSide="r", toSide="l")
edge("g_st_rapi", "g_stack", "g_rapi", "control", "", fromSide="t", toSide="l")
edge("g_st_rws", "g_stack", "g_rws", "control", "conditions", fromSide="r", toSide="l")
edge("g_st_rai", "g_stack", "g_rai", "control", "", fromSide="b", toSide="l")
scene(
    "4. Backend registry",
    "What this repository reads from the others: each backend publishes where it answers, and the next deploy here turns that into DNS records.",
    [
        step(
            "Backends publish their target",
            "Each backend writes the DNS name and hosted zone id of its endpoint under /oecalc/<env>/api-backends/<name>/. The AI backend writes none while its custom domain is off.",
            flow=[["g_bapi_reg", "g_bws_reg", "g_bai_reg"]],
        ),
        step(
            "The owner runs the deploy",
            "dev is deployed from the owner's machine with CloudFormation today. Nothing changes here until someone runs it: a published target alone does not create a record.",
            flow=["g_own_scr"],
        ),
        step(
            "The script reads the whole registry",
            "CloudFormation cannot list SSM by path nor skip a missing parameter, so the script reads /oecalc/dev/api-backends recursively. ai values none become empty; malformed values stop the run.",
            flow=["g_reg_scr"],
        ),
        step(
            "Values become stack parameters",
            "SlsDnsName, SlsHostedZoneId and the pairs of ecs, eks, ec2, ws and ai, plus the four weights. An empty value means not published.",
            flow=["g_scr_st"],
        ),
        step(
            "Conditions decide the records",
            "A record exists only for a backend with both values. The template Rules section refuses a deploy where every published backend has weight 0; the script checks the same before AWS.",
            flow=[["g_st_rapi", "g_st_rws", "g_st_rai"]],
        ),
        step(
            "The Terraform twin reads it at plan time",
            "With Terraform (prod, or dev if it is switched back) the module reads the same path with a data source at every plan. Either way, a registry change is picked up only by the next deploy.",
            pulse=["g_reg"],
        ),
    ],
)

# =====================================================================================================
# 5. Certificate expiry alerts
# =====================================================================================================
begin("alerts")
for h, y in (("api", 160), ("ws", 340), ("ai", 520)):
    dev = {"badge": "DEV", "bk": "info"} if h != "api" else {}
    big = h.capitalize()
    node(
        f"a_{h}",
        X(240, y),
        "auth",
        "certificate-manager",
        f"{h} certificate",
        "DaysToExpiry metric",
        f"{big}Certificate. ACM publishes the metric AWS/CertificateManager DaysToExpiry for it every day.",
        **dev,
    )
    node(
        f"a_al{h}",
        X(490, y),
        "ops",
        "cw-alarm",
        f"{h} expiry alarms",
        "30 and 7 days",
        f"{big}CertExpiry30dAlarm and {big}CertExpiry7dAlarm (alrm-useast2-oecalc-{h}-cert-expiry-<days>d-<env>): minimum of DaysToExpiry over 1 day at or below 30, or 7; missing data is not breaching. Alarm and OK actions go to the alerts topic.",
        **dev,
    )
    edge(f"a_{h}_al", f"a_{h}", f"a_al{h}", "data", "", fromSide="r", toSide="l")
    if y == 340:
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
    elif y > 340:
        edge(
            f"a_al{h}_top",
            f"a_al{h}",
            "a_topic",
            "alert",
            "",
            fromSide="r",
            toSide="l",
            toAt=0.75,
            via=[[740, y + 28], [740, 382]],
        )
    else:
        edge(
            f"a_al{h}_top",
            f"a_al{h}",
            "a_topic",
            "alert",
            "alarm" if y < 340 else "",
            fromSide="r",
            toSide="t" if y < 340 else "b",
            toAt=0.5,
            labelAt=0.3,
        )
node(
    "a_topic",
    X(780, 340),
    "ops",
    "sns-topic",
    "Alerts topic",
    "CloudWatch only, TLS",
    "AlertsTopic sns-useast2-oecalc-api-alerts-<env>, no customer key (an AWS managed key would block CloudWatch). AlertsTopicPolicy allows sns:Publish only from CloudWatch of the same account and denies any publish without TLS.",
)
node(
    "a_sub",
    X(780, 600),
    "ops",
    "sns-email-notification",
    "Email subscriber",
    "SUPPORT_EMAIL",
    "AlertsEmailSubscription, protocol email. The address comes from the SUPPORT_EMAIL secret as the NoEcho parameter AlertEmail; it is never written in a file of the repository.",
)
node(
    "a_owner",
    OUT(600),
    "client",
    "user-light",
    "Owner",
    "reads the email",
    "The support address of the GitHub environment. The recipient must confirm the subscription once.",
)
edge("a_top_sub", "a_topic", "a_sub", "alert", "publish", fromSide="b", toSide="t")
edge("a_sub_own", "a_sub", "a_owner", "alert", "email", fromSide="l", toSide="r", labelAt=0.5)
scene(
    "5. Expiry alerts",
    "The alarm path: a certificate close to expiry sends an email. DNS-validated certificates renew by themselves, so an alarm means the renewal is stuck.",
    [
        step(
            "ACM reports the days left",
            "Every day ACM publishes DaysToExpiry for each certificate. Each alarm looks at the minimum over one day.",
            flow=[["a_api_al", "a_ws_al", "a_ai_al"]],
        ),
        step(
            "30 days left: first alarm",
            "The 30 day alarm of the api certificate goes into ALARM and notifies the alerts topic. With no data (for example a certificate not issued yet) it stays OK.",
            flow=["a_alapi_top"],
            nodes={"a_alapi": {"badge": "ALARM", "bk": "bad"}},
        ),
        step(
            "The topic accepts only CloudWatch",
            "The topic policy lets only CloudWatch of the same account publish and denies any publish without TLS. No customer key: an AWS managed key would block CloudWatch.",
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
            "ACM renews a DNS-validated certificate on its own when the validation record is still in the hosted zone. An alarm means that record is missing or wrong: check it first.",
            pulse=["a_api"],
        ),
        step(
            "7 days: second alarm, then OK",
            "If nothing is done the 7 day alarm follows. When the renewed certificate is reported, both alarms return to OK and the topic sends that too.",
            nodes={"a_alapi": {"badge": "OK", "bk": "ok"}},
            flow=["a_alapi_top"],
        ),
        step(
            "ws and ai alarms (dev)",
            "The ws and ai certificates have the same two alarms on the same topic; no extra subscription.",
            flow=[["a_alws_top", "a_alai_top"]],
        ),
    ],
)

# =====================================================================================================
# 6. Weights, retired backends and drift
# =====================================================================================================
begin("weights")
node(
    "w_owner",
    OUT(160),
    "client",
    "user-light",
    "Owner",
    "decides the split",
    "The owner changes the weights; no other repository deploys this edge.",
)
node(
    "w_script",
    OUT(340),
    "ops",
    "client-light",
    "deploy-dev.sh",
    "weights from shell",
    "Local CloudFormation deploy of dev. API_WEIGHT_<NAME> comes from the shell or from the git-ignored secrets.yml; unset or not a number counts as 0. With Terraform the weights are GitHub environment variables and Deploy DEV or PROD is run by hand.",
)
node(
    "w_gha",
    OUT(560),
    "ops",
    "git-repository-light",
    "Drift check DEV",
    "daily 06:17 UTC",
    "drift-check.yml: a Terraform plan with detailed exit code, never an apply. No official icon for GitHub: generic Git repository icon.",
)
node("w_stack", X(380, 340), "ops", "cfn-stack", "API edge stack", "change set", STACK)
node(
    "w_rec",
    X(760, 340),
    "edge",
    "route-53",
    "api records",
    "weighted",
    "ApiRecordSls, ApiRecordEcs, ApiRecordEks, ApiRecordEc2. The weight is updated in place, without replacing the record.",
)
node(
    "w_bok",
    OTH(200),
    "compute",
    "generic-application-light",
    "Live backend",
    "still published",
    "A backend that keeps its registry parameters." + GENERIC,
)
node(
    "w_bgone",
    OTH(380),
    "compute",
    "generic-application-light",
    "Retired backend",
    "destroyed",
    "A backend repository that was destroyed: its registry parameters are gone." + GENERIC,
)
node(
    "w_reg",
    OTH(560),
    "data",
    "ssm-parameter-store",
    "Backend registry",
    "api-backends/<name>/*",
    "/oecalc/<env>/api-backends/, written by the backends.",
)
edge("w_own_scr", "w_owner", "w_script", "control", "API_WEIGHT_*", fromSide="b", toSide="t")
edge("w_scr_st", "w_script", "w_stack", "control", "deploy", fromSide="r", toSide="l")
edge("w_st_rec", "w_stack", "w_rec", "control", "update", fromSide="r", toSide="l")
edge(
    "w_rec_ok",
    "w_rec",
    "w_bok",
    "data",
    "alias",
    fromSide="r",
    toSide="l",
    fromAt=0.3,
    via=[[1040, 357], [1040, 228]],
    labelAt=0.85,
)
edge(
    "w_rec_gone",
    "w_rec",
    "w_bgone",
    "data",
    "alias",
    fromSide="r",
    toSide="l",
    fromAt=0.7,
    via=[[1060, 379], [1060, 408]],
    labelAt=0.85,
)
edge("w_gone_reg", "w_bgone", "w_reg", "data", "removes target", fromSide="b", toSide="t")
edge(
    "w_gha_rec",
    "w_gha",
    "w_rec",
    "control",
    "plan only",
    fromSide="r",
    toSide="b",
    via=[[cx(X(760, 340)), 588]],
    labelAt=0.3,
)
scene(
    "6. Weights and drift",
    "Day-to-day operations: moving traffic between backends, retiring a destroyed backend, and the daily drift check.",
    [
        step(
            "The owner sets a weight",
            "A weight is an input, not a file: API_WEIGHT_SLS, _ECS, _EKS or _EC2, from 0 to 255. For the local CloudFormation deploy it comes from the shell or secrets.yml; for Terraform it is a GitHub environment variable.",
            flow=["w_own_scr"],
        ),
        step(
            "One deploy updates the weights in place",
            "The change set modifies the weight of the existing records; nothing is replaced. With Terraform: run Deploy DEV or Deploy PROD by hand.",
            flow=["w_scr_st", "w_st_rec"],
        ),
        step(
            "Traffic follows the new split",
            "New DNS answers follow the new weights; caches converge within the alias TTL.",
            flow=[["w_rec_ok", "w_rec_gone"]],
        ),
        step(
            "A backend is destroyed",
            "Its repository removes its registry parameters with it. Its record still points to a target that no longer exists until this repository deploys again.",
            flow=["w_gone_reg"],
            nodes={"w_bgone": {"mode": "down", "badge": "GONE", "bk": "bad"}},
        ),
        step(
            "The next deploy retires the record",
            "Its values are now empty, so the condition is false and the change set removes ApiRecord<Name>. That removal is the one the change set guard allows; any other removal or replacement is refused.",
            flow=["w_scr_st", "w_st_rec"],
            edges={"w_rec_gone": "off"},
        ),
        step(
            "Never all zero",
            "If the remaining published backends all have weight 0, the WeightsGuard rule and the script refuse the deploy. Raise a remaining weight first.",
            pulse=["w_rec"],
        ),
        step(
            "Drift check: Terraform only",
            "The daily drift check plans with Terraform. While dev is owned by CloudFormation it stops at the IAC_TOOL lock every day, so nothing compares the stack with AWS.",
            flow=["!w_gha_rec"],
            alarm=["w_gha"],
        ),
    ],
)

# =====================================================================================================
# 7. Release of dev (CloudFormation, local)
# =====================================================================================================
begin("release")
SC = OUT(340)
node(
    "r_owner",
    OUT(700),
    "client",
    "user-light",
    "Owner",
    "branch develop",
    "The owner runs the script from a clone on develop, with the AWS profile of dev.",
)
node(
    "r_script",
    SC,
    "ops",
    "client-light",
    "deploy-dev.sh",
    "owner's machine",
    "Local CloudFormation deploy of dev: .github/workflows-local/deploy-dev.sh with lib/common.sh and lib/cfn_local.py (git-ignored, not in the repository). --dry-run calls neither GitHub nor AWS.",
)
node(
    "r_gh",
    OUT(160),
    "ops",
    "git-repository-light",
    "IAC_TOOL",
    "dev GitHub variable",
    "GitHub environment variable that says which tool owns dev; read with gh, read only. No official icon for GitHub: generic Git repository icon.",
)
node(
    "r_state",
    OTH(120),
    "data",
    "s3-bucket",
    "Terraform state",
    "must be empty",
    "State bucket of the account foundation, key .../dev/us-east-2/edge/api-hostname/terraform.tfstate. Read only to count managed resources; none must exist.",
)
node(
    "r_reg",
    OTH(340),
    "data",
    "ssm-parameter-store",
    "Backend registry",
    "api-backends/<name>/*",
    "Written by the backends; read recursively.",
)
node(
    "r_zone",
    OTH(560),
    "edge",
    "route-53-hosted-zone",
    "Hosted zone",
    "account foundation",
    "Read only: its name must contain api.<web domain> (and ai.<web domain> when the ai host is on).",
)
node(
    "r_cs",
    X(300, 340),
    "ops",
    "cfn-change-set",
    "Change set",
    "never executed blind",
    "Created with aws cloudformation deploy --no-execute-changeset, CAPABILITY_AUTO_EXPAND (Fn::ForEach) and the five mandatory stack tags.",
)
node("r_stack", X(590, 340), "ops", "cfn-stack", "API edge stack", "...-api-hostname-dev", STACK)
node(
    "r_cert",
    X(890, 200),
    "auth",
    "certificate-manager",
    "Certificates",
    "api, ws, ai + SSM",
    "ApiCertificate, WsCertificate, AiCertificate and their SSM parameters.",
)
node(
    "r_rec",
    X(890, 340),
    "edge",
    "route-53",
    "Records",
    "weighted api, ws, ai",
    "ApiRecord<Name>, WsRecord, AiRecord.",
)
node(
    "r_alarm",
    X(890, 480),
    "ops",
    "cw-alarm",
    "Alarms and topic",
    "6 alarms, 1 topic",
    "Six expiry alarms, the alerts topic, its policy and the email subscription.",
)
edge("r_own_scr", "r_owner", "r_script", "control", "runs", fromSide="t", toSide="b", toAt=0.5)
edge("r_scr_gh", "r_script", "r_gh", "call", "gh read", fromSide="t", toSide="b", labelAt=0.75)
edge(
    "r_scr_state",
    "r_script",
    "r_state",
    "call",
    "count resources",
    fromSide="t",
    toSide="l",
    fromAt=0.65,
    via=[[SC["x"] + 0.65 * SC["w"], 280], [1124, 280], [1124, 148]],
    labelAt=0.72,
)
edge(
    "r_scr_reg",
    "r_script",
    "r_reg",
    "call",
    "read registry",
    fromSide="t",
    toSide="l",
    fromAt=0.18,
    toAt=0.4,
    via=[[SC["x"] + 0.18 * SC["w"], 296], [1136, 296], [1136, 362]],
    labelAt=0.3,
)
edge(
    "r_scr_zone",
    "r_script",
    "r_zone",
    "call",
    "zone name",
    fromSide="b",
    toSide="l",
    fromAt=0.88,
    via=[[SC["x"] + 0.88 * SC["w"], 640], [1124, 640], [1124, 588]],
    labelAt=0.6,
)
edge("r_scr_cs", "r_script", "r_cs", "control", "create", fromSide="r", toSide="l")
edge("r_cs_st", "r_cs", "r_stack", "control", "execute", fromSide="r", toSide="l")
edge("r_st_cert", "r_stack", "r_cert", "control", "", fromSide="t", toSide="l")
edge("r_st_rec", "r_stack", "r_rec", "control", "", fromSide="r", toSide="l")
edge("r_st_alarm", "r_stack", "r_alarm", "control", "", fromSide="b", toSide="l")
scene(
    "7. Release of dev",
    "How dev is deployed today: CloudFormation from the owner's machine, with the same guards as the Terraform pipeline. The script is git-ignored and not run by any workflow.",
    [
        step(
            "The owner starts it on develop",
            "The script refuses any other branch and holds a local lock so only one run at a time touches dev.",
            flow=["r_own_scr"],
        ),
        step(
            "Who owns dev?",
            "It reads IAC_TOOL of the dev GitHub environment (read only). Anything but cloudformation, or a failed read, stops it.",
            flow=["r_scr_gh", "~r_scr_gh"],
        ),
        step(
            "Right account, no Terraform resources",
            "It shows the account (masked) and stops if EXPECTED_AWS_ACCOUNT_ID differs (mandatory with --yes). It also stops if the Terraform state of the same unit holds resources, or if the stack is failed or busy.",
            flow=["r_scr_state", "~r_scr_state"],
        ),
        step(
            "Inputs and the registry",
            "Zone id, support email and weights come from the shell or secrets.yml; the backend targets from the SSM registry.",
            flow=["r_scr_reg", "~r_scr_reg"],
        ),
        step(
            "Checks before any change",
            "Weights 0 to 255 and the weights guard; api.<web domain> (and ai) must be inside the hosted zone; cfn-lint when installed, then validate-template.",
            flow=["r_scr_zone", "~r_scr_zone"],
        ),
        step(
            "A change set, not a direct update",
            "aws cloudformation deploy creates a change set without executing it, with the five mandatory tags as stack tags.",
            flow=["r_scr_cs"],
        ),
        step(
            "Guard, then a typed yes",
            "The change set guard refuses any removal or replacement except retired records (ApiRecord<Name>, WsRecord, AiRecord) and the retired 90, 60 and 15 day alarms; a refused change set is deleted. Then the owner types deploy-dev.",
            pulse=["r_cs"],
        ),
        step(
            "Execute and wait",
            "The change set runs; new certificates wait for DNS validation. The script gives up waiting after 45 minutes; CloudFormation keeps working.",
            flow=["r_cs_st", ["r_st_cert", "r_st_rec", "r_st_alarm"]],
        ),
        step(
            "Outputs",
            "It prints the stack outputs: certificate ARNs, host names and the weight of every backend with a record.",
            pulse=["r_stack"],
        ),
    ],
)

# =====================================================================================================
# 8. Terraform pipeline (prod design, dev locked)
# =====================================================================================================
begin("pipeline")
GH = OUT(340)
node(
    "p_rev",
    OUT(160),
    "client",
    "user-light",
    "Reviewer",
    "if configured",
    "Required reviewers of the prod GitHub environment: deploy-prod.yml says it should have them; whether they are configured is not in the repository.",
)
node(
    "p_gh",
    GH,
    "ops",
    "git-repository-light",
    "GitHub Actions",
    "Deploy PROD / DEV",
    "deploy-dev.yml or deploy-prod.yml run ci.yml and then the reusable deploy.yml; the deploy job runs on a manual run, or on a push only when DEPLOY_ON_PUSH is 'true'. No official icon for GitHub: generic Git repository icon.",
)
node(
    "p_role",
    OTH(160),
    "auth",
    "iam-role",
    "Deployment role",
    "OIDC, foundation",
    "Role in the ROLE_ARN secret of the GitHub environment, assumed through OpenID Connect. Created by the account foundation, not here.",
)
node(
    "p_state",
    OTH(340),
    "data",
    "s3-bucket",
    "State bucket",
    "one key per unit",
    "bckt-useast2-tf-state-<env>-<account-id>, key over-engineered-simple-calculator-shared-resources/<env>/us-east-2/edge/api-hostname/terraform.tfstate. Account foundation.",
)
node(
    "p_reg",
    OTH(520),
    "data",
    "ssm-parameter-store",
    "Backend registry",
    "read by a data source",
    "/oecalc/<env>/api-backends, read by the module at every plan.",
)
node(
    "p_plan",
    X(300, 340),
    "ops",
    "generic-application-light",
    "Terragrunt plan",
    "saved as tfplan",
    "terragrunt plan -out=tfplan of aws/terraform/environments/<env>/us-east-2/edge/api-hostname (module api-hostname)."
    + GENERIC,
)
node(
    "p_guard",
    X(590, 340),
    "ops",
    "generic-application-light",
    "plan_guard.py",
    "refuses deletes",
    "aws/scripts/plan_guard.py check on the plan JSON: refuses any delete or replacement except a retired backend record, the ws record and the retired 90, 60 and 15 day alarms."
    + GENERIC,
)
node(
    "p_res",
    X(890, 340),
    "auth",
    "certificate-manager",
    "API edge (TF)",
    "api and ws resources",
    "The Terraform twin: certificate, validation records, SSM, weighted records, ws host, topic and alarms. It has no ai host (deviation D1).",
    badge="PROD NOT YET",
    bk="warn",
)
edge("p_rev_gh", "p_rev", "p_gh", "control", "approve", fromSide="b", toSide="t")
edge(
    "p_gh_role",
    "p_gh",
    "p_role",
    "event",
    "OIDC",
    fromSide="t",
    toSide="l",
    fromAt=0.8,
    via=[[GH["x"] + 0.8 * GH["w"], 290], [LANE_X, 290], [LANE_X, 188]],
    labelAt=0.5,
)
edge("p_gh_plan", "p_gh", "p_plan", "control", "plan", fromSide="r", toSide="l")
edge(
    "p_plan_state",
    "p_plan",
    "p_state",
    "data",
    "state",
    fromSide="b",
    toSide="l",
    fromAt=0.3,
    toAt=0.7,
    via=[[300 + 59, 440], [1124, 440], [1124, 379]],
    labelAt=0.5,
)
edge(
    "p_plan_reg",
    "p_plan",
    "p_reg",
    "data",
    "registry",
    fromSide="b",
    toSide="l",
    fromAt=0.7,
    via=[[300 + 137, 470], [1136, 470], [1136, 548]],
    labelAt=0.5,
)
edge("p_plan_guard", "p_plan", "p_guard", "control", "plan JSON", fromSide="r", toSide="l")
edge("p_guard_res", "p_guard", "p_res", "control", "apply", fromSide="r", toSide="l")
scene(
    "8. Terraform pipeline",
    "The GitHub Actions path, written for Terraform: it is how prod is meant to be deployed (never done yet). In dev it stops at the IAC_TOOL lock today.",
    [
        step(
            "A manual run from main",
            "Deploy PROD deploys on a manual run. A push to main that changes the Terraform files or the workflows runs CI only, unless the repository variable DEPLOY_ON_PUSH is 'true' (false today). CI runs first; the deploy needs it green.",
            pulse=["p_gh"],
        ),
        step(
            "Approval, if configured",
            "The deploy job uses the prod GitHub environment. If required reviewers are configured there, the job waits for an approval before it starts.",
            flow=["p_rev_gh"],
        ),
        step(
            "Guards before AWS",
            "main may deploy only prod and develop only dev; IAC_TOOL must be terraform or unset; variables and secrets must be set and AWS_REGION must match env.hcl.",
            pulse=["p_gh"],
        ),
        step(
            "Short-lived credentials",
            "The job assumes the deployment role through OIDC and stops if the account is not AWS_ACCOUNT_ID.",
            flow=["p_gh_role", "~p_gh_role"],
        ),
        step(
            "One saved plan",
            "Terragrunt plans the unit against its state and the backend registry. The module refuses a plan where every published backend has weight 0.",
            flow=["p_gh_plan", ["p_plan_state", "p_plan_reg"]],
        ),
        step(
            "The guard reads that plan",
            "plan_guard.py refuses any delete or replacement except the retirements it knows; a refused plan needs a reviewed manual run.",
            flow=["p_plan_guard"],
        ),
        step(
            "Apply the same file",
            "terragrunt apply tfplan applies exactly what the guard checked; the summary lists the weights.",
            flow=["p_guard_res"],
        ),
        step(
            "dev today: stops at the lock",
            "IAC_TOOL is cloudformation for dev, so Deploy DEV, Destroy DEV and the drift check stop before any AWS call. dev is deployed with scene 7.",
            alarm=["p_gh"],
        ),
        step(
            "prod: one manual check first",
            "prod was never deployed. Before the first run, a read-only listing of the prod state bucket must show nothing at the old state key (README); it has not been run yet.",
            pulse=["p_state", "p_res"],
        ),
    ],
)

# =====================================================================================================
# 9. Migrations and teardown
# =====================================================================================================
begin("moves")
node(
    "m_owner",
    OUT(160),
    "client",
    "user-light",
    "Owner",
    "decides the tool",
    "Only the owner switches tools or destroys an environment.",
)
node(
    "m_gh",
    OUT(340),
    "ops",
    "git-repository-light",
    "GitHub",
    "IAC_TOOL, workflows",
    "The IAC_TOOL variable of the GitHub environment and the Destroy DEV workflow (Terraform). No official icon for GitHub: generic Git repository icon.",
)
node(
    "m_script",
    OUT(520),
    "ops",
    "client-light",
    "destroy-dev.sh",
    "owner's machine",
    "Local CloudFormation destroy of dev (git-ignored): it deletes the stack after the typed word destroy-dev.",
)
node(
    "m_web",
    OTH(120),
    "client",
    "git-repository-light",
    "Web page repo",
    "old owner of the edge",
    "over-engineered-simple-calculator-webpage held the API edge in its Terraform state until 2026-10-07. No official icon for GitHub: generic Git repository icon.",
)
node(
    "m_back",
    OTH(300),
    "compute",
    "generic-application-light",
    "Backends",
    "destroyed first",
    "The backend repositories that read the certificates and publish targets." + GENERIC,
)
node(
    "m_state",
    OTH(480),
    "data",
    "s3-bucket",
    "State bucket",
    "Terraform states",
    "Account foundation. Holds the Terraform state of the unit (none for dev today).",
)
node(
    "m_tf",
    X(330, 220),
    "ops",
    "generic-application-light",
    "Terraform unit",
    "api-hostname",
    "aws/terraform/environments/<env>/us-east-2/edge/api-hostname with the module api-hostname."
    + GENERIC,
)
node("m_stack", X(330, 460), "ops", "cfn-stack", "API edge stack", "CloudFormation", STACK)
node(
    "m_res",
    X(700, 340),
    "auth",
    "certificate-manager",
    "API edge",
    "certs, DNS, alarms",
    "Certificates, SSM parameters, records, topic and alarms: owned by exactly one tool at a time.",
)
edge(
    "m_web_tf",
    "m_web",
    "m_tf",
    "event",
    "import, 2026-10-07",
    fromSide="l",
    toSide="t",
    via=[[cx(X(330, 220)), 148]],
    labelAt=0.4,
)
edge(
    "m_tf_state",
    "m_tf",
    "m_state",
    "data",
    "state key",
    fromSide="b",
    toSide="l",
    fromAt=0.7,
    via=[[330 + 137, 420], [LANE_X, 420], [LANE_X, 508]],
    labelAt=0.5,
)
edge("m_own_gh", "m_owner", "m_gh", "control", "sets IAC_TOOL", fromSide="b", toSide="t")
edge("m_gh_tf", "m_gh", "m_tf", "control", "Destroy DEV", fromSide="r", toSide="l", labelAt=0.3)
edge(
    "m_scr_st",
    "m_script",
    "m_stack",
    "control",
    "delete stack",
    fromSide="r",
    toSide="l",
    labelAt=0.3,
)
edge("m_tf_res", "m_tf", "m_res", "control", "", fromSide="r", toSide="l", toAt=0.3)
edge("m_st_res", "m_stack", "m_res", "control", "", fromSide="r", toSide="l", toAt=0.7)
edge(
    "m_back_res",
    "m_back",
    "m_res",
    "event",
    "uses certificates",
    fromSide="l",
    toSide="r",
    labelAt=0.4,
)
scene(
    "9. Migrations, teardown",
    "How ownership of the edge moved: from the web page repository into this one, between Terraform state keys, and from Terraform to CloudFormation in dev. Then the teardown order.",
    [
        step(
            "2026-10-07: the edge moves here",
            "The API edge left the Terraform state of the web page repository: this repository imported every resource (import blocks, now kept as docs/migrations/001-move-api-edge/imports.tf.example) with a plan that had no delete and no replacement.",
            flow=["m_web_tf"],
        ),
        step(
            "The old owner only forgets",
            "The web page repository then used removed blocks with destroy = false: its state forgot the resources and AWS was untouched. Between the two steps the old owner must not deploy.",
            pulse=["m_web"],
        ),
        step(
            "A new state key per unit",
            "Spec 004 moved the unit to .../<env>/us-east-2/edge/api-hostname/terraform.tfstate. dev has no Terraform state; prod needs the read-only listing of the old key before its first deploy.",
            flow=["m_tf_state"],
        ),
        step(
            "dev switched to CloudFormation",
            "Switching tools is destroy with the current tool, then set IAC_TOOL, then deploy with the other. Resources are recreated, not imported: the certificate ARNs change and the backends must deploy again to read them.",
            flow=["m_own_gh", "m_gh_tf"],
            nodes={"m_tf": {"mode": "standby", "badge": "NOT IN DEV", "bk": "idle"}},
        ),
        step(
            "One tool at a time",
            "Both tools create the same names. The local scripts stop if the Terraform state has resources; the Terraform workflows stop unless IAC_TOOL is terraform.",
            flow=["m_st_res"],
            pulse=["m_gh"],
        ),
        step(
            "Teardown: backends first",
            "Order across repositories: the backends, then the web page, then this repository. ACM refuses to delete a certificate that a custom domain still uses, and Destroy DEV refuses while a backend publishes its target.",
            flow=["m_back_res"],
            nodes={"m_back": {"mode": "down", "badge": "DESTROYED", "bk": "bad"}},
        ),
        step(
            "Local destroy of the stack",
            "destroy-dev.sh lists the stack resources, asks for destroy-dev, turns termination protection off if it is on, deletes the stack and lists validation records left in the zone.",
            flow=["m_scr_st", "m_st_res"],
        ),
        step(
            "Going back to Terraform",
            "destroy-dev.sh, then IAC_TOOL back to terraform, then Deploy DEV. The ai host exists only in the CloudFormation template, so it would be lost until it is ported (deviation D1).",
            nodes={"m_tf": {"mode": "normal", "badge": "", "bk": "idle"}},
            flow=["m_tf_res"],
        ),
    ],
)
