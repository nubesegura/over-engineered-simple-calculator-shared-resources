# Offline: the AWS provider is mocked, nothing is created. Values of the certificates parameter files.
mock_provider "aws" {
  mock_resource "aws_acm_certificate" {
    defaults = {
      arn = "arn:aws:acm:us-east-2:000000000000:certificate/api"
      domain_validation_options = [{
        domain_name           = "api.example.com"
        resource_record_name  = "_a.example.com."
        resource_record_type  = "CNAME"
        resource_record_value = "_b.acm-validations.aws."
      }]
    }
  }
}

override_resource {
  target = module.certificate["ws"].aws_acm_certificate.this
  values = {
    arn = "arn:aws:acm:us-east-2:000000000000:certificate/ws"
    domain_validation_options = [{
      domain_name           = "wss.example.com"
      resource_record_name  = "_c.example.com."
      resource_record_type  = "CNAME"
      resource_record_value = "_d.acm-validations.aws."
    }]
  }
}

variables {
  context         = "oecalc"
  region_code     = "useast2"
  env_type        = "dev"
  web_domain_name = "over-engineered-simple-calculator.dev.nube-segura.com"
  ws_host_enabled = true
  ai_host_enabled = true
}

run "dev_has_three_hosts" {
  command = apply

  assert {
    condition = { for k, c in output.certificates : k => c.domain_name } == {
      api = "api.over-engineered-simple-calculator.dev.nube-segura.com"
      ws  = "wss.over-engineered-simple-calculator.dev.nube-segura.com"
      ai  = "ai.over-engineered-simple-calculator.dev.nube-segura.com"
    }
    error_message = "Three hosts, ws published as wss."
  }

  assert {
    condition = alltrue([for k, m in module.certificate :
      m.effective_settings.validation_method == "DNS" && m.effective_settings.key_algorithm == "RSA_2048" &&
      m.effective_settings.wait_for_issuance && m.effective_settings.name_tag == "acm-useast2-oecalc-${k}-dev"
    ])
    error_message = "DNS validation, RSA 2048, wait and Name tag of the template."
  }

  assert {
    condition = { for k, p in aws_ssm_parameter.certificate_arn : k => [p.name, p.type, p.tier, p.tags.Name, p.description] } == {
      for k, label in { api = "api", ws = "wss", ai = "ai" } : k => [
        "/oecalc/dev/${k}-certificate-arn", "String", "Standard", "ssmp-useast2-oecalc-${k}-certificate-arn-dev",
        "ARN of the regional ACM certificate for ${label}.over-engineered-simple-calculator.dev.nube-segura.com",
      ]
    }
    error_message = "Pointer names, tags and descriptions of the template."
  }

  # Each pointer holds the issued ARN of its own host.
  assert {
    condition = alltrue([for k, p in aws_ssm_parameter.certificate_arn :
      nonsensitive(p.value) == module.certificate[k].certificate_arn && output.certificates[k].certificate_arn == module.certificate[k].certificate_arn
    ]) && nonsensitive(aws_ssm_parameter.certificate_arn["ws"].value) == "arn:aws:acm:us-east-2:000000000000:certificate/ws"
    error_message = "A pointer takes the issued ARN of its own certificate."
  }

  assert {
    condition     = sort(keys(output.validation_records)) == tolist(["ai", "api", "ws"]) && output.validation_records.ws.name == "_c.example.com."
    error_message = "One validation record per host."
  }
}

run "a_pending_host_has_no_pointer" {
  command = apply

  variables {
    pending_hosts = ["ai"]
  }

  assert {
    condition     = sort(keys(aws_ssm_parameter.certificate_arn)) == tolist(["api", "ws"]) && sort(keys(output.certificates)) == tolist(["api", "ws"])
    error_message = "No pointer for the pending host; the others stay."
  }

  assert {
    condition     = sort(keys(output.validation_records)) == tolist(["ai", "api", "ws"]) && module.certificate["ai"].certificate_arn == null
    error_message = "The pending host has a certificate and a record, and is not waited for."
  }
}

run "prod_has_only_api" {
  command = apply

  variables {
    env_type        = "prod"
    web_domain_name = "over-engineered-simple-calculator.nube-segura.com"
    ws_host_enabled = false
    ai_host_enabled = false
  }

  assert {
    condition     = join(",", keys(module.certificate)) == "api" && join(",", keys(aws_ssm_parameter.certificate_arn)) == "api" && join(",", keys(output.validation_records)) == "api"
    error_message = "A disabled host creates nothing."
  }

  assert {
    condition     = aws_ssm_parameter.certificate_arn["api"].name == "/oecalc/prod/api-certificate-arn" && output.certificates.api.domain_name == "api.over-engineered-simple-calculator.nube-segura.com"
    error_message = "Prod names."
  }
}

run "a_disabled_host_cannot_be_pending" {
  command = plan

  variables {
    ai_host_enabled = false
    pending_hosts   = ["ai"]
  }

  expect_failures = [var.pending_hosts]
}
