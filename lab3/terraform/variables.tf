variable "subscription_id" {
  description = "Azure subscription id (terraform.tfvars, not committed)."
  type        = string
}

variable "location" {
  description = "One of the regions allowed by the Azure for Students policy."
  type        = string
  default     = "polandcentral"
}

variable "project" {
  type    = string
  default = "iot"
}

variable "queue_name" {
  type    = string
  default = "telemetry"
}

variable "function_max_instances" {
  description = "Upper bound of Flex Consumption instances: caps cost and database connections."
  type        = number
  default     = 5
}

variable "db_pool_max" {
  description = "Max PostgreSQL connections in the pool of ONE function instance."
  type        = number
  default     = 3
}

variable "github_identity_name" {
  description = "Managed identity for GitHub Actions, created by terraform/bootstrap."
  type        = string
  default     = "id-blog-github"
}

variable "github_identity_resource_group" {
  type    = string
  default = "rg-blog-bootstrap"
}

variable "tags" {
  type = map(string)
  default = {
    project = "cloud-labs"
    lab     = "lab3"
  }
}
