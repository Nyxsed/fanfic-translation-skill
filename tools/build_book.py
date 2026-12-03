#!/usr/bin/env python3
"""Этап 4: сборка книги из RUS/ в build/ (FB2 и EPUB).

    python <скилл>/tools/build_book.py                       # все книги, оба формата, только готовые подряд с начала
    python <скилл>/tools/build_book.py --book Book_1 --formats epub
    python <скилл>/tools/build_book.py --all                 # включить все переведённые главы, даже с пропусками

Что делает:
  • собирает список глав естественной сортировкой, пропуская папки/файлы на `_`;
  • режет на готовые подряд с начала (сверка с ENG/) и сообщает, на какой главе сборка обрывается;
  • для FB2 подключает tools/scene.lua: без него `* * *` пропадает (Pandoc пишет <empty-line/>);
  • --strip-comments убирает служебные <!-- … -->;
  • печатает предупреждения Pandoc и сверяет число глав в результате.
Метаданные: build/meta_<Book>.yaml, иначе build/meta.yaml.
"""
import argparse
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import natural_key, read_text  # noqa: E402

ROOT = Path.cwd()


def chapters(base):
    """{группа: [относительные пути]}: группа = подпапка книги или '' для одной книги."""
    groups = {}
    for p in sorted(base.rglob("*.md"), key=lambda p: natural_key(p.relative_to(base))):
        rel = p.relative_to(base)
        if any(part.startswith("_") for part in rel.parts):
            continue
        g = rel.parts[0] if len(rel.parts) > 1 else ""
        groups.setdefault(g, []).append(rel)
    return groups


def title_of(meta):
    m = re.search(r"^title:\s*[\"']?(.+?)[\"']?\s*$", read_text(meta), re.M)
    return re.sub(r'[\\/:*?"<>|]+', "", m.group(1)).strip() if m else "book"


def pandoc_major():
    out = subprocess.run(["pandoc", "--version"], capture_output=True, text=True).stdout
    m = re.search(r"pandoc(?:\.exe)?\s+(\d+)\.", out)
    return int(m.group(1)) if m else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", help="имя подпапки книги, например Book_1")
    ap.add_argument("--formats", default="fb2,epub")
    ap.add_argument("--all", action="store_true", help="не обрывать на первой непереведённой главе")
    a = ap.parse_args()

    if not shutil.which("pandoc"):
        sys.exit("Pandoc не найден (winget install JohnMacFarlane.Pandoc).")
    major = pandoc_major()
    lua = Path(__file__).parent / "scene.lua"
    eng, rus = chapters(ROOT / "ENG"), chapters(ROOT / "RUS")
    if not rus:
        sys.exit("В RUS/ нет переведённых глав.")
    build = ROOT / "build"
    build.mkdir(exist_ok=True)

    for g, files in rus.items():
        if a.book and g != a.book:
            continue
        meta = build / f"meta_{g}.yaml"
        if not meta.exists():
            meta = build / "meta.yaml"
        if not meta.exists():
            sys.exit("Нет build/meta.yaml (шаблон — docs/build.md).")

        todo, eng_list = list(files), eng.get(g, [])
        if not a.all and eng_list:
            have = set(files)
            ready = []
            for rel in eng_list:
                if rel in have:
                    ready.append(rel)
                else:
                    print(f"[{g or 'книга'}] обрыв: нет перевода для ENG/{rel.as_posix()}; "
                          f"в сборку войдут {len(ready)} из {len(eng_list)} глав")
                    break
            todo = ready
        if not todo:
            print(f"[{g or 'книга'}] нет готовых глав подряд с начала, пропуск")
            continue

        paths = [str(ROOT / "RUS" / rel) for rel in todo]
        name = title_of(meta) + (f"_{g}" if g and len(rus) > 1 and meta.name == "meta.yaml" else "")
        h1 = sum(1 for p in paths for ln in read_text(p).split("\n") if ln.startswith("# "))
        for fmt in a.formats.split(","):
            outp = build / f"{name}.{fmt}"
            cmd = ["pandoc", "--strip-comments", str(meta), *paths, "-o", str(outp)]
            if fmt == "fb2":
                cmd[1:1] = ["--lua-filter", str(lua)]
            elif fmt == "epub":
                cmd += ["--toc", "--split-level=1"] if major >= 3 else ["--toc", "--epub-chapter-level=1"]
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
            if res.stderr.strip():
                print(f"[{outp.name}] ПРЕДУПРЕЖДЕНИЯ PANDOC:\n{res.stderr.strip()}")
            if res.returncode:
                sys.exit(f"Pandoc завершился с ошибкой ({res.returncode})")
            if fmt == "epub":
                with zipfile.ZipFile(outp) as z:
                    n = len([x for x in z.namelist() if re.search(r"text/ch\d+\.xhtml$", x)])
                print(f"[{outp.name}] глав в EPUB {n}, заголовков `#` в исходниках {h1}, файлов {len(paths)} "
                      f"→ {'OK' if n == h1 else 'ПРОВЕРЬ'}")
            elif fmt == "fb2":
                print(f"[{outp.name}] готово, разделители сцен: {read_text(outp).count('<p>* * *</p>')}")
            else:
                print(f"[{outp.name}] готово")
        if major < 3:
            print("Pandoc < 3.0: рекомендуется обновить.")
    print("Остальные форматы: ebook-convert build/<имя>.epub build/<имя>.azw3 (Calibre).")


if __name__ == "__main__":
    main()
