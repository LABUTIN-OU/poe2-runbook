# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Шаблон кампании и справочник игры под новую версию игры — черновиком из данных игры, командой, а не руками.

    python -I -X utf8 catalog/draft_route.py --old-catalog catalog/data/<прежняя версия> [--catalog catalog/data]
                                             [--sources catalog/sources] [--out ПАПКА | --write]

Что делает с шаблоном (knowledge/campaign.json) и справочником (knowledge/landmarks.json):
  * шаги шаблона на зонах, которых в игре больше нет, уходят вместе со своими целями; ссылки «точка перехода» (touch)
    на такие зоны — тоже; записи справочника на таких зонах уходят, у механик и восхождения из списка зон уходят
    пропавшие зоны (всё это названо в отчёте: если игра перенесла босса или награду в другое место, их ставят заново);
  * зоны кампании, которых не было в прежних данных (новые акты), становятся шагами: по актам, внутри акта — по уровню
    зоны, при равном — ближе к городу акта по связям зон; встают после последнего шага того же акта (или прежних
    актов) и до карт; название — из игры на русском (слой языка каталога), иначе английское; точка перехода — следующая
    зона, если у неё есть точка (правило шаблона: каждый шаг называет точку следующей зоны);
  * боссы новых зон (данные игры называют их кодами монстров) становятся записями справочника «Русское (English)» —
    имя из таблицы монстров игры (dat/MonsterVarieties в источниках каталога) — и целями шагов своих зон;
  * id шаблона — campaign-<версия игры, два числа> (campaign-1.0).
Чего в данных игры нет и что черновик НЕ даёт: награды боссов, задания, тайники, лагеря и механики новых зон (их
показывает карта мира игры — poe2db, и строки лога первого прохождения), выбор порядка там, где игра даёт выбор.

По умолчанию черновик пишется в work/gameday/knowledge/ (campaign.json, landmarks.json, report.txt); --write —
прямо в knowledge/ (после того, как черновик просмотрен).
"""
import argparse
import collections
import gzip
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'planner'))
import check_game  # noqa: E402
import gamedata  # noqa: E402
import landmarks as marks_mod  # noqa: E402
import routeplan  # noqa: E402

RE_SLUG = re.compile(r'[^a-z0-9]+')


def slug(text):
    return RE_SLUG.sub('-', (text or '').lower()).strip('-') or 'x'


def boss_names(sources_folder):
    """Имена монстров из таблицы игры: {последнее слово кода монстра: (русское, английское)}; таблицы нет — {}."""
    path = Path(sources_folder) / 'dat' / 'MonsterVarieties.json.gz' if sources_folder else None
    if not path or not path.is_file():
        return {}
    tab = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    ids, names = tab['columns']['Id'], tab['columns']['Name']
    en = names['en'] if isinstance(names, dict) else names
    ru = names.get('ru', en) if isinstance(names, dict) else names
    out = {}
    for i, mid in enumerate(ids):
        key = (mid or '').rsplit('/', 1)[-1]
        if key and key not in out and (en[i] or '').strip():
            out[key] = ((ru[i] or en[i]).strip(), en[i].strip())
    return out


def act_of(code, areas):
    a = areas.get(code) or {}
    return a.get('act') if re.match(r'^G\d+_', code or '') else None


def town_of(act, areas):
    for code, a in areas.items():
        if a.get('town') and a.get('act') == act and re.match(r'^G\d+_', code):
            return code
    return None


def distances(start, areas):
    """Число переходов от зоны start до каждой зоны по связям (links) каталога."""
    dist = {start: 0} if start else {}
    queue = collections.deque([start] if start else [])
    while queue:
        cur = queue.popleft()
        for nxt in (areas.get(cur) or {}).get('links') or []:
            if nxt not in dist:
                dist[nxt] = dist[cur] + 1
                queue.append(nxt)
    return dist


def order_act(codes, act, areas):
    """Зоны одного акта по порядку прохождения: обход по связям зон от города акта вглубь — из зоны сначала в её
    продолжение, потом к соседям (соседи — по уровню зоны, затем по коду); так остров и его пещера идут подряд.
    Зоны, до которых по связям не дойти, — в конце, по уровню."""
    want = set(codes)
    start = town_of(act, areas)
    seen, out = set(), []

    def visit(code):
        seen.add(code)
        if code in want:
            out.append(code)
        nxt = [c for c in (areas.get(code) or {}).get('links') or [] if c not in seen and c in areas
               and (c in want or act_of(c, areas) == act)]
        for c in sorted(set(nxt), key=lambda c: ((areas[c].get('level') or 0), c)):
            if c not in seen:
                visit(c)
    if start:
        visit(start)
    rest = sorted(want - set(out), key=lambda c: ((areas[c].get('level') or 0), c))
    return out + rest


def service_zone(code, a):
    """Служебная зона, не шаг маршрута: карта мира акта («Act 4», G4_WorldMap)."""
    return 'worldmap' in code.lower() or bool(re.fullmatch(r'Act \d+', (a or {}).get('name') or ''))


def zones_of(step):
    out = [step['zone']] if isinstance(step.get('zone'), str) and step['zone'] else []
    return out + [z for z in step.get('also') or [] if isinstance(z, str)]


def draft(template, records, areas, ru, old_areas=None, bosses=None, template_id=None):
    """Черновик: (шаблон, записи справочника {id: запись}, отчёт). template, records — как в файлах (records — список),
    areas — зоны новых данных, ru — русские названия зон, old_areas — зоны прежних данных (None — новой считается
    всякая зона кампании без шага шаблона), bosses — boss_names()."""
    bosses = bosses or {}
    rep = {'dropped_steps': [], 'dropped_touch': [], 'dropped_goals': [], 'dropped_records': [], 'trimmed_records': [],
           'added_steps': [], 'added_records': [], 'touched': [], 'isolated': []}
    # 1. шаги на пропавших зонах
    steps = []
    for s in template.get('steps') or []:
        if any(z not in areas for z in zones_of(s)):
            rep['dropped_steps'].append((s.get('id'), s.get('name'), ', '.join(z for z in zones_of(s) if z not in areas)))
            continue
        s = dict(s)
        if s.get('touch'):
            keep = [t for t in s['touch'] if (t.get('zone') if isinstance(t, dict) else t) in areas]
            for t in s['touch']:
                if t not in keep:
                    rep['dropped_touch'].append((s['id'], t.get('zone') if isinstance(t, dict) else t))
            if keep:
                s['touch'] = keep
            else:
                del s['touch']
        steps.append(s)
    kept_ids = {s['id'] for s in steps}
    # 2. записи справочника на пропавших зонах
    out_records = collections.OrderedDict()
    for r in records:
        r = dict(r)
        zone = r.get('zone')
        if isinstance(zone, str) and zone not in areas:
            rep['dropped_records'].append((r['id'], r.get('title'), zone))
            continue
        if isinstance(r.get('handout'), str) and r['handout'] not in areas:
            rep['trimmed_records'].append((r['id'], r.get('title'), 'handout ' + r['handout']))
            del r['handout']
        if isinstance(r.get('zones'), list):
            keep = [z for z in r['zones'] if z in areas]
            if len(keep) != len(r['zones']):
                rep['trimmed_records'].append((r['id'], r.get('title'), 'zones −' + ','.join(
                    z for z in r['zones'] if z not in areas)))
                r['zones'] = keep
        out_records[r['id']] = r
    for rid, r in out_records.items():
        if r.get('needs'):
            r['needs'] = [n for n in r['needs'] if n in out_records]
            if not r['needs']:
                del r['needs']
        if isinstance(r.get('early'), dict):
            # ступень восхождения раньше её уровня — после записи, которой больше нет (Элзара и Бария Джинна)
            lost = {k: v for k, v in r['early'].items() if v not in out_records}
            if lost:
                rep['trimmed_records'].append((rid, r.get('title'), 'early −' + ','.join(
                    '%s:%s' % kv for kv in sorted(lost.items()))))
                r['early'] = {k: v for k, v in r['early'].items() if v in out_records}
                if not r['early']:
                    del r['early']
    # 3. цели шаблона: без пропавших шагов и записей
    goals = []
    for g in template.get('goals') or []:
        ref = marks_mod.ref_id(g) if isinstance(g, dict) and 'title' not in g else None
        if g.get('need') not in kept_ids or (ref and ref not in out_records):
            rep['dropped_goals'].append((g.get('id'), g.get('need')))
            continue
        goals.append(dict(g))
    # 4. новые зоны кампании
    covered = {z for s in steps for z in zones_of(s)}
    fresh = [c for c, a in areas.items() if check_game.campaign_zone(c, a) and not service_zone(c, a)
             and c not in covered and (old_areas is None or c not in old_areas)]
    # зона без связей в обе стороны — без входа по данным игры (Библиотека Камасы): не шаг, но названа в отчёте
    linked = {x for a in areas.values() for x in a.get('links') or []}
    rep['isolated'] = [(c, areas[c].get('name')) for c in fresh if not areas[c].get('links') and c not in linked]
    fresh = [c for c in fresh if c not in {x for x, _ in rep['isolated']}]
    # двойники: зоны одного акта с одним названием (у игры их бывает две на одно место) — один шаг, вторая — also
    twins = {}
    for c in sorted(fresh):
        key = (areas[c].get('act'), areas[c].get('name'))
        twins.setdefault(key, []).append(c)
    also = {}
    for group in twins.values():
        if len(group) > 1:
            main = max(group, key=lambda c: (len((areas[c].get('bosses') or [])), bool(areas[c].get('waypoint')), c))
            also[main] = [c for c in group if c != main]
    fresh = [c for c in fresh if not any(c in v for v in also.values())]
    by_act = collections.defaultdict(list)
    for c in fresh:
        by_act[areas[c].get('act')].append(c)
    taken_ids = {s['id'] for s in steps} | {g.get('id') for g in goals}
    taken_new = set()
    for act in sorted(by_act):
        for code in order_act(by_act[act], act, areas):
            a = areas[code]
            base = slug(a.get('name') or code)
            sid, k = base, 2
            while sid in taken_ids:
                sid, k = '%s-%d' % (base, k), k + 1
            taken_ids.add(sid)
            step = {'id': sid, 'zone': code}
            if also.get(code):
                step['also'] = also[code]
            step['name'] = ru.get(code) or a.get('name') or code
            # место: после последнего шага этого акта (уже вставленного шага или прежнего с уровнем не выше), иначе после
            # последнего ПЕРВОГО захода самого позднего из прежних актов (повторный заход — третье восхождение на
            # Испытании Сехем — не в счёт), иначе перед первым шагом карт
            first = {}
            for i, s in enumerate(steps):
                if s.get('zone') and s['zone'] not in first:
                    first[s['zone']] = i
            at = None
            for i, s in enumerate(steps):
                z = s.get('zone')
                if z and act_of(z, areas) == act and (s['id'] in taken_new or (
                        first.get(z) == i and (areas[z].get('level') or 0) <= (a.get('level') or 0))):
                    at = i + 1
            if at is None:
                # перед первым шагом более позднего акта (первый заход в его зону)
                at = next((i for i, s in enumerate(steps) if s.get('zone') and first.get(s['zone']) == i
                           and (act_of(s['zone'], areas) or 0) > act), None)
                if at is not None:
                    while at > 0 and not steps[at - 1].get('zone') and steps[at - 1].get('event'):
                        at -= 1             # шаг события остаётся за своим шагом
            if at is None:
                best = None
                for i, s in enumerate(steps):
                    z = s.get('zone')
                    sa = act_of(z, areas) if z else None
                    if sa is not None and sa < act and first.get(z) == i and (best is None or (sa, i) >= best):
                        best = (sa, i)
                at = best[1] + 1 if best else None
            if at is None:
                at = next((i for i, s in enumerate(steps) if check_game.RE_ENDGAME.match(s.get('zone') or '')
                           or isinstance(s.get('level'), int)), len(steps))
            # шаги событий сразу за шагом (после восхождения) остаются за ним
            while at < len(steps) and not steps[at].get('zone') and steps[at].get('event'):
                at += 1
            steps.insert(at, step)
            taken_new.add(sid)
            rep['added_steps'].append((sid, code, step['name'], act, a.get('level')))
            for b in list(dict.fromkeys(list(a.get('bosses') or []) + [x for t in also.get(code, []) for x in areas[t].get('bosses') or []])):
                ru_name, en_name = bosses.get(b, (None, None))
                title = '%s (%s)' % (ru_name, en_name) if en_name and ru_name != en_name else (en_name or b)
                rid, k = 'boss-' + slug(en_name or b), 2
                while rid in out_records or rid in taken_ids:
                    rid, k = 'boss-%s-%d' % (slug(en_name or b), k), k + 1
                out_records[rid] = {'id': rid, 'kind': 'boss', 'zone': code, 'title': title}
                taken_ids.add(rid)
                goals.append({'id': rid, 'need': sid})
                rep['added_records'].append((rid, code, title))
    # 5. точки перехода: шаг, за которым встал новый шаг, называет точку его зоны (если она там есть)
    added = {r[0] for r in rep['added_steps']}
    for i in range(len(steps) - 1):
        s, nxt = steps[i], steps[i + 1]
        if not (s['id'] in added or nxt['id'] in added) or not s.get('zone') or not nxt.get('zone'):
            continue
        na = areas.get(nxt['zone']) or {}
        if na.get('waypoint') and not na.get('town') and nxt['zone'] != s['zone']:
            have = [t.get('zone') if isinstance(t, dict) else t for t in s.get('touch') or []]
            if nxt['zone'] not in have:
                s['touch'] = list(s.get('touch') or []) + [{'zone': nxt['zone']}]
                rep['touched'].append((s['id'], nxt['zone']))
    # цели — в порядке шагов (как в шаблоне): у каждой — место её шага
    pos = {s['id']: i for i, s in enumerate(steps)}
    goals.sort(key=lambda g: pos.get(g.get('need'), len(steps)))
    out = {'version': template.get('version', 2), 'id': template_id or template.get('id'), 'steps': steps,
           'goals': goals}
    return out, out_records, rep


def render_template(old_text, new):
    """Текст нового шаблона в раскладке старого файла: шаги — как пишет редактор, цели — по одной строке."""
    text = routeplan.render(old_text, {'steps': new['steps'], 'goals': new['goals']})
    old_id = json.loads(old_text).get('id')
    if new.get('id') and new['id'] != old_id:
        text, n = re.subn(r'^(  "id": )"[^"]*"', lambda m: m.group(1) + json.dumps(new['id']), text, count=1, flags=re.M)
        if not n:
            raise ValueError('в шаблоне нет строки id')
    return text


def template_id(version):
    """Id шаблона по версии данных игры: '1.0.0.3' -> 'campaign-1.0' (прежняя запись 4.x — это 0.x)."""
    m = re.match(r'\s*(\d+)\.(\d+)', version or '')
    if not m:
        return None
    major = int(m.group(1))
    return 'campaign-%d.%d' % (0 if major == 4 else major, int(m.group(2)))


def report_text(rep, version, template_id):
    lines = ['Черновик шаблона кампании %s и справочника под данные игры %s' % (template_id, version)]
    lines.append('Убрано шагов (их зон нет в игре): %d%s' % (len(rep['dropped_steps']), ''.join(
        '\n  %s «%s» — %s' % r for r in rep['dropped_steps'])))
    if rep['dropped_touch']:
        lines.append('Убрано точек перехода: ' + ', '.join('%s → %s' % r for r in rep['dropped_touch']))
    lines.append('Убрано целей шаблона: %d' % len(rep['dropped_goals']))
    lines.append('Убрано записей справочника (их зон нет в игре): %d%s' % (len(rep['dropped_records']), ''.join(
        '\n  %s «%s» (%s)' % r for r in rep['dropped_records'])))
    if rep['trimmed_records']:
        lines.append('Записи справочника без пропавших зон: ' + '; '.join('%s: %s' % (r[0], r[2])
                                                                        for r in rep['trimmed_records']))
    acts = collections.defaultdict(list)
    for sid, code, name, act, lvl in rep['added_steps']:
        acts[act].append('%s «%s» %s (%s)' % (sid, name, code, lvl))
    lines.append('Новых шагов: %d' % len(rep['added_steps']))
    for act in sorted(acts, key=lambda a: a or 0):
        lines.append('  акт %s: %s' % (act, ' → '.join(acts[act])))
    lines.append('Новых записей справочника (боссы новых зон): %d%s' % (len(rep['added_records']), ''.join(
        '\n  %s %s «%s»' % r for r in rep['added_records'])))
    if rep['touched']:
        lines.append('Точки перехода к новым шагам: ' + ', '.join('%s → %s' % r for r in rep['touched']))
    if rep['isolated']:
        lines.append('Новые зоны без входа по данным игры (связей нет) — не шаги: ' + ', '.join(
            '%s «%s»' % r for r in rep['isolated']))
    lines.append('Проверить руками (в данных игры этого нет): порядок шагов там, где игра даёт выбор; награды боссов, '
                 'задания, тайники, лагеря и механики новых зон (карта мира — poe2db, строки лога первого прохождения).')
    return '\n'.join(lines)


def main(argv=None):
    root = HERE.parent
    ap = argparse.ArgumentParser(description='Черновик шаблона кампании и справочника под новую версию игры')
    ap.add_argument('--catalog', default=str(root / 'catalog' / 'data'), help='новые данные (папка каталога)')
    ap.add_argument('--old-catalog', help='прежние данные: что из зон кампании новое (без неё — всё, чего нет в шаблоне)')
    ap.add_argument('--sources', default=str(root / 'catalog' / 'sources'),
                    help='папка источников (имена боссов — dat/MonsterVarieties текущей версии)')
    ap.add_argument('--knowledge', default=str(root / 'knowledge'))
    ap.add_argument('--out', default=str(root / 'work' / 'gameday' / 'knowledge'))
    ap.add_argument('--write', action='store_true', help='записать прямо в knowledge/ (после просмотра черновика)')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    cat = check_game.load_catalog(args.catalog)
    if cat is None:
        print('нет данных игры в %s' % args.catalog)
        return 2
    old = check_game.load_catalog(args.old_catalog) if args.old_catalog else None
    if args.old_catalog and old is None:
        print('нет прежних данных в %s' % args.old_catalog)
        return 2
    know = Path(args.knowledge)
    tpl_text = (know / 'campaign.json').read_bytes().decode('utf-8')
    ref_text = (know / 'landmarks.json').read_bytes().decode('utf-8')
    ref_raw = json.loads(ref_text)
    ref_eol = '\r\n' if '\r\n' in ref_text else '\n'      # файл справочника пишется с теми же концами строк
    import build as catalog_build  # noqa: E402 — папка текущей версии источников
    folder = catalog_build.current(Path(args.sources)) if args.sources else None
    names = boss_names(folder)
    tid = template_id(cat['version'])
    ru = ((cat.get('lang') or {}).get('ru') or {}).get('areas') or {}
    new, recs, rep = draft(json.loads(tpl_text), ref_raw.get('landmarks') or [], cat['areas'], ru,
                           (old or {}).get('areas'), names, tid)
    text = report_text(rep, cat['version'], tid)
    print(text)
    out = know if args.write else Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'campaign.json').write_bytes(render_template(tpl_text, new).encode('utf-8'))
    (out / 'landmarks.json').write_bytes(marks_mod.render(recs, ref_raw.get('game'), ref_eol).encode('utf-8'))
    if not args.write:
        (out / 'report.txt').write_text(text + '\n', encoding='utf-8')
    print('записано: %s' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
