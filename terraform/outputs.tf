# Names only. Connection strings and passwords stay in the state and are passed
# to the applications by Aiven Runtime integrations, never copied by hand.

output "project" {
  value = var.project
}

output "cloud" {
  value = var.cloud
}

output "services" {
  value = {
    kafka      = aiven_kafka.kafka.service_name
    connect    = aiven_kafka_connect.connect.service_name
    pg         = aiven_pg.pg.service_name
    opensearch = aiven_opensearch.os.service_name
    valkey     = aiven_valkey.cache.service_name
    clickhouse = aiven_clickhouse.ch.service_name
    grafana    = aiven_grafana.grafana.service_name
  }
}

output "grafana_url" {
  value = "https://${aiven_grafana.grafana.service_host}:${aiven_grafana.grafana.service_port}"
}
