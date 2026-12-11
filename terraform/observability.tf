# ClickHouse reads the two trace topics through its Kafka integration.
# For each topic the integration creates a Kafka-engine table and a materialised
# view that copies the rows into a MergeTree table, so there is no consumer to write.

locals {
  inference_columns = [
    ["request_id", "String"], ["created_at", "DateTime64(3)"], ["question", "String"],
    ["lang", "LowCardinality(String)"], ["answer", "String"], ["mode", "LowCardinality(String)"],
    ["quota", "UInt8"], ["cache", "LowCardinality(String)"], ["refused", "UInt8"],
    ["conflict", "UInt8"], ["authority_used", "LowCardinality(String)"], ["retrieved", "String"],
    ["latency_encode_ms", "Float32"], ["latency_retrieve_ms", "Float32"],
    ["latency_first_token_ms", "Float32"], ["latency_total_ms", "Float32"],
    ["tokens_prompt", "UInt32"], ["tokens_completion", "UInt32"],
    ["encoder", "LowCardinality(String)"], ["decoder", "LowCardinality(String)"],
  ]
  eval_columns = [
    ["request_id", "String"], ["created_at", "DateTime64(3)"], ["question_id", "String"],
    ["mode", "LowCardinality(String)"], ["quota", "UInt8"], ["citation_valid", "UInt8"],
    ["authority_ok", "UInt8"], ["keyword_ok", "UInt8"], ["refusal_ok", "UInt8"], ["grounded", "Int8"],
  ]
}

resource "aiven_service_integration" "kafka_to_clickhouse" {
  project                  = var.project
  integration_type         = "clickhouse_kafka"
  source_service_name      = aiven_kafka.kafka.service_name
  destination_service_name = aiven_clickhouse.ch.service_name

  clickhouse_kafka_user_config {
    tables {
      name              = "inference_results_queue"
      group_name        = "clickhouse-inference-results"
      data_format       = "JSONEachRow"
      auto_offset_reset = "earliest"
      dynamic "columns" {
        for_each = local.inference_columns
        content {
          name = columns.value[0]
          type = columns.value[1]
        }
      }
      topics {
        name = aiven_kafka_topic.topic["inference.results"].topic_name
      }
      materialized_view {
        view_name = "inference_results_mv"
        order_by  = ["created_at", "request_id"]
      }
    }

    tables {
      name              = "eval_scores_queue"
      group_name        = "clickhouse-eval-scores"
      data_format       = "JSONEachRow"
      auto_offset_reset = "earliest"
      dynamic "columns" {
        for_each = local.eval_columns
        content {
          name = columns.value[0]
          type = columns.value[1]
        }
      }
      topics {
        name = aiven_kafka_topic.topic["eval.scores"].topic_name
      }
      materialized_view {
        view_name = "eval_scores_mv"
        order_by  = ["created_at", "request_id"]
      }
    }
  }
}
