"""Writes provisioning/alerting/rules.yaml: Grafana-managed alert rules (Alerting > Alert rules).
Contact point, notification policy and silences are set in the Grafana UI, not here.
Run: python3 gen-alerts.py"""
import yaml, pathlib

PROM, LOKI = "prometheus", "loki"
SSH_FAIL = '{job="journal", ident="sshd-session"} |~ `^(Failed \\S+ for|Invalid user)`'
HOSTS = ["hermes", "ares", "apollo", "zeus", "cronos", "atlas"]
CF = "cloudflare-account"  # Infinity datasource whose base URL ends in /accounts/<id>

def cf(path, count):
    """Cloudflare API GET; `count` is a JSONata expression that turns the response into one number."""
    return {"type": "json", "source": "url", "parser": "backend", "format": "table", "url": path,
            "url_options": {"method": "GET"}, "root_selector": count, "columns": []}

# (uid, title, datasource, query, operator, threshold, for, severity, summary)
RULES = {
    "Boards": [
        # Metrics are pushed: a dead board sends nothing, so look for missing data per host.
        ("board-down", "Board down", PROM,
         " or ".join(f'absent_over_time(node_boot_time_seconds{{host="{h}"}}[3m])' for h in HOSTS),
         "gt", 0, "2m", "critical", "{{ $labels.host }} stopped sending metrics"),
        ("high-temperature", "High temperature", PROM, "max by (host) (node_thermal_zone_temp)",
         "gt", 75, "10m", "warning", "{{ $labels.host }} at {{ printf \"%.0f\" $values.A.Value }} °C (throttles at 85)"),
        ("disk-almost-full", "Disk almost full", PROM,
         'max by (host) (1 - node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})',
         "gt", 0.85, "15m", "warning", "{{ $labels.host }} disk {{ humanizePercentage $values.A.Value }} full"),
        ("low-memory", "Low memory", PROM,
         "min by (host) (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)",
         "lt", 0.10, "10m", "warning", "{{ $labels.host }} has {{ humanizePercentage $values.A.Value }} memory free"),
    ],
    "Services": [
        ("service-down", "Service down", PROM, 'min by (service) (probe_success{check="up"})',
         "lt", 1, "3m", "critical", "{{ $labels.service }} is not responding"),
        ("service-published", "Service published on the internet", PROM, 'max by (service) (probe_success{check="public-dns"})',
         "gt", 0, "0s", "warning", "{{ $labels.service }} now resolves in public DNS"),
        ("container-restarting", "Container restarting", PROM,
         'max by (host, name) (changes(container_start_time_seconds{name!=""}[15m]))',
         "gt", 2, "0s", "warning", "{{ $labels.name }} on {{ $labels.host }} restarted {{ $values.A.Value }} times in 15 min"),
        ("service-errors", "Service errors", PROM,
         'sum by (service) (rate(traefik_service_requests_total{code=~"5.."}[5m])) / sum by (service) (rate(traefik_service_requests_total[5m])) '
         'and sum by (service) (rate(traefik_service_requests_total[5m])) > 0.02',
         "gt", 0.05, "10m", "warning", "{{ $labels.service }} answers {{ humanizePercentage $values.A.Value }} with errors"),
        ("certificate-expiring", "Certificate expiring", PROM, "min by (cn) (traefik_tls_certs_not_after) - time()",
         "lt", 14 * 86400, "1h", "warning", "Certificate {{ $labels.cn }} expires in {{ humanizeDuration $values.A.Value }}"),
    ],
    "Security": [
        ("ssh-brute-force", "SSH brute force", LOKI, f"sum by (host) (count_over_time({SSH_FAIL} [5m]))",
         "gt", 10, "0s", "warning", "{{ $labels.host }}: {{ $values.A.Value }} failed SSH logins in 5 min"),
        ("account-locked", "Account locked", LOKI,
         'sum by (host) (count_over_time({job="audit"} |~ `type=(ANOM_LOGIN_FAILURES|RESP_ACCT_LOCK)` [5m]))',
         "gt", 0, "0s", "warning", "{{ $labels.host }}: an account was locked after failed logins"),
        ("critical-file-changed", "Critical file changed", LOKI,
         'sum by (host) (count_over_time({job="audit"} |= "type=SYSCALL" |~ `key="(identity|sudoers|sshd)"` [5m]))',
         "gt", 0, "0s", "info", "{{ $labels.host }}: users, sudoers or sshd config changed"),
        ("waf-attack", "WAF attack", LOKI, 'sum(count_over_time({job="journal", ident="crowdsec"} |= "alert :" [5m]))',
         "gt", 5, "0s", "warning", "The WAF blocked {{ $values.A.Value }} requests in 5 min"),
        ("oom-kill", "Out of memory kill", LOKI,
         'sum by (host) (count_over_time({job="journal", ident="kernel"} |= "Out of memory: Killed process" [5m]))',
         "gt", 0, "0s", "warning", "{{ $labels.host }}: the kernel killed a process (out of memory)"),
    ],
    "Cloudflare": [
        ("cloudflare-tunnel-unhealthy", "Cloudflare tunnel unhealthy", CF,
         cf("/cfd_tunnel?is_deleted=false", '$count(result[status != "healthy"])'),
         "gt", 0, "5m", "critical", "The Cloudflare tunnel is not healthy: WARP clients can't reach the homelab"),
        # Leaves out Cloudflare's own automatic changes and the TXT records Traefik creates to renew certificates.
        ("cloudflare-config-changed", "Cloudflare configuration changed", CF,
         cf("/audit_logs?since=${__from:date:iso}&per_page=1000",
            '$count(result[actor.type != "system" and $not($contains($string(newValueJson.name), "_acme-challenge"))])'),
         "gt", 0, "0s", "info", "{{ $values.A.Value }} change(s) to the Cloudflare account in the last 10 minutes (Cloudflare dashboard in Grafana)"),
    ],
}

def rule(uid, title, ds, expr, op, thr, for_, sev, summary):
    if isinstance(expr, dict):
        query = {"refId": "A", **expr}
    else:
        query = {"refId": "A", "expr": expr}
        query.update({"instant": True} if ds == PROM else {"queryType": "instant"})
    return {
        "uid": uid, "title": title, "condition": "C",
        "data": [
            {"refId": "A", "datasourceUid": ds, "relativeTimeRange": {"from": 600, "to": 0}, "model": query},
            {"refId": "C", "datasourceUid": "__expr__",
             "model": {"refId": "C", "type": "threshold", "expression": "A",
                       "conditions": [{"evaluator": {"type": op, "params": [thr]}}]}},
        ],
        # Count queries return nothing when all is well: that is OK, not "no data".
        "noDataState": "OK", "execErrState": "Error", "for": for_,
        "labels": {"severity": sev}, "annotations": {"summary": summary},
    }

out = {"apiVersion": 1, "groups": [
    {"orgId": 1, "name": g, "folder": "Alerts", "interval": "1m", "rules": [rule(*r) for r in rs]}
    for g, rs in RULES.items()]}
path = pathlib.Path(__file__).parent / "provisioning/alerting/rules.yaml"
path.write_text("# Generated by gen-alerts.py, do not edit by hand.\n" + yaml.safe_dump(out, sort_keys=False, width=200))
print(f"{sum(len(r) for r in RULES.values())} rules -> {path}")
