"""Run from the repository root: python -m unittest discover -s aws/scripts/tests -v

The two versioned diagram pages must match their generators: a workflow, template or scene change without a
regenerated page fails here. The generators need PyYAML: without it the test fails when the CI environment
variable is set (GitHub Actions sets CI=true), so a missing dependency never hides a stale page there; on a local
machine without PyYAML it is skipped with a message.
"""
import importlib.util
import os
import subprocess
import sys
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
BUILDERS = {
    "docs/workflows-flow-animation.html": os.path.join(REPO, "scripts", "diagrams", "workflows", "build.py"),
    "docs/architecture-scenarios.html": os.path.join(REPO, "scripts", "diagrams", "architecture", "build.py"),
}


HAS_YAML = importlib.util.find_spec("yaml") is not None
IN_CI = bool(os.environ.get("CI"))


class DiagramPagesTest(unittest.TestCase):
    def test_pages_are_up_to_date_with_their_generators(self):
        if not HAS_YAML:
            if IN_CI:
                self.fail("PyYAML is not installed on this runner: the diagram pages cannot be checked")
            self.skipTest("PyYAML is not installed (local run): diagram pages not checked")
        for page, build in BUILDERS.items():
            with self.subTest(page=page):
                result = subprocess.run(  # noqa: S603 - fixed interpreter and script of this repository
                    [sys.executable, build, "--check"], cwd=REPO, capture_output=True, text=True, check=False
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    f"{page} is stale: run python3 {os.path.relpath(build, REPO)} and commit the page.\n"
                    f"{result.stdout}{result.stderr}",
                )


if __name__ == "__main__":
    unittest.main()
