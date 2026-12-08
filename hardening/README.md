# Host scripts (not Komodo stacks)

- `release-upgrade.sh`: Ubuntu LTS release upgrade, non-interactive, run detached with
  `systemd-run --unit=rel-upg /root/rel-upg.sh`. Backs up hand-edited config to `/root/pre2604`,
  points the Docker repo at the new release, does NOT reboot. Expect `sudo` (now sudo-rs) and
  new SSH connections to be unavailable for a while mid-upgrade.

The hardening that `harden.sh` used to apply (SSH, UFW, faillock, sysctls, modprobe, auditd, Docker
daemon.json, banners) now lives as files in `ansible/files`, applied by `ansible/baseline.yml`.
