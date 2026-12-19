variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "models" {
  description = "Approved Bedrock models (EU inference profile IDs). Keep in sync with config.py."
  type        = map(string)
  default = {
    sonnet = "eu.anthropic.claude-sonnet-4-6"
    haiku  = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"
    nova   = "eu.amazon.nova-2-lite-v1:0"
  }
}

variable "github_owner" {
  type    = string
  default = "SufTekk"
}

variable "github_owner_id" {
  description = "Numeric GitHub user ID, used by the immutable-ID OIDC subject format"
  type        = string
  default     = "341016071"
}

variable "github_repo" {
  type    = string
  default = "infra-agent"
}
