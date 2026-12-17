"""Offline rules of the CloudFormation templates (spec 006, tasks 2.1 and 2.2).

The templates are parsed with PyYAML plus a loader that keeps the intrinsic function tags
(``!Ref``, ``!Sub``...) as ``{"Ref": ...}`` style mappings, so the checks need no AWS call.
"""

import json
import re
import unittest
from pathlib import Path

import yaml

CFN_DIR = Path(__file__).resolve().parents[2] / "cloudformation"
ROOT_TEMPLATE = CFN_DIR / "template.yaml"
NESTED_DIR = CFN_DIR / "nested"
CERTIFICATES_TEMPLATE = CFN_DIR / "certificates.yaml"
PARAMETERS_DIR = CFN_DIR / "parameters"

MANDATORY_TAGS = {"team-owner", "project-name", "app-name", "repo-name", "env-type"}
FORBIDDEN_TYPE_PREFIXES = ("AWS::Route53", "AWS::IAM::", "AWS::RAM::")
FORBIDDEN_TEXT = ("HostedZoneId", "ZoneId", "ROUTE53_ZONE_ID", "route53")


class _Loader(yaml.SafeLoader):
    """Safe loader that accepts CloudFormation short-form tags."""


def _construct(loader, suffix, node):
    name = "Ref" if suffix == "Ref" else "Fn::" + suffix
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
        if suffix == "GetAtt":
            value = value.split(".", 1)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)
    return {name: value}


_Loader.add_multi_constructor("!", _construct)


def sub(text):
    """Expected ``!Sub`` node."""
    return {"Fn::Sub": text}


def load(path):
    with path.open(encoding="utf-8") as handle:
        return yaml.load(handle, Loader=_Loader)  # noqa: S506 (SafeLoader subclass)


def all_templates():
    return [ROOT_TEMPLATE, CERTIFICATES_TEMPLATE, *sorted(NESTED_DIR.glob("*.yaml"))]


def resources_of(path):
    return load(path).get("Resources", {})


def tag_keys(tags):
    """Tag keys of a list-style (``Key``/``Value``) or mapping-style tag block."""
    if isinstance(tags, dict):
        return set(tags)
    return {item["Key"] for item in tags}


class CommonRulesTest(unittest.TestCase):
    def test_no_route53_iam_or_ram_resource_in_any_template(self):
        for path in all_templates():
            for name, resource in resources_of(path).items():
                with self.subTest(template=path.name, resource=name):
                    self.assertFalse(resource["Type"].startswith(FORBIDDEN_TYPE_PREFIXES))

    def test_no_zone_reference_in_any_template_or_parameter_file(self):
        files = [*all_templates(), *sorted(PARAMETERS_DIR.glob("*.json"))]
        for path in files:
            text = path.read_text(encoding="utf-8")
            for word in FORBIDDEN_TEXT:
                with self.subTest(file=path.name, word=word):
                    self.assertNotIn(word, text)

    def test_parameter_files_hold_no_account_id_email_or_arn(self):
        for path in sorted(PARAMETERS_DIR.glob("*.json")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertIsNone(re.search(r"\b\d{12}\b", text))
                self.assertNotIn("@", text)
                self.assertNotIn("arn:", text)
                keys = [item["ParameterKey"] for item in json.loads(text)]
                self.assertNotIn("SupportEmail", keys)
                self.assertFalse([key for key in keys if key.endswith("CertificateArn")])

    def test_parameter_files_only_set_declared_parameters(self):
        pairs = {
            "dev-us-east-2.json": ROOT_TEMPLATE,
            "prod-us-east-2.json": ROOT_TEMPLATE,
            "certificates-dev-us-east-2.json": CERTIFICATES_TEMPLATE,
            "certificates-prod-us-east-2.json": CERTIFICATES_TEMPLATE,
        }
        for name, template in pairs.items():
            declared = set(load(template)["Parameters"])
            keys = {
                item["ParameterKey"]
                for item in json.loads((PARAMETERS_DIR / name).read_text(encoding="utf-8"))
            }
            with self.subTest(file=name):
                self.assertLessEqual(keys, declared)

    def test_environment_switches_dev_on_prod_off(self):
        for prefix in ("", "certificates-"):
            for env, expected in (("dev", "true"), ("prod", "false")):
                path = PARAMETERS_DIR / f"{prefix}{env}-us-east-2.json"
                values = {
                    i["ParameterKey"]: i["ParameterValue"]
                    for i in json.loads(path.read_text(encoding="utf-8"))
                }
                with self.subTest(file=path.name):
                    self.assertEqual(values["WsHostEnabled"], expected)
                    self.assertEqual(values["AiHostEnabled"], expected)
                    self.assertEqual(values["EnvironmentType"], env)


# The ws certificate has the logical id WssCertificate since the host move to wss.*.
CERTIFICATE_IDS = {"ws": "WssCertificate"}


class CertificatesTemplateTest(unittest.TestCase):
    def setUp(self):
        self.resources = resources_of(CERTIFICATES_TEMPLATE)
        self.certificates = {
            n: r
            for n, r in self.resources.items()
            if r["Type"] == "AWS::CertificateManager::Certificate"
        }
        self.pointers = {
            n: r for n, r in self.resources.items() if r["Type"] == "AWS::SSM::Parameter"
        }

    def test_three_certificates_and_three_pointers_only(self):
        self.assertEqual(
            set(self.certificates), {"ApiCertificate", "WssCertificate", "AiCertificate"}
        )
        self.assertEqual(len(self.pointers), 3)
        self.assertEqual(len(self.resources), 6)

    def test_every_certificate_is_dns_validated_without_validation_options(self):
        for name, resource in self.certificates.items():
            props = resource["Properties"]
            with self.subTest(resource=name):
                self.assertEqual(props["ValidationMethod"], "DNS")
                self.assertEqual(props["KeyAlgorithm"], "RSA_2048")
                self.assertNotIn("DomainValidationOptions", props)

    def test_every_certificate_deletes_with_the_stack_and_on_replacement(self):
        for name, resource in self.certificates.items():
            with self.subTest(resource=name):
                self.assertEqual(resource.get("DeletionPolicy"), "Delete")
                self.assertEqual(resource.get("UpdateReplacePolicy"), "Delete")

    def test_every_pointer_refs_its_certificate(self):
        pairs = {
            "ApiCertificateArnParameter": "ApiCertificate",
            "WsCertificateArnParameter": "WssCertificate",
            "AiCertificateArnParameter": "AiCertificate",
        }
        for pointer, certificate in pairs.items():
            props = self.pointers[pointer]["Properties"]
            with self.subTest(pointer=pointer):
                self.assertEqual(props["Value"], {"Ref": certificate})
                self.assertEqual(props["Type"], "String")
                self.assertEqual(props["Tier"], "Standard")
                self.assertEqual(
                    self.pointers[pointer].get("Condition"),
                    self.certificates[certificate].get("Condition"),
                )

    def test_pointer_names_are_unchanged(self):
        for host in ("api", "ws", "ai"):
            name = self.pointers[f"{host.capitalize()}CertificateArnParameter"]["Properties"][
                "Name"
            ]
            self.assertEqual(
                name, {"Fn::Sub": f"/${{Context}}/${{EnvironmentType}}/{host}-certificate-arn"}
            )

    def test_mandatory_tags_and_name_tags(self):
        for name, resource in {**self.certificates, **self.pointers}.items():
            tags = resource["Properties"]["Tags"]
            with self.subTest(resource=name):
                self.assertTrue(tag_keys(tags) >= MANDATORY_TAGS)
        for host in ("api", "ws", "ai"):
            tags = self.certificates[CERTIFICATE_IDS.get(host, f"{host.capitalize()}Certificate")][
                "Properties"
            ]["Tags"]
            name_tag = next(t["Value"] for t in tags if t["Key"] == "Name")
            self.assertEqual(
                name_tag,
                {"Fn::Sub": f"acm-${{StrippedRegion}}-${{Context}}-{host}-${{EnvironmentType}}"},
            )
            pointer_tags = self.pointers[f"{host.capitalize()}CertificateArnParameter"][
                "Properties"
            ]["Tags"]
            self.assertEqual(
                pointer_tags["Name"],
                sub(
                    f"ssmp-${{StrippedRegion}}-${{Context}}-{host}-certificate-arn-${{EnvironmentType}}"
                ),
            )

    def test_no_alarm_and_no_topic(self):
        types = {r["Type"] for r in self.resources.values()}
        self.assertFalse({t for t in types if t.startswith(("AWS::CloudWatch", "AWS::SNS"))})


class RootTemplateTest(unittest.TestCase):
    def setUp(self):
        self.template = load(ROOT_TEMPLATE)
        self.resources = self.template["Resources"]

    def test_only_nested_stack_resources(self):
        self.assertEqual(
            {r["Type"] for r in self.resources.values()}, {"AWS::CloudFormation::Stack"}
        )
        self.assertEqual(
            set(self.resources),
            {"AlertsStack", "ApiMonitoringStack", "WsMonitoringStack", "AiMonitoringStack"},
        )

    def test_every_template_url_is_an_existing_local_file(self):
        for name, resource in self.resources.items():
            url = resource["Properties"]["TemplateURL"]
            with self.subTest(resource=name):
                self.assertIsInstance(url, str)
                self.assertFalse(url.startswith(("http", "s3:", "/")))
                self.assertTrue((CFN_DIR / url).is_file())

    def test_ws_and_ai_children_follow_their_switches(self):
        self.assertNotIn("Condition", self.resources["ApiMonitoringStack"])
        self.assertEqual(self.resources["WsMonitoringStack"]["Condition"], "IsWsHostEnabled")
        self.assertEqual(self.resources["AiMonitoringStack"]["Condition"], "IsAiHostEnabled")

    def test_certificate_arns_are_parameters_not_resources(self):
        for name in ("ApiCertificateArn", "WsCertificateArn", "AiCertificateArn"):
            self.assertIn(name, self.template["Parameters"])
        self.assertNotIn("Default", self.template["Parameters"]["ApiCertificateArn"])

    def test_removed_items_are_gone(self):
        text = ROOT_TEMPLATE.read_text(encoding="utf-8")
        self.assertNotIn("Rules", self.template)
        self.assertNotIn("Outputs", self.template)
        self.assertNotIn("Transform", self.template)
        for word in (
            "WeightsGuard",
            "ActiveBackend",
            "ApiRecord",
            "AWS::CertificateManager",
            "DnsName",
            "Weight",
        ):
            with self.subTest(word=word):
                self.assertNotIn(word, text)

    def test_children_carry_the_mandatory_tags(self):
        for name, resource in self.resources.items():
            with self.subTest(resource=name):
                self.assertTrue(tag_keys(resource["Properties"]["Tags"]) >= MANDATORY_TAGS)


class NestedTemplatesTest(unittest.TestCase):
    def test_alerts_stack_keeps_topic_policy_and_subscription(self):
        resources = resources_of(NESTED_DIR / "alerts.yaml")
        self.assertEqual(
            {r["Type"] for r in resources.values()},
            {"AWS::SNS::Topic", "AWS::SNS::TopicPolicy", "AWS::SNS::Subscription"},
        )
        topic = resources["AlertsTopic"]["Properties"]
        self.assertEqual(
            topic["TopicName"],
            {"Fn::Sub": "sns-${StrippedRegion}-${Context}-api-alerts-${EnvironmentType}"},
        )
        self.assertNotIn("KmsMasterKeyId", topic)
        self.assertTrue(tag_keys(topic["Tags"]) >= MANDATORY_TAGS)
        self.assertIn("AlertsTopicArn", load(NESTED_DIR / "alerts.yaml")["Outputs"])

    def test_monitoring_stack_has_the_two_expiry_alarms(self):
        resources = resources_of(NESTED_DIR / "monitoring.yaml")
        alarms = {r["Properties"]["Threshold"]: r["Properties"] for r in resources.values()}
        self.assertEqual(set(alarms), {30, 7})
        self.assertEqual(len(resources), 2)
        for days, props in alarms.items():
            with self.subTest(days=days):
                self.assertEqual(props["Namespace"], "AWS/CertificateManager")
                self.assertEqual(props["MetricName"], "DaysToExpiry")
                self.assertEqual(props["ComparisonOperator"], "LessThanOrEqualToThreshold")
                self.assertEqual(
                    props["AlarmName"],
                    sub(
                        f"alrm-${{StrippedRegion}}-${{Context}}-${{HostLabel}}-cert-expiry-{days}d-${{EnvironmentType}}"
                    ),
                )
                self.assertTrue(tag_keys(props["Tags"]) >= MANDATORY_TAGS)

    def test_nested_templates_avoid_language_extensions(self):
        for path in NESTED_DIR.glob("*.yaml"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(template=path.name):
                self.assertNotIn("LanguageExtensions", text)
                self.assertNotIn("Fn::ForEach", text)


if __name__ == "__main__":
    unittest.main()
