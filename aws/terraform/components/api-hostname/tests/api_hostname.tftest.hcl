# Offline: the AWS provider is mocked, nothing is created. Values of nested/alerts.yaml and nested/monitoring.yaml.
mock_provider "aws" {
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-2:000000000000:sns-useast2-oecalc-api-alerts-dev" }
  }
  mock_data "aws_region" {
    defaults = { region = "us-east-2" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws", dns_suffix = "amazonaws.com" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }
}

variables {
  context     = "oecalc"
  region_code = "useast2"
  env_type    = "dev"
  alert_email = "alerts@calculator.dev"
  certificates = {
    api = { domain_name = "api.demo.dev", certificate_arn = "arn:aws:acm:us-east-2:000000000000:certificate/api" }
    ws  = { domain_name = "wss.demo.dev", certificate_arn = "arn:aws:acm:us-east-2:000000000000:certificate/ws" }
    ai  = { domain_name = "ai.demo.dev", certificate_arn = "arn:aws:acm:us-east-2:000000000000:certificate/ai" }
  }
}

run "dev_has_one_topic_and_six_alarms" {
  command = apply

  assert {
    condition = module.alarms.effective_settings.alarm_count == 6 && sort(values(output.alarm_names)) == tolist([
      "alrm-useast2-oecalc-ai-cert-expiry-30d-dev", "alrm-useast2-oecalc-ai-cert-expiry-7d-dev",
      "alrm-useast2-oecalc-api-cert-expiry-30d-dev", "alrm-useast2-oecalc-api-cert-expiry-7d-dev",
      "alrm-useast2-oecalc-ws-cert-expiry-30d-dev", "alrm-useast2-oecalc-ws-cert-expiry-7d-dev",
    ])
    error_message = "Alarm names of the template."
  }

  assert {
    condition = alltrue([for key, a in local.alarms :
      a.threshold == tonumber(trimsuffix(split("-", key)[1], "d")) &&
      a.comparison_operator == "LessThanOrEqualToThreshold" && a.evaluation_periods == 1 && a.treat_missing_data == "notBreaching" &&
      a.metric.namespace == "AWS/CertificateManager" && a.metric.metric_name == "DaysToExpiry" && a.metric.statistic == "Minimum" &&
      a.metric.period == 86400 && length(a.metric.dimensions) == 1 && a.metric.dimensions.CertificateArn == var.certificates[split("-", key)[0]].certificate_arn
    ])
    error_message = "Metric, thresholds and dimension of the template."
  }

  assert {
    condition     = local.alarms["ws-7d"].description == "Certificate of wss.demo.dev expires in 7 days or less. DNS-validated certificates renew by themselves: check the validation CNAME if this does not clear."
    error_message = "Alarm text of the template."
  }

  assert {
    condition     = local.alarm_actions == [output.alerts_topic_arn] && output.alerts_topic_arn == "arn:aws:sns:us-east-2:000000000000:sns-useast2-oecalc-api-alerts-dev"
    error_message = "The alarms notify the alerts topic."
  }

  assert {
    condition = (
      module.alerts.effective_settings.kms_key_id == null && module.alerts.effective_settings.has_subscription &&
      module.alerts.effective_settings.policy_id == "ApiAlertsTopicPolicy" &&
      join(",", module.alerts.effective_settings.policy_sids) == "AllowCloudWatchAlarms,DenyInsecureTransport"
    )
    error_message = "No customer key, e-mail subscription, CloudWatch publish and TLS only."
  }
}

run "prod_has_two_alarms" {
  command = apply

  variables {
    env_type = "prod"
    certificates = {
      api = { domain_name = "api.demo.dev", certificate_arn = "arn:aws:acm:us-east-2:000000000000:certificate/api" }
    }
  }

  assert {
    condition     = sort(values(output.alarm_names)) == tolist(["alrm-useast2-oecalc-api-cert-expiry-30d-prod", "alrm-useast2-oecalc-api-cert-expiry-7d-prod"])
    error_message = "Only the api host in prod."
  }
}

run "a_pending_certificate_value_is_refused" {
  command = plan

  variables {
    certificates = {
      api = { domain_name = "api.demo.dev", certificate_arn = null }
    }
  }

  expect_failures = [var.certificates]
}
