# Over-engineered simple calculator - shared resources

Infrastructure shared by every backend of the calculator (`sls`, `ecs`, later `eks` and `instance`) and owned by
none of them: the **API edge**. It lives here so that changing which backend answers never rebuilds or
redeploys the web page, and a new backend is added in one place.

## What is here

- A regional ACM certificate for `api.<web domain>` (and, in `dev`, `wss` and `ai`), published in SSM at
  `/oecalc/<env>/<host>-certificate-arn` (the backends read it).
- The DNS records as a contract in SSM, applied by the DNS repository: certificate validation and one weighted alias per
  backend that published its target in `/oecalc/<env>/api-backends/<name>/{dns-name,hosted-zone-id}`.
- Certificate expiry alarms (30 and 7 days) and their SNS topic with an email subscription.

Not here: the web page and Cognito (`over-engineered-simple-calculator-webpage`), the backends, the
account foundation (deployment roles, state bucket, hosted zone).

## Switching traffic

Weights are GitHub environment variables, one per backend, 0 to 255 (unset counts as 0):

| Variable | Backend |
|---|---|
| `API_WEIGHT_SLS` | serverless version |
| `API_WEIGHT_ECS` | ECS Fargate version |
| `API_WEIGHT_EKS` | EKS version (later) |
| `API_WEIGHT_INSTANCE` | Instance version (later) |

Change the variable(s) of the environment, then run the workflow **Deploy DEV** (or **Deploy PROD**) by hand:
then apply the DNS contract from the DNS repository. A backend that has not published its target gets no record,
and the run fails when every published backend has weight 0. The deploy summary lists the published records.

## Layout

| Path | Content |
|---|---|
| `aws/terraform/components/` | Terraform components on the central blocks: `certificates/` (certificates, SSM pointers) and `api-hostname/` (alert topic, alarms) |
| `aws/terraform/environments/` | Terragrunt root (`root.hcl`), `common/` units and, per environment, `env.hcl`, `_global/` and the active region `us-east-2/` (`region.hcl`, units at `edge/certificates/` and `edge/api-hostname/`) |
| `aws/cloudformation/` | CloudFormation templates and parameters: what `dev` and `prod` deploy (Terraform is prepared, not deployed) |
| `aws/scripts/` | Certificate gate, DNS contract publisher, change set guard, post-destroy check and their tests |
| `.github/workflows/` | `ci.yml` and the deployment workflows (`develop` deploys `dev`, `main` deploys `prod`; on push only when the repository variable `DEPLOY_ON_PUSH` is `true`, a manual run always deploys) |

Cloud roots are isolated under `aws/` (an `azure/` root can be added later without touching it). Local-only helper scripts live in `.github/workflows-local/` and are not versioned, nor is the management-account parameters file. The local `secrets.yml` is read from `aws/terraform/environments/<env>/secrets.yml` (git-ignored).

> **Before the first prod deployment (push to `main`, Terraform or CloudFormation):** the Terraform state key
> changed when the unit moved under `aws/terraform/environments/<env>/us-east-2/edge/api-hostname/`.
> Old key: `over-engineered-simple-calculator-shared-resources/prod/api-hostname/terraform.tfstate`.
> New key: `over-engineered-simple-calculator-shared-resources/prod/us-east-2/edge/api-hostname/terraform.tfstate`.
> The deployment is blocked until a read-only listing of the prod state bucket shows no object at the old key. If one
> exists, move it to the new key with the owner's authorization before any `plan`. Basis (deviation STATE-KEY-004):
> the new key was accepted from the 2026-10-07 read-only check (no API edge in prod, first deployment pending); the
> listing itself has not been run yet. `dev` needs no check (owned by CloudFormation, no state bucket).

## Deployment

GitHub environment `dev` or `prod` needs the secrets `ROLE_ARN`, `AWS_ACCOUNT_ID` and `SUPPORT_EMAIL`, and the
variables `AWS_REGION` and the `API_WEIGHT_*` above. Run **Certificates** first, then **Deploy**. The deployment refuses
any change set that removes or replaces a resource: those need a reviewed manual run. A daily drift check (dev) reports
differences without changing anything.

## Documentation

- [Architecture](docs/architecture.md): components, resource inventory, flows, deployment order, trust boundaries.
- [Technical guide](docs/technical.md): state keys, variables, workflows, adding a backend, switching weights.
- [IaC resource mapping](docs/iac-resource-mapping.md): Terraform and CloudFormation, piece by piece.
- [DNS contract](docs/dns-contract.md): the records this repository publishes for the DNS repository.
- [ADR 0001](docs/adr/0001-api-edge-in-a-shared-repository.md): why the API edge lives here.
- [ADR 0002](docs/adr/0002-ai-custom-domain-host.md): dedicated ACM certificate and DNS alias for the AI backend host.
- [Migrations](docs/migrations/README.md): how resources are moved between Terraform states.

## Destroying the dev environment

The manual workflow **Destroy DEV** (`.github/workflows/destroy-dev.yml`) tears down this repository's `dev` environment. There are no approvers (single-user organization), so the safety is inside the workflow:

1. Run it from the `develop` branch (Actions, Destroy DEV, Run workflow). The default mode is **plan**: it lists what would be destroyed and touches nothing.
2. Read the summary of the run. To destroy, run it again with mode **destroy** and type the name of this repository in `confirm`.
3. It uses the `dev` GitHub environment and the dev AWS account only; the account is verified before anything runs. There is no destroy workflow for `prod`.

Teardown order across the repositories: the backends (`ecs`, `sls`) first, then the web page (`webpage`), then `shared-resources` (certificate and DNS of the API). The Terraform state bucket and the GitHub variables and secrets are not removed.

Notes: the workflow refuses mode destroy while any backend still publishes its target under `/oecalc/dev/api-backends`, because the backends depend on the certificate and on the records of this repository.
