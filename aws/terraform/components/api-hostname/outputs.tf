output "alerts_topic_arn" {
  description = "SNS topic that receives the certificate expiry alarms."
  value       = module.alerts.topic_arn
}

output "alarm_names" {
  description = "Alarm names by <host key>-<days>d."
  value       = module.alarms.alarm_names
}
