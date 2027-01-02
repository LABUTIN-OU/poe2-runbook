# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Счёт урона Path of Building (PoE2) для программы: папка pob из архива его выпуска.

    python -I -X utf8 packaging/pobcore.py <архив выпуска> [<папка>]

Архив выпуска — исходники метки: https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2, Releases, «Source code (zip)».
<папка> — pob в папке исходников программы; прежние файлы в ней заменяются. Что получается:
    core.zip                 — сам счёт: его код и данные игры, без изменений; в комментарии архива — версия;
    lua51.dll, lua-utf8.dll  — его интерпретатор (LuaJIT) и его же библиотека строк;
    core.sha256              — их суммы: с другими файлами программа счёт не запустит (planner/pobcount.py, files).

Чего программе не нужно (SKIP), того в архиве нет: обновление, запросы в сеть и библиотеки к ним, данные торговли, описания
свойств для подсказок его окна, проверки. Один и тот же выпуск даёт одни и те же байты.

Новый выпуск — сперва экзамен, потом программа: числа на настоящих боях и героях должны остаться верными. Лицензии того, что вошло,
— в notices.py: версия в записи другая — сборка стоит, пока их не проверят."""
import hashlib
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAIN = 'src/HeadlessWrapper.lua'                # по нему видно, где в архиве выпуска начинается папка счёта
DLLS = ('lua51.dll', 'lua-utf8.dll')
CORE, SUMS = 'core.zip', 'core.sha256'
KEEP = re.compile(r'LICENSE\.md$|src/|runtime/lua/(?:dkjson|xml)\.lua$|runtime/lua/sha1/')
SKIP = re.compile(r'src/(?:Update\w+|LaunchInstall|LaunchServer)\.lua$|src/TreeData/[^/]+/tree\.json$|src/Data/StatDescriptions/'
                  r'|src/Data/(?:QueryMods|TradeSiteStats)\.lua$|src/(?!.*\.lua$)')
NAME = 'Path of Building (PoE2) %s'


def version(manifest):
    """Версия выпуска — из его manifest.xml."""
    m = re.search(r'<Version number="([\d.]+)"', manifest)
    if not m:
        sys.exit('no version in manifest.xml')
    return m.group(1)


def make(release, folder):
    """Папка folder из архива выпуска release. -> (версия, {файл: размер})."""
    with zipfile.ZipFile(release) as z:
        names = z.namelist()
        root = next((n[:-len(MAIN)] for n in names if n.endswith(MAIN)), None)
        if root is None:
            sys.exit('%s: no %s in it' % (release, MAIN))
        mine = {n[len(root):]: n for n in names if n.startswith(root) and not n.endswith('/')}
        what = version(z.read(mine['manifest.xml']).decode('utf-8', 'replace'))
        folder.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder / CORE, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as out:
            out.comment = (NAME % what).encode('ascii')
            for rel in sorted(mine):
                if KEEP.match(rel) and not SKIP.match(rel):
                    one = zipfile.ZipInfo(rel, (1980, 1, 1, 0, 0, 0))
                    one.compress_type, one.create_system = zipfile.ZIP_DEFLATED, 0
                    out.writestr(one, z.read(mine[rel]))
        for name in DLLS:
            (folder / name).write_bytes(z.read(mine['runtime/' + name]))
    return what, seal(folder)


def seal(folder):
    """Записать суммы файлов папки folder, какие они есть (после подписи сборки библиотеки другие). -> {файл: размер}."""
    files = {n: (Path(folder) / n).read_bytes() for n in (CORE,) + DLLS}
    (Path(folder) / SUMS).write_text(''.join('%s  %s\n' % (hashlib.sha256(b).hexdigest(), n) for n, b in files.items()),
                                     encoding='ascii', newline='\n')
    return {n: len(b) for n, b in files.items()}


def main(argv):
    if len(argv) not in (1, 2):
        sys.exit(__doc__.split('\n\n')[1].strip())
    folder = Path(argv[1]) if len(argv) > 1 else HERE.parent / 'pob'
    what, sizes = make(Path(argv[0]), folder)
    print('%s -> %s' % (NAME % what, folder))
    for name, size in sizes.items():
        print('  %-14s %9d' % (name, size))


if __name__ == '__main__':
    main(sys.argv[1:])
