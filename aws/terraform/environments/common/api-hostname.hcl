# API edge alerts: topic and certificate expiry alarms for api.<web domain> (and ws when enabled).
# The certificates come from the certificates unit, which must be applied first. No DNS records: they are
# published as a contract by the deploy workflow. Identical for every environment; per-environment values
# are read from env.hcl.
locals {
  env_vars = read_terragrunt_config(find_in_parent_folders("env.hcl"))
}

terraform {
  source = "${get_repo_root()}/aws/terraform/modules/api-hostname"
}

dependency "certificates" {
  config_path = "../certificates"

  # Offline only (spec 008): reading the outputs of the certificates unit runs `output`, which the root stops.
  # The cutover spec removes skip_outputs; the mocks are never valid for a plan or an apply.
  skip_outputs = true

  mock_outputs = {
    api_certificate_arn = "arn:aws:acm:us-east-2:000000000000:certificate/00000000-0000-0000-0000-000000000000"
    ws_certificate_arn  = "arn:aws:acm:us-east-2:000000000000:certificate/00000000-0000-0000-0000-000000000000"
  }
  mock_outputs_allowed_terraform_commands = ["fmt", "init", "validate", "render"]
}

inputs = {
  web_domain_name     = local.env_vars.locals.web_domain_name
  alert_email         = local.env_vars.locals.alert_email
  ws_host_enabled     = local.env_vars.locals.ws_host_enabled
  api_certificate_arn = dependency.certificates.outputs.api_certificate_arn
  ws_certificate_arn  = dependency.certificates.outputs.ws_certificate_arn
}
