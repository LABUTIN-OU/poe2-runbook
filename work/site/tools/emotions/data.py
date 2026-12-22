# -*- coding: utf-8 -*-
"""Данные раздела «Жидкие эмоции» — один раз на версию игры, из того, что уже лежит в проекте.

    python -I -X utf8 work/site/tools/emotions/data.py <проект>            записать src/emotions/data-<версия>.json, current.txt
                                                                            и убрать прежний data-*.json раздела
    python -I -X utf8 work/site/tools/emotions/data.py <проект> --check    ничего не писать: сказать, отличается ли записанное

Ничего не скачивает. Откуда что:
  рецепты амулета     planner/static/tree.json, раздел anoint (выгрузка дерева GGG): узел -> три эмоции по порядку
  иконка узла         treedata/ggg/data.json (та же выгрузка): путь рисунка узла; сами картинки кладёт fetch.py
  названия узлов      таблица узлов игры catalog/sources/<версия>/dat/PassiveSkills (Name на языках клиента, номер узла —
                      PassiveSkillGraphId): из неё же слой языка каталога (anoint.nodes), но слой знает только узлы,
                      которые знал список Exiled Exchange 2 (в 1.0 — 865 узлов из 960); чего нет в таблице — слой
  что даёт узел       planner/static/treestats[.<язык>].json (строки GGG словами клиента)
  эмоции              каталог: emotions.json (уровень зоны, с которого падает), названия — names-<язык>.json.gz
  самоцветы           src/emotions/jewels.json (английские строки, прочитаны на poe2db) -> на языки клиента описаниями
                      свойств самой игры (catalog/sources: stat_descriptions, ClientStrings — как строки узлов дерева);
                      свойство в несколько строк (строки через \\n) переводится по строке
  слова клиента       названия зон, предметов и окон — names-<язык>.json.gz, ClientStrings (верстак «три в одно» — по
                      ключу CraftingBenchThreeToOne: в 1.0 он переименован); чего там нет — names.json

Короткое слово эмоции («гнев», «вина») — слово из её названия в клиенте: последнее (английский, русский, немецкий,
корейский), первое (испанский, французский, португальский), после «液化した» (японский); тайский клиент пишет
эмоцию по-английски внутри названия. Тир карты = уровень зоны − 64 (T1 = 65); эмоция с уровня 1 падает на любых картах.

В день новой версии игры: обновить дерево (planner/treegeo.py) и каталог, запустить заново — ляжет файл новой версии,
current.txt назовёт его; скрипт скажет, что изменилось против прежних данных (тех, что называл current.txt) и каких
иконок узлов нет в pics/. Прежний файл данных он уберёт сам и назовёт убранное — только когда новый записан и прочитан
обратно, а current.txt переключён (сборка и проверки читают лишь файл, который называет current.txt). Строки
самоцветов (jewels.json) он не проверяет: их сверить с poe2db вручную."""
import gzip
import json
import re
import sys
from pathlib import Path

PROJECT = Path(sys.argv[1]).resolve()
CHECK = '--check' in sys.argv[2:]
SRC = PROJECT / 'work' / 'site' / 'src' / 'emotions'
sys.path.insert(0, str(PROJECT / 'planner'))
import treegeo  # noqa: E402  описания свойств игры и перевод строки свойства на язык клиента

LADDER = ['DilutedLiquidIre', 'DilutedLiquidGuilt', 'DilutedLiquidGreed', 'LiquidParanoia', 'LiquidEnvy',
          'LiquidDisgust', 'LiquidDespair', 'ConcentratedLiquidFear', 'ConcentratedLiquidSuffering',
          'ConcentratedLiquidIsolation']
POTENT = ['PotentLiquidMelancholy', 'PotentLiquidFerocity', 'PotentLiquidContempt']
KINDS = [('ruby', 'Ruby', 'Time-Lost Ruby'), ('sapphire', 'Sapphire', 'Time-Lost Sapphire'),
         ('emerald', 'Emerald', 'Time-Lost Emerald'), ('diamond', 'Diamond', 'Time-Lost Diamond')]
# названия, которые страницы ставят в свой текст парой «местное (английское)»
BENCH = "Forgemaster's Bench"             # до 1.0 — Reforging Bench (заметки 1.0.0: «has been renamed»)
PLACES = ['The Withered Willow', BENCH, 'Distorted Amulet', 'Twisted Amulet', 'Loathsome Mire',
          'Raven-Touched Shard']
FROM_STRINGS = {BENCH: 'CraftingBenchThreeToOne'}  # название — строка игры по ключу, а не по английскому слову
ATLAS_NODES = {'fears': 'AtlasDeliriumNotable16'}        # «Я знаю твои детские страхи...»: с ним падают древние эмоции
STRINGS = {'title': 'PassiveSkillPopupOils', 'small': 'ModStatJewelAddToSmall', 'notable': 'ModStatJewelAddToNotable',
           'keyword': 'BlightCraftPassiveSkillFilterKeyword'}
RANGE = re.compile(r'\((\d+(?:\.\d+)?)—(\d+(?:\.\d+)?)\)')
# турецкий клиент пишет у названия предмета две формы: <if:possessive>{притяжательная}<else>{обычная} — на странице
# обычная (так же каталог, catalog/build.py plain_name)
POSSESSIVE = re.compile(r'<if:possessive>\{([^{}]*)\}<else>\{([^{}]*)\}')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def gz(path):
    return json.loads(gzip.decompress(Path(path).read_bytes()).decode('utf-8'))


def languages():
    """Языки программы в её порядке: английский, русский, дальше по коду (как build_site.program_languages)."""
    codes = [p.stem for p in sorted((PROJECT / 'planner' / 'lang').glob('*.json'))
             if p.stem != 'raw' and re.fullmatch(r'[a-z]{2,3}(-[A-Za-z]{2,4})?', p.stem)]
    return sorted(codes, key=lambda c: ({'en': 0, 'ru': 1}.get(c, 2), c))


def short_name(code, full, english):
    if code == 'th':
        return english.split()[-1]
    if code == 'ja':
        return full.split('液化した')[-1]
    words = full.split()
    word = words[0] if code in ('es', 'fr', 'pt') else words[-1]
    # в английском названии предмета и в немецком слово пишется с большой буквы; в остальных это обычное слово
    if code == 'tr':
        return word.replace('I', 'ı').replace('İ', 'i').lower()       # строчные I и İ у турецкого — ı и i
    return word if code in ('en', 'de') else word.lower()


def slug(name, taken):
    base = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'node'
    out, n = base, 2
    while out in taken:
        out, n = '%s-%d' % (base, n), n + 1
    taken.add(out)
    return out


def icon_key(art):
    """Имя файла картинки узла: имя рисунка игры строчными, без папки и расширения."""
    return 'n-' + re.sub(r'[^a-z0-9]+', '', Path(art).stem.lower())


def collect():
    ver = (PROJECT / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
    cat = PROJECT / 'catalog' / 'data' / ver
    sources = PROJECT / 'catalog' / 'sources' / (PROJECT / 'catalog' / 'sources' / 'current.txt').read_text(encoding='utf-8').strip()
    langs = languages()
    packs = {c: gz(cat / ('names-%s.json.gz' % c)) for c in langs if c != 'en'}
    layer = {c: load(cat / ('lang-%s.json' % c)) for c in langs}
    stats = {c: load(PROJECT / 'planner' / 'static' / ('treestats.json' if c == 'en' else 'treestats.%s.json' % c)) for c in langs}
    geo = load(PROJECT / 'planner' / 'static' / 'tree.json')
    ggg = load(PROJECT / 'treedata' / 'ggg' / 'data.json')['nodes']
    drops = load(cat / 'emotions.json')
    atlas = {n[0]: n[4] for n in load(PROJECT / 'planner' / 'static' / 'atlas.json')['nodes']}
    extra = load(SRC / 'names.json')
    table = load(SRC / 'jewels.json')
    strings = gz(sources / 'dat' / 'ClientStrings.json.gz')
    at = {rid: k for k, rid in enumerate(strings['columns']['Id'])}
    descs = treegeo.read_descriptions(sources)
    tr = {c: treegeo.desc_translator(descs, c) for c in langs if c != 'en'}
    # строка по самому английскому описанию: у описания нет блока языка клиента — клиент пишет её по-английски (так у
    # турецкого клиента игры 1.0); описания нет вовсе — стоп, как прежде
    tr_en = treegeo.desc_translator(descs, 'en')
    passive = gz(sources / 'dat' / 'PassiveSkills.json.gz')['columns']
    graph = {str(g): k for k, g in enumerate(passive['PassiveSkillGraphId'])}

    def node_name(code, skill):
        """Название узла в клиенте языка — из таблицы узлов игры; пробелы по краям (они есть в таблице) — прочь."""
        k, column = graph.get(skill), passive['Name'].get(code) or []
        got = column[k] if k is not None and k < len(column) else None
        return (got or layer[code]['anoint']['nodes'].get(skill) or '').strip()

    # названия предметов — из таблицы предметов игры: в общих названиях клиента (names-<язык>) у одного английского
    # слова бывает перевод из другой таблицы («Ruby» в тайском клиенте — «ทับทิม», а самоцвет там зовётся Ruby)
    base = gz(sources / 'dat' / 'BaseItemTypes.json.gz')['columns']['Name']
    items = {}
    for k, english in enumerate(base['en']):
        if isinstance(english, str) and english:
            items.setdefault(english, k)

    def local(code, english):
        """Название в клиенте языка: строка игры по ключу (FROM_STRINGS), предмет — из таблицы предметов, остальное — из
        общих названий клиента; чего там нет, клиент пишет по-английски."""
        if english in FROM_STRINGS:
            got = cs(code, FROM_STRINGS[english])
            if code == 'en' and got != english:
                raise SystemExit('строка игры %s — «%s», а не «%s»: название сменилось' % (FROM_STRINGS[english], got, english))
            return got or english
        if code == 'en':
            return english
        if english in items and isinstance(base.get(code), list) and base[code][items[english]]:
            return POSSESSIVE.sub(r'\2', base[code][items[english]])
        return packs[code]['names'].get(english) or (extra.get(english) or {}).get(code) or english

    def cs(code, rid):
        return treegeo.plain(strings['columns']['Text'][code][at[rid]]).strip()

    def stat(code, text):
        """Строка свойства на языке клиента; диапазон «(10—20)» переносится как число."""
        if code == 'en':
            return text
        ranges = RANGE.findall(text)
        got = tr[code](RANGE.sub(lambda m: m.group(1), text)) or tr_en(RANGE.sub(lambda m: m.group(1), text))
        if not got:
            raise SystemExit('нет описания свойства в файлах игры (%s): %s' % (code, text))
        out = ' '.join(got)
        for lo, hi in ranges:
            out, n = re.subn(r'(?<![\d.,(—])%s(?![\d.,—)])' % re.escape(lo), '(%s—%s)' % (lo, hi), out, count=1)
            if not n:
                raise SystemExit('число «%s» не нашлось в переводе (%s): %s -> %s' % (lo, code, text, out))
        return out

    # ---------- слова клиента ----------
    terms = {}
    for code in langs:
        prefix, suffix = local(code, 'Prefix'), local(code, 'Suffix')
        terms[code] = {
            'title': cs(code, STRINGS['title']).rstrip(':： ').strip(),
            'jewels': local(code, 'Jewels'),
            'prefix': prefix if code == 'de' else prefix.lower(), 'suffix': suffix if code == 'de' else suffix.lower(),
            'keyword': cs(code, STRINGS['keyword']),
            'kinds': {k: local(code, basic) for k, basic, _ in KINDS},
            'lost_kinds': {k: local(code, lost) for k, _, lost in KINDS},
            'names': dict({n: local(code, n) for n in PLACES + ['Strugglescream']},
                          **{'Raven-Touched': stat(code, 'Raven-Touched')}),
            'atlas': {k: (atlas[nid] if code == 'en' else packs[code]['nodes'].get(nid) or atlas[nid])
                      for k, nid in ATLAS_NODES.items()},
        }

    # ---------- эмоции: лестница, затем густые ----------
    full = {name.replace(' ', ''): name for name in drops}                 # id GGG -> английское название предмета
    emotions = []
    for gid in LADDER + POTENT:
        english = full[gid]
        level = drops[english]
        names = {c: local(c, english) for c in langs}
        emotions.append({'id': gid, 'key': english.split()[-1].lower(), 'en': english, 'level': level,
                         'tier': 0 if level < 65 else level - 64, 'potent': gid in POTENT, 'name': names,
                         'short': {c: short_name(c, names[c], english) for c in langs},
                         'ancient': {c: local(c, 'Ancient ' + english) for c in langs}})
    key_of = {e['id']: e['key'] for e in emotions}
    assert len(set(key_of.values())) == len(emotions)

    # ---------- узлы ----------
    order = geo['anoint']['emotions']
    nodes, taken = [], set()
    rows = sorted(geo['anoint']['nodes'].items(), key=lambda kv: (node_name('en', str(kv[1][0])), kv[0]))
    for nid, row in rows:
        skill, recipe = str(row[0]), row[1]
        english = node_name('en', skill) or (row[2] if len(row) > 2 else '')
        if not english:
            raise SystemExit('узел без названия в таблице игры: %s (номер %s)' % (nid, skill))
        art = (ggg.get(skill) or {}).get('icon') or ''
        lines = {c: stats[c].get(nid) or [] for c in langs}
        if not all(lines.values()):
            raise SystemExit('узел без строк: %s (%s)' % (english, nid))
        nodes.append({'slug': slug(english, taken), 'id': nid, 'skill': int(skill), 'icon': icon_key(art) if art else '',
                      'art': art, 'hidden': len(row) > 2, 'recipe': [key_of[order[i]] for i in recipe],
                      'name': {c: node_name(c, skill) or english for c in langs}, 'lines': lines})

    # ---------- самоцветы ----------
    leads = {table['small']: STRINGS['small'], table['notable']: STRINGS['notable']}

    def jewel_text(code, text):
        """[до, свойство, после]: у утерянных самоцветов свойство стоит внутри шаблона игры «…в радиусе также дают: {0}».
        Свойство в несколько строк (в 1.0 — «Upgrades Radius to Large» + «25% reduced Effect…»): по строке, через \\n."""
        if '\n' in text:
            return ['', '\n'.join(stat(code, part) for part in text.split('\n')), '']
        for lead, rid in leads.items():
            if text.startswith(lead):
                pre, _, post = cs(code, rid).partition('{0}')
                return [pre, stat(code, text[len(lead):]), post]
        return ['', stat(code, text), '']
    by_en = {e['en']: e['key'] for e in emotions}
    jewels = {}
    for part, prefix in (('basic', ''), ('lost', 'Ancient ')):
        out = []
        for e in emotions:
            rows = table[part][prefix + e['en']]
            out.append({'emotion': e['key'],
                        'rows': [{'kind': kind, 'pos': pos, 'text': {c: jewel_text(c, text) for c in langs}}
                                 for kind, pos, text in rows]})
        assert len(out) == len(table[part]) == len(by_en)
        jewels[part] = out

    return {'about': 'Данные раздела «Жидкие эмоции» одной версии игры: пишет work/site/tools/emotions/data.py из данных '
                     'проекта (дерево GGG, каталог, описания свойств игры, src/emotions/jewels.json). Руками не правится.',
            'version': ver, 'game': '.'.join(ver.split('.')[:3]), 'langs': langs, 'terms': terms, 'emotions': emotions,
            'nodes': nodes, 'jewels': jewels}


def changes(old, new):
    """Что изменилось против прежних данных раздела — строки для печати (пересчёт после правки игры)."""
    o, w = {n['id']: n for n in old['nodes']}, {n['id']: n for n in new['nodes']}
    kept = [i for i in w if i in o]
    out = ['против data-%s.json: рецептов %d -> %d; узлов новых %d, ушло %d; у оставшихся сменился рецепт %d, название %d, '
           'строки «Даёт» %d' % (old['version'], len(o), len(w), sum(i not in o for i in w), sum(i not in w for i in o),
                                 sum(o[i]['recipe'] != w[i]['recipe'] for i in kept),
                                 sum(o[i]['name']['en'] != w[i]['name']['en'] for i in kept),
                                 sum(o[i]['lines']['en'] != w[i]['lines']['en'] for i in kept))]
    if [(e['en'], e['level']) for e in old['emotions']] != [(e['en'], e['level']) for e in new['emotions']]:
        out.append('  эмоции или их уровни выпадения другие')
    if old['jewels'] != new['jewels']:
        out.append('  строки самоцветов другие (jewels.json или описания свойств игры)')
    if old['terms'] != new['terms']:
        out.append('  слова клиента другие: %s' % ', '.join(c for c in new['terms'] if old['terms'].get(c) != new['terms'][c]))
    return out


def main():
    data = collect()
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n'
    target = SRC / ('data-%s.json' % data['version'])
    same = target.is_file() and target.read_text(encoding='utf-8') == text
    # прежние данные — те, что называл current.txt до этого запуска (читаются до записи: имя файла может совпасть)
    current = SRC / 'current.txt'
    before = SRC / ('data-%s.json' % current.read_text(encoding='utf-8').strip()) if current.is_file() else None
    old = load(before) if before and before.is_file() else None
    plain = [n for n in data['nodes'] if not n['hidden']]
    icons = sorted({n['icon'] for n in data['nodes'] if n['icon']})
    print('игра %s · языков %d · эмоций %d · узлов дерева %d · только зачарованием %d · разных иконок %d · без иконки %d'
          % (data['version'], len(data['langs']), len(data['emotions']), len(plain), len(data['nodes']) - len(plain),
             len(icons), sum(1 for n in data['nodes'] if not n['icon'])))
    for code in data['langs']:
        print('  %-3s %s · %s' % (code, data['terms'][code]['title'], ' '.join(e['short'][code] for e in data['emotions'])))
    if old is not None:
        print('\n'.join(changes(old, data)))
    gone = sorted({n['icon'] for n in data['nodes'] if n['icon'] and not (SRC / 'pics' / (n['icon'] + '.webp')).is_file()})
    print('иконок узлов нет в src/emotions/pics: %d%s' % (len(gone), (' (%s) — список с адресами: fetch.py <проект>; скачать: '
                                                                      'fetch.py <проект> --yes, с согласия автора'
                                                                      % ' '.join(gone[:6])) if gone else ''))
    if CHECK:
        print('записанное %s' % ('совпадает' if same else 'ОТЛИЧАЕТСЯ: запустить без --check'))
        return 0 if same else 1
    if not same:
        target.write_text(text, encoding='utf-8', newline='\n')
    # прежние данные уходят только за новыми, прочитанными обратно, и после переключения current.txt: иначе сборка
    # осталась бы без файла, который он называет
    if target.read_text(encoding='utf-8') != text:
        raise SystemExit('%s: прочитанное обратно не совпадает с записанным — current.txt и прежние данные не тронуты'
                         % target.relative_to(PROJECT))
    current.write_text(data['version'] + '\n', encoding='utf-8', newline='\n')
    if current.read_text(encoding='utf-8').strip() != data['version']:
        raise SystemExit('current.txt: прочитанное обратно не совпадает с записанным — прежние данные не тронуты')
    print('%s: %d КБ%s' % (target.relative_to(PROJECT), len(text.encode('utf-8')) // 1024, '' if same else ' — записан'))
    for path in sorted(SRC.glob('data-*.json')):
        if path != target:
            path.unlink()
            print('убран прежний файл данных: %s' % path.relative_to(PROJECT))
    return 0


if __name__ == '__main__':
    sys.exit(main())
