#!/bin/sh
# Appends one Infisical folder (svc-hub/prod, e.g. /n8n) to ./.env. Called from each Stack's
# pre_deploy, which Komodo runs in the run directory after writing .env and before `compose up`;
# a non-zero exit aborts the deploy, so nothing starts with missing secrets.
#   INFISICAL_CLIENT_ID=[[INFISICAL_CLIENT_ID]] INFISICAL_CLIENT_SECRET=[[INFISICAL_CLIENT_SECRET]] sh ../infisical/fetch-env.sh /n8n
# ponytail: CLI tag pinned by hand, Renovate doesn't read .sh files. Bump it here when needed.
set -eu
: "${1:?folder, e.g. /n8n}" "${INFISICAL_CLIENT_ID:?}" "${INFISICAL_CLIENT_SECRET:?}"
# Names only on the docker command line, values come from this process's env (not visible in ps).
export INFISICAL_UNIVERSAL_AUTH_CLIENT_ID="$INFISICAL_CLIENT_ID"
export INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET="$INFISICAL_CLIENT_SECRET"
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
# HTTPS through Traefik (real wildcard cert) so the client secret and values never cross the LAN
# in clear; --add-host pins hermes so it doesn't depend on LAN DNS. Needs Traefik up to deploy.
# Stacks on hermes itself pass `local` as $2: plain HTTP to its own IP never leaves the host,
# and Traefik can redeploy itself while down.
api=https://infisical.hectortoral.com/api
[ "${2:-}" = local ] && api=http://192.168.1.53:8081/api
docker run --rm --entrypoint sh --add-host infisical.hectortoral.com:192.168.1.53 \
  -e INFISICAL_UNIVERSAL_AUTH_CLIENT_ID -e INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET \
  -e INFISICAL_API_URL="$api" \
  infisical/cli:0.45.16 -c '
    t=$(infisical login --method=universal-auth --silent --plain) &&
    infisical export --token "$t" --projectId cd44f080-a533-4e57-b2bb-419e0b761a34 \
      --env prod --path "$1" --format dotenv --silent' sh "$1" > "$tmp"
[ -s "$tmp" ] || { echo "no secrets returned for $1" >&2; exit 1; }
printf '\n# infisical-secrets (compose-config.sh masks every value below)\n' >> .env
cat "$tmp" >> .env
echo "added $(grep -c = "$tmp") secrets from Infisical $1"
