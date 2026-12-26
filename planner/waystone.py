# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Путевой камень из буфера обмена: насколько он опасен.

Игрок наводит на путевой камень и копирует его (Ctrl+C или Ctrl+Alt+C). Плана для ответа не нужно:
каждое свойство камня стоит сколько-то очков опасности (база знаний knowledge/waystones.json; у свойств
с числом очки растут вместе с числом на камне), очки складываются, и сумма даёт ступень — легко, сносно,
тяжело, смертельно. Куда какой камень потратить (на босса — лёгкий, на простую карту — тяжёлый), решает
игрок. Ответ — одно слово и строки свойств, опасные сверху, у каждой её очки. Рядом — справка о тире:
не теряется ли на нём опыт и какого уровня неогранённые камни умений с него падают.

Вещь узнаётся по данным игры (каталог, часть waystones): тир — по названию камня на языке клиента,
аффикс — по строке текста, за которой стоит его семейство в игре. Строка, которой в каталоге нет
(осквернённый аффикс, зачарование Делириума, новый патч), показывается как неопознанная и никогда —
как безопасная.

Копия с камня (русский клиент, 2026-11-15):

    Класс предмета: Путевые камни
    Редкость: Редкий
    Тайный гамбит
    Путевой камень (Ур. 4)
    --------
    Доступно возрождений: 2 (augmented)
    Шанс выпадения путевого камня: +65% (augmented)
    --------
    Уровень предмета: 69
    --------
    { Префикс "Пробивающий" (Уровень: 1) }
    Урон монстров пробивает 8(6-8)% сопротивлений стихиям
    { Суффикс "шока" (Уровень: 1) }
    Область содержит участки заряженной земли — Неизменяемое значение
    --------
    Можно использовать в Машине картоходца, чтобы войти на карту. Путевые камни одноразовые.

Блок над аффиксами — сумма того, чем игра платит за каждый аффикс; сам по себе он не читается.
"""
import json
import re
from pathlib import Path
import basepick
import bossdanger
import core
import datafile
import faults
import gamedata
import i18n
import itemcopy
from i18n import tr

# ступени опасности по возрастанию и сумма очков, с которой каждая начинается, если база знаний молчит
LEVELS = ('easy', 'fair', 'hard', 'deadly')
LEVEL_FROM = {'fair': 2, 'hard': 5, 'deadly': 8}
# пометки в конце строки, с которыми строка — аффикс, даже если она стоит отдельной секцией
MOD_MARKS = ('desecrated', 'fractured', 'crafted')
MAP = 'Map'         # класс игры: путевой камень
RE_SIGN = re.compile(r'[+\-−]#')
# Доля уровней неогранённых камней умений в зоне: нижний, средний, верхний из тех, что там падают
GEM_SHARE = (tr('чаще'), tr('реже'), tr('редко'))


def norm(shape):
    """Форма строки без знака перед числом: «-#% максимум…» и «#% максимум…» — одна строка. Перенос внутри свойства —
    просто пробел (как у itemstats.norm)."""
    return ' '.join(RE_SIGN.sub('#', shape or '').split())


def _points_ok(spec):
    """Очки свойства записаны верно: число от нуля или список [до какого числа на камне, очки]."""
    one = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0   # noqa: E731
    if one(spec):
        return True
    return (isinstance(spec, list) and bool(spec)
            and all(isinstance(r, list) and len(r) == 2 and one(r[0]) and one(r[1]) for r in spec))


def points_of(spec, value):
    """Очки свойства по числу на камне. spec — число или список [до какого числа, очки] по возрастанию;
    числа на камне нет (не прочитано) — наибольшие очки: неизвестное не считается безопасным."""
    if not isinstance(spec, list):
        return spec
    if value is None:
        return max(p for _, p in spec)
    v = abs(value)
    for upto, pts in spec:
        if v <= upto:
            return pts
    return spec[-1][1]


def load_knowledge(path, cat=None):
    """База знаний об опасности свойств камня и замечания к ней: (словарь или None, [строки]).

    В файле: mods — семейство -> points (очки опасности: число или список [до какого числа на камне,
    очки]), off — черта героя, при которой свойство не действует, why — почему; levels — с какой суммы
    очков начинается ступень (fair, hard, deadly); traits — черты героя: узел дерева, по которому черта
    узнаётся, и её название. Свойство, которого нет в данных игры, и свойство игры без очков —
    замечания: после патча список не должен молча разойтись с игрой. Файл держит другая программа (datafile) — его
    прочтёт следующее обращение (App.load_know), и в журнал об этом не пишется.
    """
    try:
        raw = json.loads(datafile.raw(path).decode('utf-8-sig'))
    except FileNotFoundError:
        return None, [tr('Путевые камни: нет файла базы знаний %s') % Path(path).name]
    except (OSError, ValueError) as e:
        return None, [tr('Путевые камни: база знаний не прочитана: %s') %
                      faults.why(e, None if datafile.held(e) else 'waystones: %s' % path)]
    mods = raw.get('mods') if isinstance(raw, dict) else None
    if not isinstance(mods, dict):
        return None, [tr('Путевые камни: в базе знаний нет списка mods')]
    problems, clean = [], {}
    # черта — узел дерева: на другом языке страница зовёт его именем узла (i18n.NodeName)
    traits = {k: {'node': t['node'], 'name': i18n.NodeName(t.get('name') or k, t['node'], gamedata.title_names(t.get('name'))[1] or None)}
              for k, t in (raw.get('traits') if isinstance(raw.get('traits'), dict) else {}).items()
              if isinstance(t, dict) and isinstance(t.get('node'), str)}
    for fam, k in mods.items():
        if not isinstance(k, dict) or not _points_ok(k.get('points')):
            problems.append(tr('Путевые камни: у свойства %s нет очков опасности (points)') % fam)
            continue
        if k.get('off') is not None and k['off'] not in traits:
            problems.append(tr('Путевые камни: у свойства %s названа черта «%s», которой нет в traits') % (fam, k['off']))
            continue
        clean[fam] = {'points': k['points'], 'off': k.get('off'), 'why': k['why'] if isinstance(k.get('why'), str) else ''}
    known = ((cat or {}).get('waystones') or {}).get('mods') or {}
    if known:
        problems += [tr('Путевые камни: свойства %s нет в данных игры') % f for f in clean if f not in known]
        problems += [tr('Путевые камни: свойству %s не заданы очки опасности') % f for f in known if f not in clean]
    given = raw.get('levels') if isinstance(raw.get('levels'), dict) else {}
    levels = {k: given[k] if isinstance(given.get(k), (int, float)) and not isinstance(given.get(k), bool) else v
              for k, v in LEVEL_FROM.items()}
    if not levels['fair'] <= levels['hard'] <= levels['deadly']:
        problems.append(tr('Путевые камни: ступени (levels) должны идти по возрастанию: fair, hard, deadly'))
        levels = dict(LEVEL_FROM)
    return {'mods': clean, 'levels': levels, 'traits': traits}, problems


def hero_traits(know, taken):
    """Черты героя, от которых зависят очки свойств: те, чей узел дерева герой взял. taken — id взятых узлов."""
    taken = set(taken or ())
    return {k for k, t in ((know or {}).get('traits') or {}).items() if t['node'] in taken}


def tier_of(cat, item):
    """Тир путевого камня; None — это не путевой камень. Камень ли это, говорит класс предмета, а тир — название, каким его зовёт
    клиент (gamedata.client_name), целиком внутри имени: у волшебного камня вокруг стоят слова свойств («Wegstein (Level 4) des
    Wüstlings»). Такого названия каталог не знает — число в скобках. Слово класса не узнано — камень тот, чьё название известно."""
    tiers = ((cat or {}).get('waystones') or {}).get('tiers') or {}
    lang = item.get('lang')
    cls = ((((cat or {}).get('lang') or {}).get(lang) or {}).get('classes') or {}).get(item.get('cls'))
    if not tiers or cls not in (MAP, None):
        return None
    text = basepick.spaced('%s %s' % (item.get('name') or '', item.get('base') or '')).lower()
    for n, t in tiers.items():
        if basepick.whole(text, basepick.spaced(gamedata.client_name(cat, lang, t['name'])).lower()):
            return int(n)
    said = [n for n in basepick.RE_STEP.findall(text) if n in tiers] if cls == MAP else []
    return int(said[-1]) if said else None


def index(cat, lang):
    """Строка аффикса (форма без чисел и знаков) -> (семейство, номер строки в нём)."""
    texts = ((cat.get('lang') or {}).get(lang) or {}).get('stats') or {}
    out = {}
    for fam, f in ((cat.get('waystones') or {}).get('mods') or {}).items():
        for i, key in enumerate(f.get('lines') or []):
            for sh in texts.get(key) or []:
                out.setdefault(norm(sh), (fam, i))
    return out


def read(cat, item):
    """Путевой камень из разобранной копии (itemcopy.parse); None — вещь не путевой камень.

    mods — аффиксы по порядку: fam — семейство в игре (None — строка не опознана), text — строка как
    в игре, value — её первое число. blind — камень не опознан в игре, аффиксы скрыты. dark — аффиксы
    должны быть (камень волшебный или редкий), но ни одной их строки прочесть не удалось.
    """
    if not cat or not item:
        return None
    tier = tier_of(cat, item)
    if tier is None:
        return None
    t = cat['waystones']['tiers'][str(tier)]
    idx = index(cat, item.get('lang'))
    rows, by_fam = [], {}

    def add(fam, no, text, values):
        value = values[0] if values else None
        if fam is None:
            rows.append({'fam': None, 'text': text, 'value': value})
        elif fam in by_fam:
            # вторая строка того же аффикса (шанс крита и бонус крита): число строки — по её номеру (lines), число
            # свойства — с первой строки семейства
            by_fam[fam]['lines'][no] = value
            if no == 0:
                by_fam[fam].update(text=text, value=value)
        else:
            by_fam[fam] = {'fam': fam, 'text': text, 'value': value, 'lines': {no: value}}
            rows.append(by_fam[fam])

    # копия с заголовками (Ctrl+Alt+C): каждый аффикс — свой блок строк
    for m in item.get('mods') or []:
        hits = [(idx.get(norm(sh)), text, vals) for sh, text, vals in zip(m['shapes'], m['lines'], m['values'])]
        known = [h for h in hits if h[0]]
        if known:
            for (fam, no), text, vals in known:
                add(fam, no, text, vals)
        elif m['lines']:
            add(None, 0, ' / '.join(m['lines']), (m['values'] or [[]])[0])
    # простая копия (Ctrl+C): аффиксы — строки одной секции. Секция, где опознана хоть одна строка, —
    # секция аффиксов, и всё остальное в ней — тоже аффиксы, только неизвестные. Секции без опознанных
    # строк — не аффиксы (блок платы над ними, подсказка внизу); но строка с пометкой особого аффикса
    # (осквернённый, расколотый) — аффикс, где бы она ни стояла.
    plain = item.get('plain') or []
    mod_secs = {p['sec'] for p in plain if norm(p['shape']) in idx}
    for p in plain:
        if p['sec'] in mod_secs or p.get('mark') in MOD_MARKS:
            fam, no = idx.get(norm(p['shape'])) or (None, 0)
            add(fam, no, p['text'], p['values'])
    blind = not item.get('identified', True)
    dark = not blind and not rows and item.get('rarity') in ('magic', 'rare')
    return {'tier': tier, 'area': t['area'], 'band': t['band'], 'name': said_name(cat, item, t['name']),
            'lang': item.get('lang'), 'mods': rows, 'blind': blind, 'dark': dark}


def said_name(cat, item, en):
    """Имя камня для страницы: en — английское имя его тира («Waystone (Tier 5)»). Как у вещей (gamedata.item_words): имя редкого — как его
    написал клиент; одна строка — на странице языка клиента как есть, со словами свойств, на другой — имя камня этого тира."""
    name, lang = item.get('name'), item.get('lang')
    if not name or name != item.get('base'):
        return i18n.Raw(name) if name else name
    return i18n.ItemName(name if lang == i18n.SOURCE else gamedata.client_name(cat, i18n.SOURCE, en) or en, en, None, (lang, name))


# Свойства, которые меняют размер удара босса, и что каждое значит в счёте ударов (bossdanger.stone_parts): урон монстров,
# доп. урон огнём / холодом / молнией / хаосом, бонус крита (вторая строка свойства «криты»: шанс крита не считается —
# блок боссов и так считает каждый удар критом), пробивание, минус к максимуму сопротивлений, пробой брони. Их очки —
# по числам героя (judge, more): десятые доли прибавки урона по герою от ударов боссов карт тира. Остальные — по таблице.
HIT = {'MapMonsterDamageIncrease': 'dmg', 'MapMonsterDamageAsFire': 'fire', 'MapMonsterDamageAsCold': 'cold',
       'MapMonsterDamageAsLightning': 'lightning', 'MapMonsterDamageAsChaos': 'chaos', 'MapMonsterCritIncrease': 'critm',
       'MapMonstersElementalPenetration': 'pen', 'MapPlayerMaximumResists': 'maxres', 'MapMonsterArmourBreak': 'abreak'}
EXTRA = ('fire', 'cold', 'lightning', 'chaos')
# число свойства в счёте ударов: с какой строки семейства оно (у «критов» — бонус крита, вторая строка)
HIT_LINE = {'critm': 1}
# Горящая земля: урон огнём по участкам за 10 секунд (число свойства, а не строки на камне)
BURNING = 'MapSpreadBurningGround'


def _band_top(cat, stone, fam, line):
    """Наибольшее число строки line свойства fam в полосе значений тира камня (данные игры); нет — None. Число на камне
    не прочитано — берётся оно: неизвестное не считается безопасным."""
    bands = ((((cat or {}).get('waystones') or {}).get('mods') or {}).get(fam) or {}).get('bands') or {}
    rows = bands.get(stone.get('band')) or bands.get('any') or []
    return max(abs(x) for x in rows[line]) if len(rows) > line and rows[line] else None


def hidden_number(cat, stone, fam):
    """Число свойства, которого его строка в клиенте не показывает (горящая земля: «В области есть участки подожженной
    земли» — урон за 10 секунд скрыт), — число полосы тира камня (данные игры); у остальных — None: их число на камне."""
    f = (((cat or {}).get('waystones') or {}).get('mods') or {}).get(fam) or {}
    stats = (((cat or {}).get('lang') or {}).get(stone.get('lang')) or {}).get('stats') or {}
    shapes = stats.get((f.get('lines') or [None])[0]) or []
    if not shapes or any('#' in sh for sh in shapes):
        return None
    return _band_top(cat, stone, fam, 0)


def hit_mods(cat, stone):
    """Свойства камня, которые меняют размер удара: (вместе — st для bossdanger.stone_parts или None, {семейство: st
    одного свойства}). Число строки на камне не прочитано — наибольшее в полосе тира (_band_top)."""
    one = {}
    for m in stone.get('mods') or []:
        key = HIT.get(m.get('fam'))
        if key is None or m['fam'] in one:
            continue
        line = HIT_LINE.get(key, 0)
        x = (m.get('lines') or {}).get(line) if line else m.get('value')
        if x is None:
            x = _band_top(cat, stone, m['fam'], line)
        if key == 'abreak':
            one[m['fam']] = {'abreak': True}
        elif x is None:
            continue
        elif key in EXTRA:
            one[m['fam']] = {'extra': {key: abs(x)}}
        else:
            one[m['fam']] = {key: abs(x)}
    full = {}
    for st in one.values():
        for k, x in st.items():
            if k == 'extra':
                full.setdefault('extra', {}).update(x)
            elif k == 'abreak':
                full[k] = True
            else:
                full[k] = full.get(k, 0) + x
    return full or None, one


def burning(stone, hero, cat=None):
    """Горящая земля камня по герою: урон огнём в секунду (число свойства — за 10 секунд; сопротивление огню героя, его
    предел — ниже на «максимум сопротивлений» камня) и за сколько секунд он снимет запас героя (pool). None — свойства
    нет или героя нет."""
    m = next((x for x in stone.get('mods') or [] if x.get('fam') == BURNING), None)
    if m is None or not hero:
        return None
    per10 = m.get('value')
    if per10 is None:
        per10 = hidden_number(cat, stone, BURNING) or _band_top(cat, stone, BURNING, 0)
    if not per10:
        return None
    drop = (hit_mods(cat, stone)[0] or {}).get('maxres') or 0
    # тем же счётом, что урон во времени у боссов: с чертами героя (урон мимо щита, «принимается как …»)
    dps = bossdanger.through('dot', *bossdanger.stone_parts([('fire', abs(per10) / 10.0)], hero, 1.0, 'dot', {'maxres': drop}), hero)
    return {'dps': dps, 'sec': hero['pool'] / dps if dps > 0 else None}


def _num(x):
    return '%g' % x


def xp_note(cat, area, hero_level, exp=None):
    """Опыт за убийство на тире камня: {'pct'} — 100% — монстр уровня героя (core.xp_kill; exp — таблица опыта игры, без
    неё — только штраф), или None — уровень героя неизвестен. Справка одной цифрой, всегда тихо: ни прогнозов «с какого
    уровня», ни советов тира (защита — раньше опыта). Штраф — только к получаемому опыту: меньше нуля он не уходит, на
    добычу и очки атласа не влияет."""
    if not hero_level:
        return None
    return {'pct': core.xp_kill(hero_level, area, exp)}


def gem_levels(cat, area):
    """Какого уровня неогранённые камни умений падают в зоне такого уровня: [уровни по убыванию частоты]
    (правила каталога, раздел mapGems: с какого уровня зоны — от и до какого уровня). None — данных нет."""
    row = None
    for start, lo, hi in ((cat or {}).get('rules') or {}).get('mapGems') or []:
        if area >= start:
            row = (lo, hi)
    return list(range(row[0], row[1] + 1)) if row else None


def gem_needs(cat, levels):
    """Что нужно герою, чтобы пользоваться камнем умения такого уровня: {уровень камня: [уровень героя,
    интеллект для камня целиком на интеллекте]} — из правил каталога (gemHero, gemAttr)."""
    rules = (cat or {}).get('rules') or {}
    hero, attr = rules.get('gemHero') or [], (rules.get('gemAttr') or {}).get('100') or []
    return {n: [hero[n - 1] if 0 < n <= len(hero) else None, attr[n - 1] if 0 < n <= len(attr) else None]
            for n in levels or []}


def _half_up(x):
    """Целое по обычному округлению: половина — вверх (5% — уже очко)."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def hit_note(pct, st, hero):
    """Что свойство, меняющее удар, делает этому герою (правая ячейка строки): {'k': 'more', 'pct'} — урон по вам +N%;
    'less' — меньше 1%; не действует: 'res' — все сопротивления героя ниже предела не меньше чем на число камня
    («максимум сопротивлений»), 'res0' — сопротивления стихиям не выше 0% (пробивание ниже нуля не опускает),
    'armour' — брони нет (пробой брони), 'none' — удары боссов тира этого не получают. st — свойство в счёте ударов
    (hit_mods), hero — числа героя (bossdanger.hero_of)."""
    if pct >= 0.5:
        return {'k': 'more', 'pct': _half_up(pct)}
    if pct >= 0.05:
        return {'k': 'less'}
    st, hero = st or {}, hero or {}
    if st.get('maxres') and hero.get('res') and all(hero['res'][e] <= hero['cap'][e] - st['maxres'] for e in hero['res']):
        return {'k': 'res'}
    if st.get('pen') and hero.get('res') and all(hero['res'][e] <= 0 for e in ('fire', 'cold', 'lightning')):
        return {'k': 'res0'}
    if st.get('abreak') and hero.get('res') and not hero.get('armour'):
        return {'k': 'armour'}
    return {'k': 'none'}


def judge(cat, know, stone, hero_level=None, traits=(), lang=None, more=None, hero=None, exp=None):
    """Ответ по камню для страницы.

    verdict — ступень опасности: easy (легко), fair (сносно), hard (тяжело), deadly (смертельно) — по
    сумме очков свойств (score); unknown — решить нельзя: есть неопознанная строка или свойства скрыты
    (смертельная сумма уже прочитанных свойств сильнее неопознанного). rows — свойства, опасные сверху:
    pts — очки, cls — их размер для страницы (p0 — не опасно … p3 — тяжёлое, unknown — не опознано),
    label и val — короткая подпись и число, off — свойство не действует на героя (название его черты),
    why — почему. traits — черты героя (hero_traits). over — на сколько уровень зоны карты выше уровня
    героя (0 — не выше). xp — что тир значит для опыта (xp_note), gems — уровни камней умений в зоне.

    more — {семейство: на сколько процентов в среднем больше урона по герою от ударов боссов карт тира с одним этим
    свойством} (bossdanger.stone_tier): у свойств, меняющих удар (HIT), очки — десятые доли этой прибавки (очко ≈ +10%
    урона — так задумана шкала), note — что свойство делает герою (hit_note); остальные — очки таблицы. by — 'hero'
    (more есть) или 'table'. hero — числа героя (bossdanger.hero_of): у горящей земли note {'k': 'burn', 'sec'} — за
    сколько секунд она снимет запас героя (очки — по таблице)."""
    packs = (cat or {}).get('lang') or {}
    labels = ((packs.get(lang) or {}).get('wayMods') or (packs.get(stone.get('lang')) or {}).get('wayMods')
              or (packs.get('ru') or {}).get('wayMods') or {})
    kmods = (know or {}).get('mods') or {}
    names = (know or {}).get('traits') or {}
    singles = hit_mods(cat, stone)[1] if more is not None else {}
    # неопознанное свойство зовётся своей строкой — на языке страницы, если такую строку игра знает
    said = lambda text: ' / '.join(itemcopy.line_on(cat or {}, stone.get('lang'), x, lang) if lang else x for x in text.split(' / '))    # noqa: E731
    rows = []
    for m in stone['mods']:
        k = kmods.get(m['fam']) if m['fam'] else None
        label, tpl = labels.get(m['fam']) or (said(m['text']), '')
        row = {'fam': m['fam'], 'label': label, 'text': m['text'],
               'val': tpl.replace('#', _num(m['value'])) if tpl and m['value'] is not None else '', 'note': None}
        if not k:
            row.update(pts=0, cls='unknown', off=None,
                       why=tr('свойство не опознано: прочитать самому') if not m['fam'] else tr('свойству не заданы очки опасности'))
        elif k['off'] in traits:
            # у героя есть то, от чего свойство не действует (после «Иммунитета к хаосу» — урон хаосом)
            name = names[k['off']]['name']
            row.update(pts=0, cls='p0', off=name, why=tr('не действует: у героя %s') % name)
        else:
            if more is not None and m['fam'] in more:
                # по числам героя: десятые доли прибавки урона от ударов боссов карт тира
                pct = more[m['fam']]
                pts, row['note'] = max(0, _half_up(pct / 10.0)), hit_note(pct, singles.get(m['fam']), hero)
            else:
                # число, которого строка не показывает (горящая земля), — число полосы тира, а не наибольшие очки
                value = m['value'] if m['value'] is not None else hidden_number(cat, stone, m['fam'])
                pts = points_of(k['points'], value)
                if m['fam'] == BURNING and hero is not None:
                    fire = burning(stone, hero, cat)
                    if fire and fire['sec']:
                        row['note'] = {'k': 'burn', 'sec': _half_up(fire['sec'])}
            row.update(pts=pts, cls='p0' if pts <= 0 else 'p1' if pts <= 2 else 'p2' if pts <= 4 else 'p3',
                       off=None, why=k['why'])
        rows.append(row)
    score = sum(r['pts'] for r in rows)
    levels = (know or {}).get('levels') or LEVEL_FROM
    verdict = next(lv for lv in reversed(LEVELS) if lv == 'easy' or score >= levels[lv])
    note = None
    if stone.get('blind'):
        verdict, note = 'unknown', tr('камень не опознан: свойства скрыты')
    elif stone.get('dark'):
        verdict, note = 'unknown', tr('свойства не прочитаны')
    elif verdict != 'deadly' and any(r['cls'] == 'unknown' for r in rows):
        verdict = 'unknown'
    # опасные сверху, неопознанные — выше всех; внутри равных — как на камне (сортировка устойчива), а по числам героя
    # то, что не действует, — ниже
    idle = lambda r: more is not None and (bool(r['off']) or (r['note'] or {}).get('k') in ('res', 'res0', 'armour', 'none'))  # noqa: E731
    rows.sort(key=lambda r: (-(99 if r['cls'] == 'unknown' else r['pts']), idle(r)))
    over = max(0, stone['area'] - hero_level) if hero_level else 0
    gems = gem_levels(cat, stone['area'])
    return {'at': stone.get('at'), 'name': stone.get('name'), 'tier': stone['tier'], 'area': stone['area'],
            'hero': hero_level or None, 'over': over, 'verdict': verdict, 'score': score, 'rows': rows,
            'note': note, 'xp': xp_note(cat, stone['area'], hero_level, exp), 'gems': gems,
            'gemNeed': gem_needs(cat, gems), 'by': 'hero' if more is not None else 'table'}
