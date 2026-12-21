#!/usr/bin/env python3
"""사이언스 모닝 빌드 스크립트.

issues/YYYY/MM/YYYY-MM-DD.md 를 읽어 docs/ 에 정적 웹사이트를 만든다.

사용법
  python3 build.py            # 사이트 빌드
  python3 build.py --check    # 문체 점검만 (빌드 안 함)
  python3 build.py --check FILE.md ...   # 특정 파일 문체 점검

필요한 패키지: markdown (pip install markdown)
"""
from __future__ import annotations

import datetime as dt
import html
import math
import re
import shutil
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent
ISSUES_DIR = ROOT / "issues"
OUT = ROOT / "docs"
ASSETS_SRC = ROOT / "site"

MAG_NAME = "사이언스 모닝"
MAG_NAME_EN = "SCIENCE MORNING"
TAGLINE = "매일 아침 여섯 시, 과학과 기술을 한 권으로"

SECTIONS = [
    ("커버 스토리", "cover"),
    ("AI 활용", "ai"),
    ("소프트웨어 공학", "swe"),
    ("임베디드와 스토리지", "storage"),
    ("우주와 물리", "space"),
    ("오늘의 다큐", "docu"),
    ("집과 기술", "home"),
    ("피트 레인", "f1"),
    ("게임", "game"),
    ("짧게 읽는 소식", "briefs"),
]
SECTION_KEY = dict(SECTIONS)
SECTION_ORDER = {name: i for i, (name, _) in enumerate(SECTIONS)}

WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]
CHARS_PER_MIN = 500  # 한국어 읽기 속도(공백 포함 글자 수 기준, 대략)

# ---------------------------------------------------------------- parsing

BLOCK_RE = re.compile(r"^:::\s*(editor|article)\b(.*?)$\n(.*?)^:::\s*$", re.M | re.S)
ATTR_RE = re.compile(r'(\w+)="([^"]*)"')


def parse_front_matter(text: str) -> tuple[dict, str]:
    meta: dict[str, str] = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
            text = text[end + 4 :]
    return meta, text


def parse_issue(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    meta, body = parse_front_matter(raw)
    date = dt.date.fromisoformat(meta.get("date") or path.stem)
    editor_md = ""
    articles = []
    for m in BLOCK_RE.finditer(body):
        kind, attrs, inner = m.group(1), dict(ATTR_RE.findall(m.group(2))), m.group(3).strip()
        if kind == "editor":
            editor_md = inner
            continue
        lines = inner.splitlines()
        title, dek, rest_start = "", "", 0
        for i, line in enumerate(lines):
            if line.startswith("# "):
                title = line[2:].strip()
                rest_start = i + 1
                break
        # 부제: 제목 바로 뒤 '> ' 줄들
        j = rest_start
        while j < len(lines) and not lines[j].strip():
            j += 1
        dek_lines = []
        while j < len(lines) and lines[j].startswith(">") and "엔지니어의 눈" not in lines[j]:
            dek_lines.append(lines[j].lstrip("> ").strip())
            j += 1
        dek = " ".join(dek_lines)
        content = "\n".join(lines[j:]).strip()
        section = attrs.get("section", "")
        articles.append({"section": section, "title": title, "dek": dek, "md": content})
    articles.sort(key=lambda a: SECTION_ORDER.get(a["section"], 99))
    for n, a in enumerate(articles, 1):
        a["id"] = f"a{n:02d}"
        a["key"] = SECTION_KEY.get(a["section"], "etc")
        body_only = re.split(r"^###\s*출처\s*$", a["md"], flags=re.M)[0]
        chars = len(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", body_only)) + len(a["dek"])
        a["chars"] = chars
        a["minutes"] = max(1, math.ceil(chars / CHARS_PER_MIN))
    return {
        "path": path,
        "date": date,
        "issue": meta.get("issue", ""),
        "cover": meta.get("cover", ""),
        "cover_dek": meta.get("cover_dek", ""),
        "editor_md": editor_md,
        "articles": articles,
    }


# ---------------------------------------------------------------- style check

SENT_SPLIT = re.compile(r"(?<=[.?!])\s+|(?<=다\.)|\n")
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def strip_md(s: str) -> str:
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"`[^`]*`", "", s)
    return s


def check_text(name: str, text: str) -> list[str]:
    problems = []
    _, body = parse_front_matter(text)
    for ln, line in enumerate(body.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith(":::") or s.startswith("#") or s.startswith("- [") or s.startswith("<!--"):
            continue
        plain = strip_md(s.lstrip("> ").strip())
        if "**" in s.replace("**엔지니어의 눈**", ""):
            problems.append(f"{name}:{ln}: 본문 굵은 글씨")
        if plain.count("·") >= 2:
            problems.append(f"{name}:{ln}: 가운뎃점 나열 의심")
        if EMOJI_RE.search(plain):
            problems.append(f"{name}:{ln}: 이모지")
        for sent in re.split(r"(?<=[.?!])\s+", plain):
            sent = sent.strip()
            if len(sent) > 90:
                problems.append(f"{name}:{ln}: 긴 문장 {len(sent)}자: {sent[:40]}…")
            if sent and sent[-1] not in ".?!\"'”’)" and len(sent) > 15 and not s.startswith("|"):
                problems.append(f"{name}:{ln}: 문장 끝맺음 확인: …{sent[-20:]}")
    return problems


# ---------------------------------------------------------------- rendering

MD_EXT = ["extra", "sane_lists", "smarty"]


def md(text: str) -> str:
    out = markdown.markdown(text, extensions=["extra", "sane_lists"], output_format="html5")
    # 엔지니어의 눈 블록 표시
    out = out.replace(
        "<blockquote>\n<p><strong>엔지니어의 눈</strong>",
        '<blockquote class="eye">\n<p><strong>엔지니어의 눈</strong>',
    )
    # 출처 제목
    out = out.replace("<h3>출처</h3>", '<h3 class="src-h">출처</h3>')
    # 외부 링크는 새 탭
    out = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', out)
    return out


def kdate(d: dt.date) -> str:
    return f"{d.year}년 {d.month}월 {d.day}일 {WEEKDAYS[d.weekday()]}요일"


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def page(title: str, body: str, rel: str, desc: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc or TAGLINE)}">
<meta name="robots" content="noindex">
<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@400;600;700&display=swap">
<link rel="stylesheet" href="{rel}assets/style.css">
<script>try{{var f=localStorage.getItem('ml-font');if(f)document.documentElement.dataset.font=f;}}catch(e){{}}</script>
</head>
<body>
{body}
<script src="{rel}assets/app.js"></script>
</body>
</html>
"""


def masthead(rel: str, small: bool = False) -> str:
    return f"""<header class="mast{' mast-small' if small else ''}">
  <a class="mast-name" href="{rel}index.html"><span class="ko">{MAG_NAME}</span><span class="en">{MAG_NAME_EN}</span></a>
  <nav class="mast-nav"><a href="{rel}archive.html">지난 호</a><button class="font-btn" type="button" aria-label="글자 크기">가<span>가</span></button></nav>
</header>"""


def toc_html(iss: dict, link_prefix: str = "") -> str:
    rows = []
    last = None
    for a in iss["articles"]:
        sec = a["section"]
        head = ""
        if sec != last:
            head = f'<li class="toc-sec sec-{a["key"]}">{esc(sec)}</li>'
            last = sec
        rows.append(
            f'{head}<li class="toc-item"><a href="{link_prefix}#{a["id"]}"><span class="toc-t">{esc(a["title"])}</span>'
            f'<span class="toc-m">{a["minutes"]}분</span></a></li>'
        )
    total = sum(a["minutes"] for a in iss["articles"])
    return f'<section class="toc"><h2>이번 호 차례 <small>기사 {len(iss["articles"])}편 · 약 {total}분</small></h2><ol>{"".join(rows)}</ol></section>'


def render_issue(iss: dict, prev_i: dict | None, next_i: dict | None) -> str:
    rel = "../"
    parts = [masthead(rel, small=True)]
    no = f"제{iss['issue']}호 · " if iss["issue"] else ""
    parts.append(
        f"""<section class="cover">
  <p class="cover-date">{no}{kdate(iss['date'])}</p>
  <p class="cover-kicker">커버 스토리</p>
  <h1 class="cover-title"><a href="#a01">{esc(iss['cover'])}</a></h1>
  <p class="cover-dek">{esc(iss['cover_dek'])}</p>
</section>"""
    )
    if iss["editor_md"]:
        parts.append(f'<section class="editor"><h2>여는 글</h2>{md(iss["editor_md"])}</section>')
    parts.append(toc_html(iss))
    for a in iss["articles"]:
        parts.append(
            f"""<article id="{a['id']}" class="art sec-{a['key']}">
  <p class="art-sec">{esc(a['section'])}<span>{a['minutes']}분</span></p>
  <h2 class="art-title">{esc(a['title'])}</h2>
  {f'<p class="art-dek">{esc(a["dek"])}</p>' if a['dek'] else ''}
  <div class="art-body">{md(a['md'])}</div>
  <a class="to-toc" href="#top">차례로</a>
</article>"""
        )
    nav = ['<nav class="issue-nav">']
    nav.append(f'<a href="{prev_i["date"]}.html">← {prev_i["date"].month}월 {prev_i["date"].day}일 호</a>' if prev_i else "<span></span>")
    nav.append(f'<a href="{next_i["date"]}.html">{next_i["date"].month}월 {next_i["date"].day}일 호 →</a>' if next_i else "<span></span>")
    nav.append("</nav>")
    parts.append("".join(nav))
    parts.append(footer())
    title = f"{MAG_NAME} {iss['date'].month}월 {iss['date'].day}일 · {iss['cover']}"
    return page(title, '<div id="top"></div><main class="wrap">' + "\n".join(parts) + "</main>", rel, iss["cover_dek"])


def footer() -> str:
    return f'<footer class="foot"><p>{MAG_NAME} — {TAGLINE}</p><p>모든 기사는 공개된 원문을 확인해 AI가 쓰고 엮었습니다. 출처는 기사 끝에 있습니다.</p></footer>'


def render_index(issues: list[dict]) -> str:
    latest = issues[0]
    rel = ""
    link = f"issues/{latest['date']}.html"
    no = f"제{latest['issue']}호 · " if latest["issue"] else ""
    body = [masthead(rel)]
    body.append(f'<p class="tagline">{TAGLINE}</p>')
    body.append(
        f"""<section class="cover cover-home">
  <p class="cover-date">{no}{kdate(latest['date'])}</p>
  <p class="cover-kicker">오늘의 커버 스토리</p>
  <h1 class="cover-title"><a href="{link}#a01">{esc(latest['cover'])}</a></h1>
  <p class="cover-dek">{esc(latest['cover_dek'])}</p>
  <a class="read-btn" href="{link}">이번 호 읽기</a>
</section>"""
    )
    body.append(toc_html(latest, link_prefix=link))
    if len(issues) > 1:
        body.append(archive_list(issues[1:8], "지난 호", rel))
        body.append(f'<p class="more"><a href="archive.html">지난 호 전체 보기</a></p>')
    body.append(footer())
    return page(f"{MAG_NAME} — {TAGLINE}", '<div id="top"></div><main class="wrap">' + "\n".join(body) + "</main>", rel)


def archive_list(issues: list[dict], heading: str, rel: str) -> str:
    items = []
    for i in issues:
        items.append(
            f'<li><a href="{rel}issues/{i["date"]}.html"><span class="ar-d">{i["date"].month}월 {i["date"].day}일 {WEEKDAYS[i["date"].weekday()]}</span>'
            f'<span class="ar-t">{esc(i["cover"])}</span></a></li>'
        )
    return f'<section class="archive"><h2>{heading}</h2><ul>{"".join(items)}</ul></section>'


def render_archive(issues: list[dict]) -> str:
    rel = ""
    body = [masthead(rel, small=True)]
    by_month: dict[tuple[int, int], list[dict]] = {}
    for i in issues:
        by_month.setdefault((i["date"].year, i["date"].month), []).append(i)
    for (y, m), lst in by_month.items():
        body.append(archive_list(lst, f"{y}년 {m}월", rel))
    body.append(footer())
    return page(f"{MAG_NAME} 지난 호", '<main class="wrap">' + "\n".join(body) + "</main>", rel)


def build() -> None:
    files = sorted(ISSUES_DIR.glob("*/*/*.md"), reverse=True)
    if not files:
        sys.exit("issues/ 에 호가 없습니다")
    issues = [parse_issue(f) for f in files]
    issues.sort(key=lambda i: i["date"], reverse=True)
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "issues").mkdir(parents=True)
    shutil.copytree(ASSETS_SRC, OUT / "assets")
    (OUT / ".nojekyll").write_text("")
    for idx, iss in enumerate(issues):
        newer = issues[idx - 1] if idx > 0 else None
        older = issues[idx + 1] if idx + 1 < len(issues) else None
        (OUT / "issues" / f"{iss['date']}.html").write_text(render_issue(iss, older, newer), encoding="utf-8")
    (OUT / "index.html").write_text(render_index(issues), encoding="utf-8")
    (OUT / "archive.html").write_text(render_archive(issues), encoding="utf-8")
    latest = issues[0]
    print(f"빌드 완료: {len(issues)}개 호, 최신 {latest['date']} ({len(latest['articles'])}편, "
          f"{sum(a['chars'] for a in latest['articles']):,}자)")


def main(argv: list[str]) -> None:
    if argv and argv[0] == "--check":
        targets = [Path(p) for p in argv[1:]] or sorted(ISSUES_DIR.glob("*/*/*.md"))[-1:]
        total = 0
        for t in targets:
            probs = check_text(t.name, t.read_text(encoding="utf-8"))
            total += len(probs)
            for p in probs:
                print(p)
        print(f"점검 끝: 문제 {total}건")
        sys.exit(1 if total else 0)
    build()


if __name__ == "__main__":
    main(sys.argv[1:])
