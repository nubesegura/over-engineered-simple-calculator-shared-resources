# ---------------------------------------------------------
# API edge alerts (api.<web domain>): topic and certificate expiry alarms. The certificates live in the
# certificates unit and arrive here as inputs; DNS records are published as a contract by the workflows and
# applied by the DNS repository, so this module holds no certificate, no Route 53 resource and no registry read.
# ---------------------------------------------------------
data "aws_region" "current" {}

locals {
  # Team naming convention: <acronym>-<region>-<context>[-<descriptor>]-<env-type>
  name_mid = "${replace(data.aws_region.current.region, "-", "")}-${var.context}"

  api_domain_name = "api.${var.web_domain_name}"
  ws_domain_name  = "wss.${var.web_domain_name}"
}
