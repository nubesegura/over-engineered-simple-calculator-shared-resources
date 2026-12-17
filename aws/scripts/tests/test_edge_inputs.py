"""Run from the repository root: pytest aws/scripts/tests"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import edge_inputs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "006")


def load(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return json.load(handle)


def registry(**overrides):
    base = load("registry_full.json")
    base.update(overrides)
    return base


class RegistryTargetsTest(unittest.TestCase):
    def test_published_targets_for_all_hosts(self):
        targets = edge_inputs.normalise_registry(registry(), "dev")
        self.assertEqual(sorted(targets), ["ai", "ecs", "sls", "ws"])
        self.assertEqual(targets["sls"].dns_name, "d-sls111.execute-api.us-east-2.amazonaws.com")
        self.assertEqual(targets["sls"].hosted_zone_id, "ZSLSZONE1234")

    def test_none_empty_and_half_published_are_not_published_for_every_host(self):
        raw = registry()
        for name in ("sls", "ecs", "ws", "ai"):
            raw[f"/oecalc/dev/api-backends/{name}/dns-name"] = "none"
        raw["/oecalc/dev/api-backends/eks/dns-name"] = "d-eks.example.test"
        raw["/oecalc/dev/api-backends/eks/hosted-zone-id"] = ""
        self.assertEqual(edge_inputs.normalise_registry(raw, "dev"), {})

    def test_missing_half_is_ignored_both_directions(self):
        raw = {
            "/oecalc/dev/api-backends/sls/dns-name": "d-sls.example.test",
            "/oecalc/dev/api-backends/ecs/hosted-zone-id": "ZECSZONE1234",
        }
        self.assertEqual(edge_inputs.normalise_registry(raw, "dev"), {})

    def test_unknown_names_and_other_environments_are_ignored(self):
        raw = {
            "/oecalc/dev/api-backends/lambda/dns-name": "x.example.test",
            "/oecalc/dev/api-backends/lambda/hosted-zone-id": "ZABC",
            "/oecalc/prod/api-backends/sls/dns-name": "x.example.test",
            "/oecalc/prod/api-backends/sls/hosted-zone-id": "ZABC",
        }
        self.assertEqual(edge_inputs.normalise_registry(raw, "dev"), {})

    def test_dns_name_without_dot_names_the_parameter(self):
        raw = registry(**{"/oecalc/dev/api-backends/sls/dns-name": "nodot"})
        with self.assertRaises(edge_inputs.InputError) as ctx:
            edge_inputs.normalise_registry(raw, "dev")
        self.assertIn("/oecalc/dev/api-backends/sls/dns-name", str(ctx.exception))

    def test_lowercase_zone_id_names_the_parameter(self):
        raw = registry(**{"/oecalc/dev/api-backends/ecs/hosted-zone-id": "z123"})
        with self.assertRaises(edge_inputs.InputError) as ctx:
            edge_inputs.normalise_registry(raw, "dev")
        self.assertIn("/oecalc/dev/api-backends/ecs/hosted-zone-id", str(ctx.exception))

    def test_read_failure_names_the_registry_path(self):
        with self.assertRaises(edge_inputs.InputError) as ctx:
            edge_inputs.normalise_registry(edge_inputs.READ_FAILED, "dev")
        self.assertIn("/oecalc/dev/api-backends/", str(ctx.exception))

    def test_not_found_is_an_empty_registry(self):
        self.assertEqual(edge_inputs.normalise_registry({}, "dev"), {})


class WeightsTest(unittest.TestCase):
    def targets(self):
        return edge_inputs.normalise_registry(registry(), "dev")

    def test_mixed_weights_and_unset_counts_as_zero(self):
        env = {"API_WEIGHT_SLS": "100", "API_WEIGHT_ECS": ""}
        weighted = edge_inputs.weighted_targets(self.targets(), env)
        self.assertEqual({t.name: w for t, w in weighted}, {"ecs": 0, "sls": 100})

    def test_only_published_backends_are_weighted_and_ai_ws_never(self):
        weighted = edge_inputs.weighted_targets(self.targets(), {"API_WEIGHT_SLS": "1"})
        self.assertEqual([t.name for t, _ in weighted], ["ecs", "sls"])

    def test_all_published_weights_zero_is_refused(self):
        with self.assertRaises(edge_inputs.InputError) as ctx:
            edge_inputs.weighted_targets(self.targets(), {})
        self.assertIn("weight", str(ctx.exception))

    def test_no_published_weighted_backend_is_allowed(self):
        only_ws = {k: v for k, v in registry().items() if "/ws/" in k}
        targets = edge_inputs.normalise_registry(only_ws, "dev")
        self.assertEqual(edge_inputs.weighted_targets(targets, {}), [])

    def test_out_of_range_and_non_numeric_weights_name_the_variable(self):
        for bad in ("256", "abc", "-1", "1.5", " "):
            with self.subTest(bad=bad), self.assertRaises(edge_inputs.InputError) as ctx:
                edge_inputs.weighted_targets(self.targets(), {"API_WEIGHT_SLS": bad})
            self.assertIn("API_WEIGHT_SLS", str(ctx.exception))

    def test_boundary_weight_255_is_accepted(self):
        weighted = edge_inputs.weighted_targets(self.targets(), {"API_WEIGHT_SLS": "255"})
        self.assertEqual(dict((t.name, w) for t, w in weighted)["sls"], 255)


class HostTest(unittest.TestCase):
    def test_hosts_inside_the_web_domain_pass(self):
        edge_inputs.check_hosts("example.test", ["api.example.test", "wss.example.test"])

    def test_web_domain_with_trailing_dot_or_uppercase_is_refused(self):
        for bad in ("example.test.", "Example.test", ""):
            with self.subTest(bad=bad), self.assertRaises(edge_inputs.InputError):
                edge_inputs.check_hosts(bad, ["api.example.test"])

    def test_host_outside_the_web_domain_names_the_host(self):
        for host in ("api.other.test", "api.example.test.", "xexample.test", "API.example.test"):
            with self.subTest(host=host), self.assertRaises(edge_inputs.InputError) as ctx:
                edge_inputs.check_hosts("example.test", ["api.example.test", host])
            self.assertIn(host, str(ctx.exception))


class ResolveTest(unittest.TestCase):
    def test_resolve_alias_inputs_from_fixtures(self):
        variables = load("variables.json")
        resolved = edge_inputs.resolve_alias_inputs(
            env="dev",
            web_domain=variables["web_domain"],
            raw_registry=registry(),
            environ=variables,
            ws_enabled=variables["ws_enabled"],
            ai_enabled=variables["ai_enabled"],
        )
        self.assertEqual([t.name for t, _ in resolved.weighted], ["ecs", "sls"])
        self.assertEqual(resolved.ws.name, "ws")
        self.assertEqual(resolved.ai.name, "ai")

    def test_switch_off_drops_the_host(self):
        resolved = edge_inputs.resolve_alias_inputs(
            "dev", "example.test", registry(), {"API_WEIGHT_SLS": "1"}, False, False
        )
        self.assertIsNone(resolved.ws)
        self.assertIsNone(resolved.ai)

    def test_validation_entries_check_host_name_and_value(self):
        entries = edge_inputs.resolve_validation_inputs("example.test", load("validations.json"))
        self.assertEqual([e.host for e in entries], ["api.example.test", "wss.example.test"])
        self.assertEqual(entries[0].name, "_aaaa1111.api.example.test")
        self.assertEqual(entries[0].value, "_bbbb2222.cccc3333.acm-validations.aws")

    def test_validation_entry_of_the_old_ws_label_is_refused(self):
        bad = [
            dict(load("validations.json")[1], host="ws.example.test", name="_x.ws.example.test.")
        ]
        with self.assertRaises(edge_inputs.InputError):
            edge_inputs.resolve_validation_inputs("example.test", bad)

    def test_validation_entry_outside_the_web_domain_is_refused(self):
        bad = [dict(load("validations.json")[0], host="api.other.test")]
        with self.assertRaises(edge_inputs.InputError) as ctx:
            edge_inputs.resolve_validation_inputs("example.test", bad)
        self.assertIn("api.other.test", str(ctx.exception))

    def test_validation_entry_with_foreign_value_or_malformed_shape_is_refused(self):
        base = load("validations.json")[0]
        for entry in (
            dict(base, value="evil.example.com."),
            dict(base, name="plain.api.example.test."),
            {"host": "api.example.test"},
            "text",
        ):
            with self.subTest(entry=entry), self.assertRaises(edge_inputs.InputError):
                edge_inputs.resolve_validation_inputs("example.test", [entry])


class EmptyValidationTest(unittest.TestCase):
    def test_empty_list_is_refused_and_the_web_domain_is_still_checked(self):
        with self.assertRaises(edge_inputs.InputError) as ctx:
            edge_inputs.resolve_validation_inputs("example.test", [])
        self.assertIn("no validation entries", str(ctx.exception))
        with self.assertRaises(edge_inputs.InputError) as ctx:
            edge_inputs.resolve_validation_inputs("NOT A DOMAIN", [])
        self.assertIn("web domain", str(ctx.exception))


class HostileInputTest(unittest.TestCase):
    def test_environment_name_is_checked_before_it_reaches_a_path(self):
        for bad in ("", "../prod", "dev/x", "DEV", "a" * 17, "dev "):
            with self.subTest(bad=bad), self.assertRaises(edge_inputs.InputError):
                edge_inputs.check_environment(bad)
        edge_inputs.check_environment("dev")

    def test_web_domain_must_be_dns_labels(self):
        for bad in ("exa mple.test", "example..test", "-x.test", "a@b.test", "single"):
            with self.subTest(bad=bad), self.assertRaises(edge_inputs.InputError):
                edge_inputs.check_hosts(bad, [f"api.{bad}"])

    def test_only_the_three_hosts_and_each_once_are_accepted_for_validation(self):
        base = load("validations.json")[0]
        other = dict(base, host="evil.example.test", name="_x1.evil.example.test.")
        with self.assertRaises(edge_inputs.InputError) as ctx:
            edge_inputs.resolve_validation_inputs("example.test", [other])
        self.assertIn("evil.example.test", str(ctx.exception))
        with self.assertRaises(edge_inputs.InputError):
            edge_inputs.resolve_validation_inputs("example.test", [base, base])


if __name__ == "__main__":
    unittest.main()
