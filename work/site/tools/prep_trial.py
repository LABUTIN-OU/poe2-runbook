# -*- coding: utf-8 -*-
"""Trial data for site screenshots: a fictional hero, a copy of the bundled plan with neutral filter names, a generated
game log and item texts — in any language of the game client the program knows. Nothing of the real run, log, config
or filter names is read or copied.

    python -X utf8 prep_trial.py <project> <trial dir> <language code> <step id to stand on> [hero]

«hero» — whose items the trial gets (items.py HEROES): act1, the hero of the first act (without it), maps or craft.

The game's own words (zone names, the hero's class, the level-up line of the log, item texts) come from the catalogue
of game data in that language. The plan is the bundled one as it is: its own words (step names, stage titles) the
program translates itself (since 0.5.5.23 — the «plan» layer of planner/lang/<code>.json), so the pictures show what
a player of that language sees.
"""
import gzip
import json
import random
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import items  # noqa: E402

project, trial, lang, upto = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
who = sys.argv[5] if len(sys.argv) > 5 else 'act1'
cat = project / 'catalog' / 'data' / (project / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
pack = json.loads((cat / ('lang-%s.json' % lang)).read_text(encoding='utf-8'))
with gzip.open(cat / ('log-%s.json.gz' % lang), 'rt', encoding='utf-8') as f:
    LEVEL = json.load(f)['msg']['LevelUp']                    # «{0} ({1}) достигает {2} уровня»
HERO = ('Проба' if lang == 'ru' else 'Trial', pack['heroClasses']['Sorceress'])
FILTER_NAMES = {'ru': 'Фильтр кампании %d', 'en': 'Campaign filter %d', 'de': 'Kampagnenfilter %d', 'es': 'Filtro de campaña %d',
                'fr': 'Filtre de campagne %d', 'ja': 'キャンペーンフィルター %d', 'ko': '캠페인 필터 %d', 'pt': 'Filtro da campanha %d',
                'th': 'ฟิลเตอร์แคมเปญ %d', 'tr': 'Kampanya filtresi %d'}[lang]
STAND = 40                       # the hero entered the last zone this many seconds ago
AHEAD = 6                        # on maps the hero is so many levels above the map
PLAN = '20dad323fb10'            # the plan of the site's catalogue the hero follows (site/plans/index.json), its newest version
CUT = 'badlands'                 # the step after the first trial of ascendancy: the trial plan's second stage begins there
GAME = (cat.name.split('-')[0].split('.') + ['0'] * 3)[:3]      # the game's version: the catalogue's own

if trial.exists():
    shutil.rmtree(trial)
for sub in ('plans', 'OnlineFilters', 'runs', 'archive', 'clip', 'game/logs'):
    (trial / sub).mkdir(parents=True)

# --- plan copy: a plan of the site's catalogue, as any player gets it; filter codes and names replaced ------------------
plans = json.loads((project / 'site' / 'plans' / 'index.json').read_text(encoding='utf-8'))['plans']
mine = max((p for p in plans if p['uid'] == PLAN), key=lambda p: p['version'], default=None)
if mine is None:
    sys.exit('no plan %s in site/plans/index.json' % PLAN)
sent = json.loads((project / 'site' / 'plans' / PLAN / ('%d.plan' % mine['version'])).read_text(encoding='utf-8'))
dst = trial / 'plans' / 'trial'
dst.mkdir()
(dst / 'plan.json').write_text(json.dumps({'version': 2, 'uid': PLAN, 'route': 'route.json', 'build': 'build.json', 'groups': sent['groups']},
                                          ensure_ascii=False, indent=1), encoding='utf-8')
build = json.loads(sent['build'])
# the plan has one stage for the whole game; the trial one is cut at the first ascendancy, as an author cuts a plan (the
# editor's tab «Этапы»): a stage whose every step has a target time shows its own time tile
first = {k: v for k, v in build['stages'][0].items() if k != 'atlas'}        # a stage that ends before maps names no atlas
build['stages'] = [dict(first, id='start', name='До восхождения'), dict(build['stages'][0], **{'from': CUT})] + build['stages'][1:]
(dst / 'build.json').write_text(json.dumps(build, ensure_ascii=False, indent=1), encoding='utf-8')
route = json.loads(sent['route'])
codes = {}
for s in route['steps']:
    fid = s.get('filter')
    if isinstance(fid, str) and len(fid) == 8:
        codes.setdefault(fid, 'TrialAa%d' % (len(codes) + 1))
        s['filter'] = codes[fid]
        s['filterName'] = FILTER_NAMES % int(codes[fid][-1])
    elif 'filterName' in s:
        del s['filterName']
areas = json.loads((cat / 'areas.json').read_text(encoding='utf-8'))
(dst / 'route.json').write_text(json.dumps(route, ensure_ascii=False, indent=1), encoding='utf-8')
for n, code in enumerate(sorted(codes.values()), 1):
    head = ['#Online Item Filter', '#name:' + FILTER_NAMES % n, '#version:%s' % '.'.join(GAME), '#realm:poe2', '#errors:',
            '#hash:%032x' % (0x5eed0000 + n), '#filterVersion:1', '#filterType:Normal',
            '#lastUpdate:2026-11-20T10:00:00Z', '#monthTimeStamp:2026-11', '', 'Show', '']
    (trial / 'OnlineFilters' / code).write_text('\n'.join(head), encoding='utf-8')

# --- log ---------------------------------------------------------------------------------------------------------
local = pack.get('areas') or {}


def zone_name(code):
    return local.get(code) or areas[code]['name']


def secs(target):
    m, s = target.split(':')
    return int(m) * 60 + int(s)


steps = route['steps']
# a step of maps has no zone of its own: the hero walks a few maps of its levels (the plan names the first of them)
MAPS = ['MapAugury', 'MapBloomingField', 'MapForge', 'MapSteppe']
for s, after in zip(steps, steps[1:] + [{}]):
    if not s.get('zone') and s.get('level'):
        top = min((after.get('level') or s['level'] + 2) - 1, s['level'] + 4)
        s['walk'] = [(MAPS[(lv + n) % len(MAPS)], lv) for n, lv in enumerate(range(s['level'], top + 1))]
ids = [s['id'] for s in steps]
if upto not in ids:
    sys.exit('no step %s' % upto)
walk = steps[:ids.index(upto) + 1]
rnd = random.Random(7)
spans = [int(secs(s.get('target') or '2:00') * rnd.choice((0.86, 0.9, 0.93, 0.97, 1.02, 1.05))) for s in walk]
start = time.time() - STAND - sum(spans[:-1])
lines = []


def put(ts, kind, text):
    stamp = time.strftime('%Y/%m/%d %H:%M:%S', time.localtime(ts))
    lines.append('%s %d cff945b9 [%s Client 4321] %s' % (stamp, int(ts * 1000) % 100000000, kind, text))


put(start - 50, 'INFO', '***** LOG FILE OPENING *****')
put(start - 48, 'INFO', '[HTTP2] User agent: PoE poe2_production/tags/%s Windows x64' % '.'.join(GAME))
put(start - 30, 'INFO', '[SCENE] Set Source [(unknown)]')
t, level, current_filter = start, 1, None
ASCENT = {'G2_13': 0, 'G3_10_Airlock': 2}      # a trial of ascendancy and the first of the two nodes of the plan taken after it
ascend = build['ascendancy']['phases'][0]['nodes']
for n, (s, span) in enumerate(zip(walk, spans)):
    last = n == len(walk) - 1
    fid = s.get('filter')
    if isinstance(fid, str) and len(fid) == 8:
        current_filter = fid
        put(t + 2, 'INFO', '[Item Filter] Finished reloading online filter %s. Result: true. Hash: %032x Type: Normal. Message: '
            % (fid, 0x5eed0000 + int(fid[-1])))
    zones = s.get('walk') or ([(s['zone'], areas[s['zone']]['level'])] if s.get('zone') else [])
    for k, (code, zone_level) in enumerate(zones[:1] if last else zones):        # the last step: one zone, and the hero is in it
        at, here, now = t + k * span / len(zones), span / len(zones), last
        put(at, 'DEBUG', 'Generating level %d area "%s" with seed %d' % (zone_level, code, rnd.randrange(10 ** 9)))
        put(at + 1, 'INFO', '[SCENE] Set Source [%s]' % zone_name(code))
        if code in ASCENT:
            for m, node in enumerate(ascend[ASCENT[code]:ASCENT[code] + 2]):
                put(at + here * 0.8 + m, 'DEBUG', 'Successfully allocated passive skill id: %s, name: %s' % (node['id'], node['name']))
        want = level if areas[code].get('town') else max(level, zone_level + (0 if now else AHEAD if s.get('walk') else 1))
        room = (STAND - 20) if now else here
        gain = list(range(level + 1, want + 1))
        if now:
            gain = gain[:1] if gain and level < zone_level else []
        for j, lv in enumerate(gain, 1):
            put(at + room * j / (len(gain) + 1), 'INFO', ': ' + LEVEL.format(HERO[0], HERO[1], lv))
            level = lv
    t += span
lines.sort(key=lambda x: x[:19])
(trial / 'game' / 'logs' / 'Client.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
(trial / 'config.ini').write_text('[LANGUAGE]\nlanguage=%s\n[GENERAL]\nitem_filter=%s\n' % (lang, current_filter or 'None'),
                                  encoding='utf-8')
(trial / 'clip' / 'now.txt').write_text('', encoding='utf-8')
(trial / 'items.json').write_text(json.dumps(items.texts(project, lang, who), ensure_ascii=False, indent=1), encoding='utf-8')
print('trial %s: hero %s (%s), steps %d, stands on %s, level %d, filter %s, log lines %d'
      % (lang, HERO[0], HERO[1], len(walk), upto, level, current_filter, len(lines)))
