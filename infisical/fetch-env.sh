#!/bin/sh
# Appends secrets from one Infisical folder (svc-hub/prod, e.g. /apps) to ./.env. Called from each
# Stack's pre_deploy, which Komodo runs in the run directory after writing .env and before `compose up`;
# a non-zero exit aborts the deploy, so nothing starts with missing secrets.
#   sh ../infisical/fetch-env.sh <folder> [local] [KEY | PREFIX_* ...]
#   INFISICAL_CLIENT_ID=[[INFISICAL_CLIENT_ID]] INFISICAL_CLIENT_SECRET=[[INFISICAL_CLIENT_SECRET]] sh ../infisical/fetch-env.sh /apps N8N_ENCRYPTION_KEY
# Folders group stacks by type, and most stacks load .env whole (env_file), so a stack that shares a
# folder lists what it takes: KEY takes that key as is; 'PREFIX_*' (quoted) takes every key starting
# with PREFIX_ and drops the prefix (SYSREPTOR_SECRET_KEY -> SECRET_KEY). A listed key or prefix
# that matches nothing fails the deploy. No list: the whole folder.
# ponytail: CLI tag pinned by hand, Renovate doesn't read .sh files. Bump it here when needed.
set -eu
umask 077   # temp files hold secret values
: "${1:?folder, e.g. /apps}" "${INFISICAL_CLIENT_ID:?}" "${INFISICAL_CLIENT_SECRET:?}"
folder=$1; shift
# Names only on the docker command line, values come from this process's env (not visible in ps).
export INFISICAL_UNIVERSAL_AUTH_CLIENT_ID="$INFISICAL_CLIENT_ID"
export INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET="$INFISICAL_CLIENT_SECRET"
tmp=$(mktemp); sel=$(mktemp)
trap 'rm -f "$tmp" "$sel"' EXIT
# HTTPS through Traefik (real wildcard cert) so the client secret and values never cross the LAN
# in clear; --add-host pins hermes so it doesn't depend on LAN DNS. Needs Traefik up to deploy.
# Stacks on hermes itself pass `local`: plain HTTP to its own IP never leaves the host,
# and Traefik can redeploy itself while down.
api=https://infisical.hectortoral.com/api
[ "${1:-}" = local ] && { api=http://192.168.1.53:8081/api; shift; }
docker run --rm --entrypoint sh --add-host infisical.hectortoral.com:192.168.1.53 \
  -e INFISICAL_UNIVERSAL_AUTH_CLIENT_ID -e INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET \
  -e INFISICAL_API_URL="$api" \
  infisical/cli:0.45.16 -c '
    t=$(infisical login --method=universal-auth --silent --plain) &&
    infisical export --token "$t" --projectId cd44f080-a533-4e57-b2bb-419e0b761a34 \
      --env prod --path "$1" --format dotenv --silent' sh "$folder" > "$tmp"
[ -s "$tmp" ] || { echo "no secrets returned for $folder" >&2; exit 1; }
if [ $# -gt 0 ]; then
  # ponytail: one KEY='value' per line; true of every secret today (multi-line values would need a parser).
  for k in "$@"; do
    case $k in
      *_\*) p=${k%\*}; out=$(sed -n "s/^$p//p" "$tmp") ;;
      *) out=$(grep "^$k=" "$tmp" || true) ;;
    esac
    [ -n "$out" ] || { echo "$k not found in Infisical $folder" >&2; exit 1; }
    printf '%s\n' "$out" >> "$sel"
  done
  mv "$sel" "$tmp"
fi
# Komodo rewrites .env on each deploy only when the Stack has an `environment`; otherwise (traefik,
# cloudflared, nod) sections from earlier deploys stay. Drop this folder's old section and any section
# in the pre-folder marker format, keep sections other fetch-env.sh calls of this deploy just wrote.
m="# infisical-secrets $folder:"
if [ -f .env ]; then
  awk -v m="$m" '/^# infisical-secrets/ { drop = index($0, m) == 1 || $0 !~ /^# infisical-secrets \// }
    drop { next }  /^$/ { b++; next }  { while (b) { print ""; b-- } print }' .env > "$sel"   # no trailing blank lines
  cat "$sel" > .env
fi
printf '\n%s compose-config.sh masks every value below\n' "$m" >> .env
cat "$tmp" >> .env
echo "added $(grep -c = "$tmp") secrets from Infisical $folder"
