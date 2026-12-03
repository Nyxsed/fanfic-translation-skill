#!/usr/bin/env python3
"""Этап 1: HTML → Markdown (Pandoc) + автоматическая чистка + сверка объёма.

    python <скилл>/tools/html2md.py ENG/_source/work.html

Результат: ENG/_source/work.md. HTML не читать и не править.
Чистка: мусор сайта (AO3-кнопки, навигация), остатки тегов и атрибутов, `:::`,
разделители сцен → `* * *`, лишние пустые строки, абзац = одна строка.
Шапку работы скрипт НЕ удаляет: она нужна для этапа 2.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import read_text, write_text  # noqa: E402

JUNK = re.compile(
    r"^\s*(?:\[?\s*)?(?:Kudos|Comments?|Bookmarks?|Share|Hide Creator's Style|Next Chapter|Previous Chapter|"
    r"Chapter Index|Entire Work|Subscribe|Leave a comment|Add Comment|Top|Back to top|Works inspired by|"
    r"Log in|Skip to|Jump to|Collections:|Language:|Words:|Published:|Updated:|Stats:)\b.*$",
    re.I,
)
PANDOC_FMT = ("markdown-raw_html-native_divs-native_spans-fenced_divs-bracketed_spans"
              "-header_attributes-link_attributes-smart")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    src = Path(sys.argv[1])
    dst = src.with_suffix(".md")
    if not shutil.which("pandoc"):
        sys.exit("Pandoc не найден. Установи: winget install JohnMacFarlane.Pandoc  (нужен 3.0+)")
    ver = subprocess.run(["pandoc", "--version"], capture_output=True, text=True).stdout.split("\n")[0]
    print(ver)

    html = read_text(src)
    n_html = len(re.findall(r"<p[ >]", html, re.I))

    subprocess.run(["pandoc", "-f", "html", "-t", PANDOC_FMT, "--wrap=none", str(src), "-o", str(dst)], check=True)
    text = read_text(dst)

    removed = []
    out = []
    for ln in text.split("\n"):
        s = ln.strip()
        if re.fullmatch(r"-{3,}|_{3,}|\*{3,}|\*\s\*\s\*|~{3,}|!\[[^\]]*\]\([^)]*\)", s):
            ln = "* * *"
        elif s.startswith(":::") or re.fullmatch(r"\{[^}]*\}", s):
            removed.append(s)
            continue
        elif JUNK.match(s) and len(s) < 80:
            removed.append(s)
            continue
        ln = re.sub(r"</?(?:span|div|center|font|br)[^>]*>", "", ln)
        ln = re.sub(r"\{[#.][^}]*\}", "", ln)
        ln = ln.replace(" ", " ").rstrip()
        out.append(ln)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"
    write_text(dst, text)

    paras = sum(1 for l in text.split("\n") if l.strip() and l.strip() != "* * *" and not l.startswith("#"))
    print(f"{dst}: непустых строк-абзацев {paras}, <p> в HTML {n_html}")
    if n_html and not 0.8 <= paras / n_html <= 1.25:
        print("ВНИМАНИЕ: объёмы расходятся >20%: проверь, не пропал ли текст (шапка и заголовки идут в счёт).")
    if removed:
        print(f"Удалено строк мусора: {len(removed)} (первые: {removed[:5]})")
    left = len(re.findall(r"</?[A-Za-z][^>]*>", text))
    if left:
        print(f"ВНИМАНИЕ: остались HTML-теги: {left}; найди grep -nE '</?[a-z]' {dst}")
    print(f'Дальше: python "{Path(__file__).resolve().parent / 'split_chapters.py'}" "{dst}" --out ENG')


if __name__ == "__main__":
    main()
