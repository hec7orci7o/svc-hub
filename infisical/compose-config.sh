#!/bin/sh
# compose_cmd_wrapper for the `config` subcommand only. Komodo logs and stores the output of
# `docker compose config` but only redacts its own secret Variables, so values fetched from
# Infisical by fetch-env.sh would land in clear in every deploy log. This masks every
# `environment` value (multi-line ones too); Komodo only parses services/images out of it.
#   compose_cmd_wrapper = "sh ../infisical/compose-config.sh [[COMPOSE_COMMAND]]"
#   compose_cmd_wrapper_include = ["config"]
out=$("$@")
rc=$?
printf '%s\n' "$out" | awk '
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
