# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Петли ударов боссов — в папку программы (задание work/bestiary/TASK-hit-clips-system-2026-12-20.md, часть Б):
принятые связки набора (договор work/bestiary/boss-clips/CONTRACT.md, формат 1) кладутся в planner/static/clips/<связка>/
— index.json байт в байт, петли только того вида, что играет в окне программы (server.CLIP_KIND), и кадры still.
Установщик берёт папку static целиком (packaging/PoE2Runbook.spec), сервер читает её сам (server.clip_sets).

    python -X utf8 planner/clipset.py <папка набора> [--check] [--to <папка>]

<папка набора> — work/bestiary/boss-clips/<версия игры> (пока набора части А нет — образец
work/bestiary/boss-clips-sample/1.0.0.5). Связка без index.json не принята — её нет и в программе. Каждая петля каждой
записи ударов должна лежать в наборе файлом этого вида и пройти проверку сервера (server.clip_index), каждый кадр still —
файлом: чего-то нет — отказ, ничего не записано. После записи в папке программы ровно связки набора: связки, которых в
наборе больше нет, и лишние файлы (другой вид петель, manifest.json набора) убираются. --check — только проверить и
сказать, что изменится; --to — другая папка вместо planner/static/clips (проверки)."""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import server  # noqa: E402


def wanted(folder, kind):
    """Файлы связки набора, которые идут в программу: [имя] (index.json первым) или текст отказа."""
    try:
        idx = json.loads((folder / 'index.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        return 'index.json: %s' % e
    if not isinstance(idx, dict) or idx.get('format') != server.CLIP_FORMAT or idx.get('bundle') != folder.name:
        return 'index.json: not format %d of bundle %s' % (server.CLIP_FORMAT, folder.name)
    pattern = (idx.get('files') or {}).get(kind)
    if not isinstance(pattern, str) or '{file}' not in pattern:
        return 'index.json: no file pattern for %s' % kind
    names, bad = ['index.json'], []
    for key, rec in sorted((idx.get('hits') or {}).items()):
        for lp in rec.get('loops') or ():
            name = pattern.replace('{file}', str(lp.get('file')))
            if not (folder / name).is_file():
                bad.append('%s: no %s' % (key, name))
            names.append(name)
        still = (rec.get('silent') or {}).get('still')
        if still:
            if not (folder / still).is_file():
                bad.append('%s: no %s' % (key, still))
            names.append(still)
    if bad:
        return '; '.join(bad)
    # то же, что прочтёт сервер: петля, которую он не примет (стойка, отметки вне ролика, имя файла), — отказ здесь
    got = server.clip_index(folder, kind)
    loops = sum(len(r.get('loops') or ()) for r in idx['hits'].values())
    taken = sum(len(r.get('loops') or ()) for r in (got or {}).get('hits', {}).values())
    if got is None or taken != loops or len(got['hits']) != len(idx['hits']):
        return 'the program would take %d of %d loops, %d of %d hits' % (
            taken, loops, len((got or {}).get('hits') or ()), len(idx['hits']))
    return list(dict.fromkeys(names))


def main(argv):
    if not argv or argv[0].startswith('-'):
        raise SystemExit(__doc__)
    src, check, kind = Path(argv[0]).resolve(), '--check' in argv[1:], server.CLIP_KIND
    dst = Path(argv[argv.index('--to') + 1]).resolve() if '--to' in argv[1:-1] else HERE / 'static' / 'clips'
    bundles, problems = {}, []
    for folder in sorted(p for p in src.iterdir() if p.is_dir() and (p / 'index.json').is_file()):
        if not server.RE_CLIP_DIR.fullmatch(folder.name):
            problems.append('%s: bundle name is not a page address' % folder.name)
            continue
        got = wanted(folder, kind)
        if isinstance(got, str):
            problems.append('%s: %s' % (folder.name, got))
        else:
            bundles[folder.name] = got
    if problems:
        raise SystemExit('refused, nothing written:\n  ' + '\n  '.join(problems))
    add, same, drop = [], 0, []
    for b, names in bundles.items():
        for n in names:
            a, t = src / b / n, dst / b / n
            if t.is_file() and t.read_bytes() == a.read_bytes():
                same += 1
            else:
                add.append((a, t))
        if (dst / b).is_dir():
            drop += [p for p in (dst / b).iterdir() if p.name not in names]
    if dst.is_dir():
        drop += [p for p in dst.iterdir() if p.name not in bundles]
    size = sum((src / b / n).stat().st_size for b, names in bundles.items() for n in names)
    loops = sum(1 for names in bundles.values() for n in names if n.endswith('.mp4'))
    print('set %s: %d bundles (%s), %d loops (%s), %.2f MB' % (src, len(bundles), ', '.join(bundles), loops, kind,
                                                                size / 1e6))
    print('program %s: %d files to write, %d already equal, %d to remove%s' % (
        dst, len(add), same, len(drop), (' (%s)' % ', '.join(p.name for p in drop[:8])) if drop else ''))
    if check:
        return 0
    for a, t in add:
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_bytes(a.read_bytes())
    for p in drop:
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
    print('written')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
