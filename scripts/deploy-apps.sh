#!/usr/bin/env bash
# Deploy the four programs on Aiven Runtime.
#
# Aiven Runtime has no Terraform resource yet (provider 4.68), but it is in the API
# and the CLI as service type "application". This script is the second half of the
# deployment: run it after `terraform apply`.
#
# Needs: the avn CLI logged in, terraform (to read outputs), and the code pushed to GitHub.
#   ./scripts/deploy-apps.sh
# Defaults: REPO_URL=https://github.com/pvr-aiven/aiven-llm-pipeline, BRANCH=main, BUILD_PATH=.
# Override them in the environment if you deploy from a fork.
# ROLES limits the run to some programs, e.g. ROLES="fetcher worker" for the indexing path only.
# Optional: AI_GATEWAY_API_KEY in the environment (never written to disk by this script),
#           VCS_INTEGRATION_ID and REMOTE_REPOSITORY_ID for a private repository.
set -euo pipefail
REPO_URL="${REPO_URL:-https://github.com/pvr-aiven/aiven-llm-pipeline}"
BRANCH="${BRANCH:-main}"
BUILD_PATH="${BUILD_PATH:-.}"

tf() { terraform -chdir="$(dirname "$0")/../terraform" output -json "$1"; }
PROJECT=$(tf project | jq -r .)
CLOUD=$(tf cloud | jq -r .)
svc() { tf services | jq -r ".$1"; }
PREFIX=$(svc kafka | sed 's/-kafka$//')

# role : plan : services the program needs
APPS=(
  "fetcher:startup-50-1024:kafka"
  "worker:${WORKER_PLAN:-startup-200-4096}:kafka"
  "api:${API_PLAN:-startup-100-2048}:kafka pg opensearch valkey"
  "eval:startup-50-1024:kafka pg"
)

integration_config() {
  case "$1" in
    pg)         echo '{"service_type":"pg","exposed_values":{"connection_string":{"environment_variable_key":"DATABASE_URL"}}}' ;;
    opensearch) echo '{"service_type":"opensearch","exposed_values":{"connection_string":{"environment_variable_key":"OPENSEARCH_URI"}}}' ;;
    valkey)     echo '{"service_type":"valkey","exposed_values":{"connection_string":{"environment_variable_key":"VALKEY_URL"}}}' ;;
    kafka)      echo '{"service_type":"kafka","exposed_values":{
                  "bootstrap_servers":{"environment_variable_key":"KAFKA_BOOTSTRAP_SERVERS"},
                  "security_protocol":{"environment_variable_key":"KAFKA_SECURITY_PROTOCOL"},
                  "access_key":{"environment_variable_key":"KAFKA_ACCESS_KEY"},
                  "access_cert":{"environment_variable_key":"KAFKA_ACCESS_CERT"},
                  "ca_cert":{"environment_variable_key":"KAFKA_CA_CERT"}}}' ;;
  esac
}

# PostgreSQL and Valkey present a certificate signed by the project CA.
CA_B64=$(avn project ca-get --project "$PROJECT" --target-filepath /dev/stdout | base64 | tr -d '\n')

ROLES="${ROLES:-fetcher worker api eval}"
for entry in "${APPS[@]}"; do
  IFS=: read -r role plan needs <<<"$entry"
  [[ " $ROLES " == *" $role "* ]] || continue
  name="$PREFIX-$role"
  env=$(jq -cn --arg role "$role" --arg ca "$CA_B64" --arg key "${AI_GATEWAY_API_KEY:-}" '
    [{key:"ROLE",value:$role,kind:"variable"},
     {key:"PROJECT_CA_CERT",value:$ca,kind:"variable"}]
    + (if $key != "" and ($role == "api" or $role == "eval")
       then [{key:"AI_GATEWAY_API_KEY",value:$key,kind:"secret"}] else [] end)')

  source_args=(
    -c "application.source.repository_url=$REPO_URL"
    -c "application.source.branch=$BRANCH"
    -c "application.source.build_path=$BUILD_PATH"
    -c "application.source.containerfile_path=$BUILD_PATH/Dockerfile"
  )
  if [[ -n "${VCS_INTEGRATION_ID:-}" ]]; then
    source_args+=(-c "application.source.vcs_integration_id=$VCS_INTEGRATION_ID"
                  -c "application.source.remote_repository_id=$REMOTE_REPOSITORY_ID")
  fi

  echo "== $name ($plan)"
  avn service create "$name" --project "$PROJECT" -t application --cloud "$CLOUD" --plan "$plan" \
    "${source_args[@]}" \
    -c 'application.ports=[{"name":"http","port":8080,"protocol":"HTTP"}]' \
    -c "application.environment_variables=$env"

  for need in $needs; do
    avn service integration-create --project "$PROJECT" -t application_service_credential \
      -s "$(svc "$need")" -d "$name" --user-config-json "$(integration_config "$need")"
  done
done

echo
echo "Deployments continue in the background. Check them with:"
echo "  avn service list --project $PROJECT | grep $PREFIX-"
