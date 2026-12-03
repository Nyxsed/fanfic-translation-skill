#!/usr/bin/env python3
"""Сборка и пополнение общего глоссария `glossary_base.md` из проектных глоссариев.

Собрать с нуля из нескольких фанфиков:
    python <скилл>/tools/merge_glossaries.py --out glossary_base.md --report merge_report.md \
        "Боишься=glossary_a.md" "Шпионаж=glossary_b.md" "Серо-зелёные=glossary_c.md"
  В базу попадают строки, одинаковые минимум в двух глоссариях (--min-sources, по умолчанию 2),
  и строки с расхождениями, где есть явное большинство. Остальное уходит в отчёт.

Пополнить после нового фанфика:
    python <скилл>/tools/merge_glossaries.py --into <скилл>/glossary_base.md --report merge_report.md "Название=glossary.md"
  Новая строка идёт в черновик (glossary_extra.md рядом с базой) с меткой фанфика в третьем столбце.
  В базу она переходит, когда тот же перевод встретился в фанфике с другой меткой.
  Строки черновика без метки считаются пришедшими из прежнего фанфика. Решения из merge_decisions.md
  идут в базу сразу. Существующие строки базы не перезаписываются: расхождения печатаются в отчёте.

Дополнительно:
  --extra-out glossary_extra.md   черновик (в режиме --into по умолчанию рядом с базой);
  tools/merge_decisions.md        принятые решения по расхождениям: строки таблиц принудительно идут в базу;
  tools/merge_exclude.txt         регулярки (по английской части) для исключения шуток и OC.

Что никогда не попадает в базу (специфика фанфика):
  раздел «Правила» и «Прозвища и игра слов»; строки, где английская часть содержит кириллицу
  (пояснения вроде «Дракония о Фадже»); строки с примечанием «фанфика»/«персонаж фанфика»;
  имена героини-AU (Dracaena, Draconia, Drusilla, Dru, Malfoid) и список --skip-regex.
Таблицы с 2 или 3 столбцами (Оригинал | Перевод | Примечание) читаются одинаково: берутся 2 первых.
"""
import argparse
import re
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import read_text, write_text  # noqa: E402

SECTIONS = ["Персонажи", "Места", "Магия и термины", "Прозвища и игра слов"]
SKIP_SECTIONS = ("прозвища", "правила")
DEFAULT_SKIP = r"dracaena|draconia|drusilla|\bdru\b|malfoid|weiss schnee|diana cavendish|\bnia\b"
CANON_HINT = ["росмэн"]  # справочно


def norm_en(s):
    s = s.lower().replace("’", "'").replace("‘", "'")
    s = re.sub(r"[*_`\"“”]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_ru(s):
    s = s.lower().replace("ё", "е")
    s = re.sub(r"[*_`«»\"“”„]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def parse(path):
    """[(section, en, ru, note)] — таблицы любого вида, без «Правил»."""
    rows, section, skip = [], "", False
    for line in read_text(path).split("\n"):
        if line.startswith("## "):
            section = line[3:].strip()
            skip = section.lower().startswith(SKIP_SECTIONS[1])
            continue
        if skip or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or set(cells[0]) <= set("-: ") or cells[0].lower() in ("english", "en", "оригинал"):
            continue
        rows.append((section, cells[0], cells[1], cells[2] if len(cells) > 2 else ""))
    return rows


def split_pairs(en, ru):
    """«A / B | X / Y» → [(A, X), (B, Y)], если частей поровну и нет скобок."""
    if "(" in en or "(" in ru or "/" not in en:
        return [(en, ru)]
    pe, pr = [p.strip() for p in en.split(" / ")], [p.strip() for p in ru.split(" / ")]
    if len(pe) == len(pr) and all(pe) and all(pr) and len(pe) > 1:
        return list(zip(pe, pr))
    return [(en, ru)]


def skipped(section, en, ru, note, skip_re):
    if section.lower().startswith(SKIP_SECTIONS):
        return "раздел прозвищ/правил"
    if re.search(r"[А-Яа-яЁё]", en):
        return "кириллица в английской части"
    if "фанфик" in note.lower():
        return "примечание: персонаж фанфика"
    if skip_re.search(en.lower()) or skip_re.search(ru.lower()):
        return "специфика AU/фанфика"
    return None


def read_decisions(path):
    """key -> (section, en, ru)"""
    decided, sec = OrderedDict(), "Магия и термины"
    if Path(path).exists():
        for line in read_text(path).split("\n"):
            if line.startswith("## "):
                sec = line[3:].strip()
            elif line.startswith("|"):
                c = [x.strip() for x in line.strip().strip("|").split("|")]
                if len(c) >= 2 and not set(c[0]) <= set("-: ") and c[0].lower() not in ("english", "оригинал"):
                    decided[norm_en(c[0])] = (sec, c[0], c[1])
    return decided


EXTRA_HEAD = ["# Дополнительные термины (черновик: найдены только в одном фанфике)", "",
              "Не проверены на каноне «Росмэн». Проектный глоссарий и общая база главнее.", ""]
TABLE_HEAD = ["| English | Русский | Источник |", "|---|---|---|"]


def row_cells(line):
    """Ячейки строки таблицы или None для шапки, разделителя и прочего текста."""
    if not line.startswith("|"):
        return None
    c = [x.strip() for x in line.strip().strip("|").split("|")]
    if len(c) < 2 or set(c[0]) <= set("-: ") or c[0].lower() in ("english", "en", "оригинал"):
        return None
    return c


def append_rows(lines, section, rows):
    """Дописывает строки в конец таблицы раздела; нет раздела — создаёт."""
    start = next((i for i, l in enumerate(lines) if l.strip() == f"## {section}"), None)
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", f"## {section}", ""] + TABLE_HEAD + rows
        return
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    lines[end:end] = rows


def update_into(a, srcs, skip_re, decided):
    """Режим --into: новое в черновик, повтор из другого фанфика — в базу."""
    base_path = Path(a.into)
    extra_path = Path(a.extra_out) if a.extra_out else base_path.with_name("glossary_extra.md")
    base = {norm_en(e): r for _, en, ru, _ in parse(base_path) for e, r in split_pairs(en, ru)}
    lines = read_text(extra_path).rstrip("\n").split("\n") if extra_path.exists() else list(EXTRA_HEAD)

    extra, section = OrderedDict(), ""  # key -> {section, en, ru, label}
    other = []                          # всё, кроме строк с терминами
    for line in lines:
        if line.startswith("## "):
            section = line[3:].strip()
        c = row_cells(line)
        if c is None:
            other.append("| English | Русский | Источник |" if line.startswith("| English |") else
                         "|---|---|---|" if line == "|---|---|" else line)
            continue
        extra[norm_en(c[0])] = {"section": section, "en": c[0], "ru": c[1], "label": c[2] if len(c) > 2 else ""}

    to_base = OrderedDict()  # key -> (section, en, ru)
    added, promoted, updated, conflicts, dropped = [], [], [], [], []
    for label, path in srcs:
        for sec, en, ru, note in parse(path):
            why = skipped(sec, en, ru, note, skip_re)
            if why:
                dropped.append((label, en, why))
                continue
            for e, r in split_pairs(en, ru):
                k = norm_en(e)
                known = to_base[k][2] if k in to_base else base.get(k)
                if known is not None:
                    if norm_ru(known) != norm_ru(r):
                        conflicts.append(f"- **{e}**: в базе «{known}»; {label}: «{r}»")
                    extra.pop(k, None)
                elif k in decided:
                    to_base[k] = decided[k]
                    extra.pop(k, None)
                    promoted.append(f"- {e} → {decided[k][2]} (решение из merge_decisions.md)")
                elif k not in extra:
                    extra[k] = {"section": sec, "en": e, "ru": r, "label": label}
                    added.append(f"- [{sec}] {e} → {r} ({label})")
                else:
                    old = extra[k]
                    if old["label"] == label:  # повторный запуск для того же фанфика
                        if old["ru"] != r:
                            updated.append(f"- {e}: «{old['ru']}» → «{r}» ({label})")
                            old["ru"] = r
                    elif norm_ru(old["ru"]) == norm_ru(r):
                        to_base[k] = (old["section"], old["en"], r)
                        del extra[k]
                        promoted.append(f"- {e} → {r} ({old['label'] or 'прежний фанфик'} и {label})")
                    else:
                        conflicts.append(f"- **{e}**: в черновике «{old['ru']}» "
                                         f"({old['label'] or 'прежний фанфик'}); {label}: «{r}»")

    if to_base:
        base_lines = read_text(base_path).rstrip("\n").split("\n")
        for sec, en, ru in to_base.values():
            # в базе таблицы из двух столбцов
            if f"## {sec}" not in [l.strip() for l in base_lines]:
                base_lines += ["", f"## {sec}", "", "| English | Русский |", "|---|---|"]
            append_rows(base_lines, sec, [f"| {en} | {ru} |"])
        write_text(base_path, "\n".join(base_lines) + "\n")

    for x in extra.values():
        row = f"| {x['en']} | {x['ru']} | {x['label']} |" if x["label"] else f"| {x['en']} | {x['ru']} |"
        append_rows(other, x["section"], [row])
    write_text(extra_path, "\n".join(other).rstrip("\n") + "\n")

    rep = ["# Отчёт пополнения глоссария", ""]
    for title, items in (("Перешло в базу", promoted), ("Новое в черновике", added),
                         ("Обновлено в черновике", updated),
                         ("Расхождения (ничего не изменено, решите)", conflicts),
                         ("Отброшено автоматически (не общие)", [f"- {e} ({l}): {w}" for l, e, w in dropped])):
        if items:
            rep += [f"## {title} ({len(items)})", ""] + items + [""]
    write_text(a.report, "\n".join(rep) + "\n")
    print(f"В базу: {len(to_base)}; новых в черновике: {len(added)}; обновлено: {len(updated)}; "
          f"расхождений: {len(conflicts)}")
    print(f"База: {base_path}\nЧерновик: {extra_path}\nОтчёт: {a.report}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="+", help="Метка=путь или просто путь")
    ap.add_argument("--out", help="куда записать новую базу")
    ap.add_argument("--into", help="существующая база, которую пополнить")
    ap.add_argument("--report", default="merge_report.md")
    ap.add_argument("--min-sources", type=int, default=None)
    ap.add_argument("--skip-regex", default="", help="доп. регулярка исключения (по en и ru)")
    ap.add_argument("--extra-out", help="файл для строк из одного глоссария (черновик)")
    ap.add_argument("--decisions", default=str(Path(__file__).parent / "merge_decisions.md"))
    ap.add_argument("--exclude-file", default=str(Path(__file__).parent / "merge_exclude.txt"))
    a = ap.parse_args()
    if bool(a.out) == bool(a.into):
        sys.exit("Укажи ровно один из режимов: --out (с нуля) или --into (пополнить).")

    excl = []
    if Path(a.exclude_file).exists():
        excl = [l.strip() for l in read_text(a.exclude_file).split("\n") if l.strip() and not l.startswith("#")]
    skip_re = re.compile("|".join([DEFAULT_SKIP] + ([a.skip_regex] if a.skip_regex else []) + excl), re.I)
    decided = read_decisions(a.decisions)
    min_src = a.min_sources or 2

    srcs = []
    for s in a.sources:
        label, _, p = s.partition("=") if "=" in s else (Path(s).stem, "", s)
        srcs.append((label, p))

    if a.into:
        update_into(a, srcs, skip_re, decided)
        return

    # key -> {"section","en","variants": OrderedDict(ru_norm -> [ru, {labels}])}
    table = OrderedDict()
    dropped = []
    for label, path in srcs:
        for sec, en, ru, note in parse(path):
            why = skipped(sec, en, ru, note, skip_re)
            if why:
                dropped.append((label, en, why))
                continue
            for e, r in split_pairs(en, ru):
                k = norm_en(e)
                t = table.setdefault(k, {"section": sec, "en": e, "v": OrderedDict()})
                v = t["v"].setdefault(norm_ru(r), [r, set()])
                v[1].add(label)

    kept, conflicts, singles = OrderedDict(), [], []
    for k, t in table.items():
        variants = list(t["v"].values())
        total = len({l for _, ls in variants for l in ls})
        variants.sort(key=lambda x: -len(x[1]))
        top = variants[0]
        if len(variants) == 1:
            if len(top[1]) >= min_src:
                kept[k] = (t["section"], t["en"], top[0])
            else:
                singles.append((t["section"], t["en"], top[0], sorted(top[1])))
        else:
            tie = len(variants[1][1]) == len(top[1])
            conflicts.append((t["en"], [(r, sorted(ls)) for r, ls in variants], tie))
            if not tie and len(top[1]) >= min_src:
                kept[k] = (t["section"], t["en"], top[0])
            # при ничьей строка в базу не идёт: решает пользователь

    # принятые решения главнее всего
    for k, v in decided.items():
        kept[k] = v
    conflicts = [c for c in conflicts if norm_en(c[0]) not in decided]
    singles = [x for x in singles if norm_en(x[1]) not in decided]

    # запись
    by_sec = defaultdict(list)
    for sec, en, ru in kept.values():
        by_sec[sec].append((en, ru))

    out = ["# Общий глоссарий (канон и общие решения)", "",
           "Строки проектного `glossary.md` главнее строк этого файла.", ""]
    names = [s for s in SECTIONS if s in by_sec] + sorted(s for s in by_sec if s not in SECTIONS)
    for sec in names:
        out += [f"## {sec}", "", "| English | Русский |", "|---|---|"]
        out += [f"| {e} | {r} |" for e, r in sorted(by_sec[sec], key=lambda x: x[0].lower())]
        out.append("")
    write_text(a.out, "\n".join(out))
    print(f"База: {a.out}, строк {len(kept)}")

    if a.extra_out:
        ex = defaultdict(list)
        for sec, en, ru, ls in singles:
            ex[sec].append((en, ru, ", ".join(ls)))
        out = list(EXTRA_HEAD)
        names = [x for x in SECTIONS if x in ex] + sorted(x for x in ex if x not in SECTIONS)
        for sec in names:
            out += [f"## {sec}", ""] + TABLE_HEAD
            out += [f"| {e} | {r} | {l} |" for e, r, l in sorted(ex[sec], key=lambda x: x[0].lower())]
            out.append("")
        write_text(a.extra_out, "\n".join(out))
        print(f"Черновик: {a.extra_out}, строк {len(singles)}")

    rep = [f"# Отчёт слияния глоссариев", "",
           f"Источников: {len(srcs)}; строк в базу: {len(kept)}; расхождений: {len(conflicts)}; "
           f"отброшено как специфика: {len(dropped)}; одиночных кандидатов: {len(singles)}.", ""]
    if conflicts:
        rep += ["## Расхождения между фанфиками (решите, какой вариант общий)", "",
                "Если вариант выбран большинством, он уже в базе; при ничьей строки в базе нет.", ""]
        for en, vs, tie in conflicts:
            rep.append(f"- **{en}**" + (" (ничья)" if tie else "") + ": " +
                       "; ".join(f"«{r}» ← {', '.join(ls)}" for r, ls in vs))
        rep.append("")
    if singles:
        rep += [f"## Кандидаты, найденные только в одном глоссарии ({len(singles)}; не в базе, при --min-sources 1 войдут)", ""]
        for sec, en, ru, ls in singles[:400]:
            rep.append(f"- [{sec}] {en} → {ru} ({', '.join(ls)})")
        if len(singles) > 400:
            rep.append(f"- … ещё {len(singles) - 400}")
        rep.append("")
    if dropped:
        rep += ["## Отброшено автоматически (не общие)", ""]
        for label, en, why in dropped[:300]:
            rep.append(f"- {en} ({label}): {why}")
    write_text(a.report, "\n".join(rep) + "\n")
    print(f"Отчёт: {a.report}")


if __name__ == "__main__":
    main()
