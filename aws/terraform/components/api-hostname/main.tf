# Alerts topic and certificate expiry alarms (team standard ACM-03: 30 and 7 days) of the shared hosts. No customer
# key on the topic (owner decision): the key managed by AWS for SNS would block CloudWatch from publishing.
locals {
  alarm_actions = [module.alerts.topic_arn]

  alarms = { for entry in setproduct(keys(var.certificates), [30, 7]) : "${entry[0]}-${entry[1]}d" => {
    descriptor          = "${entry[0]}-cert-expiry-${entry[1]}d"
    description         = "Certificate of ${var.certificates[entry[0]].domain_name} expires in ${entry[1]} days or less. DNS-validated certificates renew by themselves: check the validation CNAME if this does not clear."
    comparison_operator = "LessThanOrEqualToThreshold"
    threshold           = entry[1]
    evaluation_periods  = 1
    treat_missing_data  = "notBreaching"
    metric = {
      namespace   = "AWS/CertificateManager"
      metric_name = "DaysToExpiry"
      statistic   = "Minimum"
      period      = 86400
      dimensions  = { CertificateArn = var.certificates[entry[0]].certificate_arn }
    }
  } }
}

module "alerts" {
  source = "git::https://github.com/nubesegura/nubesegura-terraform-modules.git//blocks/aws/sns-topic?ref=v1.0.0"

  context                 = var.context
  region_code             = var.region_code
  env_type                = var.env_type
  descriptor              = "api-alerts"
  disable_kms_encryption  = true
  allow_cloudwatch_alarms = true
  email_endpoint          = var.alert_email
}

module "alarms" {
  source = "git::https://github.com/nubesegura/nubesegura-terraform-modules.git//blocks/aws/cloudwatch-alarm?ref=v1.0.0"

  context           = var.context
  region_code       = var.region_code
  env_type          = var.env_type
  alarms            = local.alarms
  alarm_action_arns = local.alarm_actions
  ok_action_arns    = local.alarm_actions
}
