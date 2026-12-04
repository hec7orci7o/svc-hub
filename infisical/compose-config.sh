#!/bin/sh
# compose_cmd_wrapper for the `config` subcommand only. Komodo logs and stores the output of
# `docker compose config` but only redacts its own secret Variables, so values fetched from
# Infisical by fetch-env.sh would land in clear in every deploy log. This masks every
# `environment` value (multi-line ones too); Komodo only parses services/images out of it.
#   compose_cmd_wrapper = "sh ../infisical/compose-config.sh [[COMPOSE_COMMAND]]"
#   compose_cmd_wrapper_include = ["config"]
out=$("$@")
rc=$?
# Values fetch-env.sh appended after its marker line, unquoted, one per line: masked wherever
# they show up (e.g. traefik's ${ACME_EMAIL} inside `command:`), also in Compose's "$$" escaping.
SECRETS=$(sed -n '/^# infisical-secrets/,$s/^[A-Za-z_][A-Za-z0-9_]*=//p' .env 2>/dev/null | sed "s/^'\(.*\)'$/\1/")
export SECRETS
printf '%s\n' "$out" | awk '
  BEGIN { n = split(ENVIRON["SECRETS"], sec, "\n") }
  function mask(line,   i, s, p, e) {
    for (i = 1; i <= n; i++) {
      if (length(sec[i]) < 4) continue
      s = sec[i]; e = s; gsub(/\$/, "$$", e)
      while ((p = index(line, s)) > 0) line = substr(line, 1, p - 1) "<redacted>" substr(line, p + length(s))
      while ((p = index(line, e)) > 0) line = substr(line, 1, p - 1) "<redacted>" substr(line, p + length(e))
    }
    return line
  }
  { $0 = mask($0) }
  /^ *environment:$/ { print; env = index($0, "e"); entry = 0; next }
  env {
    ind = match($0, /[^ ]/)
    if (ind <= env) env = 0
    else {
      if (!entry) entry = ind
      if (ind == entry) { sub(/:.*/, ": <redacted>"); print }
      next   # deeper lines = continuation of a multi-line value: drop
    }
  }
  { print }'
exit $rc
