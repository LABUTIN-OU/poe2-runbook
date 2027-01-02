# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Каталог данных игры для плеера: загрузка с диска и вопросы к нему.

Каталог собирает catalog/build.py из открытых выгрузок игры; ключи в нём — идентификаторы самой игры
(код зоны, семейство аффикса, свойство), слова на языке игрока лежат отдельным слоем. Здесь — только
чтение готовых файлов и чистые функции над ними: какие ступени аффикса бывают на базе, как ступень
подписать, какое семейство стоит за строкой текста на вещи.
"""
import functools
import itertools
import json
import re
from pathlib import Path
import basepick
import datafile
import i18n
import ladders
from i18n import tr

PARTS = ('areas', 'bases', 'mods')
# Город и убежище — по коду зоны (core.is_town). Зоны Делириума названы по городу акта, который в них снится (Delirium_Act1Town —
# Симулякр обмана, Delirium_Act3Town — Затонувшая пирамида), а «MapHideout…_Claimable» — место, где убежище ещё отвоёвывают у врагов
# (слова игры: «Area can be claimed as a Hideout when cleared»): там бой
RE_TOWN = re.compile(r'(?<!Delirium_Act\d)town|hideout(?!\w*_Claimable)', re.I)
# Зоны кампании с кодом карты: {код: город, из которого в них входят}. «Убежище на берегу» (Shoreline Hideout) отвоёвывают в
# четвёртом акте, а код у него «Map…», как у карт атласа. Бой там один раз: зачистил — это уже убежище без врагов (задание «Враждебный
# захват (Hostile Takeover)», QuestStates: «Вы зачистили Берег и разблокировали Убежище на берегу»). Поэтому туда не зовут ни за опытом
# («Лучше всего», core.xp_view), ни за базами («Крафт», craftdesk.spots и zone_ahead)
CAMPAIGN_MAPS = {'MapHideoutShoreline_Claimable': 'G4_town'}
# метки рода доспеха: у «чистой» базы такая одна
ARMOUR_KINDS = {'str_armour', 'dex_armour', 'int_armour', 'str_dex_armour', 'str_int_armour', 'dex_int_armour',
                'str_dex_int_armour'}
# метки вида самоцвета (кусок 2 «Самоцветы»): вид — то же, что род базы у доспеха, только метки другие; у простого вида
# метка одна (Рубин — strjewel), у Алмаза — все три, у утерянных — свои *_radius_jewel. Свойства самоцвета выпадают по
# этим меткам (mods.json, домен misc).
JEWEL_KINDS = {'strjewel', 'dexjewel', 'intjewel', 'str_radius_jewel', 'dex_radius_jewel', 'int_radius_jewel'}


def load(root, wait=datafile.PATIENCE):
    """Каталог из папки (catalog/data): берётся версия, названная в current.txt. Нет папки или файлов —
    None: плеер работает и без каталога, но строки аффиксов из него тогда не развернуть.

    Файл занят другой программой (datafile) — он читается ещё раз, на весь каталог не дольше wait секунд. Не вышло и
    так: без обязательного файла каталога пока нет, а занятые прочие части пусты и названы в _unread. Когда файл
    отпустят, программа прочтёт каталог заново (App.data_again)."""
    root, read, unread = Path(root), datafile.Patient(wait, note=True), []

    def part_of(folder, name):
        return json.loads(read(folder / (name + '.json')).decode('utf-8'))
    try:
        version = read(root / 'current.txt').decode('utf-8').strip()
        folder = root / version
        meta = part_of(folder, 'meta')
        cat = {'version': meta.get('version') or version, 'lang': {}}
        for part in PARTS:
            cat[part] = part_of(folder, part)
        # камни, правила и путевые камни добавлены в каталог позже остального: в папке постарше этих файлов нет
        for part in ('gems', 'rules', 'waystones', 'implicits', 'augments', 'stats', 'craft', 'emotions', 'uniques', 'hands',
                     'jewels', 'flasks', 'coins'):
            try:
                cat[part] = part_of(folder, part)
            except OSError as e:
                cat[part] = {}
                if datafile.held(e):
                    unread.append((e.errno, e.strerror, e.filename))
        if unread:
            cat['_unread'] = unread
        for lang in meta.get('languages') or []:
            cat['lang'][lang] = part_of(folder, 'lang-%s' % lang)
        # что игра пишет в лог, по языкам клиента: большие файлы, читаются по запросу (log_pack)
        cat['dir'] = str(folder)
        cat['logs'] = list(meta.get('log') or [])
        # названия из игры на языках страниц (names-<язык>.json.gz): тоже по запросу (names_pack)
        cat['namePacks'] = list(meta.get('names') or [])
        # места флаконов и оберегов (задание 2): их готовые статы — в таблице статов, белые числа баз — свойствами баз
        import flaskplaces
        flaskplaces.prime(cat)
        turn(cat)
        return cat
    except (OSError, ValueError):
        return None


# --- «меньше — лучше» -----------------------------------------------------------------------------------------------
# У части свойств герою на пользу уменьшение: меньше зарядов флакона за глоток, короче отравление на вас, слабее замедление.
# Игра держит такое число с минусом («15% уменьшение …» — это −15), а программа всюду, где выбирает, — в окне, в порогах
# целей, в ступенях «Крафта» — считает «больше — лучше», и польза выходила потерей (2026-12-22). Направление — знание о
# свойстве игры: оно записано один раз, рядом с таблицей статов (catalog/extra/stat-ways.json; в каталоге — lessBetter части
# stats), а не в каждом сравнении. Правило: число такого свойства В ПАМЯТИ — размер уменьшения (15), прибавка — с минусом.
# Файлы каталога держат число игры со знаком; его переворачивают там, где число входит в программу, — загрузка каталога
# (turn), строка предмета (itemstats.passport), узел дерева (heromodel.node_parts), — и дальше «больше — лучше» верно везде.
# Обратно, в строку игры, его пишут said_span и worded.

def less_better(cat):
    """Коды свойств игры, у которых герою на пользу уменьшение (stats.lessBetter каталога)."""
    ids = ((cat or {}).get('stats') or {}).get('lessBetter')
    if not ids:
        return frozenset()
    got = cat.get('_less_better')
    if got is None:
        got = cat['_less_better'] = frozenset(ids)
    return got


def way(cat, gid):
    """Направление свойства игры gid: −1 — «меньше — лучше» (число в памяти — размер уменьшения), 1 — остальные. Код в
    обёртке радиуса («radius_notable:base_slow_potency_+%») — то же свойство."""
    return -1 if str(gid).rsplit(':', 1)[-1] in less_better(cat) else 1


def _turned(lo, hi):
    """Диапазон «от – до» с другим знаком: −25…−15 — это 15…25, и обратно; чего в нём нет (None), того нет."""
    return [-x if isinstance(x, (int, float)) and x else x for x in (hi, lo)]


def turn(cat):
    """Числа свойств «меньше — лучше» в каталоге, только что прочитанном из файлов, — размером уменьшения: ступени семейств
    (mods), собственные свойства баз (implicits), записи страниц весов и зачарований порчи (craft) и самоцветов (jewels) —
    turn_pages, вставки (augments)."""
    if not less_better(cat):
        return

    def vals_of(ids, rec):
        vals = rec.get('vals') or ()
        for n, gid in enumerate(ids or ()):
            if n < len(vals) and way(cat, gid) < 0:
                vals[n] = _turned(*vals[n])
    for fam in (cat.get('mods') or {}).values():
        for m in fam.get('mods') or ():
            vals_of(fam.get('stats'), m)
    for rec in (cat.get('implicits') or {}).values():
        vals_of(rec.get('stats'), rec)
    turn_pages(cat, (cat.get('craft') or {}).get('pages'))
    turn_pages(cat, {'jewels': cat.get('jewels'), 'corrupted': {'rows': (cat.get('craft') or {}).get('corrupted')}})
    for a in (cat.get('augments') or {}).values():
        for body in (a.get('on') or {}).values():
            # знак числа — у строки (nums): «15% уменьшение …» — −15; vals до 22.12.2026 сборщик писал без знака
            ids, vals = body.get('stats') or [], body.get('vals') or ()
            for key, nums in zip(body.get('lines') or (), body.get('nums') or ()):
                if key in ids and way(cat, key) < 0 and len(nums) == 1 and ids.index(key) < len(vals):
                    vals[ids.index(key)] = _turned(nums[0], nums[0])[0]


def turn_pages(cat, pages):
    """Страницы весов pages ({страница: {часть: [записи с числами st]}}) с числами игры — такими, какими их держит каталог в
    памяти: у «меньше — лучше» — размер уменьшения. Правит их на месте и возвращает. Для страниц, которые собрал сборщик
    (раздел сайта «Свойства»): страницы загруженного каталога уже такие."""
    for part in (pages or {}).values() if less_better(cat) else ():
        for rows in part.values() if isinstance(part, dict) else ():
            for rec in rows if isinstance(rows, list) else ():
                for x in (rec.get('st') if isinstance(rec, dict) else None) or ():
                    if way(cat, x[0]) < 0:
                        x[1:3] = _turned(x[1], x[2])
    return pages


def said_span(cat, gid, lo, hi):
    """Число ступени из каталога в памяти — каким его держит игра (со знаком): (от, до)."""
    return tuple(_turned(lo, hi)) if way(cat, gid) < 0 else (lo, hi)


def accepts(cond, x):
    """Принимает ли число x условие варианта строки — как в файле игры: «#» — любое, «1» — ровно оно, «2|#» — от двух, «#|-1» —
    до минус одного, «!0» — всякое, кроме нуля."""
    if cond.startswith('!'):
        return abs(x - float(cond[1:])) > 1e-6
    lo, bar, hi = cond.partition('|')
    hi = hi if bar else lo
    return (lo == '#' or x > float(lo) - 1e-6) and (hi == '#' or x < float(hi) + 1e-6)


def phrase_for(cat, lang, key, nums, many=False):
    """Фраза, которой игра пишет строку key на языке lang именно с этими числами, — у строк, где слова зависят от числа: «Имеет 1
    ячейку для оберегов», но «Имеет 2 ячейки …» (слой when — фразы по порядку игры, каждая со своим условием: пишется первая,
    что числа принимает). nums — числа свойств ключа, какими их пишет игра, со знаком (said_span): число, (от, до) — решает то,
    что дальше от нуля, — или None: не знаем. many — словами для многих, но своего знака: у типа строки на месте числа «N», и он
    один у ступеней «1» и «2». Строка, что числа не пишет вовсе, а говорит его словами («Улучшает радиус до большого» — ступень 2), —
    фразой этого числа (слой places). Слова строки от числа не зависят или ни одного числа нет — None."""
    pack = ((cat or {}).get('lang') or {}).get(lang) or {}
    rows = (pack.get('when') or {}).get(key)
    told = () if rows or any('#' in s for s in (pack.get('stats') or {}).get(key) or ()) else ((pack.get('places') or {}).get(key) or {}).items()
    if not rows and not told:
        return None
    far = [max(x, key=abs) if isinstance(x, (list, tuple)) else x for x in nums or ()]
    if all(x is None for x in far):
        return None
    if told:
        return next((phrase for phrase, spots in told if all(isinstance(s, str) for s in spots) and [float(s) for s in spots] == far), None)
    if many:
        far = [x if x is None else min(x, -2) if x < 0 else max(x, 2) for x in far]
    return next((phrase for phrase, when in rows if all(x is None or accepts(c, x) for c, x in zip(when.split(), far))), None)


def unsaid(cat, lang, key, nums, phrase):
    """Числа nums строки key — какими их пишет игра, со знаком, None — не знаем, — где вместо None стоит число, при котором клиент
    языка lang пишет именно фразу phrase: «… считаются подпитанными заряженной землёй» — (0, 0, 1), хотя чисел в ней нет. Слова
    строки от чисел не зависят (нет слоя when) или такого числа нет — None."""
    rows = (((((cat or {}).get('lang') or {}).get(lang) or {}).get('when')) or {}).get(key)
    gaps = [n for n, x in enumerate(nums) if x is None]
    if not rows or not gaps:
        return None
    said = ' '.join(phrase.split())             # перенос строки у копии и у каталога бывает разный
    ends = [{0.0, 1.0, -1.0} | {float(x) for _p, when in rows for x in when.split()[n].strip('!').split('|') if x != '#'} for n in gaps]
    for some in itertools.product(*(sorted(x, key=lambda v: (abs(v), -v)) for x in ends)):
        full = [x if x is None else float(x) for x in nums]
        for n, x in zip(gaps, some):
            full[n] = x
        if ' '.join((phrase_for(cat, lang, key, full) or '').split()) == said:
            return full
    return None


def spelling(cat, lang, key, less=None, nums=None, many=False):
    """Написание строки свойства key на языке lang, с «#» вместо чисел: первое написание клиента, а less — написание
    уменьшения («#% уменьшение используемого количества зарядов флакона», слой less). less не назван — по направлению
    свойства: «меньше — лучше» программа называет уменьшением. У такого свойства уменьшение — первым то, что есть и в слое
    stats: по нему программа узнаёт строку; прибавка — первое написание не из уменьшений: у задержки проклятия по-русски
    первым стоит «быстрее» — уменьшение. nums — числа строки, как их пишет игра: у строки, где слова зависят от числа, —
    написание для них (phrase_for). Написания нет — None."""
    mine = all(way(cat, gid) < 0 for gid in key.split())
    if less is None:
        less = mine
    pack = ((cat or {}).get('lang') or {}).get(lang) or {}
    got = (pack.get('stats') or {}).get(key)
    back = (pack.get('less') or {}).get(key) or ()
    if less:
        got = mine and [x for x in back if x in (got or ())] or back
    elif mine:
        got = [x for x in got or () if x not in back] or got
    if isinstance(got, (list, tuple)) and got:
        said = phrase_for(cat, lang, key, nums, many) if nums else None
        got = said if said in got else got[0]
    return got if isinstance(got, str) and got else None


def worded(cat, lang, key, spans, many=False):
    """Строка игры key с числами каталога из памяти — как её пишет клиент языка lang: (написание, [(от, до)]); нет
    написания — None. spans — [(код свойства, от, до)] по порядку строки. У «меньше — лучше» уменьшение — своим написанием и
    без минуса («15–25% уменьшение …»), прибавка — обычным; убыль у прочих — тоже словами, если они у строки есть («25% ослабление
    эффекта малых пассивных умений в радиусе»). Остальные строки — первым написанием, числа как есть; а где слова
    зависят от числа («1 дополнительный заряд», «2 дополнительных заряда») — написанием для них (phrase_for; many — для многих)."""
    pairs = [(lo, hi) for _gid, lo, hi in spans]
    told = {x[0]: said_span(cat, *x) for x in spans}
    told = [told.get(gid) for gid in key.split()]
    ways = [way(cat, gid) for gid in key.split()]
    if max(ways, default=1) < 0:
        nums = [x for pair in pairs for x in pair]
        if all(isinstance(x, (int, float)) and x >= 0 for x in nums) and (any(nums) or not nums):
            text = spelling(cat, lang, key, less=True, nums=told, many=many)
            if text:
                return text, pairs
    if min(ways, default=1) < 0:
        pairs = [said_span(cat, *x) for x in spans]
    ends = [x for pair in pairs for x in pair]
    if min(ways, default=1) > 0 and ends and None not in ends and max(ends) <= 0 and min(ends) < 0:
        text = spelling(cat, lang, key, less=True, nums=told, many=many)
        if text:
            return text, [tuple(sorted((0 - lo, 0 - hi))) for lo, hi in pairs]
    text = spelling(cat, lang, key, less=False, nums=told, many=many)
    return (text, pairs) if text else None


_LOG_PACKS = {}
_LOG_ALONE = {}     # прочитанные, пока английский файл занят: без его шаблонов


def log_pack(cat, lang):
    """Тексты лога языка клиента из каталога: {npc, say, msg, stat} (catalog/build.py, log-<язык>.json.gz) или None.
    Файл читается один раз, а занятый другой программой — при следующем обращении (datafile).
    Шаблон строки свойства (stat), у описания которого в игре нет блока этого языка, — английский:
    так клиент на этом языке и пишет строку (у турецкого клиента игры 1.0 так у 6 402 описаний из 11 396, у русского —
    у «бонусов форм»; слой языка предметов делает то же — build_client_layers, gameEnglish)."""
    if not cat or lang not in (cat.get('logs') or ()):
        return None
    path = Path(cat['dir']) / ('log-%s.json.gz' % lang)
    key = str(path)
    if key not in _LOG_PACKS:
        pack, sure = _LOG_ALONE.get(key), True
        if pack is None:
            pack, sure = datafile.read(path, datafile.packed)
        if not sure:
            return None
        if pack and lang != 'en' and isinstance(pack.get('stat'), dict):
            en = (log_pack(cat, 'en') or {}).get('stat') or {}
            if not en and datafile.waits(path.with_name('log-en.json.gz')):
                _LOG_ALONE[key] = pack
                return pack
            if any(k not in pack['stat'] for k in en):
                stat = dict(pack['stat'])
                for k, temps in en.items():
                    stat.setdefault(k, temps)
                pack = dict(pack, stat=stat)
        _LOG_ALONE.pop(key, None)
        _LOG_PACKS[key] = pack
    return _LOG_PACKS[key]


# Пометка разработчиков игры «не переводить», «не используется», «в работе» на месте перевода: у немецкой метки «The Grand Arena» там
# «[DNT-UNUSED] Gladiator Arena», в каталоге — уже без скобок. TODO здесь нет: «Todos los atributos» — обычное название
RE_NOT_SAID = re.compile(r'(?<![A-Za-z])(?:DNT|UNUSED|WIP|PLACEHOLDER)(?![A-Za-z])')


def is_name(en, loc):
    """loc — название вещи en на языке игры, а не служебная запись на его месте. У вещи, служебной и по-английски, — какое есть."""
    return not RE_NOT_SAID.search(loc) or bool(RE_NOT_SAID.search(en))


_NAME_PACKS = {}


@functools.lru_cache(maxsize=256)
def _names_path(folder, lang):
    """Файл названий языка lang каталога в папке folder — строкой: его спрашивает каждый паспорт предмета (grant_lines)."""
    return str(Path(folder) / ('names-%s.json.gz' % lang))


def names_pack(cat, lang):
    """Названия из игры на языке lang по английскому названию (catalog/build.py, names-<язык>.json.gz):
    {names: {English: местное}, nodes: {id узла дерева: местное}, marks: {English: слово карты мира}} или None. Файл читается один раз, а
    занятый другой программой — при следующем обращении (datafile).
    Служебной записи на месте перевода (is_name) в names и marks нет: вещь зовётся, как в остальных таблицах, а нет там имени — по-английски."""
    if not cat or lang not in (cat.get('namePacks') or ()):
        return None
    path = _names_path(cat['dir'], lang)
    key = (path, bool(cat.get('coins')))            # занят был файл монет — их имена встанут, когда его прочтут
    if key not in _NAME_PACKS:
        pack, sure = datafile.read(Path(path), datafile.packed)
        if not sure:
            return None
        for part in {'names', 'marks'} & set(pack) if isinstance(pack, dict) else ():
            pack[part] = {en: loc for en, loc in pack[part].items() if is_name(en, loc)}
        if isinstance(pack, dict) and lang != 'en':
            # имена монет Просперо (суффиксы: coins.json, Mods.Name по языкам клиента) — тоже названия из игры по английскому;
            # имя, что таблицы игры уже знают (узел восхождения с тем же английским именем), остаётся своим
            names = pack.setdefault('names', {})
            for n in ((cat.get('coins') or {}).get('names') or {}).values():
                en, loc = (n.get('en'), n.get(lang)) if isinstance(n, dict) else (None, None)
                if isinstance(en, str) and isinstance(loc, str) and loc and loc != en and is_name(en, loc):
                    names.setdefault(en, loc)
        _NAME_PACKS[key] = pack
    return _NAME_PACKS[key]


# Записи игры не для игроков: пометка разработчиков в названии — «[DNT] Ship», «[DNT-UNUSED] Vahi Loa», «Playtest …» (DNT — «не
# переводить»: и на языке игрока у них то же английское имя), — и сцены самой программы игры в таблице зон: вход и выбор героя, «текущий
# город», карты мира, заготовки и съёмки. Уровня у таких зон прежде не было, а с 1.0 он первый, как у «Речного берега (The Riverbank)».
RE_SERVICE = re.compile(r'\[|Playtest ')
RE_SCENE = re.compile(r'G_login|CharacterSelect|CurrentTown|BlackTest|(?:Design|Programming)(?:_\w+)?|\w+Filming|\w+_(?:WorldMap|TownMap\w*)')


def service_area(code, name):
    """Зона таблицы игры, в которую игрок не попадает, — служебная: в списках выбора её нет."""
    return bool(RE_SERVICE.match(name or '') or RE_SCENE.fullmatch(code or ''))


def node_name(cat, nid, stored=None, en=None):
    """Название узла дерева, которое помнит id (i18n.NodeName): по-русски — из таблиц игры (names-ru), на странице на другом языке —
    из таблиц её языка. en — английское название из данных дерева; его не дали — английская половина записанного в плане (stored)."""
    ru = ((names_pack(cat, i18n.SOURCE) or {}).get('nodes') or {}).get(nid) if cat else None
    half = title_names(stored)[1] if stored else ''
    en = en or half or (stored if stored and not i18n.CYR.search(stored) else None) or nid
    return i18n.NodeName(ru or stored or en, nid, en)


def client_name(cat, lang, en):
    """Как клиент языка lang зовёт предмет игры en: базы знает слой языка каталога, прочее — таблицы названий игры. Перевода
    нет — en: такое название игра на этом языке оставила английским."""
    own = (((cat or {}).get('lang') or {}).get(lang) or {}).get('bases') or {}
    return own.get(en) or (((names_pack(cat, lang) or {}).get('names') or {}).get(en) if lang != 'en' else None) or en


def log_msgs(cat):
    """Системные строки лога всех языков клиента: {язык: {код: шаблон}} — по ним язык узнаётся по самому логу."""
    if not cat or not cat.get('logs'):
        return {}
    return datafile.read(Path(cat['dir']) / 'log-msg.json')[0] or {}


def is_endgame(code):
    """Зона после кампании — по коду: город карт («G_Endgame…») и карты («Map…»), кроме зон кампании с кодом карты (CAMPAIGN_MAPS)."""
    return bool(re.match(r'^(G_Endgame|Map)', code or '', re.I)) and code not in CAMPAIGN_MAPS


def own_level(cat):
    """Коды зон с собственным постоянным уровнем: в данных игры он выше уровня любого города.

    У обычной карты в данных стоит базовый уровень (как у города, откуда ходят на карты), а настоящий
    задаёт путевой камень. Узлы механик и арены боссов живут иначе: «Увядшая ива» всегда 79-го уровня,
    «Горящий монолит» — 74-го. Такой уровень игрок не выбирал, поэтому этап карт эти зоны не открывают."""
    areas = (cat or {}).get('areas') or {}
    towns = [a.get('level') or 0 for a in areas.values() if a.get('town')]
    base = max(towns) if towns else 0
    return frozenset(code for code, a in areas.items() if not a.get('town') and (a.get('level') or 0) > base)


def side_areas(cat):
    """Коды зон, которые игра ставит внутрь другой боевой зоны: у них нет места на карте мира — ни соседних зон, ни
    своего города (в данных игры пусто и то и другое). В них входят из боевой зоны (провал Бездны, маяк ваал) и
    возвращаются в ту же её копию: Глубины бездны, Руины ваал и Храм Атзири; на картах — и арены боссов Бездны. Их уровень
    — уровень зоны входа и на единицу больше. Города и убежища не в счёт; служебные зоны без уровня (экран героев, карта
    мира) — тоже. У «Руин ваал» на картах своя запись, IncursionHubEndgame, и город у неё вписан, как у любой карты; но
    входят в неё с карты и возвращаются в ту же копию карты: двойник «…Endgame» такой зоны — тоже зона внутри другой."""
    areas = (cat or {}).get('areas') or {}
    own = {code for code, a in areas.items()
           if isinstance(a, dict) and not a.get('town') and not a.get('parent') and not a.get('links')
           and (a.get('level') or 0) > 0 and not RE_TOWN.search(code)}
    return frozenset(own | {code + 'Endgame' for code in own if code + 'Endgame' in areas})


def waystone_tiers(cat):
    """Тир путевого камня по уровню карты: {уровень зоны: тир} из таблицы камней каталога (в 1.0 T1 — 65 … T16 — 80).
    Уровень карты атласа задаёт камень, которым её открыли: по уровню счётчик опыта на карте пишет её тир и тир выше.
    Таблицы нет — пусто."""
    tiers = ((cat or {}).get('waystones') or {}).get('tiers') or {}
    return {t['area']: int(n) for n, t in tiers.items() if isinstance(t, dict) and isinstance(t.get('area'), int)}


# Зоны кампании с одним названием — разные зоны игры, у каждой свой код: состояния одного места по сюжету (ворота
# закрыты и открыты, мирная деревня и она же в огне). Какая из них какая, говорит справочник area-variants.json рядом
# с landmarks.json; здесь — слово о каждом виде: его пишут в скобках за названием зоны — «Ворота Халани (мирная)».
VARIANTS = {'peace': tr('мирная##зона'), 'fight': tr('боевая##зона'), 'unused': tr('не встречается##зона')}


def area_variants(path):
    """Справочник зон с одним названием: {код зоны: слова о ней (VARIANTS)}. Файла нет, он битый или вид зоны не из
    VARIANTS — такой зоны в ответе нет: она показывается одним названием, как прежде."""
    data = datafile.read(path)[0]
    areas = data.get('areas') if isinstance(data, dict) else None
    return {code: VARIANTS[kind] for code, kind in (areas if isinstance(areas, dict) else {}).items()
            if isinstance(code, str) and isinstance(kind, str) and kind in VARIANTS}


def no_return(path):
    """Справочник зон без возврата (knowledge/no-return.json): коды зон, куда, выйдя из них, вернуться нельзя — режим
    «Крафт» не называет их местом ловли (задание 17, правило Г). Запись без источника не в счёт; файла нет или он битый —
    пусто: места считаются, как прежде."""
    data = datafile.read(path)[0]
    areas = data.get('areas') if isinstance(data, dict) else None
    return frozenset(code for code, rec in (areas if isinstance(areas, dict) else {}).items()
                     if isinstance(code, str) and isinstance(rec, dict) and rec.get('source'))


def special_zones(cat):
    """Коды зон, которые герой проходит не как обычные: уровень у них задаёт сама зона или то, через что в неё вошли, а
    не путь героя по кампании и тирам карт. Что сейчас падает и куда герой может войти (режим «Крафт», мера аффиксов
    сравнения) по ним не считают. Признак — данные игры о зоне, не число заходов:
      * город — в нём не падает ничего (у городов интерлюдий уровень 64 — выше окрестных зон);
      * убежище — то же: уровень у него 65-й, выше всей кампании, а зайти в него может герой любого уровня. Карта, на которой
        убежище открывают (MapHideout…), — обычная карта;
      * арена со своим постоянным уровнем (own_level): «Увядшая ива» всегда 79-го уровня, цитадели, боссы Бездны;
      * зона внутри другой боевой зоны (side_areas): Глубины бездны, Руины ваал, Храм Атзири — уровень зоны входа и
        на единицу больше;
      * комната испытания — зона кампании без перехода в соседнюю зону и без путевой точки (Испытание Сехем): уровень
        у неё по ключу испытания. Карта атласа без переходов — не комната: её уровень в данных — базовый уровень
        городов карт, а настоящий задаёт путевой камень.
    Зоны, которой в данных нет, признак не отсекает: данных нет — нет и признака."""
    areas = (cat or {}).get('areas') or {}
    towns = [a.get('level') or 0 for a in areas.values() if isinstance(a, dict) and a.get('town')]
    base = max(towns) if towns else 0
    rooms = {code for code, a in areas.items() if isinstance(a, dict) and not a.get('town')
             and 0 < (a.get('level') or 0) < base and not a.get('links') and not a.get('waypoint')}
    return frozenset({code for code, a in areas.items() if isinstance(a, dict) and a.get('town')}
                     | {code for code in areas if 'hideout' in code.lower() and not code.startswith('Map')}
                     | own_level(cat) | side_areas(cat) | rooms)


def drop_level(events, special=()):
    """Уровень предметов, что сейчас падают: самая высокая обычная зона в логе героя (special — коды особых зон,
    special_zones). None — обычных зон с уровнем нет."""
    return max([e.get('level') or 0 for e in events or ()
                if e.get('type') == 'zone' and e.get('code') not in special] or [0]) or None


def zone_levels(cat):
    """Код боевой зоны -> её уровень в данных игры. Это младший уровень зоны: у зон, чей уровень растёт с порядком
    прохождения (ветки второго акта, острова четвёртого, интерлюдии), настоящий бывает выше. Города не в счёт:
    их уровень в данных выше окрестных зон."""
    areas = (cat or {}).get('areas') or {}
    return {code: a['level'] for code, a in areas.items()
            if isinstance(a, dict) and not a.get('town') and isinstance(a.get('level'), int) and a['level'] > 0}


def zone_rule(cat):
    """Как игра поднимает уровень зоны с прохождением — правило из её таблицы зон (WorldAreas): у зоны список флагов
    (raise, столбец QuestFlags), каждый поставленный флаг — +1 к младшему уровню из данных (zone_levels). Флаг ставит
    вход в зону (её enter, столбец FlagOnEntered: «Visited-G2_5_2») или смерть босса («MastodonBossesKilled»). Чей флаг
    босса, таблица не пишет; пишет её устройство: ветка — зоны с одинаковым списком, а флаг босса стоит в списках всех
    веток своей семьи, кроме своей. Сверено с их логом (2026-12-11): из 457 новых зон с флагами 456 созданы ровно этим
    уровнем, одна — на 1 ниже (на остров вошли, босса острова ещё не убили).

    {'raise': {код: frozenset(флагов)}, 'enter': {флаг: frozenset(кодов зон, вход в которые его ставит)},
     'owner': {флаг босса: (frozenset(кодов ветки), …)}}; {} — в каталоге правила нет (каталог старше)."""
    areas = (cat or {}).get('areas') or {}
    lists = {code: frozenset(a['raise']) for code, a in areas.items()
             if isinstance(a, dict) and isinstance(a.get('raise'), list) and a['raise']}
    if not lists:
        return {}
    enter = {}
    for code, a in areas.items():
        for f in (a.get('enter') or ()) if isinstance(a, dict) else ():
            enter.setdefault(f, set()).add(code)
    branches = {}
    for code, flags in lists.items():
        branches.setdefault(flags, set()).add(code)
    owner = {}
    for flags in branches:
        for f in flags:
            if f in enter or f in owner:
                continue
            union = frozenset().union(*(b for b in branches if f in b))
            owner[f] = tuple(frozenset(branches[b]) for b in branches if b & union and f not in b)
    return {'raise': lists, 'enter': {f: frozenset(c) for f, c in enter.items()}, 'owner': owner}


def fits(mod, tags):
    """Бывает ли аффикс на базе с такими метками: решает первая метка из списка аффикса, что есть у базы. need — метки,
    без которых базы аффикс не получает вовсе: так в каталоге записан раздел игры, когда вес стоит на общей метке (суффиксы
    флаконов и оберегов — на default, а её носит всё снаряжение; catalog/build.py, flask_families). Нет поля — как прежде."""
    have = set(tags)
    if any(t not in have for t in mod.get('need') or ()):
        return False
    for tag, weight in mod['on']:
        if tag in have:
            return weight > 0
    return False


def tiers(fam, tags):
    """Ступени семейства на базе с такими метками, от слабой к сильной; tier — как в игре: 1 — лучший."""
    mine = [m for m in fam['mods'] if fits(m, tags)]
    n = len(mine)
    return [dict(m, tier=n - i) for i, m in enumerate(mine)]


def rolls(cat, sid, lo, hi):
    """Броски ступени lo–hi стата sid — последовательность: по одному числу на каждый бросок игры, по возрастанию. Числа
    каталога — числа строки игры, а бросает игра целое СВОИХ единиц: «5–5.9%» похищения — это 500–590 сотых процента, 91
    бросок (5, 5.01 … 5.9); «2.1–3 в секунду» — 126–180 в минуту, 55 бросков. Единицы — часть stats каталога, units
    (catalog/build.py, catalogue_units); стата в них нет — строка пишет число игры как есть: целые от lo до hi."""
    unit = (((cat or {}).get('stats') or {}).get('units') or {}).get(sid)
    if not unit:
        return range(int(lo), int(hi) + 1)
    memo = cat.setdefault('_rolls', {})
    if (sid, lo, hi) not in memo:
        scale, places = unit
        got = [n / float(scale) for n in range(int(round(lo * scale)), int(round(hi * scale)) + 1)]
        got = [round(x, places) for x in got] if places is not None else got
        memo[(sid, lo, hi)] = [int(x) if x == int(x) else x for x in got]
    return memo[(sid, lo, hi)]


def gear_tags(cat, spec):
    """Метки базы по её описанию в плане: «Helmet int_armour» — класс и, если важно, род (шлем на
    энергощит). Берутся с первой подходящей «чистой» базы каталога; None — такой базы нет."""
    words = (spec or '').rsplit(' ', 1) if isinstance(spec, str) else []
    if not words:
        return None
    cls, tag = (words[0], words[1]) if len(words) == 2 and words[1].islower() and '_' in words[1] else (spec, None)
    for b in cat['bases'].values():
        if b['class'] == cls and (tag is None or tag in b['tags']) and len(ARMOUR_KINDS & set(b['tags'])) <= 1:
            return b['tags']
    return None


def spec_parts(spec):
    """Описание базы из плана -> (класс, род или None): «Helmet int_armour» -> ('Helmet', 'int_armour'); вид самоцвета —
    так же: «Jewel intjewel» -> ('Jewel', 'intjewel')."""
    words = (spec or '').rsplit(' ', 1) if isinstance(spec, str) else []
    if len(words) == 2 and words[1].islower() and ('_' in words[1] or words[1] in JEWEL_KINDS):
        return words[0], words[1]
    return (spec if isinstance(spec, str) and spec else None), None


def kind_tags(cat, cls):
    """Метки, которыми базы одного класса различаются в весах появления свойств, кроме рода брони и вида самоцвета: у
    посоха и жезла 1.0 — стихия (no_*_spell_mods: огненный посох не несёт свойств чар хаоса) и умение базы
    (*_implicit_skill), у скипетра — физическое умение базы, у самострела — пушка (cannon). Из данных игры: метки, что
    есть в весах появления хоть одного свойства и не у всех баз класса, что падают обычным предметом или особым путём
    (drop n, r; у базы без пометки — тоже). У самоцветов свой вид (JEWEL_KINDS) — дополнительных меток нет."""
    memo = cat.setdefault('_kind_tags', {})
    if cls not in memo:
        spawn = cat.get('_spawn_tags')
        if spawn is None:
            spawn = cat['_spawn_tags'] = frozenset(t for fam in (cat.get('mods') or {}).values() for m in fam.get('mods') or ()
                                                   for t, _w in m.get('on') or ())
        tags = [set(b['tags']) for b in (cat.get('bases') or {}).values()
                if b.get('class') == cls and b.get('drop', 'n') in ('n', 'r')]
        if not tags or any(t & JEWEL_KINDS for t in tags):
            memo[cls] = frozenset()
        else:
            memo[cls] = frozenset(x for x in set().union(*tags) - set.intersection(*tags) if x in spawn) - ARMOUR_KINDS
    return memo[cls]


def tag_sets(cat, spec):
    """Все наборы меток, какие бывают у баз по описанию из плана. Род назван («Helmet int_armour») —
    набор один; не назван («Gloves») — по набору на каждый род: перчатки бывают на броню, уклонение,
    энергощит и смешанные, и что из этого наденет герой, план не говорит. У самоцветов так же — по набору на вид
    (метки JEWEL_KINDS): «Jewel» — Рубин, Изумруд, Сапфир, Алмаз и утерянные порознь; вид назван («Jewel intjewel») —
    только базы, чей вид ровно этот (Сапфир, а не Алмаз, у которого метки всех трёх видов). У посоха, жезла, скипетра
    и самострела род — их метки из весов появления свойств (kind_tags): «Staff» — по набору на каждую стихию; без этого
    слот «Посох» видел только первый посох данных (огненный) — свойств чар хаоса на нём будто не бывало (2026-12-19).
    База, которой в игре не получить, набора не добавляет (basepick.obtainable): сапог на три защиты сразу не бывает."""
    cls, kind = spec_parts(spec)
    extra = kind_tags(cat, cls)
    seen = {}
    for b in basepick.obtainable([b for b in cat['bases'].values() if b['class'] == cls]):
        jewel = set(b['tags']) & JEWEL_KINDS
        if kind is not None and (jewel != {kind} if kind in JEWEL_KINDS else kind not in b['tags']):
            continue
        seen.setdefault(tuple(sorted(set(b['tags']) & (ARMOUR_KINDS | JEWEL_KINDS | extra))), b['tags'])
    return list(seen.values())


# Вставки в гнёзда (руны, ядра душ): на вещи какой категории вставка что даёт. Категории — слова игры из её данных
# (augments.json). Какие классы вещей в категории, игра пишет в таблице SoulCoreStatCategories (столбец
# TargetItemClasses, 1.0.0.2): где там список классов — он и здесь; где пусто — категория по меткам: «Armour» — всё
# с меткой armour (шлем, доспех, перчатки, сапоги, щиты, баклер, фокус), «Martial Weapon» — всё с меткой weapon (у
# скипетра, жезла и посоха её нет). Категории, которой здесь нет, — имя класса вещи («Helmet», «Sceptre»).
# Щиты: в 1.0 класса Shield нет — три класса (TowerShield, Targe, CrestShield), и баклер тоже щит (заметки 1.0.0:
# «All three, as well as Bucklers, are still considered Shields»): «Shield» и «Shield or Buckler» у игры — все четыре.
# Shield в списке SHIELDS — класс 0.5.5: каталог той версии (проверки на нём) держит щиты им.
CASTER = ('Wand', 'Staff')
SHIELDS = ('TowerShield', 'Targe', 'CrestShield', 'Buckler', 'Shield')
AUGMENT_ON = {
    'All': lambda cls, tags: 'armour' in tags or 'weapon' in tags or cls in CASTER or cls == 'Sceptre',
    'Armour': lambda cls, tags: 'armour' in tags,
    'Martial Weapon': lambda cls, tags: 'weapon' in tags,
    'Wand or Staff': lambda cls, tags: cls in CASTER,
    'Caster Weapon': lambda cls, tags: cls in CASTER or cls == 'Sceptre',
    'Martial Or Caster Weapon': lambda cls, tags: 'weapon' in tags or cls in CASTER or cls == 'Sceptre',
    'Martial Weapon Wand or Staff': lambda cls, tags: 'weapon' in tags or cls in CASTER,
    'Quarterstaff': lambda cls, tags: cls == 'Warstaff',
    'Shield': lambda cls, tags: cls in SHIELDS,
    'Shield or Buckler': lambda cls, tags: cls in SHIELDS,
    'Buckler or Targe': lambda cls, tags: cls in ('Buckler', 'Targe'),
    'Non-parrying Shields': lambda cls, tags: cls in ('TowerShield', 'CrestShield'),
    'Sword': lambda cls, tags: cls in ('One Hand Sword', 'Two Hand Sword'),
    'Trap': lambda cls, tags: cls == 'TrapTool',
    'One Hand Mace or Quarterstaff': lambda cls, tags: cls in ('One Hand Mace', 'Warstaff'),
    'Crossbow Bow or Spear': lambda cls, tags: cls in ('Crossbow', 'Bow', 'Spear'),
    'Maces or Talisman': lambda cls, tags: cls in ('One Hand Mace', 'Two Hand Mace', 'Talisman'),
    'Quarterstaff or Spear': lambda cls, tags: cls in ('Warstaff', 'Spear'),
}


# категории «на целый род вещей»: такая вставка — обычная руна; остальные привязаны к одному классу вещи
AUGMENT_BROAD = ('All', 'Armour', 'Martial Weapon', 'Wand or Staff', 'Caster Weapon', 'Martial Or Caster Weapon',
                 'Martial Weapon Wand or Staff')


def augment_fits(category, cls, tags, among=None):
    """Относится ли вещь (класс и метки базы) к категории вставки. Категория, которой нет в таблице, —
    имя класса вещи («Helmet», «Sceptre»). among — все категории этой вставки: есть среди них сам класс вещи — другая
    категория к вещи не относится, узкая важнее широкой (у Idol of Silk строка «Shield» — щитам, а у баклера своя,
    пустая «Buckler»: баклеру ничего, как и в 0.5.5)."""
    if among and category != cls and cls in among:
        return False
    rule = AUGMENT_ON.get(category)
    return rule(cls, tags or ()) if rule else category == cls


def base_icon(cat, item):
    """Имя файла картинки базы вещи (art-…) или None. База — та, какую вещь получила при опознании (itemcopy.identify).
    Записи, что разнятся одним рисунком (две «Монеты Просперо»), текст вещи не различает: рисунок — последней из них."""
    base = basepick.of_item(cat, item)
    icons = [b['icon'] for _i, b in basepick.rows(cat, (base or {}).get('name')) if b.get('icon') and basepick.alike(b, base)]
    return icons[-1] if icons else None


def _fold(name):
    """Имя для поиска: без регистра, «ё» как «е», пробелы как один."""
    return ' '.join((name or '').casefold().replace('ё', 'е').split())


def unique_named(cat, title):
    """Уникальный предмет, которым названа цель слота (их заметка 2026-12-16: «умения уникальных предметов сами в план не
    приходят»): «Хватка несмертия (Grasp of Undeath)» — по английскому имени в скобках, а без скобок — по имени на любом
    языке клиента (item_named). (английское имя, запись каталога) или None."""
    kind, name = item_named(cat, title)
    return (name, cat['uniques'][name]) if kind == 'unique' else None


def pair(local, en):
    """Название вещи игры, как его пишет план: «Русское (English)». Чего у игры на этом языке нет или что она и на нём оставила
    английским — одно английское, без пары: «Blazing Glare», а не «Blazing Glare (Blazing Glare)»."""
    return '%s (%s)' % (local, en) if local and local != en else en


def unique_title(cat, en, lang='ru'):
    """Название уникального словами игры «Русское (English)»; русского имени нет — английское."""
    for local, name in ((((cat or {}).get('lang') or {}).get(lang) or {}).get('uniques') or {}).items():
        if name == en or (isinstance(name, list) and en in name):
            return pair(local, en)
    return en


def unique_names(cat, en):
    """Имена уникального на всех языках клиента (и английское): так их пишет копия предмета — по ним надетый узнаётся
    как названный целью (slotwear.fits)."""
    out = {en}
    for pack in ((cat or {}).get('lang') or {}).values():
        for local, name in (((pack or {}).get('uniques') or {}) if isinstance(pack, dict) else {}).items():
            if name == en or (isinstance(name, list) and en in name):
                out.add(local)
    return sorted(out)


def find_unique(cat, lang, name, base_en=None):
    """Уникальный предмет каталога по имени из копии на языке клиента: (английское имя, запись) или None.

    Имя ищется в слое языка (имена уникальных на этом языке), потом среди английских: английский и тайский клиенты
    пишут имена уникальных по-английски. Одно имя у двух уникальных на этом языке (по-немецки «Atziris
    Verachtung») — выбирает база предмета (base_en); не выбрала — None: картинка чужого предмета хуже картинки базы."""
    uniques = (cat or {}).get('uniques') or {}
    if not uniques or not name:
        return None
    index = cat.setdefault('_unique_names', {})
    if lang not in index:
        names = {_fold(en): [en] for en in uniques}
        layer = (((cat.get('lang') or {}).get(lang) or {}).get('uniques') or {})
        for local, en in layer.items():
            names[_fold(local)] = [en] if isinstance(en, str) else list(en)
        index[lang] = names
    found = [en for en in index[lang].get(_fold(name)) or () if en in uniques]
    if len(found) > 1:
        found = [en for en in found if base_en and base_en in (uniques[en].get('bases') or ())]
    return (found[0], uniques[found[0]]) if len(found) == 1 else None


def item_icon(cat, item, have=None):
    """Картинка предмета: у уникального — его собственный рисунок (uniq-…), у прочих и у уникального, которого
    в каталоге нет, — рисунок базы (art-…). have — имена картинок, что лежат в папке: из них первая подходящая
    (нет своего рисунка уникального — рисунок базы). None — картинки нет."""
    if not cat or not item:
        return None
    names = []
    if item.get('rarity') == 'unique':
        u = find_unique(cat, item.get('lang'), item.get('name'), item.get('base_en'))
        if u and u[1].get('icon'):
            names.append(u[1]['icon'])
    base = base_icon(cat, item)
    if base:
        names.append(base)
    return next((n for n in names if have is None or n in have), None)


def base_word(cat, item):
    """База предмета — именем её записи: на русской странице по-русски, на другой — на её языке (i18n.ItemName, basepick). Каталог базы
    не знает — None."""
    en = (item or {}).get('base_en')
    if not cat or not en:
        return None
    return i18n.ItemName(basepick.name_on(cat, i18n.SOURCE, item) or en, en, item.get('base_id'))


def english_name(cat, lang, line):
    """Вещь игры по строке клиента языка lang: её английское имя из таблиц названий (names_pack); None — такой нет, или клиент зовёт так
    разные."""
    memo = cat.setdefault('_english', {})
    if lang not in memo:
        back = {}
        for en, local in ((names_pack(cat, i18n.SOURCE if lang == 'en' else lang) or {}).get('names') or {}).items():
            word = _fold(en if lang == 'en' else local)
            back[word] = en if back.get(word, en) == en else None
        memo[lang] = back               # готовой: каталог один на все запросы
    return memo[lang].get(_fold(line))


GEMS = {'Active Skill Gem': False, 'Support Skill Gem': True}       # класс огранённого камня -> камень ли поддержки


def find_gem(cat, item):
    """Огранённый камень из копии: английское имя — «Spark», а с монстром внутри — «Spectre: Powered Zealot». None — это не камень, или
    клиент зовёт так не один камень (по-немецки «Wiederbewaffnung I» — и Rearm I, и Rearm II): какой, по строке не узнать."""
    support, lang, line = GEMS.get((item or {}).get('cls_id')), (item or {}).get('lang'), _fold((item or {}).get('base') or '')
    if not cat or support is None or not line:
        return None
    own = ((cat.get('lang') or {}).get(lang) or {}).get('gems') or {}
    memo = cat.setdefault('_gem_lines', {})
    if (lang, support) not in memo:
        lines = {}
        for g in (cat.get('gems') or {}).values():
            if g.get('name') and (g.get('type') == 'support') == support:
                same = lines.setdefault(_fold(own.get(g['name']) or g['name']), {})
                same[g['name']] = max(same.get(g['name'], 0), g.get('level') or 0)
        memo[lang, support] = lines
    same = memo[lang, support].get(line) or {}
    found = [en for en, level in same.items() if level] or list(same)       # уровень 0 — умение предмета: камня такого не огранивают
    if found:
        return found[0] if len(found) == 1 else None
    for en, local in own.items():
        head, hole, tail = _fold(local).partition('{0}')
        if hole and line.startswith(head) and line.endswith(tail):
            inner = line[len(head):len(line) - len(tail)]
            monster = english_name(cat, lang, inner) or english_name(cat, 'en', inner)      # тайский клиент зовёт монстров по-английски
            return en.replace('{0}', monster) if monster else None
    return None


def gem_name(cat, lang, en):
    """Огранённый камень en, как его зовёт клиент языка lang; с монстром внутри — по шаблону игры и имени монстра."""
    own = (((cat or {}).get('lang') or {}).get(lang) or {}).get('gems') or {}
    for t, local in own.items() if en not in own else ():
        head, hole, tail = t.partition('{0}')
        if hole and en.startswith(head) and en.endswith(tail):
            return local.replace('{0}', client_name(cat, lang, en[len(head):len(en) - len(tail)]))
    return own.get(en) or en


def thing_word(cat, item):
    """Вещь, которую не носят (баз её класса в каталоге нет), — именем в игре, как base_word: огранённый камень, реликвия, плитка. None — имени
    игра не знает: у волшебной и редкой вещи оно сложено из слов свойств."""
    line, lang = (item or {}).get('base'), (item or {}).get('lang')
    if not cat or not line or not item.get('cls_id') or item.get('tags'):
        return None
    if item['cls_id'] in GEMS:
        en = find_gem(cat, item)
        return i18n.ItemName(gem_name(cat, i18n.SOURCE, en), en, gem=True) if en else None
    en = english_name(cat, lang, line)
    return i18n.ItemName(client_name(cat, i18n.SOURCE, en), en) if en else None


def item_words(cat, item):
    """Как назвать на странице предмет из копии или из памяти надетого: (имя, база) — словами языка страницы, а не клиента игрока; язык
    ставит вывод (i18n). Уникальный — своим именем в игре (find_unique), база — именем своей записи (base_word), вещь, которую не
    носят, — своим (thing_word). Имя редкого игра складывает из случайных слов: оно остаётся, каким его написал клиент. У предмета с
    одной строкой (обычный, волшебный, неопознанный) имя и база — одно: на странице языка клиента — его строка со словами свойств, на
    другой — база. Чего каталог не знает — как в копии."""
    name, line = (item or {}).get('name'), (item or {}).get('base')
    base = base_word(cat, item) or thing_word(cat, item)
    if base is not None and name == line:
        lang = item.get('lang')
        name = base = i18n.ItemName(line if lang == i18n.SOURCE else base, base.en, base.rec, (lang, line), base.gem)
    elif name and name != line:
        known = find_unique(cat, item.get('lang'), name, item.get('base_en')) if item.get('rarity') == 'unique' else None
        name = i18n.ItemName.short(unique_title(cat, known[0])) if known else i18n.Raw(name)
    return name, line if base is None else base


def item_title(cat, item):
    """Предмет одним словом — для списка надетого и строк «уйдёт: …»: имя, а нет его — база (item_words)."""
    name, base = item_words(cat, item)
    return name or base


def item_class(cat, item):
    """Класс предмета из копии — словом игры, которое страница покажет на своём языке (herostats.class_word); класса каталог не знает —
    словом клиента."""
    cls = (item or {}).get('cls_id')
    if not cat or not cls:
        return (item or {}).get('cls')
    import herostats        # здесь: herostats сама стоит на этом модуле
    return herostats.class_word(cat, cls)


def num(x):
    return '%g' % x


# --- свои статы билда -----------------------------------------------------------------------------------
# Таблица статов каталога (catalog/extra/stats.json) — готовый набор: каждый стат в ней собран руками из
# нескольких свойств игры («Сопротивление огню» — огонь, все стихии и два гибрида). Это не все свойства
# игры: билду на чарах хаоса нужны «уровень камней чар» и «урон хаосом», которых в наборе нет. Поэтому
# билд может завести свой стат (раздел statDefs файла билда): название и строки свойств игры, которые
# в него складываются, — любые из тех, что бывают на вещах аффиксом. Дальше свой стат живёт как готовый:
# его ставят в статы этапа и в цели по стату, паспорт вещи его считает, сравнение вещей его учитывает.

RE_STAT_ID = re.compile(r'[a-z][a-z0-9_]{0,39}')
MAX_STAT_DEFS = 60       # своих статов у билда
MAX_STAT_LINES = 12      # свойств игры в одном стате (свойство — все его строки: prop_keys)
MAX_STAT_NAME = 60       # длина названия
RE_MORE = re.compile(r'_\+%_final(?=_|$)')  # id свойства игры, которое умножает итог («На #% больше урона от чар»): is_more
ABOVE = 100              # число стата с «больше» — на сколько процентов итог выше базы: (100 + сумма) × … − 100


def is_more(gid):
    """Строка-множитель: свойство игры, чей id кончается на «_+%_final» («staff_mod_all_spell_damage_+%_final» — «На #%
    больше урона от чар») или продолжается условием («abyss_mod_spell_damage_+%_final_while_wielding_melee_weapon» — «#% more
    Spell Damage while wielding a Melee Weapon»). Так множитель помечают сами данные игры; текст «more / less» у таких строк
    сверяет проверка (test_statmore)."""
    return isinstance(gid, str) and bool(RE_MORE.search(gid))


def affix_lines(cat):
    """Строки свойств, которые бывают на вещах аффиксом: {ключ строки: (свойства игры)}. Ключ — как
    в семействах аффиксов каталога: одно свойство или два через пробел («Добавляет от # до # урона» — его
    нижнее и верхнее число). Строки, меняющие саму вещь (их уже ведёт готовый стат: «+# к броне» на
    доспехе — внутри числа «Броня: 358»), сюда не идут: в сумму героя они складываться не должны. Строки
    самоцвета в обёртке радиуса (семейство с rad) — тоже: их даёт каждый узел в радиусе. Строки флаконов
    (семейство с local) — тоже: они меняют сам флакон (восстановление, заряды; planner/flasks.py).

    Строки очернения (повелители Бездны: Аманаму, Каргал, Уламан) лежат не в семействах каталога, а в страницах
    крафта (craft.json, pages.*.desecrated). На вещи это такой же префикс или суффикс, и число идёт герою так же, —
    они здесь тоже, после строк семейств: «+1 к уровню всех камней умений» амулета свой стат берёт, как любую строку
    (2026-12-19)."""
    cache = cat.get('_affix_lines')
    if cache is None:
        # «Урон оружия» (weapondmg) строк у готовых статов не отбирает: свой стат из строки оружия остаётся, каким был
        local = {i for s in ((cat.get('stats') or {}).get('stats') or {}).values() if not s.get('own') and not s.get('weapon')
                 for i in s.get('local') or []}
        cache = {}

        def add(key):
            ids = tuple(key.split())
            if key not in cache and 1 <= len(ids) <= 2 and not local & set(ids):
                cache[key] = ids
        for fam in (cat.get('mods') or {}).values():
            if fam.get('rad') or fam.get('local'):
                # строка утерянного самоцвета в обёртке радиуса («Малые пассивные умения в радиусе также дают…»)
                # получает каждый узел в радиусе, а не герой с предмета — в стат она не складывается; строка флакона и
                # оберега (local) меняет сам предмет — его числа считает planner/flasks.py
                continue
            for key in fam.get('lines') or []:
                add(key)
        for page in (((cat.get('craft') or {}).get('pages')) or {}).values():
            for m in (page or {}).get('desecrated') or ():
                for key in m.get('lines') or () if not m.get('rad') else ():      # строка утерянного — как у семейств выше
                    add(key)
        cat['_affix_lines'] = cache
    return cache


def line_text(cat, key, lang='ru'):
    """Текст строки свойства на языке lang («#% увеличение урона хаосом»); нет — по-английски; нет
    и такого — сам ключ. У свойства из нескольких строк одного текста (prop_keys: «На #% больше урона от чар» жезла,
    посоха и фокуса) — строка игры любой из них на языке lang: своя есть хоть у одной — она. У «меньше — лучше» — строка
    уменьшения («#% уменьшение используемого количества зарядов флакона»): число стата — его размер (spelling)."""
    keys = prop_keys(cat, key) if cat else (key,)
    for less in (None, False):
        for code in (lang, 'en'):
            for k in keys:
                text = spelling(cat, code, k, less)
                if text:
                    return text
    return key


def pct_shape(shape):
    """Процентное ли число в написании строки игры: «#% увеличение урона хаосом»; у турецкого клиента знак перед числом —
    «%# Büyü Hasarı artışı»."""
    return isinstance(shape, str) and ('#%' in shape or '%#' in shape)


def is_percent(cat, key):
    """Процентная ли строка свойства («#% увеличение урона хаосом») — по её тексту на любом языке каталога."""
    for pack in (cat.get('lang') or {}).values():
        shapes = (pack.get('stats') or {}).get(key)
        if shapes:
            return pct_shape(shapes[0])
    return False


def is_flag(cat, key):
    """Свойство без числа («Физический урон от ударов удачлив»): ни в одном тексте строки, ни на одном языке каталога места
    числа нет — свойство на вещи есть или его нет."""
    shapes = [x for pack in (cat.get('lang') or {}).values() for x in (pack.get('stats') or {}).get(key) or ()]
    return bool(shapes) and not any('#' in x for x in shapes)


def plus_stats(cat):
    """Статы, число которых игра пишет со знаком «+»: «+2 к уровню всех камней умений приспешников», «+30% к сопротивлению
    огню». Знак — из формата строк аффиксов игры (fmt семейства: «+#», «+#%»): со знаком стат, у которого так пишутся все
    строки с его свойствами. Стат-свойство самой вещи (prop: энергощит, броня, дух) знака не получает: цель меряет число
    вещи («Энергетический щит: 350»), а не строку аффикса. Свой стат билда (with_stats) — по своим строкам."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    fmts = {}           # свойство игры -> как игра пишет строки, где оно есть
    for fam in ((cat or {}).get('mods') or {}).values():
        for key, fmt in zip(fam.get('lines') or (), fam.get('fmt') or ()):
            for sid in str(key).split():
                fmts.setdefault(sid, set()).add(str(fmt))
    # строки очернения (их берёт и affix_lines) — формат из страниц крафта
    for page in ((((cat or {}).get('craft') or {}).get('pages')) or {}).values():
        for m in (page or {}).get('desecrated') or ():
            for key, fmt in zip(m.get('lines') or (), m.get('fmt') or ()) if not m.get('rad') else ():
                for sid in str(key).split():
                    fmts.setdefault(sid, set()).add(str(fmt))
    out = set()
    for sid, st in table.items():
        if not isinstance(st, dict) or st.get('prop'):
            continue
        got = set()
        for prop in st.get('ids') or ():
            got |= fmts.get(prop, set())
        if got and all(f.startswith('+') for f in got):
            out.add(sid)
    return out


def num_text(x):
    """Число, как его пишет страница «Билд» (String(n) в JS): 2 — «2», 2.0 — «2», 1.5 — «1.5»."""
    return str(int(x)) if float(x).is_integer() else repr(float(x))


def stat_title(cat, g, plus=None):
    """Значение цели по стату («от +1», «от 200», «от 75%») — всегда за числом цели (min), в виде, в каком игра пишет число
    стата: «от» + число + «%» у процентного стата, у стата со знаком (plus_stats) — со знаком. Так его пишет в план и
    редактор. Своего значения у цели нет (решение автора программы 2026-12-19: строки «Подпись» в редакторе нет) — записанное в файле
    иначе («хотя бы 2», «+3») программа не читает. Без числа или со статом, которого таблица статов не знает, — как
    записано. plus — plus_stats(cat), если он уже посчитан."""
    title = g.get('title') if isinstance(g, dict) else None
    low = g.get('min') if isinstance(g, dict) else None
    if not isinstance(low, (int, float)) or isinstance(low, bool):
        return title
    st = (((cat or {}).get('stats') or {}).get('stats') or {}).get(g.get('stat'))
    if not isinstance(st, dict):
        return title
    sign = '+' if g['stat'] in (plus_stats(cat) if plus is None else plus) else ''
    return 'от %s%s%s' % (sign, num_text(low), '%' if st.get('unit') == '%' else '')


def stat_defs(cat, raw):
    """Проверяет свои статы билда (раздел statDefs). Запись — {id, name, lines, short?}: id — латинские
    буквы, цифры и подчёркивание (не как у готового стата); name — название; lines — ключи строк свойств
    игры (affix_lines), которые складываются в стат; short — короткое название для плитки. У строк одного
    стата поровну чисел: строку «от # до #» с обычной не сложить; строку-множитель («больше»: is_more) — со строкой не в
    процентах. Свойство из нескольких строк (prop_keys) — одно свойство: в lines достаточно любой его строки, предел
    MAX_STAT_LINES считает свойства, а запись для файла называет все его строки (whole_keys). Возвращает (записи для
    файла, замечания); запись с замечанием в список не идёт."""
    if raw is None:
        return [], []
    if not isinstance(raw, list) or len(raw) > MAX_STAT_DEFS:
        return [], [tr('свои статы: нужен список не длиннее %d') % MAX_STAT_DEFS]
    table = {sid for sid, s in ((cat or {}).get('stats') or {}).get('stats', {}).items() if not s.get('own')}
    known = affix_lines(cat) if cat else {}
    out, problems, ids = [], [], set()
    for d in raw:
        if not (isinstance(d, dict) and isinstance(d.get('id'), str) and RE_STAT_ID.fullmatch(d['id'])):
            problems.append(tr('свой стат: id — латинские буквы, цифры, подчёркивание'))
            continue
        sid = d['id']
        name = d.get('name').strip() if isinstance(d.get('name'), str) else ''
        where = tr('свой стат «%s»') % (name or tr('без названия'))
        if sid in ids or sid in table:
            problems.append(tr('%s: id «%s» уже занят%s') % (where, sid, tr(' готовым статом') if sid in table else ''))
            continue
        if not name or len(name) > MAX_STAT_NAME:
            problems.append(tr('%s: нужно название не длиннее %d знаков') % (where, MAX_STAT_NAME))
            continue
        lines = d.get('lines')
        if not (isinstance(lines, list) and lines and all(isinstance(x, str) for x in lines) and len(set(lines)) == len(lines)
                and prop_count(cat, lines) <= MAX_STAT_LINES):
            problems.append(tr('%s: строки свойств — список без повторов, от одной до %d') % (where, MAX_STAT_LINES))
            continue
        lost = [x for x in lines if x not in known]
        if lost:
            problems.append(tr('%s: строки свойства «%s» среди аффиксов предметов в данных игры нет') % (where, lost[0]))
            continue
        lines = whole_keys(cat, lines)
        if len({len(known[x]) for x in lines}) > 1:
            problems.append(tr('%s: строку «от # до #» нельзя сложить в один стат со строкой из одного числа') % where)
            continue
        if any(is_more(i) for x in lines for i in known[x]) and not all(
                is_percent(cat, x) for x in lines if not any(is_more(i) for i in known[x])):
            problems.append(tr('%s: строку «больше» нельзя сложить в один стат со строкой без процентов') % where)
            continue
        rec = {'id': sid, 'name': name}
        short = d.get('short')
        if short is not None:
            if not isinstance(short, str) or len(short.strip()) > MAX_STAT_NAME:
                problems.append(tr('%s: короткое название — текст не длиннее %d знаков') % (where, MAX_STAT_NAME))
                continue
            if short.strip():
                rec['short'] = short.strip()
        rec['lines'] = list(lines)
        ids.add(sid)
        out.append(rec)
    return out, problems


# --- свойства игры — статы программы ------------------------------------------------------------------------------
# Строка свойства, которая бывает на вещах аффиксом (affix_lines), — сама по себе стат программы, как строка поиска на
# сайте торговли: план ставит её id прямо в список статов этапа, в свой список слота, в цель по стату и в «даёт герою» —
# своя запись в statDefs ей не нужна. Свой стат плана — только настоящая связка из нескольких строк. Название свойства —
# строка игры на языке страницы с местом числа («#% увеличение урона хаосом»): без числа фраза на половине языков
# ломается. В таблицу статов свойство встаёт, только когда на него ссылается план (with_stats): иначе паспорт вещи,
# редкость и крафт считали бы сотни лишних статов.

RE_PROP_ID = re.compile(r'[a-z][a-z0-9_]{0,127}')
STAT_GROUPS = ('order', 'sum', 'tie')   # группы списка статов этапа (buildstage.GROUPS)


def local_mark(lang):
    """Пометка строки, меняющей саму вещь (local_…), на языке lang — та же, что в поле выбора (buildplan.prop_choices)."""
    return str.__str__(i18n.to(tr(' · на самом предмете'), lang))


def prop_key_id(key):
    """id свойства по ключу строки — само правило: каждая группа знаков не из a-z0-9 — «_», по краям «_» нет, первая не
    буква — спереди «x_» («chaos_damage_+%» — «chaos_damage»). Так id своего стата из одной строки заводил редактор —
    старые планы ссылаются на тот же id. Кому id достаётся на деле, решает prop_ids."""
    s = re.sub(r'[^a-z0-9]+', '_', str(key)).strip('_')
    return s if re.match(r'[a-z]', s) else 'x_' + s


def prop_ids(cat):
    """Свойства игры, у которых есть id: {id: ключ строки} по всем строкам affix_lines(cat). Первыми — закрепления
    каталога (stats.json, propIds: {id: ключ строки} — так строка, сменившая ключ в новой версии игры, сохраняет id),
    дальше — правило prop_key_id. id готового стата строке не достаётся (spirit — стат «Дух»); один id у нескольких
    строк — у той, чей ключ равен id (accuracy_rating), такой нет — ни у одной (stun_threshold). Строка без id входит
    в план по-старому — своим статом (statDefs)."""
    if not cat:
        return {}
    cache = cat.get('_prop_ids')
    if cache is None:
        lines = affix_lines(cat)
        stats = cat.get('stats') or {}
        ready = {sid for sid, s in (stats.get('stats') or {}).items() if not s.get('own')}
        cache, pinned = {}, set()
        pins = stats.get('propIds')
        for pid, key in (pins.items() if isinstance(pins, dict) else ()):
            if (isinstance(pid, str) and RE_PROP_ID.fullmatch(pid) and isinstance(key, str) and key in lines
                    and pid not in ready and pid not in cache and key not in pinned):
                cache[pid] = key
                pinned.add(key)
        by = {}
        for key in lines:
            if key not in pinned:
                by.setdefault(prop_key_id(key), []).append(key)
        for pid, keys in by.items():
            if pid in ready or pid in cache or not RE_PROP_ID.fullmatch(pid):
                continue
            owner = keys[0] if len(keys) == 1 else (pid if pid in keys else None)
            if owner is not None:
                cache[pid] = owner
        cat['_prop_ids'] = cache
    return cache


def prop_id(cat, key):
    """id свойства игры по ключу строки; у строки id нет (prop_ids) — None."""
    if not cat:
        return None
    back = cat.get('_prop_keys')
    if back is None:
        back = cat['_prop_keys'] = {key: pid for pid, key in prop_ids(cat).items()}
    return back.get(key)


# --- одно свойство — одна строка (задание 5 работы «Возможные свойства») ------------------------------------------------
# В 1.0 игра заменила на посохах, жезлах и фокусах «#% увеличение урона от чар» одним свойством «На #% больше урона от
# чар» — тремя свойствами игры с одним текстом (wand_…, staff_…, foci_…_+%_final). Для автора и игрока это одно свойство:
# одна строка в выдаче редактора, в составе стата, в списках этапа, на «Игре» и «Крафте». Какие строки — одно свойство,
# решают данные игры при загрузке (prop_groups), не список руками.

def _group_lang(cat):
    """Язык, текстом которого сводятся строки в свойство: английский (язык самой игры), а нет его в каталоге — первый по
    алфавиту (у проверочного каталога бывает один русский слой)."""
    packs = (cat or {}).get('lang') or {}
    return 'en' if 'en' in packs else (sorted(packs)[0] if packs else None)


def prop_groups(cat):
    """Свойства игры из нескольких строк: {ключ строки: (ключи свойства по алфавиту)} — только у свойств, где строк больше
    одной. Строки аффиксов (affix_lines) с одним текстом игры и одним числом чисел, из которых ни одна не меняет саму вещь
    (local_…), — одно свойство. Пары «общая / local_…» (меткость, скорость атаки, шанс крита) — две строки: строка самой
    вещи — другое по смыслу. Строка без текста ни с чем не сводится. Раз на каталог."""
    if not cat:
        return {}
    cache = cat.get('_prop_groups')
    if cache is None:
        code = _group_lang(cat)
        texts = ((((cat.get('lang') or {}).get(code) or {}).get('stats')) or {}) if code else {}
        by = {}
        for key, ids in affix_lines(cat).items():
            if any(str(i).startswith('local_') for i in ids):
                continue
            shapes = texts.get(key)
            if not shapes or not isinstance(shapes[0], str):
                continue
            by.setdefault((shapes[0], len(ids)), []).append(key)
        cache = {}
        for keys in by.values():
            if len(keys) > 1:
                keys = tuple(sorted(keys))
                for k in keys:
                    cache[k] = keys
        cat['_prop_groups'] = cache
    return cache


def prop_keys(cat, key):
    """Ключи строк свойства, в которое входит строка key (prop_groups); свойство из одной строки — (key,)."""
    return prop_groups(cat).get(key) or (key,)


def prop_main(cat, key):
    """Основной ключ свойства строки key — тот, чей id свойства (prop_id) меньше всех по алфавиту: правило от порядка таблиц
    игры не зависит («На #% больше урона от чар» — foci_mod_all_spell_damage_+%_final). Ни у одной строки свойства id нет —
    первый ключ по алфавиту; свойство из одной строки — сам key."""
    keys = prop_keys(cat, key)
    if len(keys) == 1:
        return key
    named = sorted((pid, k) for k in keys for pid in [prop_id(cat, k)] if pid)
    return named[0][1] if named else keys[0]


def main_id(cat, sid):
    """id свойства целиком: id любой строки свойства из нескольких (prop_ids) — id его основного ключа (prop_main);
    любой другой id — как есть. Так план, где назван id любой из строк, читает свойство целиком."""
    key = prop_ids(cat).get(sid) if cat and isinstance(sid, str) else None
    if key is None or len(prop_keys(cat, key)) == 1:
        return sid
    return prop_id(cat, prop_main(cat, key)) or sid


def prop_count(cat, keys):
    """Сколько свойств игры в строках keys (строки одного свойства — одно)."""
    return len({prop_main(cat, k) for k in keys})


def whole_keys(cat, keys):
    """Строки keys, где у каждого свойства — все его строки (prop_keys): недостающие встают за первой строкой свойства,
    по алфавиту; порядок свойств — как в keys, повторов нет. Так запись своего стата называет свойство целиком, и файл
    читает и программа, которая свойства из нескольких строк не знает."""
    out = []
    for k in keys:
        for kk in prop_keys(cat, k):
            if kk not in out:
                out.append(kk)
    return out


def same_stats(cat, raw):
    """План, где каждое свойство игры названо одним id (main_id): id любой строки свойства из нескольких — в списках статов
    этапов и их слотов, в цели по стату и в «даёт» (целей маршрута и билда, вариантов награды) — становится id свойства;
    два id одного свойства в одном списке — одна запись, первая (в «даёт» — первое число). id, который план назвал своим
    статом (statDefs), не трогается: запись плана главнее. Менять нечего — тот же объект; иначе — новый план, исходный не
    меняется (меняются копии затронутых частей). raw — как у stat_places (план, файл билда, присланные разделы)."""
    if not isinstance(raw, dict) or not prop_groups(cat):
        return raw
    named = {d.get('id') for d in raw.get('statDefs') if isinstance(d, dict)} if isinstance(raw.get('statDefs'), list) else set()
    changed = [False]

    def to(sid):
        if not isinstance(sid, str) or sid in named:
            return sid
        m = main_id(cat, sid)
        if m != sid and m not in named:
            changed[0] = True
            return m
        return sid

    def one_list(seq, seen):
        out = []
        for x in seq:
            sid = x.get('id') if isinstance(x, dict) else x
            new = to(sid)
            if isinstance(new, str) and new in seen:
                changed[0] = True
                continue
            if isinstance(new, str):
                seen.add(new)
            out.append(dict(x, id=new) if isinstance(x, dict) and new != sid else new if new != sid else x)
        return out

    def stat_list(lst):
        seen = set()
        if isinstance(lst, dict):
            return dict(lst, **{g: one_list(lst[g], seen) for g in STAT_GROUPS if isinstance(lst.get(g), list)})
        if isinstance(lst, list):
            return one_list(lst, seen)
        return lst

    def gives(d):
        if not isinstance(d.get('gives'), dict):
            return d
        out = {}
        for k, v in d['gives'].items():
            m = to(k)
            if m in out:
                changed[0] = True
                continue
            out[m] = v
        return dict(d, gives=out)

    def goal(g):
        if not isinstance(g, dict):
            return g
        g = gives(g)
        if 'stat' in g:
            g = dict(g, stat=to(g['stat']))
        if isinstance(g.get('options'), list):
            g = dict(g, options=[gives(o) if isinstance(o, dict) else o for o in g['options']])
        return g

    out = dict(raw)
    if isinstance(raw.get('stages'), list):
        stages = []
        for st in raw['stages']:
            if isinstance(st, dict):
                st = dict(st)
                if 'stats' in st:
                    st['stats'] = stat_list(st['stats'])
                if isinstance(st.get('slotStats'), dict):
                    st['slotStats'] = {slot: stat_list(lst) for slot, lst in st['slotStats'].items()}
            stages.append(st)
        out['stages'] = stages
    if isinstance(raw.get('seek'), list):
        out['seek'] = [dict(r, stats=stat_list(r['stats'])) if isinstance(r, dict) and 'stats' in r else r for r in raw['seek']]
    if isinstance(raw.get('goals'), list):
        out['goals'] = [goal(g) for g in raw['goals']]
    if isinstance(raw.get('route'), dict) and isinstance(raw['route'].get('goals'), list):
        out['route'] = dict(raw['route'], goals=[goal(g) for g in raw['route']['goals']])
    return out if changed[0] else raw


def is_prop(cat, sid):
    """Стат sid таблицы статов каталога — свойство игры (запись с line: with_stats), а не готовый стат и не стат автора."""
    return bool(((((cat or {}).get('stats') or {}).get('stats') or {}).get(sid) or {}).get('line'))


def prop_one(cat, sid):
    """Свойство игры, чьё название рядом со значением пишется строкой игры со значением на месте числа (задание 2
    stat-props, i18n.fill): стат таблицы из одной строки игры (запись с line), в русской строке которой одно место числа
    «#». Готовые статы, свои статы автора, строки с двумя «#» («от # до #») и без «#» — нет."""
    key = ((((cat or {}).get('stats') or {}).get('stats') or {}).get(sid) or {}).get('line')
    return bool(key) and line_text(cat, key).count('#') == 1


_PLUS_OF = []       # [(каталог, plus_stats каталога)] — последние посчитанные: каталог плана меняется редко


def prop_plus(cat, sid):
    """Знак числа свойства игры в его строке (поправка П2 ведущего к заданию 2): True — игра пишет строку «+#» / «+#%»
    («+1 к уровню всех камней умений чар хаоса», «+11% к сопротивлению хаосу»), False — без знака («25% увеличение урона
    от чар», «Дарует 5 здоровья за каждого убитого врага»). Источник — формат семейства, как у plus_stats; посчитано раз
    на каталог (держатся два последних)."""
    for held, plus in _PLUS_OF:
        if held is cat:
            return sid in plus
    plus = plus_stats(cat)
    _PLUS_OF[:] = [(cat, plus)] + _PLUS_OF[:1]
    return sid in plus


def inline_from(num):
    """Порог внутри строки игры — своим ключом перевода (поправка П1 ведущего к заданию 2): по-русски «от 15%», как
    снаружи, а на других языках — слово, которое встаёт после служебного слова строки перед «#» и в её начало («aumentado
    un mínimo de 15%», «aumentada em no mínimo 15%», «have at least 15%»). Второй вид (поправка П5) — для строки, где
    прямо перед «#» стоит слово из списка языка (boundAfter): «увеличенный на минимум 15% урон», «Ganas un mínimo de 15
    de vida», «de pas moins de 15%»; какой вид встаёт, решает i18n.fill по самой строке. Порог вне строки игры — «от %s»,
    как было."""
    return i18n.Bound(tr('от %s##в строке игры') % num, tr('минимум %s##в строке игры') % num)


def inline_up_to(num):
    """Потолок внутри строки игры — своим ключом перевода (как inline_from): «до 7% увеличение урона хаосом»; второй вид
    — «Здоровье похищается на максимум 7% быстрее»."""
    return i18n.Bound(tr('до %s##в строке игры') % num, tr('максимум %s##в строке игры') % num)


def inline_title(g, title):
    """Значение цели по стату g для места числа в строке игры: заголовок, который пишет редактор («от 10%», «от +1»:
    stat_title — «от» + число цели + «%» у процентного стата, со знаком или без), — порог своим ключом перевода
    (inline_from); записанное автором иначе — как есть."""
    low = g.get('min') if isinstance(g, dict) else None
    if not isinstance(title, str) or isinstance(title, i18n.Text) or not isinstance(low, (int, float)) or isinstance(low, bool):
        return title
    num = num_text(low)
    for sign in ('', '+'):
        for unit in ('', '%'):
            shown = 'от %s%s' % (sign + num, unit)
            if title == shown:
                return inline_from(sign + num + unit)
    return title


def from_value(name, num):
    """Порог рядом с названием стата: у свойства игры с одним местом числа (i18n.PropName) — на месте его числа, своими
    словами перевода (inline_from) и со знаком строки (i18n.with_value); у остальных — «уровень умений приспешников от
    +3», как было."""
    return i18n.with_value(name, inline_from(num), tr('%s от %s') % (name, num))


def prop_label(cat, key, lang=i18n.SOURCE):
    """Название свойства игры на языке lang — строка игры как есть, с местом числа (line_text); у строки, меняющей саму
    вещь (local_…), — с пометкой, как в поле выбора («#% повышение скорости атаки · на самом предмете»)."""
    text = str.__str__(line_text(cat, key, lang))
    if str(key).startswith('local_'):
        text += local_mark(lang)
    return text


def _prop_name(text):
    """Название, которое редактор давал своему стату из одной строки (propName страницы «Билд»): строка без «+ # %»,
    пробелы сжаты, первая буква заглавная, не длиннее 60 знаков — и без пробела, на который попал обрез: def_prop сверяет
    название плана без пробелов по краям."""
    t = re.sub(r'\s+', ' ', re.sub(r'[+#%]', ' ', text)).strip()
    return (t[:1].upper() + t[1:])[:MAX_STAT_NAME].strip()


def prop_names(cat, key):
    """Все названия, которые редактор мог дать своему стату из этой одной строки: на каждом языке каталога, с пометкой
    «на самом предмете» и без неё (страница её убирала, но на каком языке её писали, неизвестно). Написание — любое и ещё раз
    с «#» на месте чисел самого текста, а перенос строки — двумя знаками «\\n»: до 22.12.2026 таблица фраз писала их так, и
    первым могло стоять другое."""
    import itemstats
    out = set()
    for code, pack in ((cat or {}).get('lang') or {}).items():
        for shape in ((pack or {}).get('stats') or {}).get(key) or ():
            if not isinstance(shape, str):
                continue
            seen = shape.replace('\n', '\\n')
            for text in {shape, seen, itemstats.search_form(shape), itemstats.search_form(seen)}:
                out.add(_prop_name(text))
                if str(key).startswith('local_'):
                    out.add(_prop_name(text + local_mark(code)))
    return out


def def_prop(cat, d):
    """Ключ строки, если запись своего стата плана (statDefs) — на деле свойство игры: одна строка, короткого названия нет,
    название — то, что давал ей редактор (prop_names) на любом языке каталога, id — тот, что редактор выводит из id строки
    (prop_derived: он сам, его первые 34 знака, они же с «_N»). Такую запись редактор заводил сам, когда свойство выбирали в
    список: программа читает её как свойство (название — строка игры), файл плана при этом не меняется. Запись под id
    строки по правилу (prop_ids) лишняя — свойство и так стат программы под этим id: редактор её не показывает и при записи
    билда убирает (buildplan.defs_kept). Запись под другим выведенным id (обрезанным до 34 знаков прежним редактором; с
    «_2», когда id свойства занят связкой автора — задание 3) — имя, под которым план держит свойство: она остаётся в файле,
    в «Своих статах» её нет. Иначе None — стат автора: несколько строк, своё название, короткое название или свой id
    (стат, заведённый полем «Добавить свой стат», — «own_…», он стат автора и с одной строкой)."""
    if not isinstance(d, dict) or not isinstance(d.get('id'), str) or (isinstance(d.get('short'), str) and d['short'].strip()):
        return None
    lines = d.get('lines')
    if not (isinstance(lines, list) and len(lines) == 1 and isinstance(lines[0], str)):
        return None
    key = lines[0]
    if key not in affix_lines(cat) or not prop_derived(cat, key, d['id']):
        return None
    name = d['name'].strip() if isinstance(d.get('name'), str) else ''
    return key if name and name in prop_names(cat, key) else None


def prop_derived(cat, key, sid):
    """Выведен ли id sid редактором из строки key: id строки (prop_id; у закреплённой — закреплённый) или id по правилу
    ключа (prop_key_id) — сам, его первые 34 знака (так обрезал прежний редактор), они же или он сам с «_N» (id был
    занят)."""
    for base in {x for x in (prop_id(cat, key), prop_key_id(key)) if x}:
        for head in (base, base[:34]):
            if sid == head or (sid.startswith(head + '_') and sid[len(head) + 1:].isdigit()):
                return True
    return False


def def_alias(cat, d):
    """Запись-свойство (def_prop) не под id своей строки: id, под которым план держит свойство, — она нужна файлу. None —
    не запись-свойство или id по правилу (такая запись лишняя)."""
    key = def_prop(cat, d)
    return key if key is not None and prop_id(cat, key) != d['id'] else None


def layers_of(ids):
    """Запись таблицы статов по свойствам игры его строк (свой стат, свойство-стат): {ids} — свойства, что идут в стат
    числом и складываются; есть строки-множители (is_more) — и {more, above}: они — слой more модели героя
    (heromodel.totals), а число стата — на сколько процентов итог выше базы (ABOVE): (100 + сумма остальных) × произведение
    (1 + множитель / 100) − 100. Значения одного свойства игры со всех источников складываются, разные свойства игры
    перемножаются (жезл и фокус — два множителя)."""
    ids = list(dict.fromkeys(ids))
    rec = {'ids': [i for i in ids if not is_more(i)]}
    more = [i for i in ids if is_more(i)]
    if more:
        rec['more'], rec['above'] = more, ABOVE
    return rec


def prop_record(cat, key):
    """Запись таблицы статов для свойства игры — та же, что у своего стата из этого свойства (layers_of: ids, у «больше» —
    more и above; scale 0.5 у строки «от # до #»: в стат идёт среднее; unit «%» у процентной; own), и line — основной ключ
    свойства (prop_main): «свойство игры, не стат автора»; flag — у свойства без числа (is_flag). Свойство из нескольких
    строк — все его строки."""
    lines = affix_lines(cat)
    keys = [k for k in prop_keys(cat, key) if k in lines] or [key]
    rec = dict(layers_of(i for k in keys for i in lines[k]), own=True)
    if len(lines[key]) == 2:
        rec['scale'] = 0.5
    if is_percent(cat, key):
        rec['unit'] = '%'
    if is_flag(cat, key):
        rec['flag'] = True
    rec['line'] = prop_main(cat, key)
    return rec


def stat_places(raw):
    """Где план ссылается на статы: [(место, id стата)] по порядку. Места: списки статов этапов («stage:<этап>»; прежний
    вид — список, новый — группы order / sum / tie; запись — id или {id, cap}) и свои списки слотов этапа
    («stage:<этап>/<слот>», самоцветы тоже), «Ищем» мест («seek:<место>»), цели по стату (stat) и «даёт герою» целей (gives) и вариантов награды с
    выбором (options[].gives) — местом стоит id цели. raw — план, каким его собирает planfiles.compose (цели маршрута —
    вместе с целями билда), план в рабочем виде (core.norm_plan), файл билда или маршрута, шаблон кампании или разделы,
    присланные страницей: тогда цели маршрута — в route.goals."""
    out = []

    def entry(where, x):
        sid = x.get('id') if isinstance(x, dict) else x
        if isinstance(sid, str):
            out.append((where, sid))

    def stat_list(where, lst):
        if isinstance(lst, dict):
            for g in STAT_GROUPS:
                for x in lst.get(g) if isinstance(lst.get(g), list) else ():
                    entry(where, x)
        elif isinstance(lst, list):
            for x in lst:
                entry(where, x)

    def gives(where, d):
        for sid in d.get('gives') if isinstance(d.get('gives'), dict) else ():
            entry(where, sid)

    raw = raw if isinstance(raw, dict) else {}
    for st in raw.get('stages') if isinstance(raw.get('stages'), list) else ():
        if isinstance(st, dict):
            stat_list('stage:%s' % st.get('id'), st.get('stats'))
            for slot, lst in (st.get('slotStats') if isinstance(st.get('slotStats'), dict) else {}).items():
                stat_list('stage:%s/%s' % (st.get('id'), slot), lst)
    for r in raw.get('seek') if isinstance(raw.get('seek'), list) else ():
        if isinstance(r, dict):
            stat_list('seek:%s' % r.get('slot'), r.get('stats'))
    route = raw.get('route') if isinstance(raw.get('route'), dict) else {}
    for goals in (raw.get('goals'), route.get('goals')):
        for g in goals if isinstance(goals, list) else ():
            if not isinstance(g, dict):
                continue
            where = g.get('id')
            entry(where, g.get('stat'))
            gives(where, g)
            for opt in g.get('options') if isinstance(g.get('options'), list) else ():
                if isinstance(opt, dict):
                    gives(where, opt)
    return out


def stat_refs(raw):
    """На какие статы ссылается план (stat_places): [id] в порядке первого упоминания."""
    return list(dict.fromkeys(sid for _, sid in stat_places(raw)))


_ENGLISH = re.compile(r'^[^()]*\(([^()]*)\)\s*$')


def english(title):
    """Английское имя из названия вида «Русское (English)» — так в плане названы умения и предметы. По нему
    вещь плана узнаётся в данных игры. Название другого вида («любой», «Ростовой щит (Tower Shield): жёлтый»)
    возвращается как есть: это не название из игры."""
    m = _ENGLISH.match(title or '')
    return (m.group(1) if m else (title or '')).strip()


_TITLE_EN = re.compile(r'^[^()]*\(([^()]*)\)')


def title_names(title):
    """Название цели-предмета «Русское (English): приписка» -> (местное строчными, английское); у названия не из
    игры английского нет. Так же название читает узнавание скопированного предмета (slotwear._names)."""
    t = title if isinstance(title, str) else ''
    m = _TITLE_EN.match(t)
    return _own_words(t).lower(), (m.group(1).strip() if m else '')


def _own_words(title):
    """Слова названия до скобки и двоеточия, как записаны: «Короткий меч (Shortsword): с огнём» -> «Короткий меч»."""
    return title.split(' (', 1)[0].split(':', 1)[0].strip()


def _item_index(cat):
    """Слова, которыми игра называет вещь слота, — без регистра (_fold): {слово: ('base', английское название базы) | ('group',
    описание базы группы — base_groups) | ('unique', английское имя уникального)}. База — по английскому названию; группа — ещё по
    слову класса у клиента любого языка («Сапоги», «Boots», «Stiefel»); уникальный — по имени на любом языке."""
    if cat.get('_item_words') is None:
        uniques, out = cat.get('uniques') or {}, {}
        for pack in (cat.get('lang') or {}).values():
            for local, en in (((pack or {}).get('uniques') or {}).items() if isinstance(pack, dict) else ()):
                name = next((x for x in ([en] if isinstance(en, str) else en or ()) if x in uniques), None)
                if name:
                    out.setdefault(_fold(local), ('unique', name))
        out.update((_fold(en), ('unique', en)) for en in uniques)
        out.update((word, ('group', spec)) for word, spec in base_groups(cat)['words'].items())
        out.update((_fold(b['name']), ('base', b['name'])) for b in (cat.get('bases') or {}).values() if b.get('name'))
        cat['_item_words'] = out
    return cat['_item_words']


def item_named(cat, title):
    """Что игра зовёт названием цели-предмета: ('base', английское название) — одна база, ('group', описание базы) — группа игры
    (base_groups), ('unique', английское имя) — уникальный предмет; (None, None) — ничто из этого: общее название нескольких баз
    (family) или слова не из игры. Решает имя в скобке — «Короткий меч (Shortsword)»; нет его, или игра такого не знает, — слова до
    скобки или двоеточия: «Shortsword», «Сапоги». Остальное — приписка автора, она ничего не меняет: «Короткий меч (Shortsword): с
    огнём», «Shortsword: с огнём», «Сапоги (жёлтые)». Регистр не важен: названия вписывают и руками. Важен он там, где имя
    уникального — ещё и слово из названий баз: «Защитник» — щит (Dionadair), «защитник» — и «Почтенный защитник»."""
    if not cat or not isinstance(title, str):
        return None, None
    memo = cat.setdefault('_item_named', {})
    if title not in memo:
        local, en = title_names(title)
        words = _item_index(cat)
        said = next((words[w] for w in (_fold(en), _fold(local)) if w in words), (None, None))
        if said[0] == 'unique' and _fold(en) not in words:
            packs = [cat, *(p for p in (cat.get('lang') or {}).values() if isinstance(p, dict))]
            if not any(_own_words(title) in (p.get('uniques') or {}) for p in packs) and family(cat, title):
                said = None, None
        memo[title] = said
    return memo[title]


def item_base(cat, title):
    """Английское название базы, которую цель-предмет называет точно (item_named); None — не одну базу."""
    kind, name = item_named(cat, title)
    return name if kind == 'base' else None


def slot_classes(slot):
    """Классы предметов, которые слот носит за забег: у места игры — всё, что игра в него пускает (places: takes); у
    слота, записанного автором, — по его периодам (wear), у слота старого вида — его список."""
    if isinstance((slot or {}).get('takes'), list):
        return [c for c in slot['takes'] if isinstance(c, str)]
    out = []
    for per in (slot or {}).get('wear') or []:
        for c in (per.get('classes') if isinstance(per, dict) else None) or []:
            if isinstance(c, str) and c not in out:
                out.append(c)
    return out or [c for c in (slot or {}).get('classes') or [] if isinstance(c, str)]


GROUP_SEP = ' · '         # класс и род базы в названии группы: «Шлемы · Энергощит (Helmet · Energy Shield)»


def _class_pool(cat, cls, kind=None):
    """Базы класса cls (и рода kind, если он назван), которые знает клиент игры (есть в слое языка каталога: без названия в
    клиенте — заготовка, её не найти), без наград (demigods)."""
    packs = [pk.get('bases') or {} for pk in ((cat or {}).get('lang') or {}).values() if isinstance(pk, dict)]
    return [b for b in ((cat or {}).get('bases') or {}).values()
            if b.get('class') == cls and b.get('name') and 'demigods' not in (b.get('tags') or ())
            and (kind is None or kind in (b.get('tags') or ())) and any(b['name'] in p for p in packs)]


def group_bases(cat, cls, kind=None):
    """Базы группы — класса cls (и рода kind, если он назван): из тех, что знает клиент, — которые найдёт игрок
    (basepick.choice)."""
    return basepick.choice(_class_pool(cat, cls, kind))


def class_codes(cat, every=False):
    """Классы предметов, чей id в данных игры — не слово, и их английское слово: {«CrestShield»: «Crest Shield», «AssassinCoin»:
    «Coin», «UtilityFlask»: «Charm», «Warstaff»: «Quarterstaff»}. Слово — английского клиента («Item Class: Crest Shields») в
    единственном числе, как id остальных классов («Sceptre»). Id — само слово, когда клиент пишет его же, во множественном числе
    («Body Armours», «Staves», «Foci»). Только классы, у которых есть базы: остальных планы не называют. every — и они
    («SmallRelic»: «Small Relic»): окно F2 говорит о такой вещи «класс не из плана» (itemcopy.compare)."""
    if not cat:
        return {}
    memo = '_class_words' if every else '_class_codes'
    if cat.get(memo) is None:
        said = {}
        for word, cid in ((((cat.get('lang') or {}).get('en') or {}).get('classes')) or {}).items():
            said.setdefault(cid, word)
        out = {}
        for cid in sorted(said if every else {b.get('class') for b in (cat.get('bases') or {}).values() if b.get('class')}):
            word = said.get(cid)
            if not word or word.lower().startswith(cid.lower()[:-2]):
                continue
            for many, one in (('staves', 'staff'), ('ies', 'y'), ('ches', 'ch'), ('s', '')):
                if word.endswith(many) and not word.endswith('ss'):
                    word = word[:-len(many)] + one
                    break
            out[cid] = word
        cat[memo] = out
    return cat[memo]


def base_groups(cat):
    """Группы баз, которые даёт сама игра, — что цель-предмет может назвать вместо одной базы: любая база класса
    («Скипетры (Sceptre)») и, у класса с базами разных родов (доспехи), любая база класса этого рода («Шлемы ·
    Энергощит (Helmet · Energy Shield)»). Название — словами игры, парой «Русское (English)», как у баз: класс —
    словом клиента из строки «Класс предмета» и классом игры по-английски, а где его id — не слово, словом английского
    клиента (class_codes; так класс назван и в карточке слота редактора: «Скипетры (Sceptre)», «Гербовые щиты (Crest
    Shield)»), род — как базы защиты этапа (buildplan.kinds). Ни одна группа не заводится
    руками: новый класс или род в данных игры — новая группа. {'rows': {класс: [{name, spec — описание базы
    («Sceptre», «Helmet int_armour»), n — сколько баз, gone — ни одной из них не получить (basepick.real: класс ещё не вышел,
    «Цепы (Flail)»): такую группу узнают, но не предлагают}]}, 'words': {слово без регистра (_fold): описание базы}} — чем группу
    называют в плане (item_named): обе половины её названия, код игры — так её писала прежняя программа («CrestShield»: план с
    ней читается, group_now) — и слово класса у клиента любого языка («Boots», «Stiefel»)."""
    if not cat:
        return {'rows': {}, 'words': {}}
    if cat.get('_groups') is not None:
        return cat['_groups']
    import buildplan        # здесь: роды баз и их названия — у страницы «Билд», а она сама стоит на этом модуле
    packs = cat.get('lang') or {}
    ru = packs.get('ru') or {}
    words = {}
    for word, cid in (ru.get('classes') or {}).items():
        words.setdefault(cid, word)
    for cid, word in (ru.get('classNames') or {}).items():
        words.setdefault(cid, word)
    kinds = {lang: {k['id']: k['label'] for k in buildplan.kinds(cat, lang)} for lang in ('ru', 'en')}
    rows, said = {}, {}
    names, codes = {b.get('name') for b in (cat.get('bases') or {}).values()}, class_codes(cat)

    def row(name, desc, bases):
        rec = {'name': name, 'spec': desc, 'n': len({b['name'] for b in bases})}
        return rec if any(basepick.real(b) for b in bases) else dict(rec, gone=True)
    for cls in sorted({b.get('class') for b in (cat.get('bases') or {}).values() if b.get('class')}):
        en, word = codes.get(cls, cls), words.get(cls)
        if en in names:
            en = cls        # слово клиента занято базой («Fishing Rod») — остаётся id: группу с ним не предлагают (gone)
        # класс, который назван так же, как база, группой не назвать: название читалось бы как эта база
        everyone = _class_pool(cat, cls) if word and en not in names else []
        if not everyone:
            continue
        out = [row('%s (%s)' % (word, en), cls, group_bases(cat, cls))]
        plain = [b for b in everyone if not basepick.made(b)] or everyone
        present = [k for k in kinds['ru'] if k in kinds['en'] and any(k in (b.get('tags') or ()) for b in plain)]
        for k in present if len(present) > 1 else ():
            out.append(row('%s%s%s (%s%s%s)' % (word, GROUP_SEP, kinds['ru'][k], en, GROUP_SEP, kinds['en'][k]),
                           '%s %s' % (cls, k), group_bases(cat, cls, k)))
        rows[cls] = out
        for r in out:
            local, key = title_names(r['name'])
            for x in filter(None, (key, local, cls + key[len(en):])):
                said.setdefault(_fold(x), r['spec'])
    for pack in packs.values():
        for x, cls in (((pack or {}).get('classes') or {}).items() if isinstance(pack, dict) else ()):
            if cls in rows:
                said.setdefault(_fold(x), cls)
    cat['_groups'] = {'rows': rows, 'words': said}
    return cat['_groups']


def base_title(cat, en):
    """Название базы словами игры, как его пишет план: «Гремящий скипетр (Rattling Sceptre)»; нет русского — английское."""
    return pair(((((cat or {}).get('lang') or {}).get('ru') or {}).get('bases') or {}).get(en), en)


def base_level(idx, en):
    """С какого уровня зоны база падает (младшая из тех, что с таким названием падают)."""
    return min([b.get('level') or 1 for b in basepick.falling((idx.get('bases') or {}).get(en) or [])] or [1])


def skill_title(cat, en):
    """Название умения словами игры, как его пишет план: «Приспешник скелет-воин (Skeletal Warrior)»."""
    return pair(((((cat or {}).get('lang') or {}).get('ru') or {}).get('gems') or {}).get(en), en)


_TWICE = re.compile(r'(.+?) \(\1\)(?=$|[ :;,.])')         # «Crater (Crater)», дальше — конец или слова автора: «…: 5 ур.»
_NAMED = re.compile(r'(.+?) \(([^()]+)\)(?=$|[ :;,.])')


def renamed(cat, title, item=False):
    """Название вещи игры (item — предмета, иначе камня), записанное именем, которое игра с тех пор сменила, — с нынешним: «Наряд
    аскета (Ascetic Garb)» — с 1.0.1 «Одеяние аскета (Ascetic Garb)». Прежние имена — запись каталога (namesWas русского слоя:
    {English: [имена]}, catalog/extra/lang-ru.json): ими названия писала в план программа тех версий игры. Меняется одно имя, слова
    автора — как записаны. Предмет без пары («Наряд аскета») — так же, если сейчас это слово не называет ни одной базы
    (named_bases): «Фальшион» — имя другой базы."""
    was = (((cat or {}).get('lang') or {}).get('ru') or {}).get('namesWas') or {}
    word, en = title_names(title)
    called = lambda x: any(old.lower() == word for old in was.get(x) or ())       # noqa: E731
    if not called(en):
        en = next((x for x in was if called(x)), None) if item else None
        if en is None or named_bases(cat, title)[1]:
            return title
    now = next((t for t in ((base_title(cat, en), unique_title(cat, en)) if item else (skill_title(cat, en),)) if t != en), None)
    text = title.strip()
    return _own_words(now) + text[len(_own_words(text)):] if now else title


def title_now(cat, title, item=False):
    """Название камня (item — предмета), каким его пишет программа теперь. Прежняя не знала части русских названий и писала в
    план одно слово: «Crater (Crater)» — из списка камней, «Parry» — у умения, которое приходит от предмета или восхождения само.
    Название узнаётся по английскому: «Кратер (Crater)», «Парирование (Parry)», а чего и русский клиент не перевёл — «Blazing
    Glare»; слова автора после названия остаются. Умение предмета с прежним именем («Реквием (Requiem)») — с именем, какое пишет на
    предмете игра: «Сочинение реквиема (Requiem)»; база — с именем той, что падает (base_now); вещь, которую игра переименовала, — с
    нынешним именем (renamed). Всё остальное, и слово дважды не из игры, — как записано."""
    if not isinstance(title, str):
        return title
    title = renamed(cat, title, item)
    en = title.strip()
    m = _TWICE.match(en)
    if m:
        en, more = m.group(1), en[m.end():]
        if item:
            known = cat and (en in (fact_index(cat).get('bases') or {}) or en in (cat.get('uniques') or {}))
            now = next((t for t in (base_title(cat, en), unique_title(cat, en)) if t != en), en)
        else:
            known, now = any(g.get('name') == en for g in ((cat or {}).get('gems') or {}).values()), skill_title(cat, en)
        return now + more if known else title
    if item or not cat:
        return group_now(cat, base_now(cat, title)) if item else title
    m, more = _NAMED.match(en), ''
    if m:
        former = (((cat.get('lang') or {}).get('ru') or {}).get('gemsOther') or {}).get(m.group(2)) or ()
        if m.group(1) not in former or any(g.get('type') == 'support' and g.get('name') == m.group(2) for g in (cat.get('gems') or {}).values()):
            return title
        en, more = m.group(2), en[m.end():]
    rec = fact_index(cat)['gems'].get(en)
    return skill_title(cat, en) + more if rec and rec['level'] < 1 and not (m and rec.get('ascendancy')) else title


def base_now(cat, title):
    """Название предмета title, где база записана именем другой её записи («Скипетр святыни (Shrine Sceptre)» — так до 24.12.2026 её звала
    сама программа), — с именем той, что падает: «Храмовый скипетр (Shrine Sceptre)» (basesOther слоя языка — basepick). Меняется одно
    имя, остальное — как записано. Без пары («Скипетр святыни») — так же, но имя, которым сейчас зовут какую-нибудь базу, остаётся."""
    text, (word, en) = title.strip(), title_names(title)
    packs = [p for p in ((cat or {}).get('lang') or {}).values() if isinstance(p, dict) and p.get('bases')]
    mine = {en} if any(en in p['bases'] for p in packs) else None       # какие базы названы: по паре — одна, без неё — любая
    for p in packs:
        for base, more in (p.get('basesOther') or {}).items():
            if (mine is None or base in mine) and any(ids and x.lower() == word for x, ids in more.items()):
                now = any((x or '').lower() == word for q in packs for b, x in q['bases'].items() if mine is None or b in mine)
                own = text.split(' (', 1)[0].split(':', 1)[0].rstrip()          # само имя, буква в букву: у строчных длина бывает другой
                return title if now else p['bases'][base] + text[len(own):]
    return title


def group_now(cat, title):
    """Название предмета title — группа класса («любая база»), чьё английское слово прежняя программа писала кодом игры, — со словом
    клиента: «Гербовые щиты (CrestShield)» → «Гербовые щиты (Crest Shield)», «… (CrestShield · Armour / Energy Shield): жёлтый» — так же.
    Меняется одно это слово; всё прочее — как записано."""
    m = re.search(r' \(([^()·]+?)(?= ·|\))', title)
    word = class_codes(cat).get(m.group(1)) if m else None
    if not word or not any('(%s' % word in r['name'] for r in base_groups(cat)['rows'].get(m.group(1)) or ()):
        return title        # такой группы нет: это имя какой-то вещи
    return title[:m.start(1)] + word + title[m.end(1):]


# Классы, чью группу программа до 1.0.1.3 писала кодом игры и только так узнаёт: слова флаконов и оберегов она знала.
CODED = ('AssassinCoin', 'CrestShield', 'FishingRod', 'TowerShield', 'TrapTool', 'Warstaff')


def groups_stored(cat, goals):
    """Цели билда, какими они ложатся в файл плана: группа класса — с кодом игры в скобках, «Гербовые щиты (CrestShield)», — обратно
    group_now. Так план читает и прежняя программа (слова «Crest Shield» она не знает, и цель перестала бы узнавать вещь), а запись, в
    которой ничего не правили, остаётся в файле знак в знак. Менять нечего — те же цели."""
    back = {word: cls for cls, word in class_codes(cat).items() if cls in CODED}
    rows, out = base_groups(cat)['rows'], []
    for g in goals:
        title = g.get('title') if isinstance(g, dict) and g.get('slot') and not g.get('part') else None
        m = re.search(r' \(([^()·]+?)(?= ·|\))', title) if isinstance(title, str) else None
        cls = back.get(m.group(1)) if m else None
        if cls and any('(' + m.group(1) in r['name'] for r in rows.get(cls) or ()):
            g = dict(g, title=title[:m.start(1)] + cls + title[m.end(1):])
        out.append(g)
    return out if any(a is not b for a, b in zip(out, goals)) else goals


def family_now(cat, key):
    """Семейство свойства key («имя в таблице игры|сторона|свойства|часть») в этом каталоге: оно само, а нет его — то, что
    с тем же именем, стороной и частью, если такое одно: обновление игры даёт свойству другие числа и слова. «Огромная
    форма (Hulking Form)» до 1.0.1 — «#% к силе малых пассивных умений», с 1.0.1 — своё свойство. Нет такого — None."""
    mods = (cat or {}).get('mods') or {}
    if not isinstance(key, str) or key in mods:
        return key if isinstance(key, str) else None
    want = key.split('|')
    if len(want) != 4:
        return None
    found = [k for k in mods if k.startswith(want[0] + '|') and k.split('|')[1::2] == want[1::2]]
    return found[0] if len(found) == 1 else None


def titles_now(cat, raw):
    """План (или его раздел с целями), где названия камней и вещей — нынешние (title_now); менять нечего — тот же raw. Файл плана
    от этого не переписывается: так его только читают."""
    goals = raw.get('goals') if isinstance(raw, dict) else None
    if not cat or not isinstance(goals, list):
        return raw
    out = []
    for g in goals:
        if isinstance(g, dict) and (g.get('kind') == 'skill' or g.get('for') or g.get('slot')):
            now = title_now(cat, g.get('title'), item=bool(g.get('slot')))
            if now != g.get('title'):
                g = dict(g, title=now)
            if g.get('fam'):
                import coins      # здесь: coins читает этот модуль
                g = coins.goal_now(cat, g)
        out.append(g)
    return dict(raw, goals=out) if any(a is not b for a, b in zip(out, goals)) else raw


def kept_gems(cat, lang, pack):
    """Камни, которые игра на языке lang оставила английскими, а их слово в её таблицах — ещё и имя другой вещи: {English: русское
    название камня}. «Decay» в тайском клиенте — и камень поддержки, без перевода, и узел дерева, с переводом: общая таблица названий
    (pack — names_pack) отдаёт слово узлу, а страница зовёт камень так, как его зовёт клиент (i18n.Names). Камни поддержки — все:
    редактор предлагает и те, что не огранивают. Умение, камня которого не огранивают, — только если игрок его видит (предмет,
    восхождение) и слово не спутать: другая вещь — узел (его страница зовёт по id), вторая запись того же умения (gemsOther) или
    по-русски зовётся иначе."""
    layers, names = (cat or {}).get('lang') or {}, (pack or {}).get('names') or {}
    own = layers.get(lang) or {}
    same = [en for en, local in (own.get('gems') or {}).items() if local == en and names.get(en, en) != en]
    if not same:
        return {}
    ru, said = (layers.get('ru') or {}).get('gems') or {}, (names_pack(cat, 'ru') or {}).get('names') or {}
    nodes, twins = set(((pack or {}).get('nodes') or {}).values()), own.get('gemsOther') or {}
    facts, sups = fact_index(cat)['gems'], {g.get('name') for g in (cat.get('gems') or {}).values() if g.get('type') == 'support'}
    given = {t for b in (cat.get('bases') or {}).values() for t in b.get('grants') or ()}
    unique = {x.get('skill') for u in (cat.get('uniques') or {}).values() for x in u.get('grants') or () if isinstance(x, dict)}
    out = {}
    for en in same:
        rec, title = facts.get(en) or {}, ru.get(en) or en
        seen = rec.get('ascendancy') or en in unique or given & set(rec.get('keys') or ())
        if en in sups or rec.get('level') or (seen and (
                names[en] in nodes or names[en] in twins.get(en, ()) or said.get(en, title) != title)):
            out[en] = title
    return out


def map_marks(cat, lang, pack):
    """Слова карты мира на языке lang: ({(русское слово метки, English): её слово}, общие пары). Босса, зону и предмет с тем же английским
    словом клиент переводит отдельно от метки: «Torn Map Piece» — «Обрывок карты» на карте и «Оборванный кусок карты» в сумке. По русской
    половине пары слово метки и узнаётся (i18n.Names). Общая пара — та, которой по-русски зовётся ещё и камень, база, уникальный предмет
    или узел дерева («Кровавое жертвоприношение (Blood Sacrifice)» — и умение): по одной строке их не различить, метка там — только
    название, о котором известно, что оно из справочника (i18n.Thing, 'mark'). Метки, которую клиент оставил английской, а её зону или
    босса перевёл, здесь нет: страница зовёт её их именем, и слово карты стоит рядом — «La Bête (The Beast)». pack — names_pack языка."""
    here, ru = (pack or {}).get('marks') or {}, names_pack(cat, 'ru') or {}
    if not here or lang == 'ru':
        return {}, frozenset()
    layer, words, said = ((cat or {}).get('lang') or {}).get('ru') or {}, ru.get('marks') or {}, ru.get('names') or {}
    marks = {(words.get(en) or en, en): loc for en, loc in here.items()}
    nodes = {x for x in (ru.get('nodes') or {}).values() if isinstance(x, str)}
    items = {en for ens in (layer.get('uniques') or {}).values() for en in ([ens] if isinstance(ens, str) else ens)}
    both = frozenset((word, en) for word, en in marks
                     if word in nodes or en in items or any(en in (layer.get(part) or {}) for part in ('gems', 'bases')))
    # чужим именем английскую метку не назвать: умение из общей пары и вещь, которая по-русски зовётся иначе, — не она
    return {(word, en): loc for (word, en), loc in marks.items()
            if loc != en or (word, en) in both or said.get(en, word).casefold() != word.casefold()}, both


def skill_twins(cat, lang):
    """Умения, чьё английское слово занято другой вещью, а клиент на языке lang зовёт их иначе: {English: имя умения}. «Unleash» по-тайски:
    камень поддержки без перевода, умение посоха — «ปลดปล่อย»; «Requiem» — уникальный предмет и умение другого предмета («Requiem
    komponieren»), камня которого не огранивают (по-русски у каждого своё имя уже в плане). Имена — из gemsOther; когда их несколько, чьё
    какое, не известно: слово остаётся, как есть."""
    other = (((cat or {}).get('lang') or {}).get(lang) or {}).get('gemsOther') or {}
    if not other:
        return {}
    known, uniques = fact_index(cat)['gems'], cat.get('uniques') or {}
    sups = {g.get('name') for g in (cat.get('gems') or {}).values() if g.get('type') == 'support'}
    return {en: said[0] for en, said in other.items()
            if len(said) == 1 and en in known and (en in sups or lang != 'ru' and en in uniques and not known[en]['level'])}


def _grant_says(cat, lang):
    """Свойства вещи, что дают умение («Grants Skill: Decompose» — суффикс обуви): {строка игры на языке lang: английское имя
    камня}. Какое умение — говорит английская фраза того же свойства: своими словами клиент зовёт в ней умение, а порой и подпись
    иначе, чем в строке базы («Gewährt die Fertigkeit: …», «Дарует умение: Спасени от молнии»), а то и вовсе не называет. Раз на
    каталог и язык."""
    cache = cat.setdefault('_grant_says', {})
    if lang not in cache:
        packs, names = cat.get('lang') or {}, {en.lower(): en for en in fact_index(cat)['gems']}
        own, cache[lang] = (packs.get(lang) or {}).get('stats') or {}, {}
        for key, shapes in ((packs.get('en') or {}).get('stats') or {}).items():
            for head, _colon, skill in (sh.partition(':') for sh in shapes):
                if head == 'Grants Skill' and skill.strip().lower() in names:
                    cache[lang].update((' '.join(sh.lower().split()), names[skill.strip().lower()]) for sh in own.get(key) or ())
    return cache[lang]


def _gem_words(cat, lang):
    """Имена камней умений у клиента lang строчными -> английское имя: слой языка, английские, после них — имена вторых записей того же
    умения (gemsOther): имя самого камня важнее. И память прочитанных строк «Дарует умение» (grant_lines). Раз на справку и язык."""
    facts, own = fact_index(cat), (cat.get('lang') or {}).get(lang)
    got = facts.setdefault('words', {}).get(lang)
    if got is None or got[0] is not own:
        local, names = (own or {}).get('gems') or {}, {}
        for en in facts['gems']:
            for n in {local.get(en) if lang != 'en' else en, en} - {None, ''}:
                names.setdefault(n.lower(), en)
        for en, more in ((own or {}).get('gemsOther') or {}).items():
            for n in more if en in facts['gems'] else ():
                names.setdefault(n.lower(), en)
        got = facts['words'][lang] = (own, names, {})
    return got[1:]


def grant_lines(cat, item):
    """Строки «Дарует умение» в тексте предмета: [(номер строки plain, {skill — английское имя камня, off — строка в
    форме «в левой руке», level — уровень, что пишет игра, или None, max — предел самой вещи из пометки «(Макс. уровень M)»
    или None})]. Умение бывает и свойством вещи («Дарует умение: Разложение» — суффикс обуви): подробная копия держит такую
    строку среди свойств (mods) — номера у неё нет (None), простая — в plain; узнают её по фразе свойства (_grant_says).
    max берёт только grant_level (уровень вещи); level — текущий уровень: его показывает «Игра», а признак
    «тот же предмет» и запись надетого не берут ни того ни другого. Подписи строки и названия камней — из данных игры
    языка клиента (names_pack: «Grants Skill», «Grants Skill if in off hand»; у английского клиента — сами они; названия
    камней — слой языка каталога, с именами вторых записей того же умения (gemsOther), и английские): слов языка в коде нет. Строка узнаётся, когда начинается с обычной подписи
    и в ней есть название камня; форма «в левой руке» — когда она начинается и с подписи этой формы. Уровень — первое число
    вне названия: ТЕКУЩИЙ уровень умения (его ограничивают уровень героя и характеристики; пока он ниже предела предмета,
    игра дописывает «(Макс. уровень M)»). Одно узнавание у item_grants и у признака «тот же предмет» (itemcopy.identify:
    grant у строки — itemcopy.same_lines). Пусто — таких строк нет или каталога нет."""
    if not cat or not isinstance(item, dict):
        return []
    lang = item.get('lang') or 'ru'
    words = ((names_pack(cat, lang) or {}).get('names') or {}) if lang != 'en' else {}
    label = words.get('Grants Skill') if lang != 'en' else 'Grants Skill'
    off = words.get('Grants Skill if in off hand') if lang != 'en' else 'Grants Skill if in off hand'
    most = (words.get('Max Level') if lang != 'en' else 'Max Level') or ''
    says, form = _grant_says(cat, lang), lambda text: ' '.join(text.lower().split())
    lines = [(i, p.get('text') or '') for i, p in enumerate(item.get('plain') or ()) if isinstance(p, dict)]
    lines += [(None, text) for m in item.get('mods') or () if isinstance(m, dict) for text in m.get('lines') or ()]
    lines = [(i, text) for i, text in lines if form(text) in says or label and text.startswith(label)]
    if not lines:
        return []
    (names, told), out = _gem_words(cat, lang), []
    told = told.setdefault((label, off, most), {})      # «Крафт» читает один и тот же щит сотни раз: что говорит строка — раз на строку
    for i, text in lines:
        if form(text) in says:
            out.append((i, {'skill': says[form(text)], 'off': False, 'level': None, 'max': None}))
            continue
        got = told.get(text, told)          # told — эту строку ещё не читали
        if got is told:
            low = ' '.join(text[len(label):].lower().split()).lstrip(' :：')          # испанское имя бывает с неразрывным пробелом
            hit = max((n for n in names if n and n in low), key=len, default=None)
            got = None
            if hit is not None:
                k = low.find(hit)
                num = re.search(r'\d+', low[:k] + ' ' + low[k + len(hit):])
                j = low.find(most.lower()) if most else -1
                top = re.search(r'\d+', low[j + len(most):]) if j >= 0 else None
                got = {'skill': names[hit], 'off': bool(off) and text.startswith(off),
                       'level': int(num.group()) if num else None, 'max': int(top.group()) if top else None}
            if len(told) > 4000:
                told.clear()
            told[text] = got
        if got is not None:
            out.append((i, dict(got)))
    return out


def item_skill_level(rules, ilvl):
    """Уровень умения, которое даёт предмет такого уровня (rules.itemSkillLevel — младший уровень предмета для уровня
    умения N): старший из тех, чей младший уровень не выше. С 58-го уровня предмета игра даёт то на один больше, то на один меньше, —
    это тот, что встречается чаще. None — таблицы нет или уровень не известен."""
    table = (rules or {}).get('itemSkillLevel') or []
    if not table or not isinstance(ilvl, int) or isinstance(ilvl, bool):
        return None
    got = [n for n, lo in enumerate(table, 1) if isinstance(lo, int) and lo <= ilvl]
    return got[-1] if got else None


def leveled(cat, key):
    """Есть ли уровень у умения, которое даёт база; key — ключ его камня. «Поднять щит» и «Парирование» уровня не имеют: этими
    умениями блокируют (active_blocking), требований у них нет, и игра пишет «Дарует умение: Поднять щит» — без числа."""
    g = ((cat or {}).get('gems') or {}).get(key) or {}
    return bool(g.get('req')) or 'active_blocking' not in (g.get('tags') or ())


def grant_level(cat, item):
    """Уровень умения, которое дарует вещь, — число стата с пометкой granted («Уровень дарованного умения»): уровень
    самой вещи. Строка «Дарует умение: Разрыв души 9 уровня (Макс. уровень 12)» — 12: первое число — текущий уровень
    умения (его держат ниже уровень героя и характеристики, и тогда игра дописывает предел вещи), так что у вещи,
    записанной при герое ниже, оно меньше; без пометки — число строки («12 уровня»); строки нет — по уровню предмета
    (item_skill_level). Так стат не зависит от того, когда вещь скопирована: из двух вещей с бо́льшим пределом лучше та,
    у которой он выше (герой дорастёт). У вещи, что дарует несколько умений, — наибольший (по первой строке каждого
    умения, как item_grants). None — вещь ничего не дарует, у её умения нет уровня (строка базы без числа: «Дарует умение:
    Поднять щит»; строки нет — leveled) или каталога нет."""
    lines = grant_lines(cat, item)
    mine = item_grants(cat, item, lines)
    if not mine:
        return None
    levels, seen = [], set()
    for _i, g in lines:
        if g['skill'] in seen:
            continue
        seen.add(g['skill'])
        n = g.get('max') if isinstance(g.get('max'), int) else g.get('level')
        if isinstance(n, int) and not isinstance(n, bool):
            levels.append(n)
    if levels:
        return max(levels)
    if lines:       # без числа пишут и свойство предмета («Дарует умение: Разложение»), а уровень у такого умения есть
        some = seen.intersection(_grant_says(cat, item.get('lang') or 'ru').values())
    else:
        some = any(leveled(cat, key) for key in (basepick.of_item(cat, item) or {}).get('grants') or ())
    return item_skill_level(cat.get('rules'), item.get('ilvl')) if some else None


def grants_now(cat, item):
    """Умения вещи, у которых есть уровень: [(английское имя камня, уровень сейчас)]. Уровня запись не называет (белая база
    «Крафта» — у неё нет текста игры) — он по уровню предмета (grant_level). «Поднять щит» и «Парирование» сюда не входят."""
    rows = [(g['skill'], g.get('level')) for g in (item or {}).get('grants') or () if isinstance(g, dict) and g.get('skill')]
    if rows and not any(n for _skill, n in rows):
        top = grant_level(cat, item)
        rows = [(skill, top) for skill, _n in rows]
    return [(skill, n) for skill, n in rows if n]


def _gem_tails(cat):
    """Ключ камня умения (конец пути в файлах игры) -> его английское имя. Раз на справку (fact_index)."""
    facts = fact_index(cat)
    if 'tails' not in facts:
        tails = {}
        for en, g in facts['gems'].items():
            for t in g.get('keys') or ():
                tails.setdefault(t, en)
        facts['tails'] = tails
    return facts['tails']


def item_grants(cat, item, lines=None):
    """Умения, которые даёт предмет: [{skill — английское имя камня, title — «Русское (English)», level — уровень от
    предмета или None}]. Из строки «Дарует умение: Приспешник скелет-воин 9 уровня» в тексте предмета (grant_lines; lines
    — они, уже найденные), а строки нет — из его базы (basepick.of_item: что она даёт сама, без уровня). Пусто — предмет
    умений не даёт или каталога нет."""
    if not cat or not isinstance(item, dict):
        return []
    out, seen = [], set()
    for _i, g in (grant_lines(cat, item) if lines is None else lines):
        if g['skill'] not in seen:
            seen.add(g['skill'])
            out.append({'skill': g['skill'], 'title': skill_title(cat, g['skill']), 'level': g['level']})
    if not out and item.get('base_en'):
        gives = (basepick.of_item(cat, item) or {}).get('grants') or ()
        for t in gives:                                 # почти всякая база умений не даёт: таблица камней не нужна
            en = _gem_tails(cat).get(t)
            if en and en not in seen:
                seen.add(en)
                out.append({'skill': en, 'title': skill_title(cat, en), 'level': None})
    return out


def giver_names(cat, givers, others=()):
    """Из баз, которые дают умение (givers — английские названия), — те, что назвать игроку: какие можно получить. Таких нет и ничто
    другое умения не даёт (others — уникальные предметы или восхождение) — все."""
    recs = fact_index(cat)['bases']
    return [n for n in givers if any(basepick.real(b) for b in basepick.falling(recs.get(n) or []))] or ([] if others else list(givers))


def group_spec(cat, title):
    """Описание базы группы, которую называет цель-предмет (base_groups, item_named): «Скипетры (Sceptre)» -> «Sceptre»,
    «Шлемы · Энергощит (Helmet · Energy Shield)» -> «Helmet int_armour», «Сапоги» -> «Boots»; не группа игры — None."""
    kind, spec = item_named(cat, title)
    return spec if kind == 'group' else None


def _worn_bases(cat, classes):
    """Базы каталога тех классов, что носит слот (не названы — любых). Базы наград (метка demigods) не в счёт."""
    return [b for b in (cat.get('bases') or {}).values()
            if b.get('name') and 'demigods' not in (b.get('tags') or ()) and (not classes or b.get('class') in classes)]


def family(cat, title, classes=None):
    """Базы, которые называет общее название, — по языкам клиента: {язык: записи баз, в чьём имени (basepick.names) на нём стоит
    это название}: «Ростовой щит» — в «Баррикадный ростовой щит (Barricade Tower Shield)». Языка, где такого слова в именах
    нет, в ответе нет; имя, которое клиент оставил английским, — не его слово. Первым — язык самого названия: где оно чаще
    стоит целым словом («vest» — английское, а не кусок испанского «vestimenta»), потом — где таких баз больше. classes —
    как у named_bases."""
    local, out, rank = title_names(title)[0], {}, {}
    pool = _worn_bases(cat, classes) if len(local) > 2 else []
    whole = re.compile(r'(?<!\w)%s(?!\w)' % re.escape(local))
    for lang, pack in (cat.get('lang') or {}).items():
        names = [(b['name'], x.lower()) for b in pool if isinstance(pack, dict)
                 for x in basepick.names(pack, b['name']) if (lang == 'en' or x != b['name']) and local in x.lower()]
        if names:
            mine = {en for en, _x in names}
            out[lang] = [b for b in pool if b['name'] in mine]
            rank[lang] = (sum(1 for _en, x in names if whole.search(x)), len(mine))
    return {lang: out[lang] for lang in sorted(out, key=rank.get, reverse=True)}


def named_bases(cat, title, classes=None):
    """Базы из данных игры, которые называет цель-предмет: (точно ли, записи баз). Чем названа — говорит item_named.
      Точно — английская часть названия (или слова до приписки, когда пары нет) и есть название базы («Гремящий скипетр
        (Rattling Sceptre)»), предмет другой базы такой цели не отвечает (bases_for): её записи —
        падающие (basepick.falling), когда так зовут несколько баз.
      Группа игры — название группы (base_groups: «Скипетры (Sceptre)», «Шлемы · Энергощит (…)»): базы
        класса (и рода), которые найдёт игрок (group_bases); скопированный предмет узнаётся по классу и роду
        (slotwear.fits — по полю spec, которое ставит with_facts).
      Не точно — общее название нескольких баз на любом языке клиента («Ростовой щит» — family): план называет так любую из
        них, и так же узнаётся скопированный предмет (slotwear.fits). Записи — те из них, что найдёт игрок (basepick.choice): не
        вариант, сделанный рунами, и не база, которой в игре не получить; есть только такие — тогда они.
      Уникальный предмет («Хватка несмертия (Grasp of Undeath)» — unique_named): не точно, записи — его базы (не знает
        их каталог — все базы его класса); надетый узнаётся по имени уникального (slotwear.fits: unique цели).
      Пусто — игра такого названия не знает («любой», «жёлтый щит»).
    classes — классы предметов слота цели: базы других классов не в счёт (не названы — любые). Базы наград
    (метка demigods) не в счёт никогда."""
    if not cat:
        return False, []
    key = (title if isinstance(title, str) else '', tuple(classes or ()))
    cache = cat.setdefault('_named', {})
    if key not in cache:
        said, name = item_named(cat, title)
        pool = _worn_bases(cat, classes)
        exact = [b for b in pool if said == 'base' and b['name'] == name]
        if exact:
            cache[key] = (True, basepick.falling(exact))
        elif said == 'unique':
            own = cat['uniques'][name]
            names = set(own.get('bases') or ())
            cache[key] = (False, [b for b in pool if b['name'] in names] or [b for b in pool if b.get('class') == own.get('class')])
        elif said == 'group':
            cls, kind = spec_parts(name)
            cache[key] = (False, [b for b in group_bases(cat, cls, kind) if not classes or b.get('class') in classes])
        else:
            names = {b['name'] for said in family(cat, title, classes).values() for b in said}
            cache[key] = (False, basepick.choice([b for b in pool if b['name'] in names]))
    return cache[key]


def item_reading(cat, title, classes=None):
    """Что программа понимает под названием предмета — для страницы редактора: сама она названия не разбирает.
      {'base': английское название} — одна база;
      {'unique': английское имя} — уникальный предмет;
      {'n': сколько баз, 'cls': их класс, 'kind': их род} — подойдёт любая из них (класс и род — когда они у всех одни);
        'group': True — это группа игры; 'guard' — их защита, когда у рода названия нет (buildplan.own_guard);
      {} — игра такого названия не знает.
    classes — как у named_bases."""
    exact, recs = named_bases(cat, title, classes)
    said, name = item_named(cat, title)
    if exact or said == 'unique':
        return {'base' if exact else 'unique': name}
    if not recs:
        return {}
    out = {'n': len({b['name'] for b in recs})}
    if said == 'group':
        out['group'] = True
    kinds = [ARMOUR_KINDS & set(b.get('tags') or ()) for b in recs]
    if len({b.get('class') for b in recs}) == 1:
        out['cls'] = recs[0]['class']
        if len(kinds[0]) == 1 and all(k == kinds[0] for k in kinds):
            import buildplan        # здесь: она сама стоит на этом модуле
            out['kind'] = next(iter(kinds[0]))
            guard = buildplan.own_guard(cat, out['kind'], recs)
            if guard is not None:
                out['guard'] = guard
    return out


_TWIN_SKIP = ('name', 'art', 'icon')


def twins(cat, en):
    """Базы, одинаковые с базой en (английское название) по данным игры: класс, уровень, требования, защита, метки,
    неотъемлемые свойства — всё, кроме названия и рисунка («Тиара волшебника (Magus Tiara)» и «Тиара небес (Skycrown
    Tiara)»: ур. 65, энергощит 90, интеллект 91). Для плана это одна база: названная одной, она узнаётся и в другой.
    В счёт — только базы, которые знает клиент игры (есть в слое языка: без названия в клиенте — заготовка, её не
    найти), без наград (demigods) и сделанных из базы (runeforged). Пусто — таких нет или слоя языка в каталоге нет."""
    if not cat or not en:
        return []
    table = cat.get('_twins')
    if table is None:
        packs = [pk.get('bases') or {} for pk in (cat.get('lang') or {}).values() if isinstance(pk, dict)]
        groups = {}
        for b in (cat.get('bases') or {}).values():
            if (not b.get('name') or {'demigods', 'runeforged'} & set(b.get('tags') or ())
                    or not any(b['name'] in p for p in packs)):
                continue
            sig = json.dumps({k: v for k, v in b.items() if k not in _TWIN_SKIP}, sort_keys=True, ensure_ascii=False)
            groups.setdefault(sig, set()).add(b['name'])
        table = {n: sorted(names - {n}) for names in groups.values() if len(names) > 1 for n in names}
        cat['_twins'] = table
    return list(table.get(en) or ())


def bases_for(cat, base):
    """Какие базы отвечают цели, названной базой base (запись каталога), — их английские названия: она сама, одинаковые с ней
    (twins) и те, что сделаны из них рунами, — ступенью выше названной (basepick.MADE): «Короткому мечу» отвечает и
    руннокованый, а руннокованому простой — нет; и под другим именем — тоже: из «Attuned Focus» куют «Runeforged Elegant Focus»
    (basepick.forged). Другая база с похожим названием не отвечает: «Обугленный короткий меч» — не «Короткий меч». «Кольцо (Ring)» — любое кольцо: так игра зовёт весь класс, а сама эта база не падает."""
    name, words = base['name'], ('', *basepick.MADE)
    if name == base.get('class'):
        return sorted({b['name'] for b in cat['bases'].values() if b.get('class') == name and b.get('name')})
    step = max(i for i, word in enumerate(words) if name.startswith(word))
    plain = name[len(words[step]):]
    own = (plain, *twins(cat, plain))
    out = [word + en for en in own for word in words[step:] if basepick.rows(cat, word + en)]
    return out if step else list(dict.fromkeys(out + [en for x in own for en in basepick.forged(cat, x)]))


def forged_from(cat, names):
    """Из каких баз куют базы с английскими названиями names — названия обычных (basepick.plain); кованая, какой не получить, не в счёт:
    одно название бывает у двух записей. Пусто — среди names есть обычная: ищут её саму."""
    recs = [b for en in names for _i, b in basepick.rows(cat, en)]
    if not all(map(basepick.made, recs)):
        return []
    return sorted({basepick.plain(cat, b)['name'] for b in recs if basepick.real(b)} - set(names))


def unique_base(cat, name):
    """База уникального предмета name (английское название): запись, которую называет сама игра (base), а не назвала (бижутерия,
    самоцветы, прежний каталог) — запись первой из его баз. Базу зовут так несколько записей — та из них, что сама
    даёт его умение: «Длань Спящего» с умением «Спасение от хаоса» стоит не на том Shrine Sceptre, который падает; не видно — падающая.
    None — базы в каталоге нет."""
    u = ((cat or {}).get('uniques') or {}).get(name) or {}
    own = ((cat or {}).get('bases') or {}).get(u.get('base'))
    if own:
        return own
    recs = [b for _i, b in basepick.rows(cat, (u.get('bases') or [None])[0])]
    recs.sort(key=basepick.rank)
    gems = fact_index(cat)['gems'] if len(recs) > 1 else {}
    keys = {k for x in u.get('grants') or () if isinstance(x, dict) for k in (gems.get(x.get('skill')) or {}).get('keys') or ()}
    return next((b for b in recs if keys & set(b.get('grants') or ())), recs[0] if recs else None)


def base_at(bases, level=None):
    """Какая из баз падает в зоне такого уровня: из тех, чей уровень не выше, — какие найти легче (basepick.falling: раньше те,
    что падают просто так, потом — какие дают только особым путём), и из них старшая (её там и подберут); уровень не
    назван — младшая. None — ни одна там ещё не падает."""
    rows = sorted(bases, key=lambda b: (b.get('level') or 1, b.get('name') or ''))
    ok = basepick.falling([b for b in rows if level is None or (b.get('level') or 1) <= level])
    return ok[0 if level is None else -1] if ok else None


def ground_base(cat, goal, classes, level):
    """Какая база цели-предмета может лежать на земле в зоне такого уровня — по названию цели: (знает ли игра
    название, запись базы или None). Точное название — эта база, если здесь она уже падает; общее — старшая из
    падающих здесь (base_at). База, которой не получить (basepick.real), на земле не лежит — кроме базы уникального предмета,
    который цель и называет; сделанная рунами — тоже: ищут ту, из которой её куют (basepick.plain). Игра названия не знает (и у
    цели по стату, и у «любого») — (False, None)."""
    if not isinstance(goal, dict) or not goal.get('slot') or goal.get('part') or goal.get('any'):
        return False, None
    exact, recs = named_bases(cat, goal.get('title'), classes)
    if not recs:
        return False, None
    if exact or not unique_named(cat, goal.get('title')):
        recs = [b for b in recs if basepick.real(b)]
    return True, base_at([b for b in recs if not basepick.made(b)] or [basepick.plain(cat, b) for b in recs], level)


def filter_class(cat, cls):
    """Как класс предмета называет таблица классов игры — так его пишут фильтры предметов (условие Class):
    «Shield» -> «Shields». None — таблицы в каталоге нет (он собран до неё) или класса в ней нет."""
    names = (((cat or {}).get('lang') or {}).get('en') or {}).get('classNames') or {}
    return names.get(cls) if isinstance(cls, str) else None


def base_defences(base):
    """Защита самой базы для условий фильтра (BaseArmour, BaseEvasion, BaseEnergyShield): у базы доспеха, чьи
    числа есть в данных игры, — они (чего у базы нет — ноль); иначе пусто — фильтру о них сказать нечего."""
    props = base.get('props') or {}
    if 'armour' not in (base.get('tags') or ()) or not props:
        return {}
    return {'BaseArmour': props.get('armour') or 0, 'BaseEvasion': props.get('evasion') or 0,
            'BaseEnergyShield': props.get('energy_shield') or 0}


def _step_reach(cat, steps):
    """Шаг -> старший уровень боевой зоны, какой герой видел к этому шагу (по зонам шагов маршрута; города
    не в счёт: их уровень в данных игры выше окрестных зон)."""
    areas, top, out = (cat or {}).get('areas') or {}, None, {}
    for s in steps or []:
        if not isinstance(s, dict):
            continue
        a = areas.get(s['zone']) if isinstance(s.get('zone'), str) else None
        if isinstance(a, dict) and not a.get('town') and a.get('level'):
            top = max(top or 0, a['level'])
        if s.get('id'):
            out[s['id']] = top
    return out


def fact_index(cat):
    """Справка игры о вещах, которые план называет по имени, — по английскому имени:
    gems — камень умения -> {level: с какого уровня камня умение делают (0 — камня не делают: умение предмета
           или восхождения), keys: ключи камней с таким именем, spirit и reserve — как камень занимает дух,
           persistent — умение постоянное (метка игры persistent: держит дух, его не нажимают), accepts — у
           мета-умения: английские имена камней умений, которые игра даёт вставить в его гнёзда (каталог: accepts),
           enemyCap — предел уровня врагов, на которых действует умение, по уровням камня (каталог: enemyCap)};
    sups — камень поддержки -> уровень камня (из неогранённого камня поддержки какого уровня его делают);
    bases — база предмета -> записи каталога (class, level — с какого уровня зоны падает, grants — ключи умений,
           которые база даёт сама).
    Справка считается один раз и лежит в самом каталоге (_facts) — вместе с таблицами, из которых она собрана: каталог,
    скопированный вместе со справкой, а потом получивший другие камни или базы, считает её заново."""
    idx = cat.get('_facts')
    # сверка по самим таблицам (is), а не по содержимому: сравнивать тысячи записей на каждый вызов дорого
    of = idx.get('of') if isinstance(idx, dict) else None
    if not of or of[0] is not cat.get('gems') or of[1] is not cat.get('bases'):
        gems, bases, ranks, sups = {}, {}, {}, {}
        for key, g in (cat.get('gems') or {}).items():
            if g.get('type') == 'support' and g.get('name') and is_level(g.get('level')):
                sups[g['name']] = max(sups.get(g['name'], 0), g['level'])
            if g.get('type') == 'support' or not g.get('name'):
                continue
            rec = gems.setdefault(g['name'], {'level': 0, 'keys': set()})
            rec['level'] = max(rec['level'], g.get('level') or 0)
            rec['keys'].add(key.rsplit('/', 1)[-1])
            # постоянное умение (баф, аура, приспешник, что держит дух): так игра делит камни в своём фильтре тайника —
            # «Умения» и «Постоянное»; на «Игре» такие плитки идут своей группой
            if 'persistent' in (g.get('tags') or ()):
                rec['persistent'] = True
            # Как умение занимает дух (spirit и reserve — limits.py), имя берёт из ОДНОЙ записи: у камня и у умения,
            # которое под тем же именем даёт уникальная вещь («Дарует умение: Истощающее присутствие»), записи разные, и
            # у вещи числа в данных нет (reserve.unknown) — оно не должно затирать число камня. Раньше — камень, который
            # огранивают (уровень от 1), потом запись, где число есть; при равных — первая.
            if g.get('spirit') or g.get('reserve'):
                rank = (bool(g.get('level')), bool(g.get('spirit')) and not (g.get('reserve') or {}).get('unknown'))
                if g['name'] not in ranks or rank > ranks[g['name']]:
                    ranks[g['name']] = rank
                    rec.pop('spirit', None)
                    rec.pop('reserve', None)
                    if g.get('spirit'):
                        rec['spirit'] = list(g['spirit'])
                    if g.get('reserve'):
                        rec['reserve'] = g['reserve']
            if g.get('ascendancy'):
                rec['ascendancy'] = True
            # предел уровня врагов по уровням камня (проклятия, «Морозная бомба», «Гроза») — из записи камня, который
            # огранивают, если такая есть
            if g.get('enemyCap') and (g.get('level') or not rec.get('enemyCap')):
                rec['enemyCap'] = g['enemyCap']
            # мета-умение: что принимают его гнёзда — из записи камня, который огранивают, если такая есть
            if g.get('accepts') and (g.get('level') or not rec.get('accepts')):
                names = []
                for k in g['accepts']:
                    n = ((cat.get('gems') or {}).get(k) or {}).get('name')
                    if n and n not in names:
                        names.append(n)
                rec['accepts'] = names
        # «Kelari, the Tainted Sands» план зовёт коротко — «Келари (Kelari)»: имя до запятой ведёт к тому же
        # камню, если такое имя одно и само не имя другого камня
        short = {}
        for name in list(gems):
            head = name.split(', ', 1)[0]
            if head != name:
                short.setdefault(head, []).append(name)
        for head, full in short.items():
            if len(full) == 1 and head not in gems:
                gems[head] = gems[full[0]]
        for b in (cat.get('bases') or {}).values():
            if b.get('name'):
                bases.setdefault(b['name'], []).append(b)
        idx = cat['_facts'] = {'gems': gems, 'bases': bases, 'sups': sups, 'of': (cat.get('gems'), cat.get('bases'))}
    return idx


def is_level(x):
    """Уровень камня — целое число от 1 (bool — не число)."""
    return isinstance(x, int) and not isinstance(x, bool) and x >= 1


def socket_rule(rule, names, ascendancy):
    """Как у умения открываются гнёзда под камни поддержки — правило каталога gemSockets. Два гнезда есть у любого
    умения; 3-е, 4-е и 5-е: у умения восхождения — с уровнем героя: {'by': 'hero', 'at': {номер гнезда: уровень героя}};
    у камня умения — сферой златокузнеца: {'by': 'orb', 'orbs': {номер: сфера «Русское (English)»}, 'icons': {номер:
    картинка сферы}}. names — русские названия предметов (слой ru каталога)."""
    if ascendancy:
        return {'by': 'hero', 'at': {k: v for k, v in (rule.get('level') or {}).items() if is_level(v)}}
    orbs = {k: pair(names.get(v), v)
            for k, v in (rule.get('orbs') or {}).items() if isinstance(v, str)}
    icons = {k: r['icon'] for k, r in (rule.get('icons') or {}).items() if isinstance(r, dict) and isinstance(r.get('icon'), str)}
    return {'by': 'orb', 'orbs': orbs, 'icons': icons}


def single_supports(cat):
    """Камни поддержки, которых двух одинаковых игра герою не вставит, даже в разные умения: {английское имя: династический ли}.
    Правило — подсказка игры о камне поддержки (KeywordPopups, SupportGem): «You cannot use multiple copies of the exact same Lineage
    Support across multiple Skills, or for Supports that grant global benefits to persistent reservation Skills while active» — династические и
    те, что с постоянным умением дают эффект самому герою («Ясность ума», «Живучесть», «Исцеляющие руны»). В каталоге это метки камня:
    lineage или persistent вместе с buff. Одной persistent мало: «Последний вздох» у героя стоит и в двух умениях. Проверено на сорока
    сохранённых героях: камень с такими метками у героя встретился 99 раз, и второго такого у него ни разу нет; остальных двух одинаковых —
    у каждого четвёртого. Ступени — разные камни: «Ясность ума I» и «Ясность ума II» стоят у одного героя вместе."""
    out = {}
    for g in ((cat or {}).get('gems') or {}).values():
        tags = set(g.get('tags') or ()) if isinstance(g, dict) and g.get('type') == 'support' else set()
        if 'lineage' in tags or {'persistent', 'buff'} <= tags:
            out[g.get('name')] = 'lineage' in tags
    return out


def uncut_zone(cat, table, level):
    """С какого уровня зоны падает неогранённый камень таблицы table ('skill', 'spirit', 'support') уровня level или выше:
    младшая такая зона (правило uncut каталога: в зоне падает один уровень неогранённого камня). None — правила нет."""
    rows = (((cat or {}).get('rules') or {}).get('uncut') or {}).get(table) or {}
    zones = [z for lv, z in rows.items() if str(lv).isdigit() and int(lv) >= level and is_level(z)]
    return min(zones) if zones else None


def set_opens(g, zone):
    """Поле opens цели — с какой зоны её вещь падает; с первой зоны — не пишется."""
    if zone and zone > 1:
        g['opens'] = zone
    else:
        g.pop('opens', None)


def monster_icon(name, icon, have):
    """Картинка камня с монстром внутри (name — английское название: «Companion: Plague Harvester»). В игре такой камень — одна
    заготовка на всех («Companion: {0}») с одной картинкой (icon); есть в папке картинка самого монстра — файл по названию
    камня, — берут её. have — имена картинок, что лежат в папке."""
    own = 'skill-' + re.sub(r'[^a-z0-9]+', '-', (name or '').lower()).strip('-')
    return own if own in have else icon


def jewel_source(cat, en):
    """Где берут самоцвет en (английское имя уникального или базы): {boss: ключ босса каталога, from — его имя} | {from — место} | {forge — из каких
    баз его перековывают} или {} — он падает обычным предметом или каталог о нём не знает. Правило — catalog/extra/jewels.json (from), рецепты
    верстака — catalog/extra/craft.json (bench)."""
    rule = ((((cat or {}).get('jewels') or {}).get('rules') or {}).get('from')) or {}
    name = lambda x: i18n.ItemName(client_name(cat, i18n.SOURCE, x), x)       # noqa: E731
    boss, place = (rule.get('boss') or {}).get(en), (rule.get('place') or {}).get(en)
    parts = (((((cat or {}).get('craft') or {}).get('rules') or {}).get('bench') or {}).get('recipes') or {}).get(en)
    return ({'boss': boss[0], 'from': name(boss[1])} if boss else {'from': name(place)} if place
            else {'forge': [name(x) for x in parts]} if parts else {})


def jewel_oils(cat, base):
    """Жидкие эмоции, которыми намазывают самоцвет базы base (английское имя): {эмоция: [id её свойств на этой базе]} — каталог, jewels.crafted."""
    out = {}
    for r in ((cat or {}).get('jewels') or {}).get('crafted') or ():
        if r.get('base') == base:
            out.setdefault(r['emotion'], []).append(r['id'])
    return out


def with_facts(cat, raw, icons=()):
    """План, в который подставлено то, что о названных в нём вещах знает игра. Автор этого не пишет и изменить
    не может — это справка игры, а не решение билда:
      - умение, названное как камень умения из данных игры: gemFrom — уровень камня, с которого его делают;
      - умение, которое даёт сама база предмета, когда предмет с такой базой есть в плане: grantedBy — эта цель
        (она закроется сама, когда предмет наденут);
      - предмет, названный как база из данных игры: opens — уровень зоны, с которого база падает (1 — не пишется), у базы,
        сделанной рунами, — с которого падает та, из которой её куют (basepick.plain);
        у камня умения и камня поддержки — с которого падает неогранённый камень его уровня (uncut_zone; не у умения
        от предмета плана); у названия, которого игра не знает, — как записано;
      - предмет, название которого игра знает (named_bases): icon — рисунок базы; у общего названия («Ростовой
        щит») — той из баз, что падает к шагу цели (base_at);
      - предмет, чьей базы в игре не получить (basepick.real; у общего названия — ни одной из них): gone; opens у него нет —
        такая база не падает нигде;
      - предмет, названный как база из данных игры: baseNames — английские названия баз, которые цели отвечают
        (bases_for; по ним узнаётся надетый на любом языке клиента — slotwear.fits), twins — из них одинаковые с названной;
      - предмет с общим названием нескольких баз (family): family — {said: языки клиента, где это слово есть: там предмет
        узнаётся по нему; bases: английские названия баз для прочих языков} (slotwear.fits);
      - предмет, чью базу делают рунами: forgeFrom — английские названия обычных баз, из которых её куют (forged_from): находку на
        такой базе окно F2 узнаёт по нему (slotwear.forges);
      - умение, которое база даёт сама: grantBases — английские названия таких баз (надет предмет одной из них —
        умение у героя есть: core.is_given);
      - предмет, названный уникальным предметом игры («Хватка несмертия (Grasp of Undeath)» — unique_named): unique —
        его английское имя, uniqueNames — имена на всех языках клиента (по ним узнаётся надетый — slotwear.fits), icon —
        его картинка;
      - самоцвет (jewels.is_goal): lone — у героя он бывает один («Максимум: 1»), got — где его берут (jewel_source), oil и oilName — какие свойства
        даёт на нём эмоция, которую назвал план (emotion), и её название;
      - предмет, названный группой игры (base_groups: «Скипетры (Sceptre)»): spec — описание её базы («Sceptre»,
        «Helmet int_armour»): копию любой базы этого класса и рода план узнаёт как названную (slotwear.fits);
      - таблица gemLevels (уровень героя для уровня камня) — правило gemHero каталога, если в плане её нет;
      - умение, чей камень резервирует дух: spirit — резерв по уровням камня, [на 1-м, на 2-м, …] (у умения
        предмета и восхождения — нет);
      - камень поддержки с 3-го гнезда своего умения: socket — {n: номер гнезда, hero: с какого уровня героя оно
        открыто (умение восхождения) или orb: какая сфера златокузнеца его делает (камень умения и умение от предмета)}.
        Номер гнезда — по порядку плана: гнёзда — в порядке первого своего камня в списке целей (ladders.order);
        замена (та же часть part) стоит в том же гнезде;
      - умение: sockets — как у него открываются гнёзда (socket_rule: уровнем героя или сферами, с их названиями и
        картинками); persistent — умение постоянное (метка игры: держит дух, его не нажимают);
      - камень поддержки: supLevel — уровень камня (из неогранённого камня поддержки какого уровня его делают);
      - умение и камень поддержки: gemIcon — имя файла его картинки («skill-contagion», «sup-crater» — icon каталога; у камня с
        монстром внутри — monster_icon; icons — имена картинок, что лежат в папке);
      - камень в гнезде мета-умения, который игра туда пускает (accepts: «Путы времени» в «Богохульстве»), — камень
        умения, а не поддержки: skillGem — с какого уровня его огранивают, opens — с какой зоны падает неогранённый
        камень умения этого уровня (не раньше, чем само мета-умение), levelZones — с какой зоны падает неогранённый
        камень каждого уровня ([на 1-м, на 2-м, …], None — не падает): до какого уровня камень можно поднять сейчас;
      - умение и камень умения в гнезде, у которых предел уровня врагов (проклятия, «Морозная бомба», «Гроза»): enemyCap
        — {kind, levels — предел по уровням камня, 0 — нет} (каталог).
    Чего игра не знает (название не из данных), остаётся как записано в плане. Исходный план не меняется."""
    if not cat or not isinstance(raw, dict) or not isinstance(raw.get('goals'), list):
        return raw
    # слоты — места игры с периодами из целей (places): названия баз ищутся среди всего, что игра пускает в место
    import places
    raw = places.apply(cat, raw)
    idx = fact_index(cat)
    goals = [dict(g) if isinstance(g, dict) else g for g in raw['goals']]
    slots = {s.get('id'): s for s in raw.get('slots') or [] if isinstance(s, dict)}
    reach = _step_reach(cat, raw.get('steps'))
    items = []        # предметы плана, чьё название — база из игры: (цель, записи базы)
    for g in goals:
        if not isinstance(g, dict) or not g.get('slot') or g.get('part'):
            continue
        # самоцвет (jewels.is_goal) носят в гнезде дерева: места для него среди слотов нет
        classes = ['Jewel'] if g['slot'] == 'jewels' else slot_classes(slots.get(g['slot']))
        if not g.get('any'):
            exact, named = named_bases(cat, g.get('title'), classes)
            pick = named[0] if exact else base_at(named, reach.get(g.get('need') or g.get('use'))) or base_at(named)
            if pick and pick.get('icon'):
                g['icon'] = pick['icon']
            same = twins(cat, named[0]['name']) if exact else []
            if same:
                g['twins'] = same
            else:
                g.pop('twins', None)
            if exact:
                g['baseNames'] = bases_for(cat, named[0])
            else:
                g.pop('baseNames', None)
            group = group_spec(cat, g.get('title')) if named and not exact else None
            if group:
                g['spec'] = group
            else:
                g.pop('spec', None)
            # уникальный предмет: надетый узнаётся по его имени на любом языке клиента; картинка — своя
            unique = None if exact or group else unique_named(cat, g.get('title'))
            if unique:
                g['unique'] = unique[0]
                g['uniqueNames'] = unique_names(cat, unique[0])
                if unique[1].get('icon'):
                    g['icon'] = unique[1]['icon']
            else:
                g.pop('unique', None)
                g.pop('uniqueNames', None)
            most = ((cat.get('jewels') or {}).get('limits') or {}) if g['slot'] == 'jewels' and unique else {}
            if any(most.get(x) == 1 for x in ([unique[0], *(unique[1].get('bases') or ())] if most else ())):
                g['lone'] = True            # «Максимум: 1»: такой самоцвет у героя один, в каком бы гнезде ни стоял
            else:
                g.pop('lone', None)
            source = jewel_source(cat, unique[0] if unique else named[0]['name'] if exact else None) if g['slot'] == 'jewels' else {}
            if source:
                g['got'] = source           # где его берут: плашка на «Игре», «Поиск экипировки»
            else:
                g.pop('got', None)
            oil = jewel_oils(cat, named[0]['name']).get(g.get('emotion')) if g['slot'] == 'jewels' and exact and g.get('emotion') else None
            if oil:
                g['oil'], g['oilName'] = oil, i18n.ItemName(client_name(cat, i18n.SOURCE, g['emotion']), g['emotion'])
            else:
                g.pop('oil', None)
                g.pop('oilName', None)
            if named and not unique and not any(basepick.real(b) for b in named):
                g['gone'] = True
            else:
                g.pop('gone', None)
            said = {} if exact or group or unique else family(cat, g.get('title'), classes)
            if said:
                # одно слово у похожих языков значит разное: базы — того, на котором оно и сказано (первый у family)
                own = next(iter(said.values()))
                g['family'] = {'said': sorted(said), 'bases': sorted({en for b in own for en in bases_for(cat, b)})}
            else:
                g.pop('family', None)
            source = forged_from(cat, g.get('baseNames') or (g.get('family') or {}).get('bases') or ())
            if source:
                g['forgeFrom'] = source
            else:
                g.pop('forgeFrom', None)
        else:
            g.pop('baseNames', None)
            g.pop('family', None)
            g.pop('forgeFrom', None)
            g.pop('spec', None)
            g.pop('unique', None)
            g.pop('uniqueNames', None)
            g.pop('gone', None)
        recs = idx['bases'].get(item_base(cat, g.get('title'))) or []
        recs = basepick.falling([b for b in recs if b.get('class') in classes] or recs)
        if not recs:
            continue
        items.append((g, recs))
        level = min(basepick.plain(cat, b).get('level') or 1 for b in recs)
        if level > 1 and not g.get('gone'):
            g['opens'] = level
        else:
            g.pop('opens', None)
    rule = (cat.get('rules') or {}).get('gemSockets') or {}
    names = ((cat.get('lang') or {}).get('ru') or {}).get('bases') or {}
    skills = {}       # умение плана -> его камень в данных игры (и умения, которые даёт предмет)
    # уникальные предметы, которые дают умение (каталог uniques[имя].grants — карточки poe2db): английское имя умения ->
    # имена уникальных
    by_unique = {}
    for un, urec in ((cat.get('uniques') or {}).items()):
        for x in urec.get('grants') or ():
            if isinstance(x, dict) and isinstance(x.get('skill'), str):
                by_unique.setdefault(x['skill'], []).append(un)
    for g in goals:
        if not isinstance(g, dict) or g.get('kind') != 'skill':
            continue
        gem = idx['gems'].get(english(g.get('title')))
        # Гнёзда под камни поддержки: у умения восхождения — по уровню героя, у камня умения (и у умения от предмета —
        # их слова 2026-12-14: «умение с предмета можно рассматривать также как обычное в плане прокола гнезд») —
        # сферами златокузнеца; сколько гнёзд открыто, отмечает игрок на «Игре». Умение, которого игра не знает, — как камень.
        g['sockets'] = socket_rule(rule, names, bool(gem and gem.get('ascendancy')))
        if gem and gem.get('persistent'):
            g['persistent'] = True
        else:
            g.pop('persistent', None)
        if not gem:
            continue
        if gem['level'] >= 1:
            g['gemFrom'] = gem['level']
        # базы, которые дают умение сами: пока надет предмет такой базы, умение у героя есть (core.is_given) — как бы ни
        # была названа цель его слота (группа «Скипетры (Sceptre)», «любой»)
        givers = sorted(n for n, recs in idx['bases'].items()
                        if any(gem['keys'] & set(b.get('grants') or ()) for b in basepick.falling(recs)))
        # и уникальные предметы, которые его дают (их заметка 2026-12-16): умение, которое дают только они, — тоже от
        # предмета
        ugivers = sorted(by_unique.get(english(g.get('title'))) or ()) if gem['level'] < 1 else []
        if givers:
            g['grantBases'] = givers
        else:
            g.pop('grantBases', None)
        if ugivers:
            g['grantUniques'] = ugivers
        else:
            g.pop('grantUniques', None)
        # те же базы и уникальные словами игры — для страницы: «даёт: Гремящий скипетр (Rattling Sceptre)». Умение восхождения даёт
        # узел: базу, которой в игре не получить, рядом с ним не называют («Обескровливание» и «Жезл подношения (Offering Wand)»)
        say = giver_names(cat, givers, ugivers or gem.get('ascendancy'))
        titles = [base_title(cat, n) for n in sorted(say, key=lambda n: (base_level(idx, n), n))] + [unique_title(cat, n) for n in ugivers]
        if titles:
            g['grantTitles'] = titles
        else:
            g.pop('grantTitles', None)
        # Умение, камня которого в игре нет (уровень камня 0, не восхождение), а дают его базы предметов, есть у героя
        # только пока надет такой предмет; уровень у него — от предмета. Отметок рукой у него не бывает (core), а
        # стартового уровня камня — тоже: что записал автор, программа не берёт.
        if gem['level'] < 1 and not gem.get('ascendancy') and (givers or ugivers):
            g['fromItem'] = True
            g.pop('gemFrom', None)
            # Гнёзда умения от предмета (их слова 2026-12-15: «логика следовала игре»): сколько их у умения сразу — по уровню
            # умения (таблица игры GrantedSkillSocketNumbers — rule.skill: с какого уровня умения есть 3-е, 4-е, 5-е
            # гнездо); уровень умения, если на предмете он не написан, — по уровню предмета (rules.itemSkillLevel).
            # Сферы златокузнеца — как у камня (их слова 2026-12-14), только принадлежат они предмету (core: sockets_of).
            lv = {k: v for k, v in (rule.get('skill') or {}).items() if is_level(v)}
            table = (cat.get('rules') or {}).get('itemSkillLevel') or []
            ilvl = list(table) if table and all(is_level(x) for x in table) else []
            g['sockets'] = dict(g['sockets'], **({'skill': lv} if lv else {}), **({'ilvl': ilvl} if ilvl else {}))
        else:
            g.pop('fromItem', None)
        giver = next((it for it, recs in items if any(gem['keys'] & set(b.get('grants') or ()) for b in recs)), None)
        if giver is not None and giver.get('id'):
            g['grantedBy'] = giver['id']
        # С какого уровня зоны падает неогранённый камень, из которого умение делают (правило uncut каталога; у камня
        # духа — свои неогранённые камни): раньше умения не взять, и «Игра» держит его «позже», как базу, которая ещё
        # не падает (opens), — а не «нет» с жёлтой рамкой у умения без срока (их слова 2026-12-15: «те у кого нет срока
        # наоборот значит их можно поставить хоть на последней карте»). Умению, которое даёт предмет плана, камень не
        # нужен. 1 — не пишется.
        spirit = any(((cat.get('gems') or {}).get(k) or {}).get('type') == 'spirit' for k in gem.get('keys') or ())
        table = 'spirit' if spirit and ((cat.get('rules') or {}).get('uncut') or {}).get('spirit') else 'skill'
        set_opens(g, uncut_zone(cat, table, gem['level'])
                  if gem['level'] >= 1 and giver is None and not g.get('grantedBy') else None)
        # предел уровня врагов, на которых действует умение, по уровням камня (проклятия, «Морозная бомба», «Гроза»)
        if gem.get('enemyCap'):
            g['enemyCap'] = gem['enemyCap']
        else:
            g.pop('enemyCap', None)
        # гнёзда умения от предмета делают те же сферы, что у камня (их слова 2026-12-14), — номер гнезда и сфера у его
        # камней поддержки такие же
        skills[g.get('id')] = gem
        if giver is not None:
            continue            # умение предмета: его уровень даёт сам предмет
        if gem.get('spirit') and not gem.get('ascendancy'):
            g['spirit'] = list(gem['spirit'])
    order = {}        # умение -> части его камней поддержки по порядку: номер гнезда — место части в списке
    # уровень камня поддержки — из неогранённого камня поддержки какого уровня его делают (игрок видит его на «Игре»)
    skill_goals = {g.get('id'): g for g in goals if isinstance(g, dict) and g.get('kind') == 'skill'}
    for g in goals:
        if isinstance(g, dict) and g.get('kind') == 'support':
            # камень умения в гнезде мета-умения (их тема 2026-12-15: «богохульство там первый камень путы времени»): его
            # уровень — с какого уровня его огранивают, падать он начинает с зоны неогранённого камня умения (у камня
            # духа — своего), не раньше самого мета-умения
            own = skill_goals.get(g.get('for')) or {}
            name = english(g.get('title'))
            if name in ((idx['gems'].get(english(own.get('title'))) or {}).get('accepts') or ()):
                g.pop('supLevel', None)
                rec = idx['gems'].get(name) or {}
                if is_level(rec.get('level')):
                    g['skillGem'] = rec['level']
                    spirit = any(((cat.get('gems') or {}).get(k) or {}).get('type') == 'spirit' for k in rec.get('keys') or ())
                    table = 'spirit' if spirit and ((cat.get('rules') or {}).get('uncut') or {}).get('spirit') else 'skill'
                    set_opens(g, max([z for z in (uncut_zone(cat, table, rec['level']), own.get('opens')) if is_level(z)] or [0]))
                    g['levelZones'] = [uncut_zone(cat, table, lv) for lv in range(1, 21)]
                else:
                    g.pop('skillGem', None)
                    g.pop('levelZones', None)
                if rec.get('enemyCap'):
                    g['enemyCap'] = rec['enemyCap']
                else:
                    g.pop('enemyCap', None)
                continue
            g.pop('skillGem', None)
            g.pop('levelZones', None)
            g.pop('enemyCap', None)
            lvl = idx['sups'].get(english(g.get('title')))
            if lvl:
                g['supLevel'] = lvl
                # и с какой зоны его можно вставить: падает такой неогранённый камень поддержки и есть само умение (его
                # opens). Камень без срока до неё — «позже», как умение, камень которого ещё не падает
                own = skill_goals.get(g.get('for')) or {}
                set_opens(g, max([z for z in (uncut_zone(cat, 'support', lvl), own.get('opens')) if is_level(z)] or [0]))
            else:
                g.pop('supLevel', None)
    # картинка камня: название в плане бывает без английской половины («Blazing Glare»), а слова автора стоят после скобок («Кратер (Crater): к боссам»)
    pics = {(x.get('type') == 'support', x.get('name')): x['icon'] for x in (cat.get('gems') or {}).values() if x.get('icon')}
    shells = [(sup, name.split('{0}', 1), icon) for (sup, name), icon in pics.items() if '{0}' in (name or '')]

    def pic(sup, name):
        name = name or ''
        if (sup, name) in pics:
            return pics[sup, name]
        shell = next((icon for s, (head, tail), icon in shells
                      if s == sup and name.startswith(head) and name.endswith(tail) and len(name) > len(head) + len(tail)), None)
        return shell and monster_icon(name, shell, icons)
    for g in goals:
        if isinstance(g, dict) and g.get('kind') in ('skill', 'support'):
            sup = g['kind'] == 'support' and not g.get('skillGem')
            icon = pic(sup, english(g.get('title'))) or pic(sup, title_names(g.get('title'))[1])
            if icon:
                g['gemIcon'] = icon
            else:
                g.pop('gemIcon', None)
    # гнёзда — в порядке плана (ladders.order: по месту первого камня гнезда), как их показывают редактор и «Игра»
    for g in ladders.order(goals, raw.get('steps')):
        if not isinstance(g, dict) or g.get('kind') != 'support' or g.get('for') not in skills:
            continue
        parts = order.setdefault(g['for'], [])
        part = g.get('part') or '#' + str(g.get('id'))
        if part not in parts:
            parts.append(part)
        n = parts.index(part) + 1
        if skills[g['for']].get('ascendancy'):
            hero = (rule.get('level') or {}).get(str(n))
            if isinstance(hero, int):
                g['socket'] = {'n': n, 'hero': hero}
        else:
            orb = (rule.get('orbs') or {}).get(str(n))
            if orb:
                g['socket'] = {'n': n, 'orb': pair(names.get(orb), orb)}
    out = dict(raw, goals=goals)
    table = (cat.get('rules') or {}).get('gemHero')
    if table and not out.get('gemLevels'):
        out['gemLevels'] = list(table)
    return out


def with_stats(cat, raw, refs=()):
    """Каталог, в таблицу статов которого добавлены свои статы билда (raw — раздел statDefs плана) и свойства игры, на
    которые план ссылается (refs — stat_refs плана), и замечания к своим статам: (каталог, замечания). Добавить нечего —
    возвращается тот же каталог. Свой стат в таблице: ids — свойства игры из его строк; scale 0.5 — у строк «от # до #»
    (в стат идёт среднее); unit «%» — если все его строки процентные; flag — если строка одна и числа в ней нет (is_flag);
    own — пометка «стат билда, а не каталога». Название
    встаёт в слой каждого языка (statNames). Свойство игры — та же запись, что у своего стата из этой одной строки, с line
    (prop_record), названо строкой игры на каждом языке (prop_label). Запись statDefs, которая на деле свойство
    (def_prop), — тоже свойство. Запись плана главнее: id, который назван в statDefs, — его запись, а не свойство с тем же
    id. Исходный каталог не меняется."""
    if not cat or not cat.get('stats'):
        return cat, []
    defs, problems = stat_defs(cat, raw)
    table = dict(cat['stats'].get('stats') or {})
    props = prop_ids(cat)
    named = {d.get('id') for d in raw if isinstance(d, dict)} if isinstance(raw, list) else set()
    # id любой строки свойства из нескольких — свойство целиком под одним id (main_id; план тем же правилом приводит
    # same_stats)
    refs = [sid if sid in named else main_id(cat, sid) for sid in refs or ()]
    more = [sid for sid in dict.fromkeys(refs) if isinstance(sid, str) and sid in props and sid not in table
            and sid not in named]
    if not defs and not more:
        return cat, problems
    known = affix_lines(cat)
    order = list(cat['stats'].get('order') or table)
    lang = {code: dict(pack, statNames=dict(pack.get('statNames') or {})) for code, pack in (cat.get('lang') or {}).items()}

    def prop_in(sid, key):
        table[sid] = prop_record(cat, key)
        order.append(sid)
        for code, pack in lang.items():
            name = prop_label(cat, key, code)
            pack['statNames'][sid] = [name, name]

    def own_in(d):
        rec = dict(layers_of(i for key in d['lines'] for i in known[key]), own=True)
        if all(len(known[key]) == 2 for key in d['lines']):
            rec['scale'] = 0.5
        if all(is_percent(cat, key) for key in d['lines']):
            rec['unit'] = '%'
        if len(d['lines']) == 1 and is_flag(cat, d['lines'][0]):
            rec['flag'] = True
        table[d['id']] = rec
        order.append(d['id'])
        for pack in lang.values():
            pack['statNames'][d['id']] = [d['name'], d.get('short') or d['name']]
    # Порядок в таблице — по первой ссылке плана (refs: этапы, цели, награды маршрута); то, на что план не ссылается, —
    # за ним, в порядке statDefs. Так таблица одна и та же до первой записи билда (записи-свойства ещё в statDefs) и после
    # неё (их нет, план ссылается на те же id): по этому порядку идут строки предмета в окне сравнения (itemstats), ранги
    # «Крафта» (craftdesk) и строки рун (herostats). У планов, где statDefs заведены выбором в списки, — порядок statDefs.
    rank = {sid: n for n, sid in enumerate(dict.fromkeys(s for s in refs or () if isinstance(s, str)))}
    seq = sorted([(d['id'], d) for d in defs] + [(sid, None) for sid in more], key=lambda x: rank.get(x[0], len(rank)))
    for sid, d in seq:
        key = props[sid] if d is None else def_prop(cat, d)
        if key is not None:
            prop_in(sid, key)
        else:
            own_in(d)
    # то, что посчитано по таблице статов, в новом каталоге считается заново; остальное общее
    out = {k: v for k, v in cat.items()
           if k not in ('_stat_index', '_layer_index', '_stat_feeds', '_carriers', '_kinds', '_own_units', '_kind_stats',
                        '_weapon_cats')}
    out['stats'] = dict(cat['stats'], stats=table, order=order)
    out['lang'] = lang
    return out, problems


