"""Общие функции для скриптов tools/. Только стандартная библиотека, Python 3.8+."""
import io
import re
import sys

# Windows: консоль часто cp1251/cp866, форсируем UTF-8 для вывода
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass


def read_text(path):
    """Читает файл как UTF-8 (BOM допускается), переводы строк нормализует к \\n."""
    with io.open(path, "r", encoding="utf-8-sig", newline=None) as f:
        return f.read()


def write_text(path, text):
    """Пишет UTF-8 без BOM, LF."""
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def natural_key(s):
    """Естественная сортировка: 2 < 10, подпапки по именам."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


SCENE_RE = re.compile(r"^\s*(?:\*\s*\*\s*\*|\*{3,}|-{3,}|_{3,}|~{3,}|—|–|#{1,}\s*\*+)\s*$")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
