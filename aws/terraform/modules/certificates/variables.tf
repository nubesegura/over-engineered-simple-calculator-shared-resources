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

  validation {
    condition     = can(regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$", var.web_domain_name))
    error_message = "web_domain_name must be a lowercase domain name."
  }
}

variable "ws_host_enabled" {
  type        = bool
  default     = false
  description = "Create the wss.<web domain> certificate and its SSM pointer. Explicit per-environment switch (true in dev, false in prod), set in env.hcl."
}
