# Workflow pipeline page generator

Sources of `docs/workflows-flow-animation.html`, the offline page that shows every GitHub Actions workflow of this
repository (`ci.yml`, `custom-rules-scan.yml`, `certificates-dev.yml`, `certificates-prod.yml`, `certificates.yml`,
`deploy-dev.yml`, `deploy-prod.yml`, `deploy.yml`, `destroy-dev.yml`, `drift-check.yml`) as release pipelines: jobs,
steps and every scenario the YAML supports (pull request, push, manual, schedule, certificates, deploy, destroy, drift,
failures, and the CloudFormation and Terraform branches selected by `IAC_TOOL`). The composite action
`.github/actions/front-checks` is one YAML step; its checks are shown as tasks of that step.

| File | What it holds |
|---|---|
| `stages.py` | The workflow files (role, triggers) and the stages: one stage is one job, or a part of a long job, with its tasks. Each task names the YAML steps it covers. |
| `scenarios.py` | The scenarios: trigger, which stages run, in which order (`after`), and how each ends (`outcome`, `failAt`, `skip`). |
| `engine.html` | The page engine (layout, playback, themes). Vendored as is; the data is injected, the engine is never edited by hand. |
| `build.py` | Checks the data against the real `.github/workflows/*.yml` and writes the page with the YAML line of every step. |

## Regenerate

From the repository root (PyYAML is the only dependency):

```bash
python3 scripts/diagrams/workflows/build.py          # writes docs/workflows-flow-animation.html
python3 scripts/diagrams/workflows/build.py --check  # exit 1 if the committed page differs from what the sources give
```

The build fails (and writes nothing) when a stage names a job or step that does not exist, when a YAML step is not
covered by any task, or when a scenario is inconsistent. `scripts/tests/test_diagrams.py` runs `--check` in
the CI job "Docs (diagram builders, lint, tests)".

## When to update

After any change in `.github/workflows/`, `.github/actions/` or a script those workflows call (`aws/scripts/*.py`):
edit `stages.py` and `scenarios.py`, set `asOf` in `scenarios.py`, run the build, open the page and look at the
changed scenarios, then commit the sources and the page together. A change that only moves YAML lines still changes
the page (line numbers). Failure scenarios are deduced from the code, not observed.
