# Indexing with no code of ours: two managed sink connectors read chunks.embedded.
# Credentials come straight from the service resources, so no password is ever typed.

locals {
  json_converter = {
    "key.converter"                  = "org.apache.kafka.connect.json.JsonConverter"
    "key.converter.schemas.enable"   = "true"
    "value.converter"                = "org.apache.kafka.connect.json.JsonConverter"
    "value.converter.schemas.enable" = "true"
  }
}

resource "aiven_kafka_connector" "chunks_to_pg" {
  project        = var.project
  service_name   = aiven_kafka_connect.connect.service_name
  connector_name = "chunks-to-postgresql"

  config = merge(local.json_converter, {
    "name"                = "chunks-to-postgresql"
    "connector.class"     = "io.aiven.connect.jdbc.JdbcSinkConnector"
    "topics"              = aiven_kafka_topic.topic["chunks.embedded"].topic_name
    "connection.url"      = "jdbc:postgresql://${aiven_pg.pg.service_host}:${aiven_pg.pg.service_port}/defaultdb?sslmode=require"
    "connection.user"     = aiven_pg.pg.service_username
    "connection.password" = aiven_pg.pg.service_password
    "table.name.format"   = "chunks"
    "insert.mode"         = "upsert"
    "pk.mode"             = "record_value"
    "pk.fields"           = "chunk_id"
    "auto.create"         = "false"
    "auto.evolve"         = "false"
    "tasks.max"           = "1"
  })

  depends_on = [aiven_service_integration.kafka_to_connect, terraform_data.pg_schema]
}

resource "aiven_kafka_connector" "chunks_to_os" {
  project        = var.project
  service_name   = aiven_kafka_connect.connect.service_name
  connector_name = "chunks-to-opensearch"

  config = merge(local.json_converter, {
    "name"                = "chunks-to-opensearch"
    "connector.class"     = "io.aiven.kafka.connect.opensearch.OpensearchSinkConnector"
    "topics"              = aiven_kafka_topic.topic["chunks.embedded"].topic_name
    "connection.url"      = "https://${aiven_opensearch.os.service_host}:${aiven_opensearch.os.service_port}"
    "connection.username" = aiven_opensearch.os.service_username
    "connection.password" = aiven_opensearch.os.service_password
    "key.ignore"          = "false"
    "schema.ignore"       = "true"
    "batch.size"          = "500"
    "tasks.max"           = "1"
  })

  depends_on = [aiven_service_integration.kafka_to_connect, terraform_data.os_schema]
}
