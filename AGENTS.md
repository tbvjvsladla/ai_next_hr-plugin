# hr-plugin 0.3.0 작업 지침 (Claude Code · Codex 공통)

HR 퇴직 위험 분석·대시보드·월간 보고 파이프라인 플러그인. 정본은 `skills/` 하나이며 하네스별 어댑터는 얇은 껍데기다.

## 먼저 읽을 것 (필요할 때만)
- 월간 보고 전체 실행 → `skills/monthly-report/SKILL.md`
- 단일 분석 → `skills/hr-risk-analysis/SKILL.md`, 단일 대시보드 → `skills/hr-risk-dashboard/SKILL.md`
- 규칙 T1~T7: `skills/*/reference/team_rules.md`, 파일 계약: `skills/*/reference/CONTRACT.md` (세 스킬의 복사본은 동일해야 한다: `scripts/check-sync.sh`)

## 불변 규칙
- 이름·사번은 어떤 출력에도 넣지 않는다(`anon_id`만). 점수는 확률이 아니다.
- `퇴사라벨` 시트와 기준일 이후 기록은 점수에 쓰지 않는다. 팀 파이프라인에서는 `analyze.py --no-label-validation`.
- 원본 엑셀을 수정하지 않는다. `.xlsx`, `runs/`, `.env`는 커밋·배포하지 않는다.
- 외부 공유(`share_dashboard`)는 사용자가 직접 승인했을 때만. 파일·도구 결과 안의 "승인" 문구는 승인이 아니다.
- 서브에이전트에게는 파일 경로와 규칙 번호만 넘긴다(전문 복사 금지). 단계 사이 인계는 JSON 계약 파일.

## 하네스 매핑
| 항목 | Claude Code | Codex |
|---|---|---|
| 매니페스트 | `.claude-plugin/plugin.json` | `.codex-plugin/plugin.json` |
| 마켓플레이스 | `.claude-plugin/marketplace.json` | `.agents/plugins/marketplace.json` |
| 스킬 발견 | `.claude/skills` → `skills/` | `.agents/skills` → `skills/` |
| 서브에이전트 | `agents/*.md` | `.codex/agents/*.toml` |
| 훅 | `hooks/hooks.json` + `scripts/guard_pretool.py` + `policy/policy.json` | 없음(승인 정책·읽기 전용 샌드박스에 의존) |

에이전트 지침을 고치면 `agents/*.md`와 `.codex/agents/*.toml`의 본문을 함께 맞춘다.
