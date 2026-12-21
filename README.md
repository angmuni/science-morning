# 사이언스 모닝 (Science Morning)

매일 아침 6시(한국 시간)에 나오는 과학·기술 잡지. AI 활용, 소프트웨어 공학, 임베디드와 스토리지 펌웨어,
우주와 물리, 집과 기술(패시브하우스·홈 IoT), F1, 게임을 한 권으로 엮는다.

- 웹: https://angmuni.github.io/science-morning/ (GitHub Pages, `main` 브랜치의 `docs/` 폴더)
- 만드는 기준: [EDITORIAL_GUIDE.md](EDITORIAL_GUIDE.md) — 구성, 문체, 사실 확인, 파일 형식, 만드는 순서
- 매일 자동으로 만드는 절차: [ROUTINE.md](ROUTINE.md)

## 폴더

```
EDITORIAL_GUIDE.md          편집 지침 (매일 만드는 세션이 가장 먼저 읽는 문서)
ROUTINE.md                  매일 새벽 실행 절차
issues/YYYY/MM/DATE.md      호마다 마크다운 원문
drafts/DATE/*.md            섹션별 초고 (커밋하지 않아도 됨)
tools/assemble.py           섹션별 초고를 한 호로 묶는 스크립트
build.py                    issues/ → docs/ 웹사이트 빌드, --check 로 문체 점검
site/                       스타일시트와 스크립트 원본
docs/                       빌드 결과 (GitHub Pages가 여기를 보여 줌)
```

## 빌드

```
pip install markdown
python3 build.py --check    # 문체 점검 (긴 문장, 굵은 글씨, 가운뎃점 나열, 명사형 끝맺음)
python3 build.py            # docs/ 다시 만들기
```

## 발행

매일 만든 호는 `issue/DATE` 브랜치로 올리고 `main` 으로 가는 PR을 연다.
PR을 병합하면 GitHub Pages에 공개된다. 병합 전에는 공개되지 않는다.
