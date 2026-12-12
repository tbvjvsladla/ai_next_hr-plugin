# hr-plugin

인사 데이터 엑셀로 퇴직 위험의 참고 지표를 계산하고 담당자용과 공유용 대시보드를 만드는 Claude Code 플러그인입니다. 점수를 계산할 정보가 충분하지 않은 직원은 미분류로 표시합니다.

| 스킬 | 사용 시점 |
|---|---|
| `hr-risk-analysis` | 매월 초 인사 데이터 엑셀(재직자·월별 근태·평가)로 직원·조직별 퇴직 위험 등급, 요약, `퇴직위험_결과_YYYYMM.xlsx`가 필요할 때 |
| `hr-risk-dashboard` | 분석 결과로 담당자용(`dashboard.html`)·공유용(`dashboard_share.html`) 대시보드를 만들 때 |

## 설치 (Claude Code)

GitHub 저장소를 복제할 수 있는 계정으로 아래 명령을 실행합니다. 엑셀 파일을 읽으려면 Python 3과 `openpyxl`이 필요합니다.

```
/plugin marketplace add git@github.com:tbvjvsladla/ai_next_hr-plugin.git
/plugin install hr-plugin@hr-team
```

## 사용 예시

- “기준일 2026-04-30 기준으로 인사 엑셀을 분석하고, 등급별 인원과 주요 지표를 요약해 줘.”
- “분석에서 만든 `results.json`으로 담당자용과 공유용 대시보드를 만들어 줘.”
- “분석 결과와 기준일이 같은 원본 엑셀을 연결해 월별 근태 추이가 포함된 대시보드를 만들어 줘.”

## 구조
스킬 정본은 `skills/`에 두고 `.agents/skills/`(Antigravity `agy`)와 `.claude/skills/`(Claude Code)는 상대 심볼릭 링크로 연결해 두 하네스가 같은 스킬을 씁니다.

이름·사번은 출력에 포함되지 않으며(익명 ID만 사용), 결과는 인사 판단의 참고용입니다.
