# svc-hub

Central hub for the configuration and code of the Docker services deployed across a fleet of
Raspberry Pi boards, managed with [Komodo](https://komo.do) and kept current by Renovate.
See `README.md` for a getting-started cheatsheet.

## Fleet

Declared as code in `komodo/resources.toml` — no `address` set, since Periphery connects outbound
(dials Core) rather than Core dialing Periphery. Everywhere else that needs a real address
(Traefik backends, `komodo/CONNECT-SERVERS.md`) uses the real LAN IP, not `<name>.local` — mDNS
doesn't resolve from inside a container (no Avahi/nss-mdns in most images, confirmed against
Traefik). What runs where: `grep "server = " */*.toml` — don't duplicate that
mapping here, it changes with every new/moved service.

## Structure

```
komodo/                    # Resource Sync (resources.toml) + how to deploy Komodo Core itself
komodo/CONNECT-SERVERS.md  # How to connect the rest of the fleet via Periphery
renovate.json               # Automatic image version updates
.claude/agents/             # Review/scaffolding subagents
<service>/                  # One folder per deploy-only service (docker-compose.yml + .env.example + <name>.toml)
```

**Every service in this hub is deploy-only.** No build step, no Dockerfile, no registry we
publish to: each service is a folder at the repo root with a `docker-compose.yml` +
`.env.example` referencing an image already published upstream. Redeploy is triggered by a
GitHub webhook pointed directly at that Stack's `/deploy` endpoint in Komodo — no GitHub
Actions workflow involved anywhere in this repo.

## Adding a new service

Use the `service-scaffolder` subagent, or by hand:
1. Create `<name>/{docker-compose.yml,.env.example}`, referencing the official upstream image
   directly, version **pinned as a literal tag in `docker-compose.yml`** (not behind an env
   var — see the Renovate coverage rule below). Use any existing service folder as a template.
2. Create `<name>/<name>.toml` following an existing one as the schema reference (same
   `git_provider`/`repo`/`branch`; change `file_paths`/`server`).
3. Configure a GitHub webhook pointing at that Stack's `/deploy` (Komodo UI, Stack Config >
   Webhooks) — there's no CI to trigger it from.

## No resource limits, on purpose

Services don't set `mem_limit`/`cpus` — a hard `mem_limit` below what a service needs OOM-kills
it outright (happened in production, below the image's own documented memory floor); without a
limit, the Pi's own OOM killer handles it instead. If limits are ever needed, use Compose's
`mem_limit`/`cpus` shorthand, not `deploy.resources.limits` — Compose CLI ignores that field
without `--compatibility` (it's Swarm-only), so it'd look configured without applying.

## Compose security baseline

Every service gets `security_opt: [no-new-privileges:true]`. Add `cap_drop: [ALL]` too, unless
the entrypoint needs root-level capabilities at startup (common in DB images that
`chown`/`setuid` down to an unprivileged user) or it genuinely needs host-level access by
design. A comment is only worth adding when the specific capability needed isn't the obvious
DB-image case — e.g. a one-off `NET_BIND_SERVICE` for binding a privileged port.

## Secrets via Infisical

Secrets live in Infisical (`https://infisical.hectortoral.com`, on `lab53`): one project
`svc-hub`, environment `prod`, one folder per service (`/n8n`, `/odoo`...), read by a single
machine identity `svc-hub` (Universal Auth). Its credentials are the only secrets in Komodo
Variables (`INFISICAL_CLIENT_ID`/`INFISICAL_CLIENT_SECRET`, marked secret), plus the
`infisical` stack's own 4, which can't come from Infisical itself.

Every Stack that needs secrets adds to its `<name>/<name>.toml` (copy from `cups/cups.toml`):
- `[stack.config.pre_deploy]` running `infisical/fetch-env.sh /<folder>` (append ` local` for
  stacks on `lab53`, which skips Traefik). It appends that folder to the `.env` Komodo just
  wrote; any failure aborts the deploy.
- `compose_cmd_wrapper = "sh ../infisical/compose-config.sh [[COMPOSE_COMMAND]]"` with
  `compose_cmd_wrapper_include = ["config"]`. **Mandatory:** Komodo logs and stores
  `docker compose config` output and only redacts its own Variables, so without it every
  Infisical value lands in clear in the deploy log.
The `environment` block keeps only non-secret values. Infisical values are written
single-quoted, so `$` in bcrypt hashes survives Compose interpolation.

Changing a secret in Infisical or a `.toml` doesn't redeploy anything: the GitHub webhook only
redeploys when `docker-compose.yml` changes. Deploy the Stack by hand in Komodo afterwards.

Gotchas:
- `env_file_path` (the written `.env`) is relative to `run_directory`, but a plain
  `env_file: ./.env` in the compose file resolves relative to the compose file's own
  directory. Set `run_directory = "<service>"` + `file_paths = ["docker-compose.yml"]` so
  they land in the same place.
- Config-driven Stack changes (`run_directory`/`file_paths`/`environment`) need the
  `ResourceSync` to run (Execute Sync, or its own `/sync` webhook) — `/deploy` alone reuses
  whatever Stack config Komodo already had saved and silently ignores newer toml content.
- Create the service's Infisical folder and secrets before its first deploy: an empty or
  missing folder makes `fetch-env.sh` fail and the deploy abort.
- This pattern only covers env vars. A secret that only has a config-file form can't go
  through this flow. `config_files` (a separate Stack field) can track an existing
  file and make it editable in the Komodo UI, but — unlike `environment` — doesn't
  write/template it, and registering one that doesn't already exist on the
  host **blocks the deploy entirely** (fails Validate Files). If nothing can populate the
  file automatically, prefer skipping it and living with the app's own defaults over adding
  a step that breaks automatic deploy.

## Ingress (Traefik)

`traefik/` fronts every routed hostname (`lab53`, alongside AdGuard/cloudflared).
Domain, LAN CIDR and backend `ip:port` are committed literals in `traefik/dynamic/*.yml` and
`traefik/docker-compose.yml`, not variables — none of it is secret (the domain is already in
every `<name>.toml`, the LAN IPs in this file), and templating them only meant re-entering them
in Komodo for every new route. Only the Cloudflare token and ACME email stay secrets. A moved
service means editing its backend in `routes.yml`.

Real control for "LAN-only" is having no cloudflared Public Hostname / no AdGuard DNS Rewrite
for that hostname — both must point at `lab53`, never a backend origin directly. `lan-only`
(IP allowlist) is defense in depth on top, not the thing actually enforcing it.

One wildcard cert (`*.hectortoral.com`) at the entrypoint, reused by every router — per-router default
certs would leak LAN-only hostnames to public CT logs (crt.sh).

## Renovate → Komodo flow

1. Renovate detects an outdated image (native `docker-compose` manager, no hand-written regex)
   and opens a PR that bumps the pinned tag directly in the relevant `docker-compose.yml`.
   Patch/minor auto-merge; major requires manual review.
2. On merge to `main`, the GitHub webhook toward that Stack's `/deploy` fires, and Komodo
   redeploys with the already-updated tag. No build, no registry push.

**Renovate coverage rule:** Renovate's docker-compose manager only reads image references from
`docker-compose.yml` itself — never `.env.example`. So every service's image tag is pinned as a
**literal tag directly in `docker-compose.yml`**; `.env`/`.env.example` is reserved for secrets
and per-deploy config only. This is what makes patch/minor automerge actually fire.

Distinction that matters in Komodo: the GitHub webhook toward the `ResourceSync` triggers
`/sync` (re-reads `resources.toml` and every service's `<name>.toml`, topology changes); the
webhook toward a specific Stack is `/deploy` (new image or updated compose for one service).
Not the same thing.

**GitHub App hosted**, not self-hosted — `renovate.json` is all the config needed, no
container to maintain. Automerge exceptions (pre-1.0 packages, pinned majors, etc.) live in
`renovate.json` itself with inline reasoning in the relevant `docker-compose.yml`; don't
duplicate the list here.

**Manual step not yet done:** `platformAutomerge: true` needs "Allow auto-merge" enabled in
GitHub repo settings (Settings > General > Pull Requests), or patch/minor PRs open but never
merge.

## Useful commands

```sh
docker compose -f <folder>/docker-compose.yml config   # validate syntax
```

## Available subagents

- `docker-compose-reviewer`: reviews compose files against best practices for Raspberry Pi.
- `deployment-security-auditor`: audits security exposure before deploying (services sit
  behind the tunnel but are still reachable from the wider internet through it).
- `service-scaffolder`: generates the structure for a new deploy-only service following the
  hub's pattern.

## Manual steps outside git (not automatable from this repo)

One-time bootstrap:
- `KOMODO_WEBHOOK_SECRET` is not a GitHub Actions secret (there's no workflow to consume it):
  it's the value Komodo Core validates incoming webhooks against (`komodo/.env.example`),
  and must match the "Secret" field entered when creating each Stack's native GitHub webhook.
- Enable "Allow auto-merge" in GitHub repo settings, install the Renovate GitHub App.
- Deploy Komodo Core (`komodo/.env.example` → `.env` → `docker compose up -d`), connect
  the rest of the fleet (`komodo/CONNECT-SERVERS.md`), then bootstrap the first `ResourceSync`
  in the Komodo UI (it can't self-create from a file it isn't reading yet) and register its
  webhook. The Sync's own `resource_path` (set in the Komodo UI, not in git) must cover the
  whole repo now that each service's `<name>.toml` lives in that service's own folder instead
  of all being under `komodo/stacks/` — narrow it to `komodo/` and Komodo stops seeing every
  other Stack.

Per service, before its first deploy:
- Create any bind-mount directories it needs (see the `mkdir` line in its
  `docker-compose.yml` header comment, if any).
- Create its folder and secrets in Infisical `svc-hub`/prod (see "Secrets via Infisical"
  above) — the folder name is the one its `pre_deploy` passes to `fetch-env.sh`.
- Configure the GitHub webhook toward that Stack's `/deploy` in Komodo.
- Any further first-boot step (setting a master password, importing data, host-level prep) is
  documented in that service's own `docker-compose.yml`/`.env.example` — check there, it's
  not duplicated here.
