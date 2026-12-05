#!/usr/bin/env python3
"""Generates the Grafana dashboards (SIEM + Traefik) as JSON. Edit here, run, commit the JSON.
   python3 observability/grafana/gen-dashboards.py [dump]   # 'dump' prints every query (for checking against Loki)
LogQL regexes use backtick strings so no escaping is needed."""
import json, os, sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboards")
DS = {"type": "loki", "uid": "loki"}
H = 'host=~"$host"'
RED, ORANGE, YELLOW, GREEN, BLUE, PURPLE, TEAL = "#F2495C", "#FF9830", "#FADE2A", "#73BF69", "#5794F2", "#B877D9", "#3FC1C9"

_id = [0]
def nid():
    _id[0] += 1
    return _id[0]

def q(expr, legend=None, instant=False):
    t = {"expr": expr, "queryType": "instant" if instant else "range"}
    if legend:
        t["legendFormat"] = legend
    return t

def base(title, typ, x, y, w, h, targets, desc=""):
    return {"id": nid(), "title": title, "type": typ, "datasource": DS, "description": desc,
            "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "targets": [dict(refId=chr(65 + i), datasource=DS, **t) for i, t in enumerate(targets)]}

def row(title, y):
    return {"id": nid(), "type": "row", "title": title, "collapsed": False, "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}

def kpi(title, x, y, w, expr, color, desc="", bad=None, unit="short"):
    """Big number with sparkline. bad: value from which it turns red."""
    steps = [{"color": color, "value": None}]
    if bad is not None:
        steps.append({"color": RED, "value": bad})
    p = base(title, "stat", x, y, w, 4, [q(expr)], desc)
    p["options"] = {"reduceOptions": {"calcs": ["sum"], "fields": ""}, "colorMode": "background_solid" if bad is not None else "value",
                    "graphMode": "area", "textMode": "value", "justifyMode": "center", "wideLayout": True}
    p["fieldConfig"] = {"defaults": {"unit": unit, "noValue": "0", "color": {"mode": "thresholds"},
                                     "thresholds": {"mode": "absolute", "steps": steps}}, "overrides": []}
    return p

def kpi_last(title, x, y, w, expr, color, unit, desc="", bad=None):
    p = kpi(title, x, y, w, expr, color, desc, bad, unit)
    p["options"]["reduceOptions"]["calcs"] = ["mean"]
    p["fieldConfig"]["defaults"]["decimals"] = 1
    return p

def bars(title, x, y, w, h, targets, colors=None, desc="", stack=True, unit="short", draw="bars"):
    p = base(title, "timeseries", x, y, w, h, targets, desc)
    p["options"] = {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                    "tooltip": {"mode": "multi", "sort": "desc"}}
    p["fieldConfig"] = {"defaults": {"unit": unit, "color": {"mode": "palette-classic"},
                                     "custom": {"drawStyle": draw, "fillOpacity": 80 if draw == "bars" else 25, "lineWidth": 1 if draw == "bars" else 2,
                                                "gradientMode": "opacity" if draw != "bars" else "none",
                                                "stacking": {"mode": "normal" if stack else "none"}, "barAlignment": 0, "showPoints": "never"}},
                        "overrides": [{"matcher": {"id": "byName", "options": n}, "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": c}}]}
                                      for n, c in (colors or {}).items()]}
    return p

def donut(title, x, y, w, h, targets, colors=None, desc=""):
    p = base(title, "piechart", x, y, w, h, targets, desc)
    p["options"] = {"pieType": "donut", "reduceOptions": {"calcs": ["sum"], "fields": "", "values": False},
                    "legend": {"displayMode": "table", "placement": "right", "showLegend": True, "values": ["value", "percent"]},
                    "displayLabels": []}
    p["fieldConfig"] = {"defaults": {"unit": "short", "color": {"mode": "palette-classic"}},
                        "overrides": [{"matcher": {"id": "byName", "options": n}, "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": c}}]}
                                      for n, c in (colors or {}).items()]}
    return p

def top(title, x, y, w, h, expr, legend, color, desc="", unit="short"):
    """Horizontal ranking (bar gauge) from an instant topk query."""
    p = base(title, "bargauge", x, y, w, h, [q(expr, legend, instant=True)], desc)
    p["options"] = {"orientation": "horizontal", "displayMode": "gradient", "valueMode": "color", "namePlacement": "top",
                    "showUnfilled": True, "sizing": "manual", "minVizHeight": 14, "maxVizHeight": 22,
                    "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}}
    p["fieldConfig"] = {"defaults": {"unit": unit, "min": 0, "noValue": "No events",
                                     "color": {"mode": "continuous-BlYlRd"} if color == "heat" else {"mode": "fixed", "fixedColor": color}},
                        "overrides": []}
    return p

def logs(title, x, y, w, h, targets, desc=""):
    p = base(title, "logs", x, y, w, h, targets, desc)
    p["options"] = {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending", "enableLogDetails": True,
                    "dedupStrategy": "none", "prettifyLogMessage": False, "showLabels": False}
    return p

def dashboard(uid, title, panels, hostvar=True, links=()):
    tv = []
    if hostvar:
        tv.append({"name": "host", "label": "Host", "type": "query", "datasource": DS,
                   "query": {"label": "host", "stream": "", "type": 1, "refId": "LokiVariableQueryEditor-VariableQuery"},
                   "definition": "label_values(host)", "multi": True, "includeAll": True, "allValue": ".+",
                   "current": {"text": "All", "value": "$__all"}, "refresh": 2, "sort": 1})
    return {"uid": uid, "title": title, "tags": ["homelab", "siem"], "timezone": "browser", "schemaVersion": 41, "version": 1,
            "time": {"from": "now-24h", "to": "now"}, "refresh": "1m", "editable": False, "graphTooltip": 1,
            "links": [{"title": t, "url": u, "type": "link", "icon": "dashboard", "targetBlank": False} for t, u in links],
            "templating": {"list": tv}, "panels": panels}

def cnt(sel, by=None, rng="$__interval"):
    return f"sum{f' by ({by})' if by else ''}(count_over_time({sel} [{rng}]))"

# --------------------------------------------------------------------------- SIEM
J = '{job="journal", %s, ident="%s"}'
AUTH_OK = (J % (H, "sshd-session")) + r' |~ `^Accepted \S+ for`'
AUTH_FAIL = (J % (H, "sshd-session")) + r' |~ `^(Failed \S+ for|Invalid user)`'
SUDO = (J % (H, "sudo")) + ' |= "COMMAND="'
FW = (J % (H, "kernel")) + r' |= "UFW BLOCK" !~ `DST=(224\.|239\.|255\.255|ff0)`'
WAF = (J % (H, "crowdsec")) + ' |= "alert :"'
CHG = '{job="audit", %s} |= "type=SYSCALL" |~ `key="(identity|sudoers|sshd)"`' % H
LOCK = '{job="audit", %s} |~ `type=(ANOM_LOGIN_FAILURES|RESP_ACCT_LOCK)`' % H
PKG = r'{job="dpkg", %s} |~ `^\S+ \S+ (install|upgrade|remove|purge) `' % H
SYSERR = '{job="journal", %s} |~ `(Failed with result|Out of memory: Killed process|segfault at|Kernel panic)`' % H

CATS = [("SSH logins", AUTH_OK, GREEN), ("Failed SSH", AUTH_FAIL, RED), ("WAF blocks", WAF, ORANGE),
        ("Firewall", FW, PURPLE), ("sudo", SUDO, BLUE), ("Critical changes", CHG, YELLOW)]

RX_OK = r'| regexp `Accepted (?P<method>\S+) for (?P<user>\S+) from (?P<src>\S+) port \d+ \S+(: (?P<key>.*))?`'
RX_FAIL = r'| regexp `(?:for|user) (?:invalid user )?(?P<user>\S+) from (?P<src>\S+)`'
RX_SUDO = r'| regexp `^(?P<user>\S+) :.*USER=(?P<as>\S+) ; COMMAND=(?P<cmd>\S+)(?P<args>.*)$`'
RX_FW = r'| regexp `IN=(?P<in>\S*) .*SRC=(?P<src>\S+) DST=(?P<dst>\S+).*PROTO=(?P<proto>\S+)( SPT=\S+ DPT=(?P<dpt>\d+))?`'
RX_WAF = r'| regexp `alert : (?:anomaly score block: )?(?P<attack>[^:,]+).* by ip (?P<ip>\S+)`'
RX_CHG = r'| regexp `key="(?P<key>[^"]+)"` | regexp `exe="(?P<exe>[^"]+)"` | regexp `AUID="(?P<auid>[^"]*)"`'
RX_PKG = r'| regexp `^\S+ \S+ (?P<action>\S+) (?P<pkg>\S+) (?P<old>\S+) (?P<new>\S+)`'

sec = []
y = 0
sec.append(row("Overview", y)); y += 1
sec += [
    kpi("SSH logins", 0, y, 3, cnt(AUTH_OK), GREEN, "Includes your laptop and automation."),
    kpi("Failed SSH logins", 3, y, 3, cnt(AUTH_FAIL), GREEN, "Rejected keys and unknown users.", bad=1),
    kpi("WAF blocks", 6, y, 3, cnt(WAF), GREEN, "OWASP CRS and virtual patching on trek and opengym.", bad=1),
    kpi("Firewall blocks", 9, y, 3, cnt(FW), PURPLE, "UFW, multicast excluded."),
    kpi("sudo commands", 12, y, 3, cnt(SUDO), BLUE),
    kpi("Critical file changes", 15, y, 3, cnt(CHG), GREEN, "Writes to passwd, shadow, group, sudoers or sshd_config (auditd).", bad=1),
    kpi("Account lockouts", 18, y, 3, cnt(LOCK), GREEN, "pam_faillock. Normally 0, because SSH is key-only and sudo asks for no password.", bad=1),
    kpi("System errors", 21, y, 3, cnt(SYSERR), GREEN, "Failed units, OOM kills, segfaults.", bad=1),
]
y += 4
sec.append(bars("Security events", 0, y, 16, 9, [q(cnt(s), n) for n, s, _ in CATS],
                {n: c for n, _, c in CATS}))
sec.append(donut("By category", 16, y, 8, 9, [q(cnt(s, rng="$__range"), n, instant=True) for n, s, _ in CATS],
                 {n: c for n, _, c in CATS}))
y += 9
sec.append(logs("Notable events", 0, y, 24, 9, [
    q(AUTH_FAIL + RX_FAIL + ' | line_format `Failed SSH  {{.host}}  user {{.user}} from {{.src}}`'),
    q(WAF + RX_WAF + ' | line_format `WAF block  {{.host}}  {{.attack}} from {{.ip}}`'),
    q(LOCK + ' | line_format `Account lockout  {{.host}}  {{__line__}}`'),
    q(CHG + RX_CHG + ' | line_format `Critical change  {{.host}}  {{.key}} by {{.auid}} via {{.exe}}`'),
    q(SYSERR + ' | line_format `System error  {{.host}}  {{__line__}}`'),
]))
y += 9

sec.append(row("Authentication", y)); y += 1
sec += [
    top("Logins by user and source", 0, y, 8, 9, f"topk(10, {cnt(AUTH_OK + RX_OK, 'user, src', '$__range')})", "{{user}} ← {{src}}", GREEN),
    top("Failed login sources", 8, y, 8, 9, f"topk(10, {cnt(AUTH_FAIL + RX_FAIL, 'src, user', '$__range')})", "{{src}} → {{user}}", "heat"),
    top("Logins by server", 16, y, 8, 9, f"topk(10, {cnt(AUTH_OK, 'host', '$__range')})", "{{host}}", TEAL),
]
y += 9
sec.append(logs("Recent logins", 0, y, 24, 7, [
    q(AUTH_OK + RX_OK + ' | line_format `{{.host}}  {{.user}} from {{.src}}  {{.method}} {{.key}}`')]))
y += 7

sec.append(row("Privilege use", y)); y += 1
sec += [
    top("Top sudo programs", 0, y, 8, 9, f"topk(12, {cnt(SUDO + RX_SUDO + ' | cmd != \"\"', 'cmd', '$__range')})", "{{cmd}}", BLUE),
    bars("sudo by server", 8, y, 16, 9, [q(cnt(SUDO, "host"), "{{host}}")]),
]
y += 9
sec.append(logs("Recent sudo commands", 0, y, 24, 7, [
    q(SUDO + RX_SUDO + ' | line_format `{{.host}}  {{.user}} → {{.as}}:  {{.cmd}}{{.args}}`')]))
y += 7

sec.append(row("Network", y)); y += 1
sec += [
    top("Firewall: blocked sources", 0, y, 6, 9, f"topk(10, {cnt(FW + RX_FW, 'src', '$__range')})", "{{src}}", PURPLE),
    top("Firewall: target ports", 6, y, 6, 9, f"topk(10, {cnt(FW + RX_FW, 'proto, dpt', '$__range')})", "{{proto}}/{{dpt}}", PURPLE),
    top("WAF: attack types", 12, y, 6, 9, f"topk(10, {cnt(WAF + RX_WAF, 'attack', '$__range')})", "{{attack}}", ORANGE),
    top("WAF: attacking IPs", 18, y, 6, 9, f"topk(10, {cnt(WAF + RX_WAF, 'ip', '$__range')})", "{{ip}}", "heat"),
]
y += 9
sec.append(bars("Firewall blocks by server", 0, y, 12, 8, [q(cnt(FW, "host"), "{{host}}")]))
sec.append(logs("WAF blocks", 12, y, 12, 8, [q(WAF + RX_WAF + ' | line_format `{{.attack}} from {{.ip}}`')]))
y += 8

sec.append(row("System changes", y)); y += 1
sec += [
    logs("Critical file changes", 0, y, 8, 9, [q(CHG + RX_CHG + ' | line_format `{{.host}}  {{.key}} by {{.auid}} via {{.exe}}`')]),
    logs("Package changes", 8, y, 8, 9, [q(PKG + RX_PKG + ' | line_format `{{.host}}  {{.action}} {{.pkg}}  {{.old}} → {{.new}}`')]),
    logs("Service failures and OOM", 16, y, 8, 9, [q(SYSERR + ' | line_format `{{.host}}  {{__line__}}`')]),
]

# --------------------------------------------------------------------------- Traefik
T = '{job="traefik", host="hermes"}'
JT = T + ' | json router="RouterName", status="DownstreamStatus", client="ClientHost", d="Duration", method="RequestMethod", addr="RequestAddr", path="RequestPath"'
NOINT = ' | router!=""'   # drops requests no router matched
tr = []
y = 0
tr.append(row("Overview", y)); y += 1
tr += [
    kpi("Requests", 0, y, 4, cnt(T), BLUE),
    kpi_last("5xx rate", 4, y, 4, f'100 * sum(count_over_time({JT} | status=~"5.." [$__interval])) / sum(count_over_time({T} [$__interval]))', GREEN, "percent", bad=5),
    kpi_last("4xx rate", 8, y, 4, f'100 * sum(count_over_time({JT} | status=~"4.." [$__interval])) / sum(count_over_time({T} [$__interval]))', YELLOW, "percent"),
    kpi_last("p95 latency", 12, y, 4, f"quantile_over_time(0.95, {JT} | unwrap d [$__interval]) by () / 1e9", TEAL, "s"),
    kpi("WAF blocks", 16, y, 4, cnt('{job="journal", host="hermes", ident="crowdsec"} |= "alert :"'), GREEN, bad=1),
    kpi("Rejected (403)", 20, y, 4, cnt(JT + ' | status="403"'), YELLOW, "LAN and lab allow-lists, and the WAF."),
]
y += 4
tr.append(bars("Requests by service", 0, y, 16, 9, [q(cnt(JT + NOINT, "router"), "{{router}}")], draw="line"))
tr.append(donut("Status codes", 16, y, 8, 9, [q(f"sum by (class) (count_over_time({JT} | status != \"0\" | label_format class=`{{{{ substr 0 1 .status }}}}xx` [$__range]))", "{{class}}", instant=True)],
                {"2xx": GREEN, "3xx": BLUE, "4xx": YELLOW, "5xx": RED}))
y += 9
tr += [
    bars("p95 latency by service", 0, y, 12, 8, [q(f"quantile_over_time(0.95, {JT}{NOINT} | unwrap d [$__interval]) by (router) / 1e9", "{{router}}")], unit="s", stack=False, draw="line"),
    top("Busiest services", 12, y, 6, 8, f"topk(10, {cnt(JT + NOINT, 'router', '$__range')})", "{{router}}", BLUE),
    top("Top clients", 18, y, 6, 8, f"topk(10, {cnt(JT, 'client', '$__range')})", "{{client}}", TEAL),
]
y += 8
tr += [
    top("Most failing paths", 0, y, 12, 8, f'topk(10, {cnt(JT + " | status >= 400", "addr, path, status", "$__range")})', "{{status}}  {{addr}}{{path}}", "heat"),
    top("Slowest services", 12, y, 12, 8, f"topk(10, avg_over_time({JT}{NOINT} | unwrap d [$__range]) by (router) / 1e9)", "{{router}}", ORANGE, unit="s"),
]
y += 8
tr.append(logs("Errors and rejections", 0, y, 24, 9, [q(JT + ' | status >= 400 | line_format `{{.status}}  {{.client}}  {{.method}} {{.addr}}{{.path}}  ({{.router}})`')]))

LINKS_SIEM = [("Proxy and WAF", "/d/homelab-traefik"), ("Homepage", "https://home.hectortoral.com")]
LINKS_TR = [("SIEM", "/d/homelab-siem"), ("Homepage", "https://home.hectortoral.com")]
dashes = {"siem.json": dashboard("homelab-siem", "SIEM", sec, links=LINKS_SIEM),
          "traefik.json": dashboard("homelab-traefik", "Proxy and WAF", tr, hostvar=False, links=LINKS_TR)}
for name, d in dashes.items():
    json.dump(d, open(os.path.join(OUT, name), "w"), indent=1, ensure_ascii=False)

if len(sys.argv) > 1:
    for name, d in dashes.items():
        for p in d["panels"]:
            for t in p.get("targets", []):
                print(json.dumps({"d": name, "p": p["title"], "type": p["type"], "instant": t.get("queryType") == "instant", "expr": t["expr"]}, ensure_ascii=False))
