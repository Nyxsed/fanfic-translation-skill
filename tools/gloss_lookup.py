#!/usr/bin/env python3
"""Подбор строк глоссария для главы: один вызов вместо десятка grep.

    python <скилл>/tools/gloss_lookup.py ENG/Book_1/005_Ch_05.md [--glossary glossary.md] [--top 40]

Читает три файла (если есть): проектный `glossary.md` (главный), общую базу `glossary_base.md`
и черновик `glossary_extra.md` (термины из одного фанфика, не проверены). База и черновик
лежат в папке скилла, проектный глоссарий — в текущей папке. Если термин есть в проекте, строки базы и черновика с тем же английским не показываются.

Выводит строки глоссария для терминов этой главы и кандидатов в новые термины
(слова с заглавной буквы, которых нет нигде). Раздел «Правила» в поиск не входит.
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import read_text, COMMENT_RE  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent

STOP = set("""I I'm I'll I've I'd The A An And But Or So Then Now Well Yes No Oh Ah Mr Mrs Miss Ms Dr
Sir Madam He She It They We You His Her Their Our My Your This That These Those There Here What Who
Where When Why How If As At In On Of To For With By From Not Just Still Even Only Maybe Perhaps
Chapter Prologue Epilogue Notes Note Summary Monday Tuesday Wednesday Thursday Friday Saturday Sunday
January February March April May June July August September October November December Christmas
Easter English French German God Lord Lady Professor""".split())


def parse_glossary(path, origin="проект"):
    """Возвращает [(раздел, [англ. варианты], русский, исходная строка, происхождение)] без «Правил»."""
    rows, section, in_rules = [], "", False
    for line in read_text(path).split("\n"):
        if line.startswith("## "):
            section = line[3:].strip()
            in_rules = section.lower().startswith("правил")
            continue
        if in_rules or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or set(cells[0]) <= set("-: ") or cells[0].lower() in ("english", "en", "оригинал"):
            continue
        variants = [v.strip(" *_`") for v in re.split(r"\s*/\s*|\s*;\s*|\s+\(|\)", cells[0]) if v.strip(" *_`)")]
        shown = line.strip() if origin == "проект" else f"| {cells[0]} | {cells[1]} |"
        rows.append((section, variants, cells[1], shown, origin))
    return rows


def _nv(v):
    return re.sub(r"\s+", " ", v.lower().replace("’", "'")).strip()


def load_all(glossary, base=None, extra=None):
    """Проект + база + черновик; низшие по приоритету строки скрываются, если проект/база уже знают термин."""
    g = Path(glossary)
    rows = parse_glossary(g, "проект") if g.exists() else []
    seen = {_nv(v) for r in rows for v in r[1]}
    for origin, p in (("база", base or SKILL_DIR / "glossary_base.md"), ("черновик", extra or SKILL_DIR / "glossary_extra.md")):
        if not Path(p).exists():
            continue
        layer = parse_glossary(p, origin)
        add = [r for r in layer if not any(_nv(v) in seen for v in r[1])]
        rows += add
        seen |= {_nv(v) for r in layer for v in r[1]}
    return rows


def term_regex(term):
    t = re.escape(term.lower().replace("’", "'")).replace(r"\ ", r"\s+")
    tail = r"(?![a-z])" if len(term) <= 3 else ""
    return re.compile(r"(?<![a-z])" + t + tail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("chapter")
    ap.add_argument("--glossary", default="glossary.md")
    ap.add_argument("--base", help="путь к glossary_base.md (по умолчанию в папке скилла)")
    ap.add_argument("--extra", help="путь к glossary_extra.md (по умолчанию в папке скилла)")
    ap.add_argument("--top", type=int, default=40, help="сколько кандидатов в новые термины показать")
    a = ap.parse_args()

    raw = COMMENT_RE.sub(" ", read_text(a.chapter))
    low = raw.lower().replace("’", "'")
    rows = load_all(a.glossary, a.base, a.extra)

    found, known_words = [], set()
    for section, variants, ru, line, origin in rows:
        for v in variants:
            known_words.update(w.lower() for w in re.findall(r"[A-Za-z'’]+", v))
            if term_regex(v).search(low):
                found.append((origin, section, line))
                break

    cnt = Counter(o for o, _, _ in found)
    print(f"# Глоссарий: найдено {len(found)} (проект {cnt['проект']}, база {cnt['база']}, "
          f"черновик {cnt['черновик']}) из {len(rows)} строк")
    cur = None
    for origin in ("проект", "база", "черновик"):
        for o, section, line in found:
            if o != origin:
                continue
            head = f"{origin} / {section}" + (" — НЕ проверено по канону" if origin == "черновик" else "")
            if head != cur:
                print(f"\n## {head}")
                cur = head
            print(line)

    # кандидаты в новые термины: слова с заглавной, которых нет в тексте в нижнем регистре
    words_lower = set(re.findall(r"\b[a-z][a-z'’]*\b", raw))
    cands = Counter()
    cap = re.compile(r"(?<![\w'’])([A-Z][a-z'’]+(?:\s+(?:of|the|de|la|le)?\s*[A-Z][a-z'’]+)*)")
    for para in raw.split("\n"):
        for m in cap.finditer(para):
            words = [w for w in m.group(1).split() if w not in ("of", "the", "de", "la", "le")]
            words = [re.sub(r"['’]s?$", "", w) for w in words]
            words = [w for w in words if w and w not in STOP and w.lower() not in words_lower and len(w) > 2]
            if words:
                cands[" ".join(words)] += 1
    for m in re.finditer(r"\*([A-Z][a-z]+(?: [A-Z]?[a-z]+)?)\*", raw):  # *Expelliarmus*
        if m.group(1) not in cands:
            cands[m.group(1)] += 1

    new = [(w, n) for w, n in cands.most_common()
           if not any(term_regex(w).search(v.lower()) or v.lower() in w.lower()
                      for _, vs, _, _, _ in rows for v in vs)
           and w.lower() not in known_words]
    print(f"\n# Кандидаты в новые термины (нет нигде), топ {a.top} из {len(new)}")
    for w, n in new[: a.top]:
        print(f"- {w} ×{n}")
    print("\nСтроки из «черновика» перед использованием сверь с каноном «Росмэн». Остальной текст на терминологию сканировать не нужно.")


if __name__ == "__main__":
    main()
