# A documentation assistant on Aiven

Repository: https://github.com/pvr-aiven/aiven-llm-pipeline

Companion code for the blog series:

- [Part 0: AI inference, explained through one question](https://aiven.io/blog/ai-inference-explained)
- [Part 1: architecture and data contracts](https://aiven.io/blog/documentation-assistant-architecture-data-contracts)
- [Part 2: the build, with numbers](https://aiven.io/blog/documentation-assistant-build-with-numbers)

One container image, four programs, selected with the `ROLE` environment variable.

| ROLE | What it does | Reads | Writes |
|---|---|---|---|
| `fetcher` | clones the doc repositories, one event per page | GitHub | `documents.raw` |
| `worker` | chunks and embeds with `bge-small-en-v1.5` | `documents.raw` | `chunks.embedded` |
| `api` | answers questions: `POST /ask` | PostgreSQL, OpenSearch, Valkey, AI Gateway | `inference.results` |
| `eval` | scores answers against `eval/questions.jsonl` | `inference.results` | `eval.scores` |

## Deployment

Three stages, in this order. Each one depends on the one before.

**Stage 0, before anything else (manual, once).**

1. Push this repository to GitHub. Aiven Runtime builds the image from there.
2. In the Aiven Console, connect that GitHub account to your organization (Runtime > Deploy application > connect GitHub).
3. In the Aiven Console, create an AI Gateway API key (AI gateway > API keys) and keep it for stage 2.
4. Install `terraform`, `psql`, `curl`, `jq` and the `avn` CLI, and export `AIVEN_TOKEN`.

**Stage 1, the data platform (Terraform).**

```
cd terraform
cp terraform.tfvars.example terraform.tfvars    # set your project name
terraform init
terraform apply
```

This creates Kafka, Kafka Connect, PostgreSQL, OpenSearch, Valkey, ClickHouse and Grafana,
the four topics, the PostgreSQL table and the OpenSearch index, the two sink connectors,
and the ClickHouse integration with its tables. The order inside the apply is enforced:
stores and their schemas first, connectors second.

**Stage 2, the four programs (Aiven Runtime).**

Aiven Runtime is not in the Terraform provider yet, so this stage uses the `avn` CLI.

```
export AI_GATEWAY_API_KEY=...     # typed in your shell, never stored in a file
./scripts/deploy-apps.sh
```

The fetcher runs once at start and fills `documents.raw`. The worker follows, then the
connectors index into both stores. To fetch again, redeploy the fetcher.

**Try it in a browser.** Open the public address of the `api` application. The page at `/` lets you ask
a question, pick the retrieval mode, the quota and the decoder, and shows the answer, the passages
and the timings. The API allows 120 questions per minute per client (`RATE_LIMIT_PER_MIN`), counted in Valkey.

**Stage 3, measure.**

```
python bench/run.py https://<api-host>
```

**Stage 4, the dashboard.**

1. In Grafana, add a data source of type *ClickHouse* (the official `grafana-clickhouse-datasource` plugin):
   server address and port of the ClickHouse service, secure connection on, and the service user
   (see the ClickHouse service's connection information).
2. Dashboards > New > Import, upload `grafana/dashboard.json`, and select that data source.

The dashboard reads the two views created by the ClickHouse integration, `default.inference_results_mv`
and `default.eval_scores_mv`: total time per answer, time per step, latency and tokens per configuration,
scores per configuration, refusals and cache hits.

**Tear down.** The four Runtime applications are not in Terraform, so delete them first, then destroy the platform:

```
./scripts/destroy-apps.sh                # asks for confirmation, needs AIVEN_TOKEN
cd terraform && terraform destroy
```

`avn service terminate <name> --project <project> --force` does the same for one application.
Run `terraform destroy` from the `terraform/` folder: anywhere else it finds no state and reports
that no objects need to be destroyed.

## Local dry run

```
DRY_RUN=raw.jsonl python -m app.fetcher     # writes the page events to a file, no Kafka needed
```

## Licences of the indexed documentation

Aiven docs, Apache Kafka docs and OpenSearch docs: Apache-2.0. PostgreSQL docs: PostgreSQL License.
Every chunk carries its licence and its source URL.
