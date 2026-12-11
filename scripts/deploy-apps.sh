#!/usr/bin/env bash
# Deploy the four programs on Aiven Runtime.
#
# Aiven Runtime has no Terraform resource yet (provider 4.68), but it is in the API as
# service type "application". This script is the second half of the deployment: run it
# after `terraform apply`. It calls the Aiven API directly with curl, because the avn CLI
# (4.18.0) fails on the application configuration schema (KeyError: 'type').
#
# Needs: curl, jq, terraform (to read outputs), AIVEN_TOKEN in the environment,
#        and the code pushed to GitHub.
#   ./scripts/deploy-apps.sh
# Defaults: REPO_URL=https://github.com/pvr-aiven/aiven-llm-pipeline, BRANCH=main, BUILD_PATH=.
# ROLES limits the run to some programs, e.g. ROLES="fetcher worker" for the indexing path only.
# Optional: AI_GATEWAY_API_KEY in the environment (never written to disk by this script),
#           VCS_INTEGRATION_ID and REMOTE_REPOSITORY_ID for a private repository.
set -euo pipefail
: "${AIVEN_TOKEN:?export AIVEN_TOKEN first}"
REPO_URL="${REPO_URL:-https://github.com/pvr-aiven/aiven-llm-pipeline}"
BRANCH="${BRANCH:-main}"
BUILD_PATH="${BUILD_PATH:-.}"
ROLES="${ROLES:-fetcher worker api eval}"
API="https://api.aiven.io/v1"

tf() { terraform -chdir="$(dirname "$0")/../terraform" output -json "$1"; }
PROJECT=$(tf project | jq -r .)
CLOUD=$(tf cloud | jq -r .)
SERVICES=$(tf services)
svc() { jq -r ".$1" <<<"$SERVICES"; }
PREFIX=$(svc kafka | sed 's/-kafka$//')

api() {  # method path [json-body]; prints the response body, fails on HTTP errors
  local out code
  out=$(curl -sS -w '\n%{http_code}' -X "$1" "$API$2" \
        -H "Authorization: aivenv1 $AIVEN_TOKEN" -H 'Content-Type: application/json' \
        ${3:+--data-binary "$3"})
  code=${out##*$'\n'}; out=${out%$'\n'*}
  if [[ "$code" -ge 400 ]]; then
    echo "API error $code on $1 $2:" >&2
    jq -r '.message // .errors // .' <<<"$out" >&2 || echo "$out" >&2
    return 1
  fi
  printf '%s' "$out"
}

# role : plan : services the program needs
APPS=(
  "fetcher:startup-50-1024:kafka"
  "worker:${WORKER_PLAN:-startup-200-4096}:kafka"
  "api:${API_PLAN:-startup-100-2048}:kafka pg opensearch valkey"
  "eval:startup-50-1024:kafka pg"
)

integration() {  # one application_service_credential integration, as JSON
  local exposed
  case "$1" in
    pg)         exposed='{"connection_string":{"environment_variable_key":"DATABASE_URL"}}' ;;
    opensearch) exposed='{"connection_string":{"environment_variable_key":"OPENSEARCH_URI"}}' ;;
    valkey)     exposed='{"connection_string":{"environment_variable_key":"VALKEY_URL"}}' ;;
    kafka)      exposed='{"bootstrap_servers":{"environment_variable_key":"KAFKA_BOOTSTRAP_SERVERS"},
                          "security_protocol":{"environment_variable_key":"KAFKA_SECURITY_PROTOCOL"},
                          "access_key":{"environment_variable_key":"KAFKA_ACCESS_KEY"},
                          "access_cert":{"environment_variable_key":"KAFKA_ACCESS_CERT"},
                          "ca_cert":{"environment_variable_key":"KAFKA_CA_CERT"}}' ;;
  esac
  jq -cn --arg type "$1" --arg src "$(svc "$1")" --argjson exposed "$exposed" \
    '{integration_type:"application_service_credential", source_service:$src,
      user_config:{service_type:$type, exposed_values:$exposed}}'
}

# PostgreSQL and Valkey present a certificate signed by the project CA.
CA_B64=$(api GET "/project/$PROJECT/kms/ca" | jq -r .certificate | base64 | tr -d '\n')

for entry in "${APPS[@]}"; do
  IFS=: read -r role plan needs <<<"$entry"
  [[ " $ROLES " == *" $role "* ]] || continue
  name="$PREFIX-$role"

  integrations='[]'
  for need in $needs; do
    integrations=$(jq -c --argjson i "$(integration "$need")" '. + [$i]' <<<"$integrations")
  done

  body=$(jq -cn \
    --arg name "$name" --arg cloud "$CLOUD" --arg plan "$plan" --arg role "$role" \
    --arg repo "$REPO_URL" --arg branch "$BRANCH" --arg path "$BUILD_PATH" \
    --arg ca "$CA_B64" --arg key "${AI_GATEWAY_API_KEY:-}" \
    --arg vcs "${VCS_INTEGRATION_ID:-}" --arg remote "${REMOTE_REPOSITORY_ID:-}" \
    --argjson integrations "$integrations" '
    {service_name:$name, service_type:"application", cloud:$cloud, plan:$plan,
     tags:{purpose:"rag-on-aiven-blog"},
     service_integrations:$integrations,
     user_config:{application:{
       source:({repository_url:$repo, branch:$branch, build_path:$path,
                containerfile_path:(if $path == "." then "Dockerfile" else $path + "/Dockerfile" end)}
               + (if $vcs != "" then {vcs_integration_id:$vcs, remote_repository_id:$remote} else {} end)),
       ports:[{name:"http", port:8080, protocol:"HTTP"}],
       environment_variables:(
         [{key:"ROLE", value:$role, kind:"variable"},
          {key:"PROJECT_CA_CERT", value:$ca, kind:"variable"}]
         + (if $key != "" and ($role == "api" or $role == "eval")
            then [{key:"AI_GATEWAY_API_KEY", value:$key, kind:"secret"}] else [] end))}}}')

  echo "== $name ($plan)"
  api POST "/project/$PROJECT/service" "$body" | jq -r '"   created, state: " + .service.state'
done

echo
echo "Deployments continue in the background. Follow them in the console under Runtime."
