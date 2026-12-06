#!/usr/bin/env python3
"""Generates every Grafana dashboard (JSON in dashboards/<folder>/). Edit here, run, commit the JSON.
   python3 observability/grafana/gen-dashboards.py [dump]   # 'dump' prints every query as "ds<TAB>expr"
Machines and Traefik reuse panels of community dashboards: community.py writes those to community/.
LogQL regexes use backtick strings so no escaping is needed."""
import json, os, re, sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboards")
PROM, LOKI, TEMPO = ({"type": "prometheus", "uid": "prometheus"}, {"type": "loki", "uid": "loki"},
                     {"type": "tempo", "uid": "tempo"})
RED, ORANGE, YELLOW, GREEN, BLUE, PURPLE, TEAL = "#F2495C", "#FF9830", "#FADE2A", "#73BF69", "#5794F2", "#B877D9", "#3FC1C9"
QUERIES = []

# ----------------------------------------------------------------------------------------- helpers
_id = [0]
def nid():
    _id[0] += 1
    return _id[0]

def P(expr, legend=None, instant=False, table=False):
    QUERIES.append(("prom", expr))
    t = {"expr": expr, "instant": instant, "range": not instant}
    if legend: t["legendFormat"] = legend
    if table: t["format"] = "table"
    return t

def L(expr, legend=None, instant=False):
    QUERIES.append(("loki", expr))
    t = {"expr": expr, "queryType": "instant" if instant else "range"}
    if legend: t["legendFormat"] = legend
    return t

def T(traceql, limit=20):
    QUERIES.append(("tempo", traceql))
    return {"queryType": "traceql", "query": traceql, "limit": limit, "tableType": "traces"}

CF = {"type": "yesoreyeram-infinity-datasource", "uid": "cloudflare"}

def CFQ(url, root, cols=(), gql=None, fmt="table"):
    """Cloudflare API through Infinity. root: path or JSONata into the response. cols: (selector, name, type).
    gql: a GraphQL query POSTed to url. $zone and $account are the dashboard's hidden variables."""
    QUERIES.append(("cloudflare", gql or url))
    return {"type": "json", "source": "url", "parser": "backend", "format": fmt, "url": url, "root_selector": root,
            "columns": [{"selector": c, "text": n, "type": ty} for c, n, ty in cols],
            "url_options": {"method": "POST", "body_type": "graphql", "body_content_type": "application/json",
                            "body_graphql_query": gql} if gql else {"method": "GET"}}

def ds_of(t):
    if "root_selector" in t: return CF
    return TEMPO if "query" in t else (LOKI if "queryType" in t else PROM)

def base(title, typ, x, y, w, h, targets, desc=""):
    return {"id": nid(), "title": title, "type": typ, "datasource": ds_of(targets[0]) if targets else PROM,
            "description": desc, "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "targets": [dict(refId=chr(65 + i), datasource=ds_of(t), **t) for i, t in enumerate(targets)]}

def steps(color, bad=None, warn=None, invert=False):
    """Thresholds: color by default, ORANGE from warn, RED from bad (invert: red/orange below)."""
    if invert:
        s = [{"color": RED, "value": None}]
        if warn is not None: s.append({"color": ORANGE, "value": bad})
        s.append({"color": color, "value": warn if warn is not None else bad})
        return s
    s = [{"color": color, "value": None}]
    if warn is not None: s.append({"color": ORANGE, "value": warn})
    if bad is not None: s.append({"color": RED, "value": bad})
    return s

def stat(title, x, y, w, target, color=GREEN, unit="short", desc="", bad=None, warn=None, invert=False,
         calc="lastNotNull", spark=False, decimals=None, h=4):
    p = base(title, "stat", x, y, w, h, [target], desc)
    p["options"] = {"reduceOptions": {"calcs": [calc], "fields": ""}, "colorMode": "value",
                    "graphMode": "area" if spark else "none", "textMode": "value", "justifyMode": "center", "wideLayout": True}
    d = {"unit": unit, "noValue": "0", "color": {"mode": "thresholds"},
         "thresholds": {"mode": "absolute", "steps": steps(color, bad, warn, invert)}}
    if decimals is not None: d["decimals"] = decimals
    p["fieldConfig"] = {"defaults": d, "overrides": []}
    return p

def series(title, x, y, w, h, targets, unit="short", desc="", stack=False, draw="line", colors=None, legend_right=False, maxv=None):
    p = base(title, "timeseries", x, y, w, h, targets, desc)
    p["options"] = {"legend": {"displayMode": "table" if legend_right else "list", "placement": "right" if legend_right else "bottom",
                               "showLegend": True, **({"calcs": ["lastNotNull", "max"]} if legend_right else {})},
                    "tooltip": {"mode": "multi", "sort": "desc"}}
    d = {"unit": unit, "color": {"mode": "palette-classic"},
         "custom": {"drawStyle": draw, "fillOpacity": 70 if draw == "bars" else 12, "lineWidth": 1 if draw == "bars" else 2,
                    "gradientMode": "none" if draw == "bars" else "opacity", "showPoints": "never",
                    "stacking": {"mode": "normal" if stack else "none"}, "axisSoftMin": 0}}
    if maxv is not None: d["max"] = maxv
    p["fieldConfig"] = {"defaults": d, "overrides": [
        {"matcher": {"id": "byName", "options": n}, "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": c}}]}
        for n, c in (colors or {}).items()]}
    return p

def top(title, x, y, w, h, target, color=BLUE, unit="short", desc="", name=None):
    """Horizontal ranking from an instant topk query, or rows of a Cloudflare table (name: how to label each row)."""
    p = base(title, "bargauge", x, y, w, h, [target], desc)
    p["options"] = {"orientation": "horizontal", "displayMode": "gradient", "valueMode": "color", "namePlacement": "left",
                    "showUnfilled": True, "sizing": "manual", "minVizHeight": 18, "maxVizHeight": 24,
                    "text": {"titleSize": 12, "valueSize": 14},
                    "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": "queryType" in target or name is not None}}
    d = {"displayName": name} if name else {}
    if "queryType" in target:  # Loki instant results arrive as one table, a row per series: one bar per row
        p["transformations"] = [{"id": "sortBy", "options": {"sort": [{"field": "Value #A", "desc": True}]}}]
        # name each row from its label columns (Grafana drops the name when there is a single row)
        d["displayName"] = re.sub(r"\{\{(\w+)\}\}", r"${__data.fields.\1}", target["legendFormat"])
    p["fieldConfig"] = {"defaults": {**d, "unit": unit, "min": 0, "noValue": "None",
                                     "color": {"mode": "continuous-BlYlRd"} if color == "heat" else {"mode": "fixed", "fixedColor": color}},
                        # label columns such as port 3100 stay text, not "3.10 K"
                        "overrides": [{"matcher": {"id": "byType", "options": "string"}, "properties": [{"id": "unit", "value": "string"}]}]}
    return p

def donut(title, x, y, w, h, targets, colors=None, desc="", name=None):
    p = base(title, "piechart", x, y, w, h, targets, desc)
    p["options"] = {"pieType": "donut", "reduceOptions": {"calcs": ["sum"], "fields": "", "values": "queryType" in targets[0] or name is not None},
                    "legend": {"displayMode": "table", "placement": "right", "showLegend": True, "values": ["value", "percent"]},
                    "displayLabels": []}
    p["fieldConfig"] = {"defaults": {"unit": "short", "color": {"mode": "palette-classic"}, **({"displayName": name} if name else {})},
                        "overrides": [{"matcher": {"id": "byName", "options": n}, "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": c}}]}
                                      for n, c in (colors or {}).items()]}
    return p

UPDOWN = [{"type": "value", "options": {"0": {"text": "Down", "color": RED}, "1": {"text": "Up", "color": GREEN}}}]
PUBLIC = [{"type": "value", "options": {"0": {"text": "LAN only", "color": GREEN}, "1": {"text": "Public", "color": RED}}}]

def timeline(title, x, y, w, h, target, desc=""):
    """Up/down history per series (1 = up)."""
    p = base(title, "state-timeline", x, y, w, h, [target], desc)
    p["options"] = {"showValue": "never", "mergeValues": True, "rowHeight": 0.8, "alignValue": "left",
                    "legend": {"showLegend": False}, "tooltip": {"mode": "single"}}
    p["fieldConfig"] = {"defaults": {"color": {"mode": "thresholds"}, "custom": {"fillOpacity": 85, "lineWidth": 0},
                                     "mappings": UPDOWN,
                                     "thresholds": {"mode": "absolute", "steps": [{"color": RED, "value": None}, {"color": GREEN, "value": 1}]}},
                        "overrides": []}
    return p

def table(title, x, y, w, h, cols, key, desc="", sort=None, extra_keys=()):
    """One row per `key` label, one column per instant query. cols: (name, expr, unit, cell, thresholds|None, mappings|None)."""
    p = base(title, "table", x, y, w, h, [P(e, instant=True, table=True) for _, e, *_ in cols], desc)
    rename = {f"Value #{chr(65 + i)}": c[0] for i, c in enumerate(cols)}
    if len(cols) == 1: rename["Value"] = cols[0][0]  # a single query's column has no #A suffix
    order = {key: 0, **{k: i + 1 for i, k in enumerate(extra_keys)}}
    order.update({c[0]: len(order) + i for i, c in enumerate(cols)})
    p["transformations"] = [{"id": "merge", "options": {}},
                            {"id": "organize", "options": {"excludeByName": {"Time": True}, "renameByName": rename, "indexByName": order}}]
    p["options"] = {"showHeader": True, "cellHeight": "sm", "footer": {"show": False},
                    "sortBy": [{"displayName": sort[0], "desc": sort[1]}] if sort else []}
    ov = []
    for name, _, unit, cell, th, maps in cols:
        props = [{"id": "unit", "value": unit}, {"id": "custom.cellOptions", "value": cell if th or maps else {"type": "auto"}}]
        if unit == "percentunit":  # else gauges scale against the biggest number in the table (uptime seconds)
            props += [{"id": "min", "value": 0}, {"id": "max", "value": 1}]
        if th:
            props += [{"id": "thresholds", "value": {"mode": "absolute", "steps": th}}, {"id": "color", "value": {"mode": "thresholds"}}]
        if maps: props.append({"id": "mappings", "value": maps})
        ov.append({"matcher": {"id": "byName", "options": name}, "properties": props})
    p["fieldConfig"] = {"defaults": {"custom": {"align": "auto", "filterable": False}}, "overrides": ov}
    return p

def logs(title, x, y, w, h, targets, desc=""):
    p = base(title, "logs", x, y, w, h, targets, desc)
    p["options"] = {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending", "enableLogDetails": True,
                    "dedupStrategy": "none", "prettifyLogMessage": False, "showLabels": False}
    return p

def traces(title, x, y, w, h, traceql, desc=""):
    p = base(title, "table", x, y, w, h, [T(traceql)], desc)
    p["options"] = {"showHeader": True, "cellHeight": "sm", "footer": {"show": False}}
    # every span here comes from Traefik: hide the Service column so Duration fits
    p["fieldConfig"] = {"defaults": {}, "overrides": [
        {"matcher": {"id": "byName", "options": "traceService"}, "properties": [{"id": "custom.hidden", "value": True}]},
        {"matcher": {"id": "byName", "options": "traceID"}, "properties": [{"id": "custom.width", "value": 150}]}]}
    return p

def rows(title, x, y, w, h, target, order, desc=""):
    """Table of API rows, columns in `order`, newest first."""
    p = base(title, "table", x, y, w, h, [target], desc)
    p["transformations"] = [{"id": "organize", "options": {"indexByName": {c: i for i, c in enumerate(order)}}}]
    p["options"] = {"showHeader": True, "cellHeight": "sm", "footer": {"show": False}, "sortBy": [{"displayName": order[0], "desc": True}]}
    p["fieldConfig"] = {"defaults": {"custom": {"align": "auto", "filterable": False}}, "overrides": []}
    return p

COLOR_TEXT = {"type": "color-text"}
GAUGE = {"type": "gauge", "mode": "basic", "valueDisplayMode": "text"}

def var(name, label, ds, query):
    q = ({"query": query, "refId": "PrometheusVariableQueryEditor-VariableQuery", "qryType": 1} if ds is PROM else
         {"label": query, "stream": "", "type": 1, "refId": "LokiVariableQueryEditor-VariableQuery"})
    return {"name": name, "label": label, "type": "query", "datasource": ds, "query": q,
            "definition": query, "multi": True, "includeAll": True, "allValue": ".+",
            "current": {"text": "All", "value": "$__all"}, "refresh": 2, "sort": 1}

HOST_PROM = var("host", "Board", PROM, "label_values(node_uname_info, host)")
HOST_LOKI = var("host", "Board", LOKI, "host")

ALL = []
def dashboard(uid, title, panels, variables=(), time="now-24h", desc="", links=(), refresh="1m", folder="Services", schema=41):
    # schema: the oldest schemaVersion among reused community panels, so Grafana migrates them on load.
    ALL.append({"folder": folder, "uid": uid, "title": title, "description": desc, "tags": ["homelab"], "timezone": "browser", "schemaVersion": schema,
                "version": 1, "time": {"from": time, "to": "now"}, "refresh": refresh, "editable": False, "graphTooltip": 1,
                "links": [{"title": "Dashboards", "type": "dashboards", "tags": ["homelab"], "asDropdown": True, "includeVars": False,
                           "keepTime": True, "icon": "external link", "targetBlank": False}] +
                         [{"title": t, "url": u, "type": "link", "icon": "dashboard", "keepTime": True, "targetBlank": False} for t, u in links],
                "templating": {"list": list(variables)}, "panels": panels})

def cnt(sel, by=None, rng="$__auto"):
    return f"sum{f' by ({by})' if by else ''}(count_over_time({sel} [{rng}]))"

H = 'host=~"$host"'

# Reusing panels of community dashboards (community/*.json, made by community.py).
SRC = os.path.join(os.path.dirname(OUT), "community")

def src(name):
    with open(os.path.join(SRC, f"community-{name}.json")) as fh:
        return json.load(fh)

def subst(o, pairs):
    """Replace substrings in every string of a JSON value."""
    if isinstance(o, dict): return {k: subst(v, pairs) for k, v in o.items()}
    if isinstance(o, list): return [subst(v, pairs) for v in o]
    if isinstance(o, str):
        for a, b in pairs: o = o.replace(a, b)
    return o

def sc(t):
    """Sentence case for community titles: "Memory Details" -> "Memory details"; CPU, MLocked, $vars stay."""
    w = t.split(" ")
    return " ".join(w[:1] + [x.lower() if x[:1].isupper() and x[1:].islower() else x for x in w[1:]])

def reid(ps):
    """Fresh ids (panel ids must be unique in a dashboard), sentence-case titles."""
    for p in ps:
        p["id"] = nid()
        if p.get("title"): p["title"] = sc(p["title"])
        reid(p.get("panels", []))
    return ps

def place(ps, y):
    """Move a block of panels so it starts at y, keeping its layout. Returns the first free y after it."""
    top = min(p["gridPos"]["y"] for p in ps)
    for p in ps: p["gridPos"]["y"] += y - top
    return max(p["gridPos"]["y"] + p["gridPos"]["h"] for p in ps)

def section(title, ps, y, collapsed=False):
    """A row followed by its panels (inside it when collapsed). Returns (panels, next free y)."""
    r = {"id": nid(), "type": "row", "title": title, "collapsed": collapsed, "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}
    end = place(ps, y + 1)
    if collapsed:
        r["panels"] = ps
        return [r], y + 1
    return [r] + ps, end

def alerts(title, x, y, w, h):
    return {"id": nid(), "type": "alertlist", "title": title, "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "options": {"viewMode": "list", "groupMode": "default", "groupBy": [], "maxItems": 20, "sortOrder": 1,
                        "dashboardAlerts": False, "alertName": "", "alertInstanceLabelFilter": "", "folder": None,
                        "stateFilter": {"firing": True, "pending": True, "noData": True, "error": True, "normal": False},
                        "showInstances": True}}

# ----------------------------------------------------------------------------------------- Services
# Every service at a glance, then the one picked in Service in depth: checks, Traefik traffic, containers and
# logs. Each service check carries its compose project and Traefik router (alloy/hermes.alloy), which join them.
UP = 'probe_success{check="up", project!=""}'  # checks recorded before the project label existed would be duplicate table rows
SV = 'service="$service"'
RT = 'service="$router"'
CP = 'container_label_com_docker_compose_project="$project", name!=""'
REQ_S = f'traefik_service_requests_total{{{RT}}}'
TJS = '{job="traefik"} | json | ServiceName = "$router"'
p = [
    stat("Services up", 0, 1, 4, P(f'sum({UP})', instant=True), GREEN),
    stat("Services down", 4, 1, 4, P(f'count({UP} == 0) or vector(0)', instant=True), GREEN, bad=1),
    stat("Published online", 8, 1, 4, P('sum(probe_success{check="public-dns"})', instant=True), GREEN, bad=1,
         desc="Hostnames that resolve in public DNS (1.1.1.1). Router port forwards can't be seen from inside the LAN."),
    stat("Slowest response", 12, 1, 4, P('max(probe_duration_seconds{check="up"})', instant=True), GREEN, "s", warn=1, bad=3, decimals=2),
    stat("Uptime, 7 days", 16, 1, 4, P('avg(avg_over_time(probe_success{check="up"}[7d]))', instant=True), GREEN, "percentunit", warn=0.999, bad=0.99,
         invert=True, decimals=2),
    stat("Certificate expires in", 20, 1, 4, P('min(traefik_tls_certs_not_after) - time()', instant=True), GREEN, "s",
         warn=21 * 86400, bad=7 * 86400, invert=True),
    alerts("Firing alerts", 0, 5, 8, 15),
]
svc = table("Services", 8, 5, 16, 15, [
    ("Status", f'max by (service, project) ({UP})', "none", COLOR_TEXT, None, UPDOWN),
    ("Response time", 'max by (service, project) (probe_duration_seconds{check="up", project!=""})', "s", COLOR_TEXT, steps(GREEN, 3, 1), None),
    ("Uptime, 24 h", f'avg by (service, project) (avg_over_time({UP}[24h]))', "percentunit", COLOR_TEXT, steps(GREEN, 0.99, 0.999, invert=True), None),
    ("Exposure", 'max by (service, project) (probe_success{check="public-dns", project!=""})', "none", COLOR_TEXT, None, PUBLIC),
], "service", sort=("Service", False), extra_keys=("project",))
svc["transformations"][1]["options"]["renameByName"]["service"] = "Service"
svc["fieldConfig"]["overrides"] += [
    {"matcher": {"id": "byName", "options": "project"}, "properties": [{"id": "custom.hidden", "value": True}]},
    {"matcher": {"id": "byName", "options": "Service"}, "properties": [{"id": "links", "value": [
        {"title": "Show ${__value.text}", "url": "/d/homelab-services?var-project=${__data.fields.project}&${__url_time_range}"}]}]}]
p += [svc, timeline("Availability", 0, 20, 24, 8, P('max by (service) (probe_success{check="up"})', "{{service}}"))]
panels_s, y = section("All services", p, 0)

one = [
    stat("Status", 0, 0, 3, P(f'max(probe_success{{{SV}, check="up"}})', instant=True), GREEN),
    stat("Response time", 3, 0, 3, P(f'max(probe_duration_seconds{{{SV}, check="up"}})', instant=True), GREEN, "s", warn=1, bad=3, decimals=2),
    stat("Uptime, 7 days", 6, 0, 3, P(f'avg(avg_over_time(probe_success{{{SV}, check="up"}}[7d]))', instant=True), GREEN, "percentunit",
         warn=0.999, bad=0.99, invert=True, decimals=2),
    stat("Exposure", 9, 0, 3, P(f'max(probe_success{{{SV}, check="public-dns"}})', instant=True), GREEN),
    stat("Requests", 12, 0, 3, P(f'sum(rate({REQ_S}[5m]))', instant=True), BLUE, "reqps", decimals=2),
    stat("Error rate (5xx)", 15, 0, 3, P(f'(sum(rate(traefik_service_requests_total{{code=~"5..", {RT}}}[$__range])) or vector(0)) / sum(rate({REQ_S}[$__range]))',
                                        instant=True), GREEN, "percentunit", warn=0.01, bad=0.05, decimals=2),
    stat("p95 latency", 18, 0, 3, P(f'histogram_quantile(0.95, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{{{RT}}}[$__range])))',
                                   instant=True), GREEN, "s", warn=0.5, bad=2, decimals=2),
    stat("Restarts", 21, 0, 3, P(f'sum(max by (name) (changes(container_start_time_seconds{{{CP}}}[$__range])))', instant=True), GREEN, warn=1),
]
for i, maps in ((0, UPDOWN), (3, PUBLIC)):
    one[i]["fieldConfig"]["defaults"].update(mappings=maps, noValue="None")
one[0]["fieldConfig"]["defaults"]["thresholds"]["steps"] = [{"color": RED, "value": None}, {"color": GREEN, "value": 1}]
one[3]["fieldConfig"]["defaults"]["thresholds"]["steps"] = [{"color": GREEN, "value": None}, {"color": RED, "value": 1}]
for q in one[4:7]:  # services outside Traefik (Minecraft) have no traffic numbers
    q["fieldConfig"]["defaults"]["noValue"] = "None"
one += [
    timeline("Availability", 0, 4, 24, 3, P(f'max(probe_success{{{SV}, check="up"}})', "$service")),
    series("Response time", 0, 7, 12, 8, [P(f'max(probe_duration_seconds{{{SV}, check="up"}})', "Check")], "s",
           desc="Time for the check through Traefik, as a browser would see it."),
    series("Requests by status code", 12, 7, 12, 8, [P(f'sum by (code) (rate({REQ_S}[$__rate_interval]))', "{{code}}")], "reqps",
           draw="bars", stack=True),
    series("Latency", 0, 15, 12, 8, [P(f'histogram_quantile({q}, sum by (le) (rate(traefik_service_request_duration_seconds_bucket{{{RT}}}[$__rate_interval])))',
                                       f"p{int(q * 100)}") for q in (0.5, 0.95, 0.99)], "s"),
    series("CPU by container", 12, 15, 12, 8, [P(f'sum by (name) (rate(container_cpu_usage_seconds_total{{{CP}}}[$__rate_interval]))', "{{name}}")],
           "percentunit", desc="100% is one full core."),
    series("Memory by container", 0, 23, 12, 8, [P(f'sum by (name) (container_memory_working_set_bytes{{{CP}}})', "{{name}}")], "bytes"),
]
ctr = table("Containers", 12, 23, 12, 8, [
    ("Up for", f'max by (name, instance) (time() - container_start_time_seconds{{{CP}}})', "s", COLOR_TEXT, None, None),
    ("Restarts, 24 h", f'max by (name, instance) (changes(container_start_time_seconds{{{CP}}}[24h]))', "short", COLOR_TEXT, steps(GREEN, 3, 1), None),
    ("Memory", f'sum by (name, instance) (container_memory_working_set_bytes{{{CP}}})', "bytes", COLOR_TEXT, None, None),
], "name", sort=("Memory", True), extra_keys=("instance",))
ctr["transformations"][1]["options"]["renameByName"].update(name="Container", instance="Board")
ctr["fieldConfig"]["overrides"].append({"matcher": {"id": "byName", "options": "Board"}, "properties": [{"id": "links", "value": [
    {"title": "Show ${__value.text}", "url": "/d/homelab-boards?var-instance=${__value.raw}&${__url_time_range}"}]}]})
one += [
    ctr,
    logs("Container logs", 0, 31, 24, 14, [L('{job="docker", project="$project"} |~ `(?i)$search`')]),
    logs("Failed requests", 0, 45, 12, 10, [L(f'{TJS} | DownstreamStatus >= 400 | line_format `{{{{.DownstreamStatus}}}} {{{{.RequestMethod}}}} {{{{.RequestPath}}}} from {{{{.ClientHost}}}}`')]),
    top("Most requested paths", 12, 45, 12, 10, L(f'topk(10, sum by (RequestPath) (count_over_time({TJS} [$__range])))', "{{RequestPath}}", instant=True), TEAL),
]
ps, y = section("${project:text}", one, y)
panels_s += ps

def hidden(name, query):
    v = var(name, name, PROM, query)
    v.update(hide=2, multi=False, includeAll=False, current={})
    return v
svars = [
    {"name": "project", "label": "Service", "type": "query", "datasource": PROM, "refresh": 2, "sort": 1, "multi": False, "includeAll": False,
     "definition": 'query_result(max by (service, project) (probe_success{check="up", service!="DNS"}))',
     "query": {"qryType": 3, "query": 'query_result(max by (service, project) (probe_success{check="up", service!="DNS"}))',
               "refId": "PrometheusVariableQueryEditor-VariableQuery"},
     "regex": '/project="(?<value>[^"]*)",service="(?<text>[^"]*)"/', "current": {}},
    hidden("service", 'label_values(probe_success{check="up", project="$project", service!="DNS"}, service)'),
    hidden("router", 'label_values(probe_success{check="up", project="$project"}, router)'),
    hidden("board", 'label_values(container_last_seen{container_label_com_docker_compose_project="$project"}, instance)'),
    {"name": "search", "label": "Search logs", "type": "textbox", "query": "", "current": {"text": "", "value": ""}, "hide": 0},
]
dashboard("homelab-services", "Services", panels_s, svars, folder="Overview",
          links=[("Board", "/d/homelab-boards?var-instance=${board}"), ("Traefik", "/d/homelab-traefik?var-service=${router}")],
          desc="Every service at a glance, then the one picked in Service in depth: checks, Traefik traffic, containers and logs.")

# ----------------------------------------------------------------------------------------- Traefik
S = 'service=~"$service"'
REQ = f'traefik_service_requests_total{{{S}}}'
BUCKET = f'traefik_service_request_duration_seconds_bucket{{{S}}}'
TJ = '{job="traefik"} | json'
p, y = [], 0
p += [
    stat("Requests", 0, y, 4, P(f'sum(increase({REQ}[$__range]))', instant=True), BLUE),
    stat("Requests per second", 4, y, 4, P(f'sum(rate({REQ}[5m]))', instant=True), BLUE, "reqps", decimals=2),
    stat("Error rate (5xx)", 8, y, 4, P(f'sum(rate(traefik_service_requests_total{{code=~"5..", {S}}}[$__range])) / sum(rate({REQ}[$__range]))',
                                       instant=True), GREEN, "percentunit", warn=0.01, bad=0.05, decimals=2),
    stat("Rejected (4xx)", 12, y, 4, P(f'sum(rate(traefik_service_requests_total{{code=~"4..", {S}}}[$__range])) / sum(rate({REQ}[$__range]))',
                                      instant=True), GREEN, "percentunit", warn=0.1, bad=0.3, decimals=1),
    stat("p95 latency", 16, y, 4, P(f'histogram_quantile(0.95, sum by (le) (rate({BUCKET}[$__range])))', instant=True), GREEN, "s",
         warn=0.5, bad=2, decimals=2),
    stat("Open connections", 20, y, 4, P('sum(traefik_open_connections)', instant=True), BLUE),
]
y += 4
p += [
    series("Requests by service", 0, y, 16, 9, [P(f'sum by (service) (rate({REQ}[$__rate_interval]))', "{{service}}")], "reqps",
           stack=True, draw="bars", legend_right=True),
    donut("Status codes", 16, y, 8, 9, [P(f'sum by (code) (increase({REQ}[$__range]))', "{{code}}", instant=True)]),
]
y += 9
p += [
    series("p95 latency by service", 0, y, 12, 9, [
        P(f'histogram_quantile(0.95, sum by (le, service) (rate({BUCKET}[$__rate_interval])))', "{{service}}")], "s", legend_right=True),
    series("Errors by service", 12, y, 12, 9, [
        P(f'sum by (service) (rate(traefik_service_requests_total{{code=~"5..", {S}}}[$__rate_interval]))', "{{service}}")], "reqps",
        draw="bars", stack=True),
]
y += 9
p += [
    traces("Slowest requests", 0, y, 12, 10, '{resource.service.name="traefik" && kind=server && duration > 300ms}',
           "Requests over 300 ms."),
    traces("Failed requests", 12, y, 12, 10, '{resource.service.name="traefik" && span.http.response.status_code >= 500}'),
]
y += 10
p += [
    top("Top clients", 0, y, 8, 9, L(f'topk(10, sum by (ClientHost) (count_over_time({TJ} | ServiceName !~ `(prometheus|loki)@file` [$__range])))',
                                     "{{ClientHost}}", instant=True), BLUE, desc="Metric and log pushes from the boards are left out."),
    top("Most failing paths", 8, y, 8, 9, L(f'topk(10, sum by (RequestPath) (count_over_time({TJ} | DownstreamStatus >= 400 [$__range])))',
                                             "{{RequestPath}}", instant=True), ORANGE),
    top("Busiest services", 16, y, 8, 9, P(f'topk(10, sum by (service) (increase({REQ}[$__range])))', "{{service}}", instant=True), TEAL),
]
y += 9
# The official Traefik dashboard (community/community-traefik.json), its sections collapsed under these panels.
# Its service variable is the same as this one's.
TR = src("traefik")
p = section("Requests", p, 0)[0]
y = max(q["gridPos"]["y"] + q["gridPos"]["h"] for q in p)
general = [q for q in TR["panels"] if q["type"] != "row"]
ps, y = section("Entrypoints and services", reid(general), y, collapsed=True)
p += ps
for r in [r for r in TR["panels"] if r["type"] == "row" and r.get("panels")]:
    ps, y = section(sc(r["title"]), reid(r["panels"]), y, collapsed=True)
    p += ps
tvars = [var("service", "Service", PROM, "label_values(traefik_service_requests_total, service)")] + \
        [{**v, "label": v["name"].capitalize()} for v in TR["templating"]["list"] if v["name"] != "service"]
dashboard("homelab-traefik", "Traefik", p, tvars, time="now-6h", schema=37,
          desc="Requests, errors, latency and traces per service, from Traefik's metrics, access log and traces.")

# ----------------------------------------------------------------------------------------- CrowdSec WAF
WAF = '{job="journal", ident="crowdsec"} |= "alert :"'
RX_WAF = r'| regexp `alert : (?:anomaly score block: )?(?P<attack>[^:,]+).* by ip (?P<ip>\S+)`'
p, y = [], 0
p += [
    stat("Blocked requests", 0, y, 8, L(cnt(WAF, rng="$__range"), instant=True), GREEN, bad=1),
    stat("Attacking IPs", 8, y, 8, L(f'count(sum by (ip) (count_over_time({WAF} {RX_WAF} [$__range])))', instant=True), GREEN, bad=1),
    stat("Blocked, last hour", 16, y, 8, L(cnt(WAF, rng="1h"), instant=True), GREEN, bad=1),
]
y += 4
p.append(series("Blocked requests", 0, y, 24, 8, [L(cnt(f"{WAF} {RX_WAF}", "attack"), "{{attack}}")], draw="bars", stack=True))
y += 8
p += [
    top("Attack types", 0, y, 12, 9, L(f'topk(10, sum by (attack) (count_over_time({WAF} {RX_WAF} [$__range])))', "{{attack}}", instant=True), ORANGE),
    top("Attacking IPs", 12, y, 12, 9, L(f'topk(10, sum by (ip) (count_over_time({WAF} {RX_WAF} [$__range])))', "{{ip}}", instant=True), RED),
]
y += 9
p.append(logs("Blocks", 0, y, 24, 10, [L(f'{WAF} {RX_WAF} | line_format `{{{{.attack}}}}  from {{{{.ip}}}}`')]))
dashboard("homelab-waf", "CrowdSec WAF", p, time="now-7d", refresh="5m", desc="OWASP CRS and virtual patching in front of trek and opengym.")

# ----------------------------------------------------------------------------------------- AdGuard Home (DNS)
DNS = '{job="dns"}'
D = DNS + ' | json'
BLOCKED = f'{D} | Result_IsFiltered="true"'
p, y = [], 0
p += [
    stat("Queries", 0, y, 4, L(cnt(DNS, rng="$__range"), instant=True), BLUE),
    stat("Blocked", 4, y, 4, L(cnt(BLOCKED, rng="$__range"), instant=True), ORANGE),
    stat("Blocked share", 8, y, 4, L(f'{cnt(BLOCKED, rng="$__range")} / {cnt(DNS, rng="$__range")}', instant=True), BLUE, "percentunit", decimals=1),
    stat("Answered from cache", 12, y, 4, L(f'{cnt(D + " | Cached=`true`", rng="$__range")} / {cnt(DNS, rng="$__range")}', instant=True),
         GREEN, "percentunit", decimals=0),
    stat("Clients", 16, y, 4, L(f'count(sum by (IP) (count_over_time({D} [$__range])))', instant=True), BLUE),
    stat("DNS server", 20, y, 4, P('max(probe_success{service="DNS", check="up"})', instant=True), GREEN,
         desc="AdGuard answers a query for cloudflare.com, checked every minute."),
]
p[-1]["fieldConfig"]["defaults"]["mappings"] = UPDOWN
p[-1]["fieldConfig"]["defaults"]["thresholds"]["steps"] = [{"color": RED, "value": None}, {"color": GREEN, "value": 1}]
y += 4
p.append(series("Queries", 0, y, 24, 8, [L(cnt(f'{D} | Result_IsFiltered!="true"'), "Allowed"), L(cnt(BLOCKED), "Blocked")],
                draw="bars", stack=True, colors={"Allowed": BLUE, "Blocked": ORANGE},
                desc="AdGuard writes its log every 1000 queries, so the last minutes may be missing."))
y += 8
p += [
    top("Top domains", 0, y, 8, 11, L(f'topk(10, sum by (QH) (count_over_time({D} [$__range])))', "{{QH}}", instant=True), BLUE),
    top("Top blocked domains", 8, y, 8, 11, L(f'topk(10, sum by (QH) (count_over_time({BLOCKED} [$__range])))', "{{QH}}", instant=True), ORANGE),
    top("Top clients", 16, y, 8, 11, L(f'topk(10, sum by (IP) (count_over_time({D} [$__range])))', "{{IP}}", instant=True), TEAL),
]
y += 11
p += [
    donut("Query types", 0, y, 8, 9, [L(f'sum by (QT) (count_over_time({D} [$__range]))', "{{QT}}", instant=True)]),
    series("Upstream response time", 8, y, 16, 9, [
        L(f'avg_over_time({D} | Cached!="true" | unwrap Elapsed [$__auto]) by () / 1e6', "average"),
        L(f'quantile_over_time(0.95, {D} | Cached!="true" | unwrap Elapsed [$__auto]) by () / 1e6', "p95")], "ms"),
]
dashboard("homelab-dns", "AdGuard Home", p, time="now-24h", desc="DNS queries from AdGuard Home's query log.")

# ----------------------------------------------------------------------------------------- Machines
# One dashboard for every board: the fleet first, then the board picked in Board, in depth. Built from the
# community dashboards in community/ (made by community.py, licenses in dashboards/NOTICE) plus the
# journal, auditd and UFW rows generated here. Alloy sets instance = host on every board.
M = 'host=~"$instance"'
J = '{job="journal", %s, ident="%s"}'
FW = (J % (M, "kernel")) + r' |= "UFW BLOCK" !~ `DST=(224\.|239\.|255\.255|ff0)`'
RX_FW = r'| regexp `IN=(?P<in>\S*) .*SRC=(?P<src>\S+) DST=(?P<dst>\S+).*PROTO=(?P<proto>\S+)( SPT=\S+ DPT=(?P<dpt>\d+))?`'
CHG = '{job="audit", %s} |= "type=SYSCALL" |~ `key="(identity|sudoers|sshd)"`' % M
LOCK = '{job="audit", %s} |~ `type=(ANOM_LOGIN_FAILURES|RESP_ACCT_LOCK)`' % M
PKG = r'{job="dpkg", %s} |~ `^\S+ \S+ (install|upgrade|remove|purge) `' % M
SYSERR = '{job="journal", %s, ident=~"systemd|kernel"} |~ `(Failed with result|Out of memory: Killed process|segfault at|Kernel panic)`' % M
RX_CHG = r'| regexp `key="(?P<key>[^"]+)"` | regexp `exe="(?P<exe>[^"]+)"`'
RX_PKG = r'| regexp `^\S+ \S+ (?P<action>\S+) (?P<pkg>\S+) (?P<old>\S+) (?P<new>\S+)`'
SUDO = (J % (M, "sudo")) + ' |= "COMMAND="'
RX_SUDO = r'| regexp `^(?P<user>\S+) :.*USER=(?P<as>\S+) ; COMMAND=(?P<cmd>\S+)(?P<args>.*)$`'
SSH_FAILED = (J % (M, "sshd-session")) + ' |~ `^(Failed|Invalid user)`'
JERR = '{job="journal", %s, level=~"warning|err.*|crit|alert|emerg"}' % M
RESTARTS = 'changes(container_start_time_seconds{instance=~"$instance", name!=""}[$__range])'

B, D, SSH, NODE = src("boards"), src("docker"), src("ssh"), src("node-exporter-full")

# Fleet: every board, whatever Board says. Host cells open that board.
tbl, p99, load, mem, disk = [p for p in B["panels"] if p["type"] != "row" and p["gridPos"]["y"] < 17]
temp = next(p for p in B["panels"] if p.get("title") == "Temperature")
host = next(o for o in tbl["fieldConfig"]["overrides"] if o["matcher"]["options"] == "Host")
host["properties"].append({"id": "links", "value": [{"title": "Show ${__value.text}",
                                                       "url": "/d/homelab-boards?var-instance=${__value.raw}&${__url_time_range}"}]})
restarts = table("Restarted containers, 24 h", 8, 9, 8, 8, [
    ("Restarts", 'max by (name, instance) (changes(container_start_time_seconds{name!=""}[24h])) > 0', "short",
     COLOR_TEXT, steps(ORANGE, 3), None)], "name", sort=("Restarts", True), extra_keys=("instance",))
restarts["transformations"][1]["options"]["renameByName"].update(name="Container", instance="Board")
for pn, (x, y, w, h) in ((tbl, (0, 1, 24, 8)), (p99, (16, 9, 8, 8)), (load, (0, 17, 8, 8)), (mem, (8, 17, 8, 8)),
                         (disk, (16, 17, 8, 8)), (temp, (0, 25, 24, 7))):
    pn["gridPos"] = {"x": x, "y": y, "w": w, "h": h}
fleet = reid([tbl, alerts("Firing alerts", 0, 9, 8, 8), restarts, p99, load, mem, disk, temp])
panels_m, y = section("All boards", fleet, 0)

# The board picked in Board: what happened on it, then the community detail panels.
strip = [
    stat("Failed SSH logins", 0, 0, 4, L(cnt(SSH_FAILED, rng="$__range"), instant=True), GREEN, warn=1),
    stat("sudo commands", 4, 0, 4, L(cnt(SUDO, rng="$__range"), instant=True), BLUE),
    stat("Firewall blocks", 8, 0, 4, L(cnt(FW, rng="$__range"), instant=True), PURPLE),
    stat("Service failures and OOM", 12, 0, 4, L(cnt(SYSERR, rng="$__range"), instant=True), GREEN, bad=1),
    stat("Package changes", 16, 0, 4, L(cnt(PKG, rng="$__range"), instant=True), BLUE),
    stat("Container restarts", 20, 0, 4, P(f'sum(max by (name) ({RESTARTS}))', instant=True), GREEN, warn=1),
]
detail = next(p for p in B["panels"] if p["type"] == "row" and p.get("collapsed"))["panels"]
place(detail, 4)
ps, y = section("$show_name", strip + reid(detail), y)
panels_m += ps

# Containers on the board (Grafana docker-mixin): docker-mixin's own job and name variables become fixed/`container`.
docker = subst([p for p in D["panels"] if p["type"] != "row"], [('job=~"$job"', 'job="integrations/cadvisor"'), ('"$name"', '"$container"')])
ps, y = section("Containers", reid(docker), y)
panels_m += ps

# Logins (VoidQuark SSH dashboard) and sudo.
ssh = subst([p for p in SSH["panels"] if p["type"] != "row"], [('"$host"', '"$instance"')])
end = place(ssh, 0)
ssh += [
    top("sudo programs", 0, end, 8, 10, L(f'topk(10, sum by (cmd) (count_over_time({SUDO} {RX_SUDO} | cmd != "" [$__range])))', "{{cmd}}", instant=True), BLUE),
    logs("sudo commands", 8, end, 16, 10, [L(f'{SUDO} {RX_SUDO} | line_format `{{{{.user}}}} as {{{{.as}}}}: {{{{.cmd}}}}{{{{.args}}}}`')]),
]
ps, y = section("Logins and sudo", reid(ssh), y, collapsed=True)
panels_m += ps

fw = [
    stat("Blocked packets", 0, 0, 8, L(cnt(FW, rng="$__range"), instant=True), PURPLE),
    stat("Sources", 8, 0, 8, L(f'count(sum by (src) (count_over_time({FW} {RX_FW} [$__range])))', instant=True), PURPLE),
    stat("Ports targeted", 16, 0, 8, L(f'count(sum by (dpt) (count_over_time({FW} {RX_FW} | dpt != "" [$__range])))', instant=True), PURPLE),
    series("Blocked packets", 0, 4, 24, 8, [L(cnt(FW, "in"), "{{in}}")], draw="bars", stack=True),
    top("Sources", 0, 12, 12, 10, L(f'topk(10, sum by (src) (count_over_time({FW} {RX_FW} [$__range])))', "{{src}}", instant=True), PURPLE),
    top("Target ports", 12, 12, 12, 10, L(f'topk(10, sum by (dpt, proto) (count_over_time({FW} {RX_FW} | dpt != "" [$__range])))',
                                         "{{dpt}}/{{proto}}", instant=True), ORANGE),
    logs("Blocked packets", 0, 22, 24, 10, [L(f'{FW} {RX_FW} | line_format `{{{{.src}}}} to {{{{.dst}}}}:{{{{.dpt}}}} {{{{.proto}}}} on {{{{.in}}}}`')],
         "Multicast and broadcast left out."),
]
ps, y = section("Firewall", fw, y, collapsed=True)
panels_m += ps

chg = [
    stat("Critical file changes", 0, 0, 6, L(cnt(CHG, rng="$__range"), instant=True), YELLOW,
         desc="Writes to passwd, shadow, group, sudoers or sshd config (auditd)."),
    stat("Package changes", 6, 0, 6, L(cnt(PKG, rng="$__range"), instant=True), BLUE, desc="Sunday 05:00 is the weekly update run."),
    stat("Service failures and OOM", 12, 0, 6, L(cnt(SYSERR, rng="$__range"), instant=True), GREEN, bad=1),
    stat("Account lockouts", 18, 0, 6, L(cnt(LOCK, rng="$__range"), instant=True), GREEN, bad=1),
    series("Changes", 0, 4, 24, 8, [L(cnt(CHG), "Critical files"), L(cnt(PKG), "Packages"), L(cnt(SYSERR), "Failures")],
           draw="bars", stack=True, colors={"Critical files": YELLOW, "Packages": BLUE, "Failures": RED}),
    logs("Critical file changes", 0, 12, 12, 11, [L(f'{CHG} {RX_CHG} | line_format `{{{{.key}}}} by {{{{.exe}}}}`')]),
    logs("Package changes", 12, 12, 12, 11, [L(f'{PKG} {RX_PKG} | line_format `{{{{.action}}}} {{{{.pkg}}}}{{{{if ne .new "<none>"}}}} {{{{.new}}}}{{{{end}}}}`')]),
    logs("Service failures and OOM", 0, 23, 24, 9, [L(SYSERR)]),
]
ps, y = section("System changes", chg, y, collapsed=True)
panels_m += ps

jr = [
    series("Warnings and errors", 0, 0, 24, 8, [L(f'sum by (ident) (count_over_time({JERR} [$__auto]))', "{{ident}}")],
           draw="bars", stack=True, legend_right=True),
    logs("Warnings and errors", 0, 8, 24, 14, [L(JERR)]),
]
ps, y = section("Journal", jr, y, collapsed=True)
panels_m += ps

# Everything else node exporter has (Node Exporter Full), one collapsed row per topic. Its top section repeats
# the board detail above; Systemd, Node Exporter and TCP stat panels need collectors Alloy doesn't run, and
# the Raspberry Pis have no fans, ECC, power supply sensors, CPU throttling counters or DirectMap.
EMPTY = {"Network Traffic NoHandler", "TCP Stat Persistent", "TCP Stat Transient", "TCP Socket Queue", "Memory DirectMap",
         "IRQ Detail", "Hardware Fan Speed", "CPU Throttling", "ECC Memory Errors", "Power Supply Status"}
for r in [r for r in NODE["panels"] if r["type"] == "row" and r.get("collapsed")]:
    if r["title"] in ("Systemd", "Node Exporter"): continue
    kids = subst([c for c in r["panels"] if c.get("title") not in EMPTY], [('"$node"', '"$instance"')])
    ps, y = section(sc(r["title"]), reid(kids), y, collapsed=True)
    panels_m += ps

mvars = B["templating"]["list"] + [{
    "name": "container", "label": "Container", "type": "query", "datasource": PROM, "definition": "",
    "query": {"qryType": 1, "query": 'label_values(container_last_seen{instance=~"$instance", name!=""}, name)',
              "refId": "PrometheusVariableQueryEditor-VariableQuery"},
    "multi": True, "includeAll": True, "allValue": ".+", "current": {"text": "All", "value": "$__all"}, "refresh": 2, "sort": 1}]
dashboard("homelab-boards", "Machines", panels_m, mvars, time="now-24h", folder="Overview",
          desc="Every board at a glance, then the one picked in Board in depth: usage, containers, logins, firewall, changes and journal.")

# ----------------------------------------------------------------------------------------- Minecraft
MC = 'host="ares", name=~".*minecraft.*"'
p, y = [], 0
p += [
    stat("Server", 0, y, 6, P('max(probe_success{service="Minecraft", check="up"})', instant=True), GREEN),
    stat("Connect time", 6, y, 6, P('max(probe_duration_seconds{service="Minecraft", check="up"})', instant=True), GREEN, "s",
         warn=0.5, bad=2, decimals=3),
    stat("Server memory", 12, y, 6, P(f'sum(container_memory_working_set_bytes{{{MC}}})', instant=True), BLUE, "bytes"),
    stat("ares temperature", 18, y, 6, P('max(node_thermal_zone_temp{host="ares"})', instant=True), GREEN, "celsius", warn=70, bad=80),
]
p[0]["fieldConfig"]["defaults"]["mappings"] = UPDOWN
p[0]["fieldConfig"]["defaults"]["thresholds"]["steps"] = [{"color": RED, "value": None}, {"color": GREEN, "value": 1}]
y += 4
p.append(timeline("Availability", 0, y, 24, 4, P('max(probe_success{service="Minecraft", check="up"})', "Minecraft")))
y += 4
p += [
    series("Server CPU", 0, y, 12, 8, [P(f'sum(rate(container_cpu_usage_seconds_total{{{MC}}}[$__rate_interval]))', "CPU")],
           "percentunit", desc="100% is one full core."),
    series("Server memory", 12, y, 12, 8, [P(f'sum(container_memory_working_set_bytes{{{MC}}})', "Memory")], "bytes"),
]
dashboard("homelab-minecraft", "Minecraft", p, time="now-24h", desc="Java server on ares. Friends join through Cloudflare WARP.")

# ----------------------------------------------------------------------------------------- Cloudflare
# Free plan keeps 30 days of zone traffic, Gateway DNS and audit log, 7 of Access logins. Queried live, nothing stored.
def cfvar(name, selector):
    q = {**CFQ("/zones?name=hectortoral.com", "result", [(selector, name, "string")]), "refId": "variable"}
    return {"name": name, "type": "query", "hide": 2, "datasource": CF, "refresh": 1, "definition": selector,
            "query": {"queryType": "infinity", "query": "", "refId": "variable", "infinityQuery": q}}

WIN = 'datetime_geq: "${__from:date:iso}", datetime_leq: "${__to:date:iso}"'
ZONE, GW = "data.viewer.zones.0.httpRequestsAdaptiveGroups", "data.viewer.accounts.0.gatewayResolverQueriesAdaptiveGroups"
def zq(fields, args="limit: 1", filt=""):
    return ('{ viewer { zones(filter: {zoneTag: "$zone"}) { httpRequestsAdaptiveGroups(%s, filter: {%s%s}) { %s } } } }'
            % (args, WIN, filt, fields))
def gwq(fields, args="limit: 1"):
    return ('{ viewer { accounts(filter: {accountTag: "$account"}) { gatewayResolverQueriesAdaptiveGroups(%s, filter: {%s}) { %s } } } }'
            % (args, WIN, fields))
def ztop(dims, cols, filt=""):
    return CFQ("/graphql", ZONE, cols + [("count", "Requests", "number")],
             zq(f"count dimensions {{ {dims} }}", "limit: 10, orderBy: [count_DESC]", filt))
SEC = ', securityAction_in: ["block", "challenge", "jschallenge", "managed_challenge"]'
TUNNEL = CFQ("/accounts/$account/cfd_tunnel?is_deleted=false", "result", [("status", "Status", "string")])
AUDIT = '/accounts/$account/audit_logs?since=${__from:date:iso}&before=${__to:date:iso}&per_page=1000'

p, y = [], 0
p += [
    stat("Requests", 0, y, 4, CFQ("/graphql", ZONE, [("count", "Requests", "number")], zq("count")), BLUE),
    stat("Bandwidth", 4, y, 4, CFQ("/graphql", ZONE, [("sum.edgeResponseBytes", "Bandwidth", "number")], zq("sum { edgeResponseBytes }")), BLUE, "bytes"),
    stat("Blocked or challenged", 8, y, 4, CFQ("/graphql", ZONE, [("count", "Requests", "number")], zq("count", filt=SEC)), ORANGE),
    stat("Tunnel", 12, y, 4, TUNNEL, GREEN, desc="The cloudflared tunnel WARP clients use to reach the homelab."),
    stat("WARP DNS queries", 16, y, 4, CFQ("/graphql", GW, [("count", "Queries", "number")], gwq("count")), TEAL),
    stat("Account changes", 20, y, 4, CFQ(AUDIT, '$count(result[actor.type != "system"])'), YELLOW,
         desc="Changes made by people or API tokens. Cloudflare's own automatic changes are left out."),
]
p[3]["options"]["reduceOptions"]["fields"] = "/^Status$/"
p[3]["fieldConfig"]["defaults"].update(noValue="Unknown", mappings=[{"type": "value", "options": {
    "healthy": {"text": "Healthy", "color": GREEN}, "degraded": {"text": "Degraded", "color": ORANGE},
    "down": {"text": "Down", "color": RED}, "inactive": {"text": "Inactive", "color": RED}}}])
y += 4
# ponytail: limit 10000 rows, oldest hour first: past ~25 days at 16 hosts the newest hours drop off. Daily groups if that matters.
p.append(series("Requests by host", 0, y, 24, 8, [CFQ("/graphql", ZONE, [("dimensions.datetimeHour", "Time", "timestamp"),
         ("dimensions.clientRequestHTTPHost", "Host", "string"), ("count", "Requests", "number")],
         zq("count dimensions { datetimeHour clientRequestHTTPHost }", "limit: 10000, orderBy: [datetimeHour_ASC]"), "timeseries")],
         draw="bars", stack=True, desc="Hourly, sampled by Cloudflare."))
p[-1]["fieldConfig"]["defaults"]["displayName"] = "${__field.labels.Host}"
y += 8
p += [
    top("Countries", 0, y, 8, 9, ztop("clientCountryName", [("dimensions.clientCountryName", "Country", "string")]), BLUE,
        name="${__data.fields.Country}"),
    donut("Response status", 8, y, 8, 9, [ztop("edgeResponseStatus", [("dimensions.edgeResponseStatus", "Status", "string")])],
          name="${__data.fields.Status}"),
    top("Blocked or challenged by", 16, y, 8, 9, ztop("securityAction securitySource", [("dimensions.securityAction", "Action", "string"),
        ("dimensions.securitySource", "Source", "string")], SEC), ORANGE, name="${__data.fields.Source}: ${__data.fields.Action}"),
]
y += 9
p += [
    series("WARP DNS queries", 0, y, 12, 8, [CFQ("/graphql", GW, [("dimensions.datetimeHour", "Time", "timestamp"), ("count", "Queries", "number")],
           gwq("count dimensions { datetimeHour }", "limit: 10000, orderBy: [datetimeHour_ASC]"), "timeseries")],
           draw="bars", colors={"Queries": TEAL}, desc="DNS queries from devices on WARP, answered by Cloudflare Gateway."),
    rows("Tunnel connections", 12, y, 12, 8, CFQ("/accounts/$account/cfd_tunnel?is_deleted=false", "result.0.connections",
         [("opened_at", "Since", "timestamp"), ("colo_name", "Cloudflare site", "string"), ("origin_ip", "From", "string"),
          ("client_version", "cloudflared", "string")]), ["Since", "Cloudflare site", "From", "cloudflared"]),
]
y += 8
p.append(rows("Account changes", 0, y, 24, 10, CFQ(AUDIT, 'result[actor.type != "system"]',
              [("when", "Time", "timestamp"), ("actor.email", "Who", "string"), ("action.type", "Action", "string"),
               ("resource.type", "Resource", "string"), ("newValueJson.name", "Name", "string")]),
              ["Time", "Who", "Action", "Resource", "Name"]))
y += 10
p.append(rows("Zero Trust logins", 0, y, 24, 8, CFQ("/accounts/$account/access/logs/access_requests?since=${__from:date:iso}&until=${__to:date:iso}&limit=1000",
              "result", [("created_at", "Time", "timestamp"), ("user_email", "User", "string"), ("app_domain", "App", "string"),
                         ("action", "Action", "string"), ("allowed", "Allowed", "boolean"), ("country", "Country", "string"),
                         ("ip_address", "IP", "string")]), ["Time", "User", "App", "Action", "Allowed", "Country", "IP"],
              desc="WARP enrollments and Access logins. Cloudflare keeps 7 days."))
p[-1]["fieldConfig"]["defaults"]["noValue"] = "No logins. Enrolled devices only log in again when their session expires."
dashboard("homelab-cloudflare", "Cloudflare", p, [cfvar("zone", "id"), cfvar("account", "account.id")], time="now-7d", refresh="5m",
          desc="hectortoral.com zone traffic (the takeit apps; no homelab service is public), the WARP tunnel and account changes.")

# ----------------------------------------------------------------------------------------- write
if len(sys.argv) > 1 and sys.argv[1] == "dump":
    for ds, e in QUERIES:
        print(f"{ds}\t{e}")
    sys.exit()
# This script owns every dashboard file: one subdirectory per Grafana folder (foldersFromFilesStructure).
for root, _, files in os.walk(OUT):
    for f in files:
        if f.endswith(".json"): os.remove(os.path.join(root, f))
for d in ALL:
    os.makedirs(os.path.join(OUT, d["folder"]), exist_ok=True)
    name = re.sub(r"[^a-z0-9]+", "-", d["title"].lower()).strip("-")  # file named after the title, e.g. crowdsec-waf.json
    with open(os.path.join(OUT, d["folder"], f"{name}.json"), "w") as fh:
        json.dump({k: v for k, v in d.items() if k != "folder"}, fh, indent=1)
for root, dirs, _ in os.walk(OUT, topdown=False):
    for x in dirs:
        if not os.listdir(os.path.join(root, x)): os.rmdir(os.path.join(root, x))
print(f"{len(ALL)} dashboards, {len(QUERIES)} queries -> {OUT}")
