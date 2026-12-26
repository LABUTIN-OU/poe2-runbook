# -*- coding: utf-8 -*-
"""Данные раздела «Уникальные предметы» одной версии игры → src/uniques/data-<версия>.json и current.txt.
Ничего не качает: всё берётся из файлов проекта.

    python -I -X utf8 work/site/tools/uniques/data.py <проект>

Откуда что:
  какие уникальные есть в игре, чем получаются (сферой, только сами, только с босса), их уровень —
      src/uniques/wiki-uniques-<дата>.txt (таблица вики; читается в браузере приложения, запрос — в README сайта);
  база уникального — та, что называет сама игра (каталог: uniques.json, base); не назвала — по вики, нет и там — с карточки;
  падает ли белой база оружия, брони и украшений — каталог игры (bases.json, поле drop); остальных видов
      (обереги, флаконы, плитки, самоцветы, реликвии) — src/uniques/wiki-bases-<дата>.txt;
  названия уникального и строки свойств на десяти языках — src/uniques/poe2db.json (пишет fetch.py); название, как
      его пишет игра (английское и на языках клиента), и список уникальных игры — src/uniques/game-names.json (пишет
      names.py из таблиц игры): уникальный игры, которого в таблице вики нет, стоит с пробелом «источник пока не записан»;
  названия баз, классов предметов, Сферы удачи и предзнаменований — языковые слои каталога (таблицы игры);
  имена боссов и мест — пакеты названий каталога; источники — src/uniques/sources.json.
Чего нет ни в одном источнике, остаётся видимым пробелом: предмет стоит в таблице без строк свойств.
Прежнее убирается само, когда новый файл данных записан и прочитан обратно тем же: файлы данных другой версии игры
(страницы берут данные по current.txt) и файлы вики старше самых новых (данные собираются по самым новым); убранное
называется строкой вывода."""
import gzip
import json
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
SRC = ROOT / 'work' / 'site' / 'src' / 'uniques'
LANGS = ['en', 'ru', 'de', 'es', 'fr', 'ja', 'ko', 'pt', 'th', 'tr']
# вид предмета (кнопки страницы) по классу игры; порядок классов — порядок строк внутри вида
CLASSES = [('weapon', ['Wand', 'Sceptre', 'Staff', 'Warstaff', 'Bow', 'Crossbow', 'Spear', 'One Hand Mace', 'Two Hand Mace', 'Talisman',
                       'One Hand Sword', 'Two Hand Sword', 'One Hand Axe', 'Two Hand Axe', 'Dagger', 'Claw', 'Flail', 'TrapTool']),
           # щиты: в 0.5.5 один класс Shield, с 1.0 — три (ростовые, тарджеты, гербовые); старый остаётся для данных 0.5.5
           ('offhand', ['Shield', 'TowerShield', 'Targe', 'CrestShield', 'Buckler', 'Focus', 'Quiver']),
           ('armour', ['Helmet', 'Body Armour', 'Gloves', 'Boots']),
           ('amulet', ['Amulet']), ('ring', ['Ring']), ('belt', ['Belt']),
           ('flask', ['LifeFlask', 'ManaFlask', 'UtilityFlask']),
           ('jewel', ['Jewel']),
           ('other', ['TowerAugmentation', 'Relic'])]
KIND_OF = {cls: kind for kind, classes in CLASSES for cls in classes}
CLASS_RANK = {cls: n for n, cls in enumerate(c for _, classes in CLASSES for c in classes)}
RELICS = {'SmallRelic', 'MediumRelic', 'LargeRelic', 'SanctumSpecialRelic'}
# вкладка тайника игры → класс, по которому ставится вид и порядок, когда база уникального неизвестна (нет ни строки вики,
# ни карточки poe2db): одноручный и двуручный различить нельзя — берётся первый класс вкладки, слова поиска не ставятся
STASH_CLASS = {'Sword': 'One Hand Sword', 'Mace': 'One Hand Mace', 'Axe': 'One Hand Axe', 'Shield': 'TowerShield', 'Focii': 'Focus',
               'Charm': 'UtilityFlask', 'Flask': 'LifeFlask'}


def plain(word):
    return re.sub(r'[^a-z0-9]', '', word.lower().replace('ö', 'o'))


def slug(english):
    return re.sub(r'[^a-z0-9]+', '-', english.lower().replace('ö', 'o').replace("'", '')).strip('-')


def newest(pattern):
    found = sorted(SRC.glob(pattern))
    if not found:
        raise SystemExit('нет файла %s в %s' % (pattern, SRC))
    return found[-1]


def drop_previous(path, text, version):
    """Убрать прежние файлы раздела, которых больше никто не читает: файлы данных другой версии игры и файлы вики старше
    самых новых. Только когда новый файл данных и current.txt прочитаны обратно тем же, что записано."""
    back = path.read_text(encoding='utf-8')
    if back != text or json.loads(back).get('version') != version or \
            (SRC / 'current.txt').read_text(encoding='utf-8').strip() != version:
        raise SystemExit('%s или current.txt не прочитались обратно тем же — прежние файлы не убраны' % path.name)
    gone = [p for p in sorted(SRC.glob('data-*.json')) if p != path]
    for kind in ('uniques', 'bases'):
        used = newest('wiki-%s-*.txt' % kind)
        gone += [p for p in sorted(SRC.glob('wiki-%s-*.txt' % kind))
                 if re.fullmatch(r'wiki-%s-\d{4}-\d{2}-\d{2}\.txt' % kind, p.name) and p.name < used.name]
    for p in gone:
        p.unlink()
    if gone:
        print('убраны прежние файлы раздела: ' + ', '.join(p.name for p in gone))


def numbers(version):
    """Первые три числа версии игры: «0.1.0e» → (0, 1, 0), «1.0.0.2-early» → (1, 0, 0)."""
    found = [int(x) for x in re.findall(r'\d+', version or '')[:3]]
    return tuple(found + [0] * (3 - len(found)))


def read_wiki():
    """Строки таблицы вики. Предмет в игре, если вики так пишет, он падает, не убран и вышел не позже версии игры, по
    данным которой собирается раздел (вики заранее заводит предметы следующей версии)."""
    path = newest('wiki-uniques-*.txt')
    game = numbers((ROOT / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip())
    rows, seen = [], set()
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        name, tail, level, restricted, enabled, release, removal, in_game, text = line.split('|', 8)
        if (name, tail) in seen:
            continue
        seen.add((name, tail))
        rows.append({'en': name, 'tail': tail, 'level': int(level) if level else None, 'restricted': restricted == '1',
                     'live': in_game == '1' and enabled == '1' and not removal and (not release or numbers(release) <= game),
                     'text': text})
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

    def base_name(self, lang, english, key=None):
        """Название предмета на языке клиента: слой каталога (базы оружия, брони, украшений), иначе пакет названий
        (валюта, обереги, флаконы, плитки, реликвии); нет ни там, ни там — клиент пишет по-английски. key — запись базы:
        у записей с одним английским названием имя бывает своё («Скипетр святыни» под «Дланью Спящего» и «Храмовый
        скипетр», который падает, — basesOther слоя), и на предмете стоит имя его записи."""
        if lang == 'en':
            return english
        own = next((x for x, ids in ((self.layer[lang].get('basesOther') or {}).get(english) or {}).items() if key in ids), None)
        return own or (self.layer[lang].get('bases') or {}).get(english) or self.pack[lang].get(english) or english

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
        cat = self.by_tail.get(tail)
        if cat and cat[1].get('drop') not in ('n', 'd', 'r') and tail in self.items:
            # база каталога без отметки выпадения («-»: флаконы и обереги в каталоге с 1.0.0.22) — как база вне
            # каталога: белой ли она падает, знает сырая таблица игры (или её выжимка bases-extra.json)
            cat = None
        if cat is None and tail in self.items:
            self.asked.add(tail)
        if cat:
            key, rec = cat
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

    def said_base(self, english, wiki_bases):
        """База, которую у уникального называет сама игра (каталог: uniques[имя].base — запись базы), как base(); не называет — None."""
        path = (self.uniques.get(english) or {}).get('base')
        return self.base(path.rsplit('/', 1)[-1], wiki_bases) if path else None

    def unique_base(self, english):
        """База уникального в каталоге программы (английское название) — для тех, у кого её не назвали ни вики, ни карточка
        poe2db: каталог знает её и из ручной таблицы с источниками (catalog/extra/uniques.json). Не знает — ''."""
        return ((self.uniques.get(english) or {}).get('bases') or [''])[0]


class Names:
    """Названия уникальных, как их пишет игра: src/uniques/game-names.json (пишет names.py из таблиц игры). Нет файла —
    названия берутся из карточек poe2db, как до 1.0. Вики иногда пишет название иначе: старое внутреннее слово игры
    («Horns of Bynden») находится само, опечатка («Vow of Noama») — по таблице wiki_names в sources.json."""

    def __init__(self, fixes):
        path = SRC / 'game-names.json'
        self.known = json.loads(path.read_text(encoding='utf-8'))['uniques'] if path.is_file() else {}
        self.by_text = {rec['text']: english for english, rec in self.known.items()}
        self.fixes = fixes

    def of(self, wiki_name):
        """Название в игре для названия вики; None — такого уникального в игре нет."""
        if not self.known:
            return wiki_name
        wiki_name = self.fixes.get(wiki_name, wiki_name)
        return wiki_name if wiki_name in self.known else self.by_text.get(wiki_name)

    def local(self, lang, english):
        return ((self.known.get(english) or {}).get('names') or {}).get(lang)

    def unlisted(self, wiki):
        """Уникальные из вкладки тайника игры или только с карточкой poe2db (card), которых в таблице вики нет ни одной
        строкой (даже убранной)."""
        listed = {self.of(w['en']) for w in wiki}
        return [english for english, rec in self.known.items() if (rec['stash'] or rec.get('card')) and english not in listed]


HIDDEN = re.compile(r'[(]Hidden[)]|^local ')
RANDOM = re.compile(r'\[[^\]]*\]|^Random [0-9]|(?<![A-Za-z])Passive Skill(?![A-Za-z])')


def broken(text, pattern, glue=' ', joined=()):
    """Свойство игры в несколько строк: где начинается новое предложение — отдельные строки, где игра просто
    перенесла строку посреди предложения — одна. Продолжение — часть, которая на английской карточке (pattern) начинается
    со строчной буквы, или номер которой в joined: так решила карточка другого языка (см. continuations)."""
    parts = text.split('\n')
    if len(parts) == 1:
        return parts
    guide = pattern.split('\n') if pattern and pattern.count('\n') == len(parts) - 1 else parts
    out = [parts[0]]
    for k, (part, like) in enumerate(zip(parts[1:], guide[1:]), 1):
        if like[:1].islower() or k in joined:
            out[-1] = out[-1] + glue + part
        else:
            out.append(part)
    return out


def continuations(cards):
    """{страница: {(поле, номер свойства, номер части)}} — разрывы строки внутри свойства, за которыми идёт продолжение
    того же предложения. Английская карточка пишет ключевые слова с заглавной («…from a nearby\nMinion to deal…»), и
    по ней одной продолжение не видно; решает любая карточка, где часть после разрыва начинается со строчной буквы
    («…максимума здоровья\nу ближайшего приспешника…»), — и для всех языков сразу."""
    out = {}
    for page, en in cards['en'].items():
        marks = set()
        for lang in LANGS:
            card = cards[lang].get(page)
            if not card or len(card['implicit']) != len(en['implicit']) or len(card['lines']) != len(en['lines']):
                continue
            for field, texts, guide in (('implicit', [x[0] for x in card['implicit']], [x[0] for x in en['implicit']]),
                                        ('lines', card['lines'], en['lines'])):
                for n, (text, like) in enumerate(zip(texts, guide)):
                    parts = text.split('\n')
                    if len(parts) > 1 and len(parts) == like.count('\n') + 1:
                        marks.update((field, n, k) for k, part in enumerate(parts[1:], 1) if part[:1].islower())
        out[page] = marks
    return out


def split_lines(card, en_card=None, glue=' ', marks=()):
    """Строки карточки: [свойства самой базы], [что добавляет уникальный], есть ли случайные свойства.
    Умение без уровня в строке даёт база («Дарует умение: Перелив энергии»), с уровнем — сам уникальный.
    Служебные строки poe2db — не текст игры — не берутся: «(Hidden)» молча, а заглушка случайного свойства
    («[Custom Desecrated prefix]», «Random 3 Unique Ring Modifiers», «Allocates Passive Skill» — на всех языках
    по-английски на месте случайного узла дерева) оставляет отметку: часть свойств случайна.
    Отметка «Осквернено» — последняя строка предмета."""
    own, lines, random = [], [], False
    like = en_card if en_card and len(en_card['implicit']) == len(card['implicit']) and len(en_card['lines']) == len(card['lines']) else None
    for n, (text, skill) in enumerate(card['implicit']):
        if HIDDEN.search(text):
            continue
        if RANDOM.search(text):
            random = True
            continue
        for one in broken(text, like['implicit'][n][0] if like else '', glue, {k for f, m, k in marks if f == 'implicit' and m == n}):
            (lines if skill and re.search('[0-9]', one) else own).append(one)
    for n, text in enumerate(card['lines']):
        if HIDDEN.search(text):
            continue
        if RANDOM.search(text):
            random = True
            continue
        for one in broken(text, like['lines'][n] if like else '', glue, {k for f, m, k in marks if f == 'lines' and m == n}):
            if one not in lines:
                lines.append(one)
    if card.get('corrupted'):
        lines.append(card['corrupted'])
    return own, lines, random


def own_lines_of_bases(cards, joins):
    """{английское название базы: {язык: строки самой базы}} — с карточек poe2db: у всех уникальных на одной базе эти
    строки одни и те же, берутся с первой карточки."""
    out = {}
    for page, en_card in cards['en'].items():
        if not en_card.get('base') or en_card['base'] in out:
            continue
        out[en_card['base']] = {lang: split_lines(cards[lang][page], en_card, '' if lang in ('ja', 'th') else ' ', joins.get(page, ()))[0]
                                for lang in LANGS if page in cards[lang]}
    return out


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
    sources_file = json.loads((SRC / 'sources.json').read_text(encoding='utf-8'))
    sources = sources_file['sources']
    source_of = {text: s['key'] for s in sources for text in s['match']}
    names_of = Names(sources_file.get('wiki_names') or {})
    icons, own_pics = ROOT / 'planner' / 'static' / 'icons', SRC / 'orig'     # откуда fetch.py shrink берёт картинки
    on_disk = lambda name: bool(name) and ((own_pics / (name + '.webp')).is_file() or (icons / (name + '.webp')).is_file())
    # картинка известна, если файл есть: скачанный, программы или уже уменьшенный для страницы (в открытом репозитории
    # есть только он). У трёх уникальных 1.0 игра называет рисунок, которого нет ни в клиенте, ни на сервере poe2db
    has_pic = lambda name: on_disk(name) or (bool(name) and (SRC / 'pics' / (name + '.webp')).is_file())

    live = [w for w in wiki if w['live']]
    names = []
    for w in live:
        if w['en'] not in names:
            names.append(w['en'])
    notes, uniques, bases, need_pics = [], [], {}, {}
    joins = continuations(cards)
    base_own = own_lines_of_bases(cards, joins)
    # уникальные игры, которых в вики нет: как их получить, неизвестно — стоят в таблице источников строкой «источник
    # пока не записан» (wiki — псевдострока: пустой текст «откуда», база — с карточки poe2db, а не назвала она — из каталога)
    unlisted = names_of.unlisted(wiki)
    taken = set()
    for name in names + unlisted:
        if name in unlisted:
            game_name = name
            page = page_of.get(name) or by_plain.get(plain(name)) or by_plain.get(plain(names_of.known[name]['text']))
            card_base = ((cards['en'].get(page) or {}).get('base') if page else '') or game.unique_base(name)
            rows = [{'en': name, 'tail': '?:' + card_base if card_base else '', 'level': None, 'restricted': True, 'live': True, 'text': ''}]
        else:
            game_name = names_of.of(name)
            if game_name is None:
                notes.append('«%s» есть в вики, а в игре такого уникального нет — пропущен' % name)
                continue
            rows = [w for w in live if w['en'] == name]
            page = page_of.get(game_name) or page_of.get(name) or by_plain.get(plain(game_name)) or by_plain.get(plain(name))
        if game_name in taken:
            notes.append('«%s» (в вики «%s») уже стоит под названием игры — второй раз не ставится' % (game_name, name))
            continue
        taken.add(game_name)
        en_card = cards['en'].get(page) if page else None
        row = rows[0]
        if len({r['tail'] for r in rows}) > 1 and en_card:
            # один предмет на нескольких базах: показана та, что на карточке
            row = next((r for r in rows if (game.base(r['tail'], wiki_bases) or {}).get('en') == en_card['base']), rows[0])
        if len({r['restricted'] for r in rows}) > 1:
            notes.append('варианты «%s» получаются по-разному — взят первый' % name)
        base = game.base(row['tail'], wiki_bases) if row['tail'] else None
        card_base = game.base('?:' + en_card['base'], wiki_bases) if en_card and en_card.get('base') else None
        if base is None and card_base:
            # базы вики в игре нет (вики пишет её старое название: «Torment Jacket» стала «Reckoner Jacket») — база с карточки
            if name not in unlisted:
                notes.append('база «%s»: вики пишет %s — такой базы в игре нет, взята с карточки poe2db: «%s»' % (
                    game_name, row['tail'], card_base['en']))
            base = card_base
        said = game.said_base(game_name, wiki_bases)
        if said:
            # база, которую называет сама игра, главнее вики и карточки (1.0.1.2: у «Pragmatism» вики держит прежнюю)
            if base and base['key'] != said['key']:
                notes.append('база «%s»: по таблице игры — «%s», было бы — «%s»' % (game_name, said['en'], base['en']))
            base = said
        elif base and card_base and base['en'] != card_base['en']:
            # вики и poe2db называют разные базы: база — по вики (так раздел решает всегда; 13.12 вики поправила базы пяти
            # уникальных под 1.0, poe2db показывает прежние); свойства базы — с карточки другого предмета на этой базе
            notes.append('база «%s»: по вики — «%s», на карточке poe2db — «%s»; взята из вики' % (game_name, base['en'], card_base['en']))
        if base is None and name in unlisted:
            # базу не знает никто: вид и порядок — по вкладке тайника, название базы не пишется
            stash = names_of.known[name]['stash']
            base = {'key': '', 'en': '', 'cls': '', 'level': 1, 'white': False, 'icon': '', 'art': '', 'known': True,
                    'rank_cls': STASH_CLASS.get(stash, stash)}
            if base['rank_cls'] not in KIND_OF:
                notes.append('вкладка тайника %s («%s») не разложена по видам — предмет пропущен' % (stash, name))
                continue
        if base is None:
            notes.append('нет базы %s у «%s» — предмет пропущен' % (row['tail'], name))
            continue
        if not base['known'] and not row['restricted']:
            notes.append('про базу «%s» («%s») неизвестно, падает ли она белой — считается, что нет' % (base['en'], name))
        kind_cls = base.get('rank_cls') or base['cls']
        if kind_cls not in KIND_OF:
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
            listed = game.local_unique[lang].get(game_name)
            local[lang] = game_name if lang == 'en' else (names_of.local(lang, game_name) or (card['name'] if card else listed or game_name))
            if card:
                own[lang], lines[lang], some = split_lines(card, en_card, '' if lang in ('ja', 'th') else ' ', joins.get(page, ()))
                random = random or some
                if not lines[lang] and not own[lang] and not some:
                    lines[lang] = None                     # на карточке одни скрытые строки — пробел, как и без карточки
            else:
                lines[lang] = None
        if en_card and base['en'] and en_card.get('base') != base['en']:
            # строки базы на карточке — чужой базы: у белого предмета стоят строки с карточки предмета на этой базе
            for lang in list(own):
                own[lang] = (base_own.get(base['en']) or {}).get(lang, [])
        mine = game.uniques.get(game_name) or {}
        icon = mine.get('icon') or ''
        art = (en_card or next((cards[l][page] for l in LANGS if page and page in cards[l]), None) or {}).get('art') or mine.get('art') or ''
        if not icon and art:
            icon = 'uniq-' + art.rsplit('/', 1)[-1].lower()
        if not has_pic(icon) and all(lines[l] is None for l in LANGS):
            # ни картинки, ни строк ни на одном языке: о предмете известно одно название — на страницу он не идёт
            notes.append('«%s» пропущен: нет ни картинки, ни строк свойств (%s)' % (game_name, row['text'] or ('нет в вики' if name in unlisted else 'сферой удачи')))
            continue
        key = base['key']
        if way != 'source':
            record = bases.setdefault(key, {'en': base['en'], 'name': {l: game.base_name(l, base['en'], key) for l in LANGS}, 'cls': base['cls'],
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
        uniques.append({'en': game_name, 'slug': slug(game_name), 'name': local, 'icon': icon, 'base': key, 'base_en': base['en'],
                        'base_name': {l: game.base_name(l, base['en'], key) if base['en'] else '' for l in LANGS}, 'cls': base['cls'],
                        'kind': KIND_OF[kind_cls], 'rank': CLASS_RANK[kind_cls], 'way': way, 'source': source, 'level': row['level'],
                        'random': random, 'lines': lines, **({'wiki': name} if name != game_name and name not in unlisted else {})})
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
    lack = {name: art for name, art in need_pics.items() if not has_pic(name)}       # уменьшенная для страницы тоже есть
    (SRC / 'pics-needed.json').write_text(json.dumps(need_pics, ensure_ascii=False, indent=1, sort_keys=True), encoding='utf-8', newline='\n')
    if game.raw:
        extra = {tail: [game.items[tail][0], {k: game.items[tail][1].get(k) for k in ('name', 'item_class', 'drop_level', 'visual_identity')}]
                 for tail in sorted(game.asked)}
        (SRC / 'bases-extra.json').write_text(json.dumps(
            {'about': 'Базы вне каталога игры, на которых стоят уникальные предметы: выжимка из catalog/sources/<версия>/base_items.json '
                      '(в открытый репозиторий сырая таблица не идёт). Пишет data.py; руками не править.',
             'version': game.version, 'bases': extra}, ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')
    drop_previous(SRC / ('data-%s.json' % game.version), text, game.version)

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
