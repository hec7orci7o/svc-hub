#!/usr/bin/env python3
"""Community dashboards adapted to this homelab. Downloads each one at a pinned commit, adapts it and
writes community/community-*.json (not provisioned: gen-dashboards.py builds the Machines and Traefik
dashboards from them) plus dashboards/NOTICE (sources, licenses, changes).
Only dashboards published under a license that allows it (this repo is public).
Run after changing a pin or an adaptation, then gen-dashboards.py:  python3 observability/grafana/community.py"""
import json, pathlib, re, urllib.parse, urllib.request

OUT = pathlib.Path(__file__).parent / "community"
NOTICE = pathlib.Path(__file__).parent / "dashboards" / "NOTICE"
PROM, LOKI = {"type": "prometheus", "uid": "prometheus"}, {"type": "loki", "uid": "loki"}
HOMELAB_LINK = {"title": "Dashboards", "type": "dashboards", "tags": ["homelab"], "asDropdown": True, "includeVars": False,
                "keepTime": True, "icon": "external link", "targetBlank": False}

def fetch(repo, sha, path):
    url = f"https://raw.githubusercontent.com/{repo}/{sha}/{urllib.parse.quote(path)}"
    return json.loads(urllib.request.urlopen(url, timeout=60).read())

def panels(d):
    for p in d.get("panels", []):
        yield p
        yield from panels(p)

def strings(o, fn):
    """Apply fn to every string in a JSON value (keys untouched)."""
    if isinstance(o, dict): return {k: strings(v, fn) for k, v in o.items()}
    if isinstance(o, list): return [strings(v, fn) for v in o]
    return fn(o) if isinstance(o, str) else o

def pin_datasources(o, ds):
    """Every datasource reference that is a variable, a plain Prometheus/Loki one or "Mixed" becomes `ds`."""
    if isinstance(o, list): return [pin_datasources(v, ds) for v in o]
    if not isinstance(o, dict): return o
    out = {}
    for k, v in o.items():
        if k == "datasource" and (isinstance(v, str) or (isinstance(v, dict) and v.get("uid") != "-- Grafana --")):
            out[k] = ds
        else:
            out[k] = pin_datasources(v, ds)
    return out

def common(d, uid, title, ds, desc):
    for k in ("__inputs", "__requires", "__elements", "id", "gnetId", "iteration"):
        d.pop(k, None)
    d["templating"]["list"] = [v for v in d["templating"]["list"] if v.get("type") != "datasource"]
    d = pin_datasources(d, ds)
    d.update(uid=uid, title=title, description=desc, tags=["homelab"], version=1, editable=False)
    d["links"] = [HOMELAB_LINK] + [l for l in d.get("links", []) if l.get("type") == "link"]
    return d

def var(d, name):
    return next(v for v in d["templating"]["list"] if v["name"] == name)

def drop_targets(d, panel_title, ref_ids):
    for p in panels(d):
        if p.get("title") == panel_title:
            p["targets"] = [t for t in p["targets"] if t["refId"] not in ref_ids]

# ------------------------------------------------------------------------------------------- Node Exporter Full
def node_full(d):
    return common(d, "rYdddlPWk", "Node Exporter Full", PROM,
                  "One board in depth: every node exporter metric. Pick the board in Host.")

# ------------------------------------------------------------------------------------------- Traefik
def traefik(d):
    d = common(d, "n5bu_kv45", "Traefik metrics", PROM, "Requests, latency and errors per entrypoint and service.")
    # Traefik here records buckets 0.025 … 10 s, not the default 0.3/1.2: Apdex and SLO panels use 0.25 and 1.0 s.
    return strings(d, lambda s: s.replace('le="0.3"', 'le="0.25"').replace('le="1.2"', 'le="1.0"')
                   .replace("SLO of 300ms", "SLO of 250ms").replace("SLO of 1200ms", "SLO of 1000ms"))

# ------------------------------------------------------------------------------------------- Boards (starsliao)
ZH = {  # every Chinese string in the upstream dashboard; field-name regexes keep matching the translated names
    "🏡资源总览：当前JOB【$origin_prometheus：$job】当前选中主机【$show_name】实例：$instance": "All boards",
    "🧮资源明细：【$show_name】【$instance】": "$show_name",
    "服务器资源总览表【主机总数：$total】": "All boards ($total)",
    "最近7天P99资源使用率": "P99 use, last 7 days",
    "整体总负载与整体平均CPU使用率": "Load and CPU, all boards",
    "整体总内存与整体平均内存使用率": "Memory, all boards",
    "整体总磁盘与整体平均磁盘使用率": "Disk, all boards",
    "【$show_name】：分区可用空间(EXT.*/XFS/NFS)": "$show_name: partitions",
    "每分钟流量$device": "Traffic per minute $device",
    "CPU使用率": "CPU %", "内存信息": "Memory", "磁盘使用率": "Disk use", "系统平均负载": "Load average",
    "进程运行状态": "Processes", "文件描述符(FD)/每秒上下文切换": "File descriptors and context switches",
    "每次IO读写的耗时（参考：小于100ms）": "Time per I/O (under 100 ms is fine)", "磁盘读写速率（IOPS）": "Disk IOPS",
    "每秒磁盘读写容量": "Disk throughput", "每1秒内I/O操作耗时占比（I/O Util）": "I/O utilization",
    "网络Socket连接信息": "Sockets", "每秒网络带宽使用$device": "Network bandwidth $device",
    # columns, legends and series names
    "主机名": "Host", "主机数": "Boards", "运行时间": "Uptime", "总内存": "Total memory", "总核数": "Cores",
    "5分钟负载": "Load 5m", "1分钟负载": "Load 1m", "15分钟负载": "Load 15m", "5m负载": "Load 5m (sum)",
    "内存使用率": "Memory %", "最大读取": "Max read", "最大写入": "Max write", "连接数": "Connections",
    "下载带宽": "Download", "上传带宽": "Upload", "IOutil使用率": "IO util %", "内存": "Memory", "CPU 核数": "CPU cores",
    "启动(天)": "Up (days)", "分区使用率*": "Disk %*", "磁盘读取*": "Disk read*", "磁盘写入*": "Disk write*",
    "下载带宽*": "Download*", "上传带宽*": "Upload*", "负载": "Load", "健康值": "Health", "IOutil使用率*": "IO util %*",
    "CPU使用率P99": "CPU % P99", "内存使用率P99": "Memory % P99", "P99CPU使用率": "P99 CPU %", "P99内存使用率": "P99 memory %",
    "P99内存%": "P99 memory %", "核数": "Cores", "平均%": "Average %", "总已用": "Total used", "使用量": "Used",
    "总磁盘": "Total disk", "总量": "Size", "剩余空间": "Free", "使用率": "Used %", "总空间": "Size", "设备名": "Device",
    "类型": "Type", "分区": "Mount", "总CPU使用率": "CPU %", "IOwait使用率": "IO wait %",
    "最大分区使用率({{mountpoint}})": "Fullest partition ({{mountpoint}})", "交换分区使用率": "Swap %",
    "总文件描述符": "Max file descriptors", "最大打开文件": "Max open files", "{{device}}_in下载": "{{device}} in",
    "{{device}}_out上传": "{{device}} out", "总使用率": "Total %", "系统使用率": "System %", "用户使用率": "User %",
    "磁盘IO使用率": "IO wait %", "可用": "Available", "已用": "Used", "容量%：{{mountpoint}}": "Used % {{mountpoint}}",
    "Inodes%：{{mountpoint}}": "Inodes % {{mountpoint}}", "CPU总核数": "CPU cores", "运行态的进程": "Running",
    "等待IO完成阻塞的进程": "Blocked on I/O", "每秒上下文切换": "Context switches/s", "总使用FD": "FDs used",
    "总使用FD占比": "FDs used %", "进程使用FD占比": "Process FDs %", "{{device}}_读取": "{{device}} read",
    "{{device}}_写入": "{{device}} write", "{{device}}_加权": "{{device}} weighted",
    "{{device}}_每秒I/O操作%": "{{device}} busy %", "剩余内存": "Free memory", "容量使用率": "Used %",
    "Inodes使用率": "Inodes %", "总5分钟负载": "Total load 5m", "总已用内存": "Memory used", "总平均使用率": "Average %",
    "总磁盘使用量": "Disk used", "磁盘花费在I/O操作占比": "Time doing I/O %", "已使用的所有协议套接字总量": "Sockets in use",
    "上传（-）/下载（+）": "Upload (-) / download (+)", "读取（-）/写入（+）": "Read (-) / write (+)",
    "读取（-）/写入（+）I/O ops/sec": "Read (-) / write (+) I/O ops/s", "到期日": "Expires", "名称": "Name",
    "实例ID": "Instance ID", "网卡": "Interface", "数据源": "Data source", "间隔": "Interval",
    "展示使用的名称": "Display name", "最大挂载目录": "Largest mount", "更多仪表板": "More dashboards",
    "GITHUB：TenSunS": "GitHub: TenSunS",
    # field-name regexes (overrides)
    "/.*使用率.*/": "/.*%.*/", "/.*占比/": "/.* %$/", "/.*总使用率/": "/^Total %$/", "/.*总核数/": "/.*cores$/",
    "/,*_读取$/": "/.* read$/", "/.*_读取$/": "/.* read$/", "/.*_in下载$/": "/.* in$/", "/.*_out上传$/": "/.* out$/",
    # descriptions
    "- P99：数据集按升序排列，第99分位置大的数据。（即升序排列后排在99%位置的数据）\n- 该表格需要在Prometheus增加记录规则（参考看板下载页）\n- 增加记录规则1小时后才会有展示的数据。\n- 时间范围[7d:1h]表示要查看过去 7 天内每小时的数据点。":
        "99th percentile of hourly CPU and memory use over the last 7 days.",
    "Read time seconds 每个磁盘分区读操作花费的秒数\n\nWrite time seconds 每个磁盘分区写操作花费的秒数\n\nIO time seconds 每个磁盘分区输入/输出操作花费的秒数\n\nIO time weighted seconds每个磁盘分区输入/输出操作花费的加权秒数":
        "Seconds per read and per write, time doing I/O and weighted I/O time, per disk.",
    "Reads completed: 每个磁盘分区每秒读完成次数\n\nWrites completed: 每个磁盘分区每秒写完成次数\n\nIO now 每个磁盘分区每秒正在处理的输入/输出请求数":
        "Reads and writes completed per second, and I/O requests in progress, per disk.",
    "Read bytes 每个磁盘分区每秒读取的比特数\nWritten bytes 每个磁盘分区每秒写入的比特数": "Bytes read and written per second, per disk.",
    "Sockets_used - 已使用的所有协议套接字总量\n\nCurrEstab - 当前状态为 ESTABLISHED 或 CLOSE-WAIT 的 TCP 连接数\n\nTCP_alloc - 已分配（已建立、已申请到sk_buff）的TCP套接字数量\n\nTCP_tw - 等待关闭的TCP连接数\n\nUDP_inuse - 正在使用的 UDP 套接字数量\n\nRetransSegs - TCP 重传报文数\n\nOutSegs - TCP 发送的报文数\n\nInSegs - TCP 接收的报文数":
        "Sockets_used: sockets of every protocol. CurrEstab: TCP connections ESTABLISHED or CLOSE-WAIT. TCP_alloc: allocated TCP sockets. "
        "TCP_tw: connections in TIME_WAIT. UDP_inuse: UDP sockets. RetransSegs, OutSegs, InSegs: TCP segments retransmitted, sent, received.",
    "【中文版本】2024.05.22更新，优化重要指标展示。使用Grafana10新样式重建，新增健康评分概念，并新增了整体资源消耗信息的一些图表。包含整体资源展示与资源明细图表：CPU 内存 磁盘 IO 网络等监控指标。https://github.com/starsliao/TenSunS": "",
    "分区使用率、磁盘读取、磁盘写入、下载带宽、上传带宽，如果有多个网卡或者多个分区，是采集的使用率最高的网卡或者分区的数值。\n\n连接数：CurrEstab - 当前状态为 ESTABLISHED 或 CLOSE-WAIT 的 TCP 连接数。\n\n健康值是一个新增的指标，根据CPU，内存，IO计算出来的一个值，低于90分说明系统的资源使用情况需要注意了，这是一个正在测试的指标，参数可能需要根据实际情况再优化。":
        "Disk %, read, write, download and upload show the busiest partition or interface of each board. "
        "Connections: TCP connections ESTABLISHED or CLOSE-WAIT. Health: a score from CPU, memory and I/O; below 90 needs a look.",
    "每一秒钟的自然时间内，花费在I/O上的耗时。（wall-clock time）\n\nnode_disk_io_time_seconds_total：\n磁盘花费在输入/输出操作上的秒数。该值为累加值。（Milliseconds Spent Doing I/Os）\n\nirate(node_disk_io_time_seconds_total[1m])：\n计算每秒的速率：(last值-last前一个值)/时间戳差值，即：1秒钟内磁盘花费在I/O操作的时间占比。":
        "Share of each second the disk spent doing I/O (rate of node_disk_io_time_seconds_total).",
}
CJK = re.compile(r"[　-鿿＀-￯]")

def translate(s):
    if not CJK.search(s): return s
    if s in ZH: return ZH[s]
    if s.startswith("本看板中的：磁盘总量"): return "Size, used, free and use % match the Size, Used, Avail and Use% columns of df."
    raise SystemExit(f"untranslated: {s[:80]!r}")

def boards(d):
    d = common(d, "homelab-boards", "Boards", PROM, "Every board at a glance, then one board in detail.")
    d["templating"]["list"] = [v for v in d["templating"]["list"] if v["name"] != "origin_prometheus"]
    # The author's extra label (one Prometheus per region) doesn't exist here.
    d = strings(d, lambda s: re.sub(r'\s*,?\s*origin_prometheus=~"\$origin_prometheus"\s*,?', lambda m: "," if m.group(0).strip().startswith(",") and m.group(0).strip().endswith(",") else "", s))
    # P99 table: upstream reads recording rules this Prometheus doesn't have; compute them with subqueries.
    d = strings(d, lambda s: s.replace('cpu:usage:rate1m{job=~"$job"}',
                                       '((1 - avg by (instance) (rate(node_cpu_seconds_total{job=~"$job",mode="idle"}[5m]))) * 100)')
                .replace('mem:usage:rate1m{job=~"$job"}',
                         '((1 - node_memory_MemAvailable_bytes{job=~"$job"} / node_memory_MemTotal_bytes{job=~"$job"}) * 100)')
                .replace("""device!~"'tap.*|veth.*|br.*|docker.*|virbr.*|lo.*|cni.*'\"""", 'device!~"tap.*|veth.*|br.*|docker.*|virbr.*|lo.*|cni.*"'))
    # Alloy's built-in node exporter has no process_* metrics of its own.
    for p in panels(d):
        p["targets"] = [t for t in p.get("targets", []) if "process_" not in t.get("expr", "")] if "targets" in p else p.get("targets")
        if "targets" in p and p["targets"] is None: del p["targets"]
        ov = p.get("fieldConfig", {}).get("overrides")
        if ov:  # the author's own hosts and disks
            p["fieldConfig"]["overrides"] = [o for o in ov if not re.search(r"cn-shenzhen|sdb_", json.dumps(o["matcher"], ensure_ascii=False))]
    # Raspberry Pis: temperature column in the overview table.
    t = next(p for p in panels(d) if p.get("title", "").startswith("服务器资源总览表"))
    t["targets"].append({"refId": "Q", "expr": 'max by (instance) (node_thermal_zone_temp{job=~"$job"})', "format": "table",
                         "instant": True, "legendFormat": "Temp", "datasource": PROM})
    org = next(x for x in t["transformations"] if x["id"] == "organize")["options"]
    org["indexByName"] = {k: (i + 1 if i >= 7 else i) for k, i in org["indexByName"].items()} | {"Value #Q": 7}
    org["renameByName"]["Value #Q"] = "Temp"
    t["fieldConfig"]["overrides"].append({"matcher": {"id": "byName", "options": "Temp"}, "properties": [
        {"id": "unit", "value": "celsius"}, {"id": "decimals", "value": 0}, {"id": "custom.width", "value": 70},
        {"id": "custom.cellOptions", "value": {"type": "color-text"}}, {"id": "color", "value": {"mode": "thresholds"}},
        {"id": "thresholds", "value": {"mode": "absolute", "steps": [{"color": "green", "value": None},
                                                                      {"color": "orange", "value": 70}, {"color": "red", "value": 80}]}}]})
    # Temperature history of every board, under the overview charts (the detail section moves down).
    for p in d["panels"]:
        if p["gridPos"]["y"] >= 19: p["gridPos"]["y"] += 7
    d["panels"].append({"id": 900, "type": "timeseries", "title": "Temperature", "datasource": PROM,
                        "description": "Raspberry Pis throttle at 85 °C.", "gridPos": {"x": 0, "y": 19, "w": 24, "h": 7},
                        "targets": [{"refId": "A", "datasource": PROM, "legendFormat": "{{instance}}",
                                     "expr": 'max by (instance) (node_thermal_zone_temp{job=~"$job"})'}],
                        "fieldConfig": {"defaults": {"unit": "celsius", "custom": {"lineWidth": 2, "fillOpacity": 0, "showPoints": "never"},
                                                     "color": {"mode": "palette-classic"}}, "overrides": []},
                        "options": {"legend": {"displayMode": "list", "placement": "right", "showLegend": True},
                                    "tooltip": {"mode": "multi", "sort": "desc"}}})
    job = var(d, "job")
    job.update(hide=2, current={"text": "integrations/unix", "value": "integrations/unix"})
    d = strings(d, translate)
    # Here instance is the board's name (Alloy sets it to the host), so the IP column and the Name
    # selector repeat the Host column and the Board selector.
    var(d, "name").update(hide=2, current={"text": "All", "value": "$__all"})
    var(d, "instance").update(label="Board")
    t = next(p for p in panels(d) if p.get("title", "").startswith("All boards") and p["type"] == "table")
    keep = next(x for x in t["transformations"] if x["id"] == "filterFieldsByName")["options"]["include"]
    keep["names"] = [n for n in keep["names"] if n != "IP"]
    keep["names"].insert(keep["names"].index("Health") + 1, "Temp")
    t["options"].update(cellHeight="sm", footer={**t["options"].get("footer", {}), "enablePagination": False})
    t["gridPos"]["h"] = 8  # six boards fit without the upstream's empty space
    for p in panels(d):
        if p["gridPos"]["y"] >= 12: p["gridPos"]["y"] -= 3
    p99 = next(p for p in panels(d) if p.get("title", "").startswith("P99"))
    for x in p99["transformations"]:
        if x["id"] == "filterFieldsByName": x["options"]["include"]["pattern"] = "/^Value #[^A]|^nodename$/"
        if x["id"] == "organize": x["options"]["renameByName"]["Value #B"] = "P99 CPU %"
    p99["options"]["cellHeight"] = "sm"
    y99 = p99["gridPos"]["y"]  # one more grid unit so all six boards fit without scrolling
    for p in panels(d):
        if p["gridPos"]["y"] == y99 and p["type"] != "row": p["gridPos"]["h"] += 1
        elif p["gridPos"]["y"] > y99: p["gridPos"]["y"] += 1
    return d

# ------------------------------------------------------------------------------------------- Docker (Grafana Labs)
def docker(d):
    d = common(d, "homelab-docker", "Docker", PROM, "Containers on every board: CPU, memory and disk I/O.")
    # No per-container network (cAdvisor here can't enter the containers' namespaces) nor disk usage (too
    # much I/O on the Pis), and no memory reservations are set: drop those panels.
    drop = {"Network", "Network traffic", "Network errors and drops", "Disk usage", "Memory reserved"}
    d["panels"] = [p for p in d["panels"] if p.get("title") not in drop]
    for p in d["panels"]:
        if p["title"] == "Storage": p["gridPos"]["y"] = 13
        if p["title"] == "Disk I/O": p["gridPos"].update(x=0, y=14, w=24)
        if p["title"] == "Memory used": p["gridPos"].update(x=16, w=8)
        if p["title"] == "CPU usage" and p["type"] == "stat":  # one value per board, not one per container
            p["gridPos"].update(x=8, w=8)
            p["targets"] = [{"refId": "A", "datasource": PROM,
                             "expr": 'sum(rate(container_cpu_usage_seconds_total{job=~"$job",instance=~"$instance", name!=""}[$__rate_interval]))'
                                     ' / sum(machine_cpu_cores{job=~"$job",instance=~"$instance"}) * 100'}]
        if p["type"] == "timeseries":  # one line per container, not one per cgroup id (a restart starts a new one)
            for t in p["targets"]:
                t["expr"] = f'sum by (instance, name{", device" if "device" in t.get("legendFormat", "") else ""}) ({t["expr"].strip()})'
    # cAdvisor stamps machine_* with the time it last read the hardware (every 5 min), so a plain selector
    # often falls outside Prometheus's 5 min lookback and a board drops out.
    d = strings(d, lambda s: re.sub(r"(machine_\w+\{[^}]*\})", r"last_over_time(\1[10m])", s))
    # One row per container: how long it has been up and whether it keeps restarting.
    sel = 'job=~"$job",instance=~"$instance",name=~"$name",name!=""'
    cols = [("Up for", f"max by (name, instance) (time() - container_start_time_seconds{{{sel}}})", "s"),
            ("Restarts, 24 h", f"max by (name, instance) (changes(container_start_time_seconds{{{sel}}}[24h]))", "short"),
            ("CPU", f"sum by (name, instance) (rate(container_cpu_usage_seconds_total{{{sel}}}[5m])) * 100", "percent"),
            ("Memory", f"sum by (name, instance) (container_memory_working_set_bytes{{{sel}}})", "bytes")]
    d["panels"].append({"id": 900, "type": "table", "title": "Containers", "datasource": PROM, "gridPos": {"x": 0, "y": 21, "w": 24, "h": 12},
        "targets": [{"refId": chr(65 + i), "datasource": PROM, "expr": e, "format": "table", "instant": True} for i, (_, e, _) in enumerate(cols)],
        "transformations": [{"id": "merge", "options": {}}, {"id": "organize", "options": {
            "excludeByName": {"Time": True}, "renameByName": {"name": "Container", "instance": "Board",
                                                              **{f"Value #{chr(65 + i)}": c for i, (c, _, _) in enumerate(cols)}},
            "indexByName": {"name": 0, "instance": 1, **{f"Value #{chr(65 + i)}": i + 2 for i in range(len(cols))}}}}],
        "options": {"showHeader": True, "cellHeight": "sm", "footer": {"show": False}, "sortBy": [{"displayName": "Memory", "desc": True}]},
        "fieldConfig": {"defaults": {"custom": {"align": "auto", "filterable": False}}, "overrides": [
            {"matcher": {"id": "byName", "options": c}, "properties": [{"id": "unit", "value": u}] + (
                [{"id": "custom.cellOptions", "value": {"type": "color-text"}}, {"id": "color", "value": {"mode": "thresholds"}},
                 {"id": "thresholds", "value": {"mode": "absolute", "steps": [{"color": "green", "value": None}, {"color": "orange", "value": 1},
                                                                              {"color": "red", "value": 3}]}}] if c.startswith("Restarts") else [])}
            for c, _, u in cols]}})
    var(d, "job").update(hide=2)
    var(d, "instance").update(label="Board", multi=True, includeAll=True, allValue=".+", current={"text": "All", "value": "$__all"})
    var(d, "name").update(label="Container")
    return d

# ------------------------------------------------------------------------------------------- SSH (VoidQuark)
SSH_FILTERS = [  # upstream reads syslog lines ("sshd[123]: Failed …"); the journal has the bare message
    ('|="sshd[" ', ""), ('|="sshd["', ""),
    ('|~": Failed|: Invalid|: Connection closed by authenticating user"', '|~"^(Failed|Invalid|Connection closed by authenticating user)"'),
    ('|~": Invalid|: Connection closed by authenticating user|: Failed .* user"', '|~"^(Invalid|Connection closed by authenticating user|Failed .* user)"'),
    ('|~": Invalid|: Connection closed by authenticating user|: Failed"', '|~"^(Invalid|Connection closed by authenticating user|Failed)"'),
    ('|~": Invalid|: Failed .* user"', '|~"^(Invalid|Failed .* user)"'),
    ('|=": Connection closed by authenticating user"', '|~"^Connection closed by authenticating user"'),
    # sshd at LogLevel VERBOSE also logs "Accepted key ED25519 … found at …" for every login.
    ('|=": Failed"', '|~"^Failed"'), ('|=": Accepted"', '|~"^Accepted [^ ]+ for "'), ("pattern `<_> Accepted <_> for", "pattern `Accepted <_> for"),
    ('{$label_name=~"$label_value", job=~"$job", instance=~"$instance"}', '{job="journal", ident="sshd-session", host=~"$host"}'),
]

def ssh(d):
    d = common(d, "homelab-ssh", "SSH", LOKI, "Logins, failures and the IPs behind them, from sshd in each board's journal.")
    def fix(s):
        for a, b in SSH_FILTERS: s = s.replace(a, b)
        return re.sub(r"\binstance\b", "host", s) if ("count_over_time" in s or "{{" in s or "bytes_over_time" in s) else s
    for p in panels(d):
        for t in p.get("targets", []):
            for k in ("expr", "legendFormat"):
                if k in t: t[k] = fix(t[k])
    for p in panels(d):
        title = p.get("title")
        for t in p.get("targets", []):
            if p["type"] == "stat" and title in ("Total Opened Connection", "Total Failed Connection"):
                t["expr"] = t["expr"].replace("sum by(host) (", "sum (")  # one total, not six unlabeled tiles
            if title in ("SSH Log Lines", "SSH Log in bytes"):
                t["expr"] = f"sum({t['expr']})"
        p["title"] = {"Total Opened Connection": "Sessions opened", "Total Failed Connection": "Failed logins",
                      "Total Failed - Unique IP": "Failing IPs"}.get(title, title)
        for x in p.get("transformations", []):
            if title == "Total Failed - Unique IP" and x["id"] == "organize":
                x["options"]["excludeByName"] = {"label": True}  # upstream listed the author's own IPs here
        if p["type"] == "table" and any(x["id"] == "extractFields" for x in p.get("transformations", [])):
            # Grafana 13 log frames carry labelTypes and the stream labels: keep when, where, who and from where.
            p["transformations"] = [x for x in p["transformations"] if x["id"] != "organize"]
            i = next(i for i, x in enumerate(p["transformations"]) if x["id"] == "extractFields") + 1
            p["transformations"][i:i] = [
                {"id": "filterFieldsByName", "options": {"include": {"names": ["Time", "host", "username", "ip"]}}},
                {"id": "organize", "options": {"indexByName": {"Time": 0, "host": 1, "username": 2, "ip": 3},
                                               "renameByName": {"host": "Board", "username": "User", "ip": "IP"}}}]
    d["templating"]["list"] = [{"name": "host", "label": "Board", "type": "query", "datasource": LOKI,
                                "query": {"label": "host", "stream": '{job="journal", ident="sshd-session"}', "type": 1,
                                          "refId": "LokiVariableQueryEditor-VariableQuery"},
                                "definition": "host", "multi": True, "includeAll": True, "allValue": ".+",
                                "current": {"text": "All", "value": "$__all"}, "refresh": 2, "sort": 1}]
    return d

# ------------------------------------------------------------------------------------------- sources
APACHE = "Licensed under the Apache License, Version 2.0: https://www.apache.org/licenses/LICENSE-2.0"
def mit(holder):
    return f"""Licensed under the MIT License:

  Copyright (c) {holder}

  Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
  associated documentation files (the "Software"), to deal in the Software without restriction,
  including without limitation the rights to use, copy, modify, merge, publish, distribute,
  sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
  furnished to do so, subject to the following conditions:

  The above copyright notice and this permission notice shall be included in all copies or
  substantial portions of the Software.

  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
  NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
  NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
  DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT
  OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE."""

COMMON_CHANGES = "datasources pinned to this Grafana's, import fields removed, \"homelab\" tag, uid, title and description"
SOURCES = [
    ("community-node-exporter-full.json", "Node Exporter Full (grafana.com 1860)", "rfmoz/grafana-dashboards",
     "974cb9ef80d97ca45e084de717bb42b9307b347f", "prometheus/node-exporter-full.json", node_full, APACHE, ""),
    ("community-traefik.json", "Traefik Official Standalone Dashboard (grafana.com 17346)", "traefik/traefik",
     "c0b704e1b00ccf8def472c89211e7f26ac7a1fa4", "contrib/grafana/traefik.json", traefik,
     mit("2016-2020 Containous SAS; 2020-2024 Traefik Labs"), "Apdex and SLO panels use this Traefik's buckets (0.25 s, 1 s)."),
    ("community-boards.json", "Node Exporter Dashboard by starsliao (grafana.com 11074, generic JOB edition)", "starsliao/Prometheus",
     "d6b2d5e0cbadb5305c5673a63f6bf3237a51cb3f", "node_exporter/Node Exporter Dashboard 20240520 通用JOB分组版-1716347618609.json",
     boards, APACHE, "Translated from Chinese; origin_prometheus label removed; P99 table computed with subqueries instead of "
     "recording rules; process_* queries removed; temperature column and chart added; IP column and Name selector "
     "hidden (instance is the board name here); the author's host-specific overrides removed."),
    ("community-docker.json", "Docker overview, docker-mixin (Grafana Cloud Docker integration)", "grafana/jsonnet-libs",
     "620b8b415f64286bf6ff8fe28590c81549155044", "docker-mixin/dashboards_out/docker.json", docker,
     APACHE + " (Copyright (c) 2020 Grafana Labs)", "Network, disk usage and memory reservation panels removed; "
     "machine_* read with last_over_time; CPU stat over the selected boards; container series summed by name; board "
     "selector allows several; Containers table (uptime, restarts) added."),
    ("community-ssh.json", "SSH Logs (grafana.com 17514)", "voidquark/grafana-dashboards",
     "43ab053dcc29f04cda5a5e28b92d6b89ae3d1a8c", "loki/ssh-logs.json", ssh, mit("2022 VoidQuark"),
     "Queries read sshd messages from the journal (no syslog prefix); instance label is host; variables replaced by a board selector; "
     "totals summed over boards; three stat titles shortened; log tables show time, board, user and IP."),
]

notice = ["Third-party dashboards used in this directory. ../community.py downloads each at the commit shown and",
          "adapts it as listed; ../gen-dashboards.py places their panels in the Machines dashboard (boards, Docker, SSH,",
          "Node Exporter Full) and the Traefik dashboard (Traefik). Everything else is generated by ../gen-dashboards.py.", ""]
for out, name, repo, sha, path, adapt, lic, changes in SOURCES:
    d = adapt(fetch(repo, sha, path))
    OUT.mkdir(exist_ok=True)
    (OUT / out).write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
    notice += [out, f"  {name}", f"  https://github.com/{repo}/blob/{sha}/{path}", "  " + lic.replace("\n", "\n  ").replace("\n  \n", "\n\n"),
               f"  Changes: {COMMON_CHANGES}." + (f" {changes}" if changes else ""), ""]
    print(f"{out}: {sum(1 for p in panels(d) if p.get('type') != 'row')} panels")
NOTICE.write_text("\n".join(notice))
