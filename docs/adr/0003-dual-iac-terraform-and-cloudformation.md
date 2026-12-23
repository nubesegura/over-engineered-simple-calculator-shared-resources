# ADR 0003: Two IaC implementations selected by IAC_TOOL

- Status: accepted (2026-12-03); amendment accepted (2026-12-23): the amendment at the end replaces the decision and the consequences below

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

## Amendment 2026-12-23: CloudFormation deploys, Terraform is prepared offline

Status: accepted (2026-12-23). The new Terraform components are not built yet, and nothing is deployed with Terraform.

**Context.** `dev` and `prod` run on CloudFormation. An unset `IAC_TOOL` selected Terraform, so a lost variable could have
run it over live certificates. DNS records are no longer managed here: the DNS repository applies them.

**Decision.**

- CloudFormation is the only tool that deploys `dev` and `prod`. An unset `IAC_TOOL` means `cloudformation`; any other value
  stops the run before credentials exist. The workflows have no Terraform step that plans, applies, imports or destroys.
- The Terraform version is kept, to be rebuilt on the central blocks and proven offline only. The Terragrunt root refuses every
  command except format, `init` (run with `-backend=false`), `validate` and render.
- Both versions must describe the same resources. The `ai` host exists only in CloudFormation until the new
  components are merged. The accepted differences are the closed list in
  [architecture.md](../architecture.md), "Delta 2026-12-23"; any other difference is a defect.

**Consequences.**

- A template change also updates the Terraform component and its test.
- The offline proof does not show that AWS accepts the configuration or that an import would be clean.
- Moving an environment to Terraform needs its own reviewed change. It imports the live certificates and never recreates
  them: a new certificate stays pending until its DNS record is applied, and every backend reads its ARN from the pointers.
