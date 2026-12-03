# ADR 0003: Two IaC implementations selected by IAC_TOOL

- Status: accepted (2026-12-03)

## Context

The stack `api-hostname` is described twice: as a Terraform module deployed with Terragrunt (`aws/terraform/modules/api-hostname`, `aws/terraform/environments/`) and as a CloudFormation template (`aws/cloudformation/template.yaml`, `aws/cloudformation/parameters/`). `aws/cloudformation/PARITY-REPORT.md` maps the Terraform resources to the template and lists the differences between both.

Both implementations create the same names (SSM parameters, SNS topic, alarm names, Route 53 records), so running both in one environment fails or leaves two tools managing the same object (section 5 of the parity report).

## Decision

- The repository keeps both implementations.
- The GitHub environment variable `IAC_TOOL` (`terraform`, which is the default when unset, or `cloudformation`) says which tool owns an environment.
- `.github/workflows/deploy.yml` (and so Deploy DEV and Deploy PROD), `.github/workflows/drift-check.yml` and `.github/workflows/destroy-dev.yml` run a step that fails before any AWS call when `IAC_TOOL` is anything but `terraform`.
- The local CloudFormation scripts refuse to run unless `IAC_TOOL` is `cloudformation` (section 5 of the parity report).

## Consequences

- An environment is owned by one tool at a time.
- The three workflows above manage Terraform only; they have no CloudFormation path.
- Switching an environment is a destroy with the current tool followed by a deploy with the other. Moving live resources between tools is not covered, and switching prod without a migration plan is not supported (parity report, section 5).
- A difference between the two implementations is a parity gap; [ADR 0002](0002-ai-custom-domain-host.md) records one (the `ai` host exists only in CloudFormation).
