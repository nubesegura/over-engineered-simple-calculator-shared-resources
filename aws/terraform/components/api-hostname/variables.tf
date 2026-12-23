variable "context" {
  type        = string
  description = "Functional context shared by every resource of the project (naming segment)."
}

variable "region_code" {
  type        = string
  description = "Region code without dashes (naming segment)."
}

variable "env_type" {
  type        = string
  description = "Environment tier, always the last segment of every name."
}

variable "certificates" {
  type = map(object({
    domain_name     = string
    certificate_arn = string
  }))
  description = "Issued certificates by host key, from the certificates unit; each one gets the 30 and 7 day alarms."

  validation {
    condition     = contains(keys(var.certificates), "api") && alltrue([for k in keys(var.certificates) : contains(["api", "ws", "ai"], k)])
    error_message = "certificates takes the host keys api, ws and ai, and api is required."
  }

  validation {
    condition     = alltrue([for c in var.certificates : can(regex("^arn:aws:acm:", c.certificate_arn))])
    error_message = "Each certificate_arn must be the ARN of an issued ACM certificate."
  }
}

variable "alert_email" {
  type        = string
  sensitive   = true
  description = "Address that receives the certificate expiry alerts (GitHub environment secret SUPPORT_EMAIL)."
}
