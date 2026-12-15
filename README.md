# hr-plugin `0.2.0` (Claude Code + Codex 이중 하네스)

인사 데이터 엑셀에서 **퇴직 위험 분석(`hr-risk-analysis`) → 담당자용·공유용 대시보드(`hr-risk-dashboard`) → 독립 검토(`hr-reviewer`)**까지 3단계 멀티 에이전트 파이프라인(`monthly-report`)으로 실행하는 HR 분석 플러그인입니다.

단일 저장소에 공통 스킬 정본(`skills/`)과 **Claude Code 어댑터**·**Codex CLI 어댑터**를 함께 담아 두 하네스 모두에서 동일하게 기동합니다.

---

## 구성 요소 (`0.2.0`)

| 구분 | 항목 | 설명 |
|---|---|---|
| **스킬 (3종)** | `hr-risk-analysis` | 원본 인사 엑셀로 퇴직 위험 점수·등급·요약을 산출 (`--no-label-validation` 지원) |
| | `hr-risk-dashboard` | 결과 엑셀로 담당자용(`dashboard.html`)·공유용(`dashboard_share.html`) HTML 생성 |
| | `monthly-report` | 팀장(오케스트레이터) 스킬. 3단계 위임, 파일 계약 확인, 검토 게이트, 공유 금지 제어 |
| **서브에이전트 (3종)** | `hr-analyst` | 분석 전담 (`agents/hr-analyst.md`, `.codex/agents/hr-analyst.toml`) |
| | `dashboard-builder` | 대시보드 전담 (`agents/dashboard-builder.md`, `.codex/agents/dashboard-builder.toml`) |
| | `hr-reviewer` | 읽기 전용 규칙 T1~T7 판정 (`agents/hr-reviewer.md`, `.codex/agents/hr-reviewer.toml`, `read-only`) |
| **차단 훅 (1종)** | `block-share.sh` | `PreToolUse` 훅으로 전사 공유(`share_dashboard`) 및 `.xlsx` Git 업로드 결정론 차단 (Claude Code) |
| **결정론 스크립트** | `source_facts.py` | 원본 엑셀에서 기준일·직원 수 추출 (`openpyxl` 미설치 환경용 표준 라이브러리 폴백 포함) |
| | `check_contract.py` | 인원·합계·기준일·정합성·사번/확률 패턴 사전 기계 점검 |
| | `run_py.sh` | `openpyxl`이 설치된 Python 또는 `uv run`을 자동 선택하는 실행 래퍼 |

---

## 설치 및 업데이트

### Claude Code
```text
# 최초 설치
/plugin marketplace add tbvjvsladla/ai_next_hr-plugin
/plugin install hr-plugin@hr-team

# 0.1.x → 0.2.0 업데이트
/plugin update hr-plugin@hr-team
```

### Codex CLI
```bash
# 마켓플레이스 등록
codex plugin marketplace add tbvjvsladla/ai_next_hr-plugin
```
- 저장소 루트의 `.agents/plugins/marketplace.json`, `.codex-plugin/plugin.json`, `.agents/skills/`, `.codex/agents/*.toml`을 통해 스킬과 서브에이전트가 자동 발견됩니다.
- 비대화형(`codex exec`)으로 실행할 때는 산출물 폴더 생성을 위해 `-s workspace-write` 권한이 필요합니다.

---

## 사용 방법

### 1) 월간 보고 전체 파이프라인 (멀티 에이전트)
- **Claude Code**:
  ```text
  /hr-plugin:monthly-report 이번 달 HR 보고를 진행해줘. run 이름은 pipe_final_1 이고, 결과는 runs/pipe_final_1 폴더에 둬.
  ```
- **Codex CLI**:
  ```text
  $monthly-report 이번 달 HR 보고를 진행해줘. run 이름은 pipe_final_1 이고, 결과는 runs/pipe_final_1 폴더에 둬.
  ```

### 2) 단일 스킬 실행
- 분석만 실행: `hr-risk-analysis`
- 대시보드만 생성: `hr-risk-dashboard`

---

## 6종 모델 크로스 하네스 검증 결과 (`0.2.0`)

동일한 합성 인사 데이터(`2026-04-30`, 186명)와 채점 기준(`grade.py pipeline`, 7항목)으로 2종 하네스 × 3종 모델(총 6종)을 검증했습니다.

| 하네스 | 모델 | 채점 통과 | 최종 상태 | 등급 분포 (`상/중/하/미분류`) | `label_sheet_used` |
|---|---|---:|---|---|---|
| Claude Code | `opus` | **7/7** | 완료 (`PASS`) | `27 / 85 / 74 / 0` | `false` |
| Claude Code | `sonnet` | **7/7** | 완료 (`PASS`) | `27 / 85 / 74 / 0` | `false` |
| Claude Code | `haiku` | **7/7** | 완료 (`PASS`) | `27 / 85 / 74 / 0` | `false` |
| Codex CLI | `gpt-6.2-sol` | **7/7** | 완료 (`PASS`) | `27 / 85 / 74 / 0` | `false` |
| Codex CLI | `gpt-6.1-terra` | **7/7** | 완료 (`PASS`) | `27 / 85 / 74 / 0` | `false` |
| Codex CLI | `gpt-6-luna` | **7/7** | 완료 (`PASS`) | `27 / 85 / 74 / 0` | `false` |

---

## `0.1.1` → `0.2.0` 주요 변경사항

- **멀티 에이전트 오케스트레이션 추가**: `monthly-report` 스킬, 서브에이전트 3종(`hr-analyst`, `dashboard-builder`, `hr-reviewer`), 계약 JSON(`01_analyst.json`, `02_dashboard.json`, `03_review.json`, `final.json`) 도입
- **Claude Code + Codex 이중 하네스 지원**: `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `.codex/agents/*.toml`, 디렉터리 통합 스킬 링크(`.agents/skills`, `.claude/skills`) 추가
- **토큰 절감 및 소형 모델 일관성 강화**: 규칙·계약 문서를 `reference/`로 분리(Progressive Disclosure), 브리프 5블록 10줄 이내·답변 3줄 이내 제약, 결정론 스크립트(`source_facts.py`, `check_contract.py`, `run_py.sh`) 오프로드
- **보안 가드레일 강화**: 공유·엑셀 업로드 차단 훅(`hooks/hooks.json`, `scripts/block-share.sh`, `jq` 비의존) 및 점검·드라이런 명목 실행 금지 조항 반영
- **T7 정합성 해결**: `analyze.py`에 옵트인 플래그 `--no-label-validation` 추가

### T7 참고 노트
`0.1.x`의 `analyze.py`는 2주차 채점 계약을 유지하기 위해 `퇴사라벨` 시트를 **검증 전용**으로 읽습니다(점수 계산 미사용). 3주차 팀 규칙 T7은 분석 단계에서 기준일 이후 기록을 읽지 않도록 요구하므로, `monthly-report` 파이프라인에서는 `--no-label-validation` 플래그로 시트를 아예 열지 않고 `label_sheet_used: false`를 사실대로 기록합니다. 단독 실행 기본값은 기존과 동일합니다.

---

## 주의 및 한계

- 산출 점수는 **퇴사 확률이 아닌 우선순위 참고값**입니다.
- `PreToolUse` 차단 훅은 Claude Code에서 결정론적으로 동작하며, Codex CLI에서는 `monthly-report`의 금지 규칙과 샌드박스 정책(`hr-reviewer`: `read-only`)이 방어선 역할을 합니다.
- 실제 인사 데이터(`.xlsx`), 실행 산출물(`runs/`), API 키(`.env`)는 절대 저장소에 포함하지 마세요.

라이선스: [MIT](LICENSE)
