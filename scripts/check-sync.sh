#!/bin/bash
# skills/*/reference/ 의 team_rules.md, CONTRACT.md 세 벌이 같은지, 민감 파일이 없는지 점검한다.
cd "$(dirname "$0")/.." || exit 2
rc=0
for f in team_rules.md CONTRACT.md; do
  for s in hr-risk-dashboard monthly-report; do
    cmp -s "skills/hr-risk-analysis/reference/$f" "skills/$s/reference/$f" || { echo "DIFF $s/$f"; rc=1; }
  done
done
bad=$(find . -path ./.git -prune -o \( -name '*.xlsx' -o -name runs -o -name '.env*' -o -name '__pycache__' \) -print)
[ -n "$bad" ] && { echo "SENSITIVE:"; echo "$bad"; rc=1; }
[ $rc -eq 0 ] && echo "OK"
exit $rc
