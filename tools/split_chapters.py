#!/usr/bin/env python3
"""Этап 2: разбивка полного .md на файлы глав.

    python <скилл>/tools/split_chapters.py ENG/_source/work.md --out ENG            # пробный прогон (ничего не пишет)
    python <скилл>/tools/split_chapters.py ENG/_source/work.md --out ENG --write    # записать файлы
    ... --out ENG/Book_2 --start 1        # серия: своя подпапка и своя нумерация
    ... --pattern '^#{1,3}\\s+(Act|Scene)\\b'   # нестандартные заголовки глав

Имена: NNN_Prologue.md, NNN_Ch_01.md, NNN_Ch_22+23.md, NNN_Ch_23.5.md, NNN_Epilogue.md.
В файл главы попадает всё от её заголовка до следующего (краткое содержание, примечания автора).
Шапка работы (до первой главы) в главы не идёт и остаётся в исходном .md.
Заголовок главы поднимается до `#`; в начало добавляется <!-- src: … | chapter: … -->.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import read_text, write_text  # noqa: E402

DEFAULT_PATTERN = (r"^#{1,3}\s+\W*(?:Chapters?|Ch\.?|Prologue|Epilogue|Interlude|Prelude|"
                   r"Intermission|Omake|Bonus|Extra)\b")


def label_for(title, fallback_idx):
    t = re.sub(r"[*_`]", "", title)
    nums = re.findall(r"\d+(?:\.\d+)?", t.split(":")[0].split(" - ")[0])
    pad = lambda n: n.zfill(2) if "." not in n else n.split(".")[0].zfill(2) + "." + n.split(".")[1]  # noqa: E731
    low = t.lower()
    if "prologue" in low or "prelude" in low:
        return "Prologue", False
    if "epilogue" in low:
        return "Epilogue", False
    if "interlude" in low or "intermission" in low:
        return "Interlude" + ("_" + "+".join(pad(n) for n in nums) if nums else ""), False
    if nums:
        return "Ch_" + "+".join(pad(n) for n in nums), False
    return f"Ch_x{fallback_idx}", True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--out", required=True, help="папка глав (ENG или ENG/Book_N)")
    ap.add_argument("--start", type=int, help="первый сквозной номер; по умолчанию — следующий за максимальным в --out")
    ap.add_argument("--pattern", default=DEFAULT_PATTERN)
    ap.add_argument("--expect", type=int, help="ожидаемое число глав (Chapters: N/N)")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()

    src = Path(a.source)
    lines = read_text(src).split("\n")
    pat = re.compile(a.pattern, re.I)
    starts = [i for i, ln in enumerate(lines) if pat.match(ln)]
    if not starts:
        sys.exit("Заголовки глав не найдены. Покажи `grep -n '^#' файл` и задай --pattern.")

    header = lines[: starts[0]]
    head_txt = "\n".join(header)
    m = re.search(r"Chapters:\s*(\d+)\s*/\s*(\d+|\?)", head_txt)
    expect = a.expect or (int(m.group(1)) if m else None)

    out = Path(a.out)
    existing = [int(m.group(1)) for p in out.glob("*.md") if (m := re.match(r"(\d+)_", p.name))]
    start = a.start or (max(existing) + 1 if existing else 1)

    bounds = starts + [len(lines)]
    plan, seen, issues = [], {}, []
    for k, (s, e) in enumerate(zip(bounds, bounds[1:])):
        chunk = lines[s:e]
        title = re.sub(r"^#+\s*", "", chunk[0]).strip()
        label, guessed = label_for(title, k + 1)
        if guessed:
            issues.append(f"{title!r}: номер главы не найден, метка {label} — переименуй вручную")
        if label in seen:
            issues.append(f"{title!r}: метка {label} уже занята заголовком {seen[label]!r}")
            label += f"_dup{k}"
        seen[label] = title
        plan.append((start + k, label, title, chunk))

    print(f"Заголовков глав: {len(plan)}" + (f", ожидалось {expect}" if expect else ""))
    if expect and expect != len(plan):
        issues.append(f"число глав {len(plan)} ≠ ожидаемому {expect}: глава без заголовка, сдвоенная или заголовок внутри текста?")
    print(f"{'файл':32} {'строк':>6}  заголовок")
    for num, label, title, chunk in plan:
        n = sum(1 for l in chunk if l.strip())
        print(f"{num:03d}_{label + '.md':28} {n:>6}  {title[:60]}")

    # проверка: шапка + главы = исходник
    total = sum(1 for l in lines if l.strip())
    sum_ch = sum(sum(1 for l in c if l.strip()) for *_, c in plan)
    sum_h = sum(1 for l in header if l.strip())
    print(f"\nНепустых строк: исходник {total} = шапка {sum_h} + главы {sum_ch} → "
          f"{'OK' if total == sum_h + sum_ch else 'НЕ СХОДИТСЯ'}")
    if total != sum_h + sum_ch:
        issues.append("суммарное число непустых строк не сходится")
    print("\nШапка работы (для build/meta.yaml и «Карточки фанфика»), первые строки:")
    print("\n".join(l for l in header if l.strip())[:900])
    for i in issues:
        print("ПРОБЛЕМА:", i)

    if not a.write:
        print("\nПробный прогон. Для записи добавь --write.")
        sys.exit(1 if issues else 0)
    if issues and any("не сходится" in i for i in issues):
        sys.exit("Запись отменена.")

    out.mkdir(parents=True, exist_ok=True)
    for num, label, title, chunk in plan:
        first_level = len(re.match(r"#+", chunk[0]).group(0))
        shift = first_level - 1
        body = []
        for ln in chunk:
            mm = re.match(r"(#{1,6})(\s)", ln)
            if mm and shift and len(mm.group(1)) > shift:
                ln = ln[shift:]
            body.append(ln)
        text = f"<!-- src: {src.stem} | chapter: {label} -->\n" + "\n".join(body).strip("\n") + "\n"
        write_text(out / f"{num:03d}_{label}.md", text)
    print(f"\nЗаписано файлов: {len(plan)} в {out}")


if __name__ == "__main__":
    main()
