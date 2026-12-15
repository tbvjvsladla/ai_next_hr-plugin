#!/bin/bash
# openpyxl 이 설치된 Python 인터프리터를 자동 선택해 -B 옵션으로 스크립트를 실행한다.
set -e
for cand in python python3; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c "import openpyxl" >/dev/null 2>&1; then
    exec "$cand" -B "$@"
  fi
done
if command -v uv >/dev/null 2>&1; then
  exec uv run --offline --no-project --with openpyxl python -B "$@"
fi
exec python3 -B "$@"
