output "api_domain_name" {
  value       = local.api_domain_name
  description = "Shared API hostname"
}

output "ws_domain_name" {
  value       = var.ws_host_enabled ? local.ws_domain_name : null
  description = "WebSocket hostname (null when ws_host_enabled is false)"
}

output "alerts_topic_arn" {
  value       = aws_sns_topic.alerts.arn
  description = "SNS topic that receives the certificate expiry alarms"
}
