import json, sys
OUT = __import__("os").path.dirname(__file__) + "/dashboards/"
DS = {"type": "loki", "uid": "loki"}
H = 'host=~"$host"'

def panel(id, title, typ, x, y, w, h, targets, **extra):
    p = {"id": id, "title": title, "type": typ, "datasource": DS,
         "gridPos": {"x": x, "y": y, "w": w, "h": h},
         "targets": [dict(refId=chr(65 + i), datasource=DS, **t) for i, t in enumerate(targets)]}
    p.update(extra); return p

def q(expr, legend=None, instant=False):
    t = {"expr": expr, "queryType": "instant" if instant else "range"}
    if legend: t["legendFormat"] = legend
    return t

def logs(id, title, x, y, w, h, expr, desc=None):
    return panel(id, title, "logs", x, y, w, h, [q(expr)], description=desc or "",
                 options={"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending", "enableLogDetails": True})

def stat(id, title, x, y, w, h, expr, desc="", red_from=None):
    steps = [{"color": "green", "value": None}]
    if red_from is not None: steps.append({"color": "red", "value": red_from})
    return panel(id, title, "stat", x, y, w, h, [q(expr, instant=True)], description=desc,
                 options={"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "value", "graphMode": "none"},
                 fieldConfig={"defaults": {"unit": "short", "noValue": "0", "thresholds": {"mode": "absolute", "steps": steps}}, "overrides": []})

def ts(id, title, x, y, w, h, targets, unit="short", desc="", stack=True):
    return panel(id, title, "timeseries", x, y, w, h, targets, description=desc,
                 fieldConfig={"defaults": {"unit": unit, "custom": {"drawStyle": "bars" if stack else "line", "fillOpacity": 60 if stack else 10,
                              "stacking": {"mode": "normal" if stack else "none"}}}, "overrides": []})

def table(id, title, x, y, w, h, expr, labelcol):
    return panel(id, title, "table", x, y, w, h, [q(expr, instant=True)],
                 transformations=[{"id": "reduce", "options": {"labelsToFields": True, "reducers": ["lastNotNull"]}},
                                  {"id": "organize", "options": {"excludeByName": {"Field": True}, "renameByName": {"Last *": "requests", "Last": "requests"}}},
                                  {"id": "sortBy", "options": {"sort": [{"field": "requests", "desc": True}]}}])

def dashboard(uid, title, panels, hostvar=True):
    tv = []
    if hostvar:
        tv.append({"name": "host", "label": "Host", "type": "query", "datasource": DS,
                   "query": {"label": "host", "stream": "", "type": 1, "refId": "LokiVariableQueryEditor-VariableQuery"},
                   "definition": "label_values(host)", "multi": True, "includeAll": True, "allValue": ".+",
                   "current": {"text": "All", "value": "$__all"}, "refresh": 2, "sort": 1})
    return {"uid": uid, "title": title, "tags": ["homelab"], "timezone": "browser", "schemaVersion": 41, "version": 1,
            "time": {"from": "now-24h", "to": "now"}, "refresh": "1m", "editable": False,
            "templating": {"list": tv}, "panels": panels}

# ---------------- Security
SSH = '{job="journal", ident="sshd-session", %s}' % H
ACCEPT = SSH + ' |~ "^Accepted (publickey|password|keyboard-interactive)"'
FAIL = SSH + ' |~ "^(Failed \\\\S+ for|Invalid user|Connection closed by (authenticating|invalid) user)"'
SUDO = '{job="journal", ident="sudo", %s} |= "COMMAND="' % H
LOCK = ('{job="audit", %s} |~ "type=(ANOM_LOGIN_FAILURES|RESP_ACCT_LOCK|ANOM_MAX_FAILED)|op=PAM:authentication.*res=failed"' % H)
AUDIT = '{job="audit", %s} |= "type=SYSCALL" |~ "key=\\"(identity|sudoers|sshd)\\""' % H
UFW = '{job="journal", ident="kernel", %s} |= "UFW BLOCK" !~ "DST=(224\\\\.|239\\\\.|255\\\\.255|ff0)"' % H  # multicast noise (router IGMP) dropped

sec = [
  stat(1, "SSH sign-ins", 0, 0, 4, 4, 'sum(count_over_time(%s [$__range]))' % ACCEPT, "Successful SSH logins in the selected range (your own and automation included)."),
  stat(2, "SSH failures", 4, 0, 4, 4, 'sum(count_over_time(%s [$__range]))' % FAIL, "Rejected keys, unknown users, connections dropped before auth.", red_from=1),
  stat(3, "sudo commands", 8, 0, 4, 4, 'sum(count_over_time(%s [$__range]))' % SUDO),
  stat(4, "Password failures / lockouts", 12, 0, 4, 4, 'sum(count_over_time(%s [$__range]))' % LOCK,
       "pam_faillock: 5 bad passwords lock an account for 15 min. Normally 0: SSH is key-only and sudo is NOPASSWD, so PAM password auth is almost never used.", red_from=1),
  stat(5, "Account / sudoers / sshd changes", 16, 0, 4, 4, 'sum(count_over_time(%s [$__range]))' % AUDIT, "auditd writes to passwd, shadow, group, sudoers, sshd_config.", red_from=1),
  stat(6, "Firewall blocks", 20, 0, 4, 4, 'sum(count_over_time(%s [$__range]))' % UFW, "UFW BLOCK (logging: low, rate-limited), multicast excluded."),
  ts(7, "SSH sign-ins and failures by host", 0, 4, 12, 8, [
      q('sum by (host) (count_over_time(%s [$__interval]))' % ACCEPT, "ok {{host}}"),
      q('sum by (host) (count_over_time(%s [$__interval]))' % FAIL, "failed {{host}}")]),
  ts(8, "sudo by host", 12, 4, 12, 8, [q('sum by (host) (count_over_time(%s [$__interval]))' % SUDO, "{{host}}")]),
  logs(9, "Last SSH sign-ins (user, source, key fingerprint)", 0, 12, 12, 10,
       ACCEPT + ' | regexp "Accepted (?P<method>\\\\S+) for (?P<user>\\\\S+) from (?P<src>\\\\S+) port \\\\d+ \\\\S+(: (?P<key>.*))?" | line_format "{{.host}}  {{.user}} from {{.src}}  {{.method}} {{.key}}"'),
  logs(10, "SSH failures", 12, 12, 12, 10, FAIL + ' | line_format "{{.host}}  {{__line__}}"'),
  logs(11, "sudo commands", 0, 22, 12, 10,
       SUDO + ' | regexp "^(?P<user>\\\\S+) :.*USER=(?P<as>\\\\S+) ; COMMAND=(?P<cmd>.*)$" | line_format "{{.host}}  {{.user}} -> {{.as}}: {{.cmd}}"'),
  logs(12, "Account / sudoers / sshd changes (auditd)", 12, 22, 12, 10,
       AUDIT + ' | regexp "key=\\"(?P<key>[^\\"]+)\\"" | regexp "exe=\\"(?P<exe>[^\\"]+)\\"" | regexp "AUID=\\"(?P<auid>[^\\"]*)\\"" | line_format "{{.host}}  [{{.key}}] by {{.auid}} via {{.exe}}"'),
  logs(13, "Password failures / lockouts", 0, 32, 12, 8, LOCK + ' | line_format "{{.host}}  {{__line__}}"'),
  logs(14, "Firewall blocks", 12, 32, 12, 8,
       UFW + ' | regexp "IN=(?P<in>\\\\S*) .*SRC=(?P<src>\\\\S+) DST=(?P<dst>\\\\S+).*PROTO=(?P<proto>\\\\S+)( SPT=\\\\S+ DPT=(?P<dpt>\\\\d+))?" | line_format "{{.host}}  {{.in}} {{.src}} -> {{.dst}} {{.proto}}/{{.dpt}}"'),
]

# ---------------- Traefik
T = '{job="traefik", host="hermes"}'
J = T + ' | json router="RouterName", status="DownstreamStatus", client="ClientHost", d="Duration", method="RequestMethod", addr="RequestAddr", path="RequestPath"'
tr = [
  stat(1, "Requests", 0, 0, 6, 4, 'sum(count_over_time(%s [$__range]))' % T),
  stat(2, "4xx", 6, 0, 6, 4, 'sum(count_over_time(%s | status=~"4.." [$__range]))' % J, "403 = blocked by the LAN/lab allow-lists."),
  stat(3, "5xx", 12, 0, 6, 4, 'sum(count_over_time(%s | status=~"5.." [$__range]))' % J, red_from=1),
  stat(4, "Clients", 18, 0, 6, 4, 'count(sum by (client) (count_over_time(%s [$__range])))' % J),
  ts(5, "Requests by service", 0, 4, 12, 8, [q('sum by (router) (count_over_time(%s [$__interval]))' % J, "{{router}}")]),
  ts(6, "Responses by status", 12, 4, 12, 8, [q('sum by (status) (count_over_time(%s [$__interval]))' % J, "{{status}}")]),
  ts(7, "p95 latency by service", 0, 12, 12, 8,
     [q('quantile_over_time(0.95, %s | unwrap d [$__interval]) by (router) / 1e9' % J, "{{router}}")], unit="s", stack=False),
  table(8, "Top clients", 12, 12, 6, 8, 'topk(15, sum by (client) (count_over_time(%s [$__range])))' % J, "client"),
  table(9, "Top services", 18, 12, 6, 8, 'topk(15, sum by (router) (count_over_time(%s [$__range])))' % J, "router"),
  logs(10, "Errors and blocked requests (4xx/5xx)", 0, 20, 24, 10,
       J + ' | status >= 400 | line_format "{{.status}} {{.client}} {{.method}} {{.addr}}{{.path}} ({{.router}})"'),
]

json.dump(dashboard("homelab-security", "Security: sign-ins, sudo, lockouts", sec), open(OUT + "security.json", "w"), indent=1)
json.dump(dashboard("homelab-traefik", "Traefik proxy", tr, hostvar=False), open(OUT + "traefik.json", "w"), indent=1)

if __name__ == "__main__" and len(sys.argv) > 1:  # dump queries for checking against Loki
    for name, ps in (("security", sec), ("traefik", tr)):
        for p in ps:
            for t in p["targets"]:
                print(json.dumps({"d": name, "p": p["title"], "type": p["type"], "expr": t["expr"]}))
