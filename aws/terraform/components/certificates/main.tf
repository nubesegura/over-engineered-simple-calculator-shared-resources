# Public regional certificates of the shared hosts (central block) and their SSM pointers. No DNS record and no
# hosted zone here: the validation records are published as a contract and applied by the DNS repository.
# Deleting the unit deletes the certificates (owner decision, gap G16).
locals {
  # Host key (names, pointers, alarms) to public DNS label.
  hosts = merge(
    { api = "api" },
    var.ws_host_enabled ? { ws = "wss" } : {},
    var.ai_host_enabled ? { ai = "ai" } : {},
  )
  issued_hosts = { for k, label in local.hosts : k => label if !contains(var.pending_hosts, k) }
}

module "certificate" {
  source   = "git::https://github.com/nubesegura/nubesegura-terraform-modules.git//blocks/aws/acm-certificate?ref=v1.0.0"
  for_each = local.hosts

  context           = var.context
  region_code       = var.region_code
  env_type          = var.env_type
  descriptor        = each.key
  domain_name       = "${each.value}.${var.web_domain_name}"
  wait_for_issuance = !contains(var.pending_hosts, each.key)
}

# Contract with the backend repositories. The value is the ARN of the issued certificate, never of a pending one.
resource "aws_ssm_parameter" "certificate_arn" {
  for_each = local.issued_hosts

  name        = "/${var.context}/${var.env_type}/${each.key}-certificate-arn"
  description = "ARN of the regional ACM certificate for ${each.value}.${var.web_domain_name}"
  type        = "String"
  tier        = "Standard"
  value       = module.certificate[each.key].certificate_arn

  tags = {
    Name = "ssmp-${var.region_code}-${var.context}-${each.key}-certificate-arn-${var.env_type}"
  }
}
