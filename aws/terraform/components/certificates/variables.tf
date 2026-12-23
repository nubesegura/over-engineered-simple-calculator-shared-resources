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

variable "web_domain_name" {
  type        = string
  description = "Public domain name of the web page; the hosts are <label>.<web_domain_name>."

  validation {
    condition     = can(regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$", var.web_domain_name))
    error_message = "web_domain_name must be a lowercase domain name."
  }
}

variable "ws_host_enabled" {
  type        = bool
  default     = false
  description = "Create the certificate and pointer of wss.<web domain> (true in dev, false in prod)."
}

variable "ai_host_enabled" {
  type        = bool
  default     = false
  description = "Create the certificate and pointer of ai.<web domain> (true in dev, false in prod)."
}

variable "pending_hosts" {
  type        = set(string)
  default     = []
  description = "Host keys whose certificate is not waited for yet: certificate and validation record, no pointer. A host with a pointer never goes back to this list."

  validation {
    condition = alltrue([for k in var.pending_hosts :
      k == "api" || (k == "ws" && var.ws_host_enabled) || (k == "ai" && var.ai_host_enabled)
    ])
    error_message = "pending_hosts takes only the keys of enabled hosts (api, ws, ai)."
  }
}
