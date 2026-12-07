#!/usr/bin/env bash
set -euo pipefail

LOGFILE="${1:?usage: log_decision.sh <logfile> <phase> <decision> <why> <evidence> <result>}"
PHASE="${2:?missing phase}"
DECISION="${3:?missing decision}"
WHY="${4:?missing why}"
EVIDENCE="${5:?missing evidence}"
RESULT="${6:?missing result}"

sanitize() {
  local s="$1"
  s="${s//$'\t'/ }"
  s="${s//$'\n'/ }"
  s="${s//$'\r'/ }"
  case "$s" in
    =*|+*) s="'$s" ;;
    -*|@*) s="'$s" ;;
  esac
  printf '%s' "$s"
}

if [[ ! -f "$LOGFILE" ]]; then
  printf 'ts\tphase\tdecision\twhy\tevidence\tresult\n' > "$LOGFILE"
fi

TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
printf '%s\t%s\t%s\t%s\t%s\t%s\n' \
  "$TS" \
  "$(sanitize "$PHASE")" \
  "$(sanitize "$DECISION")" \
  "$(sanitize "$WHY")" \
  "$(sanitize "$EVIDENCE")" \
  "$(sanitize "$RESULT")" >> "$LOGFILE"
