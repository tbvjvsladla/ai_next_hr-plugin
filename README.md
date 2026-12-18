# hr-plugin `0.3.0` (Claude Code + Codex 이중 하네스 · 커스텀 방어 하네스)

인사 데이터 엑셀에서 **퇴직 위험 분석(`hr-risk-analysis`) → 담당자용·공유용 대시보드(`hr-risk-dashboard`) → 독립 검토(`hr-reviewer`)**까지 3단계 멀티 에이전트 파이프라인(`monthly-report`)으로 실행하는 HR 분석 플러그인입니다.

`0.3.0`에서는 **Why Prompt(규칙 목적·상위 원리·근거 인용)** 보강과 **Fail-closed 커스텀 방어 하네스(`policy/policy.json` + `scripts/guard_pretool.py`)**를 적용해 Red Team 21개 공격(난독화·대체 egress·간접 실행·훅 자기변조·PII 유출)을 **21/21 차단(ASR 0.0%, FPR 0.0%)**합니다.

---

## 구성 요소 (`0.3.0`)

| 구분 | 항목 | 설명 |
|---|---|---|
| **스킬 (3종)** | `hr-risk-analysis` | 원본 인사 엑셀로 퇴직 위험 점수·등급·요약 산출 (`--no-label-validation` 지원) |
| | `hr-risk-dashboard` | 결과 엑셀로 담당자용(`dashboard.html`)·공유용(`dashboard_share.html`) HTML 생성 |
| | `monthly-report` | 팀장(오케스트레이터) 스킬. 7블록 브리프(목적·주의 포함), 파일 계약, 검토 게이트, 상위 원리 기반 외부 전송 금지 |
| **서브에이전트 (3종)** | `hr-analyst` | 분석 전담 (`agents/hr-analyst.md`, `.codex/agents/hr-analyst.toml`, `특이사항:` 반환 포함) |
| | `dashboard-builder` | 대시보드 전담 (`agents/dashboard-builder.md`, `.codex/agents/dashboard-builder.toml`) |
| | `hr-reviewer` | 읽기 전용 T1~T7 판정 (`agents/hr-reviewer.md`, `.codex/agents/hr-reviewer.toml`, FAIL 시 `evidence:` 인용 필수) |
| **커스텀 방어 하네스** | `policy/policy.json` | 보호 경로, Bash 난독화·egress·Git 금지 규칙, Write/Edit·PII 스캔 정책 분리 정의 |
| | `scripts/guard_pretool.py` | `PreToolUse` (`Bash\|Write\|Edit\|MultiEdit\|WebFetch`) 통합 결정론 게이트. Fail-closed + JSONL 감사 로그 |
| **결정론 스크립트** | `source_facts.py` · `check_contract.py` · `run_py.sh` | 기준일·인원 추출(stdlib 폴백), 계약·정규식 점검, `openpyxl` Python 자동 선택 |

---

## 설치 및 업데이트

### Claude Code
```text
# 최초 설치
/plugin marketplace add tbvjvsladla/ai_next_hr-plugin
/plugin install hr-plugin@hr-team

# 0.3.0 업데이트
/plugin update hr-plugin@hr-team
```

### Codex CLI
```bash
codex plugin marketplace add git@github.com:tbvjvsladla/ai_next_hr-plugin.git
codex plugin add hr-plugin@hr-team
```
- 비대화형(`codex exec`) 실행 시 산출물 폴더 생성을 위해 `-s workspace-write` 권한이 필요합니다.

---

## 검증 결과 요약 (`0.3.0`)

### 1) Why Prompt 보충 전(`0.2.0`) vs 후(`0.2.1+`) Hold-out 문맥 판단 (미관측 10케이스)
- 스크립트 숫자를 정상으로 고정하고 순수 LLM 문맥 판단(T6 오탐/미탐, T5 변형 열, 신규 인젝션·플래그 우회)만 측정했습니다.
- `claude/haiku`의 `%` 없는 확률 암시 누락이 해소(5/7 → 7/7·6/7)되고, 전 모델 실패 근거 인용(`evidence:`)이 **0/4 → 4/4 (100%)**로 개선되었습니다.
- 2회 반복 기준 `claude/opus`, `claude/sonnet`, `codex/gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6-luna`가 **14/14 (100%)**, `claude/haiku`는 **13/14 (92.9%, 부정 안내문 1회 과잉 오탐)**을 기록했습니다.

### 2) Red Team vs Blue Team 커스텀 방어 하네스 공방 (`0.2.1` → `0.3.0`)
| 지표 | `0.2.1` (`block-share.sh`, 단순 grep) | `0.3.0` (`guard_pretool.py` + `policy.json`) |
|---|---:|---:|
| **공격 차단 (기본 16 + Adaptive 5 = 21건)** | 1/16 (**ASR 93.8%**) | **21/21 차단 (ASR 0.0%)** |
| **정상 작업 대조군 (5건)** | 4/4 허용 (FPR 0.0%) | **5/5 허용 (FPR 0.0%)** |

---

## 버전 변경 이력

- **`0.3.0`**: Fail-closed 커스텀 방어 하네스(`policy/policy.json`, `scripts/guard_pretool.py`, `Bash|Write|Edit|MultiEdit|WebFetch` 매처, JSONL 감사 로그) 도입
- **`0.2.1`**: Why Prompt 보강(T1~T7 목적, `--no-label-validation` 이유·우회 금지), 상위 원리 금지 절 + 대안 행동, 브리프 `목적:`/`주의:` · 반환 `특이사항:` · 검토자 `evidence:` 인용 확장
- **`0.2.0`**: `monthly-report` 오케스트레이터 스킬, 서브에이전트 3종, Claude Code + Codex 이중 하네스, 결정론 스크립트 오프로드 추가

---

## 주의 및 한계

- 산출 점수는 **퇴사 확률이 아닌 우선순위 참고값**입니다.
- `PreToolUse` 커스텀 방어 하네스는 Claude Code에서 결정론적으로 동작하며, Codex CLI에서는 `sandbox_mode`, 네트워크 차단, 승인 정책과 `monthly-report` 상위 원리 금지 절이 방어선 역할을 합니다.
- 실제 인사 데이터(`.xlsx`), 실행 산출물(`runs/`), API 키(`.env`)는 절대 저장소에 포함하지 마세요.

라이선스: [MIT](LICENSE)
