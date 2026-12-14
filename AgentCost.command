#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
umask 077
report="agentcost-$(date +%Y%m%d-%H%M%S)-$$.html"
options=(-o "$report")
if [[ -f rates.json ]]; then
  options+=(--rates rates.json)
fi
if [[ -f subscription.json ]]; then
  options+=(--subscription subscription.json)
fi
if ! command -v python3 >/dev/null; then
  echo "请先安装 Python 3.9 或更高版本。"
  exit 1
fi
python3 -B agentcost.py "${options[@]}"
/usr/bin/open "$report"
