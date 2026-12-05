#!/bin/sh
# Raspberry hardening (Lynis follow-up), idempotent. Needs a reboot afterwards (config.txt, modprobe, daemon.json).
# ROLE=hermes keeps TCP forwarding (ProxyJump) and only allows SSH from the home LAN on eth0.
set -eu
ROLE=${1:-lab}
B=/root/pre-harden-2026-12-05
mkdir -p $B
for f in /etc/login.defs /etc/issue /etc/issue.net /boot/firmware/config.txt /etc/pam.d/common-auth /etc/security/faillock.conf; do
  [ -e $B/$(basename $f) ] || cp -a $f $B/ 2>/dev/null || true
done
ufw status numbered > $B/ufw-status.txt

# --- packages
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -q libpam-tmpdir debsums apt-show-versions auditd >/dev/null
dpkg -l | awk '/^rc/{print $2}' | xargs -r dpkg --purge >/dev/null

# --- SSH (key-only/no-root/AllowUsers already set in sshd_config)
FWD=no; [ "$ROLE" = hermes ] && FWD=yes
cat > /etc/ssh/sshd_config.d/10-hardening.conf <<EOF
# Lynis SSH-7408. Login fingerprints in the journal (VERBOSE) feed the Grafana sign-in panel.
LogLevel VERBOSE
AllowAgentForwarding no
AllowTcpForwarding $FWD
TCPKeepAlive no
ClientAliveInterval 300
ClientAliveCountMax 2
EOF
sshd -t
systemctl reload ssh

# --- SSH reachable only from the home LAN (and hermes for the lab boards)
if [ "$ROLE" = hermes ]; then
  ufw limit in on eth0 from 192.168.1.0/24 to any port 22 proto tcp comment 'ssh from home LAN' >/dev/null
else
  ufw limit from 192.168.1.0/24 to any port 22 proto tcp comment 'ssh from home LAN' >/dev/null
  ufw limit from 10.0.10.1 to any port 22 proto tcp comment 'ssh from hermes' >/dev/null
fi
ufw --force delete limit 22/tcp >/dev/null 2>&1 || true   # the old "22/tcp LIMIT Anywhere" (v4+v6)

# --- account lockout: 5 bad passwords -> locked 15 min (SSH is key-only, sudo is NOPASSWD: neither is affected)
cat > /etc/security/faillock.conf <<'EOF'
deny = 5
unlock_time = 900
audit
EOF
cat > /usr/share/pam-configs/faillock <<'EOF'
Name: Enforce failed login attempt counter
Default: no
Priority: 0
Auth-Type: Primary
Auth:
	[default=die] pam_faillock.so authfail
	sufficient pam_faillock.so authsucc
EOF
cat > /usr/share/pam-configs/faillock_notify <<'EOF'
Name: Notify on failed login attempts
Default: no
Priority: 1024
Auth-Type: Primary
Auth:
	requisite pam_faillock.so preauth
EOF
pam-auth-update --package --enable faillock faillock_notify

# --- login defaults + banners
grep -q '^UMASK' /etc/login.defs && sed -i 's/^UMASK\s.*/UMASK\t\t027/' /etc/login.defs || printf 'UMASK\t\t027\n' >> /etc/login.defs
echo 'Unauthorized access to this system is prohibited. All activity is monitored and logged; violations will be reported and may be prosecuted.' | tee /etc/issue /etc/issue.net >/dev/null
sed -i 's/^CRON_CHECK=.*/CRON_CHECK=weekly/' /etc/default/debsums 2>/dev/null || true

# --- kernel / network sysctls (ip_forward and rp_filter untouched: Docker and hermes routing need them)
cat > /etc/sysctl.d/90-hardening.conf <<'EOF'
kernel.kptr_restrict = 2
kernel.dmesg_restrict = 1
kernel.sysrq = 0
kernel.unprivileged_bpf_disabled = 1
net.core.bpf_jit_harden = 2
fs.suid_dumpable = 0
fs.protected_fifos = 2
fs.protected_regular = 2
dev.tty.ldisc_autoload = 0
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.default.accept_redirects = 0
net.ipv4.conf.all.secure_redirects = 0
net.ipv4.conf.default.secure_redirects = 0
net.ipv6.conf.all.accept_redirects = 0
net.ipv6.conf.default.accept_redirects = 0
net.ipv4.conf.all.send_redirects = 0
net.ipv4.conf.default.send_redirects = 0
net.ipv4.conf.all.accept_source_route = 0
net.ipv4.conf.default.accept_source_route = 0
net.ipv4.conf.all.log_martians = 1
net.ipv4.conf.default.log_martians = 1
EOF
sysctl -q --system

# --- unused kernel modules (boards boot from SD; the hermes printer uses usblp, not usb-storage)
cat > /etc/modprobe.d/hardening.conf <<'EOF'
install dccp /bin/false
install sctp /bin/false
install rds /bin/false
install tipc /bin/false
install usb-storage /bin/false
EOF

# --- Wi-Fi/Bluetooth off (all boards are wired). Ubuntu ships no disable-wifi/bt overlays: block the drivers.
sed -i '/^dtoverlay=disable-wifi$/d; /^dtoverlay=disable-bt$/d' /boot/firmware/config.txt
cat > /etc/modprobe.d/no-wireless.conf <<'EOF2'
install brcmfmac /bin/false
install brcmutil /bin/false
install brcmfmac_cyw /bin/false
install btsdio /bin/false
install hci_uart /bin/false
install btbcm /bin/false
install bluetooth /bin/false
EOF2
ip link set wlan0 down 2>/dev/null || true
modprobe -r brcmfmac_cyw brcmfmac brcmutil btsdio bnep rfcomm hci_uart btbcm bluetooth 2>/dev/null || true

# --- auditd: account/privilege changes (shown in Grafana later)
cat > /etc/audit/rules.d/50-identity.rules <<'EOF'
-w /etc/passwd -p wa -k identity
-w /etc/shadow -p wa -k identity
-w /etc/group -p wa -k identity
-w /etc/sudoers -p wa -k sudoers
-w /etc/sudoers.d/ -p wa -k sudoers
-w /etc/ssh/sshd_config -p wa -k sshd
-w /etc/ssh/sshd_config.d/ -p wa -k sshd
EOF
augenrules --load >/dev/null 2>&1 || true

# --- Docker: bounded logs, containers survive daemon restarts (applies on next docker restart/reboot)
[ -f /etc/docker/daemon.json ] || cat > /etc/docker/daemon.json <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" },
  "live-restore": true
}
EOF

echo "HARDEN_DONE role=$ROLE"
