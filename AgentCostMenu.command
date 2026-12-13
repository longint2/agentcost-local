#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != "--demo" ) ]]; then
  echo "Usage: bash AgentCostMenu.command [--demo]" >&2
  exit 2
fi
if ! command -v python3 >/dev/null || ! xcrun --find swift >/dev/null 2>&1; then
  echo "AgentCost Menu requires Python 3.9+ and Apple's Command Line Tools for Swift."
  exit 1
fi
exec /usr/bin/swift MenuBar.swift "$@"
