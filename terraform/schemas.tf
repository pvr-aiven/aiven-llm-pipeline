# The stores need their schemas before the connectors start: the PostgreSQL table
# with its generated vector column, and the OpenSearch index with its knn_vector mapping.
# Terraform has no native resource for either, so two local commands do it.
# Both need to run on the machine that runs Terraform: psql and curl.

resource "terraform_data" "pg_schema" {
  triggers_replace = [filesha256("${path.module}/../sql/postgres.sql")]

  provisioner "local-exec" {
    command = "psql \"$PG_URI\" -v ON_ERROR_STOP=1 -q -f \"${path.module}/../sql/postgres.sql\""
    environment = {
      PG_URI = aiven_pg.pg.service_uri
    }
  }
}

resource "terraform_data" "os_schema" {
  triggers_replace = [
    filesha256("${path.module}/../opensearch/index.json"),
    filesha256("${path.module}/../opensearch/ingest-pipeline.json"),
    filesha256("${path.module}/../opensearch/search-pipeline.json"),
  ]

  provisioner "local-exec" {
    command = "\"${path.module}/../scripts/opensearch-setup.sh\""
    environment = {
      OS_URI = aiven_opensearch.os.service_uri
    }
  }
}
