"""Run from the repository root: pytest aws/scripts/tests"""

import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import changeset_guard as guard  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "006")
SENSITIVE = re.compile(r"(?<![0-9])[0-9]{12}(?![0-9])|arn:|@", re.IGNORECASE)


def fixture(name):
    return os.path.join(FIXTURES, f"cs_{name}.json")


def run(mode, root, *nested):
    argv = ["--mode", mode, "--root", fixture(root)]
    for name in nested:
        argv += ["--nested", fixture(name)]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = guard.main(argv)
    return code, out.getvalue(), out.getvalue() + err.getvalue()  # third: everything printed


class ChangeSetGuardTest(unittest.TestCase):
    def test_first_deployment_with_only_adds_passes_in_root_and_children(self):
        code, out, _ = run("main", "first_root", "first_nested_alerts", "first_nested_monitoring")
        self.assertEqual(code, 0)
        self.assertIn("AlertsTopic", out)
        self.assertIn("CertExpiry7dAlarm", out)

    def test_table_has_no_arn_account_or_email(self):
        _, out, err = run("main", "first_root", "first_nested_alerts")
        self.assertIsNone(SENSITIVE.search(out + err))

    def test_modify_without_replacement_passes(self):
        self.assertEqual(run("main", "modify_no_replacement")[0], 0)

    def test_empty_change_set_passes(self):
        code, out, _ = run("main", "empty")
        self.assertEqual(code, 0)
        self.assertIn("No changes", out)

    def test_certificate_replacement_fails_and_is_named(self):
        for mode in ("main", "certificates"):
            code, _, err = run(mode, "certificate_replace")
            self.assertEqual(code, 1, mode)
            self.assertIn("ApiCertificate", err)
        self.assertIn("certificate", run("certificates", "certificate_replace")[2].lower())

    def test_wss_move_removes_only_the_old_ws_certificate(self):
        # Temporary exception of the ws -> wss host move (remove with the guard exception).
        for mode in ("main", "certificates"):
            self.assertEqual(run(mode, "ws_certificate_remove")[0], 0, mode)
            self.assertEqual(run(mode, "ws_certificate_replace")[0], 1, mode)

    def test_pointer_remove_fails_and_is_named(self):
        code, _, err = run("certificates", "pointer_remove")
        self.assertEqual(code, 1)
        self.assertIn("pointer", err.lower())
        self.assertIn("WsCertificateArnParameter", err)

    def test_replacement_hidden_in_a_nested_change_set_fails(self):
        for nested in ("nested_replacement", "nested_conditional"):
            code, _, err = run("main", "first_root", nested)
            self.assertEqual(code, 1, nested)
            self.assertIn("nested 1", err)

    def test_child_stack_removal_fails(self):
        code, _, err = run("main", "child_stack_remove")
        self.assertEqual(code, 1)
        self.assertIn("AiMonitoringStack", err)

    def test_child_stack_modify_without_nested_change_set_fails(self):
        code, _, err = run("main", "child_stack_modify_unreviewed")
        self.assertEqual(code, 1)
        self.assertIn("AiMonitoringStack", err)
        self.assertIn("no nested change set", err)

    def test_child_stack_modify_without_nested_change_set_is_allowed_in_destroy(self):
        self.assertEqual(run("destroy", "child_stack_modify_unreviewed")[0], 0)

    def test_destroy_mode_allows_removals_and_replacements(self):
        for name in ("child_stack_remove", "pointer_remove", "certificate_replace"):
            self.assertEqual(run("destroy", name)[0], 0, name)

    def test_unreadable_or_malformed_files_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = {
                "broken.json": "{not json",
                "list.json": "[]",
                "nochanges.json": json.dumps({"Changes": "x"}),
                "noaction.json": json.dumps({"Changes": [{"ResourceChange": {}}]}),
                "stranger.json": json.dumps(
                    {"Changes": [{"Type": "Hook", "ResourceChange": {"Action": "Remove"}}]}
                ),
            }
            for name, text in bad.items():
                path = os.path.join(tmp, name)
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(text)
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = guard.main(["--mode", "main", "--root", path])
                self.assertEqual(code, 1, name)
            missing = guard.main(["--mode", "main", "--root", os.path.join(tmp, "absent.json")])
            self.assertEqual(missing, 1)

    def test_oversized_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "big.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(" " * (guard.MAX_FILE_BYTES + 1))
            self.assertEqual(guard.main(["--mode", "main", "--root", path]), 1)

    def test_too_many_nested_files_are_refused(self):
        argv = ["--mode", "main", "--root", fixture("empty")]
        for _ in range(guard.MAX_NESTED + 1):
            argv += ["--nested", fixture("empty")]
        self.assertEqual(guard.main(argv), 1)

    def test_hostile_logical_id_cannot_inject_a_workflow_command(self):
        change = {
            "Type": "Resource",
            "ResourceChange": {
                "Action": "Remove",
                "LogicalResourceId": "X\n::set-output name=a::b",
                "ResourceType": "AWS::SNS::Topic",
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "hostile.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"Changes": [change]}, handle)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = guard.main(["--mode", "main", "--root", path])
        self.assertEqual(code, 1)
        for line in (out.getvalue() + err.getvalue()).splitlines():
            self.assertFalse(line.startswith("::set-output"), line)


if __name__ == "__main__":
    unittest.main()
