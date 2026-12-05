#!/bin/sh
# Pre-flight + Ubuntu 24.04 -> 26.04 release upgrade, non-interactive. Does NOT reboot.
set -eu
L=/var/log/rel-upg-2026-12-05.log
exec >>$L 2>&1
echo "== start $(date -Is)"
mkdir -p /root/pre2604
cp -a /etc/ufw/before.rules /etc/ufw/after.rules /etc/netplan /etc/apt/sources.list.d /root/pre2604/
cp -a /etc/komodo/periphery.config.toml /etc/ssh/sshd_config /boot/firmware/config.txt /root/pre2604/ 2>/dev/null || true
[ -d /etc/ssh/sshd_config.d ] && cp -a /etc/ssh/sshd_config.d /root/pre2604/
ls /etc/cloud/cloud.cfg.d/*disable-network* >/dev/null 2>&1 || echo 'network: {config: disabled}' > /etc/cloud/cloud.cfg.d/99-disable-network-config.cfg
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
apt-get update -q
apt-get -y -q -o Dpkg::Options::=--force-confold full-upgrade
echo "== pre-upgrade done, running do-release-upgrade $(date -Is)"
do-release-upgrade -f DistUpgradeViewNonInteractive || { echo "REL_UPG_FAILED rc=$? $(date -Is)"; exit 1; }
# The upgrader disables the Docker repo: point it at resolute and pull the matching builds.
printf 'Types: deb\nURIs: https://download.docker.com/linux/ubuntu\nSuites: resolute\nComponents: stable\nArchitectures: arm64\nSigned-By: /etc/apt/keyrings/docker.asc\n' > /etc/apt/sources.list.d/docker.sources
rm -f /etc/apt/sources.list.d/docker.list.disabled
apt-get update -q && apt-get -y -q -o Dpkg::Options::=--force-confold full-upgrade
echo "REL_UPG_DONE $(date -Is)"
