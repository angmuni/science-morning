#!/usr/bin/env python3
"""drafts/DATE/*.md 초고들을 한 호(issues/YYYY/MM/DATE.md)로 묶는다.
각 초고 파일: article 블록들 + (선택) '<!-- briefs -->' 아래 짧은 소식 항목.
사용법: python3 tools/assemble.py DATE ISSUE_NO "표지 제목" "표지 한 줄" editor.md
"""
import sys, re
from pathlib import Path
root = Path(__file__).resolve().parent.parent
date, no, cover, cover_dek, editor = sys.argv[1:6]
order = ["ai", "swe", "storage", "space", "life"]
d = root / "drafts" / date
files = [d / f"{n}.md" for n in order if (d / f"{n}.md").exists()]
files += [f for f in sorted(d.glob("*.md")) if f not in files and f.name != Path(editor).name]
arts, briefs = [], []
for f in files:
    t = f.read_text(encoding="utf-8")
    main, _, br = t.partition("<!-- briefs -->")
    arts.append(main.strip())
    if br.strip():
        briefs.append(br.strip())
ed = Path(editor).read_text(encoding="utf-8").strip()
y, m, _ = date.split("-")
out = root / "issues" / y / m / f"{date}.md"
out.parent.mkdir(parents=True, exist_ok=True)
text = f"---\ndate: {date}\nissue: {no}\ncover: {cover}\ncover_dek: {cover_dek}\n---\n\n::: editor\n{ed}\n:::\n\n"
text += "\n\n".join(arts)
if briefs:
    text += '\n\n::: article section="짧게 읽는 소식"\n# 짧게 읽는 소식\n> 기사로 쓰기엔 작지만 알아 둘 만한 소식들.\n\n' + "\n\n".join(briefs) + "\n:::\n"
out.write_text(text, encoding="utf-8")
print(out)
