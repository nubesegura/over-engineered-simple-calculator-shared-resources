"""Stacks scene and the "Stacks and resources" table.

build.py reads aws/cloudformation/template.yaml (Fn::ForEach expanded with the values of the parameter files): each
resource must have exactly one entry in RESOURCES (its plain purpose and the node where the page shows it), every
condition used by a resource needs a line in CONDITIONS, and the SSM contracts drawn in the Stacks scene are read from
the template (the SSM parameters it writes, the registry names of its parameters), not from this file. The template has
no Export and no Fn::ImportValue; build.py fails if one appears, so it gets drawn.
"""

from typing import Any

from layout import OTH, X

TEMPLATE = "aws/cloudformation/template.yaml"
PARAMETER_FILES = {
    "dev": "aws/cloudformation/parameters/dev-us-east-2.json",
    "prod": "aws/cloudformation/parameters/prod-us-east-2.json",
}
# The template does not name its stack: the name comes from the parity report (and the local deploy script).
STACK_NAME = "oecalc-shared-api-hostname-<env>"
STACK_NAME_SOURCE = "aws/cloudformation/PARITY-REPORT.md"
STACK_SLOT = X(240, 340)
STACK_DESC = "The whole API edge in one stack: the api, ws and ai certificates and their SSM parameters, the weighted api records and the ws and ai records, the alerts topic and six expiry alarms. ws and ai exist in dev only. Same names as the Terraform twin, so only one tool may own an environment."

# Plain text appended to the purpose of every resource that has a Condition.
CONDITIONS: dict[str, str] = {
    "IsWsHostEnabled": "Only when WsHostEnabled is true: dev yes, prod no.",
    "IsAiHostEnabled": "Only when AiHostEnabled is true: dev yes, prod no.",
    "IsSlsActive": "Only while the sls backend publishes both registry values.",
    "IsEcsActive": "Only while the ecs backend publishes both registry values.",
    "IsEksActive": "Only while the eks backend publishes both registry values.",
    "IsEc2Active": "Only while the ec2 backend publishes both registry values.",
    "IsWsRecordEnabled": "Only in dev (WsHostEnabled) and while the WebSocket backend publishes both registry values.",
    "IsAiRecordEnabled": "Only in dev (AiHostEnabled) and while the AI backend publishes two real values (not empty, not none).",
}

# Consumers of the contracts (grey zone). "writes": SSM parameter names of the template they read;
# "reads": registry names (from the <Name>DnsName parameters of the template) they publish.
OTHER: dict[str, dict[str, Any]] = {
    "s_api": {
        "slot": OTH(120),
        "icon": "generic-application-light",
        "title": "API backends",
        "sub": "sls, ecs, eks, ec2",
        "detail": "Backend repositories of api.<web domain>. They read the api certificate ARN and publish their target. No official icon: generic AWS application icon.",
        "writes": ["api-certificate-arn"],
        "reads": ["sls", "ecs", "eks", "ec2"],
    },
    "s_ws": {
        "slot": OTH(340),
        "icon": "api-gateway",
        "title": "WebSocket backend",
        "sub": "other repository",
        "detail": "WebSocket repository: reads the ws certificate ARN, publishes its API Gateway domain.",
        "writes": ["ws-certificate-arn"],
        "reads": ["ws"],
    },
    "s_ai": {
        "slot": OTH(560),
        "icon": "api-gateway",
        "title": "AI backend",
        "sub": "other repository",
        "detail": "AI repository: reads the ai certificate ARN, publishes its API Gateway domain (none while disabled).",
        "writes": ["ai-certificate-arn"],
        "reads": ["ai"],
    },
}

# Steps of the Stacks scene. "edges": none, "writes", "reads" or "all"; build.py adds the names it read from the template.
STEPS: list[dict[str, Any]] = [
    {
        "edges": "none",
        "title": "One stack per environment",
        "text": "oecalc-shared-api-hostname-<env>, plain CloudFormation with the AWS::LanguageExtensions transform (Fn::ForEach for the alarms), so it needs CAPABILITY_AUTO_EXPAND. No nested stack. dev is deployed; prod is not yet. The Terraform twin in aws/terraform is not a stack and is not counted here.",
    },
    {
        "edges": "writes",
        "title": "What it publishes",
        "text": "No output is exported: the backends read SSM parameters written by the stack.",
    },
    {
        "edges": "reads",
        "title": "What it reads",
        "text": "The deploy reads the backend registry in SSM and passes it as stack parameters; an empty value means no record.",
    },
    {
        "edges": "all",
        "title": "The whole set",
        "text": "dev: every resource of the table (records only for published backends). prod: the api certificate, its parameter, the topic, policy, subscription and two alarms, plus published api records. List it with aws cloudformation list-stack-resources --stack-name oecalc-shared-api-hostname-<env>.",
    },
]

# Every resource of the template, after Fn::ForEach: (plain purpose, node id where the page shows it, or "").
RESOURCES: dict[str, tuple[str, str]] = {
    "ApiCertificate": (
        "Regional certificate of api.<web domain>, validated by a CNAME in the hosted zone; every backend attaches it to its custom domain.",
        "c_api",
    ),
    "ApiCertificateArnParameter": (
        "Publishes the ARN of the api certificate at /oecalc/<env>/api-certificate-arn: the contract with the backends.",
        "c_papi",
    ),
    "AlertsTopic": ("Receives the expiry alarms of all certificates.", "a_topic"),
    "AlertsTopicPolicy": (
        "Lets only CloudWatch of the same account publish to the topic and denies any publish without TLS.",
        "a_topic",
    ),
    "AlertsEmailSubscription": (
        "Sends the alarms by email to the support address (SUPPORT_EMAIL, a NoEcho parameter); the recipient confirms it once.",
        "a_sub",
    ),
    "ApiCertExpiry30dAlarm": (
        "Fires when the api certificate has 30 days or less left.",
        "a_alapi",
    ),
    "ApiCertExpiry7dAlarm": ("Fires when the api certificate has 7 days or less left.", "a_alapi"),
    "ApiRecordSls": (
        "Weighted alias of api.<web domain> to the sls backend; weight API_WEIGHT_SLS.",
        "q_rec",
    ),
    "ApiRecordEcs": (
        "Weighted alias of api.<web domain> to the ecs backend; weight API_WEIGHT_ECS.",
        "q_rec",
    ),
    "ApiRecordEks": (
        "Weighted alias of api.<web domain> to the eks backend; weight API_WEIGHT_EKS.",
        "q_rec",
    ),
    "ApiRecordEc2": (
        "Weighted alias of api.<web domain> to the ec2 backend; weight API_WEIGHT_EC2.",
        "q_rec",
    ),
    "WsCertificate": (
        "Regional certificate of ws.<web domain> for the WebSocket backend.",
        "h_wscert",
    ),
    "WsCertificateArnParameter": (
        "Publishes the ws certificate ARN at /oecalc/<env>/ws-certificate-arn.",
        "c_pws",
    ),
    "WsCertExpiry30dAlarm": ("Fires when the ws certificate has 30 days or less left.", "a_alws"),
    "WsCertExpiry7dAlarm": ("Fires when the ws certificate has 7 days or less left.", "a_alws"),
    "WsRecord": ("Simple alias of ws.<web domain> to the WebSocket backend (no weight).", "h_ws"),
    "AiCertificate": (
        "Regional certificate of ai.<web domain> for the AI backend; CloudFormation only (no Terraform twin).",
        "h_aicert",
    ),
    "AiCertificateArnParameter": (
        "Publishes the ai certificate ARN at /oecalc/<env>/ai-certificate-arn; exists only after issuance.",
        "c_pai",
    ),
    "AiCertExpiry30dAlarm": ("Fires when the ai certificate has 30 days or less left.", "a_alai"),
    "AiCertExpiry7dAlarm": ("Fires when the ai certificate has 7 days or less left.", "a_alai"),
    "AiRecord": (
        "Simple alias of ai.<web domain> to the AI backend (no weight); never created while the backend publishes none.",
        "h_ai",
    ),
}
