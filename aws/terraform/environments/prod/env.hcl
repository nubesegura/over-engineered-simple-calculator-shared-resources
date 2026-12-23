# PROD environment configuration. Every difference between environments lives in
# env.hcl; the units and common are identical for dev and prod. Each environment is
# deployed to its own AWS account: the GitHub environment of the branch decides which
# role (and therefore which account) the deployment assumes.
locals {
  env        = "prod"
  aws_region = "us-east-2" # default; <env>/us-east-2/region.hcl takes precedence in root.hcl

  # Local (untracked) secrets.yml next to this file, used only when running Terragrunt
  # by hand; the deploy workflow passes the values as environment variables.
  local_secrets = try(yamldecode(file("${dirname(find_in_parent_folders("env.hcl"))}/secrets.yml")), {})

  # --- Web domain ---
  # The API host name is api.<web_domain_name>; its DNS records are applied by the DNS repository.
  web_domain_name = "over-engineered-simple-calculator.nube-segura.com"

  # --- Alerts ---
  # Certificate expiry alarms. GitHub environment secret SUPPORT_EMAIL.
  alert_email = get_env("SUPPORT_EMAIL", try(local.local_secrets.SUPPORT_EMAIL, "alerts-prod@example.com"))

  # --- WebSocket and AI hosts ---
  # Certificate and SSM pointer (certificates unit) of wss.<web_domain_name> and ai.<web_domain_name>; their alarms
  # follow from the issued certificates. Explicit switches, not derived from the environment name.
  ws_host_enabled = false
  ai_host_enabled = false

  # --- API backends ---
  # Routing weights (0-255) of the backends behind api.<web_domain_name>, from the GitHub
  # environment variables API_WEIGHT_<NAME>. Not read by the units: the deploy workflow turns them into
  # the DNS contract (an unset or non-numeric variable counts as 0).
  api_backends = {
    sls      = try(tonumber(get_env("API_WEIGHT_SLS", try(local.local_secrets.API_WEIGHT_SLS, "0"))), 0)
    ecs      = try(tonumber(get_env("API_WEIGHT_ECS", try(local.local_secrets.API_WEIGHT_ECS, "0"))), 0)
    eks      = try(tonumber(get_env("API_WEIGHT_EKS", try(local.local_secrets.API_WEIGHT_EKS, "0"))), 0)
    instance = try(tonumber(get_env("API_WEIGHT_INSTANCE", try(local.local_secrets.API_WEIGHT_INSTANCE, "0"))), 0)
  }
}
