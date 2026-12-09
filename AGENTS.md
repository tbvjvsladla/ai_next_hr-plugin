# AGENTS.md

이 파일은 `hr_risk_skill` 워커 프로젝트의 진입 지침 정본이다. `CLAUDE.md`는 `@AGENTS.md` 1줄 래퍼로 이 파일을 그대로 불러온다.

## 프로젝트 목적

Week2 실습 핸드북("Claude Code로 HR 퇴사 위험 관리 대시보드 플러그인 구축")을 바탕으로 HR 퇴사 위험 분석 스킬과 대시보드 스킬을 제작·검증하는 작업 공간이다.

- **실습 목표 자료**: `goal/index.html` (Notion 실습 핸드북 로컬 렌더링본)
- **합성 데이터**: `goal/assets/HR_합성데이터_픽스쳐랩스_2026-04-30.xlsx`
- **예시 참고 자료**: `goal/assets/bad_skill_prompt_example.html`, `goal/assets/good_skill_prompt_example.html`

## 범용 스킬 설계 원칙 (후속 이식 전제)

이 프로젝트에서 제작한 최종 산출물 스킬은 마지막 단계에서 상위 지휘 프로젝트(`ai_next_agent`)에 설치되어 **Claude Code와 Antigravity CLI(`agy`) 양쪽에서 모두 동작**해야 한다.

- 스킬 정본은 `skills/<name>/SKILL.md`에 두고, frontmatter에 `name`과 `description`을 명시한다.
- 발견용 어댑터 링크는 `.agents/skills/<name>`과 `.claude/skills/<name>`에 상대 경로 심볼릭 링크(`../../skills/<name>`)로 둔다.
- 스킬 본문에는 특정 하네스 전용 도구 이름이나 전용 경로만 단독으로 고정하지 않고, 작업 의도와 범용 절차(필요 시 하네스별 예시 병기)로 작성한다.
- Claude Code 플러그인 패키징(`.claude-plugin/`)을 만들더라도 스킬 본문 정본은 하네스 중립으로 유지한다.

## 작업 및 경계 규칙

- 이 프로젝트 루트(`/home/ash/ws_docker/ai_next_agent/project/hr_risk_skill`) 밖의 파일은 명시적 승인 없이 수정하지 않는다.
- `goal/` 디렉토리의 원본 실습 자료와 합성 데이터는 읽기 전용 참고 자료로 취급하며 덮어쓰지 않는다.
- 원격 발행(`git push`), 이력 파괴(`git reset --hard`, `git clean -f`), 전역 설정(`~/.claude`, `~/.gemini`, `~/.codex`) 수정은 사용자 승인 없이 수행하지 않는다.
