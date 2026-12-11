# Four classic topics. One partition each: a documentation corpus is a few
# thousand events, and a single partition keeps every page's chunks in order.

locals {
  topics = {
    "documents.raw"     = { retention_ms = "-1", cleanup = "compact" } # latest version of each page, kept forever
    "chunks.embedded"   = { retention_ms = "-1", cleanup = "compact" } # latest version of each chunk
    "inference.results" = { retention_ms = "2592000000", cleanup = "delete" } # 30 days
    "eval.scores"       = { retention_ms = "2592000000", cleanup = "delete" }
  }
}

resource "aiven_kafka_topic" "topic" {
  for_each     = local.topics
  project      = var.project
  service_name = aiven_kafka.kafka.service_name
  topic_name   = each.key
  partitions   = 1
  replication  = 2

  config {
    retention_ms   = each.value.retention_ms
    cleanup_policy = each.value.cleanup
  }
}
