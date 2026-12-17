"""Run from the repository root: pytest aws/scripts/tests"""

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import aws_cli  # noqa: E402
import cert_gate  # noqa: E402

DOMAIN = "example.test"
ARN = {h: f"arn:aws:acm:<region>:<account-id>:certificate/{h}-1" for h in ("api", "ws", "ai")}
ARN2 = "arn:aws:acm:<region>:<account-id>:certificate/api-2"
STACK = "stk-useast2-oecalc-certificates-dev"
ARN_TEXT = re.compile(r"arn:aws:acm", re.IGNORECASE)


def record(host, label="aaaa"):
    return {
        "name": f"_{label}.{host}.{DOMAIN}.",
        "type": "CNAME",
        "value": f"_{label}.bbbb.acm-validations.aws.",
    }


class FakeApi:
    """In-memory gate API: the same ports as the AWS CLI composition."""

    def __init__(self):
        self.pointers = {}
        self.status = {}
        self.records = {}
        self.stack_states = ["CREATE_COMPLETE"]
        self.stack_arns = {}
        self.candidates = {}
        self.record_calls = 0
        self.status_calls = 0
        self.records_ready_after = 0

    def pointer(self, name):
        return self.pointers.get(name)

    def certificate_status(self, arn):
        self.status_calls += 1
        return self.status[arn]

    def certificate_records(self, arn):
        self.record_calls += 1
        if self.record_calls <= self.records_ready_after:
            return []
        return self.records.get(arn, [])

    def stack_status(self, stack):
        state = self.stack_states.pop(0) if len(self.stack_states) > 1 else self.stack_states[0]
        return state

    def stack_certificate_arn(self, stack, host):
        return self.stack_arns.get(host)

    def find_certificate_arns(self, domain, name_tag):
        return self.candidates.get(domain, [])


def issued_api(*hosts, pointers=True):
    api = FakeApi()
    for host in hosts:
        api.status[ARN[host]] = "ISSUED"
        api.records[ARN[host]] = [record(host)]
        api.stack_arns[host] = ARN[host]
        if pointers:
            api.pointers[f"/oecalc/dev/{host}-certificate-arn"] = ARN[host]
    return api


def run(argv, api, sleeps=None):
    out, err = io.StringIO(), io.StringIO()
    slept = sleeps if sleeps is not None else []
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cert_gate.main(argv, api=api, sleep=slept.append)
    return code, out.getvalue(), err.getvalue()


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output = os.path.join(self.tmp.name, "output")
        self.summary = os.path.join(self.tmp.name, "summary.md")

    def argv(self, hosts="api,ws"):
        return ["check", "--env", "dev", "--hosts", hosts, "--github-output", self.output,
                "--summary-file", self.summary]  # fmt: skip

    def test_issued_certificates_pass_and_arns_go_only_to_the_step_output(self):
        code, out, err = run(self.argv(), issued_api("api", "ws"))
        self.assertEqual(code, 0, out + err)
        outputs = read(self.output)
        self.assertIn(f"api_certificate_arn={ARN['api']}\n", outputs)
        self.assertIn(f"ws_certificate_arn={ARN['ws']}\n", outputs)
        self.assertNotIn("ai_certificate_arn", outputs)
        self.assertIsNone(ARN_TEXT.search(read(self.summary)))
        self.assertIn("api", read(self.summary))
        for arn in (ARN["api"], ARN["ws"]):
            self.assertIn(f"::add-mask::{arn}", out)
        self.assertIsNone(ARN_TEXT.search(err))

    def test_mask_command_comes_before_the_output_is_written(self):
        api = issued_api("api")
        code, out, _ = run(self.argv("api"), api)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("::add-mask::"))

    def test_missing_pointer_fails_naming_host_and_next_step(self):
        api = issued_api("api", "ws", pointers=False)
        code, out, _ = run(self.argv(), api)
        self.assertEqual(code, 1)
        self.assertIn("api", out)
        self.assertIn("ws", out)
        self.assertIn("run Certificates DEV and the DNS repository first", out)
        self.assertFalse(os.path.exists(self.output))

    def test_pending_validation_fails_naming_host_and_status(self):
        api = issued_api("api", "ws")
        api.status[ARN["ws"]] = "PENDING_VALIDATION"
        code, out, _ = run(self.argv(), api)
        self.assertEqual(code, 1)
        self.assertIn("ws", out)
        self.assertIn("PENDING_VALIDATION", out)
        self.assertIn("run Certificates DEV and the DNS repository first", out)
        self.assertIsNone(ARN_TEXT.search(out.replace("::add-mask::", "")))
        self.assertFalse(os.path.exists(self.output))

    def test_a_pointer_that_is_not_an_arn_is_refused_without_echoing_it(self):
        api = issued_api("api")
        api.pointers["/oecalc/dev/api-certificate-arn"] = "bad\n::set-output name=x::y"
        code, out, _ = run(self.argv("api"), api)
        self.assertEqual(code, 1)
        self.assertNotIn("set-output", out)

    def test_unknown_host_environment_or_empty_hosts_are_refused(self):
        for hosts in ("web", "api,,ws", ""):
            self.assertEqual(run(self.argv(hosts), FakeApi())[0], 1, hosts)
        argv = ["check", "--env", "../x", "--hosts", "api"]
        self.assertEqual(run(argv, FakeApi())[0], 1)

    def test_aws_error_fails_with_a_masked_message(self):
        class Broken(FakeApi):
            def pointer(self, name):
                raise aws_cli.AwsError("aws ssm get-parameter failed for x: AccessDenied")

        code, out, _ = run(self.argv("api"), Broken())
        self.assertEqual(code, 1)
        self.assertIn("AccessDenied", out)


class LocateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.records = os.path.join(self.tmp.name, "records.json")

    def argv(self, hosts="api,ws", *extra):
        return ["locate", "--stack", STACK, "--env", "dev", "--web-domain", DOMAIN,
                "--hosts", hosts, "--records-out", self.records, *extra]  # fmt: skip

    def test_stack_resources_give_the_arns_and_the_validation_records(self):
        api = issued_api("api", "ws", pointers=False)
        code, out, _ = run(self.argv(), api)
        self.assertEqual(code, 0, out)
        entries = json.loads(read(self.records))
        self.assertEqual([e["host"] for e in entries], [f"api.{DOMAIN}", f"wss.{DOMAIN}"])
        self.assertEqual(entries[0]["type"], "CNAME")
        self.assertEqual(entries[0]["name"], f"_aaaa.api.{DOMAIN}.")
        self.assertIsNone(ARN_TEXT.search(out + read(self.records)))

    def test_fallback_to_acm_with_one_candidate(self):
        api = issued_api("api", pointers=False)
        api.stack_arns = {}
        api.candidates[f"api.{DOMAIN}"] = [ARN["api"]]
        self.assertEqual(run(self.argv("api"), api)[0], 0)

    def test_fallback_accepts_candidates_with_the_same_validation_record(self):
        api = issued_api("api", pointers=False)
        api.stack_arns = {}
        api.records[ARN2] = [record("api")]
        api.candidates[f"api.{DOMAIN}"] = [ARN["api"], ARN2]
        code, out, _ = run(self.argv("api"), api)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(json.loads(read(self.records))), 1)

    def test_fallback_refuses_candidates_with_different_records(self):
        api = issued_api("api", pointers=False)
        api.stack_arns = {}
        api.records[ARN2] = [record("api", label="zzzz")]
        api.candidates[f"api.{DOMAIN}"] = [ARN["api"], ARN2]
        code, out, _ = run(self.argv("api"), api)
        self.assertEqual(code, 1)
        self.assertIn("api", out)
        self.assertFalse(os.path.exists(self.records))

    def test_no_certificate_found_fails_naming_the_host(self):
        code, out, _ = run(self.argv("ws"), FakeApi())
        self.assertEqual(code, 1)
        self.assertIn(f"wss.{DOMAIN}", out)

    def test_records_that_never_appear_stop_after_the_attempt_limit(self):
        api = issued_api("api", pointers=False)
        api.records[ARN["api"]] = []
        sleeps = []
        code, out, _ = run(self.argv("api"), api, sleeps)
        self.assertEqual(code, 1)
        self.assertEqual(api.record_calls, cert_gate.RECORD_ATTEMPTS)
        self.assertEqual(len(sleeps), cert_gate.RECORD_ATTEMPTS - 1)
        self.assertIn("validation record", out)

    def test_records_that_appear_late_are_used(self):
        api = issued_api("api", pointers=False)
        api.records_ready_after = 2
        sleeps = []
        self.assertEqual(run(self.argv("api"), api, sleeps)[0], 0)
        self.assertEqual(len(sleeps), 2)

    def test_arns_from_options_replace_the_stack_lookup(self):
        api = issued_api("api", pointers=False)
        api.stack_arns = {}
        argv = ["locate", "--env", "dev", "--web-domain", DOMAIN, "--hosts", "api",
                "--arn", f"api={ARN['api']}", "--records-out", self.records]  # fmt: skip
        self.assertEqual(run(argv, api)[0], 0)
        bad = [*argv[:-3], "--arn", "api=not-an-arn", "--records-out", self.records]
        self.assertEqual(run(bad, api)[0], 1)

    def test_locate_needs_a_stack_or_arns(self):
        argv = ["locate", "--env", "dev", "--web-domain", DOMAIN, "--hosts", "api",
                "--records-out", self.records]  # fmt: skip
        self.assertEqual(run(argv, FakeApi())[0], 1)


class WaitTest(unittest.TestCase):
    def argv(self, minutes="45", hosts="api,ws"):
        return ["wait", "--stack", STACK, "--env", "dev", "--web-domain", DOMAIN,
                "--hosts", hosts, "--minutes", minutes]  # fmt: skip

    def test_complete_stack_with_pointers_ends_green(self):
        api = issued_api("api", "ws")
        api.stack_states = ["CREATE_IN_PROGRESS", "CREATE_IN_PROGRESS", "CREATE_COMPLETE"]
        sleeps = []
        code, out, _ = run(self.argv(), api, sleeps)
        self.assertEqual(code, 0, out)
        self.assertIn("run Deploy DEV now", out)
        self.assertEqual(sleeps, [cert_gate.POLL_SECONDS] * 2)
        self.assertIsNone(ARN_TEXT.search(out))

    def test_update_complete_is_green_too(self):
        api = issued_api("api")
        api.stack_states = ["UPDATE_COMPLETE"]
        self.assertEqual(run(self.argv(hosts="api"), api)[0], 0)

    def test_timeout_names_pending_host_record_and_next_step(self):
        api = issued_api("api", "ws", pointers=False)
        api.status[ARN["ws"]] = "PENDING_VALIDATION"
        api.stack_states = ["CREATE_IN_PROGRESS"]
        sleeps = []
        code, out, _ = run(self.argv(minutes="1"), api, sleeps)
        self.assertEqual(code, 1)
        self.assertEqual(len(sleeps), 60 // cert_gate.POLL_SECONDS)
        self.assertIn(f"wss.{DOMAIN}", out)
        self.assertIn(f"_aaaa.ws.{DOMAIN}", out)
        self.assertIn("CNAME", out)
        self.assertIn("_aaaa.bbbb.acm-validations.aws", out)
        self.assertNotIn(f"api.{DOMAIN}", out)
        self.assertIn("apply the DNS repository, then run Certificates DEV again", out)
        self.assertIsNone(ARN_TEXT.search(out))

    def test_polling_is_bounded_by_the_minutes_limit(self):
        api = issued_api("api")
        api.stack_states = ["CREATE_IN_PROGRESS"]
        sleeps = []
        run(self.argv(minutes="2", hosts="api"), api, sleeps)
        self.assertEqual(len(sleeps), 120 // cert_gate.POLL_SECONDS)

    def test_minutes_outside_the_range_are_refused(self):
        for minutes in ("0", "51", "-1", "abc"):
            self.assertEqual(run(self.argv(minutes=minutes), FakeApi())[0], 1, minutes)

    def test_rolled_back_or_failed_stack_fails_at_once(self):
        for state in ("ROLLBACK_COMPLETE", "CREATE_FAILED", "UPDATE_ROLLBACK_COMPLETE", None):
            api = issued_api("api")
            api.stack_states = [state]
            sleeps = []
            code, out, _ = run(self.argv(hosts="api"), api, sleeps)
            self.assertEqual(code, 1, state)
            self.assertEqual(sleeps, [], state)
            self.assertIn(STACK, out)

    def test_complete_stack_with_a_missing_pointer_fails(self):
        api = issued_api("api", pointers=False)
        code, out, _ = run(self.argv(hosts="api"), api)
        self.assertEqual(code, 1)
        self.assertIn("run Certificates DEV and the DNS repository first", out)


class AdapterTest(unittest.TestCase):
    @staticmethod
    def cli(cls, stdout="", stderr="", code=0):
        calls = []

        def runner(cmd, **kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, code, stdout, stderr)

        return cls("us-east-2", runner=runner), calls

    def test_stack_status_and_missing_stack(self):
        cli, calls = self.cli(
            aws_cli.CloudFormationCli, json.dumps({"Stacks": [{"StackStatus": "CREATE_COMPLETE"}]})
        )
        self.assertEqual(cli.stack_status("s"), "CREATE_COMPLETE")
        self.assertEqual(calls[0][:3], ["aws", "cloudformation", "describe-stacks"])
        missing, _ = self.cli(
            aws_cli.CloudFormationCli, stderr="Stack with id s does not exist", code=254
        )
        self.assertIsNone(missing.stack_status("s"))

    def test_stack_resources_skip_entries_without_a_physical_id(self):
        payload = {
            "StackResources": [
                {"LogicalResourceId": "ApiCertificate", "PhysicalResourceId": "p1"},
                {"LogicalResourceId": "WsCertificate"},
            ]
        }
        cli, _ = self.cli(aws_cli.CloudFormationCli, json.dumps(payload))
        self.assertEqual(cli.stack_resources("s"), {"ApiCertificate": "p1"})

    def test_acm_errors_name_a_label_not_the_certificate_arn(self):
        cli, _ = self.cli(
            aws_cli.AcmCli, stderr="AccessDenied for arn:aws:acm:x:1:certificate/a", code=1
        )
        with self.assertRaises(aws_cli.AwsError) as ctx:
            cli.describe_certificate("arn:aws:acm:x:1:certificate/a")
        self.assertNotIn("arn:aws", str(ctx.exception))

    def test_get_parameter_returns_the_value(self):
        cli, calls = self.cli(aws_cli.SsmCli, json.dumps({"Parameter": {"Value": "v"}}))
        self.assertEqual(cli.get_parameter("/oecalc/dev/x"), "v")
        self.assertIn("--name=/oecalc/dev/x", calls[0])


class AwsGateApiTest(unittest.TestCase):
    def test_records_are_taken_for_the_certificate_domain_only(self):
        certificate = {
            "DomainName": f"api.{DOMAIN}",
            "Status": "PENDING_VALIDATION",
            "DomainValidationOptions": [
                {
                    "DomainName": f"api.{DOMAIN}",
                    "ResourceRecord": {"Name": "n", "Type": "CNAME", "Value": "v"},
                },
                {
                    "DomainName": "other.test",
                    "ResourceRecord": {"Name": "x", "Type": "CNAME", "Value": "y"},
                },
                {"DomainName": f"api.{DOMAIN}"},
            ],
        }

        class Acm:
            def describe_certificate(self, arn):
                return certificate

            def list_certificates(self):
                return [
                    {"CertificateArn": ARN["api"], "DomainName": f"api.{DOMAIN}"},
                    {"CertificateArn": ARN2, "DomainName": f"api.{DOMAIN}"},
                    {"CertificateArn": "x", "DomainName": "other.test"},
                ]

            def tags(self, arn):
                return {"Name": "acm-x" if arn == ARN["api"] else "other"}

        api = cert_gate.AwsGateApi(ssm=None, cfn=None, acm=Acm())
        self.assertEqual(api.certificate_status("x"), "PENDING_VALIDATION")
        self.assertEqual(
            api.certificate_records("x"), [{"name": "n", "type": "CNAME", "value": "v"}]
        )
        self.assertEqual(api.find_certificate_arns(f"api.{DOMAIN}", "acm-x"), [ARN["api"]])


if __name__ == "__main__":
    unittest.main()
