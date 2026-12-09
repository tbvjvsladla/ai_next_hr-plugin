# hr-plugin

인사 데이터 엑셀로 퇴직 위험을 상/중/하로 분류하고 대시보드까지 만드는 플러그인입니다.

| 스킬 | 사용 시점 |
|---|---|
| `hr-risk-analysis` | 매월 초 인사 데이터 엑셀(재직자·월별 근태·평가)로 직원·조직별 퇴직 위험 등급, 요약, `퇴직위험_결과_YYYYMM.xlsx`가 필요할 때 |
| `hr-risk-dashboard` | 분석 결과로 담당자용(`dashboard.html`)·공유용(`dashboard_share.html`) 대시보드를 만들 때 |

## 설치 (Claude Code)
```
/plugin marketplace add git@github.com:tbvjvsladla/ai_next_hr-plugin.git
/plugin install hr-plugin@hr-team
```

## 구조
스킬 정본은 `skills/`에 두고 `.agents/skills/`(Antigravity `agy`)와 `.claude/skills/`(Claude Code)는 상대 심볼릭 링크로 연결해 두 하네스가 같은 스킬을 씁니다.

이름·사번은 출력에 포함되지 않으며(익명 ID만 사용), 결과는 인사 판단의 참고용입니다.
