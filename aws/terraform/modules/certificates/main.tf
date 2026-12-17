# ---------------------------------------------------------
# Certificates unit: public regional ACM certificates (api and, behind a switch, ws) with DNS validation.
# No Route 53 resource and no hosted zone here: the validation records are published as a DNS contract
# by the Certificates workflow and applied by the DNS repository. The validation resource has no record
# FQDNs, so it waits for the certificate to be ISSUED. Each SSM pointer takes its ARN from the validation
# resource only, so it exists only after issuance. There is no ai certificate (deviation D1).
# Deleting the unit deletes the certificates (owner decision, gap G16).
# ---------------------------------------------------------
data "aws_region" "current" {}

locals {
  # Team naming convention: <acronym>-<region>-<context>[-<descriptor>]-<env-type>
  name_mid = "${replace(data.aws_region.current.region, "-", "")}-${var.context}"

  api_domain_name = "api.${var.web_domain_name}"
  ws_domain_name  = "wss.${var.web_domain_name}"
  ws_count        = var.ws_host_enabled ? 1 : 0
}

# Regional certificates (API Gateway and load balancers), not the us-east-1 one of CloudFront.
resource "aws_acm_certificate" "api" {
  domain_name       = local.api_domain_name
  validation_method = "DNS" # Automatic renewal (ACM-01)
  key_algorithm     = "RSA_2048"

  # ACM certificates have no name attribute: the convention goes in the Name tag.
  tags = {
    Name = "acm-${local.name_mid}-api-${var.env_type}"
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_acm_certificate_validation" "api" {
  certificate_arn = aws_acm_certificate.api.arn

  # Shorter than the provider default (75 minutes): inside the job and the role session of the workflow.
  timeouts {
    create = "40m"
  }
}

# Contract with the backend repositories: they read the ARN from this parameter. A certificate ARN is an
# identifier, not a secret, so a plain String (standard tier) is enough. The value comes from the validation
# resource only, never from the certificate resource.
resource "aws_ssm_parameter" "api_certificate_arn" {
  name        = "/${var.context}/${var.env_type}/api-certificate-arn"
  description = "ARN of the regional ACM certificate for ${local.api_domain_name}"
  type        = "String"
  tier        = "Standard"
  value       = aws_acm_certificate_validation.api.certificate_arn

  tags = {
    Name = "ssmp-${local.name_mid}-api-certificate-arn-${var.env_type}"
  }
}

resource "aws_acm_certificate" "ws" {
  count = local.ws_count

  domain_name       = local.ws_domain_name
  validation_method = "DNS" # Automatic renewal (ACM-01)
  key_algorithm     = "RSA_2048"

  tags = {
    Name = "acm-${local.name_mid}-ws-${var.env_type}"
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_acm_certificate_validation" "ws" {
  count = local.ws_count

  certificate_arn = aws_acm_certificate.ws[0].arn

  timeouts {
    create = "40m"
  }
}

resource "aws_ssm_parameter" "ws_certificate_arn" {
  count = local.ws_count

  name        = "/${var.context}/${var.env_type}/ws-certificate-arn"
  description = "ARN of the regional ACM certificate for ${local.ws_domain_name}"
  type        = "String"
  tier        = "Standard"
  value       = aws_acm_certificate_validation.ws[0].certificate_arn

  tags = {
    Name = "ssmp-${local.name_mid}-ws-certificate-arn-${var.env_type}"
  }
}
