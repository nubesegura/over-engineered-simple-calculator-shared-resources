# Fixture with the same shape as aws/terraform/environments/<env>/env.hcl, literal values only.
locals {
  env             = "dev"
  web_domain_name = "example.test"
  ws_host_enabled = true
  api_backends = {
    sls      = 100
    ecs      = 50
    eks      = 0
    instance = 0
  }
}
