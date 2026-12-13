# -*- coding: utf-8 -*-
"""Проверка раздела «Жидкие эмоции» одной командой — по собранным страницам (пробная сборка или site/), без браузера.

    python -X utf8 work/site/tools/emotions/check.py <проект> <папка сборки>

Что проверяется:
  1. обе страницы каждого языка на месте: свой язык в <html lang>, свой заголовок вкладки, ссылки на ту же страницу
     на других языках, «Эмоции» в шапке отмечены как текущее место;
  2. рецепты страницы равны дереву GGG, прочитанному здесь заново (planner/static/tree.json, раздел anoint): у каждой
     строки те же три эмоции в том же порядке; строк столько же, сколько рецептов; число под заголовком — число строк;
  3. название узла — как в таблице узлов игры (catalog/sources: PassiveSkills) на языке страницы и как в слое языка
     каталога там, где слой этот узел знает (в 1.0 слой знает 865 узлов из 960); в выгрузке без catalog/sources — только
     со слоем, и что вместо названия не стоит id узла; строки «Даёт» — как в treestats;
  4. подпись «с T…» стоит под эмоцией, которая падает не на любых картах (каталог: emotions.json), и только под ней;
     тир строки (data-t, по нему работают кнопки карт) — наибольший из её эмоций;
  5. каждая картинка страницы лежит в сборке; у каждого узла с рисунком в выгрузке GGG — иконка;
  6. самоцветы: 13 эмоций и 13 древних на каждом языке; русские строки слово в слово равны переписанным вручную с
     poe2db (jewels_ru_poe2db.json) — независимая сверка перевода описаниями свойств игры (три одинаковые строки без
     строки алмаза страница показывает одной строкой для любого самоцвета — так их и сравнивает);
  7. нет слов чужого языка: на нерусских страницах раздела — кириллицы.
Выход: 0 — всё сходится; иначе перечень расхождений (не больше 40 на вид)."""
import gzip
import html as htmllib
import json
import re
import sys
from pathlib import Path

LADDER = ['DilutedLiquidIre', 'DilutedLiquidGuilt', 'DilutedLiquidGreed', 'LiquidParanoia', 'LiquidEnvy',
          'LiquidDisgust', 'LiquidDespair', 'ConcentratedLiquidFear', 'ConcentratedLiquidSuffering',
          'ConcentratedLiquidIsolation']
POTENT = ['PotentLiquidMelancholy', 'PotentLiquidFerocity', 'PotentLiquidContempt']
ROW = re.compile(r'<tr id="([^"]+)" data-t="(\d+)"><td class="c-node">(.*?)</td><td class="c-gives">(.*?)</td>'
                 r'<td class="c-rec">(.*?)</td></tr>', re.S)
CELL = re.compile(r'<span class="re e-([a-z]+)">([^<]*)(?:<i>([^<]*)</i>)?</span>')
TAG = re.compile(r'<[^>]+>')


def text(fragment):
    """Текст куска страницы; <br> (свойство самоцвета в две строки) — перевод строки."""
    return htmllib.unescape(TAG.sub('', fragment.replace('<br>', '\n'))).replace('\xa0', ' ')


def page_model(cells):
    """Строки самоцвета так, как их ставит страница: три одинаковые без строки алмаза — одна строка «any»."""
    if 'any' not in cells and 'diamond' not in cells and cells.get('ruby') == cells.get('sapphire') == cells.get('emerald'):
        return {'any': cells['ruby']}
    return cells


def main(argv):
    project, build = Path(argv[0]).resolve(), Path(argv[1]).resolve()
    src = project / 'work' / 'site' / 'src' / 'emotions'
    data = json.loads((src / ('data-%s.json' % (src / 'current.txt').read_text(encoding='utf-8').strip())).read_text(encoding='utf-8'))
    ver = (project / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
    cat = project / 'catalog' / 'data' / ver
    geo = json.loads((project / 'planner' / 'static' / 'tree.json').read_text(encoding='utf-8'))['anoint']
    drops = json.loads((cat / 'emotions.json').read_text(encoding='utf-8'))
    ggg = json.loads((project / 'treedata' / 'ggg' / 'data.json').read_text(encoding='utf-8'))['nodes']
    hand = json.loads((Path(__file__).resolve().parent / 'jewels_ru_poe2db.json').read_text(encoding='utf-8'))
    # таблица узлов игры лежит в catalog/sources; в выгрузке для открытого репозитория её нет — тогда названия сверяются
    # только со слоем каталога (и что вместо названия не стоит id узла), о чём проверка говорит в последней строке
    current = project / 'catalog' / 'sources' / 'current.txt'
    table = (project / 'catalog' / 'sources' / current.read_text(encoding='utf-8').strip() / 'dat' / 'PassiveSkills.json.gz'
             if current.is_file() else None)
    passive = (json.loads(gzip.decompress(table.read_bytes()).decode('utf-8'))['columns']
               if table and table.is_file() else None)
    graph = {str(g): k for k, g in enumerate(passive['PassiveSkillGraphId'])} if passive else {}
    full = {name.replace(' ', ''): name for name in drops}
    key = {gid: full[gid].split()[-1].lower() for gid in LADDER + POTENT}
    tier = {key[gid]: (0 if drops[full[gid]] < 65 else drops[full[gid]] - 64) for gid in LADDER}
    # дерево заново: адрес строки -> (id узла, рецепт ключами эмоций)
    # данные раздела должны быть от того же дерева: после новой версии игры сначала data.py
    stale = sorted({n['id'] for n in data['nodes']} ^ set(geo['nodes']))
    if stale:
        print('данные раздела (data-%s.json) не от этого дерева: %d узлов есть только в одном из двух (%s) — сначала '
              'python -I -X utf8 work/site/tools/emotions/data.py <проект>, затем сборка'
              % (data['version'], len(stale), ', '.join(stale[:5])))
        return 1
    want = {n['slug']: (n['id'], [key[geo['emotions'][i]] for i in geo['nodes'][n['id']][1]]) for n in data['nodes']}
    assert len(want) == len(geo['nodes']), 'два узла с одним адресом строки в данных раздела'
    bad, checked = {}, [0, 0, 0]

    def say(kind, line):
        bad.setdefault(kind, []).append(line)

    for code in data['langs']:
        folder = build / ('' if code == 'en' else code)
        layer = json.loads((cat / ('lang-%s.json' % code)).read_text(encoding='utf-8'))['anoint']['nodes']
        stats = json.loads((project / 'planner' / 'static' / ('treestats.json' if code == 'en' else 'treestats.%s.json' % code)).read_text(encoding='utf-8'))
        for page in ('emotions/index.html', 'emotions/jewels/index.html'):
            path = folder / page
            if not path.is_file():
                say('pages', '%s: нет страницы %s' % (code, page))
                continue
            html = path.read_text(encoding='utf-8')
            tag = 'pt-BR' if code == 'pt' else code
            if '<html lang="%s"' % tag not in html:
                say('pages', '%s/%s: не тот язык в <html lang>' % (code, page))
            if html.count('rel="alternate" hreflang=') != len(data['langs']) + 1:
                say('pages', '%s/%s: ссылок hreflang не %d' % (code, page, len(data['langs']) + 1))
            if not re.search(r'<a class="nav-link here" href="[^"]*">', html):
                say('pages', '%s/%s: раздел в шапке не отмечен' % (code, page))
            main_html = html[html.index('<main'):html.index('</main>')]
            if code != 'ru' and re.search('[А-Яа-яЁё]', TAG.sub(' ', main_html)):
                say('words', '%s/%s: кириллица: %s' % (code, page, re.search('[А-Яа-яЁё][^<]{0,40}', TAG.sub(' ', main_html)).group(0)))
            for pic in set(re.findall(r'assets/(emo/[a-z0-9-]+\.webp)', html)):
                if not (build / 'assets' / pic).is_file():
                    say('pictures', '%s/%s: нет картинки %s' % (code, page, pic))
            checked[0] += 1
            if page.endswith('jewels/index.html'):
                rows = re.findall(r'<li class="jw-row">(.*?)</ul></li>', main_html, re.S)
                if len(rows) != 2 * len(data['emotions']):
                    say('jewels', '%s: строк эмоций %d, а не %d' % (code, len(rows), 2 * len(data['emotions'])))
                if code == 'ru':
                    for part, chunk in (('basic', main_html[main_html.index('id="basic"'):main_html.index('id="lost"')]),
                                        ('lost', main_html[main_html.index('id="lost"'):])):
                        for item, row in zip(data['jewels'][part], re.findall(r'<li class="jw-row">(.*?)</ul></li>', chunk, re.S)):
                            english = ('Ancient ' if part == 'lost' else '') + next(e['en'] for e in data['emotions'] if e['key'] == item['emotion'])
                            cells = page_model(hand[part][english])
                            lines = re.findall(r'<li class="jl( jalt)?" data-j="([a-z ]+)"[^>]*><span class="jg">.*?</span>'
                                               r'<span class="pos">([^<]*)</span><span class="jt">(.*?)</span></li>', row, re.S)
                            got = {}
                            for alt, kinds, pos, body in lines:
                                if not alt:
                                    got.setdefault('any' if ' ' in kinds else kinds, []).append([pos, text(body)])
                            if got != cells:
                                say('jewels', 'ru %s: страница %s — poe2db %s' % (english, got, cells))
                            checked[2] += sum(len(v) for v in cells.values())
                continue
            rows = ROW.findall(main_html)
            if len(rows) != len(want):
                say('recipes', '%s: строк %d, рецептов в дереве %d' % (code, len(rows), len(want)))
            if not re.search(r'(?<!\d)%d(?!\d)' % len(want), text(re.search(r'<p class="boss-meta">(.*?)</p>', main_html).group(1))):
                say('recipes', '%s: число под заголовком — не %d' % (code, len(want)))
            seen = set()
            for slug, t, node, gives, rec in rows:
                if slug not in want or slug in seen:
                    say('recipes', '%s: строка «%s» — нет такого узла или он дважды' % (code, slug))
                    continue
                seen.add(slug)
                nid, recipe = want[slug]
                cells = CELL.findall(rec)
                if [c[0] for c in cells] != recipe:
                    say('recipes', '%s %s: рецепт страницы %s, в дереве %s' % (code, slug, [c[0] for c in cells], recipe))
                for k, _, late in cells:
                    need = bool(tier.get(k))
                    if bool(late) != need or (late and ('T%d' % tier[k]) not in late):
                        say('tiers', '%s %s: подпись под «%s» — «%s»' % (code, slug, k, late))
                if int(t) != max((tier.get(k, 1) for k in recipe)):
                    say('tiers', '%s %s: тир строки %s' % (code, slug, t))
                skill = str(geo['nodes'][nid][0])
                name = text(re.search(r'<span class="map-name">(.*?)</span>', node).group(1))
                if passive:
                    k = graph.get(skill)
                    game = (passive['Name'][code][k] or '').strip() if k is not None else None
                    if not game or name != game:
                        say('names', '%s %s: название «%s», в таблице узлов игры «%s»' % (code, slug, name, game))
                if skill in layer and name != layer[skill].strip():
                    say('names', '%s %s: название «%s», в каталоге «%s»' % (code, slug, name, layer[skill]))
                if name == nid:
                    say('names', '%s %s: вместо названия — id узла' % (code, slug))
                lines = [text(x) for x in re.findall(r'<span class="st">(.*?)</span>(?=<span class="st">|$)', gives, re.S)]
                if lines != stats.get(nid):
                    say('names', '%s %s: строки «Даёт» %s, в treestats %s' % (code, slug, lines, stats.get(nid)))
                has_art = bool((ggg.get(skill) or {}).get('icon'))
                if has_art != ('<img class="ni"' in node):
                    say('pictures', '%s %s: иконка узла %s' % (code, slug, 'нет, а рисунок в выгрузке есть' if has_art else 'есть, а рисунка в выгрузке нет'))
                checked[1] += 1
    for kind, lines in bad.items():
        print('%s: %d' % (kind, len(lines)))
        for line in lines[:40]:
            print('  ' + line)
    if bad:
        return 1
    print('section «Жидкие эмоции»: %d pages in %d languages, %d recipe rows compared with the tree, %d jewel lines '
          'compared with poe2db — all right' % (checked[0], len(data['langs']), checked[1], checked[2]))
    print('node names compared with %s' % ('the game table PassiveSkills and the catalogue layer' if passive else
                                           'the catalogue layer only: no catalog/sources here (an export)'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
