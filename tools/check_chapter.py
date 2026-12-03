#!/usr/bin/env python3
"""Проверка перевода главы без чтения её моделью.

    python <скилл>/tools/check_chapter.py ENG/Book_1/005_Ch_05.md RUS/Book_1/005_Ch_05.md
        [--glossary glossary.md] [--forbidden forbidden.txt]

ERROR (код возврата 1): потеряны/задвоены абзацы, HTML, строки-«списки», битые сноски,
несовпадение заголовков/комментариев/разделителей, разделитель не `* * *`.
WARN: типографика, латиница вне курсива, подозрительное соотношение длины,
термины глоссария без русского соответствия, запрещённые формы.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import read_text, COMMENT_RE, SCENE_RE  # noqa: E402
from gloss_lookup import SKILL_DIR, load_all, term_regex  # noqa: E402

BUILTIN_FORBIDDEN = [
    (r"магг", "«маглы», не «магглы» (канон Росмэн)"),
    (r"Снейп", "«Снегг» (Росмэн)"),
    (r"Волдеморт", "«Волан-де-Морт» (Росмэн)"),
]
FN_REF = re.compile(r"\[\^([^\]\s]+)\](?!:)")
FN_DEF = re.compile(r"^\[\^([^\]\s]+)\]:", re.M)


def paragraphs(text):
    """Абзацы для сверки: непустые строки без комментариев-строк и определений сносок."""
    out = []
    for ln in text.split("\n"):
        s = ln.strip()
        if not s or s.startswith("[^") and "]:" in s[:40]:
            continue
        if COMMENT_RE.fullmatch(s):
            continue
        out.append(s)
    return out


def slug_of(path):
    stem = Path(path).stem
    return re.sub(r"[^A-Za-z0-9-]+", "-", stem.replace("+", "-").replace(".", "-")).strip("-")


def strip_markup(s):
    s = COMMENT_RE.sub(" ", s)
    s = re.sub(r"\[\^[^\]]+\]:?[ ]?", "", s)
    s = re.sub(r"\]\([^)]*\)", "]", s)  # URL ссылок
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("eng")
    ap.add_argument("rus")
    ap.add_argument("--glossary", default="glossary.md")
    ap.add_argument("--base", help="glossary_base.md (по умолчанию в папке скилла)")
    ap.add_argument("--forbidden", default="forbidden.txt", help="доп. файл: regex<TAB>пояснение")
    a = ap.parse_args()

    eng, rus = read_text(a.eng), read_text(a.rus)
    errors, warns = [], []
    E, W = errors.append, warns.append

    pe, pr = paragraphs(eng), paragraphs(rus)
    if len(pr) < len(pe):
        E(f"абзацев в RUS меньше: ENG {len(pe)}, RUS {len(pr)} (сноски в счёт не входят): потеряны или склеены абзацы")
    elif len(pr) > len(pe):
        W(f"абзацев в RUS больше: ENG {len(pe)}, RUS {len(pr)} (допустимо, если реплики вынесены из абзаца с ремаркой, "
          "но проверь, нет ли задвоения)")

    # заголовки
    he = [l for l in eng.split("\n") if re.match(r"#{1,6}\s", l)]
    hr = [l for l in rus.split("\n") if re.match(r"#{1,6}\s", l)]
    if len(he) != len(hr) or [l.split()[0] for l in he] != [l.split()[0] for l in hr]:
        E(f"заголовки: ENG {len(he)}, RUS {len(hr)}, уровни не совпадают")
    first = next((l for l in rus.split("\n") if l.strip() and not COMMENT_RE.fullmatch(l.strip())), "")
    if not first.startswith("# "):
        E("первая значимая строка перевода должна быть заголовком `# …`")

    # служебные комментарии копируются без изменений
    ce, cr = COMMENT_RE.findall(eng), COMMENT_RE.findall(rus)
    if ce != cr:
        E(f"служебные комментарии <!-- … --> не совпадают: ENG {len(ce)}, RUS {len(cr)}")

    body_r = COMMENT_RE.sub("", rus)

    # HTML
    for i, ln in enumerate(body_r.split("\n"), 1):
        if re.search(r"</?[A-Za-z][^>]*>|&nbsp;|&[a-z]+;", ln):
            E(f"HTML в строке {i}: {ln.strip()[:60]}")
            break

    # разделители сцен: `* * *` или авторский, если он в оригинале и безопасен для Markdown
    sep_re = re.compile(SCENE_RE.pattern + r"|^\s*={3,}\s*$")
    sep_e = [l.strip() for l in eng.split("\n") if sep_re.match(l) and l.strip() != "—"]
    sep_e_all = [l.strip() for l in eng.split("\n") if sep_re.match(l)]
    sep_r = [l.strip() for l in rus.split("\n") if sep_re.match(l)]
    keep_ok = {x for x in sep_e_all if not re.match(r"^(~{3,}|`{3,})$", x)}
    rl = rus.split("\n")
    for i, ln in enumerate(rl):
        if re.match(r"^\s*(={3,}|-{3,})\s*$", ln) and i > 0 and rl[i - 1].strip():
            E(f"строка {i + 1}: `{ln.strip()}` сразу под текстом превращает абзац в заголовок; нужна пустая строка выше")
    if len(sep_e_all) != len(sep_r):
        E(f"разделители сцен: ENG {len(sep_e_all)}, RUS {len(sep_r)}")
    for x in sorted(set(sep_r)):
        if x != "* * *" and x not in keep_ok:
            E(f"разделитель `{x}` недопустим: нужен `* * *` (авторский символ сохраняется, только если он есть в оригинале и безопасен для Markdown)")

    # строки, которые Markdown превратит в список/цитату/код
    for i, ln in enumerate(rus.split("\n"), 1):
        if sep_re.match(ln):
            continue
        if re.match(r"^(\s*[-+]\s|\*\s(?!\*\s\*$)|\d+[.)]\s)", ln) or re.match(r"^\s*(~~~|```)", ln):
            E(f"строка {i} начинается как список/код: {ln.strip()[:50]}")
        elif re.match(r"^\s*[-–]\s", ln):
            E(f"строка {i}: диалог должен начинаться с «— » (U+2014), а не дефиса/en-dash")
    qe = sum(1 for l in eng.split("\n") if l.startswith(">"))
    qr = sum(1 for l in rus.split("\n") if l.startswith(">"))
    if qe != qr:
        W(f"строки цитат `>`: ENG {qe}, RUS {qr}")

    # сноски
    refs = FN_REF.findall(rus)
    defs = FN_DEF.findall(rus)
    for lab in sorted(set(refs) - set(defs)):
        E(f"сноска [^{lab}] без текста")
    for lab in sorted(set(defs) - set(refs)):
        E(f"текст сноски [^{lab}]: без метки в тексте")
    if len(defs) != len(set(defs)):
        E("повторяющиеся метки сносок")
    slug = slug_of(a.rus)
    for lab in defs:
        if not re.fullmatch(rf"(?:tr|au)-{re.escape(slug)}-\d+", lab):
            E(f"метка [^{lab}] должна иметь вид tr-{slug}-N (или au-…)")

    # типографика (только предупреждения)
    plain = strip_markup(rus)
    for pat, msg in [(r'"', "прямые кавычки \" (нужны «ёлочки»)"),
                     (r"\.\.\.", "три точки вместо «…»"),
                     (r"[^\S\n]{2,}", "двойные пробелы"),
                     (r"\s[-–]\s", "дефис/en-dash вместо «—» внутри строки"),
                     (r" +\n", "пробелы в конце строки")]:
        hits = [i for i, ln in enumerate(plain.split("\n"), 1) if re.search(pat, ln)]
        if hits:
            W(f"{msg}: строки {', '.join(map(str, hits[:8]))}{' …' if len(hits) > 8 else ''}")

    # латиница вне курсива (кроме заклинаний *...*, ссылок, меток)
    nolat = re.sub(r"\*[^*\n]+\*", " ", plain)
    nolat = re.sub(r"https?://\S+|\[\^[^\]]+\]", " ", nolat)
    lat = sorted(set(re.findall(r"\b[A-Za-z][A-Za-z'’-]{2,}\b", nolat)))
    if lat:
        W("латиница вне курсива: " + ", ".join(lat[:15]) + (" …" if len(lat) > 15 else ""))

    # объём
    le, lr = len(re.sub(r"\s+", "", strip_markup(eng))), len(re.sub(r"\s+", "", plain))
    if le:
        ratio = lr / le
        if not 0.85 <= ratio <= 1.5:
            W(f"длина RUS/ENG = {ratio:.2f} (обычно 0.95–1.3): не потерян ли текст?")

    # глоссарий: термин есть в оригинале, а русского стема в переводе нет
    if Path(a.glossary).exists() or a.base:
        low_e, low_r = strip_markup(eng).lower(), plain.lower()
        miss = []
        for _, variants, ru, _, origin in load_all(a.glossary, a.base):
            if origin == "черновик":
                continue
            if any(term_regex(v).search(low_e) for v in variants):
                first_ru = re.split(r"\s*[/;(]\s*", ru)[0].strip(" *_`").lower()
                words = [w for w in re.findall(r"[а-яё-]+", first_ru) if len(w) > 2]
                if not words:
                    continue
                stems = [w[:-2] if len(w) > 5 else w[:-1] if len(w) > 3 else w for w in words]
                if not any(s in low_r for s in stems):
                    miss.append(f"{variants[0]} → {first_ru}")
        if miss:
            W("в оригинале есть, а русского варианта не видно (возможно, склонение/местоимение): "
              + "; ".join(miss[:12]) + (" …" if len(miss) > 12 else ""))

    # запрещённые формы
    forb = list(BUILTIN_FORBIDDEN)
    # общий список из папки скилла + проектный; один и тот же файл дважды не читается
    for path in dict.fromkeys([(SKILL_DIR / "forbidden.txt").resolve(), Path(a.forbidden).resolve()]):
        if not path.exists():
            continue
        for ln in read_text(path).split("\n"):
            if ln.strip() and not ln.startswith("#"):
                pat, _, msg = ln.partition("\t")
                forb.append((pat, msg or "запрещено в forbidden.txt"))
    for pat, msg in forb:
        if re.search(pat, body_r, re.I):
            W(f"запрещённая форма /{pat}/: {msg}")

    for m in errors:
        print("ERROR", m)
    for m in warns:
        print("WARN ", m)
    print(f"\nИтог: абзацев ENG/RUS {len(pe)}/{len(pr)}, ошибок {len(errors)}, предупреждений {len(warns)}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
