# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Порядок шагов актов по первому прохождению: шаги названных актов шаблона кампании (или своего плана) — в том
порядке, в каком герой впервые входил в их зоны (файл забега программы).

    python -I -X utf8 catalog/order_from_run.py --run <runs/<id>.json> --acts 5,6 [--plan <папка плана>]
        [--template knowledge/campaign.json] [--catalog catalog/data] [--knowledge knowledge] [--out ПАПКА | --write]

Шаги нового акта ставит черновик (catalog/draft_route.py: обход связей зон — догадка); как идут на деле, говорит первое
прохождение. Файл забега пишет сама программа (runs/<id>.json: события «зона» — код и время), лог игры не разбирается.
В блоке акта (раздел маршрута, core.step_acts) шаг с зоной, куда герой входил, встаёт по времени первого входа в неё
после начала акта (возврат в зону прежнего акта — по входу в этом акте, а не тому, что был раньше); шаг события и шаг в
зоне, куда герой не входил, остаются за шагом перед ними. Блуждания первого прохождения видны в отчёте, а не
становятся молча «правильным порядком»: время первого входа у каждого шага, шаги и зоны акта без входа, повторные
входы (откуда: из города или из другой зоны). Точки перехода новым соседям — по правилу draft_route (зона с точкой, не
город); у переставленного шага прежние точки остаются, и те, что называют зону не следующего шага, — в отчёте.

Без --plan — шаблон кампании: проверка routeplan.check (то, что программа делает с присланным маршрутом), запись
routeplan.render — что не менялось, знак в знак; черновик — в --out (по умолчанию work/gameday/order/), с --write — в
сам файл шаблона. С --plan — свой план тем же путём программы, что у catalog/insert_acts.py (save_build, «Проверка
билда» до и после, --write — с резервной копией, при новых замечаниях — только с --accept-findings).

Коды выхода: 0 — записано или менять нечего; 1 — проверка не прошла или новые замечания (черновик записан); 2 — неверный
вызов. Названия фильтров плана не печатаются."""
import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'planner'))
import buildplan  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import insert_acts  # noqa: E402
import landmarks  # noqa: E402
import planfiles  # noqa: E402
import planlib  # noqa: E402
import routeplan  # noqa: E402


def zone_visits(events):
    """Входы в зоны по времени: [(ts, код)]; одна и та же зона подряд — один вход."""
    out = []
    zones = [e for e in events or [] if isinstance(e, dict) and e.get('type') == 'zone' and e.get('code')]
    for e in sorted(zones, key=lambda e: e.get('ts') or 0):
        if out and out[-1][1] == e['code']:
            continue
        out.append((float(e.get('ts') or 0), e['code']))
    return out


def step_zones(s):
    return ([s['zone']] + [z for z in s.get('also') or [] if isinstance(z, str)]) if s.get('zone') else []


def order_block(steps, visits, start):
    """Новый порядок шагов блока акта: (шаги, {id шага: время первого входа в его зону после start или None}, {id шага:
    вид}). По первому входу встаёт только первый в блоке шаг своей зоны (вид zone); шаг в городе (town), повторный заход
    в зону, уже названную шагом блока раньше (again), шаг события (event) и шаг в зоне без входа — за шагом перед ним:
    город и возврат автор ставит сам, их время входа ничего не говорит о порядке."""
    first = {}
    for ts, code in visits:
        if ts >= start and code not in first:
            first[code] = ts
    when, kind, named = {}, {}, set()
    for s in steps:
        zones = step_zones(s)
        own = [z for z in zones if not core.is_town(z)]
        kind[s['id']] = 'event' if not zones else 'town' if not own else 'again' if any(z in named for z in own) else 'zone'
        when[s['id']] = min((first[z] for z in own if z in first), default=None) if kind[s['id']] == 'zone' else None
        named.update(zones)
    head, groups = [], []
    for s in steps:
        if when[s['id']] is None:
            (groups[-1][1] if groups else head).append(s)
        else:
            groups.append((when[s['id']], [s]))
    groups.sort(key=lambda g: g[0])
    return head + [s for _, g in groups for s in g], when, kind


def repeats(visits, act):
    """Повторные входы в зоны акта (не город): {код: [(время, откуда — код прежней зоны)]} — у зон, куда входили больше
    раза."""
    out = {}
    for n, (ts, code) in enumerate(visits):
        if core.act_rank(code) == act and not core.is_town(code):
            out.setdefault(code, []).append((ts, visits[n - 1][1] if n else None))
    return {c: v for c, v in out.items() if len(v) > 1}


def reorder(route, visits, acts, areas):
    """Маршрут с переставленными шагами актов: {steps, report}."""
    steps = [dict(s) for s in route.get('steps') or []]
    rep = []
    for act in sorted(acts):
        ranks = insert_acts.section_ranks(steps)
        idx = [i for i, r in enumerate(ranks) if r == act]
        entries = [ts for ts, code in visits if core.act_rank(code) == act]
        info = {'act': act, 'steps': [], 'unvisited': [], 'zonesUnvisited': [], 'repeats': repeats(visits, act),
                'touched': [], 'check': [], 'moved': False, 'start': min(entries) if entries else None}
        rep.append(info)
        if not idx or idx != list(range(idx[0], idx[-1] + 1)) or not entries:
            info['missing'] = 'шагов акта в маршруте нет' if not idx else 'шаги акта идут не подряд' \
                if idx != list(range(idx[0], idx[-1] + 1)) else 'герой в акт не входил'
            continue
        lo, hi = idx[0], idx[-1] + 1
        before = [s['id'] for s in steps]
        new, when, kind = order_block(steps[lo:hi], visits, info['start'])
        steps[lo:hi] = new
        info['moved'] = [s['id'] for s in new] != before[lo:hi]
        info['steps'] = [(s['id'], s.get('zone'), s.get('name'), when[s['id']], kind[s['id']]) for s in new]
        info['unvisited'] = [s['id'] for s in new if kind[s['id']] == 'zone' and when[s['id']] is None]
        seen = {code for _, code in visits}
        info['zonesUnvisited'] = sorted(c for c, a in areas.items() if core.act_rank(c) == act and c not in seen
                                        and not core.is_town(c) and (a.get('links') or a.get('waypoint')))
        if not info['moved']:
            continue
        pairs = set(zip(before, before[1:]))
        for i in range(max(lo - 1, 0), min(hi, len(steps) - 1)):
            a, b = steps[i], steps[i + 1]
            if (a['id'], b['id']) not in pairs and insert_acts.touch_next(a, b, areas):
                info['touched'].append((a['id'], b['zone']))
        # точки шага, у которого теперь другой следующий шаг, если они называют не его зону — проверить руками
        for i in range(max(lo - 1, 0), min(hi, len(steps) - 1)):
            s, b = steps[i], steps[i + 1]
            if (s['id'], b['id']) in pairs:
                continue
            for t in s.get('touch') or []:
                z = t.get('zone') if isinstance(t, dict) else t
                if z and z != b.get('zone'):
                    info['check'].append((s['id'], z))
    return {'steps': steps, 'report': rep}


def clock(ts):
    return time.strftime('%H:%M', time.localtime(ts)) if ts else '—'


def section(act):
    return 'Интерлюдии' if act == core.RANK_INTERLUDE else 'Акт %d' % act


def report_lines(rep, names):
    lines = []
    for a in rep:
        if a.get('missing'):
            lines.append('%s: %s — не трогается' % (section(a['act']), a['missing']))
            continue
        lines.append('%s: первый вход %s; порядок %s' % (section(a['act']), clock(a['start']),
                                                            'меняется' if a['moved'] else 'как был'))
        why = {'town': ' — город, за шагом перед ним', 'again': ' — повторный заход, за шагом перед ним',
               'event': ' — за шагом перед ним', 'zone': ' — не входил'}
        for n, (sid, zone, name, ts, kind) in enumerate(a['steps'], 1):
            lines.append('  %2d. %s — %s%s' % (n, sid, zone or 'событие', ' «%s»' % name if name else '') +
                         (' — %s' % clock(ts) if ts else why[kind]))
        if a['unvisited']:
            lines.append('  Шаги в зонах без входа (остались за шагом перед ними): %s' % ', '.join(a['unvisited']))
        if a['zonesUnvisited']:
            lines.append('  Зоны акта, куда герой не входил: %s' % ', '.join(
                '%s «%s»' % (c, names.get(c) or c) for c in a['zonesUnvisited']))
        for code, rows in sorted(a['repeats'].items()):
            lines.append('  Повторные входы: %s «%s» — %d: %s' % (code, names.get(code) or code, len(rows), ', '.join(
                '%s (%s)' % (clock(ts), 'первый' if k == 0 else 'из города' if prev and core.is_town(prev) else
                             'из %s' % prev) for k, (ts, prev) in enumerate(rows))))
        if a['touched']:
            lines.append('  Точки перехода добавлены: %s' % ', '.join('шаг %s → %s' % x for x in a['touched']))
        if a['check']:
            lines.append('  Точки, что называют зону не следующего шага (проверить руками): %s' % ', '.join(
                'шаг %s → %s' % x for x in a['check']))
    return lines


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--run', required=True, help='файл забега программы (runs/<id>.json)')
    ap.add_argument('--acts', required=True, help='номера актов через запятую (5,6); 100 — интерлюдии')
    ap.add_argument('--plan', help='папка своего плана (без неё — шаблон кампании)')
    ap.add_argument('--template', default=str(ROOT / 'knowledge' / planlib.TEMPLATE), help='шаблон кампании')
    ap.add_argument('--catalog', default=str(ROOT / 'catalog' / 'data'))
    ap.add_argument('--knowledge', default=str(ROOT / 'knowledge'))
    ap.add_argument('--out', help='куда записать черновик и report.txt (по умолчанию work/gameday/order)')
    ap.add_argument('--write', action='store_true', help='записать в сам шаблон или план (программа закрыта)')
    ap.add_argument('--accept-findings', action='store_true', help='с --plan --write: и при новых замечаниях')
    args = ap.parse_args(argv)
    try:
        acts = {int(x) for x in args.acts.split(',')}
        run = json.loads(Path(args.run).read_text(encoding='utf-8'))
        if args.plan:
            plan_dir = Path(args.plan).resolve()
            manifest = json.loads((plan_dir / planlib.MANIFEST).read_text(encoding='utf-8-sig'))
            path = planfiles.part_paths(plan_dir / planlib.MANIFEST, manifest)['route']
        else:
            plan_dir, path = None, Path(args.template)
        text, bom = buildplan.read_text(path)
        route = json.loads(text)
    except (OSError, ValueError, KeyError) as e:
        print('не читается: %s' % e)
        return 2
    cat = gamedata.load(args.catalog)
    if not cat or not cat.get('areas'):
        print('нет каталога данных игры: %s' % args.catalog)
        return 2
    names = ((cat.get('lang') or {}).get('ru') or {}).get('areas') or {}
    hidden = sorted({s.get('filterName') for s in route.get('steps') or [] if isinstance(s, dict) and s.get('filterName')},
                    key=len, reverse=True)
    lines = []

    def say(line=''):
        line = insert_acts.hide(str(line), hidden)
        lines.append(line)
        print(line, flush=True)

    visits = zone_visits(run.get('events'))
    res = reorder(route, visits, acts, cat['areas'])
    say('Забег %s: входов в зоны %d; %s %s, шагов %d; данные игры %s' % (
        run.get('id'), len(visits), 'план' if plan_dir else 'шаблон', plan_dir.name if plan_dir else path.name,
        len(route.get('steps') or []), cat.get('version')))
    for line in report_lines(res['report'], names):
        say(line)
    if not any(a['moved'] for a in res['report']):
        say('Менять нечего.')
        return 0
    out = Path(args.out) if args.out else ROOT / 'work' / 'gameday' / 'order'
    if plan_dir is None:
        problems, was = [], []
        marks = landmarks.load(Path(args.knowledge) / 'landmarks.json')[0]
        stats = set(((cat.get('stats') or {}).get('stats')) or {})
        routeplan.check(route, route, set(), was, stats=stats, marks=marks, filters={})
        checked = routeplan.check({'steps': res['steps'], 'goals': route.get('goals') or []}, route, set(), problems,
                                  stats=stats, marks=marks, filters={})
        fresh = [p for p in problems if p not in was]
        if fresh:
            say('Проверка маршрута НЕ прошла — ничего не записано:')
            for p in fresh:
                say('  %s' % p)
            return 1
        new = routeplan.render(text, checked)
        if args.write:
            buildplan.write_text(path, new, bom)
            say('Записано: %s' % path)
        else:
            out.mkdir(parents=True, exist_ok=True)
            (out / path.name).write_bytes(((b'\xef\xbb\xbf' if bom else b'') + new.encode('utf-8')))
            say('Записано (черновик): %s — в шаблон: --write' % (out / path.name))
            (out / 'report.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        return 0
    tmp = Path(tempfile.mkdtemp(prefix='order-run-'))
    try:
        app, route_copy = insert_acts.program(plan_dir, tmp, args.catalog, args.knowledge)
        if app.plan_error:
            say('Программа не читает план и до правки: %s' % app.plan_error)
            return 2
        was = insert_acts.findings(app)
        ok, problems = app.save_build({'route': {'steps': res['steps'], 'goals': route.get('goals') or []}})
        if not ok:
            say('Программа маршрут НЕ приняла — ничего не записано:')
            for p in problems:
                say('  %s' % p)
            return 1
        app.load_plan()
        now = insert_acts.findings(app)
        fresh = [f for f in now if f not in was]
        say('Программа приняла маршрут; ошибка плана: %s; «Проверка билда»: замечаний было %d, стало %d, новых %d' % (
            app.plan_error or 'нет', len(was), len(now), len(fresh)))
        for kind, msg, where in fresh:
            say('  НОВОЕ — %s%s' % (msg, ' (%s)' % where if where else ''))
        if app.plan_error:
            say('Ничего не записано.')
            return 1
        if fresh and args.write and not args.accept_findings:
            say('В план не записано: новые замечания «Проверки билда»; записать как есть — --write --accept-findings')
            return 1
        new_text, new_bom = buildplan.read_text(route_copy)
        if args.write:
            backup = plan_dir.parent.parent / 'backup' / 'plans' / plan_dir.name
            buildplan.write_text(path, new_text, new_bom, backup, 'route')
            say('Записано: %s (прежний файл — в %s)' % (path, backup))
        else:
            out.mkdir(parents=True, exist_ok=True)
            (out / 'route.json').write_bytes(route_copy.read_bytes())
            say('Записано (черновик): %s — в план: --write при закрытой программе' % (out / 'route.json'))
            (out / 'report.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        return 1 if fresh else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
