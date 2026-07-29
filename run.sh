#!/usr/bin/env bash
# 一鍵執行：資料取得 → Spark 原生處理+向量化回測 → 各階段落地 → 最終 CSV
set -euo pipefail
cd "$(dirname "$0")"

export JAVA_HOME="${JAVA_HOME:-/opt/homebrew/opt/openjdk@17}"
export PATH="$JAVA_HOME/bin:$PATH"

python3 src/main.py
