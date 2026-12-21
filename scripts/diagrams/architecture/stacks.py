"""The "Stacks and resources" table and the contracts drawn in the Stacks scene.

build.py reads the two CloudFormation templates of aws/cloudformation (certificates.yaml and the root template.yaml)
and the nested templates the root stack points to (its AWS::CloudFormation::Stack resources). Each resource must have
exactly one entry in RESOURCES under its stack (its plain purpose and the node where the page shows it), every
condition used by a resource needs a line in CONDITIONS, the SSM pointers drawn in the Stacks scene are read from the
certificates template and the registry names from aws/scripts/edge_inputs.py, not from this file. No template may
have an Export or an Fn::ImportValue (build.py fails if one appears, so it gets drawn); the nested output that the
root passes between its children must be drawn as an edge of the Stacks scene.
"""

from typing import Any

# The two stacks deployed per environment. The stack name is written in the Description of each template.
STACKS: list[dict[str, Any]] = [
    {
        "id": "stk-certificates",
        "title": "certificates",
        "template": "aws/cloudformation/certificates.yaml",
        "params": {
            "dev": "aws/cloudformation/parameters/certificates-dev-us-east-2.json",
            "prod": "aws/cloudformation/parameters/certificates-prod-us-east-2.json",
        },
        "name": "stk-useast2-oecalc-certificates-<env>",
        "node": "s_cert",
        "desc": "Deployed by the workflow Certificates <ENV>. The api certificate and its SSM pointer; ws and ai too in dev. Each pointer exists only after its certificate is ISSUED. No Route 53 resource: the validation records go to the DNS contract.",
    },
    {
        "id": "stk-api-hostname",
        "title": "api-hostname (root)",
        "template": "aws/cloudformation/template.yaml",
        "params": {
            "dev": "aws/cloudformation/parameters/dev-us-east-2.json",
            "prod": "aws/cloudformation/parameters/prod-us-east-2.json",
        },
        "name": "stk-useast2-oecalc-api-hostname-<env>",
        "node": "s_root",
        "desc": "Deployed by the workflow Deploy <ENV> after the certificates are issued. Only nested stacks: the alerts stack and one monitoring stack per host. The nested templates are packaged to the baseline bucket of the account.",
    },
]

# Nested stacks of the root (logical id in template.yaml): purpose and node.
NESTED: dict[str, tuple[str, str]] = {
    "AlertsStack": (
        "Nested stack from nested/alerts.yaml: the alerts topic, its policy and the email subscription. Its output AlertsTopicArn goes to the monitoring stacks.",
        "s_alerts",
    ),
    "ApiMonitoringStack": (
        "Nested stack from nested/monitoring.yaml for the api certificate: its two expiry alarms.",
        "s_mon",
    ),
    "WsMonitoringStack": (
        "Nested stack from nested/monitoring.yaml for the ws certificate.",
        "s_mon",
    ),
    "AiMonitoringStack": (
        "Nested stack from nested/monitoring.yaml for the ai certificate.",
        "s_mon",
    ),
}

# Plain text appended to the purpose of every resource whose resource (or parent nested stack) has a Condition.
CONDITIONS: dict[str, str] = {
    "IsWsHostEnabled": "Only when WsHostEnabled is true: dev yes, prod no.",
    "IsAiHostEnabled": "Only when AiHostEnabled is true: dev yes, prod no.",
}

# Consumers of the pointers and publishers of the backend registry (grey zone of the Stacks scene).
# "pointers": SSM parameter names written by the certificates template that they read;
# "registry": names under /oecalc/<env>/api-backends/ that they publish (checked against aws/scripts/edge_inputs.py).
OTHER: dict[str, dict[str, Any]] = {
    "s_api": {
        "y": 84,
        "icon": "generic-application-light",
        "title": "API backends",
        "sub": "sls, ecs, eks, instance",
        "detail": "Backend repositories of api.<web domain>. They read the api certificate ARN and publish their target in the registry. No official icon: generic AWS application icon.",
        "pointers": ["api-certificate-arn"],
        "registry": ["sls", "ecs", "eks", "instance"],
    },
    "s_ws": {
        "y": 214,
        "icon": "api-gateway",
        "title": "WebSocket backend",
        "sub": "other repository",
        "detail": "WebSocket repository: reads the ws certificate ARN, publishes its API Gateway domain.",
        "pointers": ["ws-certificate-arn"],
        "registry": ["ws"],
    },
    "s_ai": {
        "y": 344,
        "icon": "api-gateway",
        "title": "AI backend",
        "sub": "other repository",
        "detail": "AI repository: reads the ai certificate ARN, publishes its API Gateway domain (none while disabled).",
        "pointers": ["ai-certificate-arn"],
        "registry": ["ai"],
    },
}

# Every resource of each stack: (plain purpose, node id where the page shows it). Nested stacks are keyed by their
# logical id in the root template; their rows come from the nested template.
RESOURCES: dict[str, dict[str, tuple[str, str]]] = {
    "stk-certificates": {
        "ApiCertificate": (
            "Regional certificate of api.<web domain>, RSA 2048, DNS validated by a record the DNS repository applies from the contract; every API backend attaches it to its custom domain. Deleted with the stack.",
            "c_api",
        ),
        "ApiCertificateArnParameter": (
            "Pointer /oecalc/<env>/api-certificate-arn with the ARN of the api certificate: the contract with the backends. Created only once the certificate is ISSUED.",
            "c_papi",
        ),
        "WssCertificate": (
            "Regional certificate of ws.<web domain> for the WebSocket backend.",
            "c_ws",
        ),
        "WsCertificateArnParameter": ("Pointer /oecalc/<env>/ws-certificate-arn.", "c_pws"),
        "AiCertificate": (
            "Regional certificate of ai.<web domain> for the AI backend; CloudFormation only (no Terraform twin, deviation D1).",
            "c_ai",
        ),
        "AiCertificateArnParameter": ("Pointer /oecalc/<env>/ai-certificate-arn.", "c_pai"),
    },
    "stk-api-hostname": {
        "AlertsStack": ("The alerts nested stack.", "s_alerts"),
        "ApiMonitoringStack": ("Monitoring nested stack of the api certificate.", "s_mon"),
        "WsMonitoringStack": ("Monitoring nested stack of the ws certificate.", "s_mon"),
        "AiMonitoringStack": ("Monitoring nested stack of the ai certificate.", "s_mon"),
    },
    "AlertsStack": {
        "AlertsTopic": (
            "Receives the expiry alarms of all certificates. No customer key: an AWS managed key would block CloudWatch.",
            "a_topic",
        ),
        "AlertsTopicPolicy": (
            "Lets only CloudWatch of the same account publish to the topic and denies any publish without TLS.",
            "a_topic",
        ),
        "AlertsEmailSubscription": (
            "Sends the alarms by email to the support address (SUPPORT_EMAIL, a NoEcho parameter); the recipient confirms it once.",
            "a_sub",
        ),
    },
    "ApiMonitoringStack": {
        "CertExpiry30dAlarm": (
            "Fires when the api certificate has 30 days or less left.",
            "a_alapi",
        ),
        "CertExpiry7dAlarm": ("Fires when the api certificate has 7 days or less left.", "a_alapi"),
    },
    "WsMonitoringStack": {
        "CertExpiry30dAlarm": ("Fires when the ws certificate has 30 days or less left.", "a_alws"),
        "CertExpiry7dAlarm": ("Fires when the ws certificate has 7 days or less left.", "a_alws"),
    },
    "AiMonitoringStack": {
        "CertExpiry30dAlarm": ("Fires when the ai certificate has 30 days or less left.", "a_alai"),
        "CertExpiry7dAlarm": ("Fires when the ai certificate has 7 days or less left.", "a_alai"),
    },
}
