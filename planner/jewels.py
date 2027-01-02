# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Самоцветы — слот билда (работа «Самоцветы», кусок 2).

Слот самоцветов автор не заводит: он есть, когда в версии дерева этапа есть гнёзда (узлы вида socket; гнездо, которое
даёт предмет, — «Дар Зарока» в items версии). Что на самоцветах искать — список этапа для этого слота, как у любого
слота: общий список этапа или свой («Этапы» → «по слотам»: slotStats[ID]). В plan['slots'] его нет: слоты плана — то,
что носят на герое по одному предмету; у самоцветов мест столько, сколько у героя взято гнёзд.

  Место    — гнездо дерева; постоянный ключ — id узла (одно гнездо живёт через несколько версий дерева), в памяти
             надетого — 'jewels/<id узла>' (place).
  Номер    — для человека, ОДИН на весь план: гнёзда плана по первому появлению, если идти по этапам подряд и внутри
             версии — по её порядку; гнёзда, взятые героем мимо плана, — следом, по порядку взятия (numbers).
  Факт     — копия предмета и «Вставить»: журнал игры о вставке молчит. В счёт идёт только самоцвет во ВЗЯТОМ гнезде,
             вставленный после того, как гнездо последний раз сняли (live): снятое гнездо — запись забыта, в журнале
             страницы об этом строка (gone).
  Радиус   — что строки утерянного самоцвета дают узлам вокруг гнезда — jewelradius.py.
  Вид      — Рубин, Изумруд, Сапфир (метки strjewel / dexjewel / intjewel: gamedata.JEWEL_KINDS) — не поле автора:
             программа сама называет, на каком виде стат бывает (carry). Алмаз несёт строки всех трёх видов — в словах
             вида его нет, иначе он стоял бы в каждой строке.

Здесь — только чистые функции над планом, событиями лога и памятью надетого; сравнение — herostats.compare, ответ окна
и страницы — server.py."""
import re

import buildstage
import gamedata
import hands
import i18n
import itemstats
import slotstats
import slotwear
from i18n import tr

ID = 'jewels'               # слот самоцветов: его свой список на этапе — slotStats[ID]
CLASS = 'Jewel'             # класс предметов игры
PLACE = ID + '/'            # место памяти вставленного самоцвета: 'jewels/<id узла-гнезда>'
ZAROKH = 'DeliriumAnoint_ZarokhsGift_'      # зачарование амулета «Дар Зарока»: даёт гнездо (items версии)
RE_SOCKET = re.compile(r'^(voices_)?jewel_slot')     # гнёзда дерева игры: обычные и «зловещие»
RE_APART = re.compile(r'^voices_jewel_slot')          # «зловещие»: с деревом не связаны (jewelradius.linked)
SIMPLE = ('strjewel', 'dexjewel', 'intjewel')        # простые виды — слова у стата: Рубин, Изумруд, Сапфир


def place(node):
    """Место памяти вставленного самоцвета в гнезде node."""
    return PLACE + node


def node_of(key):
    """Узел-гнездо места памяти; не место самоцвета — None."""
    return key[len(PLACE):] if isinstance(key, str) and key.startswith(PLACE) and len(key) > len(PLACE) else None


def is_socket(nid):
    """Узел дерева — гнездо для самоцвета (по id игры: jewel_slot…, voices_jewel_slot…)."""
    return isinstance(nid, str) and bool(RE_SOCKET.match(nid))


def fits(item, nid):
    """Можно ли вставить самоцвет item в гнездо nid. «Зловещее гнездо для самоцвета (Sinister Jewel Socket)» — и то, что даёт «Дар
    Зарока», — уникальных не принимает: подсказка игры «Sinister Jewel Sockets» — «Unique Jewels cannot be socketed in Sinister
    Jewel Sockets»."""
    return (item or {}).get('rarity') != 'unique' or not (nid == ZAROKH or RE_APART.match(nid))


def limit(cat, item):
    """Предел уникального самоцвета («Максимум: 1»): (чей он — английское имя или база, сколько таких игра пускает на героя) или None.
    Числа — каталог, jewels.limits: у имени свой предел, у «исторических» (база Timeless Jewel) — один на всех."""
    most = ((cat or {}).get('jewels') or {}).get('limits')
    if not most or (item or {}).get('rarity') != 'unique':
        return None
    en = gamedata.find_unique(cat, item.get('lang'), item.get('name'), item.get('base_en'))
    return next(((x, most[x]) for x in (en and en[0], item.get('base_en')) if x in most), None)


def welcome(cat, item, worn, places):
    """Гнёзда из places (spots), куда игра пустит самоцвет item рядом со вставленными worn ({место: запись}): предел уже выбран
    такими же — только на место одного из них."""
    most = limit(cat, item)
    same = [key for key, e in worn.items() if most and limit(cat, e.get('item')) == most]
    return places if not most or len(same) < most[1] else [sp for sp in places if sp['key'] in same]


def is_goal(g):
    """Цель плана — самоцвет: какой носить в гнезде place (узел дерева). Называют его по имени, как предмет слота; свойств у цели нет."""
    return isinstance(g, dict) and g.get('slot') == ID and isinstance(g.get('title'), str) and is_socket(g.get('place')) and not g.get('part') and not g.get('stat')


def oiled(goal, item):
    """Намазан ли самоцвет item эмоцией, которую назвал план (goal.oil — id её свойств); план её не назвал — да."""
    return not goal.get('oil') or any(m.get('how') == 'crafted' and m.get('mod') in goal['oil'] for m in (item or {}).get('mods') or ())


def closes(goal, worn, oil=True):
    """Место вставленного самоцвета, что закрыл цель goal (worn — live): её гнездо, а с пределом «Максимум: 1» (lone: gamedata.with_facts) — любое:
    второго такого у героя не будет. Эмоцию назвал план — она должна на нём быть (oil=False — эмоция не в счёт). None — такого самоцвета у героя нет."""
    mine = place(goal['place'])
    return next((key for key in [mine] + [k for k in worn if goal.get('lone') and k != mine]
                 if key in worn and slotwear.fits(goal, worn[key]['item']) and (not oil or oiled(goal, worn[key]['item']))), None)


def goal_words(goal, worn):
    """Что сказать под названием цели-самоцвета: где его берут, пока его в гнезде нет, и какой эмоцией намазать, когда её назвал план."""
    out = [got_words(goal['got'])] if goal.get('got') and closes(goal, worn, oil=False) is None else []
    return out + ([tr('эмоция: %s') % goal['oilName']] if goal.get('oilName') else [])


def ladder(goals, node, worn):
    """Что план ждёт в гнезде node — строкой слота (itemcopy.base_row): {chain — цели гнезда goals по порядку, have — та из них, что закрыта самым
    поздним: closes}. Самоцвет с пределом, что план ждал в другом гнезде, держит то, где стоит. None — гнезда план не называет."""
    mine = [g for g in goals if g['place'] == node or closes(g, worn) == place(node)]
    return {'chain': [g['id'] for g in mine], 'have': next((g for g in reversed(mine) if closes(g, worn) == place(node)), None)} if mine else None


def got_words(got, full=False):
    """Где берут самоцвет (got — gamedata.jewel_source) — словами: «с босса: Севира, суверен Сайласа», «где: Симулякр», «перековать: Рубин, Изумруд, Сапфир».
    full — босс и место парой «Русское (English)», как названия плана."""
    if got.get('forge'):
        return tr('перековать: {0}').format(i18n.join(', ', got['forge']))
    name = gamedata.pair(str.__str__(got['from']), got['from'].en) if full else got['from']
    return (tr('с босса: %s') if got.get('boss') else tr('где: %s')) % name


def due(plan, pos=None):
    """Цели-самоцветы плана, что в ходу на шаге pos (None — план пройден), по сроку: их время — от «используется» до «снять», как у предметов слота."""
    idx = {s.get('id'): i for i, s in enumerate(plan.get('steps') or [])}
    now = len(idx) if pos is None else pos
    return sorted((g for g in plan.get('goals') or () if is_goal(g) and idx.get(g.get('use'), 0) <= now <= idx.get(g.get('until'), now)),
                  key=lambda g: idx.get(g.get('need'), len(idx)))


def is_jewel(item):
    """Предмет — самоцвет (класс игры Jewel; без каталога — слово клиента не сверяется)."""
    return isinstance(item, dict) and item.get('cls_id') == CLASS


def loose(cat, tree_lines=None, asc=None):
    """Откуда у героя узлы дерева без пути от старта: [{by, radius | rings, unique | node и asc}] — правила каталога с числами
    игры (jewels.rules.loose; что они значат — catalog/build.py, loose_rules). Самоцвет (unique) бывает у любого героя, узел
    Восхождения (node) — только у героя этого Восхождения (asc — его английское название). Узел узнаётся по своей строке:
    tree_lines — строки узлов (treestats.json), asc — лес восхождений (treeplan.load_geo). Правил нет — []."""
    rules = (((cat or {}).get('jewels') or {}).get('rules') or {}).get('loose')
    out = []
    for r in (rules.get('from') if isinstance(rules, dict) else None) or ():
        if r.get('unique'):
            out.append(r)
        for nid in hands.nodes_saying(r.get('lines') or (), tree_lines):
            tree = ((asc or {}).get('treeOf') or {}).get(nid)
            if tree is not None:
                out.append({'by': r['by'], 'radius': r['radius'], 'node': nid, 'asc': asc['trees'][tree]['name']})
    return out


def loose_view(cat, rules, asc, lang):
    """Источники узлов без пути (loose) для карты дерева: [{by, radius | rings, name, node?, asc?}]. name — «Русское (English)»
    самоцвета или узла; rings — [номер размера, внутренний, внешний радиус, строка игры об этом кольце на языке страницы]."""
    said = (((cat or {}).get('lang') or {}).get(lang) or {}).get('rings') or ()
    out = []
    for r in rules:
        rec = {k: r[k] for k in ('by', 'radius', 'node', 'asc') if k in r}
        rec['name'] = gamedata.unique_title(cat, r['unique']) if r.get('unique') else hands.node_words(cat, asc, {'': [r['node']]})['']
        if 'rings' in r:
            rec['rings'] = [[n, lo, hi, said[n - 1] if 0 < n <= len(said) else ''] for n, lo, hi in r['rings']]
        out.append(rec)
    return out


def affix_room(cat, rarity):
    """Сколько свойств вмещает самоцвет этой редкости — префиксы и суффиксы вместе: правило класса каталога
    (jewels.rules.slots, с источником; жёлтый 2 + 2, синий 1 + 1). Правила нет — None (полоски нет)."""
    sl = ((((cat or {}).get('jewels') or {}).get('rules') or {}).get('slots') or {}).get(rarity)
    if not isinstance(sl, dict):
        return None
    return (sl.get('prefix') or 0) + (sl.get('suffix') or 0) or None


def version_sockets(version):
    """Гнёзда версии дерева по её порядку: узлы вида socket (или с id гнезда игры), следом — гнездо с предмета (items:
    «Дар Зарока»)."""
    out = []
    for n in (version or {}).get('nodes') or ():
        nid = n.get('id') if isinstance(n, dict) else n
        if isinstance(nid, str) and ((isinstance(n, dict) and n.get('kind') == 'socket') or is_socket(nid)) and nid not in out:
            out.append(nid)
    for it in (version or {}).get('items') or ():
        if isinstance(it, dict) and it.get('id') == ZAROKH and ZAROKH not in out:
            out.append(ZAROKH)
    return out


def stage_versions(plan):
    """[(этап, его версия дерева или None)] по порядку этапов (версия — та, которую этап называет: buildstage.effective)."""
    phases = {ph.get('id'): ph for ph in ((plan.get('tree') or {}).get('phases') or []) if isinstance(ph, dict)}
    stages = [st for st in plan.get('stages') or [] if isinstance(st, dict)]
    return [(stages[n], phases.get(buildstage.effective(stages, n).get('tree'))) for n in range(len(stages))]


def stage_sockets(plan):
    """{id этапа: гнёзда версии его дерева} — по порядку этапов."""
    return {st['id']: version_sockets(v) for st, v in stage_versions(plan) if st.get('id')}


def plan_sockets(plan):
    """Гнёзда плана по номерам: первое появление, если идти по этапам подряд, внутри версии — по её порядку."""
    out = []
    for _st, v in stage_versions(plan):
        for nid in version_sockets(v):
            if nid not in out:
                out.append(nid)
    return out


def has(plan):
    """Есть ли у плана слот самоцветов: хотя бы у одного этапа в версии дерева есть гнездо."""
    return bool(plan_sockets(plan))


def numbers(plan, taken=()):
    """Номер гнезда для человека — один на весь план: {узел: N с 1}. Гнёзда плана (plan_sockets), следом гнёзда, взятые
    героем мимо плана, — по порядку взятия (taken — id взятых узлов дерева в порядке взятия)."""
    out = {}
    for nid in plan_sockets(plan) + [x for x in taken or () if is_socket(x)]:
        out.setdefault(nid, len(out) + 1)
    return out


def stage_at(plan, pos):
    """Номер этапа, чей список судит самоцветы на шаге pos: текущий, если в версии его дерева есть гнёзда; иначе ближайший
    следующий с гнёздами (гнёзд у героя ещё нет — самоцвет судят по списку этапа, где они появятся); нет и такого —
    текущий. None — этапов нет."""
    stages = plan.get('stages') or []
    if not stages:
        return None
    n = buildstage.number(plan, pos) or 0
    vs = stage_versions(plan)
    for m in range(n, len(vs)):
        if version_sockets(vs[m][1]):
            return m
    return n


def first(plan, item=None):
    """Этап, с которого у плана первое гнездо (item — гнездо, куда этот самоцвет встанет: fits): (шаг начала — id или None, этап)
    или (None, None) — гнёзд нет."""
    for st, v in stage_versions(plan):
        if any(fits(item, nid) for nid in version_sockets(v)):
            return st.get('from'), st
    return None, None


def spots(plan, taken=(), item=None):
    """Места слота у героя — взятые гнёзда дерева (taken — id взятых узлов по порядку взятия): [{node, n, key}] по номеру. item —
    самоцвет, которому ищут место: только гнёзда, куда он встанет (fits). Гнездо «Дара Зарока» сюда не идёт: взято ли оно, лог не
    говорит (не проверено в игре)."""
    nums = numbers(plan, taken)
    got = []
    for nid in taken or ():
        if is_socket(nid) and nid not in got and fits(item, nid):
            got.append(nid)
    return sorted(({'node': x, 'n': nums[x], 'key': place(x)} for x in got), key=lambda s: s['n'])


def drops(events):
    """Когда каждое гнездо снимали: {узел: [время, …]} по событиям лога (возврат узла дерева)."""
    out = {}
    for e in events or ():
        if e.get('type') == 'passive' and e.get('op') != 'take' and is_socket(e.get('id')):
            out.setdefault(e['id'], []).append(e.get('ts') or 0)
    return out


def live(worn, events, places):
    """Вставленные самоцветы, что идут в счёт героя: {место: запись памяти} — во ВЗЯТОМ гнезде (places — spots) и
    вставленные позже, чем гнездо последний раз сняли (снятое гнездо — запись о самоцвете забыта)."""
    gone = drops(events)
    out = {}
    for sp in places or ():
        entry = (worn or {}).get(sp['key'])
        if isinstance(entry, dict) and entry.get('item') and all((entry.get('at') or 0) >= t for t in gone.get(sp['node'], ())):
            out[sp['key']] = entry
    return out


def gone(worn, events, nums, cat=None):
    """Самоцветы, чьё гнездо сняли после вставки: [{ts — когда сняли, n — номер гнезда, name — имя на языке страницы
    (gamedata.item_words: cat — каталог)}] — строки журнала страницы; в счёт они больше не идут (live)."""
    when = drops(events)
    out = []
    for key, entry in (worn or {}).items():
        nid = node_of(key)
        if nid is None or not isinstance(entry, dict) or not entry.get('item'):
            continue
        after = [t for t in when.get(nid, ()) if t > (entry.get('at') or 0)]
        if after:
            out.append({'ts': min(after), 'n': nums.get(nid), 'node': nid, 'name': gamedata.item_title(cat, entry['item']) or ''})
    return sorted(out, key=lambda x: x['ts'])


def kind_words(cat, lang='ru'):
    """Слова простых видов на языке страницы: {метка: «Сапфир»} — название базы этого вида (данные игры)."""
    words = {}
    if not cat or not cat.get('bases'):
        return words
    names = (((cat.get('lang') or {}).get(lang) or {}).get('bases')) or {}
    for b in cat['bases'].values():
        if b.get('class') != CLASS:
            continue
        kinds = set(b.get('tags') or ()) & gamedata.JEWEL_KINDS
        if len(kinds) == 1 and next(iter(kinds)) in SIMPLE:
            k = next(iter(kinds))
            words.setdefault(k, names.get(b.get('name')) or b.get('name') or k)
    return words


def slot(cat, lang='ru'):
    """Слот самоцветов, как его видит сравнение (herostats: specs, carriers): описание базы — по одному на простой вид
    («Jewel intjewel»); gear — «Jewel» без вида: у самоцветов нет «базы по плану»."""
    kinds = [k for k in SIMPLE if cat and cat.get('bases') and gamedata.tag_sets(cat, '%s %s' % (CLASS, k))]
    return {'id': ID, 'name': class_word(cat, lang), 'gear': CLASS, 'specs': ['%s %s' % (CLASS, k) for k in kinds] or [CLASS],
            'jewel': True}


def class_word(cat, lang='ru'):
    """Как класс самоцветов называет клиент игры («Самоцветы»), иначе таблица классов игры, иначе как в данных (то же
    правило, что herostats.class_word)."""
    pack = ((cat or {}).get('lang') or {}).get(lang) or {}
    return (next((w for w, cid in (pack.get('classes') or {}).items() if cid == CLASS), None)
            or (pack.get('classNames') or {}).get(CLASS) or CLASS)


def carry(cat):
    """Что самоцветы несут: {стат: [вид…]} — по простым видам; стат — если строка свойства этого вида идёт в стат
    (carries: аффиксом, «увеличением» или другим слоем модели героя — у самоцветов почти все строки проценты: «19%
    увеличение максимума ЭЩ», «40% увеличение ЭЩ от фокуса в руках»)."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    if not table or not cat.get('bases') or not cat.get('mods'):
        return {}
    return memo(cat, 'carry', None, lambda: _carry(cat))


def carries(found):
    """Несёт ли самоцвет стат (запись _found слота или вида): обычным свойством — любой строкой, которой стат его считает
    (itemstats.stat_feeds): аффиксом (число), строкой слоя «увеличение» (inc: «19% увеличение максимума ЭЩ») или другим
    слоем модели героя (layer: more, предел — capUp, от предмета в руках — from: «40% увеличение ЭЩ от фокуса в руках»).
    Одно правило для вида у редактора (carry) и для источника стата у слота самоцветов (herostats.source_slots — порядок
    «решают по порядку», order_numbers)."""
    return bool(found and (found.get('affix') or found.get('inc') or found.get('layer')))


def _found(cat, specs):
    """slotstats.carriers по описаниям самоцветов specs — и строки других слоёв модели героя: стат считает строку не
    числом и не «увеличением», а слоем more, capUp, from, convert (itemstats.stat_feeds) — layer: семейства с такой строкой
    на базах описания, ступенями, как inc (as — слой, когда строка действует всегда: seek.ALWAYS). Запись стата, которого слот иначе
    не несёт, заводится."""
    table = slotstats.carriers(cat, specs)
    stats = ((cat.get('stats') or {}).get('stats') or {})
    feeds = itemstats.stat_feeds(cat)
    sets = {spec: gamedata.tag_sets(cat, spec) for _slot, _name, spec in specs}
    for sid, st in stats.items():
        extra = set(feeds.get(sid) or ()) - set(st.get('ids') or ()) - set(st.get('inc') or ()) - set(st.get('local') or ())
        if not extra:
            continue
        for slot_id, _name, spec in specs:
            got = []
            for fam in (cat.get('mods') or {}).values():
                if fam.get('rad') or not fam.get('lines') or not extra & set(fam.get('stats') or ()) or not sets[spec]:
                    continue
                tiers = max((gamedata.tiers(fam, ts) for ts in sets[spec]), key=len)
                if tiers:
                    j = next(k for k, gid in enumerate(fam['stats']) if gid in extra)
                    as_ = next((k for k in ('more', 'capUp') if fam['stats'][j] in (st.get(k) or ())), None)
                    got.append({'gen': fam['gen'], 'type': fam['type'], **({'as': as_} if as_ else {}),
                                'steps': [[m['level'] or 0] + list(m['vals'][j]) for m in tiers]})
            if not got:
                continue
            rec = table.setdefault(sid, {}).get(slot_id)
            if rec is None:
                rec = table[sid][slot_id] = {'affix': [], 'implicit': [], 'rune': [], 'base': [], 'prop': [], 'inc': [],
                                             'every': False, 'on': []}
            rec['layer'] = rec.get('layer', []) + got
    return table


def _carry(cat):
    specs = [(k, k, '%s %s' % (CLASS, k)) for k in SIMPLE if gamedata.tag_sets(cat, '%s %s' % (CLASS, k))]
    found = _found(cat, specs)
    out = {}
    for sid, by in found.items():
        for k, f in by.items():
            if carries(f):
                out.setdefault(sid, []).append(k)
    return {sid: [k for k in SIMPLE if k in ks] for sid, ks in out.items()}


def where(cat, specs):
    """Где какой стат бывает на слоте самоцветов (slotstats.carriers только по его описаниям — specs: [(слот, название,
    описание)]): счёт слота от других слотов не зависит, herostats.carriers приклеивает его к таблице слотов плана."""
    return memo(cat, 'where', tuple((a, c) for a, _, c in specs), lambda: _where(cat, specs))


def _where(cat, specs):
    """Записи слота самоцветов (_found); стат, который самоцвет несёт только строкой слоя («увеличением» или другим слоем
    модели героя), — на классе самоцветов (on: как у аффикса — herostats.may_carry), но не «наверняка» (every): в редкость
    стата у билда слой не идёт, как у вещей (slotstats.carriers)."""
    table = _found(cat, specs)
    for by in table.values():
        f = by.get(ID)
        if f and (f.get('inc') or f.get('layer')) and not slotstats.is_source(f):
            f['on'], f['every'] = [CLASS], False
    return table


_MEMO = {}      # счёт по данным игры (memo): общий для каталогов одного набора данных


def memo(cat, name, key, make):
    """Счёт name по данным игры каталога — один на набор данных, а не на объект каталога: каталог со своими статами плана
    (gamedata.with_stats) собирается заново на каждую проверку плана в редакторе, а данные игры в нём те же. Ключ —
    объекты данных игры (bases, mods, implicits, augments; запись держит их — id не переиспользуется), версия каталога,
    таблица статов в том, что считают slotstats.carriers и _found (ids, local, inc, слои more, capUp, from, fromMore, convert,
    gain, byItem, byHero, base, prop: свой стат автора её меняет), и key."""
    parts = tuple((cat or {}).get(k) for k in ('bases', 'mods', 'implicits', 'augments'))
    table = (((cat or {}).get('stats') or {}).get('stats') or {})
    by_cls = lambda d: tuple(sorted((c, tuple(v or ())) for c, v in (d or {}).items()))        # noqa: E731
    sig = (name, tuple(id(p) for p in parts), (cat or {}).get('version'),
           tuple((sid, tuple(st.get('ids') or ()), tuple(st.get('local') or ()), tuple(st.get('inc') or ()),
                  tuple(st.get('more') or ()), tuple(st.get('capUp') or ()), by_cls(st.get('from')), by_cls(st.get('fromMore')),
                  by_cls(st.get('convert')), by_cls(st.get('gain')), tuple(st.get('byItem') or ()), tuple(st.get('byHero') or ()),
                  st.get('base'), st.get('prop')) for sid, st in sorted(table.items()) if isinstance(st, dict)), key)
    hit = _MEMO.get(sig)
    if hit is None:
        if len(_MEMO) > 24:
            _MEMO.clear()
        hit = _MEMO[sig] = (parts, make())
    return hit[1]


def lines(cat, lang='ru'):
    """Строки свойств самоцветов простых видов, что идут в стат (любая строка, которой стат считает самоцвет —
    itemstats.stat_feeds), — словами клиента: {стат: [«#% увеличение брони»]} — подсказка в списке «Добавить стат» своего
    списка самоцветов (что именно на самоцвете бывает, а не весь состав стата)."""
    table = ((cat or {}).get('stats') or {}).get('stats') or {}
    words = (((cat or {}).get('lang') or {}).get(lang) or {}).get('stats') or {}
    if not table or not cat.get('mods'):
        return {}
    return memo(cat, 'lines', (lang, id(words)), lambda: _lines(cat, table, words, lang))


def _lines(cat, table, words, lang):
    out = {}
    feeds = itemstats.stat_feeds(cat)
    for fam in cat['mods'].values():
        on = {t for m in fam.get('mods') or () for t, w in m.get('on') or () if w and t in SIMPLE}
        if not on:
            continue
        for sid in table:
            mine = feeds.get(sid) or ()
            for line in fam.get('lines') or ():
                if any(i in mine for i in line.split()):
                    text = gamedata.spelling(cat, lang, line) or (words.get(line) or [line])[0]
                    if text not in out.setdefault(sid, []):
                        out[sid].append(text)
    return out


def at(cat, plan, pos, taken=None, lang='ru'):
    """Слот самоцветов на шаге pos — для билда на шаге (herostats.at_step): None — у плана гнёзд нет и герой их не брал.
    {id, name, gear, specs, jewel — слот (slot); spots — места у героя (взятые гнёзда, spots); numbers — номер гнезда
    {узел: N}; stage — id этапа, чей список судит самоцветы (stage_at); first — шаг, с которого у плана первое гнездо
    (None — с начала забега или гнёзд у плана нет)}."""
    order = list(taken or ())
    if not has(plan) and not any(is_socket(x) for x in order):
        return None
    m = stage_at(plan, pos)
    step, _st = first(plan)
    out = dict(slot(cat, lang), spots=spots(plan, order), numbers=numbers(plan, order),
               stage=(plan['stages'][m].get('id') if m is not None else None), first=step)
    return out


def without(at_plan, worn):
    """(билд на шаге, надетое) без самоцветов — для того, что слота самоцветов не знает: режим «Крафт» до куска 3 (у класса
    Jewel нет страницы наборов крафта). Билд — без слота самоцветов (hero_keys без мест гнёзд, списка слота нет), надетое —
    без записей самоцветов: числа героя там — как до слота. Сами билд и надетое не меняются."""
    at = at_plan
    lists = (at_plan or {}).get('lists')
    if (at_plan or {}).get('jewels') or (isinstance(lists, dict) and ID in lists):
        at = {k: v for k, v in at_plan.items() if k != 'jewels'}
        if isinstance(lists, dict) and ID in lists:
            at['lists'] = {k: v for k, v in lists.items() if k != ID}
    return at, {k: e for k, e in (worn or {}).items() if node_of(k) is None}


def with_slot(at_plan):
    """Билд на шаге со слотом самоцветов среди слотов — для сравнения самоцвета (herostats.compare, slot_item, carriers):
    так у слота есть описание баз и действующий список. Сам билд на шаге не меняется."""
    jw = (at_plan or {}).get('jewels')
    if not jw:
        return at_plan
    desc = {k: jw[k] for k in ('id', 'name', 'gear', 'specs', 'jewel') if k in jw}
    return dict(at_plan, slots=[s for s in at_plan.get('slots') or [] if s.get('id') != ID] + [desc])
