# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Мир версии игры, к числам которой привязаны проверки: окно игры автора, его живой бой, страницы poe2db тех дней,
план DoV проекта (plans/hc-ssf-dov), дерево умений и зоны с интерлюдиями — всё на данных 0.5.5.10. После установки данных
новой версии игры (catalog/refresh.py --install) текущим стал другой каталог, а мир 0.5.5.10 остался на диске по папкам:
каталог — catalog/data/0.5.5.10 (root, catalog), дерево умений, восхождения и атлас — work/after-release/world-0.5.5.10/static
(static), справочник игры и шаблон кампании — work/after-release/world-0.5.5.10/knowledge (knowledge). Проверка логики,
помеченная world, идёт на этом мире всегда, какой бы каталог ни стоял (pin, app, lines); мира рядом нет — пропуск, а не
сверка чисел одной версии с данными другой.

Парные проверки — тот же случай на текущих данных игры 1.0 (new_world): ответ по данным 1.0.

Для проверок, не для программы: окно программы этот модуль не использует."""
import atexit
import contextlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gamedata
import i18n

VERSION = '0.5.5.10'
# дерево, атлас, справочник и шаблон мира VERSION, сохранённые при установке данных 1.0 (11.12.2026; README.txt там же)
WORLD = Path('work') / 'after-release' / ('world-%s' % VERSION)
HERE = Path(__file__).resolve().parent
_ROOTS = {}


def _project(project):
    return Path(project) if project else HERE.parent


def root(project=None):
    """Папка каталога, где текущая версия — VERSION (её понимают gamedata.load и server.App(catalog_dir=…)): сама
    catalog/data, если стоит она, иначе временная папка с current.txt — полным путём к catalog/data/VERSION
    (gamedata.load берёт папку версии как есть). Нет папки версии — None."""
    base = _project(project) / 'catalog' / 'data'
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


def catalog(project=None):
    """Каталог версии VERSION (gamedata.load) или None."""
    r = root(project)
    return gamedata.load(r) if r else None


def folder(project=None):
    """Папка каталога версии VERSION (catalog/data/0.5.5.10) или None."""
    f = _project(project) / 'catalog' / 'data' / VERSION
    return f if (f / 'meta.json').is_file() else None


def static(project=None):
    """Папка файлов дерева мира VERSION — tree.json, treestats*.json (что дают узлы, на языках), treevalues.json,
    ascendancy.json, atlas*.json: их копия work/after-release/world-VERSION/static, а без неё — planner/static, если
    текущие данные — VERSION. Иначе None."""
    base = _project(project)
    saved = base / WORLD / 'static'
    if (saved / 'tree.json').is_file():
        return saved
    return base / 'planner' / 'static' if old_world(base) else None


def knowledge(project=None):
    """Папка справочника игры (landmarks.json) и шаблона кампании (campaign.json) мира VERSION: их копия
    work/after-release/world-VERSION/knowledge, а без неё — knowledge/, если текущие данные — VERSION. Иначе None. Прочие
    файлы knowledge/ (waystones.json, area-variants.json, no-return.json) с данными 1.0 не менялись — программа берёт
    их как есть."""
    base = _project(project)
    saved = base / WORLD / 'knowledge'
    if (saved / 'landmarks.json').is_file():
        return saved
    return base / 'knowledge' if old_world(base) else None


def ready(project=None):
    """Весь мир VERSION на диске: каталог, дерево, справочник."""
    return bool(root(project) and static(project) and knowledge(project))


MISSING = 'нет мира игры %s рядом: каталога catalog/data/%s, дерева и справочника %s' % (VERSION, VERSION, WORLD.as_posix())


def world(test):
    """Пометка проверки (или класса проверок) на мире VERSION: каталог, дерево умений, справочник и шаблон — его, по
    папкам, какой бы каталог ни стоял. Мира рядом нет — пропуск с причиной MISSING. Пометку читают общие setUp проверок
    (pinned_test); программу на этот мир ставят app / pin, строки узлов на языках — lines."""
    test.pinned_world = True
    return unittest.skipUnless(ready(), MISSING)(test)


def pinned_test(case):
    """Идёт ли проверка case (unittest.TestCase) на мире VERSION: помечена world она сама или её класс."""
    return bool(getattr(getattr(case, case._testMethodName, None), 'pinned_world', False)
                or getattr(type(case), 'pinned_world', False))


def pin(app, project=None):
    """Программа (server.App) — на мир VERSION: дерево и что дают узлы (treestats*.json, treevalues.json), восхождения,
    атлас — из static(), справочник игры и шаблон кампании — из knowledge(). Каталог даётся при создании программы:
    server.App(…, catalog_dir=root()) — app() делает и то и другое. Звать до load_plan."""
    s, k = static(project), knowledge(project)
    app.tree_path, app.treestats_path = s / 'tree.json', s / 'treestats.json'
    app.ascendancy_path = s / 'ascendancy.json'
    app.atlas_path, app.atlasstats_path = s / 'atlas.json', s / 'atlasstats.json'
    app.marks_path, app.template_path = k / 'landmarks.json', k / app.template_path.name
    return app


def app(log_path, plan_path, runs_dir, project=None, **kw):
    """server.App на мире VERSION: каталог по папке (root), дерево и справочник — pin."""
    import server
    return pin(server.App(log_path, plan_path, runs_dir, catalog_dir=root(project), **kw), project)


@contextlib.contextmanager
def lines(project=None):
    """Строки узлов дерева на языках клиента (i18n.node_lines — planner/static/treestats.<язык>.json) — из мира VERSION,
    пока действует: менеджер контекста (with, TestCase.enterContext). Память строк чистится на входе и на выходе."""
    with mock.patch.object(i18n, 'STATIC_DIR', static(project)):
        i18n._node_lines.clear()
        try:
            yield
        finally:
            i18n._node_lines.clear()


def old_world(project=None):
    """Текущие данные игры — версии VERSION (catalog/data/current.txt). Проверки мира VERSION от этого не зависят — они
    берут его по папкам (world); здесь — только запасной путь static и knowledge, когда копии мира в work/ нет."""
    base = _project(project)
    try:
        return (base / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip() == VERSION
    except OSError:
        return False


NEW = '1.0'
NEW_WORLD = 'парная проверка на данных игры %s: текущие данные игры — другой версии' % NEW


def new_world(project=None):
    """Текущие данные игры — версии 1.0 (ранний каталог «1.0.0.2-early» или полный): на них идут парные проверки — тот
    же случай, что у проверки мира VERSION, с ответом по данным 1.0. Числа таких проверок — данных в день их записи (что
    за каталог — в docstring проверки): каталог пересобран — сверить и поправить по новым данным."""
    try:
        current = (_project(project) / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        return False
    return current.split('.')[:2] == NEW.split('.')
