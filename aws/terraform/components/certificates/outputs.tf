output "certificates" {
  description = "Issued certificates by host key (pending hosts are left out): input of the api-hostname unit."
  value = { for k in keys(local.issued_hosts) : k => {
    domain_name     = module.certificate[k].domain_name
    certificate_arn = module.certificate[k].certificate_arn
  } }
}

output "validation_records" {
  description = "Validation record of every enabled host, pending ones included, for the DNS contract. Not a secret."
  value       = { for k, certificate in module.certificate : k => certificate.validation_record }
}
