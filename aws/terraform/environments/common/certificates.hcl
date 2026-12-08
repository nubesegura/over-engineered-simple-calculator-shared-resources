# Certificates unit: regional ACM certificates (api and, behind a switch, ws) and their SSM pointers.
# No DNS records: the validation records are published as a contract by the Certificates workflow and
# applied by the DNS repository. Identical for every environment; per-environment values come from env.hcl.
# No dependency on the other units of the repository.
locals {
  env_vars = read_terragrunt_config(find_in_parent_folders("env.hcl"))
}

terraform {
  source = "${get_repo_root()}/aws/terraform/modules/certificates"
}

inputs = {
  web_domain_name = local.env_vars.locals.web_domain_name
  ws_host_enabled = local.env_vars.locals.ws_host_enabled
}
