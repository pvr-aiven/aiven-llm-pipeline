variable "project" {
  description = "Existing Aiven project that will hold the services."
  type        = string
}

variable "cloud" {
  description = "Cloud region for every service."
  type        = string
  default     = "aws-eu-west-1"
}

variable "prefix" {
  description = "Prefix for service names."
  type        = string
  default     = "rag"
}

variable "plans" {
  description = "Service plans. Small on purpose: the corpus is about 19,000 chunks."
  type        = map(string)
  default = {
    kafka         = "startup-4"
    kafka_connect = "startup-4"
    pg            = "startup-4"
    opensearch    = "startup-4"
    valkey        = "startup-1"
    clickhouse    = "startup-16"
    grafana       = "startup-1"
  }
}

variable "tags" {
  description = "Tags set on every service."
  type        = map(string)
  default     = { purpose = "rag-on-aiven-blog" }
}
