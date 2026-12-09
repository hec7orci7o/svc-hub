#!/bin/sh
# ponytail: no-op replacement for the image's /opt/airprint/airprint-generate.py.
#
# drpsychick/airprint-bridge unconditionally runs printer-update.sh, which on every
# printers.conf change writes a static /etc/avahi/services/AirPrint-<printer>.service.
# That file has NO "URF=" TXT record, so iOS discovers a SECOND, non-AirPrint-capable
# entry for the same queue and silently fails to print from it (it polls
# Get-Printer-Attributes forever but never sends the job). CUPS's own dnssd already
# advertises the printer WITH URF (CUPS_SHARE_PRINTERS=yes), so the generated file is a
# duplicate that breaks printing for any client that latches onto it.
#
# Bind-mounted read-only over the real generator so it produces nothing. printer-update.sh
# still runs and still "rm"s the stale AirPrint-*.service on changes; only the regeneration
# is neutralised. Rely on CUPS native dnssd for AirPrint.
exit 0
