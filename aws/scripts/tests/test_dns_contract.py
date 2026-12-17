"""Run from the repository root: pytest aws/scripts/tests"""

import hashlib
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dns_contract  # noqa: E402
import edge_inputs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "006")
WEB = "example.test"


def load(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return json.load(handle)


def alias_inputs(ws=True, ai=True, registry=None):
    return edge_inputs.resolve_alias_inputs(
        "dev",
        WEB,
        load("registry_full.json") if registry is None else registry,
        {"API_WEIGHT_SLS": "100", "API_WEIGHT_ECS": "50"},
        ws,
        ai,
    )


def validations():
    return edge_inputs.resolve_validation_inputs(WEB, load("validations.json"))


def by_id(records):
    return {record["id"]: record for record in records}


class ValidationRecordsTest(unittest.TestCase):
    def test_fields_are_exactly_the_documented_ones(self):
        records = by_id(dns_contract.build_validation_records(validations()))
        self.assertEqual(sorted(records), ["validation-api", "validation-wss"])
        self.assertEqual(
            records["validation-api"],
            {
                "id": "validation-api",
                "kind": "validation",
                "name": "_aaaa1111.api.example.test",
                "type": "CNAME",
                "value": "_bbbb2222.cccc3333.acm-validations.aws",
                "ttl": 300,
                "validates": "api.example.test",
                "permanent": True,
            },
        )


class AliasRecordsTest(unittest.TestCase):
    def test_weighted_api_records_one_per_published_backend(self):
        records = by_id(dns_contract.build_alias_records(alias_inputs()))
        self.assertEqual(
            records["alias-api-sls"],
            {
                "id": "alias-api-sls",
                "kind": "alias",
                "name": "api.example.test",
                "type": "A",
                "alias": {
                    "dns_name": "d-sls111.execute-api.us-east-2.amazonaws.com",
                    "hosted_zone_id": "ZSLSZONE1234",
                    "evaluate_target_health": False,
                },
                "routing": "weighted",
                "set_identifier": "sls",
                "weight": 100,
            },
        )
        self.assertEqual(records["alias-api-ecs"]["weight"], 50)
        self.assertNotIn("alias-api-eks", records)
        self.assertNotIn("alias-api-ai", records)

    def test_simple_records_for_ws_and_ai_have_no_weight_and_no_ttl(self):
        records = by_id(dns_contract.build_alias_records(alias_inputs()))
        for record_id, host in (("alias-ws", "wss"), ("alias-ai", "ai")):
            record = records[record_id]
            self.assertEqual(record["name"], f"{host}.example.test")
            self.assertEqual(record["routing"], "simple")
            for absent in ("weight", "set_identifier", "ttl"):
                self.assertNotIn(absent, record)
        for record in records.values():
            self.assertNotIn("ttl", record)

    def test_switch_off_or_unpublished_target_gives_no_record(self):
        records = by_id(dns_contract.build_alias_records(alias_inputs(ws=False)))
        self.assertNotIn("alias-ws", records)
        self.assertIn("alias-ai", records)
        raw = {k: v for k, v in load("registry_full.json").items() if "/ws/" not in k}
        records = by_id(dns_contract.build_alias_records(alias_inputs(registry=raw)))
        self.assertNotIn("alias-ws", records)

    def test_empty_registry_gives_an_empty_alias_set(self):
        self.assertEqual(dns_contract.build_alias_records(alias_inputs(registry={})), [])


class ManifestAndDeterminismTest(unittest.TestCase):
    def build(self, **kwargs):
        return dns_contract.build_contract("dev", WEB, validations(), alias_inputs(**kwargs))

    def test_same_inputs_give_byte_identical_output(self):
        first = dns_contract.canonical_json(self.build())
        self.assertEqual(first, dns_contract.canonical_json(self.build()))

    def test_input_order_does_not_change_records_or_hash(self):
        shuffled = list(reversed(load("registry_full.json").items()))
        reversed_validations = list(reversed(validations()))
        document = dns_contract.build_contract(
            "dev", WEB, reversed_validations, alias_inputs(registry=dict(shuffled))
        )
        self.assertEqual(
            dns_contract.canonical_json(document), dns_contract.canonical_json(self.build())
        )

    def test_manifest_fields_and_hash_cover_only_its_kind(self):
        document = self.build()
        manifest = document["manifests"]["alias"]
        self.assertEqual(
            sorted(manifest),
            [
                "environment",
                "kind",
                "producer",
                "record_ids",
                "schema_version",
                "sha256",
                "web_domain",
            ],
        )
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["environment"], "dev")
        self.assertEqual(manifest["web_domain"], WEB)
        self.assertEqual(
            manifest["record_ids"],
            ["alias-ai", "alias-api-ecs", "alias-api-sls", "alias-ws"],
        )
        records = [r for r in document["records"] if r["kind"] == "alias"]
        expected = hashlib.sha256(dns_contract.canonical_json(records).encode()).hexdigest()
        self.assertEqual(manifest["sha256"], expected)
        other = self.build(ws=False)
        self.assertEqual(
            other["manifests"]["validation"]["sha256"],
            document["manifests"]["validation"]["sha256"],
        )
        self.assertNotEqual(other["manifests"]["alias"]["sha256"], manifest["sha256"])

    def test_document_without_alias_inputs_has_validation_only(self):
        document = dns_contract.build_contract("dev", WEB, validations(), None)
        self.assertEqual(sorted(document["manifests"]), ["validation"])

    def test_no_field_names_the_producer_repository(self):
        text = dns_contract.canonical_json(self.build())
        self.assertNotIn("shared-resources", text.replace(dns_contract.PRODUCER, ""))


class SafetyTest(unittest.TestCase):
    def test_values_that_look_like_account_arn_or_email_are_refused(self):
        for value in (
            "a123456789012.elb.example.test",
            "x.arn:aws.example.test",
            "a@b.example.test",
        ):
            raw = load("registry_full.json")
            raw["/oecalc/dev/api-backends/sls/dns-name"] = value
            with self.subTest(value=value), self.assertRaises(dns_contract.ContractError):
                dns_contract.build_alias_records(alias_inputs(registry=raw))

    def test_a_record_over_4_kb_is_refused(self):
        raw = load("registry_full.json")
        raw["/oecalc/dev/api-backends/sls/dns-name"] = "a." + "b" * 4100 + ".example.test"
        with self.assertRaises(dns_contract.ContractError):
            dns_contract.build_alias_records(alias_inputs(registry=raw))

    def test_sensitive_values_are_refused_in_the_environment_and_domain_too(self):
        with self.assertRaises(dns_contract.ContractError):
            dns_contract.build_contract("dev", "a@example.test", [], None)


if __name__ == "__main__":
    unittest.main()
