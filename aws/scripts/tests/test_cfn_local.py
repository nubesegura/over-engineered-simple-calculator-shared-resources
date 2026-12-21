"""Run from the repository root: pytest aws/scripts/tests

Offline tests of .github/workflows-local/lib/cfn_local.py (weights, param, registry-file and
check-inputs). The helper lives in a git-ignored folder: the module is skipped when it is absent.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(__file__)
LIB = os.path.join(HERE, "..", "..", "..", ".github", "workflows-local", "lib")
SCRIPTS = os.path.join(HERE, "..")
sys.path.insert(0, LIB)
try:
    import cfn_local  # noqa: E402
except ImportError:  # pragma: no cover
    cfn_local = None

REAL_DNS = "d-abc123.execute-api.us-east-2.amazonaws.com"
REAL_ZONE = "ZOJJZC49E0EPZ"
WEIGHT_KEYS = ("API_WEIGHT_SLS", "API_WEIGHT_ECS", "API_WEIGHT_EKS", "API_WEIGHT_INSTANCE")


@unittest.skipIf(cfn_local is None, "cfn_local.py is not present (git-ignored local helper)")
class CfnLocalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        saved = {k: v for k, v in os.environ.items() if k.startswith(("BACKEND_", "API_WEIGHT_"))}
        for key in saved:
            del os.environ[key]
        self.addCleanup(self.restore_environment, saved)

    @staticmethod
    def restore_environment(saved):
        for key in [k for k in os.environ if k.startswith(("BACKEND_", "API_WEIGHT_"))]:
            del os.environ[key]
        os.environ.update(saved)

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def write(self, name, text):
        with open(self.path(name), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return self.path(name)

    def run_helper(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cfn_local.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def params_file(self, ws="true", ai="true"):
        items = [
            {"ParameterKey": "WebDomainName", "ParameterValue": "example.test"},
            {"ParameterKey": "WsHostEnabled", "ParameterValue": ws},
            {"ParameterKey": "AiHostEnabled", "ParameterValue": ai},
        ]
        return self.write("params.json", json.dumps(items))

    def registry_file(self, env):
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in env])
        output = self.path("registry.json")
        code, _, _ = self.run_helper("registry-file", "--env", "dev", "--output", output)
        self.assertEqual(code, 0)
        with open(output, encoding="utf-8") as handle:
            return output, json.load(handle)

    def check(self, registry, ws="true", ai="true"):
        return self.run_helper(
            "check-inputs",
            "--env",
            "dev",
            "--params-file",
            self.params_file(ws, ai),
            "--registry-file",
            registry,
            "--scripts-dir",
            SCRIPTS,
        )

    def test_weights_prefer_the_environment_over_secrets_file(self):
        secrets = self.write(
            "secrets.yml", "API_WEIGHT_SLS: 5\nAPI_WEIGHT_ECS: '7'\nAPI_WEIGHT_EKS: 3 # note\n"
        )
        os.environ["API_WEIGHT_SLS"] = "9"
        code, out, _ = self.run_helper("weights", "--secrets-file", secrets)
        self.assertEqual(code, 0)
        values = dict(line.split("=", 1) for line in out.splitlines())
        self.assertEqual(sorted(values), sorted(WEIGHT_KEYS))
        self.assertEqual(values["API_WEIGHT_SLS"], "9")
        self.assertEqual(values["API_WEIGHT_ECS"], "7")
        self.assertEqual(values["API_WEIGHT_EKS"], "3")
        self.assertEqual(values["API_WEIGHT_INSTANCE"], "")

    def test_param_prints_the_value_or_fails_for_an_unknown_key(self):
        params = self.params_file()
        code, out, _ = self.run_helper("param", "--params-file", params, "--key", "WebDomainName")
        self.assertEqual((code, out.strip()), (0, "example.test"))
        code, _, err = self.run_helper("param", "--params-file", params, "--key", "Missing")
        self.assertNotEqual(code, 0)
        self.assertIn("Missing", err)

    def test_registry_file_maps_variables_to_parameter_names(self):
        _, registry = self.registry_file(
            {"BACKEND_AI_DNS_NAME": REAL_DNS, "BACKEND_AI_HOSTED_ZONE_ID": REAL_ZONE}
        )
        self.assertEqual(
            registry,
            {
                "/oecalc/dev/api-backends/ai/dns-name": REAL_DNS,
                "/oecalc/dev/api-backends/ai/hosted-zone-id": REAL_ZONE,
            },
        )

    def test_registry_file_without_variables_is_empty(self):
        _, registry = self.registry_file({})
        self.assertEqual(registry, {})

    def test_check_inputs_accepts_a_published_ai_host(self):
        registry, _ = self.registry_file(
            {
                "BACKEND_SLS_DNS_NAME": REAL_DNS,
                "BACKEND_SLS_HOSTED_ZONE_ID": REAL_ZONE,
                "BACKEND_AI_DNS_NAME": REAL_DNS,
                "BACKEND_AI_HOSTED_ZONE_ID": REAL_ZONE,
                "API_WEIGHT_SLS": "10",
            }
        )
        code, out, _ = self.check(registry)
        self.assertEqual(code, 0)
        self.assertIn("sls: 10", out)
        self.assertIn("ai alias: yes", out)

    def test_check_inputs_ai_none_is_not_published(self):
        registry, _ = self.registry_file(
            {"BACKEND_AI_DNS_NAME": "none", "BACKEND_AI_HOSTED_ZONE_ID": "none"}
        )
        code, out, _ = self.check(registry)
        self.assertEqual(code, 0)
        self.assertIn("ai alias: no", out)
        self.assertIn("none published", out)

    def test_check_inputs_malformed_values_name_the_parameter(self):
        registry, _ = self.registry_file(
            {"BACKEND_AI_DNS_NAME": "nodots", "BACKEND_AI_HOSTED_ZONE_ID": REAL_ZONE}
        )
        code, _, err = self.check(registry)
        self.assertNotEqual(code, 0)
        self.assertIn("/oecalc/dev/api-backends/ai/dns-name", err)
        registry, _ = self.registry_file(
            {"BACKEND_AI_DNS_NAME": REAL_DNS, "BACKEND_AI_HOSTED_ZONE_ID": "z123"}
        )
        code, _, err = self.check(registry)
        self.assertNotEqual(code, 0)
        self.assertIn("/oecalc/dev/api-backends/ai/hosted-zone-id", err)

    def test_check_inputs_fails_when_published_backends_all_weigh_zero(self):
        registry, _ = self.registry_file(
            {"BACKEND_SLS_DNS_NAME": REAL_DNS, "BACKEND_SLS_HOSTED_ZONE_ID": REAL_ZONE}
        )
        code, _, err = self.check(registry)
        self.assertNotEqual(code, 0)
        self.assertIn("weight", err)


if __name__ == "__main__":
    unittest.main()
