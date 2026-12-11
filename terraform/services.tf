# The data services. Kafka Connect runs as its own service so that a connector
# restart never competes with the brokers for memory.

resource "aiven_kafka" "kafka" {
  project      = var.project
  cloud_name   = var.cloud
  plan         = var.plans.kafka
  service_name = "${var.prefix}-kafka"
  tag {
    key   = "purpose"
    value = var.tags.purpose
  }

  kafka_user_config {
    schema_registry = true
    kafka_rest      = true
    kafka {
      auto_create_topics_enable = false
    }
  }
}

resource "aiven_kafka_connect" "connect" {
  project      = var.project
  cloud_name   = var.cloud
  plan         = var.plans.kafka_connect
  service_name = "${var.prefix}-connect"
  tag {
    key   = "purpose"
    value = var.tags.purpose
  }
}

resource "aiven_service_integration" "kafka_to_connect" {
  project                  = var.project
  integration_type         = "kafka_connect"
  source_service_name      = aiven_kafka.kafka.service_name
  destination_service_name = aiven_kafka_connect.connect.service_name
}

resource "aiven_pg" "pg" {
  project      = var.project
  cloud_name   = var.cloud
  plan         = var.plans.pg
  service_name = "${var.prefix}-pg"
  tag {
    key   = "purpose"
    value = var.tags.purpose
  }
}

resource "aiven_opensearch" "os" {
  project      = var.project
  cloud_name   = var.cloud
  plan         = var.plans.opensearch
  service_name = "${var.prefix}-os"
  tag {
    key   = "purpose"
    value = var.tags.purpose
  }
}

resource "aiven_valkey" "cache" {
  project      = var.project
  cloud_name   = var.cloud
  plan         = var.plans.valkey
  service_name = "${var.prefix}-valkey"
  tag {
    key   = "purpose"
    value = var.tags.purpose
  }
}

resource "aiven_clickhouse" "ch" {
  project      = var.project
  cloud_name   = var.cloud
  plan         = var.plans.clickhouse
  service_name = "${var.prefix}-clickhouse"
  tag {
    key   = "purpose"
    value = var.tags.purpose
  }
}

resource "aiven_grafana" "grafana" {
  project      = var.project
  cloud_name   = var.cloud
  plan         = var.plans.grafana
  service_name = "${var.prefix}-grafana"
  tag {
    key   = "purpose"
    value = var.tags.purpose
  }
}
