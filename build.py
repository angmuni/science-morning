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
from urllib.parse import urlsplit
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


def webp_dimensions(path: Path) -> tuple[int, int]:
    """Validate actual WebP headers without adding a build dependency."""
    data = path.read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError(f"Not a WebP: {path}")
    kind, buf = data[12:16], data[20:]
    if kind == b"VP8X" and len(buf) >= 10:
        return (1 + int.from_bytes(buf[4:7], "little"), 1 + int.from_bytes(buf[7:10], "little"))
    if kind == b"VP8 " and len(buf) >= 10 and buf[3:6] == b"\x9d\x01\x2a":
        return (int.from_bytes(buf[6:8], "little") & 0x3fff,
                int.from_bytes(buf[8:10], "little") & 0x3fff)
    if kind == b"VP8L" and len(buf) >= 5 and buf[0] == 0x2f:
        bits = int.from_bytes(buf[1:5], "little")
        return (1 + (bits & 0x3fff), 1 + ((bits >> 14) & 0x3fff))
    raise ValueError(f"Unsupported WebP header: {path}")


def https_url(s: str) -> bool:
    u = urlsplit(s)
    return u.scheme == "https" and bool(u.hostname) and not u.username and not u.password and not any(c.isspace() for c in s)


def illustration_meta(meta: dict, prefix: str = "", stem: str = "image") -> dict | None:
    """Optional local figure; legacy AI-only issue 5 stays unchanged."""
    name = prefix + stem
    src = meta.get(name, "")
    if not src:
        if any(k.startswith(name + "_") for k in meta):
            raise ValueError(f"Figure metadata without file: {name}")
        return None
    if not re.fullmatch(r"illustrations/\d{4}-\d{2}-\d{2}/[a-z0-9-]+\.webp", src):
        raise ValueError(f"Invalid illustration path: {src}")
    path = ASSETS_SRC / src
    if not path.is_file():
        raise ValueError(f"Illustration missing: {src}")
    alt = meta.get(name + "_alt", "").strip()
    caption = meta.get(name + "_caption", "").strip()
    width = int(meta.get(name + "_width", "0"))
    height = int(meta.get(name + "_height", "0"))
    if not alt or not caption or not (0 < width <= 4096 and 0 < height <= 4096) or webp_dimensions(path) != (width, height):
        raise ValueError(f"Incomplete or incorrect illustration metadata: {src}")
    art = {"src": src, "alt": alt, "caption": caption, "width": width, "height": height}
    kind = meta.get(name + "_kind", "").strip()
    if not kind:
        if not caption.startswith("AI 생성 삽화"):
            raise ValueError(f"Legacy illustration requires AI caption: {src}")
        return art
    if kind not in {"photo", "source-figure", "diagram", "ai"}:
        raise ValueError(f"Invalid figure kind: {src}")
    for field in ("credit", "source", "license", "license_url", "changes"):
        art[field] = meta.get(name + "_" + field, "").strip()
    art["kind"] = kind
    if kind == "ai":
        if not caption.startswith("AI 생성 삽화"):
            raise ValueError(f"AI figure requires explicit caption: {src}")
    elif kind == "diagram":
        if not art["credit"] or not https_url(art["source"]) or not art["license"] or not art["changes"]:
            raise ValueError(f"Own diagram requires basis and credit: {src}")
        if art["license_url"] and not https_url(art["license_url"]):
            raise ValueError(f"Invalid diagram license URL: {src}")
    else:
        if not art["credit"] or not https_url(art["source"]) or not art["license"] or not https_url(art["license_url"]) or not art["changes"]:
            raise ValueError(f"Source figure requires credit, source, license and changes: {src}")
    return art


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
        articles.append({"section": section, "title": title, "dek": dek, "md": content,
                         "image": illustration_meta(attrs), "image2": illustration_meta(attrs, stem="image2")})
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
        "cover_image": illustration_meta(meta, "cover_"),
        "editor_md": editor_md,
        "articles": articles,
    }


# ---------------------------------------------------------------- style check

EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
# 쓰지 않는 상투어 (한 번만 나와도 알림)
CLICHES = ["흥미로운 건", "흥미롭게도", "흥미로운 점", "눈에 띄는 건", "눈에 띄는 점", "주목할 만", "주목할 점",
           "핵심은", "결국", "상징적", "시사하는 바", "시사점", "새 장을", "게임 체인저", "역대급", "의 문법이다",
           "이 지면", "오늘 호의"]
# 한 기사에 한 번까지
LIMITED = ["셈이다", "라는 뜻이다", "라는 이야기다", "대목"]
# 틀에 찍은 끝맺음
ENDING_RE = re.compile(r"(지켜볼|궁금해|관심사|질문이 될|주목된다|기대된다|귀추|것 같다\.)\s*$")
# 틀에 찍은 도입 ("OO 하나가 있다.")
OPENING_RE = re.compile(r"^[^.?!]{2,60}(이|가) 있다\.")


def strip_md(s: str) -> str:
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"`[^`]*`", "", s)
    return s


def body_paragraphs(md_text: str) -> list[str]:
    body = re.split(r"^###\s*출처\s*$", md_text, flags=re.M)[0]
    paras, cur = [], []
    for line in body.splitlines():
        if not line.strip():
            if cur:
                paras.append(cur); cur = []
            continue
        cur.append(line)
    if cur:
        paras.append(cur)
    return paras


def check_text(name: str, text: str) -> list[str]:
    """문체 점검. '문제'는 꼭 고칠 것, '확인'은 사람이 읽고 판단할 것."""
    problems: list[str] = []
    _, body = parse_front_matter(text)
    blocks = [(dict(ATTR_RE.findall(m.group(2))), m.group(3)) for m in BLOCK_RE.finditer(body)]
    if not blocks:  # 초고 파일 등 블록 형식이 아니면 통째로 한 기사로 본다
        blocks = [({}, body)]
    eye_count, openings = 0, []
    for attrs, inner in blocks:
        if attrs.get("section") == "짧게 읽는 소식":
            continue
        lines = inner.strip().splitlines()
        title = next((l[2:].strip() for l in lines if l.startswith("# ")), "(제목 없음)")
        tag = f"{name} 「{title[:18]}」"
        content = "\n".join(l for l in lines if not l.startswith("# "))
        paras = body_paragraphs(content)
        plain_paras = []
        oneline = 0
        for para in paras:
            first = para[0].strip()
            if first.startswith("#") or first.startswith("- [") or first.startswith("<!--") or first.startswith(":::"):
                continue
            raw = " ".join(l.strip() for l in para)
            if raw.startswith(">") and "엔지니어의 눈" in raw:
                eye_count += 1
            if raw.startswith(">") and "엔지니어의 눈" not in raw:
                continue  # 부제
            plain = strip_md(raw.lstrip("> ").replace("**엔지니어의 눈**", "").strip())
            plain_paras.append(plain)
            if "**" in raw.replace("**엔지니어의 눈**", ""):
                problems.append(f"문제 {tag}: 본문 굵은 글씨")
            if plain.count("·") >= 2:
                problems.append(f"문제 {tag}: 가운뎃점 나열")
            if "—" in plain:
                problems.append(f"문제 {tag}: 줄표(—) 사용: …{plain[max(0, plain.index('—')-15):plain.index('—')+10]}…")
            if EMOJI_RE.search(plain):
                problems.append(f"문제 {tag}: 이모지")
            if len(para) >= 3 and all(len(l.strip()) < 120 for l in para) and not first.startswith("-"):
                oneline += 1
            for sent in re.split(r"(?<=[.?!])\s+", plain):
                sent = sent.strip()
                if len(sent) > 200:
                    problems.append(f"확인 {tag}: 아주 긴 문장 {len(sent)}자: {sent[:30]}…")
                if sent and sent[-1] not in ".?!\"'”’)" and len(sent) > 15:
                    problems.append(f"문제 {tag}: 명사형 끝맺음 의심: …{sent[-20:]}")
        if oneline:
            problems.append(f"확인 {tag}: 한 문장씩 줄을 끊어 쓴 문단 {oneline}개 (문단은 한 줄로, 짧은 문장만 잇지 않기)")
        joined = " ".join(plain_paras)
        for w in CLICHES:
            if w in joined:
                problems.append(f"문제 {tag}: 상투어 '{w}'")
        for w in LIMITED:
            n = joined.count(w)
            if n > 1:
                problems.append(f"확인 {tag}: '{w}' {n}번 (한 기사에 한 번까지)")
        attrib = len(re.findall(r"(밝혔다|전했다|따르면|설명했다|보도했다|덧붙였다|적었다)", joined))
        if attrib > 5:
            problems.append(f"확인 {tag}: 출처 표시 {attrib}번 (신문 기사체 의심, 꼭 필요한 곳에만)")
        subheads = len(re.findall(r"^## ", content, flags=re.M))
        if subheads > 1:
            problems.append(f"확인 {tag}: 소제목 {subheads}개 (구분선 --- 으로 바꾸기)")
        if plain_paras:
            last = plain_paras[-1]
            last_sent = re.split(r"(?<=[.?!])\s+", last.strip())[-1]
            if ENDING_RE.search(last_sent):
                problems.append(f"확인 {tag}: 틀에 찍은 끝맺음: …{last_sent[-30:]}")
            if OPENING_RE.match(plain_paras[0]):
                openings.append(title)
    if len(openings) > 1:
        problems.append(f"확인 {name}: 'OO가 있다.'로 여는 기사가 {len(openings)}편: {', '.join(t[:12] for t in openings)}")
    if eye_count > 5:
        problems.append(f"확인 {name}: 엔지니어의 눈 {eye_count}개 (한 호에 3~5개)")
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


def illustration_html(art: dict | None, rel: str, *, cover: bool = False) -> str:
    if not art:
        return ""
    loading = 'fetchpriority="high"' if cover else 'loading="lazy" decoding="async"'
    provenance = ""
    if art.get("kind"):
        kind_label = {"photo": "실제 사진", "source-figure": "원본 도표", "diagram": "설명 도표", "ai": "AI 생성 삽화"}[art["kind"]]
        credit = esc(art["credit"])
        source = f'<a href="{esc(art["source"])}" target="_blank" rel="noopener">원문</a>' if https_url(art["source"]) else ""
        license_text = esc(art["license"])
        if https_url(art["license_url"]):
            license_text = f'<a href="{esc(art["license_url"])}" target="_blank" rel="noopener">{license_text}</a>'
        provenance = '<span class="figure-provenance">' + " · ".join(x for x in [kind_label, credit, source, license_text, esc(art["changes"])] if x) + '</span>'
    return (
        f'<figure class="illustration{" illustration-cover" if cover else ""}">'
        f'<img src="{rel}assets/{esc(art["src"])}" alt="{esc(art["alt"])}" '
        f'width="{art["width"]}" height="{art["height"]}" {loading}>'
        f'<figcaption>{esc(art["caption"])}{provenance}</figcaption></figure>'
    )


def article_body(a: dict, rel: str) -> str:
    """Place a second figure at the first section break, or near mid-article."""
    content = a["md"]
    if not a.get("image2"):
        return md(content)
    body, sep, sources = content.partition("\n### 출처")
    divider = "\n\n---\n\n"
    if divider in body:
        left, right = body.split(divider, 1)
        left += "\n\n---"
    else:
        paragraphs = body.split("\n\n")
        cut = max(1, len(paragraphs) // 2)
        left, right = "\n\n".join(paragraphs[:cut]), "\n\n".join(paragraphs[cut:])
    return md(left) + illustration_html(a["image2"], rel) + md(right + (sep + sources if sep else ""))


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
    if iss["date"] >= dt.date(2026, 12, 29):
        article_count = sum(a["section"] != "짧게 읽는 소식" for a in iss["articles"])
        brief_count = sum(len(re.findall(r"^### (?!출처\s*$).+", a["md"], flags=re.M))
                          for a in iss["articles"] if a["section"] == "짧게 읽는 소식")
        count_label = f"기사 {article_count}편 · 단신 {brief_count}건"
    else:
        count_label = f"기사 {len(iss['articles'])}편"
    return f'<section class="toc"><h2>이번 호 차례 <small>{count_label} · 약 {total}분</small></h2><ol>{"".join(rows)}</ol></section>'


def render_issue(iss: dict, prev_i: dict | None, next_i: dict | None) -> str:
    rel = "../"
    parts = [masthead(rel, small=True)]
    no = f"제{iss['issue']}호 · " if iss["issue"] else ""
    parts.append(
        f"""<section class="cover">
  <p class="cover-date">{no}{kdate(iss['date'])}</p>
  <p class="cover-kicker">커버 스토리</p>
  <h1 class="cover-title"><a href="#a01">{esc(iss['cover'])}</a></h1>
  <p class="cover-dek">{esc(iss['cover_dek'])}</p>{illustration_html(iss["cover_image"], rel, cover=True)}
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
  {illustration_html(a["image"], rel)}<div class="art-body">{article_body(a, rel)}</div>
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
  <p class="cover-dek">{esc(latest['cover_dek'])}</p>{illustration_html(latest["cover_image"], rel, cover=True)}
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
        must = 0
        for t in targets:
            must += sum(1 for p in check_text(t.name, t.read_text(encoding="utf-8")) if p.startswith("문제"))
        print(f"점검 끝: 꼭 고칠 것 {must}건, 읽고 판단할 것 {total - must}건")
        sys.exit(1 if must else 0)
    build()


if __name__ == "__main__":
    main(sys.argv[1:])
