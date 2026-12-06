# -*- coding: utf-8 -*-
"""Данные раздела «Уникальные предметы» одной версии игры → src/uniques/data-<версия>.json и current.txt.
Ничего не качает: всё берётся из файлов проекта.

    python -I -X utf8 work/site/tools/uniques/data.py <проект>

Откуда что:
  какие уникальные есть в игре, чем получаются (сферой, только сами, только с босса), их уровень —
      src/uniques/wiki-uniques-<дата>.txt (таблица вики; читается в браузере приложения, запрос — в README сайта);
  падает ли белой база оружия, брони и украшений — каталог игры (bases.json, поле drop); остальных видов
      (обереги, флаконы, плитки, самоцветы, реликвии) — src/uniques/wiki-bases-<дата>.txt;
  названия уникального и строки свойств на девяти языках — src/uniques/poe2db.json (пишет fetch.py);
  названия баз, классов предметов, Сферы удачи и предзнаменований — языковые слои каталога (таблицы игры);
  имена боссов и мест — пакеты названий каталога; источники — src/uniques/sources.json.
Чего нет ни в одном источнике, остаётся видимым пробелом: предмет стоит в таблице без строк свойств."""
import gzip
import json
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
SRC = ROOT / 'work' / 'site' / 'src' / 'uniques'
LANGS = ['en', 'ru', 'de', 'es', 'fr', 'ja', 'ko', 'pt', 'th']
# вид предмета (кнопки страницы) по классу игры; порядок классов — порядок строк внутри вида
CLASSES = [('weapon', ['Wand', 'Sceptre', 'Staff', 'Warstaff', 'Bow', 'Crossbow', 'Spear', 'One Hand Mace', 'Two Hand Mace', 'Talisman',
                       'One Hand Sword', 'Two Hand Sword', 'One Hand Axe', 'Two Hand Axe', 'Dagger', 'Claw', 'Flail', 'TrapTool']),
           ('offhand', ['Shield', 'Buckler', 'Focus', 'Quiver']),
           ('armour', ['Helmet', 'Body Armour', 'Gloves', 'Boots']),
           ('amulet', ['Amulet']), ('ring', ['Ring']), ('belt', ['Belt']),
           ('flask', ['LifeFlask', 'ManaFlask', 'UtilityFlask']),
           ('jewel', ['Jewel']),
           ('other', ['TowerAugmentation', 'Relic'])]
KIND_OF = {cls: kind for kind, classes in CLASSES for cls in classes}
CLASS_RANK = {cls: n for n, cls in enumerate(c for _, classes in CLASSES for c in classes)}
RELICS = {'SmallRelic', 'MediumRelic', 'LargeRelic', 'SanctumSpecialRelic'}


def plain(word):
    return re.sub(r'[^a-z0-9]', '', word.lower().replace('ö', 'o'))


def slug(english):
    return re.sub(r'[^a-z0-9]+', '-', english.lower().replace('ö', 'o').replace("'", '')).strip('-')


def newest(pattern):
    found = sorted(SRC.glob(pattern))
    if not found:
        raise SystemExit('нет файла %s в %s' % (pattern, SRC))
    return found[-1]


def read_wiki():
    path = newest('wiki-uniques-*.txt')
    rows, seen = [], set()
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        name, tail, level, restricted, enabled, release, removal, in_game, text = line.split('|', 8)
        if (name, tail) in seen:
            continue
        seen.add((name, tail))
        rows.append({'en': name, 'tail': tail, 'level': int(level) if level else None, 'restricted': restricted == '1',
                     'live': in_game == '1' and enabled == '1' and not removal and release != '1.0.0', 'text': text})
    return path.stem.split('wiki-uniques-')[1], rows


def read_wiki_bases():
    flags = {}
    for line in newest('wiki-bases-*.txt').read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        tail, enabled, restricted, level, name, text = line.split('|', 5)
        flags[tail] = {'white': enabled == '1', 'level': int(level) if level else 1, 'en': name}
    return flags


class Game:
    """Каталог игры: базы, названия на языках клиента, пакеты названий."""

    def __init__(self):
        cat = ROOT / 'catalog' / 'data'
        self.version = (cat / 'current.txt').read_text(encoding='utf-8').strip()
        folder = cat / self.version
        load = lambda name: json.loads((folder / name).read_text(encoding='utf-8'))
        self.uniques = load('uniques.json')
        self.bases = load('bases.json')
        self.by_tail = {}
        for key, rec in self.bases.items():
            self.by_tail.setdefault(key.rsplit('/', 1)[-1], (key, rec))
        self.layer = {lang: load('lang-%s.json' % lang) for lang in LANGS}
        self.pack = {lang: json.load(gzip.open(folder / ('names-%s.json.gz' % lang), 'rt', encoding='utf-8'))['names']
                     for lang in LANGS if lang != 'en'}
        # базы, которых нет в каталоге (обереги, флаконы, самоцветы, плитки, реликвии), — из сырой таблицы игры
        # catalog/sources/<версия>/base_items.json. В открытом репозитории её нет: там читается выжимка
        # src/uniques/bases-extra.json — те же записи только для нужных разделу баз (пишет main, когда таблица на месте)
        sources = ROOT / 'catalog' / 'sources'
        self.items, self.raw = {}, (sources / 'current.txt').is_file()
        if self.raw:
            items = json.loads((sources / (sources / 'current.txt').read_text(encoding='utf-8').strip() / 'base_items.json').read_text(encoding='utf-8'))
            for key, rec in items.items():
                self.items.setdefault(key.rsplit('/', 1)[-1], (key, rec))
        elif (SRC / 'bases-extra.json').is_file():
            for tail, (key, rec) in json.loads((SRC / 'bases-extra.json').read_text(encoding='utf-8'))['bases'].items():
                self.items[tail] = (key, rec)
        self.asked = set()
        self.local_unique = {}
        for lang in LANGS:
            table = {}
            for local, english in (self.layer[lang].get('uniques') or {}).items():
                for one in english if isinstance(english, list) else [english]:
                    table.setdefault(one, local)
            self.local_unique[lang] = table

    def base_name(self, lang, english):
        """Название предмета на языке клиента: слой каталога (базы оружия, брони, украшений), иначе пакет названий
        (валюта, обереги, флаконы, плитки, реликвии); нет ни там, ни там — клиент пишет по-английски."""
        if lang == 'en':
            return english
        return (self.layer[lang].get('bases') or {}).get(english) or self.pack[lang].get(english) or english

    def name(self, lang, english):
        """Название игры на языке: пакет названий каталога, для английского — как есть."""
        if lang == 'en':
            return english
        return self.pack[lang].get(english) or self.base_name(lang, english)

    def class_word(self, lang, cls):
        layer = self.layer[lang]
        for local, cid in (layer.get('classes') or {}).items():
            if cid == cls:
                return local
        return (layer.get('classNames') or {}).get(cls) or ''

    def base(self, tail, wiki_bases):
        """База по хвосту её пути в игре (или «?класс:название» — по названию)."""
        if tail.startswith('?'):
            wanted = tail.split(':', 1)[1]
            tail = next((t for t, (_, rec) in self.by_tail.items() if rec['name'] == wanted), None) or \
                next((t for t, (_, rec) in self.items.items() if rec.get('name') == wanted), None)
            if tail is None:
                return None
        if tail not in self.by_tail and tail in self.items:
            self.asked.add(tail)
        if tail in self.by_tail:
            key, rec = self.by_tail[tail]
            return {'key': key, 'en': rec['name'], 'cls': rec['class'], 'level': rec.get('level') or 1, 'white': rec.get('drop') == 'n',
                    'icon': rec.get('icon') or '', 'art': rec.get('art') or '', 'known': rec.get('drop') in ('n', 'd', 'r')}
        if tail in self.items:
            key, rec = self.items[tail]
            art = ((rec.get('visual_identity') or {}).get('dds_file') or '').replace('.dds', '')
            flag = wiki_bases.get(tail)
            cls = rec.get('item_class') or ''
            return {'key': key.replace('Metadata/Items/', ''), 'en': rec.get('name') or '', 'cls': 'Relic' if cls in RELICS else cls,
                    'level': (flag or {}).get('level') or rec.get('drop_level') or 1, 'white': bool(flag and flag['white']),
                    'icon': 'art-' + art.rsplit('/', 1)[-1].lower() if art else '', 'art': art, 'known': flag is not None}
        return None


HIDDEN = re.compile(r'[(]Hidden[)]|^local ')
RANDOM = re.compile(r'\[[^\]]*\]|^Random [0-9]')


def broken(text, pattern, glue=' '):
    """Свойство игры в несколько строк: где начинается новое предложение — отдельные строки, где игра просто
    перенесла строку посреди предложения — одна. Решает английская карточка (pattern): следующая часть со строчной
    буквы — продолжение."""
    parts = text.split('\n')
    if len(parts) == 1:
        return parts
    guide = pattern.split('\n') if pattern and pattern.count('\n') == len(parts) - 1 else parts
    out = [parts[0]]
    for part, like in zip(parts[1:], guide[1:]):
        if like[:1].islower():
            out[-1] = out[-1] + glue + part
        else:
            out.append(part)
    return out


def split_lines(card, en_card=None, glue=' '):
    """Строки карточки: [свойства самой базы], [что добавляет уникальный], есть ли случайные свойства.
    Умение без уровня в строке даёт база («Дарует умение: Перелив энергии»), с уровнем — сам уникальный.
    Служебные строки poe2db — не текст игры — не берутся: «(Hidden)» молча, а заглушка случайного свойства
    («[Custom Desecrated prefix]», «Random 3 Unique Ring Modifiers») оставляет отметку: часть свойств случайна.
    Отметка «Осквернено» — последняя строка предмета."""
    own, lines, random = [], [], False
    like = en_card if en_card and len(en_card['implicit']) == len(card['implicit']) and len(en_card['lines']) == len(card['lines']) else None
    for n, (text, skill) in enumerate(card['implicit']):
        if HIDDEN.search(text):
            continue
        if RANDOM.search(text):
            random = True
            continue
        for one in broken(text, like['implicit'][n][0] if like else '', glue):
            (lines if skill and re.search('[0-9]', one) else own).append(one)
    for n, text in enumerate(card['lines']):
        if HIDDEN.search(text):
            continue
        if RANDOM.search(text):
            random = True
            continue
        for one in broken(text, like['lines'][n] if like else '', glue):
            if one not in lines:
                lines.append(one)
    if card.get('corrupted'):
        lines.append(card['corrupted'])
    return own, lines, random


def main():
    game = Game()
    wiki_date, wiki = read_wiki()
    wiki_bases = read_wiki_bases()
    fetched = json.loads((SRC / 'poe2db.json').read_text(encoding='utf-8'))
    cards = {lang: {c['page']: c for c in fetched['langs'][lang]} for lang in LANGS}
    page_of = {c['name']: c['page'] for c in fetched['langs']['en']}
    by_plain = {}
    for lang in LANGS:
        for page in cards[lang]:
            by_plain.setdefault(plain(page), page)
    sources = json.loads((SRC / 'sources.json').read_text(encoding='utf-8'))['sources']
    source_of = {text: s['key'] for s in sources for text in s['match']}
    icons, own_pics = ROOT / 'planner' / 'static' / 'icons', SRC / 'orig'     # откуда fetch.py shrink берёт картинки
    on_disk = lambda name: bool(name) and ((own_pics / (name + '.webp')).is_file() or (icons / (name + '.webp')).is_file())

    live = [w for w in wiki if w['live']]
    names = []
    for w in live:
        if w['en'] not in names:
            names.append(w['en'])
    notes, uniques, bases, need_pics = [], [], {}, {}
    for name in names:
        rows = [w for w in live if w['en'] == name]
        page = page_of.get(name) or by_plain.get(plain(name))
        en_card = cards['en'].get(page) if page else None
        row = rows[0]
        if len({r['tail'] for r in rows}) > 1 and en_card:
            # один предмет на нескольких базах: показана та, что на карточке
            row = next((r for r in rows if (game.base(r['tail'], wiki_bases) or {}).get('en') == en_card['base']), rows[0])
        if len({r['restricted'] for r in rows}) > 1:
            notes.append('варианты «%s» получаются по-разному — взят первый' % name)
        base = game.base(row['tail'], wiki_bases)
        if base is None:
            notes.append('нет базы %s у «%s» — предмет пропущен' % (row['tail'], name))
            continue
        if not base['known'] and not row['restricted']:
            notes.append('про базу «%s» («%s») неизвестно, падает ли она белой — считается, что нет' % (base['en'], name))
        if base['cls'] not in KIND_OF:
            notes.append('класс %s («%s») не разложен по видам — предмет пропущен' % (base['cls'], name))
            continue
        if row['restricted']:
            source = source_of.get(row['text'])
            if not source:
                raise SystemExit('нет источника в sources.json для строки вики: %s — %s' % (name, row['text']))
            way = 'source'
        else:
            source, way = None, 'orb' if base['white'] else 'drop'
        local, lines, own, random = {}, {}, {}, False
        for lang in LANGS:
            card = cards[lang].get(page) if page else None
            listed = game.local_unique[lang].get(name)
            local[lang] = name if lang == 'en' else (card['name'] if card else listed or name)
            if card:
                own[lang], lines[lang], some = split_lines(card, en_card, '' if lang in ('ja', 'th') else ' ')
                random = random or some
                if not lines[lang] and not own[lang] and not some:
                    lines[lang] = None                     # на карточке одни скрытые строки — пробел, как и без карточки
            else:
                lines[lang] = None
        mine = game.uniques.get(name) or {}
        icon = mine.get('icon') or ''
        art = (en_card or next((cards[l][page] for l in LANGS if page and page in cards[l]), None) or {}).get('art') or mine.get('art') or ''
        if not icon and art:
            icon = 'uniq-' + art.rsplit('/', 1)[-1].lower()
        if not icon and all(lines[l] is None for l in LANGS):
            # ни картинки, ни строк ни на одном языке: о предмете известно одно название — на страницу он не идёт
            notes.append('«%s» пропущен: нет ни картинки, ни строк свойств (%s)' % (name, row['text'] or 'сферой удачи'))
            continue
        key = base['key']
        if way != 'source':
            record = bases.setdefault(key, {'en': base['en'], 'name': {l: game.base_name(l, base['en']) for l in LANGS}, 'cls': base['cls'],
                                            'kind': KIND_OF[base['cls']], 'level': base['level'], 'white': base['white'],
                                            'icon': base['icon'], 'own': {}})
            if base['icon'] and base['art']:
                need_pics[base['icon']] = base['art']
        if way == 'orb':
            # свойства самой базы стоят у белого предмета — один раз на все уникальные, которые из него выходят
            for lang in LANGS:
                if lang in own and lang not in record['own']:
                    record['own'][lang] = own[lang]
                elif lang in own and record['own'][lang] != own[lang]:
                    notes.append('свойства базы «%s» у «%s» другие (%s) — оставлены первые' % (base['en'], name, lang))
        else:
            # белой такой базы у игрока не бывает (или она названа под предметом босса): её свойства — в строках предмета
            for lang in LANGS:
                if lines[lang] is not None:
                    lines[lang] = own[lang] + lines[lang]
        if icon and art:
            need_pics[icon] = art                           # у какой картинки какой путь в игре: по нему её качает fetch.py
        uniques.append({'en': name, 'slug': slug(name), 'name': local, 'icon': icon, 'base': key, 'base_en': base['en'],
                        'base_name': {l: game.base_name(l, base['en']) for l in LANGS}, 'cls': base['cls'], 'kind': KIND_OF[base['cls']],
                        'rank': CLASS_RANK[base['cls']], 'way': way, 'source': source, 'level': row['level'], 'random': random, 'lines': lines})
    for record in bases.values():
        for lang in LANGS:
            record['own'].setdefault(lang, [])

    # источники: имена и места — из данных игры
    def named(lang, english, quiet=False):
        hit = next((u for u in uniques if u['en'] == english), None)
        if hit:
            return hit['name'][lang]
        local = game.name(lang, english)
        if local == english and lang != 'en' and not quiet:
            missing.setdefault(english, []).append(lang)
        return local
    missing, used, out_sources = {}, {u['source'] for u in uniques if u['source']}, []
    for s in sources:
        if s['key'] not in used:
            continue
        english = s.get('boss') or s.get('name') or ''
        rec = {'key': s['key'], 'page': s.get('page') or '', 'en': english, 'name_key': s.get('name_key') or '', 'how': s.get('how') or '',
               'name': {l: named(l, english) for l in LANGS} if english else None,
               'also_en': s.get('also') or '', 'also': {l: named(l, s['also']) for l in LANGS} if s.get('also') else None,
               'place_en': s.get('place') or '', 'place': {l: named(l, s['place']) for l in LANGS} if s.get('place') else None,
               'note': {l: named(l, s['note']) for l in LANGS} if s.get('note') else None,
               'with': {k: {l: named(l, v) for l in LANGS} for k, v in (s.get('with') or {}).items()},
               'with_en': dict(s.get('with') or {})}
        out_sources.append(rec)

    terms = {}
    for lang in LANGS:
        terms[lang] = {'orb': game.base_name(lang, 'Orb of Chance'), 'omen_chance': game.base_name(lang, 'Omen of Chance'),
                       'omen_ancients': game.base_name(lang, 'Omen of the Ancients'),
                       'classes': {cls: game.class_word(lang, cls) for cls in KIND_OF},
                       'ritual': ''}
    order = {kind: n for n, (kind, _) in enumerate(CLASSES)}
    uniques.sort(key=lambda u: (order[u['kind']], u['rank'], u['en'].lower()))
    data = {'about': 'Уникальные предметы Path of Exile 2: чем получаются, из какой базы, что дают — на языках клиента. Пишет '
                     'work/site/tools/uniques/data.py; руками не править.',
            'version': game.version, 'game': '.'.join(game.version.split('.')[:3]), 'wiki': wiki_date, 'poe2db': fetched['read'],
            'langs': LANGS, 'kinds': [kind for kind, _ in CLASSES], 'terms': terms, 'bases': bases, 'uniques': uniques,
            'sources': out_sources}
    text = json.dumps(data, ensure_ascii=False, indent=1)
    (SRC / ('data-%s.json' % game.version)).write_text(text, encoding='utf-8', newline='\n')
    (SRC / 'current.txt').write_text(game.version + '\n', encoding='utf-8', newline='\n')
    for name, art in (('orb-of-chance', 'Art/2DItems/Currency/CurrencyUpgradeToUnique'),
                      ('omen-of-chance', 'Art/2DItems/Currency/Omens/OmenOnChanceNotDestroy'),
                      ('omen-of-the-ancients', 'Art/2DItems/Currency/Omens/OmenOnChanceAncientOrb')):
        need_pics[name] = art                               # три картинки схемы
    lack = {name: art for name, art in need_pics.items() if not on_disk(name)}
    (SRC / 'pics-needed.json').write_text(json.dumps(need_pics, ensure_ascii=False, indent=1, sort_keys=True), encoding='utf-8', newline='\n')
    if game.raw:
        extra = {tail: [game.items[tail][0], {k: game.items[tail][1].get(k) for k in ('name', 'item_class', 'drop_level', 'visual_identity')}]
                 for tail in sorted(game.asked)}
        (SRC / 'bases-extra.json').write_text(json.dumps(
            {'about': 'Базы вне каталога игры, на которых стоят уникальные предметы: выжимка из catalog/sources/<версия>/base_items.json '
                      '(в открытый репозиторий сырая таблица не идёт). Пишет data.py; руками не править.',
             'version': game.version, 'bases': extra}, ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')

    ways = {w: sum(u['way'] == w for u in uniques) for w in ('orb', 'drop', 'source')}
    white = [b for b in bases.values() if b['white']]
    several = sum(sum(u['base'] == key and u['way'] == 'orb' for u in uniques) > 1 for key, b in bases.items() if b['white'])
    print('версия игры %s · вики %s · poe2db %s' % (game.version, wiki_date, fetched['read']))
    print('предметов %d: сферой %d (белых предметов %d, с несколькими уникальными %d), только готовыми %d, с боссов и из механик %d (источников %d)'
          % (len(uniques), ways['orb'], len(white), several, ways['drop'], ways['source'], len(out_sources)))
    for lang in LANGS:
        gaps = [u['en'] for u in uniques if u['lines'][lang] is None]
        same = sum(1 for u in uniques if lang != 'en' and u['lines'][lang] and u['lines']['en'] for a, b in zip(u['lines'][lang], u['lines']['en']) if a == b)
        named_en = sum(1 for u in uniques if lang != 'en' and u['name'][lang] == u['en'])
        print('  %s: без строк свойств %d%s · строк как в английском %d · названий как в английском %d'
              % (lang, len(gaps), ' (%s)' % ', '.join(gaps[:4]) if lang == 'en' and gaps else '', same, named_en))
    if missing:
        print('имён источников нет в данных игры (останутся английскими): %s'
              % '; '.join('%s — %s' % (k, ','.join(v)) for k, v in sorted(missing.items())))
    print('картинок нужно докачать: %d%s' % (len(lack), ' — ' + ', '.join(sorted(lack)[:8]) if lack else ''))
    for line in notes:
        print('  ! ' + line)
    print('записано: %s (%d байт)' % (SRC / ('data-%s.json' % game.version), len(text.encode('utf-8'))))


if __name__ == '__main__':
    main()
