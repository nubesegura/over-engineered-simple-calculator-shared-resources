"""Run from the repository root: pytest aws/scripts/tests"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import plan_guard  # noqa: E402


def rec(key, actions, after_sid=None):
    before = {"set_identifier": key, "weighted_routing_policy": [{"weight": 0}]}
    after = {"set_identifier": after_sid or key, "weighted_routing_policy": [{"weight": 0}]}
    return {
        "address": f'aws_route53_record.api["{key}"]',
        "type": "aws_route53_record",
        "index": key,
        "change": {
            "actions": actions,
            "before": None if actions == ["create"] else before,
            "after": None if actions == ["delete"] else after,
        },
    }


def other(address, rtype, actions):
    return {
        "address": address,
        "type": rtype,
        "change": {"actions": actions, "before": {}, "after": {}},
    }


def ws_rec(actions, name="ws.example.test"):
    before = {"name": name, "type": "A"}
    return {
        "address": "aws_route53_record.ws[0]",
        "type": "aws_route53_record",
        "index": 0,
        "change": {
            "actions": actions,
            "before": None if actions == ["create"] else before,
            "after": None if actions == ["delete"] else before,
        },
    }


class PlanGuardTest(unittest.TestCase):
    def run_cmd(self, command, content):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plan.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(content if isinstance(content, str) else json.dumps(content))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = plan_guard.main([command, path])
        return code, out.getvalue()

    def plan(self, *changes):
        return {"resource_changes": list(changes)}

    def test_wss_move_allows_only_the_ws_certificate_replacement(self):
        # Temporary exception of the ws -> wss host move (remove with the guard exception).
        ok = other("aws_acm_certificate.ws[0]", "aws_acm_certificate", ["create", "delete"])
        self.assertEqual(self.run_cmd("check", self.plan(ok))[0], 0)
        for address, rtype, actions in (
            ("aws_acm_certificate.ws[0]", "aws_acm_certificate", ["delete"]),
            ("aws_acm_certificate.api", "aws_acm_certificate", ["create", "delete"]),
            ("aws_ssm_parameter.ws_certificate_arn[0]", "aws_ssm_parameter", ["create", "delete"]),
        ):
            self.assertEqual(
                self.run_cmd("check", self.plan(ok, other(address, rtype, actions)))[0], 1, address
            )

    def test_first_deployment_with_only_creates_passes(self):
        code, out = self.run_cmd(
            "check",
            self.plan(
                other("aws_acm_certificate.api", "aws_acm_certificate", ["create"]),
                other("aws_ssm_parameter.api_certificate_arn", "aws_ssm_parameter", ["create"]),
                rec("eks", ["create"]),
            ),
        )
        self.assertEqual(code, 0)
        self.assertIn("No delete", out)

    def test_updates_and_no_ops_pass(self):
        code, _ = self.run_cmd(
            "check",
            self.plan(
                rec("eks", ["update"]),
                other("aws_acm_certificate.api", "aws_acm_certificate", ["no-op"]),
                other("data.aws_x.y", "aws_x", ["read"]),
            ),
        )
        self.assertEqual(code, 0)

    def test_empty_plan_passes(self):
        self.assertEqual(self.run_cmd("check", {})[0], 0)

    def test_certificate_delete_or_replacement_fails_naming_it(self):
        for actions in (["delete"], ["create", "delete"], ["delete", "create"]):
            code, out = self.run_cmd(
                "check",
                self.plan(other("aws_acm_certificate.api", "aws_acm_certificate", actions)),
            )
            self.assertEqual(code, 1, actions)
            self.assertIn("certificates: aws_acm_certificate.api", out)

    def test_pointer_delete_fails_naming_it(self):
        code, out = self.run_cmd(
            "check",
            self.plan(
                other("aws_ssm_parameter.ws_certificate_arn[0]", "aws_ssm_parameter", ["delete"])
            ),
        )
        self.assertEqual(code, 1)
        self.assertIn("pointers: aws_ssm_parameter.ws_certificate_arn[0]", out)

    def test_former_record_exceptions_now_fail(self):
        for item in (
            rec("sls", ["delete"]),
            ws_rec(["delete"]),
            rec("eks", ["delete", "create"]),
            ws_rec(["create", "delete"]),
        ):
            self.assertEqual(self.run_cmd("check", self.plan(item))[0], 1, item["address"])

    def test_former_retired_alarm_exception_now_fails(self):
        for name in ("certificate_expiry", "ws_certificate_expiry"):
            for days in ("90", "60", "15", "30", "7"):
                alarm = other(
                    f'aws_cloudwatch_metric_alarm.{name}["{days}"]',
                    "aws_cloudwatch_metric_alarm",
                    ["delete"],
                )
                self.assertEqual(self.run_cmd("check", self.plan(alarm))[0], 1, (name, days))

    def test_refusal_lists_every_offender_and_hides_nothing_else(self):
        code, out = self.run_cmd(
            "check",
            self.plan(
                other("aws_acm_certificate.api", "aws_acm_certificate", ["delete"]),
                other("aws_sns_topic.alerts", "aws_sns_topic", ["delete", "create"]),
                rec("eks", ["update"]),
            ),
        )
        self.assertEqual(code, 1)
        self.assertIn("aws_sns_topic.alerts", out)
        self.assertNotIn("eks", out)

    def test_malformed_json_fails(self):
        self.assertEqual(self.run_cmd("check", "{not json")[0], 1)
        self.assertEqual(self.run_cmd("check", "[]")[0], 1)
        self.assertEqual(self.run_cmd("check", {"resource_changes": [{"address": "x"}]})[0], 1)


if __name__ == "__main__":
    unittest.main()
