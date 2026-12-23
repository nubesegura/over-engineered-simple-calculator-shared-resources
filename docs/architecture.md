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

### Delta 2026-12-23: Terraform on the central blocks (not built, not deployed)

Status: design approved on 2026-12-23. The block, the input and the components below are not built yet, and nothing is
deployed with Terraform. CloudFormation is the only tool that deploys this repository. The Terraform version will be
rebuilt on the blocks of `nubesegura-terraform-modules` and proven offline with simulated providers; nothing is planned
against AWS, imported or replaced. Decision record: [ADR 0003](adr/0003-dual-iac-terraform-and-cloudformation.md), amendment of the same date.

**1. New central block `acm-certificate`** (release C, next free minor version). One call is one public certificate for
one host name. Another Region (for example `us-east-1` for CloudFront) is chosen by the caller with
`providers = { aws = aws.<alias> }` and the matching `region_code`.

| Input | Type, default | Rule |
|---|---|---|
| `context`, `region_code`, `env_type`, `descriptor` | string, required | Same validations as the other blocks; they build the tag `Name = acm-<region_code>-<context>-<descriptor>-<env_type>` |
| `domain_name` | string, required | Lowercase full host name, at most 64 characters, no wildcard |
| `wait_for_issuance` | bool, `true` | `false` creates the certificate and does not wait |
| `issuance_timeout_minutes` | number, `45` | Whole number from 1 to 120; used only while waiting |

| Output | Value |
|---|---|
| `certificate_arn` | ARN of the **issued** certificate, taken from the validation resource; `null` when `wait_for_issuance` is `false` |
| `pending_certificate_arn` | ARN as soon as the certificate exists, possibly not issued; never for a pointer, a listener or a distribution |
| `validation_record` | `{ name, type, value }` of the only validation record |
| `domain_name` | The host name |
| `effective_settings` | `validation_method`, `key_algorithm`, `wait_for_issuance`, `issuance_timeout_minutes`, `name_tag` (for the tests of the components) |

Fixed inside, not inputs: DNS validation, `RSA_2048`, no alternative names, not exportable, never imported, create before
destroy, and a stop when ACM does not return exactly one validation record. The block has no DNS resource, no hosted zone
and no alarm. The wait passes no record names, so it only watches the certificate until ACM issues it.

**2. `sns-topic` without a customer key.** One new input and one input that becomes optional; callers that pass a key see
no change.

| Input | Type, default | Rule |
|---|---|---|
| `disable_kms_encryption` | bool, `false` | `true` creates the topic with no KMS key: message bodies are not encrypted at rest with KMS |
| `kms_key_id` | string, `null` (was required) | Required and not empty while the first input is `false`; must be `null` when it is `true` |

The pattern follows `elasticache-redis`, but not its name `use_service_managed_key`: a topic without a key uses no managed
key, and the key managed by AWS for SNS would stop CloudWatch from publishing. The TLS-only policy stays in both cases.

**3. Hosts as a map.** Two units, as today. The certificates component holds the only list of hosts:

| Key (names, pointers, alarms) | Public label | Created in |
|---|---|---|
| `api` | `api` | `dev`, `prod` |
| `ws` | `wss` | `dev` (`ws_host_enabled`) |
| `ai` | `ai` | `dev` (`ai_host_enabled`, new switch in `env.hcl`) |

- `certificates`: inputs `web_domain_name`, `ws_host_enabled`, `ai_host_enabled`, `pending_hosts` (set of host keys, empty by
  default, only enabled hosts) and the naming inputs. For each enabled host, one `acm-certificate` call (`descriptor` =
  key, `wait_for_issuance` = the key is not in `pending_hosts`). For each host that is not pending, one plain parameter
  `/oecalc/<env>/<key>-certificate-arn` with the description and the tag `Name = ssmp-...` of the template, whose value is
  `certificate_arn`, never `pending_certificate_arn`. Outputs, both maps by key: `certificates`
  (`{ domain_name, certificate_arn }`, without pending hosts) and `validation_records` (every enabled host).
- `api-hostname`: input `certificates` (the map above) and the e-mail; it has no switch of its own, so the two units cannot
  disagree. One `sns-topic` call (`descriptor = "api-alerts"`, `disable_kms_encryption = true`,
  `allow_cloudwatch_alarms = true`) and one `cloudwatch-alarm` call with the keys `<key>-30d` and `<key>-7d`, the topic
  as alarm and OK action, and the texts and thresholds of `nested/monitoring.yaml`. Outputs: `alerts_topic_arn` and
  `alarm_names`. It is applied after the certificates are issued.
- `region_code` comes from the root. This table replaces the "Terraform (later)" row of the spec 006 delta, and `ai` stops
  being a CloudFormation-only host in the code (deviation D1).

**First issuance of a host (for the cutover change; nothing runs today).** The DNS zone lives in another account, so the
validation record must leave this repository before ACM can issue the certificate:

1. Apply `certificates` with the new host in `pending_hosts`: the certificate is requested, the run does not wait, and no
   pointer or alarm exists for that host. The other hosts keep theirs.
2. Publish `validation_records` in the DNS contract, as the Certificates workflow does today; the DNS repository, owner of
   the zone, applies the record.
3. Remove the host from `pending_hosts` and apply again: this run waits for the issuance and then creates the pointer. Then
   apply `api-hostname` for its alarms.

`pending_hosts` is a list and not one switch for the unit, because a single switch would delete the pointers of the hosts
already in service. For the same reason, a host with a pointer never goes back to the list. No `-target` is needed.

ACM stops trying 72 hours after the request, and applying again does not revive that certificate. The recovery is a
reviewed replacement of that certificate alone, with its host in `pending_hosts`, and then steps 2 and 3; the DNS record
already applied stays valid for the same name and account.

**4. Accepted differences against CloudFormation (closed list).** Names, hosts, parameters, thresholds, alarm texts, the
five tags and the `Name` tags are equal; any other difference is a defect.

| # | Difference | Cause | Noticed by an operator |
|---|---|---|---|
| 1 | The topic policy has an `Id` and also denies `sns:Subscribe` without TLS | `sns-topic` block | No (stricter; the e-mail subscription is created over TLS) |
| 2 | When validation takes too long, the run fails and the next run waits again for the same certificate. CloudFormation keeps the stack in progress and may request a new certificate. After 72 hours without validation, Terraform needs the reviewed replacement described above | Validation resource of the provider | **Yes** |
| 3 | No stacks, outputs, change sets or `aws:cloudformation:*` tags. Terraform has its state and a plan | Tool | **Yes** |
| 4 | The alert e-mail is stored in the Terraform state (CloudFormation hides it with `NoEcho`), and reserved example addresses are refused | Tool and `sns-topic` block | **Yes**: a run without the real address stops |
| 5 | While one certificate is being waited for, no new pointer is created or changed, not even for hosts already issued. CloudFormation writes each pointer as soon as its own certificate is issued. Existing pointers stay | Terraform waits for the whole map of certificates; a new host in `pending_hosts` avoids it | **Yes** |

**Acceptance checks.** `dev` values give 3 certificates, 3 pointers, 1 topic and 6 alarms; `prod` values give 1, 1, 1 and
2. A disabled host creates nothing. A pointer never holds a pending certificate. A host in
`pending_hosts` gives a certificate and a validation record but no pointer, and the other hosts do not change. Wait on and off, a second Region, a
missing key without the opt-out, and a key together with the opt-out are tested in the central repository, whose existing
tests pass unmodified.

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
