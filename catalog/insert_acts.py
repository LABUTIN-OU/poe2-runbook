# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Новые акты шаблона кампании — в свой план игрока: шаги разделов сюжета, которых в плане нет, с их целями.

    python -I -X utf8 catalog/insert_acts.py --plan <папка плана> [--template knowledge/campaign.json]
        [--catalog catalog/data] [--knowledge knowledge] [--acts 5,6] [--interludes] [--skip id,id]
        [--drop-gone] [--out ПАПКА | --write]

В день новой версии игры (1.0: акты 5–6) шаги новых актов получает шаблон кампании (catalog/draft_route.py --write), а
свой план игрока — нет: шаблон берёт только «Новый план», свой план правит только игрок. Этот инструмент ведущей
переносит в план блоки шаблона — разделы сюжета (core.step_acts), которых в плане нет и которые идут после последнего
раздела сюжета плана: акты с номерами больше (--acts — только эти номера), интерлюдии — только с --interludes. Блок
встаёт перед первым шагом плана, чей раздел дальше по сюжету (для 1.0 — за последним шагом акта 4, перед первым шагом
карт), шаги — в порядке шаблона; с ними — цели шаблона на этих шагах (боссы — ссылки на записи справочника; их пишет
draft_route --write). Шаг перед блоком и последний шаг блока называют точку перехода следующей зоны, если она там есть
(правило draft_route). Id автора не меняются: совпал id нового шага — ему «-2»; цель с занятым id: со ссылкой ref —
тоже «-2», ссылка на справочник по своему id — не переносится (сказано в отчёте).

План, сделанный под прежнюю версию игры, держит цели-ссылки на записи справочника, которых в игре больше нет (боссы и
награды убранных зон — в 1.0 это интерлюдии). Программа маршрут с такими целями не принимает вовсе — ни из редактора, ни
отсюда. Ключ --drop-gone убирает из маршрута ровно их: цель без своего названия и без ссылки ref, чьего id в справочнике
нет; отчёт называет каждую и её шаг. Шаги на убранных зонах он не трогает.

Проверяет и пишет сама программа — тем путём, каким сохраняет маршрут редактор (server.App.save_build: routeplan.check,
routeplan.render — что не менялось, остаётся знак в знак) на копии плана во временной библиотеке; затем план с новым
маршрутом читается программой (load_plan) и «Проверка билда» (buildcheck) сравнивается до и после. Пишется только файл
маршрута (route.json; plan.json и build.json не трогаются): в --out (по умолчанию work/gameday/plan-<id>/, рядом
report.txt) или, с --write, в саму папку плана — прежний файл уходит в резервные копии программы
(<папка данных>/backup/plans/<id>/, как при сохранении в редакторе). Программа в это время закрыта.

Коды выхода: 0 — записано или вставлять нечего; 1 — программа не приняла маршрут (ничего не записано) или у «Проверки
билда» новые замечания (черновик в --out записан, замечания — в отчёте; в сам план — только --write --accept-findings);
2 — неверный вызов или файлы не читаются. Названия фильтров плана не печатаются."""
import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'planner'))
import buildplan  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import planfiles  # noqa: E402
import planlib  # noqa: E402


def section_ranks(steps):
    """Место раздела сюжета у каждого шага — как core.step_acts: раздел открывает только шаг вперёд по сюжету (возврат,
    шаг события, зона без места в сюжете — в разделе шага перед ним). None — до первого раздела."""
    out, at, opened = [], None, set()
    for s in steps or []:
        zone = s.get('zone') if isinstance(s, dict) else None
        rank, title = core.act_rank(zone), core.act_of(zone)
        if rank is None and isinstance(s, dict) and core.is_int(s.get('level')):
            rank, title = core.RANK_MAPS, core.act_of('G_Endgame_Town')
        if rank is not None and str(title) not in opened and (at is None or rank >= at):
            at = rank
            opened.add(str(title))
        out.append(at)
    return out


def blocks(template_steps, plan_steps, acts=None, interludes=False, skip=()):
    """Блоки шаблона для плана: [(раздел, место, [шаги])] в порядке шаблона и разделы, которых в плане тоже нет, но
    они не берутся (раньше последнего раздела сюжета плана, не названы в acts, интерлюдии без interludes). skip — id
    шагов шаблона, которые не переносятся (шаг события в конце раздела, которого автор плана у себя не держит)."""
    titles = [str(t) for t in core.step_acts(template_steps)]
    ranks = section_ranks(template_steps)
    have = {str(t) for t in core.step_acts(plan_steps)}
    story = [r for r in section_ranks(plan_steps) if r is not None and r < core.RANK_INTERLUDE]
    last = max(story) if story else 0
    out, skipped = [], []
    for s, title, rank in zip(template_steps, titles, ranks):
        if rank is None or rank >= core.RANK_MAPS or title in have or s.get('id') in skip:
            continue
        if rank == core.RANK_INTERLUDE:
            take = interludes
        else:
            take = rank in acts if acts else rank > last
        if not take:
            if title not in skipped:
                skipped.append(title)
            continue
        if out and out[-1][0] == title:
            out[-1][2].append(s)
        else:
            out.append((title, rank, [s]))
    return out, skipped


def touch_next(prev, nxt, areas):
    """Шаг prev называет точку перехода зоны шага nxt, если она там есть (не город, другая зона) и зоны соседние по
    связям данных игры: точку берут, зайдя в соседнюю зону. Между актами (последняя зона акта 4 → первая акта 5) связи
    нет — точки нет, как в прежних актах шаблона. True — точка добавлена (prev меняется на месте)."""
    a, b = prev.get('zone'), nxt.get('zone')
    near = b in ((areas.get(a) or {}).get('links') or ()) or a in ((areas.get(b) or {}).get('links') or ())
    if not a or not b or a == b or not near:
        return False
    area = areas.get(b) or {}
    have = [t.get('zone') if isinstance(t, dict) else t for t in prev.get('touch') or []]
    if not area.get('waypoint') or area.get('town') or b in have:
        return False
    prev['touch'] = list(prev.get('touch') or []) + [{'zone': b}]
    return True


def merge(route, template, areas, build_goals=(), acts=None, interludes=False, skip=()):
    """Маршрут плана с блоками шаблона: {steps, goals, report}. route, template — маршруты ({steps, goals}), areas —
    зоны данных игры, build_goals — id целей билда (цели шага такой id не дают), skip — id шагов шаблона, которые не
    переносятся."""
    steps = [dict(s) for s in route.get('steps') or []]
    goals = [dict(g) for g in route.get('goals') or []]
    skip = set(skip or ())
    found, skipped = blocks(template.get('steps') or [], steps, acts, interludes, skip)
    rep = {'blocks': [], 'skipped': skipped, 'renamed': [], 'goals': 0, 'goalsSkipped': [], 'touched': [],
           'left': [s['id'] for s in template.get('steps') or [] if isinstance(s, dict) and s.get('id') in skip]}
    if not found:
        return {'steps': steps, 'goals': goals, 'report': rep}
    step_ids = {s.get('id') for s in steps}
    goal_ids = {g.get('id') for g in goals} | set(build_goals)
    added = set()
    by_step = {}
    for g in template.get('goals') or []:
        if isinstance(g, dict):
            by_step.setdefault(g.get('need'), []).append(g)
    for title, rank, chunk in found:
        ranks = section_ranks(steps)
        at = next((i for i, r in enumerate(ranks) if r is not None and r > rank), len(steps))
        new, rename = [], {}
        for s in chunk:
            sid, k = s['id'], 2
            nid = sid
            while nid in step_ids:
                nid, k = '%s-%d' % (sid, k), k + 1
            step_ids.add(nid)
            if nid != sid:
                rep['renamed'].append((sid, nid))
            rename[sid] = nid
            new.append(dict(s, id=nid))
        before = steps[at - 1]['id'] if at else None
        steps[at:at] = new
        added.update(s['id'] for s in new)
        # точка перехода — только на стыке шага плана и шага шаблона: между шагами шаблона она такая, как в шаблоне
        for i in (at - 1, at + len(new) - 1):
            if 0 <= i < len(steps) - 1 and (steps[i]['id'] in added) != (steps[i + 1]['id'] in added) \
                    and touch_next(steps[i], steps[i + 1], areas):
                rep['touched'].append((steps[i]['id'], steps[i + 1]['zone']))
        # цели блока — за последней целью плана на шагах до блока (порядок целей в файле — порядок шагов)
        pos = {s['id']: i for i, s in enumerate(steps)}
        add = []
        for s in chunk:
            for g in by_step.get(s['id'], ()):
                g = dict(g, need=rename[s['id']])
                gid, k = g.get('id'), 2
                if gid in goal_ids:
                    if not g.get('ref'):
                        rep['goalsSkipped'].append(gid)
                        continue
                    while gid in goal_ids:
                        gid, k = '%s-%d' % (g['id'], k), k + 1
                    rep['renamed'].append((g['id'], gid))
                    g['id'] = gid
                goal_ids.add(gid)
                add.append(g)
        where = max((n + 1 for n, g in enumerate(goals) if pos.get(g.get('need'), len(steps)) < at), default=0)
        goals[where:where] = add
        rep['goals'] += len(add)
        rep['blocks'].append({'section': title, 'steps': [s['id'] for s in new], 'after': before,
                              'before': steps[at + len(new)]['id'] if at + len(new) < len(steps) else None})
    return {'steps': steps, 'goals': goals, 'report': rep}


def program(plan_dir, tmp, catalog, knowledge):
    """Программа на копии плана во временной библиотеке: (app, путь копии файла маршрута)."""
    import server
    lib = Path(tmp) / 'plans'
    shutil.copytree(plan_dir, lib / Path(plan_dir).name)
    for name in ('runs', 'archive', 'filters', 'backup'):
        (Path(tmp) / name).mkdir()
    manifest = lib / Path(plan_dir).name / planlib.MANIFEST
    app = server.App(None, manifest, Path(tmp) / 'runs', filters_dir=Path(tmp) / 'filters',
                     archive_dir=Path(tmp) / 'archive', catalog_dir=catalog, knowledge_dir=knowledge,
                     backup_dir=Path(tmp) / 'backup', plans_dir=lib)
    app.load_plan()
    raw = json.loads(manifest.read_text(encoding='utf-8-sig'))
    return app, planfiles.part_paths(manifest, raw)['route']


def findings(app):
    """«Проверка билда» плана, какой его прочла программа: [(вид, текст, где)]."""
    view = app.build_view('ru')
    return [(f.get('kind'), str(f.get('text') or ''), str(f.get('where') or '')) for f in view.get('findings') or []]


def hide(text, names):
    for n in names:
        if n:
            text = text.replace(n, '‹фильтр›')
    return text


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--plan', required=True, help='папка плана (plan.json, route.json, build.json)')
    ap.add_argument('--template', default=str(ROOT / 'knowledge' / 'campaign.json'), help='шаблон кампании')
    ap.add_argument('--catalog', default=str(ROOT / 'catalog' / 'data'), help='каталог данных игры (catalog/data)')
    ap.add_argument('--knowledge', default=str(ROOT / 'knowledge'), help='справочник программы (knowledge)')
    ap.add_argument('--acts', help='номера актов через запятую (по умолчанию — все после последнего акта плана)')
    ap.add_argument('--interludes', action='store_true', help='и интерлюдии, которых в плане нет')
    ap.add_argument('--skip', help='id шагов шаблона через запятую, которые не переносить (шаг события в конце раздела)')
    ap.add_argument('--drop-gone', action='store_true',
                    help='убрать цели-ссылки на записи справочника, которых в игре больше нет (названы в отчёте)')
    ap.add_argument('--out', help='куда записать route.json и report.txt (по умолчанию work/gameday/plan-<id>)')
    ap.add_argument('--write', action='store_true', help='записать в саму папку плана (программа закрыта)')
    ap.add_argument('--accept-findings', action='store_true',
                    help='с --write: записать и при новых замечаниях «Проверки билда» (после того, как их прочли)')
    args = ap.parse_args(argv)
    plan_dir = Path(args.plan).resolve()
    try:
        acts = {int(x) for x in args.acts.split(',')} if args.acts else None
        template = json.loads(Path(args.template).read_text(encoding='utf-8-sig'))
        manifest = json.loads((plan_dir / planlib.MANIFEST).read_text(encoding='utf-8-sig'))
        parts = planfiles.read_parts(plan_dir / planlib.MANIFEST, manifest)
    except (OSError, ValueError) as e:
        print('не читается: %s' % e)
        return 2
    cat = gamedata.load(args.catalog)
    if not cat or not cat.get('areas'):
        print('нет каталога данных игры: %s' % args.catalog)
        return 2
    route, build = parts.get('route') or {}, parts.get('build') or {}
    gone = []
    if args.drop_gone:
        try:
            marks = {r.get('id') for r in json.loads((Path(args.knowledge) / 'landmarks.json').read_text(
                encoding='utf-8-sig')).get('landmarks') or [] if isinstance(r, dict)}
        except (OSError, ValueError) as e:
            print('не читается справочник: %s' % e)
            return 2
        kept = []
        for g in route.get('goals') or []:
            # так же судит сохранение маршрута (routeplan.check_goals): цель без названия и без ref — ссылка на запись
            # справочника по своему id
            if isinstance(g, dict) and not g.get('ref') and 'title' not in g and g.get('id') not in marks:
                gone.append(g)
            else:
                kept.append(g)
        route = dict(route, goals=kept)
    names = sorted({s.get('filterName') for s in route.get('steps') or [] if isinstance(s, dict) and s.get('filterName')},
                   key=len, reverse=True)
    lines = []

    def say(text=''):
        text = hide(str(text), names)
        lines.append(text)
        print(text, flush=True)

    res = merge(route, template, cat['areas'], {g.get('id') for g in build.get('goals') or [] if isinstance(g, dict)},
                acts, args.interludes, {x for x in (args.skip or '').split(',') if x})
    rep = res['report']
    say('План %s: шагов %d, целей маршрута %d; шаблон %s: шагов %d; данные игры %s' % (
        plan_dir.name, len(route.get('steps') or []), len(route.get('goals') or []), template.get('id'),
        len(template.get('steps') or []), cat.get('version')))
    if gone:
        say('Убраны цели-ссылки на записи справочника, которых в игре больше нет (--drop-gone): %d — %s' % (
            len(gone), ', '.join('%s (шаг %s)' % (g.get('id'), g.get('need')) for g in gone)))
    if rep['skipped']:
        say('Разделы шаблона, которых в плане нет, но они не вставляются: %s' % ', '.join(rep['skipped']))
    if rep.get('left'):
        say('Шаги шаблона, которые не переносятся по вызову (--skip): %s' % ', '.join(rep['left']))
    if not rep['blocks'] and not gone:
        say('Вставлять нечего: в шаблоне нет разделов сюжета после последнего раздела плана.')
        return 0
    for b in rep['blocks']:
        say('Вставлено %s: %d шагов, после шага %s, перед шагом %s — %s' % (
            b['section'], len(b['steps']), b['after'] or '—', b['before'] or '— (в конец)', ', '.join(b['steps'])))
    say('Целей шагов вставлено: %d%s' % (rep['goals'], '; не перенесены (id занят): %s' % ', '.join(rep['goalsSkipped'])
                                       if rep['goalsSkipped'] else ''))
    if rep['renamed']:
        say('Новые id (прежний занят в плане): %s' % ', '.join('%s → %s' % x for x in rep['renamed']))
    say('Точки перехода: %s' % (', '.join('шаг %s → %s' % x for x in rep['touched']) or 'не добавлены'))
    tmp = Path(tempfile.mkdtemp(prefix='insert-acts-'))
    try:
        app, route_copy = program(plan_dir, tmp, args.catalog, args.knowledge)
        if app.plan_error:
            say('Программа не читает план и до вставки: %s' % app.plan_error)
            return 2
        was = findings(app)
        ok, problems = app.save_build({'route': {'steps': res['steps'], 'goals': res['goals']}})
        if not ok:
            say('Программа маршрут НЕ приняла — ничего не записано:')
            for p in problems:
                say('  %s' % p)
            return 1
        app.load_plan()
        now = findings(app)
        ids = [s.get('id') for s in app.plan.get('steps') or []]
        lost = [s['id'] for s in res['steps'] if s['id'] not in ids]
        fresh = [f for f in now if f not in was]
        say('Программа приняла маршрут (как при сохранении в редакторе): шагов %d, целей маршрута %d; ошибка плана: %s' % (
            len(ids), len(json.loads(route_copy.read_text(encoding='utf-8-sig')).get('goals') or []),
            app.plan_error or 'нет'))
        say('«Проверка билда»: замечаний было %d, стало %d, новых %d' % (len(was), len(now), len(fresh)))
        for kind, text, where in fresh:
            say('  НОВОЕ — %s%s' % (text, ' (%s)' % where if where else ''))
        if lost or app.plan_error:
            if lost:
                say('Шагов нет в плане после чтения: %s' % ', '.join(lost))
            say('Ничего не записано.')
            return 1
        if fresh and args.write and not args.accept_findings:
            say('В план не записано: у «Проверки билда» новые замечания — посмотреть черновик (без --write) и решить; '
                'записать как есть — --write --accept-findings')
            return 1
        text, bom = buildplan.read_text(route_copy)
        if args.write:
            target = planfiles.part_paths(plan_dir / planlib.MANIFEST, manifest)['route']
            backup = plan_dir.parent.parent / 'backup' / 'plans' / plan_dir.name
            buildplan.write_text(target, text, bom, backup, 'route')
            say('Записано: %s (прежний файл — в %s)' % (target, backup))
        else:
            out = Path(args.out) if args.out else ROOT / 'work' / 'gameday' / ('plan-%s' % plan_dir.name)
            out.mkdir(parents=True, exist_ok=True)
            (out / 'route.json').write_bytes(route_copy.read_bytes())
            say('Записано (черновик): %s — в план: --write при закрытой программе' % (out / 'route.json'))
            (out / 'report.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        return 1 if fresh else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
