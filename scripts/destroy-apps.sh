#!/usr/bin/env bash
# Delete the four programs deployed on Aiven Runtime by deploy-apps.sh.
#
# The applications are not in Terraform, so `terraform destroy` does not remove them.
# Run this script first, while the Terraform outputs still exist, then `terraform destroy`.
# Deleting an application is permanent; deploy-apps.sh creates it again.
#
# Needs: curl, jq, terraform (to read outputs), AIVEN_TOKEN in the environment.
#   ./scripts/destroy-apps.sh
# ROLES limits the run to some programs, e.g. ROLES="fetcher worker".
# YES=1 skips the confirmation question.
set -euo pipefail
: "${AIVEN_TOKEN:?export AIVEN_TOKEN first}"
ROLES="${ROLES:-fetcher worker api eval}"
API="https://api.aiven.io/v1"

tf() { terraform -chdir="$(dirname "$0")/../terraform" output -json "$1"; }
PROJECT=$(tf project | jq -r .)
PREFIX=$(tf services | jq -r .kafka | sed 's/-kafka$//')

echo "Project $PROJECT, applications to delete:"
for role in $ROLES; do echo "   $PREFIX-$role"; done
if [[ "${YES:-}" != "1" ]]; then
  read -r -p "Delete them? This cannot be undone. [y/N] " answer
  [[ "$answer" == "y" || "$answer" == "Y" ]] || { echo "Nothing deleted."; exit 0; }
fi

failed=0
for role in $ROLES; do
  name="$PREFIX-$role"
  out=$(curl -sS -w '\n%{http_code}' -X DELETE "$API/project/$PROJECT/service/$name" \
        -H "Authorization: aivenv1 $AIVEN_TOKEN")
  code=${out##*$'\n'}; out=${out%$'\n'*}
  case "$code" in
    2*)  echo "   $name: deleted" ;;
    404) echo "   $name: not found, already gone" ;;
    *)   echo "   $name: API error $code: $(jq -r '.message // .' <<<"$out" 2>/dev/null || echo "$out")" >&2
         failed=1 ;;
  esac
done
exit $failed
