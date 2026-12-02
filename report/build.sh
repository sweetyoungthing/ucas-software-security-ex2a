#!/usr/bin/env bash
# 构建报告。首次会创建 .venv-report 并安装依赖。
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x .venv-report/bin/python ]]; then
    python3 -m venv .venv-report
    .venv-report/bin/pip install -q --upgrade pip
    .venv-report/bin/pip install -q weasyprint==70.0 python-docx PyMuPDF
fi

export DYLD_FALLBACK_LIBRARY_PATH="/opt/homebrew/lib:${DYLD_FALLBACK_LIBRARY_PATH:-}"
./.venv-report/bin/python build_report.py
