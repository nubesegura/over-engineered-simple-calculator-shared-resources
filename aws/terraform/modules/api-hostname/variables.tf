variable "context" {
  type        = string
  description = "Functional context shared by every resource of the project (naming convention segment)"

  validation {
    condition     = can(regex("^[a-z0-9]+$", var.context))
    error_message = "context must contain only lowercase letters and digits."
  }
}

variable "env_type" {
  type        = string
  description = "Environment tier; always the last segment of every resource name"

  validation {
    condition     = contains(["dev", "qa", "prod"], var.env_type)
    error_message = "env_type must be dev, qa or prod."
  }
}

variable "web_domain_name" {
  type        = string
  description = "Public domain name of the web page; the API hostname is api.<web_domain_name>"
}

variable "alert_email" {
  type        = string
  description = "Email that receives the certificate expiry alerts (GitHub environment secret SUPPORT_EMAIL)"

  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}

variable "certificate_expiry_alert_days" {
  type        = list(number)
  default     = [30, 7]
  description = "Days before expiry at which an alarm fires (ACM-03: exactly 30 and 7). Alarms of any other threshold are not part of the standard."
}

variable "ws_host_enabled" {
  type        = bool
  default     = false
  description = "Create the wss.<web domain> expiry alarms. Explicit per-environment switch (true in dev, false in prod), set in env.hcl; must match the switch of the certificates unit."
}

variable "api_certificate_arn" {
  type        = string
  description = "ARN of the issued API certificate (output of the certificates unit); the api expiry alarms watch it"

  validation {
    condition     = can(regex("^arn:aws:acm:", var.api_certificate_arn))
    error_message = "api_certificate_arn must be an ACM certificate ARN."
  }
}

variable "ws_certificate_arn" {
  type        = string
  default     = null
  description = "ARN of the issued WebSocket certificate (output of the certificates unit); required when ws_host_enabled is true"

  validation {
    condition     = var.ws_host_enabled ? var.ws_certificate_arn != null : true
    error_message = "ws_certificate_arn is required when ws_host_enabled is true."
  }
}
