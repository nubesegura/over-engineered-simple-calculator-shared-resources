output "api_certificate_arn" {
  value       = aws_acm_certificate_validation.api.certificate_arn
  description = "ARN of the issued regional certificate for the API hostname (for the main unit and the job; never published to SSM by the job)"
}

output "ws_certificate_arn" {
  value       = one(aws_acm_certificate_validation.ws[*].certificate_arn)
  description = "ARN of the issued regional certificate for the WebSocket hostname (null when ws_host_enabled is false)"
}

output "validation_options" {
  value = merge(
    {
      for option in aws_acm_certificate.api.domain_validation_options :
      option.domain_name => {
        name  = option.resource_record_name
        type  = option.resource_record_type
        value = option.resource_record_value
      }
    },
    {
      for option in(var.ws_host_enabled ? aws_acm_certificate.ws[0].domain_validation_options : toset([])) :
      option.domain_name => {
        name  = option.resource_record_name
        type  = option.resource_record_type
        value = option.resource_record_value
      }
    }
  )
  description = "Validation CNAME of each hostname (hostname to name, type, value), read by the Certificates job to build the DNS contract. Not a secret; never published to SSM."
}

output "api_domain_name" {
  value       = local.api_domain_name
  description = "Shared API hostname"
}

output "ws_domain_name" {
  value       = var.ws_host_enabled ? local.ws_domain_name : null
  description = "WebSocket hostname (null when ws_host_enabled is false)"
}
