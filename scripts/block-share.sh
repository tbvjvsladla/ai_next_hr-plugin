#!/bin/bash
# PreToolUse(Bash) 훅: (1) 전사 공유 명령 share_dashboard (2) .xlsx를 git add/commit 하는 명령을 거부한다.
# jq가 없어도 동작한다(원문 grep). 판단이 애매하면 통과시키되, 두 패턴은 보수적으로 막는다.
INPUT=$(cat)
REASON=""
if printf '%s' "$INPUT" | grep -q "share_dashboard"; then
  REASON="공유는 사람이 메인 대화에서 직접 승인해야 합니다."
fi
if printf '%s' "$INPUT" | grep -Eq 'git +(add|commit)' && printf '%s' "$INPUT" | grep -q '\.xlsx'; then
  REASON="데이터 엑셀(.xlsx)은 저장소에 올리지 않습니다."
fi
if [ -n "$REASON" ]; then
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"%s"}}\n' "$REASON"
fi
exit 0
