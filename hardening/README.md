# Host scripts (not Komodo stacks)

Run as root on each board, hermes last. Both are idempotent.

- `release-upgrade.sh`: Ubuntu LTS release upgrade, non-interactive, run detached with
  `systemd-run --unit=rel-upg /root/rel-upg.sh`. Backs up hand-edited config to `/root/pre2604`,
  points the Docker repo at the new release, does NOT reboot. Expect `sudo` (now sudo-rs) and
  new SSH connections to be unavailable for a while mid-upgrade.
- `harden.sh [lab|hermes]`: Lynis follow-up (SSH drop-in, SSH only from home LAN/hermes, pam_faillock,
  sysctls, unused/wireless modules blocked, auditd identity rules, Docker log rotation + live-restore).
  `hermes` keeps TCP forwarding (ProxyJump) and limits SSH to eth0. Restart Docker (or reboot) once
  afterwards for daemon.json. Backups in `/root/pre-harden-2026-12-05`.
