# ---------------------------------------------------------
# WebSocket host (wss.<web domain>): two expiry alarms (ACM-03) on the certificate of the certificates unit,
# same topic as the api alarms. Everything here is behind var.ws_host_enabled (on in dev, off in prod).
# ---------------------------------------------------------
resource "aws_cloudwatch_metric_alarm" "ws_certificate_expiry" {
  for_each = var.ws_host_enabled ? toset([for days in var.certificate_expiry_alert_days : tostring(days)]) : toset([])

  alarm_name          = "alrm-${local.name_mid}-ws-cert-expiry-${each.value}d-${var.env_type}"
  alarm_description   = "Certificate of ${local.ws_domain_name} expires in ${each.value} days or less. DNS-validated certificates renew by themselves: check the validation CNAME if this does not clear."
  namespace           = "AWS/CertificateManager"
  metric_name         = "DaysToExpiry"
  dimensions          = { CertificateArn = var.ws_certificate_arn }
  statistic           = "Minimum"
  period              = 86400
  evaluation_periods  = 1
  comparison_operator = "LessThanOrEqualToThreshold"
  threshold           = tonumber(each.value)
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
