# 매일 새벽 실행 절차

예약 실행(매일 04:00 KST 시작, 05:45 KST까지 PR 준비)에서 쓰는 절차다.
이 실행은 사람이 지켜보지 않는다. 그래서 공개 게시(main 병합)는 하지 않고 PR까지만 만든다. 병합은 사람이 한다.

## 원칙: 열린 PR은 늘 하나

병합되지 않은 호가 쌓여도 PR은 하나만 열어 둔다. 이미 열린 PR이 있으면 새 PR을 만들지 않고, 그 PR 브랜치에 오늘 호를 커밋으로 더한다. 그러면 병합 한 번으로 밀린 호와 지난 호 목록이 한꺼번에 공개된다.

## 준비

- 저장소: `angmuni/science-morning`. 이 저장소가 원본이다. 세션에 붙어 있지 않으면 `add_repo`(owner `angmuni`, repo `science-morning`, access `push`)로 붙인 뒤 clone 한다.
- 패키지: `python3 -m pip install markdown`
- DATE = 한국 시간 기준 오늘 `YYYY-MM-DD`.
- 초고는 저장소 안 `drafts/DATE/` 에 쓴다(`.gitignore` 에 들어 있어 커밋되지 않는다).

## 순서

1. 열린 PR 확인: `gh api "repos/angmuni/science-morning/pulls?state=open&base=main"`.
   - 열린 PR이 있으면: 그 PR의 head 브랜치를 checkout 하고 `git fetch origin main` 뒤 `git merge origin/main` 으로 main의 변경을 받는다. 이 브랜치에서 작업한다. 밀린 호 수 = 이 브랜치의 `issues/` 에는 있고 main에는 없는 호 수.
   - 열린 PR이 없으면: main에서 `issue/DATE` 브랜치를 새로 만든다.
2. 호수 = 작업 브랜치 `issues/` 안 가장 최근 호의 `issue:` 값 + 1. 오늘 호가 이미 있으면 새로 만들지 않고 보고만 한다.
3. `EDITORIAL_GUIDE.md` 를 끝까지 읽는다. 특히 '목소리: 신문 기사가 아니라 잡지 피처'와 'AI 티가 나는 습관'. 최근 7개 호의 기사 제목(`issues/` 각 파일의 `# ` 줄)을 확인해 겹치는 이야기를 피한다.
4. 섹션별 조사와 초고를 병렬로 맡긴다. 다섯 갈래:
   - `ai.md`: 커버 스토리 후보 1편(3,500~4,500자) + AI 활용 2편
   - `swe.md`: 소프트웨어 공학 2편 (하나는 테스트·검증)
   - `storage.md`: 임베디드와 스토리지 3편 (스토리지 펌웨어·규격, 메모리 업계, 임베디드 SW)
   - `space.md`: 우주와 물리 2편 + 오늘의 다큐 1편
   - `life.md`: 집과 기술 2편(패시브하우스·건축 1, 홈 IoT 1) + 피트 레인(F1) 1편 + 게임 2편(서로 다른 플랫폼)
   각 갈래는 지침 4절 형식으로 쓰고, 끝에 `<!-- briefs -->` 아래 짧은 소식 2개를 붙인다. 모든 사실은 그날 웹에서 연 원문으로 확인하고, 기억에 의존하지 않으며, 다른 AI가 만든 뉴스 요약은 출처로 쓰지 않는다. 각 갈래에 지침 파일 경로를 주고 먼저 읽게 한다.
5. 편집: 한 사람이 모든 초고를 읽고 잡지 피처 문체로 맞춘다. 섹션 사이 중복을 없애고 커버 스토리를 정한다(분야 상관없이 그날 가장 오래 남을 이야기). 엔지니어의 눈은 한 호에 3~5개만.
6. `drafts/DATE/editor.md` 에 여는 글(400~600자)을 쓴다.
7. 묶기: `python3 tools/assemble.py DATE 호수 "표지 제목" "표지 한 줄" drafts/DATE/editor.md`
8. 점검: `python3 build.py --check` 가 "꼭 고칠 것 0건, 읽고 판단할 것 0건"이 될 때까지 고친다. 각 기사에서 출처 링크를 최소 하나 다시 열어 확인한다. 그다음 `python3 build.py` (모든 호와 지난 호 목록이 다시 만들어진다).
9. `issues/`, `docs/`와 새 사진·도표·삽화 파일(`site/illustrations/`), 첫 적용에 필요한 편집·빌드 변경을 커밋해 작업 브랜치에 push 한다. 그림의 실제 크기, 대체텍스트, 캡션, 권리 근거/출처, 최종 압축 파일의 정확성과 모바일 표시를 검사한다. 커밋 작성자는 `angmuni <angmuni@users.noreply.github.com>`.
10. PR:
    - 새 브랜치였으면 `gh api -X POST repos/angmuni/science-morning/pulls -f title="사이언스 모닝 DATE · 표지 제목" -f head="issue/DATE" -f base=main -f body="..."`.
    - 열린 PR에 더했으면 `gh api -X PATCH repos/angmuni/science-morning/pulls/번호 -f title="사이언스 모닝 첫날~DATE (N개 호) · 오늘 표지 제목" -f body="..."` 로 제목과 본문을 고친다.
    - 본문에는 들어 있는 호마다 날짜와 표지 제목, 오늘 호의 차례(섹션별 기사 제목)와 글자 수, 확인하지 못한 사실 목록을 적는다.
11. 보고: 오늘 표지 제목, PR 주소, 병합을 기다리는 호 수를 한두 줄로 알린다. 병합하면 https://angmuni.github.io/science-morning/ 에 공개된다는 것도 한 줄.

## 실패했을 때

- 조사나 빌드가 실패하면, 만든 데까지 `drafts/DATE/` 와 작업 브랜치에 남기고 무엇이 왜 실패했는지 한 줄로 보고한다.
- `git merge origin/main` 이 충돌하면 `docs/` 쪽은 `python3 build.py` 결과로 덮고, `issues/` 나 다른 파일의 충돌은 손대지 말고 보고한다.
- push나 PR 생성이 막히면, 빌드한 호 파일(`issues/YYYY/MM/DATE.md`)을 /mnt/project-files/science-morning/out/DATE/ 에 복사하고 그렇게 보고한다.
- 06:00 KST까지 PR을 만들지 못하면 그 시점의 상태를 보고한다.

## 하지 않는 것

- `main` 에 직접 push 하거나 PR을 병합하지 않는다. PR을 닫지 않는다.
- 6호부터 편집 지침에 따라 재사용과 필요한 변경이 허용된 실제 사진·원본 도표를 우선하고, 자체 설명 도표와 AI 생성 삽화를 보완한다. 개별 이미지 사용권을 확인할 수 없는 외부 이미지, 다른 AI가 만든 뉴스 요약, 확인하지 못한 수치를 넣지 않는다.
- 독자 개인 정보(이름, 회사, 연차)를 저장소에 쓰지 않는다. 저장소는 공개다.
