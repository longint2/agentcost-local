#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
umask 077
echo "启用公开价格表的每日启动检查，不会扫描日志。"
echo "Enabling daily price checks on startup. No usage logs will be read."
python3 -B agentcost.py --updates on
