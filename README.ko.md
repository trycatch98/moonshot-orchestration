[English](./README.md) | [한국어](./README.ko.md)

# Moonshot orchestration

`moonshot-orchestration`은 여러 코딩 에이전트가 함께 일하는 방법을 정하는 스킬입니다.
작업을 이끄는 에이전트를 **코디네이터**, 일을 나눠 맡는 에이전트를 **워커**라고 부릅니다.

코디네이터는 워커를 부르기 전에 한 가지를 묻습니다. **“어떤 결과를 확인하면 지금의 결정을 바꿀까?”**
어떤 결과가 나와도 선택이 같다면 남은 검사를 직접 마칩니다.

| 작업 방식 | 언제, 어떻게 쓰나요? |
| --- | --- |
| Direct · 직접 처리 | 간단한 질문이나 순서대로 해야 하는 일은 코디네이터가 혼자 처리합니다. |
| Split · 나눠서 작업 | 독립된 부분을 워커 2~4명이 나눠 맡습니다. 각 부분을 확인한 뒤 합쳐서도 잘 작동하는지 검사합니다. |
| Compete · 대안 비교 | 주력 워커(Main) 1~3명이 서로 다른 예측을 시험합니다. **Moonshot 탐색**을 맡은 한 명은 당연하게 여긴 전제부터 다시 살핍니다. 모든 대안에 같은 합격 기준을 적용합니다. |
| 조건부 Evolve · 한 번 더 개선 | 구체적인 문제가 남아 있고, 고칠 방법을 뒷받침하는 근거가 있으며, 전체 검사를 다시 할 시간이 있을 때만 한 번 더 시도합니다. |

**완료 ≠ 합격**입니다. 워커가 일을 마쳐도 코디네이터는 필수 검사를 통과했는지,
기존 데이터가 그대로 남았는지 확인합니다. 기준을 충족하는 대안이 없으면 모두 보류할 수 있습니다.

## Orca 및 각 에이전트에서의 동작 방식

`sync.py install`은 선택한 코딩 에이전트의 설정 폴더에 스킬과 참고 문서를 함께 설치합니다.
Orca에서 `SKILL.md`를 읽는 주체는 **코디네이터로 실행한 코딩 에이전트**입니다.
Antigravity, Codex CLI, Claude Code 등이 이 역할을 맡습니다. Orca 자체는 스킬 파일을 읽지 않습니다.

실행 환경을 `auto`로 두면 코디네이터가 현재 쓸 수 있는 기능에 맞춰 어댑터 하나를 고릅니다.
어댑터는 환경별 작업 방법을 담은 안내서입니다.

- **Orca** — 현재 세션에서 작업 분배 기능을 쓸 수 있으면 실행할 때 `ORCA skills get orchestration`으로
  설치된 버전에 맞는 안내서를 불러옵니다. 여기서 `ORCA`는 어댑터가 고른 실행 파일을 뜻합니다.
- **네이티브 서브에이전트** — Orca의 작업 분배 기능을 쓰지 않을 때는 코딩 에이전트에 내장된
  하위 에이전트나 팀 기능을 사용합니다.
- **단독 실행(폴백)** — 사용자가 혼자 처리해 달라고 했거나 병렬 실행 도구가 없으면
  한 에이전트가 여러 실험을 차례로 진행하고, 혼자 진행한 사실을 결과에 밝힙니다.

## 빠른 시작

저장소 최상위 폴더에서 실행하세요. 아래 예시는 Codex CLI용입니다. 다른 에이전트를 쓰면
`codex`를 표의 대상 이름으로 바꾸세요. `--dry-run`으로 바뀔 내용을 먼저 확인한 뒤 설치하세요.

```sh
python3 scripts/sync.py status
python3 scripts/sync.py install --dry-run --target codex
python3 scripts/sync.py install --target codex
python3 scripts/sync.py status --target codex
```

| 설치 환경 | 대상 이름 | 설치 경로 |
| --- | --- | --- |
| Antigravity | `antigravity` | `~/.gemini/config/skills/moonshot-orchestration/` |
| Claude Code | `claude` | `~/.claude/skills/moonshot-orchestration/` |
| Codex CLI | `codex` | `~/.codex/skills/moonshot-orchestration/` |
| Cursor | `cursor` | `~/.cursor/skills/moonshot-orchestration/` |
| 공용 `.agents/` | `agents` | `~/.agents/skills/moonshot-orchestration/` |

`status`와 `install`은 대상을 생략하면 `auto`로 기존 설정 폴더를 찾습니다. Codex와 공용 설정 폴더가
둘 다 있으면 처음 설치할 때는 중복을 피하려고 `~/.agents/skills/`에만 설치합니다.
이미 한 곳에 설치했다면 그 위치를 유지합니다. `codex` 대상에서 삭제해도 Codex는 공용 폴더에
남은 스킬을 찾을 수 있습니다. `status`와 `uninstall`은 남아 있는 복사본을 알려 줍니다.

Antigravity에는 `~/.gemini/config/rules/moonshot-orchestration.md`도 설치합니다.
`--no-rule`을 붙이면 규칙 설치를 건너뜁니다. 이미 설치한 규칙은 그대로 남습니다.

홈 폴더마다 로컬 잠금 파일이 있어 여러 `sync.py`가 동시에 실행돼도 한 번에 하나씩만 파일을 씁니다.
여러 곳에 설치할 때는 `python3 scripts/sync.py install --targets claude,cursor`처럼 한 번에 실행하는 편이 좋습니다.

## 개인 기본 워커 프로필(선택 사항)

공용 스킬은 특정 모델에 묶이지 않습니다. 이 컴퓨터에서만 사용할 기본값을 정하려면 다음 명령을 실행하세요.

```sh
python3 scripts/sync.py init-profile
```

설치 도구가 [프로필 예시](./profiles/profile.example.md)를 복사해
`~/.config/moonshot-orchestration/profile.md`를 만듭니다. 이미 프로필이 있으면 기본적으로 그대로 둡니다.
개인 파일을 열어 필요한 항목만 바꾸세요.
비밀번호나 API 키는 넣지 마세요. 개인 파일을 공용 저장소에 올리지 마세요.

| 항목 | 기본값 | 뜻 |
| --- | --- | --- |
| `runtime` | `auto` | 실행 환경을 자동으로 선택합니다. 직접 고르려면 `orca`, `native-subagents`, `single-agent` 중 하나를 씁니다. |
| `max_workers` | `4` | 동시에 쓸 수 있는 최대 워커 수입니다. `1`이면 한 명까지만 일을 맡기고 나머지는 코디네이터가 직접 합니다. `0`이면 혼자 처리합니다. |
| `worker_agent` | `inherit` | 현재 에이전트를 따릅니다. 필요하면 `codex`, `claude`, `antigravity` 등 사용 가능한 에이전트를 지정합니다. |
| `worker_model` | `inherit` | 선택한 에이전트의 모델을 따릅니다. 직접 고를 때는 제공업체가 정한 모델 ID를 씁니다. |
| `worker_effort` | `inherit` | 모델이 얼마나 깊게 생각할지 정합니다. `worker_model`을 직접 지정할 때만 바꾸세요. |

Moonshot 탐색에만 다른 설정을 쓰려면 `moonshot_agent`, `moonshot_model`, `moonshot_effort`를 바꾸세요.
세 항목의 기본값은 모두 `inherit`입니다. 같은 에이전트라면 일반 워커 설정을 따릅니다.
이때도 모델을 지정해야 추론 강도를 바꿀 수 있습니다. 사용자 요청이나 프로필에서 에이전트를 바꾸면
이전 모델과 추론 강도는 지웁니다. 새 에이전트에 쓸 모델을 지정하지 않으면 새 에이전트의 기본값을 씁니다.
모델을 지정할 때는 추론 강도도 함께 정할 수 있습니다.

항목마다 **사용자 프롬프트 > 개인 프로필 > 호스트 기본값** 순으로 적용합니다.
예를 들어 프로필에서 워커를 4명까지 허용해도 “이번에는 혼자 해 줘”라고 요청하면 혼자 처리합니다.
사용 중인 도구가 지원하지 않는 항목은 건너뜁니다. 요청한 모델을 쓸 수 없으면 그 사실을 알리고
다른 모델을 임의로 고르지 않습니다.

코디네이터는 다시 일을 나눠도 되는지 확인하고 Direct 외의 작업 방식을 고른 뒤에만
프로필을 한 번 읽습니다.

- **파일이 없으면** 따로 알리지 않고 호스트 기본값을 씁니다.
- **파일을 읽을 수 없거나 비어 있거나 형식이 잘못됐으면** 문제를 한 줄로 알립니다.
  사용자가 직접 지정한 설정을 따릅니다. 워커를 쓰라는 요청이 없으면 혼자 처리합니다.
- **실행 환경을 쓸 수 없으면** 사용자가 그 환경을 직접 요구했을 때는 문제를 알리고 다른 환경으로 바꾸지 않습니다.
  프로필에만 지정돼 있으면 한 줄로 알린 뒤 `auto`로 돌아갑니다.

## 스킬 호출과 자동 발동 설정

Antigravity에서는 설치된 `always_on` 규칙을 켜 두세요. Codex CLI의 `omit_skill_descriptions=true`
설정으로 스킬 설명이 숨겨지거나 Claude Code에서 긴 스킬 목록이 잘리면
`$moonshot-orchestration` 또는 `/moonshot-orchestration`으로 직접 부를 수 있습니다.
비교할 대상과 지켜야 할 조건을 함께 적으면 좋습니다.

> moonshot-orchestration으로 CSV 파일을 더 빨리 불러올 방법 두 가지를 비교해 줘.
> 같은 파일로 시간을 재고, 불러온 행과 오류 메시지가 원래와 같은지도 확인해 줘.

프로젝트에서 자동으로 발동하게 하려면 `AGENTS.md` 또는 `CLAUDE.md`에 아래 문구를 추가하세요.
팀에서 쓰는 언어로 바꿔도 됩니다.

```md
설계, 구현, 복잡한 디버깅, 심층 검토, 최적화 과정에서 일을 나누거나 여러 가설을
비교한 결과가 결정을 바꿀 수 있다면 moonshot-orchestration 스킬을 사용하세요.
간단한 질문, 개념만 비교하는 요청, 순서대로 해야 하는 작업은 직접 처리하세요.
사용자가 지정한 단독 실행 여부, 워커 수, 실행 환경, 에이전트, 모델, 추론 강도를 우선하세요.
워커, 팀원, 하위 에이전트로 일을 배정받았다면 맡은 일만 하세요.
상위 에이전트가 추가 워커 수를 정해 명시적으로 허용한 경우에만 다시 일을 나누세요.
사용자가 쓰는 언어로 대화하고 결과를 보고하세요.
```

## 업데이트와 복원

`python3 scripts/sync.py status --diff`로 차이를 확인한 뒤 설치 명령을 다시 실행하세요.
직접 고친 내용과 충돌하면 `--force`를 쓰기 전에 어떤 부분이 덮어써질지 살펴보세요.
백업은 `~/.config/moonshot-orchestration/backups/`에 저장됩니다.

### 설치한 스킬 복원 또는 삭제

`restore`와 `uninstall`은 `--target` 또는 `--targets`로 대상을 직접 지정해야 합니다.
엉뚱한 곳에서 스킬을 지우거나 다른 환경의 백업을 복원하지 않도록 `auto`는 허용하지 않습니다.
Codex CLI의 가장 최근 백업을 복원하려면 다음 명령을 실행하세요.

```sh
python3 scripts/sync.py restore --target codex
```

Antigravity에서 규칙 파일은 그대로 두고 스킬만 복원하려면(백업에 스킬이 포함된 경우)
`python3 scripts/sync.py restore --target antigravity --no-rule`을 실행하세요.

### 개인 프로필 복구

`init-profile --force`는 기존 프로필을 백업한 뒤 초기화합니다.
설치 대상을 복원하는 `restore` 명령은 개인 프로필을 바꾸지 않습니다.
`~/.config/moonshot-orchestration/backups/<timestamp>/profile/profile.md`를 열어 내용을 확인하세요.
`<timestamp>`는 원하는 백업 폴더 이름으로 바꾸세요.
현재 프로필도 필요하면 따로 보관한 뒤, 고른 백업을 `~/.config/moonshot-orchestration/profile.md`로 복사하세요.
아래 명령은 기존 파일을 덮어쓰기 전에 확인을 요청합니다.

```sh
cp -i "$HOME/.config/moonshot-orchestration/backups/<timestamp>/profile/profile.md" "$HOME/.config/moonshot-orchestration/profile.md"
```

## 저장소 구조

- [README.md](./README.md)는 영어 안내서입니다.
- [profiles/profile.example.md](./profiles/profile.example.md)는 컴퓨터별 개인 설정 예시입니다.
- [SKILL.md](./skills/moonshot-orchestration/SKILL.md)는 작업 방식, 담당 범위, 워커 역할을 정합니다.
- [검증 안내서](./skills/moonshot-orchestration/references/verification.md)는 결과 비교와 기존 데이터 보호 방법을 설명합니다.
- 실행 환경에 따라 [Orca](./skills/moonshot-orchestration/references/adapters/orca.md), [네이티브 서브에이전트](./skills/moonshot-orchestration/references/adapters/native-subagents.md), [단독 실행](./skills/moonshot-orchestration/references/adapters/single-agent-fallback.md) 어댑터 중 하나를 읽습니다.
- [rules/moonshot-orchestration.md](./rules/moonshot-orchestration.md)는 Antigravity의 자동 발동 규칙입니다.
- [scripts/sync.py](./scripts/sync.py)는 설치와 백업, 복원을 담당합니다.
- [evals/validate_repo.py](./evals/validate_repo.py)는 지침, 링크, [발동 예시](./evals/trigger-cases.json)를 검사합니다.
- [evals/test_sync.py](./evals/test_sync.py)는 설치 도구를 테스트합니다.

## 저장소 검증

저장소 최상위 폴더에서 다음 두 명령을 실행하세요.

```sh
python3 evals/validate_repo.py
python3 -m unittest evals/test_sync.py
```
