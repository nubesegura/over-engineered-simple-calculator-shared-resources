# Spec 008: CloudFormation deploys this repository; this Terraform tree is prepared offline only. Every
# command not listed below (plan included) stops here until a cutover spec removes the guard. `init` is
# listed: run it with -backend=false, because a plain init reaches the backend and -migrate-state can write.
# The state bucket belongs to the account baseline and is never created, tagged or changed here (run units
# with --backend-require-bootstrap, never --backend-bootstrap). Its name comes from TG_STATE_BUCKET, which
# the caller reads from SSM /addons/org/tfstate/bucket-name. No hooks and no run_cmd.
locals {
  offline_commands = ["fmt", "init", "validate", "render"]
  checked_command = (
    contains(local.offline_commands, get_terraform_command()) ? get_terraform_command() :
    tonumber("blocked by spec 008 (specs/008-terraform-central-blocks): only offline commands are allowed")
  )

  # Read environment variables
  env_vars = read_terragrunt_config(find_in_parent_folders("env.hcl"))
  env      = local.env_vars.locals.env

  # Read regional variables if present, fallback to env.hcl
  region_vars = read_terragrunt_config(find_in_parent_folders("region.hcl", find_in_parent_folders("env.hcl")))
  region      = try(local.region_vars.locals.aws_region, local.env_vars.locals.aws_region)

  # Naming convention: <acronym>-<region>-<context>[-<descriptor>]-<env-type>.
  # `context` is the same in every environment and in every version of the project
  # (sls, ecs, eks, instance), so it lives here and not in env.hcl.
  context     = "oecalc"
  region_code = replace(local.region, "-", "")

  state_bucket = get_env("TG_STATE_BUCKET", "")
  checked_state_bucket = (
    local.state_bucket != "" ? local.state_bucket :
    tonumber("owner action: account baseline (the state bucket name TG_STATE_BUCKET is empty)")
  )

  # Mandatory business tags (team standard). The CI checks that repo-name matches the
  # GitHub repository name.
  mandatory_tags = {
    "team-owner"   = "nube-segura"
    "project-name" = "over-engineered-calculator"
    "app-name"     = "calc-shared"
    "repo-name"    = "over-engineered-simple-calculator-shared-resources"
    "env-type"     = local.env
  }
}

generate "provider" {
  path      = "provider.tf"
  if_exists = "overwrite_terragrunt"
  contents  = <<EOF
provider "aws" {
  region = "${local.region}"

  default_tags {
    tags = {
      "team-owner"   = "${local.mandatory_tags["team-owner"]}"
      "project-name" = "${local.mandatory_tags["project-name"]}"
      "app-name"     = "${local.mandatory_tags["app-name"]}"
      "repo-name"    = "${local.mandatory_tags["repo-name"]}"
      "env-type"     = "${local.mandatory_tags["env-type"]}"
    }
  }
}

EOF
}

remote_state {
  backend = "s3"
  generate = {
    path      = "backend.tf"
    if_exists = "overwrite_terragrunt"
  }
  config = {
    bucket = local.checked_state_bucket
    # Forward slashes on every OS: on Windows path_relative_to_include() returns backslashes, which would point a local run
    # at a different state key than the CI.
    key    = "over-engineered-simple-calculator-shared-resources/${replace(path_relative_to_include(), "\\", "/")}/terraform.tfstate"
    region = local.region
    # No `encrypt` here on purpose: with it and no key, Terraform asks for SSE-S3 and overrides the bucket default
    # (SSE-KMS). Without it no encryption header is sent and the default of the baseline bucket applies.
    use_lockfile          = true # Native S3 locking
    disable_bucket_update = true
  }
}

# Naming inputs shared by every unit (merged with the unit and common inputs).
inputs = {
  context     = local.context
  region_code = local.region_code
  env_type    = local.env
}
