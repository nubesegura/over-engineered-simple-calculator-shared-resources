# IaC resource mapping - Terraform and CloudFormation

The AWS infrastructure of this repository is written twice: CloudFormation (`aws/cloudformation/`) and Terraform with
Terragrunt (`aws/terraform/`), whose components use blocks of
[`nubesegura-terraform-modules`](https://github.com/nubesegura/nubesegura-terraform-modules). This page shows where each
piece of one tool is in the other, so a change can be carried across.

CloudFormation is the only tool that deploys this repository, in `dev` and `prod`. The Terraform code is prepared and has
never been deployed; `root.hcl` allows only offline commands. The
[accepted differences](architecture.md#delta-2026-12-23-terraform-on-the-central-blocks-built-not-deployed) between
the two are listed in the architecture page.

## Units and stacks

| Terragrunt unit (`aws/terraform/environments/<env>/us-east-2/`) | Terraform component (`components/`) | CloudFormation stack or nested template (logical id) |
|---|---|---|
| `edge/certificates` | `certificates` | `certificates.yaml`, stack `stk-useast2-oecalc-certificates-<env>` |
| `edge/api-hostname` | `api-hostname` | `template.yaml`, root stack `stk-useast2-oecalc-api-hostname-<env>` |
| `edge/api-hostname`, topic part | `api-hostname` | `nested/alerts.yaml` (`AlertsStack`) |
| `edge/api-hostname`, alarm part | `api-hostname` | `nested/monitoring.yaml` (`ApiMonitoringStack`, `WsMonitoringStack`, `AiMonitoringStack`) |

## Blocks

The pin is recorded in `aws/terraform/block-pins.txt` (release tag and commit).

| Block (`blocks/`) | Tag | Module names (component) | CloudFormation resources it replaces |
|---|---|---|---|
| `acm-certificate` | `v0.8.0` | `certificate` (certificates, `for_each` by host) | `AWS::CertificateManager::Certificate` |
| `sns-topic` | `v0.8.0` | `alerts` (api-hostname) | `AWS::SNS::Topic`, `AWS::SNS::TopicPolicy`, `AWS::SNS::Subscription` |
| `cloudwatch-alarm` | `v0.8.0` | `alarms` (api-hostname) | `AWS::CloudWatch::Alarm` |

## Resource types

How to read the **Kind** column:

- **1:1** - one resource in each tool.
- **Property** - a separate resource in Terraform, a behavior or property of another resource in CloudFormation.

Hosts: `<key>` is `api`, `ws` or `ai` (public labels `api`, `wss`, `ai`). `ws` and `ai` exist only when their switch is on.

### certificates

| Terraform address | Block | CloudFormation logical id and type, or property | Kind |
|---|---|---|---|
| `module.certificate["<key>"]` -> `aws_acm_certificate.this` | `acm-certificate` | `ApiCertificate`, `WssCertificate`, `AiCertificate` `AWS::CertificateManager::Certificate` | 1:1 |
| `module.certificate["<key>"]` -> `aws_acm_certificate_validation.this` | `acm-certificate` | The certificate resource itself waits until it is issued | Property |
| `aws_ssm_parameter.certificate_arn["<key>"]` | component | `ApiCertificateArnParameter`, `WsCertificateArnParameter`, `AiCertificateArnParameter` `AWS::SSM::Parameter` | 1:1 |

### api-hostname

| Terraform address | Block | CloudFormation logical id and type | Kind |
|---|---|---|---|
| `module.alerts` -> `aws_sns_topic.this` | `sns-topic` | `AlertsTopic` `AWS::SNS::Topic` (in `AlertsStack`) | 1:1 |
| `module.alerts` -> `aws_sns_topic_policy.this` | `sns-topic` | `AlertsTopicPolicy` `AWS::SNS::TopicPolicy` | 1:1 |
| `module.alerts` -> `aws_sns_topic_subscription.email` | `sns-topic` | `AlertsEmailSubscription` `AWS::SNS::Subscription` | 1:1 |
| `module.alarms` -> `aws_cloudwatch_metric_alarm.this["<key>-30d"]` | `cloudwatch-alarm` | `CertExpiry30dAlarm` `AWS::CloudWatch::Alarm`, one per monitoring stack | 1:1 |
| `module.alarms` -> `aws_cloudwatch_metric_alarm.this["<key>-7d"]` | `cloudwatch-alarm` | `CertExpiry7dAlarm` `AWS::CloudWatch::Alarm`, one per monitoring stack | 1:1 |

The DNS records, the hosted zone, the DNS contract parameters and the backend registry are in neither tool: see
[the DNS contract](dns-contract.md).

## Inputs and outputs

| Terraform input or output | CloudFormation parameter or output |
|---|---|
| `env_type`, `context`, `region_code` | `EnvironmentType`, `Context`, `StrippedRegion` |
| `web_domain_name`, `ws_host_enabled`, `ai_host_enabled` | `WebDomainName`, `WsHostEnabled`, `AiHostEnabled` |
| `alert_email` | `SupportEmail` |
| `certificates["<key>"].certificate_arn` | `ApiCertificateArn`, `WsCertificateArn`, `AiCertificateArn` (root); `CertificateArn` (monitoring) |
| `certificates["<key>"].domain_name`; in `certificates`, outputs `ApiDomainName`, `WsDomainName`, `AiDomainName` | `DnsLabel` and `WebDomainName` (monitoring) |
| the host key in alarm names | `HostLabel` (monitoring) |
| `mandatory_tags` in `root.hcl` | `TeamOwner`, `ProjectName`, `AppName`, `RepoName`, `EnvironmentType` |
| output `alerts_topic_arn` | output `AlertsTopicArn` of `AlertsStack` |

## Only in one tool

| Item | Tool | Why |
|---|---|---|
| `AlertsStack`, `ApiMonitoringStack`, `WsMonitoringStack`, `AiMonitoringStack` (`AWS::CloudFormation::Stack`) | CloudFormation | Terraform keeps topic and alarms in one component |
| `pending_hosts` input | Terraform | Requests a certificate without waiting for it, until its validation record is published |
| Outputs `validation_records` and `alarm_names` | Terraform | CloudFormation has no output with these values |
| `data` lookups of partition, Region and account in `sns-topic` | Terraform | Pseudo parameters need no lookup |

No template is left without a Terraform counterpart.

## Language constructs

| Terraform / Terragrunt | CloudFormation |
|---|---|
| `variable` and Terragrunt `inputs` | `Parameters` and `aws/cloudformation/parameters/` |
| `output` and `dependency` | `Outputs`, `!GetAtt AlertsStack.Outputs.AlertsTopicArn`, SSM pointers |
| `for_each` over the host map | One resource or nested stack per host, with `Condition` |
| Provider `default_tags` | `Tags` on each resource and nested stack |
| Remote state in S3 | The stack itself |

## Keeping both in step

- A new resource or host is added in both tools in the same change, and this page gets its row.
- A change inside a block is made in `nubesegura-terraform-modules` and reaches this repository with a new pin.
