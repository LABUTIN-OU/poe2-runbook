# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Хватит ли герою уровня и атрибутов, чтобы надеть вещь из буфера, и не перестанет ли после замены
работать что-то из надетого.

Откуда атрибуты героя. Билд строится на конкретного героя с конкретным деревом, и в дереве каждому узлу
«Характеристика» назначен атрибут. Какой атрибут игрок взял в таком узле на самом деле, игра в лог не
пишет, поэтому счёт идёт по плану:

  узел взят и есть в версии дерева текущего этапа — считается тем атрибутом, что ему назначил план
      (свой у узла или атрибут дерева по умолчанию);
  узел взят, а в версии его нет (расхождение с планом) — не считается вовсе;
  игрок сам назвал, что взял в узле (выбор на карте дерева во время игры, хранится в забеге), — считается
      так, как он назвал, в плане узел или нет.

К этому прибавляются атрибуты класса (класс называет билд; не назвал — класс узла старта дерева), узлы с названным атрибутом («+10 к силе»,
восхождение тоже), награды маршрута («+5 к силе» татуировки акта 4) и свойства запомненных надетых вещей; «N% повышение
атрибута» из дерева применяется к сумме. Самоцвет в гнезде дерева программа не видит — он не считается.

Сверка с игрой. Всё, что на герое надето, и камни умений отмеченного уровня работают — значит, атрибута
у героя не меньше, чем они требуют. Если по счёту выходит меньше, счёт неверен (в узлах взято не то, что
в плане): об этом сказано отдельно, а в ответах по этому атрибуту число заменяется на «не меньше того,
что требует надетое». Пока у героя есть свободные очки дерева, сверки нет: после возврата узлов (перекачка)
атрибута и правда меньше, а камень или вещь в игре просто не работают, пока очки не расставлены, — счёт верен.

Ответы:

  no    — надеть нельзя: уровень героя ниже, атрибута не хватает или игра сама написала в тексте вещи
          «Вы не можете использовать этот предмет»;
  drop  — после замены перестанет работать надетая вещь или камень умения: новая вещь даёт атрибута
          меньше, чем снятая;
  check — может не хватить: числа названы, решает окно героя в игре (так бывает, когда счёт не сошёлся
          с надетым или дело в собственном бонусе вещи);
  ok    — хватает (страница молчит).

Собственный бонус вещи в счёт её же требования здесь не идёт: правило игры на этот счёт не проверено,
берётся осторожный вариант — и об этом сказано словами, когда дело решает именно он.

Требования снаряжения меняют и сам герой, и надетое: узлы дерева («Снаряжение и камни умений имеют N% снижение требований…» — у всех
предметов, у боевого оружия — ещё и свои) и правила needs таблицы рук («Кровь гиганта (Giant's Blood)» — узел или «Древохваты
(Treefingers)» — утраивает их у боевого оружия). Подсказка предмета этого не пишет — считает asked, а ответ о замене (describe) — с
теми правилами, какие будут после неё.
"""
import attrneed
import basepick
import buildplan
import core
import hands
import gamedata
import heromodel
import i18n
import itemstats
from heromodel import attr_total
from i18n import tr

ATTRS = ('str', 'dex', 'int')
WORST = ('no', 'drop', 'check', 'ok')      # от худшего ответа к лучшему


def taken(events):
    """Узлы дерева героя, взятые сейчас, по событиям лога: (основное дерево, восхождение). Узлы атласа
    не в счёт; повторный клик по взятому узлу — назначение набору оружия, узел уже есть."""
    main, asc = {}, {}
    for e in events or []:
        if e.get('type') != 'passive':
            continue
        pid = e.get('id') or ''
        if pid.startswith(core.ATLAS_NODE):
            continue
        box = asc if pid.startswith(core.ASCENDANCY_NODE) else main
        if e.get('op') == 'take':
            box.setdefault(pid, True)
        else:
            box.pop(pid, None)
    return list(main), list(asc)


def tree_state(lines, geo, events, version=None, default=None, picks=None, cls=None, extra=(), cat=None, armour=True, effects=None):
    """Что дерево героя даёт сейчас. version — версия дерева текущего этапа ({nodes: [{id, attr?}]}),
    default — атрибут дерева по умолчанию, picks — {узел: атрибут}, что игрок назвал сам, cls — класс героя
    именем из данных дерева (нет — берётся класс узла старта, от которого растут взятые узлы), armour — надет ли
    нательный доспех, effects — на сколько процентов узлы меняют вставленные самоцветы (attrneed.tree_gives).
    Возвращает: base — атрибуты класса; flat — прибавки числом (узлы с названным атрибутом и узлы
    «Характеристика» по плану и по выбору игрока); inc — проценты повышения; less — на сколько процентов меньше все атрибуты
    («20% less Attributes»; нет такого узла — нет и поля); ease — процент снижения
    требований; arms — на сколько ещё они снижены у боевого оружия; nodes — сколько узлов «Характеристика» посчитано за каждым
    атрибутом; unset — взятые узлы «Характеристика», которые не посчитаны (в версии их нет, игрок их не назвал); notes — что не
    учтено (cat — каталог: строку его правил рук считает asked)."""
    main, asc = taken(events)
    planned = {n.get('id'): n for n in (version or {}).get('nodes') or []}
    named, unset, count = [], [], {a: 0 for a in ATTRS}
    for i in main + asc:
        generic = any(attrneed.RE_ANY.fullmatch(ln) for ln in (lines or {}).get(i) or [])
        attr = attrneed.attr_id((picks or {}).get(i)) or (
            attrneed.attr_id(planned[i].get('attr')) or attrneed.attr_id(default) if i in planned else None)
        named.append({'id': i, 'attr': attr} if attr else {'id': i})
        if generic and attr:
            count[attr] += 1
        elif generic:
            unset.append(i)
    # узлы с надетых предметов (зачарование амулета; extra — их id): дают то же, что взятые очком
    named += [{'id': i} for i in extra or () if i not in main and i not in asc]
    gives = attrneed.tree_gives(named, lines, cat=cat, geo=geo, armour=armour, effects=effects)
    base, src = attrneed.class_base({'hero': {'class': cls}}, geo, [{'id': i} for i in main])
    notes = []
    if src is None:
        notes.append(tr('класс героя не назван ни логом, ни билдом и по дереву не найден — его атрибуты не посчитаны'))
    for node, line in gives['odd']:
        notes.append(tr('узел дерева не учтён: %s') % line)
    out = {'base': base, 'flat': gives['flat'], 'inc': gives['inc'], 'ease': gives['ease'], 'arms': gives['arms'], 'nodes': count,
           'unset': unset, 'notes': notes}
    if gives.get('less'):
        out['less'] = gives['less']
    return out


def asked(cat, item, req, main, tree, on):
    """Чего предмет item требует у этого героя: {'level', 'str', …}. req — числа его подсказки (паспорт): это требования самого
    предмета — у девяти сохранённых героев с «Кровью гиганта» на оружии и у семи с узлами «на N% меньше требований» на всём
    надетом стоят они же. Узлы дерева уменьшают их у любого предмета (tree: ease), у боевого оружия — ещё и свои (arms); правила
    игры on ({id исключений}: hands.active) у боевого оружия их утраивают, у оружия в основной руке (main) снимают силу
    («Древохваты (Treefingers)»), у всего снаряжения — все («Вертекс (The Vertex)»). Подсказка, где число уже ближе к итогу, чем к
    числу базы, второй раз не меняется. Менять нечего — те же числа (req)."""
    cls = hands.cls_of(item)
    times, none = hands.needs(cat, on, cls, main) if cls else (1, ())
    cut = tree['ease'] + (tree['arms'] if hands.tagged(cat, cls) else 0)
    if times == 1 and not cut and not none:
        return req
    full = lambda n: attrneed.eased(n * times, cut)      # noqa: E731
    own, out = basepick.own_need(cat, item) or {}, {}
    for a, n in req.items():
        if a not in ATTRS:
            out[a] = n
        elif a not in none:
            x = own.get(a)
            out[a] = n if x and abs(n - full(x)) < abs(n - x) else full(n)
    return out


def bounds(tree, gear, proof, blind=(), free=0, pct=None):
    """Атрибуты героя по счёту и сверка с тем, что уже работает. tree — tree_state, gear — {место: {атрибут:
    число}} с запомненных надетых вещей, proof — {атрибут: (число, что этого требует)}: столько у героя
    наверняка есть; blind — названия слотов, где вещь надета, а программа её не видела; free — свободные очки
    дерева: пока они есть, proof ничего не доказывает (узлы вернули, а расставить ещё не успели — отмеченное
    просто не работает), и счёт остаётся как есть; pct — {атрибут: на сколько процентов его повышает надетое}.
    Возвращает {'attrs': {атрибут: {inc, flat, value, lo_flat, hi_flat, lo, hi, more?}}, 'conflict': {атрибут: (число,
    что его требует)}, 'notes'}: flat — сумма числом (класс, дерево, награды, вещи), inc — процент к ней целиком
    (heromodel.attr_inc), more — во сколько раз слабее в нём каждый процент («20% less Attributes» — 0,8), value — атрибут по
    счёту; lo и hi — с чем считать ответ: обычно это то же число, а когда счёт меньше доказанного — «не меньше доказанного»
    без верхней границы (hi None)."""
    notes = list(tree['notes'])
    if tree['unset']:
        notes.append(tr('узлов «Характеристика» вне плана без названного атрибута: %d — не посчитаны') % len(tree['unset']))
    if blind:
        notes.append(tr('надетое не запомнено и не посчитано: %s') % ', '.join(blind))
    out, conflict = {}, {}
    more = round(1 - (tree.get('less') or 0) / 100.0, 6)
    for a in ATTRS:
        inc = heromodel.attr_inc(tree['inc'][a] + ((pct or {}).get(a) or 0), more)
        flat = tree['base'][a] + tree['flat'][a] + sum((s or {}).get(a, 0) for s in gear.values())
        value = attr_total(flat, inc)
        need, by = (proof or {}).get(a) or (0, None)
        if value < need and not free:
            conflict[a] = (need, by)
            lo, hi = heromodel.attr_flat(need, inc), None
        else:
            lo = hi = flat
        out[a] = {'inc': inc, 'flat': flat, 'value': value, 'lo_flat': lo, 'hi_flat': hi, 'lo': attr_total(lo, inc),
                  'hi': None if hi is None else attr_total(hi, inc)}
        if more != 1:
            out[a]['more'] = more
    return {'attrs': out, 'conflict': conflict, 'notes': notes}


def gem_proofs(cat, plan, view, ease=0):
    """Камни умений, которые у героя в ходу, и чего они требуют: [(название, {атрибут: число})]. Умение —
    то, что отмечено взятым; уровень камня — отмеченная ступень (нет отметок — стартовый уровень)."""
    rules = (cat or {}).get('rules') or {}
    by_id = {g['id']: g for g in plan.get('goals') or []}
    out = []
    for r in (view or {}).get('holders') or []:
        have = (r.get('base') or {}).get('have')
        if r.get('slot') or not have:
            continue
        weights = attrneed.gem_weights(cat, have.get('title'))
        if not weights:
            continue
        first = (by_id.get(have.get('id')) or {}).get('gemFrom')
        level = first if core.is_int(first) else 0
        for p in r.get('parts') or []:
            h = p.get('have') or {}
            if h.get('part') == 'level' and str(h.get('title')).isdigit():
                level = max(level, int(h['title']))
        need = attrneed.gem_need(rules, weights, level) if level else None
        if need:
            out.append((tr('%s · камень %d ур.') % (have.get('title'), level),
                        {a: -(-n * (100 - min(ease, 100)) // 100) for a, n in need.items()}))
    return out


def gems_asked(cat, gems, on):
    """Чего камни умений (gem_proofs) требуют с правилами игры on ({id исключений}: hands.active): «У камней умений нет требований к
    характеристикам» у «Вертекса (The Vertex)» — ничего."""
    none = hands.needs(cat, on, hands.GEMS)[1]
    return [(name, {a: n for a, n in req.items() if a not in none}) for name, req in gems] if none else gems


def support_needs(cat, view):
    """Сколько атрибута нужно вставленным у героя камням поддержки: [(что, {атрибут: число})] — один камень на каждые 5
    очков атрибута, по всем умениям вместе (правило игры; «снижение требований» его не трогает). Это требование, а не
    доказательство: лишний камень игра отключает молча, умение работает, — отмеченный камень не значит, что атрибута
    хватает."""
    rules = (cat or {}).get('rules') or {}
    out = []
    for a, n in sorted(attrneed.view_sockets(cat, view).items()):
        need = attrneed.support_need(rules, n)
        if need:
            out.append((tr('камни поддержки этого атрибута: %d') % n, {a: need}))
    return out


def _span(lo, hi):
    return tr('от %d') % lo if hi is None else '%d' % lo if lo == hi else '%d–%d' % (lo, hi)


def judge(b, need, own, old, others, hero_level=None, unusable=False, names=None, told=False, pct=None, grown=()):
    """Ответ по вещи. b — атрибуты героя (bounds); need — требования вещи ({'level', 'str', …}); own —
    атрибуты, которые она сама даёт; old — атрибуты, которые даёт вещь, которую она сменит; others —
    [(название, {атрибут: требование})]: что остаётся надетым, и камни умений; hero_level — уровень героя;
    unusable — игра сама написала, что вещью пользоваться нельзя; names — как назвать атрибут; told —
    клиент такую строку пишет (её уже видели): раз у этой вещи её нет, надеть вещь можно, и о её
    собственных требованиях гадать незачем; pct — {атрибут: (на сколько процентов его повышает она, на сколько — уходящее)};
    grown — те из others, что с этой вещью потребуют больше прежнего (она даёт «Кровь
    гиганта»): о них спрашиваем и тогда, когда атрибута не убыло.
    Возвращает {'state': no | drop | check | ok, 'lines': [что сказать]}."""
    names = names or {}
    said = []               # (ответ, строка)
    level = need.get('level') or 0
    fits = told and not unusable        # игра промолчала, а молчать она не стала бы
    if hero_level and level > hero_level and not fits:
        said.append(('no', tr('с %d уровня героя (сейчас %d)') % (level, hero_level)))
    for a in ATTRS:
        x, word = b['attrs'][a], names.get(a) or a
        was, got = (old or {}).get(a, 0), (own or {}).get(a, 0)
        plus, minus = (pct or {}).get(a) or (0, 0)

        def rng(delta, more):
            """Атрибут после замены: delta — что прибавилось числом, more — процентов. (от, до); до None — сверху не знаем."""
            inc = x['inc'] + more * x.get('more', 1)
            return (attr_total(x['lo_flat'] + delta, inc),
                    None if x['hi_flat'] is None else attr_total(x['hi_flat'] + delta, inc))

        bare, full = rng(-was, -minus), rng(got - was, plus - minus)      # без бонуса самой вещи и с ним
        sure = full[0] == full[1]                   # счёт сошёлся с надетым: число, а не граница
        r = 0 if fits else need.get(a) or 0
        if r:
            if full[1] is not None and full[1] < r:
                said.append(('no', tr('%s: нужно %d, у героя %s%d') % (word, r, '' if sure else tr('не больше '), full[1])))
            elif bare[0] < r:
                if (got or plus) and full[0] >= r:
                    said.append(('check', tr('%s: нужно %d — хватит только с её собственным бонусом +%d') % (
                        word, r, full[0] - bare[0] if plus else got)))
                else:
                    said.append(('check', tr('%s: нужно %d, у героя %s') % (word, r, _span(*bare))))
        rest = others if was > got or minus > plus else grown
        if rest:
            # вещь даёт атрибута меньше, чем снятая, или с ней остальное требует больше: хватит ли остатка тому, что остаётся
            # работать, — спрашиваем у самого требовательного
            name, q = max(((n, q.get(a) or 0) for n, q in rest), key=lambda t: t[1], default=(None, 0))
            if q and full[0] < q:
                if full[1] is not None and full[1] < q:
                    said.append(('drop', tr('перестанет работать «%s»: %s %d, останется %s%d') % (
                        name, word, q, '' if sure else tr('не больше '), full[1])))
                else:
                    said.append(('check', tr('%s после замены %s: «%s» требует %d') % (word, _span(*full), name, q)))
    if unusable and not any(s == 'no' for s, _ in said):
        said.insert(0, ('no', tr('игра пишет: этим предметом пользоваться нельзя')))
    said.sort(key=lambda t: WORST.index(t[0]))
    return {'state': said[0][0] if said else 'ok', 'lines': [text for _, text in said]}


def hero_state(cat, plan, view, events, worn, places, lines, geo, version=None, default=None, picks=None, blind=(), lang='ru',
               cls=None, extra=(), boosts=None, effects=None):
    """Всё о герое, что нужно ответу по вещи. places — {слот: место} того, что герой носит на текущем шаге
    (herostats.hero_keys), worn — память надетого забега ({место: {item}}), view — состояние забега
    (уровень героя, умения с уровнями камней), events — события лога (узлы дерева), lines и geo — данные
    дерева, version и default — версия дерева текущего этапа и атрибут дерева по умолчанию, picks — что
    игрок назвал сам, blind — слоты с незапомненной надетой вещью, cls — класс героя, каким его показал лог
    (именем из данных дерева): герой забега — тот, кем играют, а не тот, кого назвал билд; класс из билда
    берётся, только пока лог героя не назвал (до второго уровня); boosts — узлы, что усиливают бонусы надетых предметов
    (hands.boosts); effects — на сколько процентов узлы меняют вставленные самоцветы (tree_state)."""
    got = []
    for place in sorted(set(places.values())):
        entry = (worn or {}).get(place) or {}
        p = itemstats.passport(cat, entry.get('item'))
        if p is not None:
            got.append((place, entry['item'], p))
    # что вещь даёт герою — с её долей бонусов (hands.shares: фокус при посохе — «Орудия власти» — отдаёт интеллект
    # половиной, колчан, кольца и амулет с усилением — больше) и на его уровне (level: «-1 ко всем характеристикам за уровень»);
    # требования вещи — какие у этого героя (asked)
    level = ((view or {}).get('hero') or {}).get('level')
    hero = {'boosts': boosts or {}, 'level': level}
    classes = [hands.held(cat, it.get('cls_id'), place) for place, it, _ in got]
    tree = tree_state(lines, geo, events, version, default, picks, cls or (plan.get('hero') or {}).get('class'), extra, cat,
                      armour=attrneed.BODY in classes, effects=effects)
    # правила игры о требованиях снаряжения: какие дают узлы героя и какие — каждая надетая вещь; main — место основной руки
    rules = None
    if hands.saying(cat, 'needs'):
        main, asc = taken(events)
        rules = {'nodes': hands.active(cat, [*main, *asc, *(extra or ())], tree_lines=lines),
                 'items': {place: hands.active(cat, items=[it]) for place, it, _ in got},
                 'main': places.get((plan.get('hands') or {}).get(hands.MAIN))}
    on = rules_on({'rules': rules})
    # (место, название, требования, что даёт, класс, паспорт, на сколько процентов повышает); места, чьи требования не те, что в подсказке
    mine, ruled = [], set()
    for (place, it, p), c, s in zip(got, classes, hands.shares(cat, classes, hero, [p for _, _, p in got])):
        gives = hands.take(cat, p, s, hero)
        req = asked(cat, it, p['req'], bool(rules) and place == rules['main'], tree, on)
        if req is not p['req']:
            ruled.add(place)
        mine.append((place, gamedata.base_word(cat, it) or it.get('base') or it.get('name') or place,
                     {a: n for a, n in req.items() if a in ATTRS and n},
                     {a: gives['stats'].get(a, 0) for a in ATTRS}, c, p, heromodel.attr_pct(cat, [(gives, c)])))
    for a, n in heromodel.reward_flat(cat, events, (view or {}).get('gainedHand'), ATTRS).items():
        tree['flat'][a] += n            # награда маршрута стоит рядом с узлами: повышение дерева действует и на неё
    gems = gem_proofs(cat, plan, view, tree['ease'])
    proof = {}
    for name, req in [(m[1], m[2]) for m in mine] + gems_asked(cat, gems, on):
        for a, n in req.items():
            if n > proof.get(a, (0, None))[0]:
                proof[a] = (n, name)
    free = ((view or {}).get('tree') or {}).get('free') or 0
    sups = support_needs(cat, view)
    return {'mine': mine, 'gems': gems, 'sups': sups, 'free': free, 'tree': tree, 'proof': proof, 'hero': hero, 'rules': rules,
            'ruled': ruled, 'items': {place: it for place, it, _ in got},
            'b': bounds(tree, {m[0]: m[3] for m in mine}, proof, blind, free, {a: sum(m[6][a] for m in mine) for a in ATTRS}),
            'names': {a['id']: a['name'] for a in buildplan.attributes(cat, lang)}, 'lang': lang,
            'level': level, 'picks': dict(picks or {})}


def worn_needs(state):
    """Чего требует надетое — для пределов атрибутов (limits: worn): [(название, {атрибут: число}, посчитано ли число целиком — с
    правилами игры и всеми снижениями дерева (asked), а не взято из подсказки)]."""
    state = state or {}
    return [(m[1], m[2], m[0] in (state.get('ruled') or ())) for m in state.get('mine') or ()]


def rules_on(state):
    """Правила игры о требованиях снаряжения, которые у героя действуют: {id исключения} — узлами и надетым."""
    rules = (state or {}).get('rules')
    return set().union(rules['nodes'], *rules['items'].values()) if rules else set()


def asker(cat, state):
    """Требования предмета у этого героя — для крафта (craftdesk.Desk: asks): (место, предмет, числа подсказки) -> числа с правилами
    игры и узлами дерева (asked). None — у героя нет ничего, что меняло бы требования снаряжения."""
    on, tree = rules_on(state), (state or {}).get('tree') or {}
    if not on and not tree.get('ease') and not tree.get('arms'):
        return None
    main = (state.get('rules') or {}).get('main')
    return lambda place, item, req: asked(cat, item, req, main is not None and place == main, tree, on)


def hero_view(state):
    """Атрибуты героя для страницы: attrs — по атрибуту {id, name, value — по счёту, need и by — сколько
    требует надетое или камень и что именно, low — счёт меньше этого (в узлах взято не то, что в плане),
    nodes — сколько узлов «Характеристика» посчитано за атрибутом}; unset — взятые узлы «Характеристика»
    без атрибута; picks — что игрок назвал сам; notes — что не учтено."""
    b, tree = state['b'], state['tree']
    sup = {a: n for _, req in state.get('sups') or () for a, n in req.items()}
    attrs = []
    for a in ATTRS:
        need, by = state['proof'].get(a) or (0, None)
        # вставленным камням поддержки нужно больше, чем у героя по счёту: лишний камень не работает (или счёт неверен);
        # пока очки дерева расставляют заново, счёт не в счёт
        attrs.append({'id': a, 'name': state['names'].get(a) or a, 'value': b['attrs'][a]['value'], 'need': need, 'by': by,
                      'low': a in b['conflict'], 'nodes': tree['nodes'][a], 'supNeed': sup.get(a, 0),
                      'supShort': bool(sup.get(a) and b['attrs'][a]['value'] < sup[a] and not state.get('free'))})
    return {'attrs': attrs, 'unset': list(tree['unset']), 'picks': state['picks'], 'notes': b['notes']}


def describe(cat, state, key, item, told=False, gone=(), hand=None):
    """Ответ по вещи из буфера для слота, чья память надетого — место key. state — hero_state; told —
    клиент пишет в тексте вещи, что ею пользоваться нельзя (такую строку уже видели). None — вещь не
    опознана или нет таблицы статов. В ответе, кроме state и lines, — hero ({атрибут: {lo, hi}}: с чем
    считался ответ) и notes (что не учтено). gone — места памяти, чьи вещи уходят вместе с заменённой (вторая
    рука, когда в основную встаёт двуручное): их атрибуты теряются, их требования больше не в счёт. hand — правило
    рук и закрытых мест (server: hand_fit): сюда предмет не встанет (no) — это и есть ответ, «НЕ НАДЕТЬ»."""
    if hand and hand.get('state') == 'no':
        return {'state': 'no', 'lines': [hand['line']], 'hero': None, 'notes': [], 'hand': True}
    new = itemstats.passport(cat, item)
    if new is None:
        return None
    mine, b = state['mine'], state['b']
    # имя атрибута внутри строки — со строчной по правилу языка страницы (i18n.low: по-немецки «Stärke» — как есть)
    lang = state.get('lang') or i18n.SOURCE
    words = {a: i18n.low(n, lang) for a, n in state['names'].items()}
    gone = set(gone or ())
    old = dict(next((m[3] for m in mine if m[0] == key), {}))
    leaves = [m for m in mine if m[0] == key or m[0] in gone]
    for m in mine:
        if m[0] in gone and m[0] != key:
            for a, n in m[3].items():
                old[a] = old.get(a, 0) + n
    # что новая вещь даст герою — с её долей бонусов в наборе «стало» (hands.shares: фокус при посохе — «Орудия власти»).
    # Остальному надетому она может эту долю сменить (пояс усиливает кольцо, посох у фокуса сменяет жезл): прибавка — тоже
    # от неё, убыль — тоже потеря замены
    rest = [m for m in mine if m[0] != key and m[0] not in gone]
    ps = [m[5] if len(m) > 5 else None for m in rest] + [new]
    got = hands.shares(cat, [m[4] if len(m) > 4 else None for m in rest] + [hands.held(cat, item.get('cls_id'), key)],
                       state.get('hero'), ps)
    mine_now = hands.take(cat, new, got[-1], state.get('hero'))
    own = {a: mine_now['stats'].get(a, 0) for a in ATTRS}
    ups = heromodel.attr_pct(cat, [(mine_now, None)])
    pct = {a: [ups[a], sum(m[6][a] for m in leaves if len(m) > 6)] for a in ATTRS}
    for m, p, s in zip(rest, ps, got):
        taken_now = hands.take(cat, p, s, state.get('hero')) if p else None
        then = taken_now['stats'] if p else m[3]
        ups = heromodel.attr_pct(cat, [(taken_now, None)]) if p and len(m) > 6 else {}
        for a in ATTRS:
            d = then.get(a, 0) - m[3].get(a, 0)
            if d > 0:
                own[a] += d
            elif d < 0:
                old[a] = old.get(a, 0) - d
            d = ups[a] - m[6][a] if ups else 0
            pct[a][0 if d > 0 else 1] += abs(d)
    # чего у героя потребует она сама и остальное: правила игры — какими они станут с этой вещью (их даёт и она сама —
    # «Древохваты», — и та, что ушла); те же, что сейчас, — и требования остального прежние
    stay, grown, rules, on = [(m[1], m[2]) for m in rest], [], state.get('rules'), set()
    if rules:
        on = on.union(rules['nodes'], hands.active(cat, items=[item]), *(rules['items'].get(m[0]) or () for m in rest))
    need = asked(cat, item, new['req'], bool(rules) and key == rules['main'], state['tree'], on)
    gems = gems_asked(cat, state['gems'], on)
    if on != rules_on(state):
        grown += [now for now, was in zip(gems, gems_asked(cat, state['gems'], rules_on(state)))
                  if any(n > was[1].get(a, 0) for a, n in now[1].items())]
        for k, m in enumerate(rest):
            then = asked(cat, state['items'].get(m[0]), m[5]['req'], m[0] == rules['main'], state['tree'], on)
            stay[k] = (m[1], {a: n for a, n in then.items() if a in ATTRS and n})
            if any(n > m[2].get(a, 0) for a, n in stay[k][1].items()):
                grown.append(stay[k])
    out = judge(b, need, own, old, stay + gems + list(state.get('sups') or ()),
                state['level'], bool(item.get('unusable')), words, told, pct, grown)
    out['hero'] = {a: {'lo': x['lo'], 'hi': x['hi']} for a, x in b['attrs'].items()}
    out['notes'] = b['notes'] + [tr('%s по счёту %d, а «%s» требует %d — в узлах взято не то, что в плане') % (
        words.get(a) or i18n.low(a, lang), b['attrs'][a]['value'], by, need) for a, (need, by) in b['conflict'].items()]
    return out
