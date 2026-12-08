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
import contract_publisher as cp  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "006")
PREFIX = "/oecalc/dev/dns-contract/"
SENSITIVE = re.compile(r"(?<![0-9])[0-9]{12}(?![0-9])|arn:|@", re.IGNORECASE)
WEIGHTS = {"API_WEIGHT_SLS": "100", "API_WEIGHT_ECS": "50"}


def fixture(name):
    return os.path.join(FIXTURES, name)


def read_text(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def load(name):
    with open(fixture(name), encoding="utf-8") as handle:
        return json.load(handle)


class FakeStore:
    """In-memory SSM: the same contract and exceptions as the CLI adapter."""

    def __init__(self, initial=None):
        self.params = dict(initial or {})
        self.calls = []
        self.read_error = None
        self.fail_write_on = None

    def get_parameters_by_path(self, path):
        self.calls.append(("get", path))
        if self.read_error and path.startswith(self.read_error[0]):
            raise self.read_error[1]
        return {k: v for k, v in self.params.items() if k.startswith(path.rstrip("/") + "/")}

    def create_parameter(self, name, value, tags):
        self.calls.append(("create", name, tags))
        self._write(name, value)

    def update_parameter(self, name, value):
        self.calls.append(("update", name))
        self._write(name, value)

    def delete_parameter(self, name):
        self.calls.append(("delete", name))
        del self.params[name]

    def _write(self, name, value):
        if name == self.fail_write_on:
            raise aws_cli.AwsError("AccessDeniedException")
        self.params[name] = value

    def writes(self):
        return [c for c in self.calls if c[0] != "get"]


def seeded_store():
    return FakeStore(
        {
            **load("registry_full.json"),
            "/oecalc/dev/api-certificate-arn": "placeholder-pointer",
        }
    )


def run(argv, store, environ=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cp.main(argv, store=store, environ=WEIGHTS if environ is None else environ)
    return code, out.getvalue(), err.getvalue()


def args(*extra, command="publish", kind="alias", **_):
    base = [command, "--env", "dev", "--web-domain", "example.test", "--ws", "--ai"]
    if command == "publish":
        base += ["--kind", kind]
    return base + list(extra)


class PublishTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.summary = os.path.join(self.tmp.name, "summary.md")
        self.artifact = os.path.join(self.tmp.name, "contract.json")
        self.outputs = ["--summary", self.summary, "--artifact", self.artifact]

    def publish_validation(self, store):
        return run(
            args("--validations", fixture("validations.json"), *self.outputs, kind="validation"),
            store,
        )

    def test_first_publish_writes_records_then_manifest_last(self):
        store = seeded_store()
        code, _, _ = run(args(*self.outputs), store)
        self.assertEqual(code, 0)
        names = [c[1] for c in store.writes()]
        self.assertEqual(
            names,
            [
                f"{PREFIX}records/alias-ai",
                f"{PREFIX}records/alias-api-ecs",
                f"{PREFIX}records/alias-api-sls",
                f"{PREFIX}records/alias-ws",
                f"{PREFIX}manifests/alias",
            ],
        )
        self.assertTrue(all(c[0] == "create" for c in store.writes()))

    def test_created_parameters_carry_the_name_tag_and_the_five_mandatory_tags(self):
        store = seeded_store()
        run(args(*self.outputs), store)
        tags = next(c[2] for c in store.writes() if c[1].endswith("records/alias-api-sls"))
        self.assertEqual(tags["Name"], "ssmp-useast2-oecalc-dns-contract-alias-api-sls-dev")
        for key in ("team-owner", "project-name", "app-name", "repo-name"):
            self.assertTrue(tags[key])
        self.assertEqual(tags["env-type"], "dev")
        manifest_tags = next(c[2] for c in store.writes() if c[1].endswith("manifests/alias"))
        self.assertEqual(
            manifest_tags["Name"], "ssmp-useast2-oecalc-dns-contract-manifest-alias-dev"
        )

    def test_unchanged_inputs_write_nothing(self):
        store = seeded_store()
        run(args(*self.outputs), store)
        store.calls.clear()
        os.remove(self.summary)
        code, _, _ = run(args(*self.outputs), store)
        self.assertEqual(code, 0)
        self.assertEqual(store.writes(), [])
        self.assertNotIn("contract changed", read_text(self.summary))

    def test_changed_weight_updates_only_that_record_and_the_manifest(self):
        store = seeded_store()
        run(args(*self.outputs), store)
        store.calls.clear()
        os.remove(self.summary)
        run(args(*self.outputs), store, {"API_WEIGHT_SLS": "100", "API_WEIGHT_ECS": "7"})
        self.assertEqual(
            [(c[0], c[1]) for c in store.writes()],
            [
                ("update", f"{PREFIX}records/alias-api-ecs"),
                ("update", f"{PREFIX}manifests/alias"),
            ],
        )
        self.assertIn("contract changed, apply the DNS repository", read_text(self.summary))

    def test_removed_backend_deletes_only_its_own_alias_and_leaves_validation_alone(self):
        store = seeded_store()
        self.publish_validation(store)
        run(args(*self.outputs), store)
        del store.params["/oecalc/dev/api-backends/ecs/dns-name"]
        store.calls.clear()
        code, _, err = run(args(*self.outputs), store, {"API_WEIGHT_SLS": "100"})
        self.assertEqual(code, 0)
        deleted = [c[1] for c in store.writes() if c[0] == "delete"]
        self.assertEqual(deleted, [f"{PREFIX}records/alias-api-ecs"])
        touched = [c[1] for c in store.writes()]
        self.assertFalse([n for n in touched if "validation" in n])
        self.assertIn(f"{PREFIX}records/validation-api", store.params)
        self.assertIn("alias-api-ecs", read_text(self.summary))
        self.assertIn("alias-api-ecs", err)

    def test_validation_kind_never_deletes_alias_records(self):
        store = seeded_store()
        run(args(*self.outputs), store)
        store.calls.clear()
        self.publish_validation(store)
        self.assertFalse([c for c in store.writes() if "alias" in c[1]])

    def test_registry_read_error_changes_nothing_and_names_the_path(self):
        store = seeded_store()
        run(args(*self.outputs), store)
        before = dict(store.params)
        store.calls.clear()
        store.read_error = ("/oecalc/dev/api-backends", aws_cli.AwsError("ThrottlingException"))
        code, _, err = run(args(*self.outputs), store)
        self.assertEqual(code, 1)
        self.assertIn("/oecalc/dev/api-backends/", err)
        self.assertEqual(store.writes(), [])
        self.assertEqual(store.params, before)

    def empty_the_registry(self, store):
        run(args(*self.outputs), store)
        for name in [n for n in store.params if "api-backends" in n]:
            del store.params[name]

    def test_empty_registry_after_published_aliases_fails_and_writes_nothing(self):
        store = seeded_store()
        self.empty_the_registry(store)
        before = dict(store.params)
        store.calls.clear()
        for environ in ({}, {"ALLOW_EMPTY_ALIASES": "TRUE"}, {"ALLOW_EMPTY_ALIASES": "1"}):
            code, _, err = run(args(*self.outputs), store, environ)
            self.assertEqual(code, 1)
            self.assertIn("ALLOW_EMPTY_ALIASES=true", err)
            self.assertEqual(store.writes(), [])
            self.assertEqual(store.params, before)

    def test_empty_registry_with_allow_flag_deletes_the_stale_aliases(self):
        store = seeded_store()
        self.empty_the_registry(store)
        code, _, err = run(args(*self.outputs), store, {"ALLOW_EMPTY_ALIASES": "true"})
        self.assertEqual(code, 0)
        self.assertIn("disappeared", err)
        self.assertEqual([n for n in store.params if "records/alias" in n], [])
        self.assertEqual(json.loads(store.params[f"{PREFIX}manifests/alias"])["record_ids"], [])

    def test_empty_registry_without_previous_aliases_still_publishes_an_empty_set(self):
        store = FakeStore({"/oecalc/dev/api-certificate-arn": "placeholder-pointer"})
        code, _, _ = run(args(*self.outputs), store, {})
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(store.params[f"{PREFIX}manifests/alias"])["record_ids"], [])

    def test_write_error_fails_naming_the_parameter_path(self):
        store = seeded_store()
        store.fail_write_on = f"{PREFIX}records/alias-api-sls"
        code, _, err = run(args(*self.outputs), store)
        self.assertEqual(code, 1)
        self.assertIn(f"{PREFIX}records/alias-api-sls", err)
        self.assertNotIn(f"{PREFIX}manifests/alias", store.params)

    def test_invalid_input_stops_before_any_write(self):
        store = seeded_store()
        code, _, err = run(args(*self.outputs), store, {})
        self.assertEqual(code, 1)
        self.assertIn("weight", err)
        self.assertEqual(store.writes(), [])

    def test_summary_artifact_and_output_hold_no_account_id_arn_or_email(self):
        store = seeded_store()
        _, out, err = run(args(*self.outputs), store)
        self.publish_validation(store)
        for text in (read_text(self.summary), read_text(self.artifact), out, err):
            self.assertIsNone(SENSITIVE.search(text))

    def test_artifact_is_the_full_published_contract_and_summary_lists_the_table(self):
        store = seeded_store()
        self.publish_validation(store)
        run(args(*self.outputs), store)
        artifact = json.loads(read_text(self.artifact))
        self.assertEqual(sorted(artifact["manifests"]), ["alias", "validation"])
        kinds = {r["kind"] for r in artifact["records"]}
        self.assertEqual(kinds, {"alias", "validation"})
        summary = read_text(self.summary)
        self.assertIn("| alias | api.example.test | A |", summary)
        self.assertIn("sha256", summary)

    def test_no_call_targets_a_certificate_pointer_or_anything_outside_the_contract(self):
        store = seeded_store()
        self.publish_validation(store)
        run(args(*self.outputs), store)
        for call in store.writes():
            self.assertTrue(call[1].startswith(PREFIX))
            self.assertFalse(call[1].endswith("-certificate-arn"))

    def test_guard_refuses_a_name_outside_the_contract_path(self):
        guarded = cp.GuardedStore(FakeStore(), "dev")
        for name in (
            "/oecalc/dev/api-certificate-arn",
            "/oecalc/prod/dns-contract/records/x",
            f"{PREFIX}records/api-certificate-arn",
            f"{PREFIX}../api-backends/x",
        ):
            with self.subTest(name=name), self.assertRaises(cp.PublishError):
                guarded.delete_parameter(name)
            with self.assertRaises(cp.PublishError):
                guarded.create_parameter(name, "v", {})


class StoreRobustnessTest(unittest.TestCase):
    def test_foreign_or_malformed_parameters_fail_cleanly_before_any_write(self):
        bad_values = {
            f"{PREFIX}records/other": '{"no":"kind"}',
            f"{PREFIX}records/list": "[1]",
            f"{PREFIX}records/alias-x": '{"id":"alias-x","kind":"alias","name":"n","type":"A"}',
            f"{PREFIX}manifests/alias": '{"record_ids":5}',
            f"{PREFIX}manifests/validation": "not json",
        }
        for name, value in bad_values.items():
            store = seeded_store()
            store.params[name] = value
            with self.subTest(name=name):
                code, _, err = run(args(), store)
                self.assertEqual(code, 1)
                self.assertIn(name, err)
                self.assertNotIn("Traceback", err)
                self.assertEqual(store.writes(), [])

    def test_deleting_an_already_missing_parameter_is_success(self):
        store = seeded_store()
        run(args(), store)
        del store.params["/oecalc/dev/api-backends/ecs/dns-name"]
        original = store.delete_parameter

        def vanished(name):
            original(name)
            raise aws_cli.AwsNotFoundError("ParameterNotFound")

        store.delete_parameter = vanished
        code, _, _ = run(args(), store, {"API_WEIGHT_SLS": "100"})
        self.assertEqual(code, 0)
        self.assertIn(f"{PREFIX}manifests/alias", [c[1] for c in store.writes()])

    def test_missing_validation_id_is_warned_about(self):
        store = seeded_store()
        run(args("--validations", fixture("validations.json"), kind="validation"), store)
        only_api = [load("validations.json")[0]]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "v.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(only_api, handle)
            _, _, err = run(args("--validations", path, kind="validation"), store)
        self.assertIn("validation-ws", err)

    def test_deeply_nested_json_is_an_input_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "deep.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("[" * 20000 + "]" * 20000)
            code, _, err = run(args("--validations", path, kind="validation"), FakeStore())
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)


class DiffTest(unittest.TestCase):
    def test_diff_is_clean_then_returns_2_after_a_manual_edit(self):
        store = seeded_store()
        run(args(), store)
        self.assertEqual(run(args(command="diff"), store)[0], 0)
        store.params[f"{PREFIX}records/alias-api-sls"] = '{"tampered":true}'
        store.calls.clear()
        code, out, _ = run(args(command="diff"), store)
        self.assertEqual(code, 2)
        self.assertIn("records/alias-api-sls", out)
        self.assertEqual([c for c in store.writes()], [])

    def test_diff_reports_a_missing_record_and_an_unexpected_one(self):
        store = seeded_store()
        run(args(), store)
        del store.params[f"{PREFIX}records/alias-ws"]
        store.params[f"{PREFIX}records/alias-api-eks"] = "{}"
        code, out, _ = run(args(command="diff"), store)
        self.assertEqual(code, 2)
        self.assertIn("alias-ws", out)
        self.assertIn("alias-api-eks", out)

    def test_diff_with_validations_compares_that_kind_too(self):
        store = seeded_store()
        run(args(), store)
        extra = ["--validations", fixture("validations.json")]
        self.assertEqual(run(args(*extra, command="diff"), store)[0], 2)

    def test_diff_registry_error_is_an_error_not_a_difference(self):
        store = seeded_store()
        store.read_error = ("/oecalc/dev/api-backends", aws_cli.AwsError("boom"))
        code, _, err = run(args(command="diff"), store)
        self.assertEqual(code, 1)
        self.assertIn("/oecalc/dev/api-backends/", err)


class BuildAndHostileInputTest(unittest.TestCase):
    def test_build_prints_the_contract_from_files_without_a_store(self):
        argv = [
            "build", "--env", "dev", "--web-domain", "example.test", "--ws", "--ai",
            "--registry-file", fixture("registry_full.json"),
            "--validations", fixture("validations.json"),
        ]  # fmt: skip
        code, out, _ = run(argv, None)
        self.assertEqual(code, 0)
        document = json.loads(out)
        self.assertEqual(sorted(document["manifests"]), ["alias", "validation"])
        self.assertEqual(out, cp.dns_contract.canonical_json(document) + "\n")

    def test_environment_with_path_characters_is_refused(self):
        code, _, err = run(["publish", "--env", "../prod", "--web-domain", "example.test",
                            "--kind", "alias"], FakeStore())  # fmt: skip
        self.assertEqual(code, 1)
        self.assertIn("environment", err)

    def test_oversized_or_malformed_json_files_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            big = os.path.join(tmp, "big.json")
            with open(big, "w", encoding="utf-8") as handle:
                handle.write("[" + " " * (cp.MAX_INPUT_BYTES + 1) + "]")
            bad = os.path.join(tmp, "bad.json")
            with open(bad, "w", encoding="utf-8") as handle:
                handle.write("{not json")
            for path in (big, bad):
                with self.subTest(path=os.path.basename(path)):
                    code, _, err = run(args("--validations", path, kind="validation"), FakeStore())
                    self.assertEqual(code, 1)
                    self.assertIn("validations", err)

    def test_publish_validation_requires_the_validations_file(self):
        code, _, err = run(args(kind="validation"), FakeStore())
        self.assertEqual(code, 1)
        self.assertIn("--validations", err)


class AwsCliAdapterTest(unittest.TestCase):
    def cli(self, responses):
        self.commands = []

        def runner(cmd, **kwargs):
            self.commands.append((cmd, kwargs))
            result = responses.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        return aws_cli.SsmCli("us-east-2", runner=runner)

    @staticmethod
    def done(code=0, out="", err=""):
        return subprocess.CompletedProcess([], code, out, err)

    def test_get_parameters_by_path_is_recursive_and_returns_a_mapping(self):
        payload = json.dumps({"Parameters": [{"Name": "/a/b", "Value": "v"}]})
        cli = self.cli([self.done(out=payload)])
        self.assertEqual(cli.get_parameters_by_path("/a"), {"/a/b": "v"})
        cmd, kwargs = self.commands[0]
        self.assertIn("--path=/a", cmd)
        self.assertEqual(cmd[:3], ["aws", "ssm", "get-parameters-by-path"])
        self.assertIn("--recursive", cmd)
        self.assertFalse(kwargs.get("shell", False))
        self.assertGreater(kwargs["timeout"], 0)

    def test_create_uses_string_standard_and_json_tags_without_overwrite(self):
        cli = self.cli([self.done(out="{}")])
        cli.create_parameter("/a/b", '{"k":"v"}', {"Name": "n", "env-type": "dev"})
        cmd = self.commands[0][0]
        self.assertEqual(cmd[cmd.index("--type") + 1], "String")
        self.assertEqual(cmd[cmd.index("--tier") + 1], "Standard")
        self.assertNotIn("--overwrite", cmd)
        self.assertEqual(
            json.loads(cmd[cmd.index("--tags") + 1]),
            [{"Key": "Name", "Value": "n"}, {"Key": "env-type", "Value": "dev"}],
        )

    def test_update_overwrites_without_tags(self):
        cli = self.cli([self.done(out="{}")])
        cli.update_parameter("/a/b", "v")
        cmd = self.commands[0][0]
        self.assertIn("--overwrite", cmd)
        self.assertNotIn("--tags", cmd)

    def test_not_found_is_classified_and_other_errors_are_not(self):
        cli = self.cli(
            [
                self.done(255, err="An error occurred (ParameterNotFound) when calling"),
                self.done(255, err="An error occurred (AccessDeniedException)"),
            ]
        )
        with self.assertRaises(aws_cli.AwsNotFoundError):
            cli.delete_parameter("/a/b")
        with self.assertRaises(aws_cli.AwsError) as ctx:
            cli.delete_parameter("/a/b")
        self.assertNotIsInstance(ctx.exception, aws_cli.AwsNotFoundError)

    def test_timeout_missing_binary_and_bad_json_are_aws_errors(self):
        cli = self.cli(
            [
                subprocess.TimeoutExpired("aws", 60),
                FileNotFoundError("aws"),
                self.done(out="not json"),
            ]
        )
        for _ in range(3):
            with self.assertRaises(aws_cli.AwsError):
                cli.get_parameters_by_path("/a")

    def test_error_text_hides_account_ids_and_arns(self):
        err = "denied for arn:aws:iam::123456789012:role/x in 123456789012"
        cli = self.cli([self.done(255, err=err)])
        with self.assertRaises(aws_cli.AwsError) as ctx:
            cli.delete_parameter("/a/b")
        self.assertIsNone(SENSITIVE.search(str(ctx.exception)))


if __name__ == "__main__":
    unittest.main()
