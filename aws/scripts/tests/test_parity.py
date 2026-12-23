"""Run from the repository root: pytest aws/scripts/tests

Parity of the two deployment paths (spec 006, criteria 7.1, 7.2, 7.5): the CloudFormation
parameters file plus weights, and the Terragrunt env.hcl, feed the same contract.
"""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dns_contract  # noqa: E402
import edge_inputs  # noqa: E402

HERE = os.path.dirname(__file__)
FIXTURES = os.path.join(HERE, "fixtures", "006")
PARITY = os.path.join(FIXTURES, "parity")
ENVIRONMENTS = os.path.join(HERE, "..", "..", "terraform", "environments")
PARAMETERS = os.path.join(HERE, "..", "..", "cloudformation", "parameters")


def read_json(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return json.load(handle)


def read_text(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


def load_cfn(parameters_file, weights_file="cfn-weights.json"):
    """CloudFormation path: parameters file for env, domain and switches; weights from variables."""
    params = {p["ParameterKey"]: p["ParameterValue"] for p in read_json(PARITY, parameters_file)}
    return {
        "env": params["EnvironmentType"],
        "web_domain": params["WebDomainName"],
        "ws": params["WsHostEnabled"] == "true",
        "ai": params["AiHostEnabled"] == "true",
        "weights": read_json(PARITY, weights_file),
    }


def hcl_value(text, key):
    match = re.search(rf"^\s*{key}\s*=\s*(.+?)\s*$", text, re.MULTILINE)
    if match is None:
        raise AssertionError(f"{key} not found in env.hcl")
    return match.group(1)


def load_terragrunt(env_file):
    """Terragrunt path: literal env.hcl values; no ai switch exists (deviation D1)."""
    text = read_text(env_file)
    weights = {
        f"API_WEIGHT_{name.upper()}": hcl_value(text, name)
        for name in edge_inputs.WEIGHTED_BACKENDS
    }
    return {
        "env": hcl_value(text, "env").strip('"'),
        "web_domain": hcl_value(text, "web_domain_name").strip('"'),
        "ws": hcl_value(text, "ws_host_enabled") == "true",
        "ai": False,
        "weights": weights,
    }


def contract(source):
    validations = edge_inputs.resolve_validation_inputs(
        source["web_domain"], read_json(FIXTURES, "validations.json")
    )
    aliases = edge_inputs.resolve_alias_inputs(
        source["env"],
        source["web_domain"],
        read_json(FIXTURES, "registry_full.json"),
        source["weights"],
        source["ws"],
        source["ai"],
    )
    return dns_contract.build_contract(source["env"], source["web_domain"], validations, aliases)


class ParityTest(unittest.TestCase):
    def test_both_paths_give_identical_contract_with_ai_off(self):
        cfn = contract(load_cfn("cfn-parameters.json"))
        terragrunt = contract(load_terragrunt(os.path.join(PARITY, "env.hcl")))
        self.assertEqual(cfn, terragrunt)
        self.assertEqual(dns_contract.canonical_json(cfn), dns_contract.canonical_json(terragrunt))

    def test_records_order_and_hashes_are_the_compared_content(self):
        document = contract(load_terragrunt(os.path.join(PARITY, "env.hcl")))
        alias_ids = document["manifests"]["alias"]["record_ids"]
        self.assertEqual(alias_ids, ["alias-api-ecs", "alias-api-sls", "alias-ws"])
        self.assertEqual(
            sorted(document["manifests"]), ["alias", "validation"], "one manifest per kind"
        )
        for kind, manifest in document["manifests"].items():
            self.assertRegex(manifest["sha256"], r"^[0-9a-f]{64}$", kind)

    def test_ai_only_exists_on_the_cloudformation_path(self):
        off = contract(load_cfn("cfn-parameters.json"))
        on = contract(load_cfn("cfn-parameters-ai.json"))
        self.assertNotIn("alias-ai", off["manifests"]["alias"]["record_ids"])
        self.assertIn("alias-ai", on["manifests"]["alias"]["record_ids"])
        self.assertNotEqual(off["manifests"]["alias"]["sha256"], on["manifests"]["alias"]["sha256"])
        self.assertEqual(off["manifests"]["validation"], on["manifests"]["validation"])
        terragrunt = contract(load_terragrunt(os.path.join(PARITY, "env.hcl")))
        self.assertNotIn("alias-ai", terragrunt["manifests"]["alias"]["record_ids"])

    def test_real_environments_agree_on_domain_and_ws_switch(self):
        for env in ("dev", "prod"):
            params = {
                p["ParameterKey"]: p["ParameterValue"]
                for p in read_json(PARAMETERS, f"certificates-{env}-us-east-2.json")
            }
            text = read_text(ENVIRONMENTS, env, "env.hcl")
            self.assertEqual(hcl_value(text, "web_domain_name").strip('"'), params["WebDomainName"])
            self.assertEqual(
                hcl_value(text, "ws_host_enabled") == "true", params["WsHostEnabled"] == "true"
            )
            self.assertEqual(hcl_value(text, "env").strip('"'), params["EnvironmentType"])
            self.assertEqual(
                hcl_value(text, "ai_host_enabled") == "true", params["AiHostEnabled"] == "true"
            )

    def test_the_terraform_alarms_notify_on_alarm_and_on_ok(self):
        """The simulated tests cannot read the arguments of a child module."""
        component = os.path.join(ENVIRONMENTS, "..", "components", "api-hostname")
        text = read_text(component, "main.tf")
        for argument in ("alarm_action_arns", "ok_action_arns"):
            self.assertRegex(text, rf"\b{argument}\s*=\s*local\.alarm_actions\b")

    def test_the_terraform_certificate_pointers_take_the_issued_arn(self):
        """Mocked runs give the pending and the issued ARN the same value."""
        component = os.path.join(ENVIRONMENTS, "..", "components", "certificates")
        self.assertRegex(
            read_text(component, "main.tf"),
            r"\bvalue\s*=\s*module\.certificate\[each\.key\]\.certificate_arn\b",
        )
        self.assertRegex(
            read_text(component, "outputs.tf"),
            r"\bcertificate_arn\s*=\s*module\.certificate\[k\]\.certificate_arn\b",
        )

    def test_both_parameter_files_hold_the_same_shared_values(self):
        """Certificates and api-hostname files repeat the domain and switches: no divergence."""
        shared = (
            "EnvironmentType",
            "Context",
            "StrippedRegion",
            "WebDomainName",
            "WsHostEnabled",
            "AiHostEnabled",
        )
        for env in ("dev", "prod"):
            main = {
                p["ParameterKey"]: p["ParameterValue"]
                for p in read_json(PARAMETERS, f"{env}-us-east-2.json")
            }
            certs = {
                p["ParameterKey"]: p["ParameterValue"]
                for p in read_json(PARAMETERS, f"certificates-{env}-us-east-2.json")
            }
            for key in shared:
                self.assertEqual(
                    main[key], certs[key], f"{env}: {key} differs between the two parameter files"
                )


if __name__ == "__main__":
    unittest.main()
