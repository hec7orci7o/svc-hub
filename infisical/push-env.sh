#!/bin/sh
# Moves secrets into Infisical: copies the listed KEYs from an env file on the host into a folder of
# svc-hub/prod (creating the folder), overwriting keys that already exist. Run it once from a Stack's
# pre_deploy, before fetch-env.sh, so the identity's credentials come from Komodo and the values only
# travel from the file to Infisical:
#   INFISICAL_CLIENT_ID=[[INFISICAL_CLIENT_ID]] INFISICAL_CLIENT_SECRET=[[INFISICAL_CLIENT_SECRET]] \
#     sh ../infisical/push-env.sh /apps /path/to/.env KEY ...
# Then take it out of pre_deploy and delete the keys from the file. Prints names only.
set -eu
umask 077
: "${1:?folder, e.g. /apps}" "${2:?env file}" "${3:?KEY ...}" "${INFISICAL_CLIENT_ID:?}" "${INFISICAL_CLIENT_SECRET:?}"
folder=$1 file=$2; shift 2
export INFISICAL_UNIVERSAL_AUTH_CLIENT_ID="$INFISICAL_CLIENT_ID"
export INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET="$INFISICAL_CLIENT_SECRET"
sel=$(mktemp); trap 'rm -f "$sel"' EXIT
for k in "$@"; do
  line=$(grep "^$k=" "$file" | tail -1)
  [ -n "$line" ] || { echo "$k not found in $file" >&2; exit 1; }
  printf '%s\n' "$line" >> "$sel"
done
parent=${folder%/*}
# Values go in on stdin (not argv, not a mount); `secrets set` prints them, so its stdout is dropped.
docker run --rm -i --entrypoint sh --add-host infisical.hectortoral.com:192.168.1.53 \
  -e INFISICAL_UNIVERSAL_AUTH_CLIENT_ID -e INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET \
  -e INFISICAL_API_URL=https://infisical.hectortoral.com/api \
  infisical/cli:0.45.16 -c '
    t=$(infisical login --method=universal-auth --silent --plain) && cat > /tmp/push.env &&
    p="--token $t --projectId cd44f080-a533-4e57-b2bb-419e0b761a34 --env prod --silent"
    infisical secrets folders create $p --path "${2:-/}" --name "$3" >/dev/null 2>&1   # fails if it exists: fine
    infisical secrets set $p --path "$1" --file /tmp/push.env >/dev/null' sh "$folder" "$parent" "${folder##*/}" < "$sel"
echo "pushed to Infisical $folder: $*"
