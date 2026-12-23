# API edge alerts: topic and certificate expiry alarms of every issued certificate.
# The certificates come from the certificates unit, which must be applied first. No DNS records: they are
# published as a contract by the deploy workflow. Identical for every environment; per-environment values
# are read from env.hcl.
locals {
  env_vars = read_terragrunt_config(find_in_parent_folders("env.hcl"))
}

terraform {
  source = "${get_repo_root()}/aws/terraform//components/api-hostname"
}

dependency "certificates" {
  config_path = "../certificates"

  # Offline only (spec 008): reading the outputs of the certificates unit runs `output`, which the root stops.
  # The cutover spec removes skip_outputs; the mocks are never valid for a plan or an apply.
  skip_outputs = true

  mock_outputs = {
    certificates = {
      api = { domain_name = "api.example.com", certificate_arn = "arn:aws:acm:us-east-2:000000000000:certificate/00000000-0000-0000-0000-000000000000" }
    }
  }
  mock_outputs_allowed_terraform_commands = ["fmt", "init", "validate", "render"]
}

inputs = {
  alert_email  = local.env_vars.locals.alert_email
  certificates = dependency.certificates.outputs.certificates
}
