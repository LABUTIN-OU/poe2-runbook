# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Флаконы и обереги — места плана (работа «Флаконы и обереги», задание 2).

Места из игры, в каждом плане (places.IDS), автор их не заводит: «Флакон жизни» (берёт только LifeFlask), «Обереги»
(UtilityFlask — ячейки 1…6) и «Флакон маны» (ManaFlask), в порядке пояса игры. Флакон — место одного предмета, как пояс:
память надетого — «flask-life/», «flask-mana/». Обереги — место с ячейками, как гнёзда у самоцветов: память — «charms/<N>»
(cell_key), цели — по оберегу на каждый, которого план хочет (цели одного периода — не лесенка: каждый оберег свой).

  Ячейки героя — сколько у него сейчас: «Ячейки для оберегов» (готовый стат CELLS) — строка надетого пояса «Имеет #
             ячейки для оберегов», num_charm_slots надетого (руна в оружии, идол в доспехе), узлы дерева и восхождения
             (числа узлов — модель героя), Медальон — по отметке его цели (лог 1.0 этой награды не пишет: reward_cells);
             не больше MAX_CELLS. Оберег, надетый в ячейку сверх насчитанных, её открывает.
  Ячейки плана — наибольшее, что план может дать на шаге (plan_cells): пояс (до 2 — неявное свойство пояса), узлы
             версий дерева и восхождения этапа, Медальон со своего шага, цели по стату «Ячейки для оберегов» на вещах.
  Готовые статы — числа подсказки предмета (flasks.numbers задания 1): флакон — восстановление за глоток, сколько сразу,
             за сколько секунд, в секунду, глотков в запасе, заряды; оберег — здоровье и мана при использовании, оборона,
             длительность; строки, число которых и есть стат («#% увеличение количества получаемых зарядов»), — текстом
             игры. Они встают в таблицу статов каталога при его загрузке (prime): список «что лучше» места — тот же
             список этапа «по слотам», мера — та же (herostats.compare).

Здесь — чистые функции над каталогом, планом и памятью надетого; окно, «Надеть» и «Игра» — server.py."""
import flasks
import i18n
from i18n import tr

LIFE, CHARMS, MANA = 'flask-life', 'charms', 'flask-mana'
IDS = (LIFE, CHARMS, MANA)                  # порядок пояса игры: флакон жизни · обереги · флакон маны
FLASKS = (LIFE, MANA)                       # места одного предмета
CLASS = {LIFE: 'LifeFlask', CHARMS: 'UtilityFlask', MANA: 'ManaFlask'}
# Названия мест — словами клиента; на другие языки их переводит слой plan языковых файлов (как названия мест игры).
NAMES = {LIFE: 'Флакон жизни', CHARMS: 'Обереги', MANA: 'Флакон маны'}
CELL = CHARMS + '/'                         # память оберега: «charms/<N>»
MAX_CELLS = 6
CELLS = 'charm_slots'                       # готовый стат «Ячейки для оберегов»
# свойства игры, что дают ячейки: строка пояса (неявное), «+# к ячейкам» самого предмета и глобальное (узлы, руна, идол)
CELL_KEYS = ('local_charm_slots', 'local_additional_charm_slots', 'num_charm_slots')
BELT_CELLS = 'BeltImplicitCharmSlots2'      # неявное свойство каждого пояса 1.0 (копии автора: «Имеет 1(1-2) ячейку»)
SECONDS = tr('сек')

# Готовые статы мест: id -> (места, запись таблицы статов, название). Название — существительным (число складывает счёт
# из базы, качества и строк: поправка 7 ведущей), у стата из одной строки игры — сама строка (line: ключ строки). prop —
# число подсказки предмета (props_of), local — строки, которые уже внутри него; ids — строка, число которой и есть стат.
# less — меньше значит лучше (время восстановления). places — где стат выбирают (поле «Добавить стат» мест).
READY = (
    ('flask_life', (LIFE,), {'prop': 'flask_life', 'local': list(flasks.AMOUNT['life'])}, tr('Восстановление здоровья')),
    ('flask_mana', (MANA,), {'prop': 'flask_mana', 'local': list(flasks.AMOUNT['mana'])}, tr('Восстановление маны')),
    ('flask_instant', FLASKS, {'prop': 'flask_instant', 'local': [flasks.INSTANT_PART, flasks.INSTANT_ALL]},
     tr('Мгновенное восстановление')),
    ('flask_secs', FLASKS, {'prop': 'flask_secs', 'local': [flasks.SPEED], 'less': True, 'unit': SECONDS},
     tr('Время восстановления')),
    ('flask_per_sec', FLASKS, {'prop': 'flask_per_sec', 'local': [flasks.SPEED]}, tr('Восстановление в секунду')),
    ('flask_low_life', (LIFE,), {'ids': [flasks.LOW['life']], 'unit': '%'}, ('line', flasks.LOW['life'])),
    ('flask_low_mana', (MANA,), {'ids': [flasks.LOW['mana']], 'unit': '%'}, ('line', flasks.LOW['mana'])),
    ('flask_minions', (LIFE,), {'ids': [flasks.MINIONS], 'unit': '%'}, ('line', flasks.MINIONS)),
    ('charm_life', (CHARMS,), {'ids': [flasks.CHARM_LIFE]}, tr('Здоровье при использовании')),
    ('charm_mana', (CHARMS,), {'ids': [flasks.CHARM_MANA]}, tr('Мана при использовании')),
    ('charm_guard', (CHARMS,), {'ids': [flasks.GUARD]}, tr('Оборона')),
    ('charm_secs', (CHARMS,), {'prop': 'charm_secs', 'local': [flasks.DURATION], 'unit': SECONDS}, tr('Длительность')),
    ('flask_uses', IDS, {'prop': 'flask_uses', 'local': [flasks.CHARGES_INC, flasks.CHARGES_FLAT, flasks.USED_INC]},
     tr('Запас использований')),
    ('flask_charges', IDS, {'prop': 'flask_charges', 'local': [flasks.CHARGES_INC, flasks.CHARGES_FLAT]}, tr('Заряды')),
    ('flask_gain', IDS, {'ids': [flasks.GAIN_INC], 'unit': '%'}, ('line', flasks.GAIN_INC)),
    ('flask_on_kill', IDS, {'ids': [flasks.ON_KILL], 'unit': '%'}, ('line', flasks.ON_KILL)),
    ('flask_per_min', IDS, {'ids': [flasks.PER_SECOND]}, ('line', flasks.PER_SECOND)),
)
READY_IDS = tuple(sid for sid, _p, _r, _n in READY)
# Числа оберега, когда списка «Обереги» план не написал (charm_measure): что он даёт при срабатывании, сколько длится и как часто сработает
CHARM_USUAL = ('charm_guard', 'charm_life', 'charm_mana', 'charm_secs', 'flask_uses', 'flask_gain', 'flask_on_kill', 'flask_per_min')
# Чем сравнивают флаконы, когда план об этом молчит (with_usual): список один на все планы — сколько флакон восстанавливает, потом заряды
USUAL = {place: {'order': (amount,), 'sum': ('flask_per_min', 'flask_gain'), 'tie': ()} for place, amount in ((LIFE, 'flask_life'), (MANA, 'flask_mana'))}
# строка подсказки, из которой готовый стат берёт число (copy.flask слоя языка): её текст — «число самого предмета «…»»
TIP = {'flask_life': 'life', 'flask_mana': 'mana', 'flask_instant': None, 'flask_secs': None, 'flask_per_sec': None,
       'charm_secs': 'lasts', 'flask_uses': 'consumes', 'flask_charges': 'consumes'}


def is_place(sid):
    """Место флакона или оберегов."""
    return sid in IDS


def cell_key(n):
    """Память оберега в ячейке n (с 1)."""
    return '%s%d' % (CELL, n)


def cell_of(key):
    """Номер ячейки памяти оберега; не ячейка — None."""
    if not isinstance(key, str) or not key.startswith(CELL):
        return None
    tail = key[len(CELL):]
    return int(tail) if tail.isdigit() and 1 <= int(tail) <= MAX_CELLS else None


def is_charm(item):
    """Предмет — оберег (класс игры UtilityFlask)."""
    return isinstance(item, dict) and item.get('cls_id') == CLASS[CHARMS]


def place_of(item):
    """Место предмета по классу: флакон жизни, обереги, флакон маны; иначе None."""
    cls = (item or {}).get('cls_id') if isinstance(item, dict) else None
    return next((pid for pid, c in CLASS.items() if c == cls), None)


# --- готовые статы ---------------------------------------------------------------------------------------------------

def props_of(n):
    """Числа подсказки (flasks.numbers / of_base) — свойствами предмета для паспорта: {prop: число}."""
    if not isinstance(n, dict):
        return {}
    out = {}
    if n.get('kind') in ('life', 'mana'):
        out['flask_' + n['kind']] = n.get('recover')
        out['flask_instant'] = n.get('instant')
        out['flask_secs'] = n.get('secs')
        out['flask_per_sec'] = n.get('perSec')
    elif n.get('kind') == 'charm':
        out['charm_secs'] = n.get('secs')
    out['flask_uses'] = n.get('uses')
    out['flask_charges'] = n.get('charges')
    return {k: v for k, v in out.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def item_props(cat, item):
    """Готовые числа флакона или оберега из копии — свойствами предмета (itemstats.passport); не флакон — {}."""
    if not isinstance(item, dict) or place_of(item) is None:
        return {}
    try:
        return props_of(flasks.numbers(cat, item))
    except (KeyError, TypeError, ValueError, AttributeError, ZeroDivisionError):
        return {}


def own_cell_label(layer, key='num_charm_slots'):
    """Своя подпись ячеек оберегов у клиента языка — когда своей строки свойства key у него нет (в слое строка
    английская, gameEnglish): подпись свойства пояса ItemDisplayBeltCharmSlots (слой copy.flask.slots). Так у
    турецкого клиента игры 1.0: строки num_charm_slots нет, пояс подписан «Tılsım Boşlukları» — а не «Charm Slots».
    None — строка своя или подписи нет."""
    if key not in set(layer.get('gameEnglish') or ()):
        return None
    got = [s.strip() for s in ((layer.get('copy') or {}).get('flask') or {}).get('slots') or ()
           if isinstance(s, str) and s.strip()]
    return got[0] if got else None


def _cell_name(cat, code):
    """«Ячейки для оберегов» словами игры на языке code: строка свойства num_charm_slots без числа («# ячейки для
    оберегов» → «Ячейки для оберегов»; craftdesk.charm_name — то же правило); своей строки у клиента нет — его подпись
    свойства пояса (own_cell_label); нет строки — перевод программы."""
    layer = (cat.get('lang') or {}).get(code) or {}
    own = own_cell_label(layer)
    if own:
        return own
    stats = layer.get('stats') or {}
    shapes = [s for s in stats.get('num_charm_slots') or () if isinstance(s, str) and '#' in s]
    if shapes:
        head, _sep, tail = max(shapes, key=len).partition('#')
        text = ' '.join((head if head.strip() else tail).split())
        if text:
            return text[:1].upper() + text[1:]
    return str.__str__(i18n.to(tr('Ячейки для оберегов'), code))


def prime(cat):
    """Готовые статы мест флаконов и оберегов и «Ячейки для оберегов» — в таблицу статов каталога, их названия — в слой
    каждого языка (statNames), белые числа баз флаконов и оберегов — свойствами баз (props: мера «один лучший аффикс»
    свойства самого предмета — herostats.own_unit, где стат бывает — slotstats.carriers). Каталог без флаконов (данные
    0.5) и без таблицы статов не меняется. Повторный вызов ничего не добавляет."""
    if not isinstance(cat, dict) or not isinstance(cat.get('stats'), dict) or not cat.get('bases'):
        return cat
    if not any(isinstance(b, dict) and b.get('flask') and flasks.kind_of(b.get('class')) for b in cat['bases'].values()):
        return cat
    table = cat['stats'].setdefault('stats', {})
    if CELLS in table and all(sid in table for sid in READY_IDS):
        return cat
    order = cat['stats'].setdefault('order', list(table))
    known = set()
    for pack in (cat.get('lang') or {}).values():
        known.update(((pack or {}).get('stats') or {}).keys())
    for sid, places, rec, _name in READY:
        row = {k: (list(v) if isinstance(v, list) else v) for k, v in rec.items()}
        for field in ('ids', 'local'):
            if field in row:
                row[field] = [i for i in row[field] if i in known]
        row['places'] = list(places)
        table[sid] = row
        if sid not in order:
            order.append(sid)
    table[CELLS] = {'ids': [i for i in CELL_KEYS if i in known], 'limit': 'charms',
                    # неявное свойство пояса (каждый пояс 1.0 его несёт, в таблице баз игры его нет): где стат бывает
                    'implicitOn': {'Belt': BELT_CELLS}}
    if CELLS not in order:
        order.append(CELLS)
    for code, pack in (cat.get('lang') or {}).items():
        if not isinstance(pack, dict):
            continue
        names = pack.setdefault('statNames', {})
        texts = pack.get('stats') or {}
        for sid, _places, _rec, name in READY:
            if isinstance(name, tuple):
                shapes = texts.get(name[1]) or ((cat['lang'].get('en') or {}).get('stats') or {}).get(name[1]) or [name[1]]
                text = str(shapes[0])
            else:
                text = str.__str__(i18n.to(name, code)) if code != i18n.SOURCE else str.__str__(name)
            names[sid] = [text, text]
        cell = _cell_name(cat, code)
        names[CELLS] = [cell, cell]
    for b in cat['bases'].values():
        if isinstance(b, dict) and b.get('flask') and flasks.kind_of(b.get('class')):
            got = props_of(flasks.of_base(cat, b))
            if got:
                b['props'] = dict(b.get('props') or {}, **got)
    # то, что посчитано по таблице статов, считается заново
    for k in ('_stat_index', '_layer_index', '_stat_feeds', '_carriers', '_kinds', '_own_units', '_kind_stats', '_line_index'):
        cat.pop(k, None)
    return cat


def place_stats(cat, place):
    """Готовые статы места (поле «Добавить стат» места): [id] по порядку таблицы; «Ячейки для оберегов» — нет (это стат
    пояса и других мест)."""
    table = (((cat or {}).get('stats') or {}).get('stats')) or {}
    return [sid for sid in READY_IDS if sid in table and place in (table[sid].get('places') or ())]


def tip(cat, sid, lang):
    """Строка подсказки предмета, из которой готовый стат берёт число («Восстанавливает # здоровья за # сек.»), словами
    клиента языка lang; у стата из одной строки игры — None (его название и есть строка)."""
    key = TIP.get(sid)
    if key is None and sid in ('flask_instant', 'flask_secs', 'flask_per_sec'):
        key = 'life'
    if key is None:
        return None
    pack = (((cat or {}).get('lang') or {}).get(lang) or {}).get('copy') or {}
    shapes = (pack.get('flask') or {}).get(key) or ()
    text = max(shapes, key=len) if shapes else None
    return text.replace('{0}', '#').replace('{1}', '#') if isinstance(text, str) else None


# --- ячейки ------------------------------------------------------------------------------------------------------------

def worn_cells(worn):
    """Обереги в ячейках по памяти надетого: {N: запись} по номеру."""
    out = {}
    for key, entry in (worn or {}).items():
        n = cell_of(key)
        if n is not None and isinstance(entry, dict) and entry.get('item'):
            out[n] = entry
    return dict(sorted(out.items()))


def without(worn):
    """Память надетого без оберегов в ячейках (то, что ячеек не знает: крафт, герой для боя)."""
    return {k: e for k, e in (worn or {}).items() if cell_of(k) is None}


def is_cell_reward(g):
    """Цель-награда, которая даёт ячейку оберега (Медальон: коды награды — свойства ячеек)."""
    keys = g.get('reward') if isinstance(g, dict) else None
    keys = [keys] if isinstance(keys, str) else keys if isinstance(keys, list) else []
    return any(k in CELL_KEYS for k in keys)


def reward_title(g):
    """Название награды без выбранного варианта: «Медальон (Medallion): +1 ячейка для оберегов, …» -> «Медальон
    (Medallion)» (как «Проверка» называет награду с выбором)."""
    return str(g.get('title') or g.get('id') or '').split(': ', 1)[0]


def reward_nodes(cat):
    """Узлы наград, что дают ячейку (Медальон — оба варианта): id узлов дерева."""
    return {n['id'] for n in ((((cat or {}).get('flasks') or {}).get('slots') or {}).get('nodes') or ())
            if isinstance(n, dict) and n.get('reward') and n.get('id')}


def cell_nodes(cat):
    """Узлы дерева и восхождения, что дают ячейку: [{id, name, ascendancy?, n}] (часть flasks каталога)."""
    out = []
    for n in ((((cat or {}).get('flasks') or {}).get('slots') or {}).get('nodes') or ()):
        if isinstance(n, dict) and n.get('id') and not n.get('reward'):
            v = sum(x for k, x in (n.get('stats') or {}).items() if k in CELL_KEYS and isinstance(x, (int, float)))
            if v:
                out.append({'id': n['id'], 'name': n.get('name') or n['id'], 'asc': bool(n.get('ascendancy')), 'n': int(v)})
    return out


def belt_top(cat):
    """Сколько ячеек даёт неявное свойство пояса — верх его броска (каталог: flasks.slots.mods)."""
    rec = ((((cat or {}).get('flasks') or {}).get('slots') or {}).get('mods') or {}).get(BELT_CELLS) or {}
    vals = rec.get('vals') or [1, 2]
    return int(vals[-1] or 0) if vals else 2


def unique_cells(cat, g):
    """Ячейки оберегов уникального предмета, которым названа цель-предмет: каталог uniques[имя].charmSlots ({implicit,
    local, global, top} — числа карточки; catalog/unique_grants.py). Уникальный — по полю unique цели (gamedata.with_facts),
    иначе по английской части названия. Не уникальный или ячеек у него нет — None."""
    if not isinstance(g, dict) or g.get('part') or g.get('stat') or g.get('any'):
        return None
    uniques = (cat or {}).get('uniques') or {}
    name = g.get('unique') if isinstance(g.get('unique'), str) else None
    if not name:
        title = g.get('title') if isinstance(g.get('title'), str) else ''
        name = title[title.rfind('(') + 1:title.rfind(')')].strip() if '(' in title and title.rstrip().endswith(')') else title
    rec = uniques.get(name) if name else None
    cells = (rec or {}).get('charmSlots') if isinstance(rec, dict) else None
    return cells if isinstance(cells, dict) and isinstance(cells.get('top'), int) and cells['top'] > 0 else None


def place_goals(plan, slot, pos, steps_idx=None):
    """Цели-предметы места slot в периоде, что на шаге pos в ходу: [цель] (период — шаг use цели, позже начавшийся
    сменяет прежний; у места без периодов — все его цели)."""
    idx = steps_idx if steps_idx is not None else {s.get('id'): i for i, s in enumerate(plan.get('steps') or [])
                                                  if isinstance(s, dict)}
    mine = [g for g in plan.get('goals') or () if isinstance(g, dict) and g.get('slot') == slot and not g.get('part')
            and not g.get('stat')]
    p = pos if isinstance(pos, int) else 0
    starts = sorted({idx[g['use']] if g.get('use') in idx else -1 for g in mine})
    live = [s for s in starts if s <= p]
    if not live:
        return []
    return [g for g in mine if (idx[g['use']] if g.get('use') in idx else -1) == live[-1]]


def plan_cells(cat, plan, pos, steps_idx=None):
    """Наибольшее число ячеек, какое план может дать на шаге pos, и откуда: (N, [{what, n, at?, node?, goal?, slot?}]).
    Пояс — до верха неявного свойства обычного пояса (или цель по стату на поясе выше), а уникальный пояс периода, что в
    ходу, — своим верхом (неявное и свои ячейки: «Волшебная кровь» — до 3, «Цацконосец» — до 5); уникальный на другом месте
    в его периоде — своим верхом («Прагматизм»: +1–3); узлы дерева и восхождения версий этапа шага; Медальон и другие
    награды с ячейкой — со своего шага; цели по стату «Ячейки для оберегов» на других вещах — со своего шага. Не больше
    MAX_CELLS."""
    import buildstage
    idx = steps_idx if steps_idx is not None else {s.get('id'): i for i, s in enumerate(plan.get('steps') or [])
                                                  if isinstance(s, dict)}
    goals = [g for g in plan.get('goals') or () if isinstance(g, dict)]
    p = pos if isinstance(pos, int) else 0
    steps = [s for s in plan.get('steps') or () if isinstance(s, dict)]

    def by(g):
        need = idx.get(g.get('need'))
        return need is None or need <= p

    def start(g):
        # шаг, с которого носят цель: начало её периода (use); с начала забега — None
        return g.get('use') if g.get('use') in idx else None

    rows = []
    belt = belt_top(cat)
    floors = [g for g in goals if g.get('stat') == CELLS and g.get('slot') == 'belt' and isinstance(g.get('min'), (int, float))
              and not isinstance(g.get('min'), bool) and by(g)]
    if floors:
        belt = max([belt] + [int(g['min']) for g in floors])
    # уникальные цели мест в их периоде, что в ходу: у места — самый большой верх (место носит один предмет)
    uniq = {}
    for slot in sorted({g.get('slot') for g in goals if isinstance(g.get('slot'), str)} - {CHARMS}):
        best = None
        for g in place_goals(plan, slot, p, idx):
            cells = unique_cells(cat, g)
            if cells and (best is None or cells['top'] > best[1]['top']):
                best = (g, cells)
        if best:
            uniq[slot] = best
    if 'belt' in uniq and uniq['belt'][1]['top'] > belt:
        g, cells = uniq.pop('belt')
        rows.append({'what': 'unique', 'goal': g['id'], 'title': reward_title(g), 'slot': 'belt', 'n': cells['top'],
                     'at': start(g)})
    else:
        uniq.pop('belt', None)
        rows.append({'what': 'belt', 'n': belt})
    for slot, (g, cells) in sorted(uniq.items()):
        rows.append({'what': 'unique', 'goal': g['id'], 'title': reward_title(g), 'slot': slot, 'n': cells['top'],
                     'at': start(g)})
    taken = set()
    for key in ('tree', 'ascendancy'):
        ph = buildstage.version(plan, key, p) or {}
        taken.update(n.get('id') for n in ph.get('nodes') or () if isinstance(n, dict))
    for node in cell_nodes(cat):
        if node['id'] in taken:
            rows.append({'what': 'node', 'node': node['id'], 'name': node['name'], 'n': node['n']})
    for g in goals:
        if is_cell_reward(g) and by(g):
            rows.append({'what': 'reward', 'goal': g['id'], 'title': reward_title(g), 'n': 1, 'at': g.get('need')})
    for g in goals:
        if (g.get('stat') == CELLS and g.get('slot') not in (None, 'belt') and isinstance(g.get('min'), (int, float))
                and not isinstance(g.get('min'), bool) and by(g)):
            rows.append({'what': 'goal', 'goal': g['id'], 'slot': g['slot'], 'n': int(g['min']), 'at': g.get('need')})
    return min(MAX_CELLS, sum(r['n'] for r in rows)), rows


def period_goals(plan, pos, steps_idx=None):
    """Цели-обереги периода, который на шаге pos в ходу: [цель] по порядку плана (период — с какого шага цели «Обереги»
    носят: use; позже начавшийся период сменяет прежний)."""
    idx = steps_idx if steps_idx is not None else {s.get('id'): i for i, s in enumerate(plan.get('steps') or [])
                                                  if isinstance(s, dict)}
    mine = [g for g in plan.get('goals') or () if isinstance(g, dict) and g.get('slot') == CHARMS and not g.get('part')
            and not g.get('stat')]
    p = pos if isinstance(pos, int) else 0
    starts = sorted({idx[g['use']] if g.get('use') in idx else -1 for g in mine})
    live = [s for s in starts if s <= p]
    cur = live[-1] if live else None
    if cur is None:
        return []
    return [g for g in mine if (idx[g['use']] if g.get('use') in idx else -1) == cur]


def periods(plan, steps_idx=None):
    """Периоды «Оберегов»: [(номер шага начала или -1, [цели])] по порядку."""
    idx = steps_idx if steps_idx is not None else {s.get('id'): i for i, s in enumerate(plan.get('steps') or [])
                                                  if isinstance(s, dict)}
    mine = [g for g in plan.get('goals') or () if isinstance(g, dict) and g.get('slot') == CHARMS and not g.get('part')
            and not g.get('stat')]
    out = {}
    for g in mine:
        out.setdefault(idx[g['use']] if g.get('use') in idx else -1, []).append(g)
    return sorted(out.items())


def most_at(plan, pos, end=None, steps_idx=None):
    """Сколько оберегов план хочет носить сразу — больше всего на шагах pos…end (предел «до N по оберегам плана»)."""
    idx = steps_idx if steps_idx is not None else {s.get('id'): i for i, s in enumerate(plan.get('steps') or [])
                                                  if isinstance(s, dict)}
    p = pos if isinstance(pos, int) else 0
    last = p if end is None else max(p, end)
    best = len(period_goals(plan, p, idx))
    for start, gs in periods(plan, idx):
        if p < start <= last:
            best = max(best, len(gs))
    return best


def assign(goals, cells, fits):
    """Какой оберег в ячейке закрывает какую цель: {id цели: N} — наибольшее паросочетание: каждый оберег закрывает одну
    цель, каждая цель — один оберег, закрыто как можно больше целей (fits(цель, предмет) — подходит ли). Когда всех не
    закрыть, первыми закрываются цели по порядку goals (по сроку): дополняющие пути Куна по их порядку — цель, которую
    закрыли, закрытой и остаётся, а её оберег может перейти к другой её подходящей ячейке. Так цель-группа «Обереги
    (Charm)» с ранним сроком не забирает Тающий, который нужен цели «Тающий оберег», когда рядом надет Серебряный.
    Ячеек и целей не больше MAX_CELLS — перебор дешёвый."""
    items = {n: ((entry or {}).get('item') or {}) for n, entry in cells.items()}
    can = {g['id']: [n for n in sorted(items) if fits(g, items[n])] for g in goals}
    owner = {}          # ячейка -> id цели

    def augment(gid, seen):
        for n in can[gid]:
            if n in seen:
                continue
            seen.add(n)
            if n not in owner or augment(owner[n], seen):
                owner[n] = gid
                return True
        return False
    for g in goals:
        augment(g['id'], set())
    return {gid: n for n, gid in sorted(owner.items())}


def strip(at_plan):
    """Билд на шаге без мест флаконов и оберегов и без их статов в списках — для того, что этих мест не знает («Крафт»
    до задания 3). Сам билд не меняется."""
    if not isinstance(at_plan, dict):
        return at_plan
    out = dict(at_plan)
    out['slots'] = [s for s in at_plan.get('slots') or [] if s.get('id') not in IDS]
    if isinstance(at_plan.get('keys'), dict):
        out['keys'] = {k: v for k, v in at_plan['keys'].items() if k not in IDS}
    out.pop('charms', None)
    gone = set(READY_IDS) | {CELLS}
    lists = at_plan.get('lists')
    if isinstance(lists, dict):
        clean = {}
        for k, lst in lists.items():
            if k in IDS:
                continue
            if isinstance(lst, dict):
                lst = dict(lst, **{g: [x for x in lst.get(g) or [] if (x.get('id') if isinstance(x, dict) else x) not in gone]
                                   for g in ('order', 'sum', 'tie') if g in lst})
            clean[k] = lst
        out['lists'] = clean
    if isinstance(at_plan.get('stats'), list):
        out['stats'] = [x for x in at_plan['stats'] if (x.get('id') if isinstance(x, dict) else x) not in gone]
    for key in ('limits', 'limitsNow'):
        if isinstance(at_plan.get(key), dict):
            out[key] = {k: v for k, v in at_plan[key].items() if k not in gone}
    return out


def charm_sources(cat, plan):
    """Откуда у плана ячейки оберегов — для карточки «Обереги» редактора (строка «Ячейки», только чтение): тот же счёт, что
    plan_cells, по всем шагам плана — {max — больше всего ячеек на одном шаге, rows — [{what: belt | unique | node | reward
    | goal, n, at — шаг, с которого (id; с начала забега — None), name — узел, title — уникальный или награда, slot —
    место уникального или цели по стату}]}: источник — один раз, с первого шага, где он есть."""
    steps = [s for s in plan.get('steps') or () if isinstance(s, dict) and s.get('id')]
    idx = {s['id']: i for i, s in enumerate(steps)}
    rows, seen, best = [], set(), 0
    for p in range(max(len(steps), 1)):
        n, got = plan_cells(cat, plan, p, idx)
        best = max(best, n)
        for r in got:
            key = (r['what'], r.get('goal') or r.get('node') or '')
            if key in seen:
                continue
            seen.add(key)
            rec = dict(r)
            if 'at' not in rec or (r['what'] == 'node'):
                rec['at'] = steps[p]['id'] if p > 0 and p < len(steps) else None
            rows.append(rec)
    order = {'belt': 0, 'unique': 1, 'node': 2, 'reward': 3, 'goal': 4}
    rows.sort(key=lambda r: (order.get(r['what'], 9), idx.get(r.get('at'), -1)))
    return {'max': best, 'rows': rows}


def when_text(cat, base, lang='ru'):
    """Когда срабатывает оберег базы — строка его неявного свойства словами клиента («Используется, когда вы получаете
    заморозку»); не оберег или строки нет — None."""
    b = flasks.find_base(cat, base)
    if not b or b.get('class') != CLASS[CHARMS]:
        return None
    imp = next(iter(b.get('implicits') or ()), None)
    key = ((((cat or {}).get('implicits') or {}).get(imp) or {}).get('lines') or [None])[0] if imp else None
    if not key:
        return None
    for code in (lang, 'en'):
        shapes = ((((cat or {}).get('lang') or {}).get(code) or {}).get('stats') or {}).get(key)
        if shapes:
            return shapes[0]
    return None


# --- лист 6: база флакона отстаёт (дополнение 1, «да» автора 2026-12-18; дополнение 2 — по базе, ответ автора «По базе») ---

_LAG = {}       # счёт отставания: на одно и то же надетое, список места, уровень зон и героя — один раз


def is_unique_base(base_id):
    """База только уникального предмета (id игры «…Unique<N>»: «Бледный флакон» — FourFlaskManaUnique1, база «Cradle of
    Blood»): обычным предметом её не найти, пока источник не скажет иного."""
    return 'Unique' in str(base_id or '').rsplit('/', 1)[-1]


def white_item(cat, base, lang='ru'):
    """Белая копия базы — та запись предмета, какую разбор копии даёт на белый флакон этой базы (без свойств, качество 0):
    числа подсказки считает flasks.numbers из одной базы."""
    pack = ((cat or {}).get('lang') or {}).get(lang) or {}
    name = (pack.get('bases') or {}).get(base['name']) or base['name']
    word = next((w for w, c in (pack.get('classes') or {}).items() if c == base['class']), base['class'])
    return {'cls': word, 'cls_id': base['class'], 'base': name, 'base_en': base['name'], 'name': name,
            'tags': list(base.get('tags') or ()), 'rarity': 'normal', 'mods': [], 'plain': [], 'lang': lang,
            'identified': True, 'ilvl': base.get('level') or 1}


def base_number(cat, item, sid):
    """Число стата sid у вещи, какой она была бы белой, — тем же счётом, что у окна сравнения для «как база»
    (herostats.base_only по паспорту без вставок). None — паспорта нет."""
    import herostats
    import itemstats
    p = itemstats.passport(cat, item)
    if p is None:
        return None
    return (herostats.base_only(cat, item, itemstats.bare(p)).get('stats') or {}).get(sid, 0)


def base_line(cat, at, slot, worn_item, item, lang='ru'):
    """«как база: восстановление здоровья 450 → 710» — первый стат списка места у надетой вещи и у этой, какими обе были бы
    белыми (base_number). Одна строка у плитки флакона (лист 6, строка «лучше») и у ответа окна «ОСТАВИТЬ» на найденный
    флакон, база которого лучше (server._answer_rows). None — у места нет списка или числа нет."""
    import herostats
    import i18n as _i18n
    seq = herostats.slot_seq(at, slot) if herostats.slot_list(at, slot) else []
    if not seq:
        return None
    first = seq[0][0].get('id')
    now, new = base_number(cat, worn_item, first), base_number(cat, item, first)
    if now is None or new is None:
        return None
    name = _i18n.low(str((herostats._names(cat, lang).get(first) or (first, first))[0]), lang)
    return tr('как база: %s %s → %s') % (name, herostats._num(now), herostats._num(new))


BAUBLE = "Glassblower's Bauble"


def polish(cat, item, lang='ru'):
    """Качество флакону жизни или маны item: {was, top — было и предел, %, said — «восстановление здоровья 1250 → 1500»}. Поднимает его «Стекольная
    масса» («Improves the quality of a flask», таблица игры CurrencyItems): оберегу — нет. None — полное, осквернён, не опознан или не флакон."""
    import herostats
    if place_of(item) not in FLASKS or item.get('corrupted') or not item.get('identified', True):
        return None
    now, top = flasks.numbers(cat, item), flasks.rule(cat, 'quality').get('max') or 20
    if not now or now['quality'] >= top or not now.get('recover'):
        return None
    stats, keys, when = flasks.item_stats(cat, item)
    then, sid = flasks.of_base(cat, item.get('base_en'), stats, top, keys=keys, when=when), 'flask_' + now['kind']
    name = i18n.low(str((herostats._names(cat, lang).get(sid) or (sid, sid))[0]), lang)
    return {'was': now['quality'], 'top': top, 'said': i18n.beside(name, '%s → %s' % (herostats._num(now['recover']), herostats._num(then['recover'])))}


def with_usual(cat, lists):
    """Списки мест (herostats.stage_lists), где у флакона, о котором план молчит, — обычный (USUAL): итог героя флаконов не видит, и без списка окно
    о них ничего бы не сказало."""
    table, out = (((cat or {}).get('stats') or {}).get('stats')) or {}, dict(lists)
    for place, usual in USUAL.items():
        if place in out and not any(x['id'] in READY_IDS for g in usual for x in out[place].get(g) or ()):
            rows = {g: [{'id': sid} for sid in ids if sid in table] for g, ids in usual.items()}
            out[place] = dict(rows, own=True) if any(rows.values()) else out[place]
    return out


def charm_measure(cat, at):
    """Чем меряют два оберега: (билд на шаге, обычный ли список). Список «Обереги» плана — он и есть; без него — их же числа (CHARM_USUAL), а не
    общий список статов: в нём сопротивления и здоровье, которых оберег герою не держит. Числа сравнивают обереги одной базы; что нужнее —
    иммунитет к поджогу или к заморозке, — они не скажут (charmuse, server._charm_rows)."""
    table, lists = (((cat or {}).get('stats') or {}).get('stats')) or {}, at.get('lists') if isinstance(at.get('lists'), dict) else {}
    if any(x['id'] in READY_IDS for g in ('order', 'sum', 'tie') for x in (lists.get(CHARMS) or {}).get(g) or ()):
        return at, False
    own = {'own': True, 'order': [], 'sum': [{'id': sid} for sid in CHARM_USUAL if sid in table], 'tie': []}
    return dict(at, lists=dict(lists, **{CHARMS: own})), True


def judged(at, slot, *items):
    """Чем меряют флаконы items (надетый, найденный) в месте slot: (билд на шаге, место, чей список действует). Список места — о своём
    роде флаконов, а с «Вратами на талии (Waistgate)» («Флаконы здоровья и маны можно разместить в любой ячейке») в месте маны
    бывает и флакон жизни: его с таким же меряет список места «Флакон жизни», если он в плане есть. Флаконы разного рода —
    список самого места: чего в нём ждать, сказал план."""
    homes, lists = {place_of(x) for x in items if x}, at.get('lists') or {}
    home = homes.pop() if len(homes) == 1 else slot
    if home == slot or slot not in FLASKS or home not in FLASKS or not (lists.get(home) or {}).get('own'):
        return at, slot
    return dict(at, lists=dict(lists, **{slot: lists[home]})), home


def better_bases(cat, at, slot, key, worn, extra, ilvl, lang='ru', hero=None, limits=None, hero_level=None, goals=()):
    """Отстаёт ли база флакона (лист 6) — по базе (дополнение 2, ответ автора «По базе»): {n — сколько баз класса надетого,
    что падают сейчас (уровень базы не выше лучшей зоны героя + core.DROP_ABOVE, как «можно найти» у лесенок) и уже
    надеваются (уровень базы не выше уровня героя), если окно сравнения на белую копию базы отвечает «НАДЕТЬ» (verdict
    better) или пишет «как база — лучше» (basis better): один вызов herostats.compare на базу — та же мера, что у окна,
    порог заметной разницы остаётся, а сильный префикс надетого базу больше не гасит; best — {title, sub} лучшая из них по
    первому стату списка («как база: восстановление здоровья 450 → 840» — база надетого, белой, против этой базы, белой:
    base_number, те же числа, что окно считает для «как база»); later — {title, since} ближайшая база, лучшая той же
    мерой, что ещё не падает («с зоны 58», на картах «с T…») или ещё не надевается («с 60 уровня»)}. База, которую уже
    называет цель плана этого места, строкой не называется (её называет значок цели), но в счёт идёт. Только «Флакон
    жизни» и «Флакон маны», только со своим списком места и с надетым флаконом не уникальным (уникальный берут не за
    базу); иначе None. База только уникального («Бледный флакон») — не в счёт (is_unique_base)."""
    import core
    import herostats
    import slotwear
    if slot not in FLASKS or not cat or not cat.get('bases'):
        return None
    lst = herostats.slot_list(at, slot)
    seq = herostats.slot_seq(at, slot) if lst else []
    entry = (worn or {}).get(key)
    if not lst or not lst.get('own') or not seq or not entry or not entry.get('item') \
            or entry['item'].get('rarity') == 'unique':
        return None
    ready = set(READY_IDS)
    plain = all(x.get('id') in ready for x, _g in seq)
    # Ключ запоминания — надетое, список места, зона и уровень героя, язык, каталог: числа флакона сейчас от героя не
    # зависят (готовые статы места — числа самого предмета). Когда начнут — узлы дерева («увеличение объёма восстановления
    # флаконов», кусок 4), — ключ должен включить и их, иначе плитка покажет счёт прежнего дерева.
    sig = (slot, repr(herostats.signature(entry['item'])), tuple((g, x.get('id')) for x, g in seq), ilvl, hero_level, lang,
           id(cat.get('bases')), cat.get('version'))
    if plain and sig in _LAG:
        res = _LAG[sig]
    else:
        res = _better_bases(cat, at, slot, key, worn, extra, ilvl, lang, hero, limits, hero_level, seq, core, herostats)
        if plain:
            if len(_LAG) > 64:
                _LAG.clear()
            _LAG[sig] = res
    named = [g for g in goals or () if isinstance(g, dict) and g.get('slot') == slot and not g.get('part')
             and not g.get('stat') and not g.get('any') and not g.get('spec') and not g.get('unique')]

    def by_plan(row):
        it = white_item(cat, cat['bases'][row['id']], lang)
        return any(slotwear.fits(g, it) for g in named)
    out = {'n': res['n'], 'best': None, 'later': None}
    if res['best'] and not by_plan(res['best']):
        out['best'] = {k: res['best'][k] for k in ('title', 'sub')}
    if res['later'] and not by_plan(res['later']):
        out['later'] = {k: res['later'][k] for k in ('title', 'since')}
    return out


def _better_bases(cat, at, slot, key, worn, extra, ilvl, lang, hero, limits, hero_level, seq, core, herostats):
    import gamedata
    mine = CLASS.get(place_of(worn[key]['item']) or slot)       # с «Вратами на талии» в месте маны бывает и флакон жизни
    first = seq[0][0].get('id')
    less = bool((((cat.get('stats') or {}).get('stats') or {}).get(first) or {}).get('less'))
    drop = (ilvl or 1) + core.DROP_ABOVE
    level = hero_level if isinstance(hero_level, int) else 10 ** 6
    counted, later = [], []
    for bid, base in cat['bases'].items():
        if base.get('class') != mine or not base.get('flask') or is_unique_base(bid):
            continue
        white = white_item(cat, base, lang)
        st = herostats.compare(cat, at, slot, key, white, worn, extra, ilvl, lang=lang, hero=hero, limits=limits)
        if not st or not (st.get('verdict') == 'better' or st.get('basis') == 'better'):
            continue
        lv = base.get('level') or 1
        row = {'id': bid, 'level': lv, 'title': gamedata.base_title(cat, base['name']), 'new': base_number(cat, white, first)}
        (counted if lv <= drop and lv <= level else later).append(row)
    # лучшая — по первому стату списка (у стата «меньше — лучше», времени действия, — наименьшая), при равных — новее
    best = max(counted, key=lambda r: (-(r['new'] or 0) if less else (r['new'] or 0), r['level'])) if counted else None
    if best is not None:
        # та же строка, что у ответа окна «ОСТАВИТЬ» на белую копию этой базы (base_line)
        best['sub'] = base_line(cat, at, slot, worn[key]['item'], white_item(cat, cat['bases'][best['id']], lang), lang)
    soon = min(later, key=lambda r: r['level']) if later else None
    if soon is not None:
        soon['since'] = (core.from_zone(max(1, soon['level'] - core.DROP_ABOVE)) if soon['level'] > drop
                         else tr('с %d уровня') % soon['level'])
    return {'n': len(counted), 'best': best, 'later': soon}
