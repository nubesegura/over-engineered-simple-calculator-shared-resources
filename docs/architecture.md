# Architecture

The API edge of the calculator: the public host name `api.<web domain>`, its certificate, the DNS weights that
decide which backend answers, and the certificate expiry alarms. One Terragrunt unit (`api-hostname`) per
environment (`dev`, `prod`), each in its own AWS account, region `us-east-2`.

Diagrams:
- AWS components: [architect_components.drawio](architect_components.drawio), [architect_components.png](architect_components.png)
- Layers: [architect_layers.drawio](architect_layers.drawio), [architect_layers.png](architect_layers.png) (builder: `scripts/diagrams/architect_layers.py`)
- GitHub Actions pipelines (open in a browser; works offline): [workflows-flow-animation.html](workflows-flow-animation.html)
- Scenario animation (open in a browser; works offline): [architecture-scenarios.html](architecture-scenarios.html)

## Components

| Component | Role |
|---|---|
| Regional ACM certificate | TLS for `api.<web domain>`, DNS-validated (automatic renewal), RSA 2048 |
| Route 53 validation record | CNAME that proves ownership of the host name (written with overwrite) |
| SSM parameter `api-certificate-arn` | Contract with the backends: they read the certificate ARN from it |
| Weighted Route 53 alias records | One `A` alias per backend that published its target; the weight (0-255) splits the traffic |
| Backend registry (SSM, read only) | `/oecalc/<env>/api-backends/<name>/{dns-name,hosted-zone-id}`, published by each backend |
| SNS topic, policy and email subscription | Receives the expiry alarms; the policy allows CloudWatch to publish and denies insecure transport |
| 2 CloudWatch alarms | `DaysToExpiry` of the certificate at or below 30 and 7 days |
| Weights guard (`terraform_data`) | Refuses a plan where every published backend has weight 0 |

## Resource inventory

Naming: `<acronym>-<region code>-<context>[-<descriptor>]-<env>` with region code `useast2` and context `oecalc`.
Names are identical in `dev` and `prod` except for the last segment and the domain.

| Resource type | Name or identifier (per environment) | Notes |
|---|---|---|
| `aws_acm_certificate.api` | domain `api.<web domain>`; tag `Name = acm-useast2-oecalc-api-<env>` | `create_before_destroy`; precondition: host name inside the hosted zone |
| `aws_route53_record.validation` | name and value given by ACM (CNAME, TTL 300) | `allow_overwrite = true`; destroy only when no other certificate uses it |
| `aws_acm_certificate_validation.api` | no AWS object | waits for issuance |
| `aws_ssm_parameter.certificate_arn` | `/oecalc/<env>/api-certificate-arn` (String, Standard) | tag `Name = ssm-useast2-oecalc-api-certificate-arn-<env>` |
| `aws_route53_record.api["<backend>"]` | `api.<web domain>`, type `A`, set identifier `<backend>` | one per backend among `sls`, `ecs`, `eks`, `instance` that published its target; alias, target health evaluation off |
| `terraform_data.weights_guard` | no AWS object | precondition on the sum of weights |
| `aws_sns_topic.alerts` | `sns-useast2-oecalc-api-alerts-<env>` | no customer key (an AWS managed key would block CloudWatch) |
| `aws_sns_topic_policy.alerts` | same topic | statements `AllowCloudWatchAlarms` (source account condition) and `DenyInsecureTransport` |
| `aws_sns_topic_subscription.alerts_email` | email endpoint from `SUPPORT_EMAIL` | the recipient must confirm it |
| `aws_cloudwatch_metric_alarm.certificate_expiry["30"/"7"]` | `alrm-useast2-oecalc-api-cert-expiry-<days>d-<env>` | `AWS/CertificateManager` `DaysToExpiry`, minimum, period 1 day, missing data not breaching |

Tags on every resource (provider default tags from `aws/terraform/environments/root.hcl`): `team-owner = nube-segura`,
`project-name = over-engineered-calculator`, `app-name = calc-shared`,
`repo-name = over-engineered-simple-calculator-shared-resources`, `env-type = <env>`.

Differences between `dev` and `prod`: only `env.hcl` (environment name, web domain `...dev.nube-segura.com` versus
`...nube-segura.com`, placeholder email default) and the GitHub environment values (role, account, hosted zone,
weights, email). Both use region `us-east-2`. State bucket per environment: `bckt-useast2-tf-state-<env>-<account-id>`;
state key `over-engineered-simple-calculator-shared-resources/<env>/us-east-2/edge/api-hostname/terraform.tfstate` (changed in spec 004; see the first-prod-deployment note in the README).

Outputs: `certificate_arn`, `api_domain_name`, `active_backends` (name to weight).

### `ai` host (spec 003, `dev` only, CloudFormation only)

Third public host `ai.<web domain>` for the AI backend. These resources exist only in the CloudFormation template
(`aws/cloudformation/template.yaml`); the Terraform module does not manage them (accepted deviation D1). All are
behind `AiHostEnabled` (`true` in dev, `false` in prod, set explicitly in `parameters/<env>-us-east-2.json`).

| Logical resource | Name or identifier (dev) | Notes |
|---|---|---|
| `AiCertificate` (ACM) | domain `ai.<web domain>`; tag `Name = acm-useast2-oecalc-ai-dev` | DNS validated by CloudFormation (`HostedZoneId`), RSA 2048, automatic renewal |
| `AiCertificateArnParameter` (SSM) | `/oecalc/dev/ai-certificate-arn` (String, Standard) | tag `Name = ssm-useast2-oecalc-ai-certificate-arn-dev`; value is the certificate reference, so it exists only after issuance; identifier, not a secret; read by the AI backend |
| `AiCertExpiry30dAlarm`, `AiCertExpiry7dAlarm` | `alrm-useast2-oecalc-ai-cert-expiry-<days>d-dev` | `AWS/CertificateManager` `DaysToExpiry`, minimum, period 1 day, missing data not breaching; actions to the existing alerts topic |
| `AiRecord` (Route 53) | `ai.<web domain>`, type `A`, simple alias | created only when `AiHostEnabled` is `true` and `api-backends/ai/dns-name` and `hosted-zone-id` are both present and neither is empty nor the literal `none`; target health evaluation off; never weighted |

Contract with the AI backend: it reads `ai-certificate-arn` and publishes `/oecalc/<env>/api-backends/ai/{dns-name,hosted-zone-id}`
(`none` while its custom domain is disabled; `api-id` is published but not read here). No new topic, subscription or role.
Outputs: `AiCertificateArn`, `AiDomainName` (conditional on `AiHostEnabled`).
Change set guard: `AiRecord` alone may be removed or retargeted in place; any other removal, replacement or modification of
an `ai` resource is refused. The `ai` host diagram entry is added when the diagrams are regenerated at closing.

### Spec 006 delta (planned, new `dev` and `prod` accounts only): DNS moves to the DNS repository

Status: design rev. 2 (Amendment 1 and design review, 2026-12-07); nothing below is implemented yet. Every Route 53
record and the hosted zone leave this repository: a separate DNS repository applies them in a shared-services account
from the DNS contract published here. Two CloudFormation stacks with their own workflows; `ai` stays CloudFormation
only (deviation D1). Owner decisions 2026-12-07: OD4 = B (alarms and topic in nested stacks of the main stack; the drift check compares each
alarm's `CertificateArn` with its pointer, and Certificates ends with "run Deploy <ENV> now"), OD5 = A (packaging bucket of the SAM artifacts add-on, name read from SSM).

| IaC path | Resource | Change | Name or identifier (per environment) | Notes |
|---|---|---|---|---|
| CloudFormation, certificates stack (new template, workflow `Certificates <ENV>`) | stack | Added | `stk-useast2-oecalc-certificates-<env>` | change set CREATE with `OnStackFailure=DO_NOTHING`, UPDATE with `DisableRollback`; waits up to 45 min inside the 1 h session |
| CloudFormation, certificates stack | `ApiCertificate`, `WssCertificate` (dev), `AiCertificate` (dev) | Moved from the main template | tags `Name = acm-useast2-oecalc-{api,ws,ai}-<env>` | DNS, RSA 2048, no `DomainValidationOptions`; `DeletionPolicy` and `UpdateReplacePolicy` `Delete` (owner decision, prod risk accepted, gap G16). A rollback of the creating operation also deletes the pending certificate; with `DO_NOTHING` a failed create stays `CREATE_FAILED` and the next run retries |
| CloudFormation, certificates stack | `ApiCertificateArnParameter`, `WsCertificateArnParameter`, `AiCertificateArnParameter` | Moved | `/oecalc/<env>/{api,ws,ai}-certificate-arn` (String, Standard); tag `Name = ssmp-useast2-oecalc-{api,ws,ai}-certificate-arn-<env>` | value `!Ref` of the certificate: created only after `ISSUED`; Name tag acronym aligned to `ssmp` (tag only, parameter name unchanged) |
| CloudFormation, main root stack (workflow `Deploy <ENV>`) | root stack | Renamed for the new accounts, packaged | `stk-useast2-oecalc-api-hostname-<env>` | only `AWS::CloudFormation::Stack` children; `TemplateURL` from `aws cloudformation package`; `CAPABILITY_AUTO_EXPAND`; nested names generated by CloudFormation (gap G17) |
| CloudFormation, nested `AlertsStack` | `AlertsTopic`, `AlertsTopicPolicy`, `AlertsEmailSubscription` | Moved into a nested stack | `sns-useast2-oecalc-api-alerts-<env>` | unchanged settings; topic ARN passed to the monitoring stacks as a nested output |
| CloudFormation, nested `ApiMonitoringStack`, `WsMonitoringStack` (dev), `AiMonitoringStack` (dev) | `CertExpiry{30,7}dAlarm` | Moved into nested stacks | `alrm-useast2-oecalc-{api,ws,ai}-cert-expiry-<days>d-<env>` | certificate ARN passed as a parameter resolved by the fail-fast step from the pointer (never in files); `WsHostEnabled`/`AiHostEnabled` conditions on the child stacks |
| CloudFormation, main template | `ZoneId`, `HostedZoneId`, `ApiRecord*`, `WsRecord`, `AiRecord`, 18 backend parameters, `Rules.WeightsGuard`, `ActiveBackend*` outputs | Removed | - | records become contract records; weights and targets go only to the contract builder |
| Terraform (later) | unit `certificates` and unit `api-hostname` | Split | state keys under `.../us-east-2/edge/{certificates,api-hostname}/` | certificates unit: certificates, validation without record FQDNs (waits), pointers from the validation resource (never before `ISSUED`); main unit: topic set and alarms, no certificate, no zone, no records, no registry read, no weights guard |
| Publisher (both workflows, outside IaC state) | `/oecalc/<env>/dns-contract/records/validation-<host>` and `manifests/validation` | Added | tag `Name = ssmp-useast2-oecalc-dns-contract-<id>-<env>` | written by `Certificates <ENV>` only |
| Publisher (both workflows, outside IaC state) | `/oecalc/<env>/dns-contract/records/alias-api-<backend>`, `alias-ws`, `alias-ai` and `manifests/alias` | Added | same tag pattern | written by `Deploy <ENV>` only; fails and writes nothing when the registry cannot be read |
| Workflows | `certificates.yml` (+ dev/prod callers), `deploy.yml`, `drift-check.yml`, `destroy-dev.yml` | Added / changed | concurrency group `iac-<env>` | `IAC_TOOL` switch; deploy fails fast when a certificate is not `ISSUED`; destroy-dev order: root stack, certificates stack, pointers check, contract parameters; `ROUTE53_ZONE_ID` obsolete |
| Guards | `aws/scripts/plan_guard.py`, change-set guard (versioned) | Changed | - | record exceptions removed; inspects nested change sets; refuses certificate and pointer delete or replacement outside destroy |
| Account add-ons (not this repository) | packaging bucket (SAM artifacts add-on) | Required | name read at run time from SSM `/addons/org/sam-artifacts/bucket-name` (never derived from a pattern) | see "Packaging bucket" below |

Counts in the new accounts: `dev` 3 certificates, 3 pointers, topic set, 6 alarms, 4 child stacks, up to 11 contract
parameters; `prod` 1 certificate, 1 pointer, topic set, 2 alarms, 2 child stacks, up to 7 contract parameters.

**Packaging bucket (OD5-A, from the SAM artifacts add-on).** One bucket per account and Region, created by the account
add-ons repository and shared by every repository that adopts nested stacks. This repository does not create it and
never builds its name: `deploy.yml` reads it from the SSM parameter `/addons/org/sam-artifacts/bucket-name` (own account
and Region), masks it in the log, proves ownership with `head-bucket --expected-bucket-owner`, and packages under the
prefix `over-engineered-simple-calculator-shared-resources/<env>/`. A missing or empty parameter stops the run before
anything is uploaded. The add-on bucket has block public access, `BucketOwnerEnforced`, versioning and a TLS-only bucket
policy. Accepted differences from the first design (objects are reproducible build output; CloudFormation keeps its own
copy of a deployed template):

| Design asked | Add-on bucket | Decision |
|---|---|---|
| SSE-KMS with the AWS managed key and Bucket Key | SSE-S3 | Accepted |
| Current objects expire after 30 days | no expiry of current objects (Intelligent-Tiering; noncurrent versions expire after 30 days in non-prod) | Accepted |
| Prefix per repository writable only by the deploy role | prefix isolation by convention only | Accepted |

**Deploy role actions (for the baseline repository; us-east-2; no `route53:*`, no `iam:*`).** *dev-only* marks
destructive actions used only by destroy-dev or the `ROLLBACK_COMPLETE` cleanup; in prod those paths stop red.

| Service | Actions | Resources |
|---|---|---|
| CloudFormation | `CreateChangeSet`, `DescribeChangeSet`, `ExecuteChangeSet`, `DeleteChangeSet`, `ListChangeSets`, `CreateStack`, `UpdateStack`, `GetStackPolicy`, `SetStackPolicy`, `UpdateTerminationProtection` (nested stack handler, caller credentials), `DescribeStacks`, `DescribeStackEvents`, `DescribeStackResource`, `DescribeStackResources`, `ListStackResources`, `GetTemplate`, `GetTemplateSummary`, `DetectStackDrift`, `DetectStackResourceDrift`, `DescribeStackResourceDrifts`, `TagResource`, `UntagResource`; `DeleteStack` *dev-only* (also needed when a child stack goes away, for example `AiHostEnabled` switched off: in prod that change stops red and the owner removes the child) | `stk-useast2-oecalc-certificates-<env>`, `stk-useast2-oecalc-api-hostname-<env>` and its nested stacks (`...-<env>-*`), their change sets |
| CloudFormation | `ValidateTemplate`, `DescribeStackDriftDetectionStatus`, `ListStacks` | `*` |
| Resource Groups Tagging | `tag:GetResources` (post-destroy check of Destroy DEV) | `*` |
| S3 (packaging) | `PutObject`, `GetObject`, `ListBucket` (prefix condition), `GetBucketLocation`; `HeadBucket` (ownership check before packaging) needs `s3:ListBucket` on the bucket without the prefix condition (the request carries no prefix) | packaging bucket (SAM artifacts add-on), repository prefix |
| SSM (packaging) | `GetParameter` | `/addons/org/sam-artifacts/bucket-name` |
| ACM | `RequestCertificate`, `DescribeCertificate`, `ListCertificates`, `AddTagsToCertificate`, `RemoveTagsFromCertificate`, `ListTagsForCertificate`, `UpdateCertificateOptions`, `DeleteCertificate` (also prod: CloudFormation deletes a failed certificate without stable state on the next operation; scope with `aws:ResourceTag/repo-name` if supported) | account certificates |
| SSM | `GetParameter`, `GetParameters`, `GetParametersByPath` | `/oecalc/<env>/api-backends` and `/*` |
| SSM | `PutParameter`, `DeleteParameter`, `DeleteParameters`, `GetParameter(s)`, `GetParametersByPath`, `AddTagsToResource`, `RemoveTagsFromResource`, `ListTagsForResource` | `/oecalc/<env>/dns-contract` and `/*` |
| SSM | `PutParameter`, `GetParameter(s)`, `AddTagsToResource`, `RemoveTagsFromResource`, `ListTagsForResource`; `DeleteParameter` *dev-only* | `/oecalc/<env>/{api,ws,ai}-certificate-arn` |
| SSM | `DescribeParameters` | `*` |
| SNS | `CreateTopic`, `GetTopicAttributes`, `SetTopicAttributes`, `GetDataProtectionPolicy`, `PutDataProtectionPolicy`, `TagResource`, `UntagResource`, `ListTagsForResource`, `Subscribe`, `Unsubscribe`, `ListSubscriptionsByTopic`, `GetSubscriptionAttributes`, `SetSubscriptionAttributes`; `DeleteTopic` *dev-only* | `sns-useast2-oecalc-api-alerts-<env>` |
| SNS | `ListTopics`, `ListSubscriptions` | `*` |
| CloudWatch | `PutMetricAlarm`, `DescribeAlarms`, `TagResource`, `UntagResource`, `ListTagsForResource`; `DeleteAlarms` *dev-only* | `alrm-useast2-oecalc-*-cert-expiry-*` |
| S3 (Terraform, later) | `GetObject`, `PutObject`, `DeleteObject` (key and `.tflock`), `ListBucket` | state bucket created by the baseline |

Reader role for the DNS repository (baseline): `ssm:GetParameter`, `GetParameters` on `/oecalc/<env>/dns-contract/*`,
`GetParametersByPath` on `/oecalc/<env>/dns-contract`; recommended SCP denying contract writes to every other principal.

## Flows

1. **Certificate:** Terraform requests the certificate, writes the validation CNAME in the hosted zone, waits for
   issuance, then publishes the ARN in SSM. Each backend reads that parameter and attaches the certificate to its
   own custom domain.
2. **Registration:** each backend publishes the DNS name and hosted zone ID of its endpoint under
   `/oecalc/<env>/api-backends/<name>/`. At plan time this repository reads that path; a registered backend with both
   parameters gets a weighted alias record.
3. **Traffic:** a client resolves `api.<web domain>`; Route 53 answers with one alias according to the weights.
4. **Alerts:** CloudWatch alarms on `DaysToExpiry` publish to the SNS topic, which emails `SUPPORT_EMAIL`.
5. **Switching:** change the GitHub variable `API_WEIGHT_<NAME>` and run Deploy DEV or Deploy PROD by hand. No other
   repository deploys.

## Deployment order across repositories

1. Account foundation (deployment roles, state bucket, hosted zone), outside these repositories.
2. This repository: certificate, SSM parameter and alarms (with no published backend there are no records).
3. Backends (`sls`, `ecs`, later `eks`, `instance`): read the certificate ARN, create their custom domain, publish their target.
4. This repository again (by hand or by a push): creates the weighted record of the new backend.
5. Web page and Cognito (`over-engineered-simple-calculator-webpage`): uses the host name only.

## Trust boundaries

- Internet to Route 53 and the backend endpoints: public; this repository exposes only DNS names.
- GitHub Actions to AWS: OpenID Connect, role from the secret `ROLE_ARN` of the GitHub environment. The workflow checks
  that the credentials belong to the account in `AWS_ACCOUNT_ID` and that the branch matches the environment
  (`develop` to `dev`, `main` to `prod`).
- Between repositories: only SSM parameters (certificate ARN written here, backend targets written by the backends);
  no shared state, no cross-account access.
- The plan guard refuses deletes and replacements: the certificate, the validation records and the alarms cannot
  disappear by a routine deployment. The only delete it allows is a weighted record of a backend that is no longer
  published (the backend was destroyed); see `aws/scripts/plan_guard.py`. A daily drift check (dev) runs a plan without
  applying and alerts by a failed job.
- The SNS topic accepts publishes only from CloudWatch of the same account and only over TLS.
