# 이 프로젝트에서 Claude Code로 작업하기

Claude Code를 효과적으로 쓰는 방법과 이 프로젝트의 표준 작업 절차를 설명합니다. 규칙은
[AGENTS.md](../AGENTS.md), 전체 컨벤션은 [CLAUDE.md](../CLAUDE.md), 상태·시크릿은
[ONBOARDING.md](ONBOARDING.md)를 보세요. 이 문서는 *작업 흐름* — 무엇을 어떤 순서로 하고, 각 단계에서
Claude Code의 어떤 기능을 쓰는지 — 를 다룹니다.

> English version: [WORKING-WITH-CLAUDE-CODE-en.md](WORKING-WITH-CLAUDE-CODE-en.md)

---

## 1. 작동 원리 이해하기

Claude Code는 자동완성이 아니라, *내 저장소* 안에서 파일을 읽고 명령을 실행하고 코드를 수정하는
에이전트이며, 최종 판단은 *내 리뷰*입니다. 출력 품질은 다음 세 가지로 결정되고, 우선순위도 이
순서입니다.

1. **컨텍스트** — 무엇을 읽었는가. 대화에 적은 규칙보다 파일에 커밋한 규칙이 강합니다. 대화는
   `/clear`로 사라지고 파일은 남습니다.
2. **도구** — 무엇을 실행할 수 있는가. 테스트·`terraform plan`·`git diff`로 스스로 결과를
   검증하므로, 검증할 수 있는 명령을 쥐여줘야 합니다.
3. **내 리뷰** — 무엇을 승인했는가. 내가 승인한 계획과 내가 읽은 diff가 실제 품질 게이트입니다. 그 외에는
   없습니다.

아래 모든 내용은 이 세 가지에서 따라 나옵니다.

---

## 2. 규칙이 사는 곳

| 파일 | 역할 |
|---|---|
| `CLAUDE.md` | 작업 환경·AWS 계정 제약·프로젝트 컨벤션 전체. 매 세션 자동 로드 |
| `AGENTS.md` | 같은 규칙의 압축판. `CLAUDE.md`를 읽지 않는 에이전트(Codex 등)용 |
| `docs/ONBOARDING.md` | Terraform 상태·백엔드·시크릿의 **단일 권위 문서**. 11절이 에이전트 전용 규칙 |
| `specs/<기능>/` | 무엇을·어떻게·어떤 순서로 만들지. 기능당 디렉터리 하나 |
| `.claude/settings.json` | 훅 설정. 현재 `README.md`를 저장소와 동기화하는 `Stop` 훅 |
| `.claude/skills/` | 프로젝트 스킬. `/<이름>`으로 호출. 현재 `test` |

기준: 같은 설명을 두 번 했다면 세 번째 대화 대신 `CLAUDE.md`에 적습니다. 상태나 시크릿에 관한 것이면
`ONBOARDING.md`에 적고, 나머지 두 문서는 그곳을 링크합니다.

---

## 3. 표준 작업 절차

10단계입니다. 2~9단계는 태스크 묶음 하나당 한 바퀴이며, 두 묶음을 동시에 돌리지 않습니다.

### 0단계 — 현황 파악

```bash
git status --short            # 커밋 안 된 작업, 미추적 파일
git log --oneline -5          # 가장 최근에 무슨 일이 있었나
cd infrastructure && terraform state list | wc -l   # 스택이 배포된 상태인가
```

코드부터 쓰지 않습니다. 이미 무엇이 있는지, 이전 세션이 작업 트리나 AWS 스택을 중간 상태로 남겼는지부터
확인합니다.

### 1단계 — 한 문장으로 정의

"users API에 이메일 검색을 추가한다." 한 문장으로 말할 수 없으면 태스크가 하나가 아니므로 쪼갭니다.
그다음 트랙을 결정합니다.

- **새 기능** → 스펙 트랙(2단계)으로.
- **버그 수정·소규모 변경** → 3단계로 건너뛰되, 코드 전에 수용 조건("`email` 없는
  `GET /users/search`는 400")은 반드시 말로 정의합니다.

### 2단계 — 계획 모드에서 스펙 작성

**계획 모드**(`Shift+Tab`으로 권한 모드 순환)를 써서, 아무것도 수정하지 않은 채 조사·제안만 하게 합니다.
논의하고 고치고 승인한 *다음에* 쓰게 합니다. 기능당 세 파일을 이 순서로 만듭니다.

```
specs/<기능>/requirements.md   # 사용자 스토리 + 번호 붙은 수용 조건
specs/<기능>/design.md         # 아키텍처, 데이터 모델, 핸들러 구조, 한계
specs/<기능>/tasks.md          # Task 1..N, 각각 독립적으로 검증 가능하게
```

하나가 아니라 셋인 이유: `requirements.md`는 만들기로 합의한 것, `design.md`는 코드가 가져야 할 모습,
`tasks.md`는 *어디까지 했는지*에 대한 유일한 영구 기록입니다. 세션은 언제든 끊기지만 `tasks.md`는
남습니다.

### 3단계 — 브랜치 생성

```bash
git switch -c feature/<이름>     # 또는 fix/<이름>, docs/<이름>, chore/<이름>
```

`main`에서 바로 작업하지 않습니다. 이 저장소의 머지된 PR 3건이 그 패턴입니다.

### 4단계 — 태스크 묶음 단위 구현

기억이 아니라 스펙 파일을 가리킵니다.

> `specs/customer-search/`를 읽고 Task 1, 2를 구현해. `tasks.md` 순서대로.

작업 중 유용한 입력:

| 입력 | 효과 |
|---|---|
| `@파일경로` | 찾아주길 기대하지 말고 특정 파일을 직접 컨텍스트에 넣기 |
| `!<명령>` | 셸 명령을 직접 실행하고 그 출력을 대화에 넣기 |
| `#<내용>` | 영구 규칙·메모리로 추가 |
| `Esc` | 즉시 중단 — 잘못된 방향이 보이는 순간에, 끝난 뒤가 아니라 |
| `Ctrl+O` | 접힌 도구 출력을 펼쳐 실제로 무엇이 실행됐는지 확인 |

### 5단계 — 테스트

```
/test
```

프로젝트 스킬(`.claude/skills/test/SKILL.md`)이 `python3.13 -m pytest tests/unit/ -v`를 실행하고
실패를 고칩니다. 단 테스트를 수정하기 전에는 **멈추고 설명하도록** 지시돼 있습니다. 각 테스트는
`requirements.md`의 수용 조건이기 때문입니다. Claude가 테스트 수정을 제안하면, 승인 신호가 아니라
요구사항을 다시 읽어야 하는 신호입니다.

현재 기준선: **테스트 73개 전부 통과.** moto 5가 `email-index`까지 포함해 DynamoDB를 모킹하고,
authorizer 테스트는 프로세스 내에서 생성한 RSA 키로 토큰에 서명하므로 어떤 테스트도 AWS에 접근하지
않습니다.

### 6단계 — 인프라는 계획·확인·적용

```bash
cd infrastructure
terraform fmt -recursive && terraform validate
terraform plan -out=tfplan     # add / change / destroy 개수를 반드시 읽는다
terraform apply tfplan         # 검토한 그 계획만 적용
terraform plan                 # "No changes"여야 한다. 아니면 비결정적인 부분이 있다
```

양보 불가 세 가지: 맨 `terraform apply`는 그 순간의 상태로 다시 계획하므로 저장된 플랜을 적용합니다.
가장 먼저 읽을 숫자는 **destroy** 개수입니다. apply 직후의 plan은 "No changes"여야 합니다(아니라면
재배포 트리거가 ID·단일 속성이 아니라 리소스 객체 전체로 만들어진 것입니다). Claude는 apply 전에 반드시
묻고, `terraform destroy`는 지시 없이 절대 실행하지 않습니다.

### 7단계 — 실제 호출로 검증

```bash
cd infrastructure
terraform output api_invoke_url
terraform output -raw test_user_password    # 파일이나 커밋에 절대 출력하지 않는다
```

Cognito 테스트 사용자로 로그인해 `Authorization: Bearer <액세스 토큰>`으로 API를 호출하고, 정상
경로와 거부 경로(토큰 없음 → 401)를 함께 확인합니다. API의 인증이나 경로를 바꾼 직후에는 요청이 이전
배포에 도달해 403을, 더 이상 매칭되지 않는 경로에서 404를 반환할 수 있습니다. **30초 기다리고 다시
시도한 뒤에 결론을 내립니다.**

### 8단계 — 스테이징 전 리뷰

```
/code-review            # 정확성 버그 + CLAUDE.md 규칙 위반
/security-review        # 인증·토큰·IAM·시크릿 관련 변경일 때
/simplify               # 재사용·정리 전용. 버그 탐색은 안 함
```

```bash
git status --short                      # 이것을 읽는다. `git add -A`를 눈 감고 쓰지 않는다
git check-ignore -v infrastructure/terraform.tfstate   # 위험 경로가 무시되는지 확인
git diff --cached --stat | tail -1      # README 수정인데 321개 파일이 스테이징되면 신호다
```

diff는 직접도 읽습니다. Claude의 리뷰는 두 번째 눈이지, 첫 번째 눈의 대체물이 아닙니다.

### 9단계 — 커밋·PR·교훈 기록

*왜* 했는지가 담긴 메시지로 커밋하고 PR을 엽니다. 그리고 보통 생략되는 단계를 합니다. 이 태스크에서
제약을 하나 배웠다면 `CLAUDE.md`(상태·시크릿이면 `ONBOARDING.md`)에 적어, 다음 세션이 그것을 가진
채로 시작하게 합니다. 세션이 끝나면 `Stop` 훅이 git 증거를 근거로 `README.md`를 갱신합니다.

### 10단계 — 정리

```bash
cd infrastructure && terraform plan -destroy -out=tfplan-destroy && terraform apply tfplan-destroy
```

스택 전체는 일회용이며 끝에 삭제합니다. 그래서 어떤 리소스에도 `prevent_destroy`나 삭제 보호를 쓰지
않습니다. 그냥 두면 Cognito·API Gateway·DynamoDB·Lambda 2개가 계정에 계속 살아 있습니다.

---

## 4. 세션 관리

- **세션 하나 ≈ 태스크 묶음 하나.** 이 프로젝트의 보관된 트랜스크립트가 정확히 그렇게 쪼개져 있습니다
  (`claude-session-businesslogin.txt` = Task 1~2, `claude-session-task3-6.txt` = Task 3~6).
- **태스크 묶음 사이에 `/clear`.** 긴 컨텍스트는 품질을 떨어뜨리고 비용을 늘립니다. 상태가 대화가 아니라
  `tasks.md`와 커밋에 있기 *때문에* 지워도 안전합니다.
- **대화를 기록으로 삼지 않습니다.** 지우기 전에 결정이 파일(스펙, 커밋 메시지, `CLAUDE.md`, 이 문서)에
  들어가 있는지 확인합니다.
- **지운 뒤에는 다시 0단계.** `git status --short`, `git log --oneline -5`.

---

## 5. 도구와 사용 시점

| 기능 | 쓰는 때 |
|---|---|
| **계획 모드** (`Shift+Tab`) | 변경이 여러 파일에 걸치거나, 접근 방식이 확실하지 않을 때 |
| **`CLAUDE.md` / `AGENTS.md`** | 규칙이 `/clear` 후에도 살아남아야 할 때 |
| **스펙** (`specs/<기능>/`) | 한 번에 끝나지 않는 크기의 작업 |
| **스킬** (`.claude/skills/`) | 같은 지시를 세 번 타이핑했을 때 |
| **훅** (`.claude/settings.json`) | 요청 없이도 *매번* 일어나야 하는 일 |
| **`/code-review`, `/security-review`** | 모든 PR 전. 인증·시크릿 변경에는 보안 리뷰 |
| **Archify** | 리뷰어가 구조·흐름·스키마를 *봐야* 할 때 — 10절 참고 |
| **서브에이전트 / 병렬 작업** | 컨텍스트를 가득 채울 독립적인 읽기 전용 조사 |

### 훅에 관한 실제 교훈

이 프로젝트 `Stop` 훅의 첫 버전은 *대화를 근거로* `README.md`를 갱신하라고 했습니다. 이는 잘못이었고
커밋 `202c64b`에서 교정했습니다. 대화는 이미 커밋된 일, 포기된 일, 세션 시작 전의 변경을 말할 수
있습니다. 교정된 훅은 이렇게 말합니다. 읽기 전용 git 증거(`git status --short`, `git diff HEAD`,
`git log --oneline -5`)**만으로** 판단하고, README를 맞게 만드는 최소 편집만 하고, 파일로 확인할 수
없는 내용은 넣지 말고, 상태를 바꾸거나 원격에 접속하는 git 명령은 절대 실행하지 말 것.

일반화하면 이렇습니다. **자동화 훅에는 근거의 출처와 권한의 경계가 명시돼 있어야 합니다.** 둘 중
하나라도 없으면, 훅은 세션이 끝날 때마다 확신에 찬 허구를 저장소에 씁니다.

---

## 6. 실제로 실패를 부르는 제약

전체 목록은 `CLAUDE.md`입니다. 아래는 `AccessDenied`나 배포 실패로 직결되므로, Claude가 준 diff에서
반드시 확인합니다.

- 리전 하드코딩 금지 — 프로바이더가 `AWS_REGION`을 읽습니다. 코드에서는
  `data.aws_region.current.region`.
- 항상 `python3.13`, 맨 `python3` 금지.
- IAM 역할·정책·연결 생성 금지 — 사전 생성된 역할을 `aws_iam_role` 데이터 소스로 조회.
- 모든 리소스명은 `workshop`으로 시작하고, `Name`/`Environment`/`Project` 태그를 생성 호출과 함께
  전송.
- users 함수는 `update_item` 호출 금지 — 역할이 get/put/delete/scan과 인덱스 query만 허용.
- `*.tfstate*`, `tfplan`, `*.tfvars`, `build/`, `.terraform/` 커밋 금지.
- 시크릿 값 출력·로깅·기록 금지 — 변수명이나 ARN으로 지칭.
- `prevent_destroy`·삭제 보호 금지 — 스택은 끝에 삭제합니다.

생성 시 `AccessDenied`는 거의 항상 접두사나 태그 누락입니다. 이름이나 태그를 고치세요. 정책을 우회하지
말고, Claude가 우회하게 두지도 마세요.

---

## 7. 사고 대응

### 시크릿·상태 파일이 스테이징됐을 때

먼저 어디까지 퍼졌는지 확인합니다. 경우마다 해결책이 완전히 다릅니다.

```bash
git branch -r --contains <sha>     # 출력 없음 → 로컬에만 있는 커밋
git reset --mixed <정상-sha>        # 로컬 전용: 커밋만 제거, 파일은 디스크에 그대로
git rm --cached <경로>              # 스테이징만 됐고 커밋 안 됨: 이것으로 완전 해결
```

**푸시됐다면**: 먼저 시크릿을 교체하고(머신을 떠난 순간 유출로 간주), `git filter-repo`나 BFG로
히스토리를 재작성한 뒤 강제 푸시합니다. 히스토리에서 지워도 유출 자체는 되돌아오지 않습니다.

### "Need to specify how to reconcile divergent branches"

```bash
git branch -vv                       # "[origin/main: ahead 1, behind 2]" 한 줄이 상황 전부다
git log --oneline --graph --all -15
git pull --rebase origin main        # 로컬 커밋을 살릴 때: 히스토리가 선형으로 유지됨
git pull --ff-only origin main       # 로컬 커밋을 정리한 뒤: 예상 밖의 일이 없음
git config --global pull.rebase true # 이 프롬프트가 다시 안 뜨게
```

로컬에서 수정한 파일이 업스트림에서도 바뀌었다면 fast-forward는 거부됩니다. stash하거나 커밋하거나
따로 복사하세요. `git checkout -f`는 내 버전을 그냥 버리므로 쓰지 않습니다.

### 파일이 사라진 것 같을 때

거의 항상 git 안에 남아 있고, 그 파일보다 이전 브랜치나 커밋에 있는 것입니다. 손대기 전에 진단하세요.
그리고 **`.tf` 파일이 없는 브랜치에서 `terraform apply`를 절대 하지 마세요.** Terraform이 상태를 읽고
구성이 없다고 판단해 그 안의 모든 리소스를 삭제하려 합니다.

```bash
git log --all --oneline -- infrastructure/
git reflog -10
```

---

## 8. 하지 말 것

| 안티패턴 | 왜 문제인가 |
|---|---|
| "서비스 전체를 만들어줘"를 한 프롬프트로 | 리뷰할 체크포인트가 없고, 세션이 끊기면 아무것도 남지 않음 |
| 매 세션 같은 규칙을 대화로 설명 | 다음 `/clear`에 잊힘 |
| 읽지 않은 diff를 승인 | 리뷰가 품질 게이트 그 자체. 다른 건 없음 |
| Terraform 디렉터리에서 `git add -A` | 상태·tfvars·tfplan과 수백 MB 프로바이더까지 스테이징 |
| 맨 `terraform apply` | 본 적 없는 계획을 적용 |
| 통과시키려고 테스트를 수정하게 둠 | 각 테스트는 `requirements.md`의 수용 조건 |
| 실패한 요청 하나로 배포를 판단 | 전파에 시간이 걸림. 30초 후 재시도 |
| 서브에이전트 보고를 확인 없이 신뢰 | 새 에이전트는 내 프롬프트만 보고, 가설을 결과로 반환함 |

---

## 9. 빠른 참조

```bash
# 테스트
python3.13 -m pip install --user pytest 'moto>=5' boto3 'PyJWT[crypto]>=2.9,<3'
python3.13 -m pytest tests/unit          # 73개

# Terraform (infrastructure/ 에서 실행)
terraform init
terraform fmt -recursive && terraform validate
terraform plan -out=tfplan && terraform apply tfplan
terraform output api_invoke_url
terraform state list

# Git 안전 확인
git status --short
git check-ignore -v infrastructure/terraform.tfstate
git diff --cached --stat | tail -1
```

| 슬래시 커맨드 | 용도 |
|---|---|
| `/test` | 이 프로젝트의 유닛 테스트 실행 및 실패 수정 |
| `/code-review` | diff의 정확성 버그·컨벤션 위반 리뷰 |
| `/security-review` | 변경사항 보안 리뷰 |
| `/simplify` | 재사용·정리 수정. 버그 탐색은 안 함 |
| `/clear` | 태스크 묶음 사이에 컨텍스트 비우기 |
| `/config` | 모델·테마·세션 설정 |

---

## 10. 다이어그램: Archify 산출물 읽기와 갱신

`archify`는 이 프로젝트에 커밋된 스킬이 아니라 **사용자 레벨 스킬**입니다. 세션에서는 쓸 수 있고,
스킬이 없는 동료도 `.archify/` 아래 산출물은 그대로 읽을 수 있습니다. 거기에 다이어그램 7개와
코드분석 워크벤치 1개가 커밋돼 있습니다. 각 다이어그램이 무엇에 답하는지는 `README.md`에 있고, 이
절은 그것을 *신뢰하고 갱신하는* 방법을 다룹니다.

### 다이어그램 디렉터리의 구성

```
.archify/erd-users-table-20261208-191547/
  candidate.json              # 명세: diagram_type, entities, relationships, cards
  users-table.html            # 산출물: 단독 실행, 약 1 MB, 다크/라이트 테마
  users-table.delivery.json   # receiptId + 명세·산출물 각각의 sha256
  users-table.browser-check.json
  users-table.finalize.json / .finalize-summary.json
```

HTML은 생성된 결과물입니다. **직접 수정하지 않습니다** — `candidate.json`을 고치고 다시 생성합니다.
컴파일된 바이너리를 손으로 고치지 않는 것과 같은 이유입니다. 명세와 영수증(receipt)을 HTML과 함께
커밋해, 다음 사람이 어떻게 만들어졌는지 알 수 있게 합니다.

### 커밋된 다이어그램을 신뢰할 수 있는지 판별하는 법

finalize 요약을 읽습니다. 모든 게이트 결과가 기록돼 있습니다.

```bash
python3.13 -I -c "import json,sys; d=json.load(open(sys.argv[1])); print(d['gates'], d.get('failedStage'))" \
  .archify/architecture-users-service-20261208-182803/users-service.finalize-summary.json
# {'validate': 'pass', 'deliver': 'pass', 'check': 'pass', 'browser-check': 'skipped'} browser-check
```

파이프라인은 `validate` → `deliver` → `check` → `browser-check` 입니다. 7개를 한 번에 확인하려면:

```bash
for d in .archify/*/; do f=$(ls "$d"*.finalize-summary.json 2>/dev/null | head -1); [ -n "$f" ] && \
  python3.13 -I -c "import json,sys; print(json.load(open(sys.argv[1]))['gates'], '|', sys.argv[1].split('/')[1])" "$f"; done
```

**6개는 `browser-check: "skipped"`로 끝납니다.** 이 워크스테이션에 브라우저가 없기
때문입니다(`chrome.status: "unavailable"`). 나머지 하나 — `tree-spec-traceability` — 는 완전히 다른
이유로 `"fail"` 입니다. `viewer/evidence-path-conflict`, 즉 다시 생성된 산출물 옆에 예전 영수증이
남아 있는 경우입니다(`ownership-artifact-mismatch`). 해결책은 낡은 `*.browser-check.json`을 다른
곳으로 옮기거나 별도 `--out-dir`을 지정해 다시 실행하는 것이며, 브라우저 설치로는 해결되지 않습니다.

이 차이가 바로 게이트를 추측하지 말고 읽어야 하는 이유입니다. 겉보기 결과는 같지만(**7개 모두 실제
뷰포트에서 시각적으로 검토된 바 없고**, 이미지·SVG 내보내기도 불가) 원인과 해결책은 다릅니다. 6개는
Chrome이나 Chromium을 설치하거나 `ARCHIFY_CHROME`을 실행 파일 경로로 지정한 뒤 `finalize`를 다시
돌리면 두 공백이 모두 메워집니다.

### 프로비넌스: 이 다이어그램은 어느 커밋을 설명하는가

`candidate.json`은 생성 기준 리비전을 고정해 두고, `delivery.json`은 명세와 산출물의 해시를 함께
남깁니다.

```bash
python3.13 -I -c "import json,sys; print(json.load(open(sys.argv[1]))['meta']['repository']['revision'])" \
  .archify/erd-users-table-20261208-191547/candidate.json     # 202c64b...
```

그 리비전이 `HEAD`보다 뒤처져 있고 설명 대상 코드가 바뀌었다면 다이어그램은 낡은 것입니다. HTML을
수정하지 말고 다시 생성하세요.

### 코드분석 결과를 읽을 때의 주의

`.archify/code-analysis/analysis/repo.analysis.html`은 `verdict: "none-found"` — 발견 0건을
보고합니다. 믿기 전에 커버리지를 확인하세요. 분석한 파일은 **2개**(핸들러 두 개)이고, 역할 기준으로 3개를
제외(테스트·생성 코드)했으며, 모듈 2개에 둘 사이 엣지는 0개였습니다. 이는 "개선할 것이 없다"가 아니라
"측정할 것이 없다"는 뜻입니다.

### 다이어그램이 비용을 치를 가치가 있을 때

가치 있을 때: 새로 합류한 사람에게 아키텍처를 넘길 때, 리뷰어에게 하나의 요청 경로를 따라 설명할 때,
스키마 변경을 보여줄 때, 구조나 비동기 상태를 바꾸는 PR에 시각 자료를 붙일 때(브랜치·PR 버전은
`archify-pr`). 가치 없을 때: `git diff`만으로 설명되는 변경. 그리고 `specs/`의 대체물로는 절대 쓰지
않습니다 — 다이어그램은 *현재 모습*을 보여주고, 스펙은 *합의된 내용*을 기록합니다.

---

## 11. 한 단락 요약

규칙은 대화가 아니라 파일에 둡니다. 만들기 전에 계획하고, 한 번에 끝나지 않는 일은 스펙으로 적습니다.
세션당 태스크 묶음 하나만 하고 사이에 `/clear` 합니다. 상태가 `tasks.md`와 커밋에 있기 때문입니다.
모든 변경은 두 번 증명합니다 — 코드는 `/test`, 인프라는 `plan` → 확인 → `apply`. 그리고 PR 전에
diff를 직접 읽습니다. 뭔가에 물렸으면 그 제약을 `CLAUDE.md`에 적어, 다음 세션이 그것을 가진 채로
시작하게 합니다. 이 프로젝트를 굴러가게 한 것은 어떤 한 번의 프롬프트가 아니라 이 루프입니다.
