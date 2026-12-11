# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Репетиция дня выхода новой версии игры: весь путь в рабочей копии проекта, с замером каждого шага, без публикации.

    python -X utf8 release/gameday.py --work <пустая папка> [--version 1.0.0.0] [--fetch] [--keep-going]

Шаги (время каждого — в отчёте <папка>/gameday-report.json и в конце вывода):
   copy      копия проекта в --work: без героев, фильтров, резервных копий, сборок, work/ и чужих папок;
   key       ПРОБНЫЙ ключ подписи (<папка>/trial-key.pem) вписывается в копию программы — ключ автора не читается;
   fetch     (только с --fetch) настоящая загрузка источников каталога и файла дерева GGG в копию — так меряется сеть;
   sources   источники нынешней версии кладутся в копию под видом новой версии (--version: «вышла» игра этой версии);
   refresh   catalog/refresh.py: формат источников → каталог в черновик → проверка → сравнение с прежним;
   install   catalog/refresh.py --install: каталог, дерево и атлас страниц, GAME / BUILD в planner/appversion.py;
   draft     catalog/draft_route.py --write: шаблон кампании и справочник под новую версию;
   check     catalog/check_game.py --stamp: план, шаблон, справочник против данных; справочник отмечается версией;
   tests     все проверки программы, каталога и инструментов выпуска в копии;
   build     packaging/build.py копии: программа, самопроверка, установщик — в <папка>/dist;
   manifest  release/publish.py manifest пробным ключом: latest.json + .sig в <папка>/site/update (адрес — example.invalid);
   verify    release/publish.py verify тем же кодом, что программа;
   old       код ПРЕЖНЕЙ программы (папка planner проекта, --old) проверяет этот файл обновления пробным ключом: есть ли
             предложение обновиться и считает ли она игру новой.
С --bosses — ещё удары боссов и урон героя, как в день выхода: в копию — сайт (work/site без снимков страниц: расчёт
ударов, слова и карты раздела), бестиарий (work/bestiary: таблицы игры, биомы карт) и work/damage; после install
таблицы и биомы прежней версии — под видом новой (bossdata), карты раздела «Боссы» (maps), расчёт ударов сайта calc.py (calc), каталог ещё раз (rebuild, reinstall) — с частями «боссы» и
«урон». --perturb 1.1 — урон, урон приспешников и здоровье монстров по уровням × 1,1 («другие числа новой игры»): так
видно, какие проверки привязаны к числам прежней версии (их имена — в отчёте, failed).
Ничего не публикуется и не отправляется; живая папка проекта только читается.
"""
import argparse
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
# что не копируется: данные героев и игрока, фильтры, резервные копии, сборки, рабочие папки сессий
SKIP_DIRS = {'runs', 'filters', 'backup', 'export', 'work', 'authorship', 'dist', '.claude', '__pycache__', '.git'}
SKIP_PATHS = {('packaging', '.venv'), ('packaging', 'build'), ('packaging', 'dist'), ('catalog', 'stage')}
# расчёт ударов боссов сайта и таблицы бестиария: из них каталог собирает части «боссы» и «урон» (--bosses)
# (папки целиком: расчёт и страницы раздела берут из них слова, карты и шаблоны; снимки страниц — не нужны)
BOSS_WORK = ('work/site', 'work/bestiary', 'work/damage')
BOSS_SKIP = ('__pycache__', 'preview')


def say(text=''):
    print(text, flush=True)


def ignore_for(root):
    root = Path(root).resolve()

    def ignore(folder, names):
        rel = Path(folder).resolve().relative_to(root).parts
        return {n for n in names if n in SKIP_DIRS or (rel + (n,))[-2:] in SKIP_PATHS and len(rel) == 1}
    return ignore


def copy_project(src, dst):
    """Копия проекта без того, что принадлежит этому компьютеру и игроку (SKIP_DIRS, SKIP_PATHS)."""
    shutil.copytree(src, dst, ignore=ignore_for(src))


def simulate_version(sources_root, version):
    """Источники нынешней версии — под видом новой: папка <version> с теми же файлами, свой version.txt и строка в
    SOURCE.txt о том, что это репетиция; current.txt называет новую. Возвращает (прежняя версия, папка)."""
    root = Path(sources_root)
    old = (root / 'current.txt').read_text(encoding='utf-8').strip()
    dst = root / version
    if dst.exists():
        raise SystemExit('уже есть %s' % dst)
    shutil.copytree(root / old, dst)
    (dst / 'version.txt').write_text(version, encoding='utf-8')
    with open(dst / 'SOURCE.txt', 'a', encoding='utf-8') as f:
        f.write('\nРЕПЕТИЦИЯ (release/gameday.py, %s): это источники версии %s под видом версии %s.\n'
                % (time.strftime('%Y-%m-%d %H:%M'), old, version))
    (root / 'current.txt').write_text(version + '\n', encoding='utf-8')
    return old, dst


def simulate_tables(project, old, version, factor=1.0):
    """Таблицы бестиария (work/bestiary/gamedata) прежней версии — под видом новой. factor ≠ 1 — урон, урон приспешников,
    здоровье и опыт монстров по уровням (DefaultMonsterStats) умножены на него: «другие числа новой игры». Возвращает
    папку."""
    root = Path(project) / 'work' / 'bestiary' / 'gamedata'
    src, dst = root / old, root / version
    if not src.is_dir():
        raise SystemExit('нет таблиц бестиария %s' % src)
    shutil.copytree(src, dst)
    if factor != 1.0:
        path = dst / 'DefaultMonsterStats.json.gz'
        rows = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
        for r in rows:
            for key in ('Damage', 'MinionDamage', 'MonsterLife', 'Experience'):
                v = r.get(key)
                if isinstance(v, float):
                    r[key] = v * factor
                elif isinstance(v, int) and not isinstance(v, bool):
                    r[key] = int(round(v * factor))
        path.write_bytes(gzip.compress(json.dumps(rows, ensure_ascii=False).encode('utf-8'), mtime=0))
    with open(dst / 'SOURCE.txt', 'a', encoding='utf-8') as f:
        f.write('\nРЕПЕТИЦИЯ (release/gameday.py): таблицы %s под видом %s%s.\n' % (
            old, version, '' if factor == 1.0 else '; урон, урон приспешников, здоровье и опыт монстров × %g' % factor))
    # биомы карт блока боссов (work/bestiary/biomes/<что>-<версия>.json) — тоже под видом новой версии
    biomes = Path(project) / 'work' / 'bestiary' / 'biomes'
    for f in sorted(biomes.glob('*-%s.json' % old)) if biomes.is_dir() else ():
        doc = json.loads(f.read_text(encoding='utf-8'))
        if isinstance(doc, dict) and doc.get('game') == old:
            doc['game'] = version                   # maps.py сверяет версию биомов с версией расчёта ударов
        (biomes / (f.name[:-len('-%s.json' % old)] + '-%s.json' % version)).write_text(
            json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
    return dst


def module_run(proj, mod, py=sys.executable):
    """Один модуль проверок: {module, code, ran, failed [«FAIL проверка (класс)»], aborted — последняя строка, если
    прогон оборвался без итога}."""
    done = subprocess.run([py, '-X', 'utf8', '-m', 'unittest', mod], cwd=str(proj), capture_output=True, text=True,
                          encoding='utf-8', errors='replace', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    out = done.stdout + done.stderr
    ran = re.search(r'^Ran (\d+) tests?', out, re.M)
    failed = re.findall(r'^(FAIL|ERROR): (\S+) \(([\w.]+?)(?:\.\2)?\)', out, re.M)
    last = out.strip().splitlines()[-1][:300] if out.strip() else '(нет вывода)'
    return {'module': mod, 'code': done.returncode, 'ran': int(ran.group(1)) if ran else None,
            'failed': ['%s %s (%s)' % f for f in failed], 'aborted': None if ran else last}


def failed_tests(log_text):
    """Упавшие проверки последнего прогона unittest в журнале: [(проверка, модуль.класс)]."""
    last = log_text[log_text.rfind('\n$ '):]
    return sorted(set(re.findall(r'^(?:FAIL|ERROR): (\S+) \(([\w.]+?)(?:\.\1)?\)', last, re.M)))


def run(cmd, cwd, log, ok_codes=(0,)):
    """Команда шага: вывод — в журнал; код не из ok_codes — RuntimeError с концом вывода."""
    t = time.time()
    with open(log, 'a', encoding='utf-8') as fh:
        fh.write('\n$ %s\n' % ' '.join(str(c) for c in cmd))
        fh.flush()
        done = subprocess.run([str(c) for c in cmd], cwd=str(cwd), stdout=fh, stderr=subprocess.STDOUT,
                              env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    if done.returncode not in ok_codes:
        tail = Path(log).read_text(encoding='utf-8', errors='replace').strip().splitlines()[-15:]
        raise RuntimeError('код %d: %s\n%s' % (done.returncode, ' '.join(str(c) for c in cmd[:4]), '\n'.join(tail)))
    return time.time() - t, done.returncode


OLD_CHECK = r'''
import json, sys, tempfile
sys.path.insert(0, sys.argv[1])
import appversion, update
data, sig = open(sys.argv[2], 'rb').read(), open(sys.argv[3], 'rb').read()
point = update.public_point(open(sys.argv[4]).read().strip())
files = {update.URL: data, update.SIG_URL: sig}
mine = appversion.program(open(sys.argv[5], encoding='utf-8').read().strip())
with tempfile.TemporaryDirectory() as tmp:
    u = update.Updater(mine, tmp, point=point, fetch=lambda url, limit, timeout, sink=None, progress=None: files[url],
                       say=lambda text: None)
    u.check()
    view = u.view('ru')
print(json.dumps({'program': mine, 'offer': view.get('state'), 'version': view.get('version'), 'notes': view.get('notes'),
                  'last': u.last.get('code'), 'game_newer': appversion.newer(sys.argv[6], open(sys.argv[5]).read().strip())},
                 ensure_ascii=False))
'''


def old_program_check(old_planner, site, key_b64_file, old_catalog_current, game_tag, python=sys.executable):
    """Прежняя программа (её код — old_planner) и файл обновления из site: {program, offer, version, last, game_newer}."""
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / 'old_check.py'
        script.write_text(OLD_CHECK, encoding='utf-8')
        out = subprocess.run([python, '-X', 'utf8', str(script), str(old_planner), str(Path(site) / 'latest.json'),
                              str(Path(site) / 'latest.json.sig'), str(key_b64_file), str(old_catalog_current), game_tag],
                             capture_output=True, text=True, encoding='utf-8')
    if out.returncode != 0:
        raise RuntimeError('проверка прежней программой упала:\n%s' % (out.stdout + out.stderr)[-1500:])
    return json.loads(out.stdout.strip().splitlines()[-1])


def stem(version):
    parts = version.split('.')
    return '.'.join(parts[:3])


def main(argv=None):
    ap = argparse.ArgumentParser(description='Репетиция дня выхода новой версии игры (без публикации)')
    ap.add_argument('--work', required=True, help='пустая папка для копии проекта (в черновой папке)')
    ap.add_argument('--project', default=str(PROJECT), help='откуда копировать (по умолчанию — этот проект)')
    ap.add_argument('--old', help='папка planner прежней программы (по умолчанию — planner проекта)')
    ap.add_argument('--version', default='1.0.0.0', help='под видом какой версии данных «вышла» игра')
    ap.add_argument('--fetch', action='store_true', help='качать источники и дерево по-настоящему (меряется сеть)')
    ap.add_argument('--python', help='Python сборки (по умолчанию packaging/.venv проекта)')
    ap.add_argument('--keep-going', action='store_true', help='не останавливаться на упавших тестах')
    ap.add_argument('--bosses', action='store_true', help='с ударами боссов и уроном героя (расчёт сайта, таблицы бестиария)')
    ap.add_argument('--perturb', type=float, default=1.0, help='с --bosses: урон, здоровье и опыт монстров × это число')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    project = Path(args.project).resolve()
    work = Path(args.work).resolve()
    if work.exists() and any(work.iterdir()):
        raise SystemExit('папка %s не пуста' % work)
    work.mkdir(parents=True, exist_ok=True)
    log = work / 'gameday.log'
    venv = Path(args.python) if args.python else project / 'packaging' / '.venv' / 'Scripts' / 'python.exe'
    if not venv.is_file():
        raise SystemExit('нет Python сборки (PyInstaller, pywebview): %s — укажите --python' % venv)
    py = sys.executable
    times, notes = {}, {}
    rep = {'version': args.version, 'times': times, 'notes': notes, 'started': time.strftime('%Y-%m-%d %H:%M:%S')}

    def step(name, fn):
        say('== %s' % name)
        t = time.time()
        try:
            res = fn()
        finally:
            times[name] = round(time.time() - t, 1)
            (work / 'gameday-report.json').write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding='utf-8')
        say('   %.1f с' % times[name])
        return res
    proj = work / 'project'
    step('copy', lambda: copy_project(project, proj))
    if args.bosses:
        def copy_boss_work():
            for rel in BOSS_WORK:
                if not (project / rel).is_dir():
                    raise SystemExit('нет %s — без него удары боссов и урон героя не собрать' % (project / rel))
                shutil.copytree(project / rel, proj / rel, ignore=shutil.ignore_patterns(*BOSS_SKIP))
        step('bosswork', copy_boss_work)
    old_current = (proj / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
    key = work / 'trial-key.pem'

    def make_key():
        run([py, '-X', 'utf8', proj / 'release' / 'publish.py', '--key', key, '--planner', proj / 'planner', 'keygen',
             '--replace'], proj, log)
        der = subprocess.run(['openssl', 'pkey', '-in', str(key), '-pubout', '-outform', 'DER'], capture_output=True)
        if der.returncode != 0:
            sys.path.insert(0, str(proj / 'release'))
            import publish   # noqa: E402 — openssl из Git для Windows
            body = publish.public_der(key)
        else:
            body = der.stdout
        import base64
        (work / 'trial-key.pub.b64').write_text(base64.b64encode(body).decode('ascii'), encoding='utf-8')
    step('key', make_key)
    if args.fetch:
        step('fetch', lambda: run([py, '-I', '-X', 'utf8', proj / 'catalog' / 'refresh.py', '--fetch', '--allow-same',
                                   '--tree-fetch', '--stage', work / 'fetch-stage'], proj, log))
        notes['fetch'] = json.loads((work / 'fetch-stage' / 'report.json').read_text(encoding='utf-8')).get('timing')
    old_version, _ = step('sources', lambda: simulate_version(proj / 'catalog' / 'sources', args.version))
    tree = proj / 'treedata' / 'ggg' / 'data.json'
    if args.fetch and (work / 'fetch-stage' / 'static' / 'ggg-data.json').is_file():
        tree = work / 'fetch-stage' / 'static' / 'ggg-data.json'
    # --allow-same: в репетиции таблицы новой версии — те же, что у прежней (настоящий день так не пропустит: refresh.py
    # отказывает, пока выгрузка не пересобрала таблицы)
    step('refresh', lambda: run([py, '-I', '-X', 'utf8', proj / 'catalog' / 'refresh.py', '--expect', stem(args.version),
                                 '--tree', tree, '--allow-same'], proj, log))
    notes['refresh'] = json.loads((proj / 'work' / 'gameday' / 'stage' / 'report.json').read_text(encoding='utf-8')).get(
        'timing')
    step('install', lambda: run([py, '-I', '-X', 'utf8', proj / 'catalog' / 'refresh.py', '--install'], proj, log))
    if args.bosses:
        # как в день выхода: таблицы бестиария новой версии → расчёт ударов сайта → каталог ещё раз (части «боссы», «урон»)
        step('bossdata', lambda: simulate_tables(proj, old_current, args.version, args.perturb))
        step('calc', lambda: run([py, '-X', 'utf8', proj / 'work' / 'site' / 'tools' / 'bosses' / 'calc.py', proj,
                                  '--version', args.version], proj, log))
        # карты раздела «Боссы» новой версии (из биомов карт): без maps-<версия>.json часть «боссы» каталога не собирается
        step('maps', lambda: run([py, '-X', 'utf8', proj / 'work' / 'site' / 'tools' / 'bosses' / 'maps.py', proj], proj,
                                 log))
        step('rebuild', lambda: run([py, '-I', '-X', 'utf8', proj / 'catalog' / 'refresh.py', '--tree', tree], proj, log))
        step('reinstall', lambda: run([py, '-I', '-X', 'utf8', proj / 'catalog' / 'refresh.py', '--install', '--force'],
                                      proj, log))
        made = json.loads((proj / 'work' / 'gameday' / 'stage' / 'report.json').read_text(encoding='utf-8'))
        notes['parts'] = {'bosses': (made.get('bossPart') or {}).get('line'),
                          'damage': (made.get('damagePart') or {}).get('line'),
                          'xp': (made.get('xpPart') or {}).get('line')}
    step('draft', lambda: run([py, '-I', '-X', 'utf8', proj / 'catalog' / 'draft_route.py', '--old-catalog',
                               proj / 'catalog' / 'data' / old_current, '--write'], proj, log))
    step('check', lambda: run([py, '-I', '-X', 'utf8', proj / 'catalog' / 'check_game.py', '--old-catalog',
                               proj / 'catalog' / 'data' / old_current, '--old-static',
                               proj / 'work' / 'gameday' / 'stage' / 'old-static', '--stamp'], proj, log,
                               ok_codes=(0, 1)))

    def tests():
        # все проверки копии: программы, каталога и инструментов выпуска
        mods = [p.parent.name + '.' + p.stem for folder in ('planner', 'catalog', 'release')
                for p in sorted((proj / folder).glob('test_*.py'))]
        try:
            run([py, '-X', 'utf8', '-m', 'unittest'] + mods, proj, log)
            notes['tests'] = 'все прошли'
        except RuntimeError as e:
            text = Path(log).read_text(encoding='utf-8', errors='replace')
            notes['failed'] = ['%s (%s)' % pair for pair in failed_tests(text)]
            notes['tests'] = str(e)[-1500:]
            if not re.search(r'^Ran \d+ tests?', text[text.rfind('\n$ '):], re.M):
                # общий прогон оборвался без итога (выход из программы в подготовке класса — его unittest не ловит):
                # по одному модулю — какие проверки упали и какой модуль обрывает прогон
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(3) as ex:
                    per = list(ex.map(lambda m: module_run(proj, m, py), mods))
                notes['failed'] = [f for r in per for f in r['failed']] + [
                    'ОБОРВАН %s: %s' % (r['module'], r['aborted']) for r in per if r['aborted']]
            if not args.keep_going:
                raise
    step('tests', tests)
    step('build', lambda: run([venv, proj / 'packaging' / 'build.py', '--root', proj], proj, log))
    setups = sorted((proj / 'dist').glob('PoE2Runbook-Setup-*.exe'))
    if not setups:
        raise SystemExit('установщика нет в %s' % (proj / 'dist'))
    setup = setups[-1]
    notes['installer'] = {'file': setup.name, 'bytes': setup.stat().st_size}
    step('manifest', lambda: run([py, '-X', 'utf8', proj / 'release' / 'publish.py', '--key', key, '--planner',
                                  proj / 'planner', '--site', proj / 'site' / 'update', 'manifest', setup, '--url',
                                  'https://example.invalid/' + setup.name, '--notes-ru', 'Репетиция дня выхода',
                                  '--notes-en', 'Release day rehearsal'], proj, log))
    step('verify', lambda: run([py, '-X', 'utf8', proj / 'release' / 'publish.py', '--planner', proj / 'planner',
                                '--site', proj / 'site' / 'update', '--dist', proj / 'dist', 'verify'], proj, log))
    old = Path(args.old) if args.old else project / 'planner'
    notes['old'] = step('old', lambda: old_program_check(old, proj / 'site' / 'update', work / 'trial-key.pub.b64',
                                                         project / 'catalog' / 'data' / 'current.txt',
                                                         stem(args.version) + 'a'))
    rep['finished'] = time.strftime('%Y-%m-%d %H:%M:%S')
    rep['total'] = round(sum(times.values()), 1)
    (work / 'gameday-report.json').write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding='utf-8')
    say('\nВремя шагов, с: ' + ', '.join('%s %.0f' % kv for kv in times.items()) + ' — всего %.0f' % rep['total'])
    say('Прежняя программа: %s' % json.dumps(notes['old'], ensure_ascii=False))
    if notes.get('parts'):
        say('Части каталога: %s' % json.dumps(notes['parts'], ensure_ascii=False))
    if notes.get('failed'):
        say('Упали проверки (%d): %s' % (len(notes['failed']), '; '.join(notes['failed'])))
    say('Отчёт: %s; журнал: %s' % (work / 'gameday-report.json', log))
    return 0


if __name__ == '__main__':
    sys.exit(main())
