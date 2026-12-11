# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Каталог версии игры, к числам которой привязаны проверки: окно игры автора, его живой бой, страницы poe2db тех дней —
всё на данных 0.5.5.10. После установки данных новой версии игры (catalog/refresh.py --install) текущим станет другой
каталог, а папка catalog/data/0.5.5.10 останется на диске: проверки берут её — по папке, как test_craftplan. Нет папки —
None, и проверка пропускается, а не сверяет числа одной версии с данными другой.

Для проверок, не для программы: окно программы этот модуль не использует."""
import atexit
import shutil
import tempfile
from pathlib import Path

import gamedata

VERSION = '0.5.5.10'
_ROOTS = {}


def root(project):
    """Папка каталога, где текущая версия — VERSION (её понимают gamedata.load и server.App(catalog_dir=…)): сама
    catalog/data, если стоит она, иначе временная папка с current.txt — полным путём к catalog/data/VERSION
    (gamedata.load берёт папку версии как есть). Нет папки версии — None."""
    base = Path(project) / 'catalog' / 'data'
    try:
        if (base / 'current.txt').read_text(encoding='utf-8').strip() == VERSION:
            return base
    except OSError:
        pass
    folder = base / VERSION
    if not (folder / 'meta.json').is_file():
        return None
    key = str(folder.resolve())
    if key not in _ROOTS:
        tmp = Path(tempfile.mkdtemp(prefix='catalog-%s-' % VERSION))
        (tmp / 'current.txt').write_text(key, encoding='utf-8')
        atexit.register(shutil.rmtree, str(tmp), True)
        _ROOTS[key] = tmp
    return _ROOTS[key]


def catalog(project):
    """Каталог версии VERSION (gamedata.load) или None."""
    r = root(project)
    return gamedata.load(r) if r else None


def folder(project):
    """Папка каталога версии VERSION (catalog/data/0.5.5.10) или None."""
    f = Path(project) / 'catalog' / 'data' / VERSION
    return f if (f / 'meta.json').is_file() else None


OLD_WORLD = ('проверка на плане DoV проекта, дереве умений и зонах игры %s: в текущих данных игры их узлов и зон нет — '
             'перепривязать к миру %s (каталог, дерево, справочник) или к плану новой версии игры' % (VERSION, VERSION))


def old_world(project=None):
    """Текущие данные игры — версии VERSION. Тогда идут и проверки, привязанные к плану DoV проекта (plans/hc-ssf-dov),
    дереву умений и зонам той версии: узлы дерева, интерлюдии, названия записей справочника. На данных другой версии
    игры этих узлов и зон нет (1.0: интерлюдии убраны, дерево другое) — такие проверки пропускаются с причиной
    OLD_WORLD, пока их не перепривязали: каталог той версии лежит по папке (root), а дерева и справочника той версии
    в проекте нет."""
    base = Path(project) if project else Path(__file__).resolve().parent.parent
    try:
        return (base / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip() == VERSION
    except OSError:
        return False
