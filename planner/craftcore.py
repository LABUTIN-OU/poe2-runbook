# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Ядро режима «Крафт»: одна мера вместо цепочки условий (задание 8).

Предмет — шесть мест (три префикса, три суффикса); цена каждого для героя — одной мерой, сравнением программы
(herostats.compare), герой — в этом предмете (скопированный — будто надет вместо того, что в слоте).

Порядок важности строки — что она даёт герою, без обрыва (3.1а): 1 — нужда и рост (сравнение говорит «лучше» на стате
этапа); 2 — запас (стат с пределом уже у предела — ценнее та, после которой наименьший запас больше); 3 — стат, который
план позже отменит узлом дерева, пока герой узел не взял (хаос до «Иммунитета к хаосу» — низшим приоритетом); 0 — ничего.
Стат, чей отменяющий узел герой взял, снят. У плана со списками статов (задание 10) статы строки — действующий список её
слота (herostats.slot_list), и внутри класса 1 решает он: «решают по порядку» по местам, затем «складываются», затем
«если остальное равно»; пределы шага (limits.py) — во всех сравнениях.

Цена места: занятое — что герой теряет без его строки; против планки свойство места — по тиру, как пишет игра (у обоих
T1 и у разных семейств — по числу): тир на месте не поднять, строка слабее планки — потеря, как и мусор на стоящей
стороне. Свободное — что в него положат средства, которые герою падают. Стоящая сторона — где может лечь строка
порядка 1–3; мусор там, где ничего полезного лечь не может, ничего не отнимает.

Три сравнения: 1) планка — лучшее из надетого и чистой базы того же вида после её верных шагов; предмет после своих
верных шагов лучше планки — в работе, иначе его судят как базу (место-потеря — «не вкладывать», без потерь — шаг, что
поднимет его выше планки); 2) надетый: чистая база слота, что падает сейчас, после верных шагов лучше — «на замену»;
3) кандидаты в один слот или в пару (два кольца) — той же мерой от пустого слота (rank, best_pair).

Шаги — от дешёвого к редкому (класс цены — правила price в catalog/extra/craft.json): дешёвые броски, пока предмет
синий → сущность → кость → дорогие броски. Ступень средства — старшая из падающих, что на предмет что-то кладёт; при том
же результате — младшая (старшую берегут). Шаг называют, если у него есть цель и шанс больше нуля; внутри стадии —
лучший по порядку важности и «шанс × прибавка». Ответ — один выбор из исходов сравнений (answer: kind); слова — у
страницы."""
import contextlib
import copy
import itertools

import basepick
import buildstage
import craftdesk
import craftplan
import gamedata
import heromodel
import herostats
import itemcopy
import itemstats
import weapondmg

EPS = 1e-9
NODES = 400000                             # шагов перебора раздачи средств нуждам (Core.split)
SIDES = ('P', 'S')
ORDER = {1: 'need', 2: 'reserve', 3: 'late'}
STAGES = {'normal': ('cheap',), 'magic': ('cheap', 'once', 'dear'), 'rare': ('once', 'dear')}


_SIG = {}


def _neg(x):
    """Ключ «больше — раньше» для числа и набора чисел (Core.order_key): знак — у каждого числа. На уровне модуля:
    вложенная рекурсивная функция на каждый вызов была циклом для сборщика мусора (задание 34, шаг 2)."""
    return tuple(_neg(y) for y in x) if isinstance(x, tuple) else -x


def sig(item):
    """По чему узнать то же состояние предмета в расчёте: подпись предмета (herostats.signature) и числа его свойств —
    у чистой базы с собственным свойством серединой броска строка та же, а число другое; у утерянного самоцвета — и узлы
    вокруг его гнезда (around). Раз на предмет (по самому предмету; кэш чистится с каждым новым ядром — предметы внутри
    счёта не меняются)."""
    if not item:
        return None
    got = _SIG.get(id(item))
    if got is not None and got[0] is item:
        return got[1]
    out = repr((herostats.signature(item), item.get('rarity'),
                [(m.get('kind'), m.get('values'), m.get('how')) for m in item.get('mods') or ()],
                *([item['around']] if item.get('around') else [])))
    if len(_SIG) > 50000:
        _SIG.clear()
    _SIG[id(item)] = (item, out)
    return out


# памяти ядра с предметами, что оно собрало само, и их строками (Core._made, _from, _heard, _told, _moots): предел у счёта пути — свой
# (craftpath.MADE_MAX)
ITEMS = ('made', 'from', 'heard', 'told', 'moots')


def top_of(lo, hi):
    """Верх броска ступени: число большей величины."""
    return hi if abs(hi) >= abs(lo) else lo


def twin(a, b):
    """Один ли это предмет по подписи сравнения (herostats.signature)."""
    return len(a.get('mods') or ()) == len(b.get('mods') or ()) and herostats.signature(a) == herostats.signature(b)


def veiled_at(item):
    """Нераскрытое очернённое свойство предмета (задание 27; itemcopy.veiled): (номер в mods, сторона P | S) или
    (None, None)."""
    for i, m in enumerate((item or {}).get('mods') or ()):
        gen = itemcopy.veiled(m, (item or {}).get('lang'))
        if gen:
            return i, 'P' if (m.get('gen') or gen) == 'prefix' else 'S'
    return None, None


def price_of(rule, act):
    """Класс цены средства шага: cheap | once | dear (правила крафта price); средство без записи — dear."""
    table = rule.get('price') or {}
    for cls in ('cheap', 'once', 'dear'):
        if act in (table.get(cls) or ()):
            return cls
    return 'dear'


def clear_of(res):
    """Задание 44, А: «лучше» сравнения (herostats.compare) — явное: решил порог автора (строка cls floor), или выигрыш по
    всем строкам, кроме группы «если остальное равно», не меньше herostats.MIXED × потери (число автора 1,35; стат «решают
    по порядку» — своей долей, как остальные)."""
    lines = (res or {}).get('lines') or ()
    if any(ln.get('decides') and ln.get('cls') == 'floor' for ln in lines):
        return True
    rows = [ln.get('d') or 0.0 for ln in lines if ln.get('group') != 'tie']
    gain, loss = sum(max(d, 0.0) for d in rows), sum(max(-d, 0.0) for d in rows)
    return gain >= herostats.MIXED * loss - EPS


class Core:
    """Расчёт над тем же, из чего считает режим «Крафт» (craftdesk.Desk, как его строит сервер). taken — узлы дерева,
    которые герой взял (wearcheck.taken): стат, который план отменяет узлом, снят, только когда узел взят героем."""

    def __init__(self, desk, taken=(), memo=None, world=None, gone=()):
        d = self.d = desk
        # мир расчёта: {место: предмет} вместо надетого (герой после средств «Нужд» — поправка 1 раздела 10); пусто — как надето
        self.world = dict(world or {})
        # места памяти надетого, чьи вещи уходят вместе с предметом слота (строка руки swap: двуручное в основную — вторая
        # рука уходит): предмет меряется против ПАРЫ, как шапка окна (поправка 5 ведущей); такое ядро — у Desk.for_gone, со
        # своей памятью
        self.gone = tuple(gone or ())
        self._slot_at = {k: s for s, k in d.keys.items()}
        self.cat, self.game, self.at, self.rule = d.cat, d.game, d.at, d.rule
        taken = set(taken or ())
        plan_moot = self.plan_moot()
        self.voided = {s: n for s, n in plan_moot.items() if n.get('id') in taken}
        self.late = {s: n for s, n in plan_moot.items() if n.get('id') not in taken}
        # статы этапа по важности: отменённый планом стат — в списке (мера его видит), пока узел не взят героем. У плана со
        # списками (задание 10) — у каждого слота свой (want_of); want — все, что ищут хоть на одном слоте: общий список
        # этапа, за ним — то, что есть только в своих списках слотов
        self.lists = isinstance(d.at.get('lists'), dict)
        self._want, self._levels = {}, {}
        self.want = [s['id'] for s in herostats.wanted(d.at) if s['id'] in d.table and s['id'] not in self.voided]
        self.want += list(dict.fromkeys(sid for s in d.at.get('slots') or () for sid in self.want_of(s['id'])
                                        if sid not in self.want))
        # пределы шага для оценки (limits.py: дух — сколько займут умения до конца этапа) — во все сравнения крафта; стат с
        # пределом «по умениям» в мере — как сопротивление со своим пределом
        self.limits = d.at.get('limits') or {}
        self.caps = dict(d.totals()[1], **d.reserve(self.limits))
        self.capped = [s for s in self.want if s in self.caps and s not in self.late]
        # кэш на состояние программы (memo — общий у окна и страницы «Крафт»; новое состояние — новый memo)
        memo = (memo if memo is not None else {}).setdefault('core', {})
        self._gain, self._tot, self._sure, self._bar, self._side = (memo.setdefault(k, {}) for k in
                                                                    ('gain', 'tot', 'sure', 'bar', 'side'))
        self._answers = memo.setdefault('answer', {})
        self._worthy = memo.setdefault('worthy', {})
        self._goes = memo.setdefault('goes', {})
        self._vs = memo.setdefault('vs', {})            # ответы сравнения (versus) — на состояние
        self._clear = memo.setdefault('clear', {})      # задание 44: «явно лучше» того же сравнения — на состояние
        self._pres = memo.setdefault('pres', {})        # сравнения родителей (cmp parent) — на состояние
        # сравнения ядра читают ответ и строки: «как база» и ответ со вставками (их читает шапка окна) не считаются
        self.prep = dict(d.prep, lean=True, slot={})
        # «слабее базы, что падает сейчас» — прямое сравнение: разница баз не стирается (задание 16, правило 4)
        self.prep_direct = dict(d.prep, lean=True, direct=True, slot=self.prep['slot'])
        # сравнение окна у найденного предмета (Desk.for_found): билд другой — и память места своя (номера статов списка).
        # У самого Desk она тоже есть: «Поиск» спрашивает так о каждой базе класса, и без памяти герой считался бы заново
        self.prep_seen = dict(d.prep, lean=True, slot={})
        self._ess = memo.setdefault('ess', {})          # лучшая сущность предмета — на состояние
        self._made = memo.setdefault('made', {})        # предметы со строкой и без неё (put, off, turn) — на состояние
        # счёт пути (craftpath._Count) меряет предметы без строк, которых сравнение не слышит (heard): brief — его ядро, _from — из
        # чего ядро собрало предмет
        self.brief, self._able, self._hears, self._whos = False, None, {}, {}
        self._from, self._heard, self._told, self._moots = (memo.setdefault(k, {}) for k in ('from', 'heard', 'told', 'moots'))
        self._white = {}
        _SIG.clear()            # подписи предметов — на счёт этого ядра
        self._parts = {}        # предмет -> состояние для крафта (parts): по самому предмету, как кэш паспортов счёта
        # стат этапа строка предмета даёт и через другой стат (sources): модель героя делает его из этого стата (turned:
        # «5% здоровья превращается в ЭЩ»; задание 22, п. 3.5: префикс здоровья у героя автора меняет ответ по энергощиту)
        # или считает от его числа на надетом предмете (слой byItem: щит шлема даёт уклонение — на предметах своих классов)
        self._fed, self._src, self._ids_on, self._reach_on, self._moves = {}, {}, {}, {}, {}
        self._turned = heromodel.turned(d.cat, d.hero, d.pairs())
        for sid, rows in heromodel.feeds(d.cat, d.hero, d.pairs()).items():
            self._fed[sid] = [(of, on) for of, on, _rule, _v in rows if of in d.table]
        # свойства игры, через которые строка даёт стат этапа (таблица статов), — на предмете любого класса
        self.reach = self.reach_on(None)

    # --- через какие статы предмета приходит стат героя ----------------------------------------------------------------

    def sources(self, sid, cls=None):
        """Статы, строка с которыми на предмете класса cls (None — любого) меняет стат sid героя (heromodel.sources): без стата,
        которого надетое герою не даёт (Desk.no_gear)."""
        got = self._src.get((sid, cls))
        if got is None:
            got = self._src[(sid, cls)] = heromodel.sources(sid, self._fed, self._turned, cls, self.d.no_gear)
        return got

    def ids_on(self, sid, cls=None):
        """Свойства игры, строка с которыми на предмете класса cls меняет стат sid героя (sources)."""
        got = self._ids_on.get((sid, cls))
        if got is None:
            got = self._ids_on[(sid, cls)] = set().union(
                *(itemstats.game_ids(self.d.table.get(s)) for s in self.sources(sid, cls)))
        return got

    def reach_on(self, cls):
        """Свойства игры, строка с которыми на предмете класса cls даёт хоть один стат этапа: строку без них не меряют."""
        got = self._reach_on.get(cls)
        if got is None:
            got = self._reach_on[cls] = set().union(*(self.ids_on(sid, cls) for sid in self.want))
        return got

    def moves(self, slot, cls):
        """Статы, строка с которыми на предмете класса cls меняет хоть один стат списка слота: свойство предмета, что не трогает
        ни одного из них, ему ничего не даёт."""
        got = self._moves.get((slot, cls))
        if got is None:
            got = self._moves[(slot, cls)] = set().union(*(self.sources(sid, cls) for sid in self.want_of(slot)))
        return got

    def line_stat(self, slot, stats, touched, cls):
        """Стат, которым зовут строку предмета и сверяют её с планкой: из статов, ради которых она нужна (stats, непусто), —
        важнейший, что она несёт сама (touched — статы, что она трогает); ни одного — её стат, через который важнейший из них
        приходит (щит шлема при «Маске уловки» — «энергетический щит»)."""
        own = self.by_slot(slot, [s for s in stats if s in touched])
        if own:
            return own[0]
        stats = self.by_slot(slot, stats)
        return next((x for s in stats for x in self.d.by_build(self.sources(s, cls)) if x in touched), stats[0])

    def carrier(self, sid, gids):
        """Стат, которым зовут в тексте строку со свойствами игры gids, что даёт стат sid: он сам, когда она его несёт, иначе —
        тот, через который он приходит (line_stat — то же, когда известны статы строки)."""
        has = lambda s: not itemstats.game_ids(self.d.table.get(s)).isdisjoint(gids)      # noqa: E731
        return sid if has(sid) else next((s for s in self.d.by_build(self.sources(sid)) if has(s)), sid)

    def plan_moot(self):
        """Статы, которые план отменяет узлом дерева (правило moot) в версии дерева шага или дальше: {стат: {id,
        name}}; отменён ли уже — решает герой (taken), до узла — нужда с низшим приоритетом (решение автора 29.11)."""
        d = self.d
        rules = {sid: set(lines) for sid, lines in (self.rule.get('moot') or {}).items() if lines}
        stages = d.plan.get('stages') or []
        if not rules or not stages:
            return {}
        phases = {ph.get('id'): ph for ph in ((d.plan.get('tree') or {}).get('phases') or [])}
        names = ((gamedata.names_pack(self.cat, d.lang) or {}).get('nodes') or {}) if d.lang != 'en' else {}
        out = {}
        for n in range((buildstage.number(d.plan, d.pos) or 0), len(stages)):
            ph = phases.get(buildstage.effective(stages, n).get('tree'))
            for node in (ph or {}).get('nodes') or ():
                lines = d.tree_lines.get(node.get('id'))
                lines = lines.get('text') if isinstance(lines, dict) else lines
                for sid, texts in rules.items():
                    if sid not in out and any(ln in texts for ln in lines or ()):
                        out[sid] = {'id': node.get('id'), 'name': names.get(node.get('id')) or node.get('name') or node.get('id')}
        return out

    # --- списки слотов (задание 10) -----------------------------------------------------------------------------------

    def want_of(self, slot):
        """Статы, которые ищут на слоте, по важности: действующий список слота (herostats.slot_seq) — «решают по порядку»,
        «складываются», «если остальное равно»; у плана без списков — общий список этапа. Стат, чей отменяющий узел герой
        взял, снят."""
        got = self._want.get(slot)
        if got is None:
            seq = herostats.slot_seq(self.at, slot) if slot is not None else [(w, None) for w in herostats.wanted(self.at)]
            got = self._want[slot] = list(dict.fromkeys(w['id'] for w, _g in seq
                                                        if w['id'] in self.d.table and w['id'] not in self.voided))
        return got

    def capped_of(self, slot):
        """Статы с пределом из списка слота (кроме того, что план позже отменит)."""
        return [s for s in self.want_of(slot) if s in self.caps and s not in self.late]

    def levels(self, slot):
        """Место статов в списке слота — для «выше по списку»: «решают по порядку» — номер среди тех, что слот несёт сам
        (с 0; как n сравнения), «складываются» (и стат верхней группы, которого слот сам не несёт) — одно место за ними,
        «если остальное равно» — следующее. {стат: место}; у плана без списков — пусто."""
        got = self._levels.get(slot)
        if got is None:
            got = self._levels[slot] = {}
            lst = herostats.slot_list(self.at, slot) if self.lists else None
            nums = herostats.order_numbers(self.d.where, self.at, slot) if lst is not None else {}
            for g in buildstage.GROUPS if lst is not None else ():
                for x in lst.get(g) or ():
                    if x['id'] not in got and x['id'] not in self.voided:
                        got[x['id']] = (nums[x['id']] - 1 if g == 'order' and x['id'] in nums
                                        else len(nums) + 1 if g == 'tie' else len(nums))
        return got

    def by_slot(self, slot, stats):
        """Статы по важности на слоте: порядок его списка (want_of), чего в нём нет — потом, по порядку билда."""
        rank = {sid: n for n, sid in enumerate(self.want_of(slot))}
        rest = self.d.by_build([s for s in stats if s not in rank])
        return sorted((s for s in stats if s in rank), key=rank.get) + rest

    def measure(self, slot, lines, low):
        """Польза строки класса 1 у плана со списками — порядком списка слота: (value, tier, amount). value — (разницы статов
        «решают по порядку» по их номерам, мелкая — не в счёт; сумма «складываются»; сумма «если остальное равно» с
        излишком сверх предела; наименьший запас после) — сравнивается по очереди, как решает сравнение; tier — место того,
        что решило (levels); amount — разница на этом месте (для «шанс × прибавка»)."""
        nums = herostats.order_numbers(self.d.where, self.at, slot)
        vec = [0.0] * len(nums)
        score = tie = 0.0
        for ln in lines:
            tie += ln.get('tie') or 0
            if ln.get('cls') == 'scarce' and not ln.get('minor') and 0 < (ln.get('n') or 0) <= len(vec):
                vec[ln['n'] - 1] = ln.get('d') or 0
            elif ln.get('group') == 'tie':
                tie += ln.get('d') or 0
            else:
                score += ln.get('d') or 0
        first = next((i for i, x in enumerate(vec) if abs(x) > EPS), None)
        if first is not None:
            tier, amount = first, vec[first]
        elif abs(score) >= herostats.TIE:
            tier, amount = len(vec), score
        else:
            tier, amount = len(vec) + 1, tie
        return (tuple(round(x, 2) for x in vec), round(score, 3), round(tie, 3), low), tier, amount

    # --- мера ------------------------------------------------------------------------------------------------------

    def tot(self, key, item):
        """Итоги героя, когда на месте key — item (None — место пусто); остальные места — как в мире расчёта. С моделью
        героя — те же пары (паспорт, класс), что у сравнения (herostats.compare: остальные места по порядку слотов, это
        место — последним; у предмета без вставок паспорт без вставок — он сам, Desk.bare): итоги, которые сравнение уже
        посчитало, приходят из кэша счёта (Desk.hero_totals) без пересчёта."""
        sign = (key, sig(item))
        if sign not in self._tot:
            d = self.d
            # вещи другой руки нет при предмете, с которым она уходит (поправка 5 ведущей)
            away = () if not self.gone or self.keeps_pair(self._slot_at.get(key), key, item) else self.gone
            if d.hero is None:
                swap = {k: v for k, v in self.world.items() if k != key}
                swap[key] = item
                for k in away:
                    swap[k] = None
                self._tot[sign] = d.totals(swap)[0]
            else:
                pairs = []
                for k in dict.fromkeys(d.keys.values()):
                    if k in away:
                        continue
                    it = None if k == key else self.world[k] if k in self.world else (d.worn.get(k) or {}).get('item')
                    if it:
                        pairs.append(d.pair(k, it))
                if item is not None:
                    pairs.append(d.pair(key, item))
                self._tot[sign] = {sid: t.get('total') for sid, t in d.hero_totals(pairs).items()}
        return self._tot[sign]

    def cmp(self, slot, key, new, ref, direct=False, parent=None, seen=None):
        """new против ref мерой сравнения; герой — в ref (None — слот пуст). direct — без ответа «при одной защите баз».
        parent — предмет, с которым new сравнивали бы так же (он без строки, у пользы строки — сама планка): строки
        статов, где они дают одно и то же, — из его сравнения (herostats.compare prior); ответ тот же. seen — мера окна
        (Desk.for_found: gauge) вместо меры крафта. None — и у предмета, который на этом месте не носят (unfit)."""
        if self.unfit(slot, new):
            return None
        mem = dict(seen['worn'] if seen else self.d.worn)
        for k, it in self.world.items():
            if k != key:
                mem[k] = {'item': it}
        if ref is None:
            mem.pop(key, None)
        else:
            mem[key] = {'item': ref}
        gone = ()
        if self.gone and not self.keeps_pair(slot, key, new):
            if self.keeps_pair(slot, key, ref):
                gone = self.gone            # против того, при чём вещь другой руки остаётся, — против пары (поправка 5)
            else:
                for k in self.gone:
                    mem.pop(k, None)        # у обеих вещей другой руки нет
        prior = None
        if parent is not None and ref is not None and (parent is not new or self.brief):
            # сравнение родителя — с этой же планкой (строки родителя считаны против неё самой); у счёта пути предмет, что сам себе
            # родитель, берёт готовый ответ (gain)
            got = self._pre(slot, key, parent, ref, direct, seen)
            if parent is new:
                return got[2]
            prior = (got[2], got[0])
        if seen:
            return herostats.compare(self.cat, seen['plan'], slot, key, new, mem, seen['extra'], self.d.ilvl, self.d.lang,
                                     base=seen['base'] if seen['base'] and self.is_mine(slot, key, ref) else None,
                                     hero=self.d.hero, limits=seen['limits'], prep=self.prep_seen, prior=prior,
                                     **({'gone': list(gone)} if gone else {}))
        return herostats.compare(self.cat, self.at, slot, key, new, mem, self.d.extra, self.d.ilvl, self.d.lang,
                                 hero=self.d.hero, limits=self.limits, prep=self.prep_direct if direct else self.prep,
                                 prior=prior, **({'gone': list(gone)} if gone else {}))

    def unfit(self, slot, item):
        """Предмет не той редкости, с какой в этом месте носят (Desk.plain — узел «Можно использовать только обычный нательный
        доспех»): герою он не даёт ничего, и делать его таким незачем."""
        rule = self.d.plain.get(slot)
        return bool(rule and item and item.get('rarity') != rule[0])

    def is_mine(self, slot, key, x):
        """x — надетое на месте key, как есть или после его верного шага: база, которую план зовёт по имени, решает только
        против него (у чистой базы самого найденного предмета база та же)."""
        worn = self.worn_of(key)
        return x is not None and worn is not None and (self.current(key, x) or sig(x) == sig(self.sure(slot, key, worn)[0]))

    def current(self, key, x):
        """x — то, что на месте key сейчас (надетое в мире расчёта; None — место пусто, как сейчас)."""
        w = self.worn_of(key)
        if x is None or w is None:
            return x is None and w is None
        return x is w or sig(x) == sig(w)

    def keeps_pair(self, slot, key, x):
        """При предмете x на месте key вещь, что уходит вместе с ним (gone: другая рука, место, которое он закрывает), остаётся
        (поправка 5 ведущей): x — то, что там сейчас, или встаёт сюда при ней (Desk.hands: server.hand_takes). Ядро без gone —
        всегда."""
        if not self.gone or x is None or self.current(key, x):
            return True
        return self.d.hands is None or bool(self.d.hands(slot, x))

    def _pre(self, slot, key, new, ref, direct, seen):
        """Сравнение new против ref (cmp) — раз на состояние: (new, ref, ответ)."""
        sign = (slot, key, sig(new), id(ref), direct, bool(seen))
        got = self._pres.get(sign)
        if got is None or got[1] is not ref:
            got = self._pres[sign] = (new, ref, self.cmp(slot, key, new, ref, direct, seen=seen))
        return got

    def gain(self, slot, key, new, ref, parent=None):
        """Что new даёт герою против ref, порядком важности: {cls — 1 нужда и рост | 2 запас | 3 отменяемое планом | 0,
        value — для порядка внутри класса (1: у плана со списками — measure, без них — (сумма долей лучшего аффикса,
        наименьший запас после); 2: (наименьший запас после, сумма прибавок); 3: прибавка до предела), tier — место в списке
        слота того, что решило (у класса 1 плана со списками; иначе 0), stats — статы, ради которых, res — ответ
        сравнения}. Статы — список слота (want_of)."""
        want = self.want_of(slot)
        capped = [s for s in want if s in self.caps and s not in self.late]
        a, b = self._apart(slot, key, new, ref) if self.brief and ref is not None else (new, ref)
        if self.brief and a is b:
            return {'cls': 0, 'value': (0,), 'tier': 0, 'amount': 0.0, 'stats': [], 'res': None}
        own = new, ref          # запас до предела — у самих предметов, сравнение — то же без чужих строк
        if a is not new:
            if not capped and not self.late:
                return self.gain(slot, key, a, b, parent=b if parent is ref else None)
            new, ref, parent = a, b, a
        sign = (slot, key, sig(own[0]), sig(own[1]))
        if sign in self._gain:
            return self._gain[sign]
        if self.unfit(slot, new):
            return self._gain.setdefault(sign, {'cls': 0, 'value': (0,), 'tier': 0, 'amount': 0.0, 'stats': [], 'res': None})
        res = self.cmp(slot, key, new, ref) if parent is None else self.cmp(slot, key, new, ref, parent=parent)
        # итоги героя — у статов с пределом и отменяемых: нет ни тех, ни других — их и не спрашивают
        t0, t1 = (self.tot(key, self._roomy(slot, key, x, capped)) for x in own[::-1]) if capped or self.late else ({}, {})
        out = {'cls': 0, 'value': (0,), 'tier': 0, 'amount': 0.0, 'stats': [], 'res': res}
        lines = [ln for ln in (res or {}).get('lines') or () if ln.get('id') in want and ln.get('id') not in self.late]
        # польза строки — заметная прибавка; излишек сверх предела — запас (класс 2)
        main = [ln for ln in lines if (ln.get('delta') or 0) > 0 and not ln.get('minor')]
        low = tuple(sorted(round((t1.get(s) or 0) - self.caps[s], 2) for s in capped)) or (0,)
        if res and res['verdict'] == 'better' and main:
            if self.lists:
                value, tier, amount = self.measure(slot, lines, low)
            else:
                amount = sum(ln.get('d') or 0 for ln in lines)
                value, tier = (round(amount, 3), low), 0      # равная польза — где дыра больше
            out.update(cls=1, value=value, tier=tier, amount=amount, stats=[ln['id'] for ln in main])
        else:
            up = [s for s in capped if (t1.get(s) or 0) > (t0.get(s) or 0) + EPS]
            late = [s for s in self.late if (not self.lists or s in want) and (t0.get(s) or 0) < self.caps.get(s, 0)
                    and (t1.get(s) or 0) > (t0.get(s) or 0) + EPS]
            if up:
                rise = sum((t1.get(s) or 0) - (t0.get(s) or 0) for s in up)
                out.update(cls=2, value=(low, round(rise, 2)), amount=rise, stats=up)
            elif late:
                got = sum(min(t1[s], self.caps[s]) - t0[s] for s in late)
                out.update(cls=3, value=(round(got, 2),), amount=got, stats=late)
        self._gain[sign] = out
        return out

    @staticmethod
    def order_key(g):
        """Ключ порядка исхода gain: меньший класс важнее (0 — хуже всех), внутри класса — больше value (числа и наборы
        чисел по возрастанию — сравниваются по очереди)."""
        return (g['cls'] == 0, g['cls'], _neg(tuple(g['value'])))

    @classmethod
    def better(cls, a, b):
        """Исход a важнее исхода b."""
        return cls.order_key(a) < cls.order_key(b)

    # --- предмет ---------------------------------------------------------------------------------------------------

    def put(self, item, rec, how=None, low=False, val=None):
        """craftdesk.with_rec — раз на (предмет, запись, число) у ядра: одну строку на один предмет кладут и набор сферы, и
        шаг, и слово окна, и паспорт такого предмета тогда тоже один. Предмет общий, и строки у предметов счёта общие
        (craftdesk.relined): меняют только копию."""
        k = (id(item), id(rec), how, low, val)
        got = self._made.get(k)
        if got is None or got[0] is not item or got[1] is not rec:
            kl = (item.get('lang'), id(rec), how, low, val)
            line = self._made.get(kl)
            if line is None or line[1] is not rec:
                line = self._made[kl] = (None, rec, craftdesk.line_of(self.cat, item.get('lang'), rec, how, low, val))
            m = line[2]
            got = self._made[k] = (item, rec, m and craftdesk.relined(self.cat, item, [*(item.get('mods') or ()), m], m, 1, self.d))
            if self.brief and m:
                self._from[id(got[2])] = (got[2], item, 'put', (rec, how, low, val), m)
        return got[2]

    def topped(self, rec):
        """Запись rec верхом броска ступени (top_of) — раз на запись."""
        got = self._made.get((id(rec), 'top'))
        if got is None or got[1] is not rec:
            got = self._made[id(rec), 'top'] = (None, rec, dict(rec, st=[
                [sid, top_of(lo, hi), top_of(lo, hi)] if lo is not None and hi is not None else [sid, lo, hi] for sid, lo, hi in rec.get('st') or ()]))
        return got[2]

    def off(self, item, i):
        """craftdesk.without — раз на (предмет, номер строки) у ядра, как put."""
        k = (id(item), 'off', i)
        got = self._made.get(k)
        if got is None or got[0] is not item:
            mods = item['mods']
            got = self._made[k] = (item, None, craftdesk.relined(self.cat, item, mods[:i] + mods[i + 1:], mods[i], -1, self.d))
            if self.brief:
                self._from[id(got[2])] = (got[2], item, 'off', (), mods[i])
        return got[2]

    def turn(self, item, rarity, full=True):
        """Тот же предмет редкости rarity — раз на предмет у ядра; уже такой — он сам. full — подробной копией (advanced),
        иначе копия какая была."""
        if item.get('rarity') == rarity and (not full or item.get('advanced') is True):
            return item
        k = (id(item), 'turn', rarity, full)
        got = self._made.get(k)
        if got is None or got[0] is not item:
            got = self._made[k] = (item, None, dict(item, rarity=rarity, advanced=True) if full else dict(item, rarity=rarity))
            if self.brief:
                self._from[id(got[2])] = (got[2], item, 'turn', (rarity, full), None)
        return got[2]

    # --- что слышит сравнение ------------------------------------------------------------------------------------------

    def _who(self, ids):
        """Кто слышит статы ids — (номер, статы, слышна ли ему всякая строка урона оружия, видит ли он числа самого оружия)."""
        got = self._whos.get(ids)
        if got is None:
            recs = [self.d.table.get(sid) or {} for sid in ids]
            # стат, что бывает долей урона оружия (слой ofWeapon: «… в размере 15% максимального урона этого оружия»)
            got = self._whos[ids] = (len(self._whos), ids, any(r.get('ofWeapon') for r in recs), any(r.get(weapondmg.KEY) for r in recs))
        return got

    def rows(self, slot, key, seen=False):
        """Строки сравнения предмета на месте key по порядку списка слота (seen — списка окна: Desk.for_found, gauge) и пороги автора:
        [(стат, кто слышит — _who)]. Строка меняется только вместе со статами, из которых её стат приходит герою (heromodel.sources; и с
        тем, чего надетое герою не даёт: в строках сравнения такой стат есть), и со статами того же запаса (beside)."""
        got = self._hears.get((slot, key, seen))
        if got is None:
            plan = self.d.gauge['plan'] if seen else self.at
            ids = [w['id'] for w, _g in herostats.with_beside(self.cat, herostats.slot_seq(plan, slot))]
            ids += [f['stat'] for f in (plan.get('floors') or {}).get(key) or ()]
            near = lambda sid: [sid] + list(self.d.table[sid].get('beside') or ())       # noqa: E731
            got = self._hears[slot, key, seen] = [
                (sid, self._who(frozenset(x for s in near(sid) for x in heromodel.sources(s, self._fed, self._turned))))
                for sid in dict.fromkeys(ids) if sid in self.d.table]
        return got

    def moot(self, slot, key, item, rec):
        """Свойство строки rec (сторона, группы, статы), которой на таком предмете не слышит ни одно сравнение места key — ни крафта, ни
        окна. None — слышит, строка сама меняет число мест или такая же есть у надетого (равный ему предмет судят по-своему: places)."""
        k = (slot, key, id(rec), self.d.kin(item))
        got = self._moots.get(k)
        if got is None or got[0] is not rec:
            got = self._moots[k] = (rec, self._moot(slot, key, item, rec) if self._plain() and k[3] is not None else None)
        return got[1]

    def _moot(self, slot, key, item, rec):
        stats, worn = [x[0] for x in rec.get('st') or ()], self.parts(self.worn_of(key) or {})
        m = craftdesk.line_of(self.cat, item.get('lang'), rec)
        if (m is None or not craftplan.MORE_PLACES.keys().isdisjoint(stats)
                or worn and any(x.get('id') == rec.get('id') for x in worn[2]['mods'])):
            return None
        if not self._idle(self._all(slot, key), item, m):
            return None
        return ' '.join(['~', rec.get('side') or '', *(rec.get('fams') or ()), '~', *stats])

    def _every(self, slot, key):
        """Всё, что слышит сравнение крафта на месте key: строки (rows), статы списка слота и отменяемое планом — наборами статов."""
        return [who[1] for _sid, who in self.rows(slot, key)] + [
            frozenset(heromodel.sources(sid, self._fed, self._turned)) for sid in {*self.want_of(slot), *self.late}]

    def _all(self, slot, key):
        """Кто слышит всё, что слышит хоть одно сравнение места key, — крафта (_every) или окна (gauge)."""
        k = (slot, key, 'all')
        if k not in self._hears:
            window = self.rows(slot, key, True) if self._gauge(slot, key, False) else ()
            self._hears[k] = self._who(frozenset().union(*self._every(slot, key), *(who[1] for _sid, who in window)))
        return self._hears[k]

    def bared(self, slot, key, item):
        """Предмет без случайных строк, которых не слышит ни одно сравнение места key: что даст ему строка и лучше ли он с ней планки, —
        то же, а предмет этот у многих состояний пути один. Свободные места и занятые группы — у самого предмета. Не счёт пути (_plain)
        или судить так нельзя — он сам."""
        if not self._plain():
            return item
        _item, bare, fit = self._ear(self._all(slot, key), item)
        return bare if fit else item

    def _roomy(self, slot, key, item, capped):
        """Предмет, каким его слышат статы с пределом (capped) и отменяемые планом: итоги этих статов у него те же (_ear). Не счёт пути —
        он сам."""
        if item is None or not self._plain():
            return item
        k = (slot, key, 'caps')
        if k not in self._hears:
            self._hears[k] = self._who(frozenset(x for sid in {*capped, *self.late} for x in heromodel.sources(sid, self._fed, self._turned)))
        _item, bare, fit = self._ear(self._hears[k], item)
        return bare if fit else item

    def dumb(self, item):
        """Не меняет ли последняя строка предмета ничего, что читает расчёт героя: ни одного стата таблицы, ни чисел самого предмета, ни
        бонусов других, ни требований. Только у счёта пути — чтобы не считать итоги героя; иначе — False (считают их)."""
        if not self.brief or self.d.kin(item) is None:
            return False
        m = item['mods'][-1]
        p = self.d.mod_passport(item, m) or {}
        return not (p.get('boosts') or p.get('asked') or heromodel.binds(p) or self.d._touched(item, m) or any(self.d.own_adds(item, m)))

    def gives(self, slot, key, item, i):
        """Что даёт предмету его строка номер i: исход gain его самого против него же без неё (предмета без неслышного — bared)."""
        bare = self.bared(slot, key, item)
        at = i if bare is item else next((n for n, m in enumerate(bare['mods']) if m is item['mods'][i]), None)
        return self.gain(slot, key, item, self.off(item, i)) if at is None else self.gain(slot, key, bare, self.off(bare, at))

    def _near(self, slot, key, item, m):
        """Кто слышит строку m предмета (_heeds) — раз на строку и вид предмета."""
        kin = self.d.kin(item)
        if kin is None:
            return self._heeds(slot, key, item, m)
        k = (slot, key, id(m), kin)
        got = self._moots.get(k)
        if got is None or got[0] is not m:
            got = self._moots[k] = (m, self._heeds(slot, key, item, m))
        return got[1]

    def _heeds(self, slot, key, item, m):
        """Кто слышит строку m предмета: строки сравнения крафта, которые она меняет (и пределы, и отменяемое планом). None — судить по
        статам нельзя: строка связывает статы героя или усиливает бонусы."""
        p = self.d.mod_passport(item, m) or {}
        if p.get('boosts') or heromodel.binds(p):
            return None
        touched, adds = self.d._touched(item, m), weapondmg.some((p.get(weapondmg.KEY) or {}).get('add'))
        k = (slot, key, frozenset(touched), adds, bool(p.get('asked')))
        got = self._hears.get(k)
        if got is None:
            got = self._hears[k] = self._who(frozenset().union(*(ids for ids in self._every(slot, key) if (
                k[4] or not touched.isdisjoint(ids) or adds and self._who(ids)[2]))))
        return got

    @contextlib.contextmanager
    def whole(self):
        """На это время счёт пути меряет предметы целиком, как ядро окна."""
        was, self.brief, self._able = self.brief, False, None
        try:
            yield
        finally:
            self.brief, self._able = was, None

    def _plain(self):
        """Судит ли ядро сравнение по строкам: счёт пути (brief), место одно (gone — нет), в мире расчёта нет предметов, что связывают статы
        героя иначе, чем надетое."""
        if self._able is None:
            self._able = self.brief and not self.gone and not any(
                heromodel.binds(self.d.passport(x)) and not self.current(k, x) for k, x in self.world.items() if x)
        return self._able

    def _ear(self, who, item):
        """(предмет, он же без случайных строк, которых who не слышит, — ответ тот же; снимают ли у него строки вообще) — раз на
        предмет. Состояния пути разнятся большей частью такими строками, и одно сравнение отвечает им всем."""
        got = self._heard.get((who[0], id(item)))
        if got is None or got[0] is not item:
            got = self._heard[who[0], id(item)] = (item,) + self._hear(who, item)
        return got

    def _hear(self, who, item):
        """_ear без памяти: предмет, собранный ядром (put, off, turn), — из того, как слышен предмет, из которого он собран;
        прочий — по своим строкам."""
        got = self._from.get(id(item))
        if got is None or got[0] is not item:
            idle = [self._idle(who, item, m) for m in item.get('mods') or ()] if self.d.kin(item) is not None else [None]
            cur = item
            for i in range(len(idle) - 1, -1, -1) if None not in idle else ():
                m = item['mods'][i]
                if idle[i] and m.get('kind') == 'explicit' and m.get('gen') in ('prefix', 'suffix'):
                    new = self.off(cur, i)
                    cur = new if self._stays(who, new, cur, m) else cur
            return cur, None not in idle
        _item, src, how, args, m = got
        _src, was, fit = self._ear(who, src)
        if how == 'turn' or not fit:
            return (item if was is src else self.turn(was, *args)), fit
        more, less = (item, src) if how == 'put' else (src, item)       # предмет со строкой m и без неё
        idle = self._idle(who, more, m)
        if idle is None:
            return item, False
        if idle and self._stays(who, less, more, m):
            return was, True
        if was is src:
            return item, True
        if how == 'put':
            return self.put(was, *args), True
        i = next((i for i, x in enumerate(was['mods']) if x is m), None)
        return (item, False) if i is None else (self.off(was, i), True)

    def _idle(self, who, item, m):
        """Не слышит ли who строку m предмета (_deaf) — раз на строку и вид предмета."""
        kin = self.d.kin(item)
        if kin is None:
            return self._deaf(who, item, m)
        k = (who[0], id(m), kin)
        got = self._moots.get(k)
        if got is None or got[0] is not m:
            got = self._moots[k] = (m, self._deaf(who, item, m))
        return got[1]

    def _deaf(self, who, item, m):
        """Не слышит ли who строку m предмета: ни одного его стата она не трогает. None — строка связывает статы
        героя или усиливает бонусы других предметов: на таком предмете лишних строк не ищут."""
        p = self.d.mod_passport(item, m) or {}
        if p.get('boosts') or heromodel.binds(p):
            return None
        if p.get('asked') or who[2] and weapondmg.some((p.get(weapondmg.KEY) or {}).get('add')):
            return False
        return self.d._touched(item, m).isdisjoint(who[1])

    def _stays(self, who, less, more, m):
        """Те же ли у предмета less (без строки m) числа самого оружия, что у more (с ней), — когда who их видит: строку урона пишут
        заново вместе с остальными. Прочие собственные числа меняет только строка их стата."""
        return (not who[3] or not self.d.own_adds(more, m)[1]
                or {p.get('text') for p in less.get('plain') or ()} <= {p.get('text') for p in more.get('plain') or ()})

    def _apart(self, slot, key, new, ref):
        """Два предмета, что разнятся одной строкой (put, off), — без общих строк, которых сравнение этой строки не слышит (_near): польза
        строки та же. Иначе — они сами."""
        got = self._from.get(id(new))
        if got is not None and got[0] is new and got[2] == 'turn':
            got = self._from.get(id(got[1]), got)       # строка сущности: синий предмет с ней — уже жёлтый
        if got is None or got[1] is not ref or got[2] != 'put' or got[0] is not new and self._from[id(new)][1] is not got[0]:
            got = self._from.get(id(ref))
            if got is None or got[0] is not ref or got[1] is not new or got[2] != 'off':
                return new, ref
        who = self._near(slot, key, new, got[4]) if self._plain() else None
        if who is None:
            return new, ref
        (_n, a, fit_a), (_r, b, fit_b) = self._ear(who, new), self._ear(who, ref)
        return (a, b) if fit_a and fit_b else (new, ref)

    def _by_rows(self, slot, key, new, ref, direct, seen):
        """Сравнение new против ref, сложенное из строк (herostats.by_rows): строка стата — из сравнения предмета, каким она его слышит
        (_ear). None — так не сложить: считает cmp."""
        rows, frame = [], None
        for sid, who in self.rows(slot, key, bool(seen)):
            _item, near, fit = self._ear(who, new)
            raw = (self._pre(slot, key, near, ref, direct, seen)[2] or {}).get('_raw') if fit else None
            if raw is None:
                return None
            row, frame = raw['lines'].get(sid), raw['frame']
            if row is not None and row[1] is not None:
                rows.append(row)
        res = herostats.by_rows(rows, frame) if frame is not None else None
        if res is not None and twin(new, ref):
            res['verdict'] = 'worn'
        return res

    def parts(self, item):
        """(thing — предмет для расчёта шансов, page — страница весов, state) или None. Раз на предмет."""
        got = self._parts.get(id(item))
        if got is not None and got[0] is item:
            return got[1]
        thing = craftplan.copied_item(self.cat, item)
        base = self.game.base_of(thing)
        page = craftplan.page_of(self.cat, base) if base else None
        out = (thing, page, craftplan.state(self.game, thing, page)) if page else None
        self._parts[id(item)] = (item, out)
        return out

    def ilvl_of(self, thing):
        return thing.get('ilvl') or self.d.ilvl

    def asks(self, item):
        """Уровень героя, которого предмет уже требует: его строка «Требуется» (копия из игры) и уровень базы (предмет,
        собранный программой, строки не несёт)."""
        got = self._from.get(id(item))
        if got is not None and got[0] is item:
            return self.asks(got[1])            # строки требования не меняют: оно — предмета, из которого этот собран
        p = self.parts(item)
        base = (self.game.base_of(p[0]) or {}) if p else {}
        return max((self.d.passport(item) or {}).get('req', {}).get('level') or 0, base.get('level') or 0)

    def early(self, item, rec, level=None):
        """Рано ли герою ступень rec на предмете item: свойство требует уровня героя (правило heroLevel), и с этим предмет
        станет герою не по уровню — а сейчас он не таков. Так бывает у вещи прошлого, более высокого героя: её уровень
        даёт ступени, до которых новый не дорос. В наборе такая ступень остаётся (выпасть может), а герою сейчас не даёт
        ничего. Предмету, который сам требует больше, чем уровень героя (база), его требования не в укор: ступени, что его
        не поднимают, — в счёт (правило автора о базе «не по уровню»). level — уровень героя (по умолчанию нынешний); не
        известен — не рано."""
        level = level or self.d.grade_at or self.d.level
        need = int((rec.get('lvl') or 0) * (self.rule.get('heroLevel') or 0.8))
        return bool(level) and need > level and need > self.asks(item)

    def early_share(self, item, side=None, min_lvl=0):
        """Доля набора предмета (сторона side или обе, порог ступени средства min_lvl), что герою рано (early), — с такой
        строкой предмет сейчас не надеть. 0 — у предмета, что падает герою там, где он играет."""
        recs = self.pool(item, side, min_lvl)
        return craftplan.chance(recs, lambda m: self.early(item, m))

    def ripens(self, item):
        """Уровни героя, на которых у предмета прибавляются ступени, что сейчас ему рано (early), — по возрастанию."""
        p = self.parts(item)
        if not p or not self.d.level:
            return []
        thing, page, _st = p
        recs = self.pool(item, None) + [m for m in page.get('desecrated') or () if (m.get('lvl') or 0) <= self.ilvl_of(thing)]
        return sorted({int(m['lvl'] * (self.rule.get('heroLevel') or 0.8)) for m in recs if self.early(item, m)})

    def by_grade(self, item, grades, step):
        """Шаг старшей из ступеней средства grades (младшая первой), у которой есть шанс: step(ступень) — шаг, None —
        шанса нет, False — нет и у младших. На предмете, где выпадают и ступени не по уровню герою (early), старшее средство
        кладёт их чаще — тогда лучший из шагов всех ступеней порядком rank_key."""
        early, got = None, []
        for grade in reversed(grades):
            s = step(grade)
            if s:
                early = self.early_share(item) > EPS if early is None else early
                if not early:
                    return s
                got.append(s)
            elif s is False:
                early = self.early_share(item) > EPS if early is None else early
                if not early:
                    break
        return min(got, key=self.rank_key) if got else None

    def line(self, slot, key, item, rec, how=None):
        """Строка rec на предмете item (число посередине ступени): исход gain; None — строку не написать. Строка, чьи
        свойства не идут ни в один стат этапа, и строка, до которой герой не дорос (early), — исход 0 без сравнения."""
        if not {x[0] for x in rec.get('st') or ()} & self.reach_on(item.get('cls_id')) or self.early(item, rec):
            return {'cls': 0, 'value': (0,), 'amount': 0.0, 'stats': [], 'new': None}
        item = self.bared(slot, key, item)      # new у счёта пути — тоже без лишнего: из него читают только саму строку rec
        new = self.put(item, rec, how)
        if new is None:
            return None
        if how == 'crafted' and new.get('rarity') == 'magic':
            new = self.turn(new, 'rare', False)
        # польза строк одного предмета — подряд: строки статов, что строка не меняет, — из item против item (parent)
        g = dict(self.gain(slot, key, new, item, parent=item))
        g['new'] = new
        return g

    def pool(self, item, side, min_lvl=0, part='normal'):
        p = self.parts(item)
        if not p:
            return []
        thing, page, st = p
        return craftplan.pool(page, self.ilvl_of(thing), side, st['taken'], min_lvl, part)

    def side_lines(self, slot, key, item, side, min_lvl=0, part='normal'):
        """Строки, которые могут лечь на сторону side предмета (уровень предмета, занятые группы), с исходом gain:
        [(запись, исход)]; исход 0 — строка ничего не даёт. part — часть страницы весов (у очернения самоцвета — его
        очернённые свойства: craftplan.reveal_part)."""
        sign = (slot, key, sig(item), side, min_lvl) + ((part,) if part != 'normal' else ())
        if sign not in self._side:
            out = []
            for rec in self.pool(item, side, min_lvl, part):
                g = self.line(slot, key, item, rec)
                out.append((rec, g or {'cls': 0, 'value': (0,), 'amount': 0.0, 'stats': []}))
            self._side[sign] = out
        return self._side[sign]

    def worthy(self, slot, key, item, side):
        """Стоящая ли сторона: среди строк, что могут туда лечь, есть строка порядка 1–3 (до первой такой)."""
        sign = (slot, key, sig(item), side, 0)
        if sign in self._side:
            return any(g['cls'] for _rec, g in self._side[sign])
        if sign not in self._worthy:
            self._worthy[sign] = any((self.line(slot, key, item, m) or {}).get('cls')
                                     for _r, m in self.ranked(self.pool(item, side), slot, item.get('cls_id')))
        return self._worthy[sign]

    def ranked(self, recs, slot=None, cls=None):
        """Строки, что могут дать стат из списка слота на предмете класса cls (ids_on), — по самому важному из них, старшие
        ступени первыми: [(ранг стата, запись)]."""
        want = [self.ids_on(s, cls) for s in (self.want_of(slot) if slot is not None else self.want)]
        tagged = ((next((n for n, got in enumerate(want) if ids & got), None), m)
                  for m, ids in ((m, {x[0] for x in m.get('st') or ()}) for m in recs))
        return sorted(((r, m) for r, m in tagged if r is not None), key=lambda x: (x[0], -(x[1].get('lvl') or 0)))

    # --- верные шаги и чистая база -----------------------------------------------------------------------------------

    def essences(self, item, page, st):
        """Сущности, которые встанут на этот синий (или белый — после Сферы превращения) предмет: у каждого рода —
        старшая из тех, что герою падают и по уровню героя годятся (ступень средства — старшая из падающих). Сущности, чей исход
        здесь — один из нескольких, нет: шаг сущностью — «наверняка» (craftplan.sure_essences)."""
        sign = ('page', id(page), frozenset(st['taken']))
        got = self._ess.get(sign)
        if got is None or got[0] is not page:
            got = self._ess[sign] = (page, self._essences(page, st))
        return got[1]

    def _essences(self, page, st):
        """essences — раз на страницу весов и занятые группы."""
        k = self.rule.get('heroLevel') or 0.8
        top = {}
        for x in craftplan.sure_essences(page, st['taken']):
            if x.get('removes') or x.get('alloy') or not self.d.falls(x.get('essence')):
                continue
            if self.d.level and int(x['lvl'] * k) > self.d.level:
                continue
            kind = (tuple(x.get('fams') or ()), x.get('side'), tuple(s[0] for s in x.get('st') or ()))
            if kind not in top or x['lvl'] > top[kind]['lvl']:
                top[kind] = x
        return list(top.values())

    def essence_later(self, item, rec):
        """Старшая сущность того же рода, что герою ещё не падает (ближайшая по уровню свойства): {name, drop, more} —
        для серой строки «позже» у шага сущности. None — нет."""
        p = self.parts(item)
        if not p or not rec:
            return None
        kind = (tuple(rec.get('fams') or ()), rec.get('side'), tuple(s[0] for s in rec.get('st') or ()))
        ups = [x for x in p[1].get('essence') or () if not x.get('removes') and not x.get('alloy') and x['lvl'] > rec['lvl']
               and (tuple(x.get('fams') or ()), x.get('side'), tuple(s[0] for s in x.get('st') or ())) == kind
               and not self.d.falls(x.get('essence'))]
        if not ups:
            return None
        x = min(ups, key=lambda x: x['lvl'])
        return {'name': x['essence'], 'drop': craftplan.drop_of(self.cat, x['essence']), 'more': True}

    def essence(self, slot, key, item):
        """Лучшая сущность предмета порядком важности (герой — в этом предмете): (запись, исход) или None. Предмет —
        белый или синий, без ремесленного свойства, не осквернён. Кэш — на состояние."""
        sign = (slot, key, sig(item))
        if sign not in self._ess:
            self._ess[sign] = self._essence(slot, key, item)
        return self._ess[sign]

    def after_essence(self, item, rec):
        """Предмет после верного шага сущностью rec — каким его получит игрок (задание 16, правило 1): строка сущности
        нижним числом ступени, предмет жёлтый (сущность на белый — после Сферы превращения — и на синий делает его
        жёлтым), как подробная копия. Одно определение на все места, где ядро ставит сущность. None — строку не написать."""
        new = self.put(item, rec, 'crafted', low=True)
        return None if new is None else self.turn(new, 'rare')

    def _essence(self, slot, key, item):
        p = self.parts(item)
        if not p or item.get('rarity') not in ('normal', 'magic') or item.get('corrupted'):
            return None
        thing, page, st = p
        if st['crafted']:
            return None
        best, bare = None, self.bared(slot, key, item)
        for x in self.essences(item, page, st):
            if not {s[0] for s in x.get('st') or ()} & self.reach_on(item.get('cls_id')):
                continue                    # строка ни в один стат этапа не идёт — пользы нет
            new = self.after_essence(bare, x)
            if new is None:
                continue
            g = dict(self.gain(slot, key, new, bare))
            g['new'] = new
            if not g['cls']:
                continue
            g['lvl'] = x['lvl']
            if best is None or self.better(g, best[1]) or (
                    not self.better(best[1], g) and x['lvl'] > best[0]['lvl']):
                best = (x, g)
        if best and bare is not item:
            best[1]['new'] = self.after_essence(item, best[0])
        return best

    def sure(self, slot, key, item):
        """Предмет после своих верных шагов: белый — Сфера превращения (случайное свойство — место на стороне, куда оно
        вероятнее ляжет; в числах его нет) и сущность, синий — сущность, жёлтый — как есть; жёлтый самоцвет — после
        жидкой эмоции, когда она верная (sure_emotion: каждый её исход явно лучше его самого; предмет — худший исход).
        (предмет, [шаги])."""
        sign = (slot, key, sig(item))
        if sign in self._sure:
            return self._sure[sign]
        steps, cur = [], item
        if item and item.get('rarity') in ('normal', 'magic') and not item.get('corrupted'):
            if item['rarity'] == 'normal':
                steps.append({'act': 'transmute', 'sure': True})
            got = self.essence(slot, key, item)
            if got:
                rec, g = got
                cur = g['new']
                steps.append({'act': 'essence', 'rec': rec, 'name': rec['essence'], 'gain': g, 'sure': True})
        elif item and item.get('rarity') == 'rare' and not item.get('corrupted'):
            got = self.sure_emotion(slot, key, item)
            if got:
                cur = got['worst']
                steps.append(got['step'])
        self._sure[sign] = (cur, steps)
        return self._sure[sign]

    def sure_emotion(self, slot, key, item):
        """Верная жидкая эмоция жёлтого самоцвета (кусок 3; решение автора 2026-12-07 «Да, под эмоцию»): шаг эмоции, у
        которой КАЖДЫЙ исход (какое бы свойство её стороны ни ушло, строка эмоции нижним числом) явно лучше самого предмета
        (clearly). Эмоция на удачу (не все исходы лучше) — не верная: редкое средство на удачу не советуется. Из верных —
        лучшая (больше худший исход по порядку важности). {step — шаг ядра (_emotion_steps, sure), worst — худший исход,
        outs — все исходы} или None. Кэш — на состояние."""
        sign = ('emo', slot, key, sig(item))
        if sign not in self._goes:
            self._goes[sign] = self._sure_emotion(slot, key, item)
        return self._goes[sign]

    def _sure_emotion(self, slot, key, item):
        p = self.parts(item)
        if not p or not (p[1] or {}).get('crafted'):
            return None
        thing, page, st = p
        best = None
        for s in self._emotion_steps(slot, key, item, thing, page, st, item, True):
            if not s.get('sure'):
                continue
            outs = [o[3] for o in self.emotion_outcomes(item, page, st, self.emotions_of(page, st)[s['tool'][0]])]
            worst = max(outs, key=lambda o: self.order_key(self.gain(slot, key, o, item)))
            g = self.gain(slot, key, worst, item)
            if best is None or self.better(g, best[0]):
                best = (g, {'step': dict(s, base=False), 'worst': worst, 'outs': outs})
        return best[1] if best else None

    def clean(self, item, mid=True):
        """Чистая база того же вида: тот же предмет белым — без явных свойств и вставок (собственные числа предмета
        посчитаны заново), собственное свойство базы — серединой броска (mid; иначе — как на предмете), качество и
        уровень предмета — те же."""
        bare = self._stripped(item)
        k = (id(bare), 'clean', mid, item.get('advanced'))
        got = self._made.get(k)
        if got is None or got[0] is not bare:
            got = self._made[k] = (bare, None, self._clean(dict(bare, advanced=item['advanced']) if 'advanced' in item else dict(bare), mid))
        return got[2]

    def _stripped(self, item):
        """Предмет без явных свойств и вставок. Собранный ядром (put, turn) — то же, что тот, из которого он собран, когда без последней
        строки к нему вернулись его собственные числа: чистая база у состояний одного пути — одна."""
        got = self._from.get(id(item))
        if got is not None and got[0] is item and got[2] in ('put', 'turn'):
            less = item if got[2] == 'turn' else self.off(item, len(item['mods']) - 1)
            if less.get('plain') == got[1].get('plain'):
                return self._stripped(got[1])
        new = item
        for i in range(len(item.get('mods') or ()) - 1, -1, -1):
            if item['mods'][i].get('kind') in ('explicit', 'rune'):
                new = self.off(new, i)
        return new

    def _clean(self, new, mid):
        """clean — из предмета без свойств new (он свой: его меняют)."""
        new['rarity'] = 'normal'
        new['name'] = new.get('base') or new.get('name')
        if mid:
            low, top = self.d.own_range(new)
            mods = [m for m in new.get('mods') or () if m.get('kind') != 'implicit']
            for a, b in zip(low.get('mods') or (), top.get('mods') or ()):
                m = craftdesk.dup(a)
                m['values'] = [[(x + y) / 2.0 for x, y in zip(va, vb)] for va, vb in zip(a.get('values') or (), b.get('values') or ())]
                lines = []
                for shape, vals in zip(m.get('shapes') or (), m['values']):
                    text = shape
                    for x in vals:
                        text = text.replace('#', '%g' % x, 1)
                    lines.append(text)
                if len(lines) == len(m.get('lines') or ()):
                    m['lines'] = lines
                mods.insert(0, m)
            new['mods'] = mods
        return new

    def white(self, base, ilvl, lang='ru', cells=None):
        """Белый предмет базы base (запись каталога или английское название) уровня ilvl, как его пишет клиент (Ctrl+Alt+C):
        собственное свойство — НИЖНИМ числом
        броска (задание 22, п. 3.5: условие «база лучше надетого» обязано быть правдой для любого предмета базы; серединой
        выходило ложное «наверняка» — надетое 21%, новое «25%» при броске 20–30). cells — ячеек для оберегов у пояса: их
        число — бросок самого пояса, у базы каталога его нет. None — текста не написать."""
        base = self.game.base(base) if isinstance(base, str) else base
        pack = (self.cat.get('lang') or {}).get(lang) or {}
        name = basepick.own_name(self.cat, lang, base)
        cls = next((w for w, cid in (pack.get('classes') or {}).items() if cid == (base or {}).get('class')), None)
        if not base or not name or not cls:
            return None
        props = {v: k for k, v in (pack.get('props') or {}).items()}
        # свойства базы, которых нет в выгрузке каталога (дух скипетров), — ручным фактом правил крафта (baseProps)
        own_props = dict(base.get('props') or {}, **((self.rule.get('baseProps') or {}).get(base.get('class')) or {}))
        lines = ['%s: %s' % (props[p], v) for p, v in own_props.items() if p in props and v]
        lines += weapondmg.lines(pack.get('props') or {}, weapondmg.white_of(base))      # урон оружия и скорость атаки базы
        own = []
        recs = [(self.cat.get('implicits') or {}).get(mid) or {} for mid in base.get('implicits') or ()]
        sid = craftdesk.CHARM_SLOTS
        if cells and not any(sid in (rec.get('stats') or ()) for rec in recs):
            recs.append({'stats': [sid], 'vals': [[cells, cells]], 'lines': [sid]})
        for rec in recs:
            vals = dict(zip(rec.get('stats') or (), rec.get('vals') or ()))
            for key in rec.get('lines') or ():
                said = itemstats.write_line(
                    self.cat, key, [vals.get(s) or (0, 0) for s in key.split()], lang, own=True,
                    say=lambda _n, lo, hi: '%g(%g-%g)' % (min(lo, hi, key=abs), lo, hi) if lo != hi else '%g' % lo)
                if said is None:
                    return None
                own.append(said[0] + ' (implicit)')
        secs = [['Класс предмета: %s' % cls, 'Редкость: Обычный', name]]
        if lines:
            secs.append(lines)
        secs.append(['Уровень предмета: %d' % ilvl])
        if own:
            secs.append(own)
        item = itemcopy.parse('\n--------\n'.join('\n'.join(s) for s in secs) + '\n')
        if item is None:
            return None
        itemcopy.identify(self.cat, item)
        # база известна и без текста: название, а то и весь текст бывают у двух баз одни
        return item if basepick.of_item(self.cat, item) is base else itemcopy.on_base(self.cat, item, base)

    # --- планка ------------------------------------------------------------------------------------------------------

    def worn_of(self, key):
        """Надетое на месте key — в мире расчёта (после средств «Нужд», если мир такой)."""
        return self.world.get(key) or (self.d.worn.get(key) or {}).get('item')

    def bar(self, slot, key, item):
        """Планка предмета: лучшее из надетого и чистой базы того же вида после её верных шагов. {item — предмет планки
        (None — слот пуст и чистой базы нет), what — worn | clean | none, worn, clean}."""
        sign = (slot, key, sig(item))
        if sign in self._bar:
            return self._bar[sign]
        worn = self.worn_of(key)
        same = worn is not None and herostats.signature(worn) == herostats.signature(item)
        base = None
        if item and item.get('rarity') != 'normal':
            base = self.sure(slot, key, self.clean(item))[0]
        out = {'worn': worn, 'clean': base, 'item': worn, 'what': 'worn' if worn is not None else 'none'}
        if base is not None and not same:
            if worn is None or self.versus(slot, key, base, worn) == 'better':
                out.update(item=base, what='clean')
        self._bar[sign] = out
        return out

    def versus(self, slot, key, new, ref, direct=False, parent=None):
        """Ответ сравнения new против ref (ref None — слот пуст: лучше всё, что даёт хоть что-то). direct — прямое
        сравнение, без ответа «при одной защите баз» (задание 16, правило 4)."""
        if ref is not None and self._plain():
            return self._quick(slot, key, new, ref, direct)[2] or 'same'
        sign = (slot, key, sig(new), sig(ref) if ref is not None else None) + (('direct',) if direct else ())
        if sign not in self._vs:
            self._judge(sign, slot, key, new, ref, direct, parent)
        return self._vs[sign]

    def clearly(self, slot, key, new, ref, direct=False, parent=None):
        """Задание 44, А: «явно лучше» — new против ref «лучше» по сравнению И выигрыш по всем строкам сравнения (кроме
        группы «если остальное равно») не меньше herostats.MIXED × потери; решивший порог автора (строка cls floor) — без
        счёта; стат «решают по порядку» — своей долей, как остальные (clear_of). Из того же сравнения, что versus."""
        if ref is not None and self._plain():
            return self._quick(slot, key, new, ref, direct)[3]
        sign = (slot, key, sig(new), sig(ref) if ref is not None else None) + (('direct',) if direct else ())
        if sign not in self._vs or sign not in self._clear:
            self._judge(sign, slot, key, new, ref, direct, parent)
        return self._clear[sign]

    def _quick(self, slot, key, new, ref, direct):
        """versus и clearly у счёта пути — по самим предметам, без подписей: (new, ref, ответ, «явно лучше»); ответ None — сравнить нельзя."""
        k = (slot, key, id(new), id(ref), direct)
        got = self._told.get(k)
        if got is None or got[0] is not new or got[1] is not ref:
            bare = self.bared(slot, key, new)
            if bare is not new:
                # ответ — тот же, что без неслышных строк; «та же вещь» — только о самом предмете
                _bare, _ref, said, clear = self._quick(slot, key, bare, ref, direct)
                said = said and ('worn' if twin(new, ref) else 'same' if said == 'worn' else said)
                clear = clear and said == 'better'
            else:
                seen = self._gauge(slot, key, direct)
                res = self._by_rows(slot, key, new, ref, direct, seen) or self.cmp(slot, key, new, ref, direct, seen=seen)
                said = res['verdict'] if res else None
                clear = said == 'better' and clear_of(res)
            got = self._told[k] = (new, ref, said, clear)
        return got

    def _gauge(self, slot, key, direct):
        """Мера окна у предмета, которого окно меряет не так, как крафт (Desk.for_found); None — мера крафта."""
        found = None if direct else getattr(self.d, 'gauge', None)
        return found if found and (found['slot'], found['key']) == (slot, key) else None

    def _judge(self, sign, slot, key, new, ref, direct, parent):
        """Одно сравнение new против ref — ответ (versus) и «явно лучше» (clearly) разом. У найденного предмета, которого окно
        меряет не так, как крафт (Desk.for_found), — сравнением окна: удача шага и всего пути — то, что окно потом назовёт
        «ЛУЧШЕ». Прямое сравнение (direct: слабее ли база той, что падает сейчас) и польза строк (gain) — мерой крафта."""
        if ref is None:
            g = self.gain(slot, key, new, None)
            self._vs[sign] = 'better' if g['cls'] else 'same'
            self._clear[sign] = self._vs[sign] == 'better'      # лучше пустого места — явно
            return
        seen = self._gauge(slot, key, direct)
        res = (self.cmp(slot, key, new, ref, direct, seen=seen) if parent is None else
               self.cmp(slot, key, new, ref, direct, parent, seen))
        self._vs[sign] = res['verdict'] if res else 'same'
        self._clear[sign] = self._vs[sign] == 'better' and clear_of(res)

    def weak_of(self, slot, key, x_sure, b):
        """Чистая база, что падает сейчас (своя и слота — после своих верных шагов), сильнее предмета после его верных
        шагов: прямым сравнением, оба — как их получит игрок, разница баз не стирается (задание 16, правило 4; правило
        редкостей — только там, где надетое сравнивается с найденным). Та база или None. b — планка предмета (bar)."""
        cleans = [c for c in (b['clean'], self.slot_clean(slot, key, named=True)) if c is not None]
        return next((c for c in cleans if self.versus(slot, key, x_sure, c, direct=True) == 'worse'), None)

    def base_weak(self, slot, key, item, x_sure, b):
        """Сама база слабее той, что падает сейчас (поправка 8 ведущей: «слабая база» — свойство базы, не строк): чистая
        база предмета после её верных шагов (у белого — он сам после них) против чистой базы слота после её верных шагов,
        прямым сравнением. Та база слота или None."""
        own = b['clean'] if b.get('clean') is not None else (x_sure if (item or {}).get('rarity') == 'normal' else None)
        c = self.slot_clean(slot, key, named=True)
        if own is None or c is None:
            return None
        return c if self.versus(slot, key, own, c, direct=True) == 'worse' else None

    def lines_weak(self, slot, key, item, x_sure, b):
        """Предмет слабее свежей базы строками, не базой (поправка 8): верная сущность даёт «лучше надетого» (sure_up), а
        сама база не слабее (base_weak). Тогда правило 4 не о нём — действует поправка 2."""
        return (self.sure_up(slot, key, item, x_sure, self.sure(slot, key, item)[1])
                and self.base_weak(slot, key, item, x_sure, b) is None)

    @staticmethod
    def plain_step(s):
        """Шаг, который на базе слабее той, что падает сейчас, у предмета в работе остаётся (задание 16, правило 4;
        поправка 1 ведущей): только дешёвые шаги на удачу (класс цены cheap: Сфера усиления, ловля Сферой превращения).
        Сущность — средство класса once: на базе, что падает сейчас, она даст больше — ни она, ни Сфера превращения перед
        ней; редкие средства (кость, Сфера царей, Сфера возвышения и дороже) — нет."""
        if s.get('act') == 'essence' or (s.get('then') or {}).get('act') == 'essence':
            return False
        return s.get('stage') == 'cheap'

    def sure_up(self, slot, key, item, x_sure, sure_steps):
        """Верный шаг — и лучше надетого (поправка 2 ведущей): у синего предмета среди верных шагов — сущность, и предмет
        после неё (x_sure: строка сущности нижним числом, жёлтый — after_essence) лучше надетого.
        Такой шаг советуется там, где ответ был бы «Продать» / «Не вкладывать»: лишние строки и то, что предмет не лучше
        своей чистой базы, ему не мешают — это улучшение сейчас. База не слабее падающей (поправка 1) — проверяет зовущий
        (weak_of). Слот пуст — нет: лучше пустого места любой предмет. Белый — нет: его планка — надетое, верный путь к
        «лучше надетого» у него и так в работе."""
        worn = self.worn_of(key)
        if (item or {}).get('rarity') != 'magic' or worn is None or not any(s.get('act') == 'essence' for s in sure_steps or ()):
            return False
        return self.clearly(slot, key, x_sure, worn)        # задание 44: сущность — только за явное улучшение

    # --- шесть мест ----------------------------------------------------------------------------------------------------

    def tier_vs(self, item, m, bar, sid):
        """Свойство m предмета против того же свойства планки по тиру (как пишет игра; у обоих T1 — по числу; у планки
        стат даёт свойство другого семейства — по числу): stronger | same | worse | absent (на планке его нет)."""
        if bar is None:
            return 'absent', None
        d = self.d
        v = d.mod_value(item, m, sid)
        t = d.mod_tier(item, m)
        fam = (m.get('fam') or '').split('|')[0]
        other, ov, ot, same_fam = None, 0, None, False
        for x in bar.get('mods') or ():
            if x.get('kind') not in ('explicit', 'implicit') or sid not in d._touched(bar, x):
                continue
            xv = d.mod_value(bar, x, sid)
            xs = bool(fam) and (x.get('fam') or '').split('|')[0] == fam
            if other is None or (xs and not same_fam) or (xs == same_fam and xv > ov):
                other, ov, ot, same_fam = x, xv, d.mod_tier(bar, x), xs
        if other is None or not ov:
            return 'absent', None
        if same_fam and t and ot and not (t == 1 and ot == 1):
            return ('stronger' if t < ot else 'same' if t == ot else 'worse'), {'tier': t, 'barTier': ot, 'v': v, 'barV': ov,
                                                                               'by': 'tier'}
        return ('stronger' if v > ov + EPS else 'same' if abs(v - ov) <= EPS else 'worse'), {'tier': t, 'barTier': ot, 'v': v,
                                                                                         'barV': ov, 'by': 'number'}

    def line_words(self, item, i):
        """Свойство i предмета, как его зовёт шаг, что его снимает: строкой на языке страницы, без пределов броска."""
        said = itemcopy.lines_on(self.cat, item, self.game.lang)
        return craftplan.RANGE.sub('', ' / '.join(map(said, item['mods'][i].get('lines') or ())))

    def places(self, slot, key, item, bar=None):
        """Шесть мест: {P: [место ×3], S: [место ×3]}; место — {state — line | free, side, text (на языке страницы), cls (порядок того, что
        герой теряет без строки), kind — rare | need | reserve | late | junk | unknown | free, vs — против планки (tier_vs),
        verdict — asset | neutral | loss, worthy — стоящая ли сторона, index}. None — мест у предмета нет."""
        if not item or item.get('rarity') not in ('normal', 'magic', 'rare') or not item.get('advanced', True):
            return None
        p = self.parts(item)
        # мест на сторону у жёлтого — место класса (craftplan.room: вещи — 3, самоцвет — 2) и строки «+1 допустимых свойств»
        room = {s: craftplan.room(self.cat, p[1] if p else None, 'rare') + ((p[2].get('more') or {}).get(s, 0) if p else 0)
                for s in SIDES}
        out = {'P': [], 'S': []}
        worn, cls = self.worn_of(key), item.get('cls_id')
        moves = self.moves(slot, cls)
        nums = herostats.order_numbers(self.d.where, self.at, slot)
        # атрибут: требование другого надетого проверяют только у надетого предмета (у находки — «не оценено»)
        away = None if worn is not None and herostats.signature(worn) == herostats.signature(item) else {}
        said = itemcopy.lines_on(self.cat, item, self.game.lang)
        for i, m in enumerate(item.get('mods') or ()):
            if m.get('kind') != 'explicit' or m.get('gen') not in ('prefix', 'suffix'):
                continue
            side = 'P' if m['gen'] == 'prefix' else 'S'
            if itemcopy.veiled(m, item.get('lang')):
                # нераскрытое очернённое свойство (задание 27): место занято, строки ещё нет — «ждёт раскрытия», не потеря
                out[side].append({'state': 'line', 'side': side, 'text': ' / '.join(map(said, m.get('lines') or ())), 'cls': 0,
                                  'kind': 'veiled', 'index': i, 'how': 'desecrated', 'vs': None, 'verdict': 'veiled',
                                  'worthy': self.worthy(slot, key, item, side)})
                continue
            touched = self.d._touched(item, m)
            # строка, что не меняет ни одного стата из списка слота, ничего ему не даёт — без сравнения
            g = self.gives(slot, key, item, i) if touched & moves else {'cls': 0, 'value': (0,), 'amount': 0.0, 'stats': []}
            # атрибут мусором не называют: держится на нём требование другого надетого — «нужное», иначе «не оценено»
            attrs = touched & set(craftdesk.ATTRS)
            rare = ([nums[s] for s in g['stats'] if s in nums and herostats.is_rare(self.d.where, s, slot)]
                    if g['cls'] == 1 else [])
            kind = ('unknown' if not touched else self.d._attr_kind(key, item, m, attrs, away) if attrs else 'junk') if not g['cls'] else (
                'rare' if rare else ORDER[g['cls']] if g['cls'] in (2, 3) else 'need')
            place = {'state': 'line', 'side': side, 'text': ' / '.join(map(said, m.get('lines') or ())), 'cls': g['cls'], 'kind': kind,
                     'index': i, 'how': m.get('how'), 'worthy': self.worthy(slot, key, item, side)}
            if rare:
                place['n'] = min(rare)          # номер стата в «решают по порядку» (на странице — вместо «редкий»)
            if g['cls']:
                sid = self.line_stat(slot, g['stats'], touched, cls)
                place['vs'], place['tiers'] = self.tier_vs(item, m, bar, sid)
                place['stat'] = sid
                part = weapondmg.part_in(self.cat, sid, touched)
                if part != sid:         # урон оружия: строку зовут её свойством, число — её (craftdesk.place_words)
                    place['word'], place['wordV'] = part, self.d.mod_value(item, m, part)
                place['verdict'] = 'loss' if place['vs'] == 'worse' else 'neutral' if place['vs'] == 'same' else 'asset'
            else:
                # атрибут, на котором держится требование другого надетого, — нужное место, не потеря
                place['vs'] = None
                place['verdict'] = 'loss' if place['worthy'] and kind != 'need' else 'neutral'
            out[side].append(place)
        for side in SIDES:
            free = room[side] - len(out[side])
            for _ in range(max(0, free)):
                out[side].append({'state': 'free', 'side': side, 'kind': 'free', 'verdict': 'free',
                                  'worthy': self.worthy(slot, key, item, side)})
        return out

    # --- шаги ------------------------------------------------------------------------------------------------------

    def aim(self, slot, key, item, side, bar_item, in_work, min_lvl=0, sure_after=None, host=None, act=None):
        """Цель шага на удачу на стороне side: предмет в работе — все строки порядка (1–3), что могут туда лечь; база —
        строки, с которыми предмет (после своих верных шагов sure_after) станет лучше планки; host — надетое после его
        верного шага: «улучшение против улучшения» и у шага на удачу (задание 29, host_aim; act — bone | exalt).
        [(запись, исход)]. У счёта пути (brief) ответ — раз на состояние: цель стороны спрашивают и шаг каждой стороны, и шаг на обе."""
        if sure_after is not None or not self.brief:
            return self._aim(slot, key, item, side, bar_item, in_work, min_lvl, sure_after, host, act)
        # предмету в работе планка и host цели не меняют
        sign = ('aim', slot, key, sig(item), side, min_lvl, act == 'bone', in_work or (sig(bar_item), sig(host)))
        if sign not in self._side:
            self._side[sign] = self._aim(slot, key, item, side, bar_item, in_work, min_lvl, None, host, act)
        return self._side[sign]

    def _aim(self, slot, key, item, side, bar_item, in_work, min_lvl, sure_after, host, act):
        """aim без памяти."""
        # строки кости — из части страницы, откуда очернение даёт варианты (craftplan.reveal_part: у вещей — обычный
        # набор, у самоцвета — его очернённые свойства)
        p = self.parts(item)
        part = craftplan.reveal_part(p[1]) if act == 'bone' and p else 'normal'
        if in_work:
            # задание 16, правило 2: и у предмета в работе цель — строка, что на этом предмете нижним числом ступени
            # «На столе» не мусор и не лишнее (польза серединой ступени ещё не значит пользы при любом броске)
            return [(rec, g) for rec, g in self.side_lines(slot, key, item, side, min_lvl, part)
                    if g['cls'] and not self.junk_low(slot, key, item, rec)]
        # задание 44, Б.4: цель редкого шага находки (host) — строки, с которыми предмет ЯВНО лучше планки
        lines = [(rec, self.line(slot, key, item, rec))
                 for rec in self.lifting(slot, key, item, side, bar_item, sure_after, min_lvl, clear=host is not None,
                                         part=part)]
        got = self.keep_aim(slot, key, item, lines)         # поправка 5: только исходы, после которых не «Продать»
        return self.host_aim(slot, key, item, got, host, act) if host is not None else got

    def host_aim(self, slot, key, item, aim, host, act=None):
        """Задание 29, пункт 5 — «улучшение против улучшения» и у шага на удачу найденного предмета: строка L цели остаётся,
        только если предмет с ней (нижним числом ступени) лучше планки — надетого после его верного шага (host) с той же
        L, когда он может её принять (место на её стороне свободно — синему надетому места жёлтого; группа не занята; для
        кости — он не очернён), иначе — его самого. Так шаг остаётся, только когда предмет — лучшее место для средства, чем
        надетое. [(запись, исход)]"""
        p = self.parts(host)
        free = (craftplan.free_of(self.cat, p[1], 'rare', p[2]) if p and host.get('rarity') in ('magic', 'rare')
                else {s: 0 for s in SIDES})
        out, bare = [], self.bared(slot, key, item)
        for rec, g in aim:
            bar = host
            if p:
                st = p[2]
                if (free[rec['side']] > 0 and not (st['taken'] & set(rec.get('fams') or ()))
                        and not (act == 'bone' and st['desecrated'])):
                    hosted = self.put(host, rec, None, low=True)
                    bar = hosted if hosted is not None else host
            new = self.put(bare, rec, None, low=True)
            if new is not None and self.clearly(slot, key, new, bar):       # задание 44, Б.4
                out.append((rec, g))
        return out

    def families(self, item, side, min_lvl=0, part='normal'):
        """Строки стороны side, что идут в стат этапа и герою по уровню, — по свойствам, ступени от слабой к сильной: [[запись]]. part — часть
        страницы весов (pool)."""
        p = self.parts(item)
        if not p:
            return []
        k = ('fams', id(p[1]), self.ilvl_of(p[0]), side, p[2]['taken'], min_lvl, part, item.get('cls_id'), self.asks(item))
        got = self._moots.get(k)
        if got is None or got[0] is not p[1]:
            groups = {}
            for rec in self.pool(item, side, min_lvl, part):
                if {x[0] for x in rec.get('st') or ()} & self.reach_on(item.get('cls_id')) and not self.early(item, rec):
                    groups.setdefault((tuple(rec.get('fams') or ()), tuple(x[0] for x in rec.get('st') or ())), []).append(rec)
            got = self._moots[k] = (p[1], [sorted(recs, key=lambda m: [((lo or 0) + (hi or 0)) / 2.0 for _s, lo, hi in m.get('st') or ()])
                                           for recs in groups.values()])
        return got[1]

    def out_of_reach(self, slot, key, item, bar_item, need):
        """Заведомо ли у жёлтого item ни у кости, ни у Сферы возвышения шанс верхней ступени цели не дойдёт до need (редкий шаг находки, лёгкий
        режим Desk._dear: цель — «явно лучше» планки bar_item, host — она же). Оценка сверху: цель шага — часть строк подъёма (lifting),
        верхняя ступень цели — строки одной полосы (band), а на обе стороны шанс не больше лучшей из двух. Строки подъёма берут по
        частям — все, что идут в стат; свойства, чья старшая ступень годна; годные ступени; их полосы — и дальше не считают, как только
        ясно. False — может и дойти: ответ — у самих шагов."""
        p = self.parts(item)
        if not p or item.get('corrupted') or p[0]['rarity'] != 'rare':
            return False
        thing, page, st = p
        cat, taken, ilvl = self.cat, st['taken'], self.ilvl_of(thing)
        free = craftplan.free_of(cat, page, 'rare', st)
        open_sides = [s for s in SIDES if free[s] > 0]
        grades = self.senior('exalt', ilvl=ilvl)
        ways = [('exalt', 'normal', lvl) for lvl in sorted({self.keep_senior(page, ilvl, taken, grades, g)[1] for g in grades}, reverse=True)]
        kind, bone, _name, lvl = self.bone_pick(thing, page, st)
        if bone:
            if any(s['certain'] for s in self._liege_steps(slot, key, item, page, st, free, bar_item, False, kind, bone, ilvl, open_sides, bar_item)):
                return False
            ways.append(('bone', craftplan.reveal_part(page), lvl))
        return not any(self._may_reach(slot, key, item, s, bar_item, need, page, ilvl, taken, *way) for way in ways for s in open_sides)

    def _may_reach(self, slot, key, item, side, bar_item, need, page, ilvl, taken, act, part, lvl):
        """out_of_reach одного средства (act, ступени не ниже lvl) на одной стороне: может ли шанс дойти до need."""
        def odds(recs):
            ids = frozenset(rec['id'] for rec in recs)
            k = ('odds', act, id(page), ilvl, side, taken, lvl, ids)
            got = self._moots.get(k)
            if got is None or got[0] is not page:
                pred = lambda m: m['id'] in ids         # noqa: E731
                got = self._moots[k] = (page, craftplan.reveal(self.cat, page, ilvl, side, taken, pred, lvl, 0) if act == 'bone' else
                                        craftplan.chance(craftplan.pool(page, ilvl, side, taken, lvl), pred))
            return got[1]
        fams = self.families(item, side, lvl, part)
        if odds([rec for recs in fams for rec in recs]) < need:
            return False
        bare = self.bared(slot, key, item)

        def lifts(rec):
            new = self.put(bare, rec, low=True)
            return new is not None and self.clearly(slot, key, new, bar_item)
        if odds([rec for recs in fams if lifts(recs[-1]) for rec in recs]) < need:
            return False
        aim = self.lifting(slot, key, item, side, bar_item, None, lvl, clear=True, part=part)
        if odds(aim) < need:
            return False
        bands = {}
        for rec in aim:
            bands.setdefault(self.band(self.line(slot, key, item, rec)), []).append(rec)
        return any(odds(recs) >= need for recs in bands.values())

    def bone_pick(self, thing, page, st):
        """Кость, которую кладут на предмет: (род, запись правил, название, порог уровня свойства) — старшая годная из падающих. На предмете
        уже есть очернённое свойство, рода нет или ни одна не падает — (None, None, None, 0)."""
        kind, bone = (None, None) if st['desecrated'] else self.bone_of(thing)
        if not bone:
            return None, None, None, 0
        ilvl, limits = self.ilvl_of(thing), self.rule.get('boneLimits') or {}
        grades = []
        if not limits.get('gnawedMaxItem') or ilvl <= limits['gnawedMaxItem']:
            grades.append((bone.get('gnawed'), 0))
        grades += [(bone.get('preserved'), 0), (bone.get('ancient'), limits.get('ancientMinMod') or 0)]
        grades = [(n, lvl) for n, lvl in grades if n and self.d.falls(n)]
        if not grades:
            return None, None, None, 0
        return (kind, bone) + tuple(self.keep_senior(page, ilvl, st['taken'], grades, grades[-1]))

    def lifting(self, slot, key, item, side, bar_item, after=None, min_lvl=0, first=False, clear=False, part='normal'):
        """Строки стороны side, с которыми предмет (после верной сущности after) станет лучше планки, — то же, что aim у
        базы (строка сама что-то даёт и предмет с ней лучше планки), но у свойства ступень сильнее не хуже слабее
        (больше того же стата): у каждого свойства ищется самая слабая годная ступень — делением пополам. first — есть
        ли хоть одна (старшая ступень свойства годна). clear — «явно лучше» (задание 44: цель редкого шага находки). [запись]."""
        groups = self.families(item, side, min_lvl, part)

        # предмет без строки (после той же сущности) — родитель сравнений строк подъёма (cmp parent)
        bare = self.bared(slot, key, item)
        base = (self.after_essence(bare, after) or bare) if after is not None else bare

        def ok(rec):
            # нижним числом броска ступени: цель «от N» должна держаться при любом броске (поправка 1 ведущей, 01.12)
            new = self.put(bare, rec, low=True)
            if new is not None and after is not None:
                new = self.after_essence(new, after) or new
            better = (self.clearly(slot, key, new, bar_item, parent=base) if clear and new is not None else
                      new is not None and self.versus(slot, key, new, bar_item, parent=base) == 'better')
            return new is not None and better and bool((self.line(slot, key, item, rec) or {}).get('cls'))
        out = []
        for recs in groups:
            if not ok(recs[-1]):
                continue                # старшая не годна — свойство не годно
            if first:
                return recs[-1:]
            lo, hi = 0, len(recs) - 1
            while lo < hi:
                mid = (lo + hi) // 2
                if ok(recs[mid]):
                    hi = mid
                else:
                    lo = mid + 1
            out += recs[lo:]
        return out

    def stands(self, slot, key, item, bar):
        """Статы, которые на предмете уже стоят не слабее планки (место против планки: сильнее, то же или на планке
        его нет)."""
        out = set()
        for _i, m, _side, g, sid, touched in self.line_places(slot, key, item):
            if g['cls'] and self.tier_vs(item, m, bar, sid)[0] in ('stronger', 'same', 'absent'):
                out.add(sid)
        return out

    def line_places(self, slot, key, item):
        """Строки предмета на местах — то, что о каждой считает places до сравнения с планкой: [(номер, свойство, сторона,
        исход gain без него, стат — по важности на слоте или None, статы, что строка трогает)]. Пусто — мест у предмета
        нет."""
        if not item or item.get('rarity') not in ('normal', 'magic', 'rare') or not item.get('advanced', True):
            return []
        cls = item.get('cls_id')
        moves, out = self.moves(slot, cls), []
        for i, m in enumerate(item.get('mods') or ()):
            if m.get('kind') != 'explicit' or m.get('gen') not in ('prefix', 'suffix'):
                continue
            touched = self.d._touched(item, m)
            # строка, что не меняет ни одного стата из списка слота, ничего ему не даёт — без сравнения
            g = self.gives(slot, key, item, i) if touched & moves else {'cls': 0, 'value': (0,), 'amount': 0.0, 'stats': []}
            sid = self.line_stat(slot, g['stats'], touched, cls) if g['cls'] else None
            out.append((i, m, 'P' if m['gen'] == 'prefix' else 'S', g, sid, touched))
        return out

    def loses(self, slot, key, item, bar):
        """Есть ли у предмета место-потеря (places: verdict loss) — то же правило мест, без остального: строка с
        пользой слабее той же на планке; строка без пользы на стоящей стороне, кроме «нужного» атрибута. «Стоящая ли
        сторона» — только у строки без пользы (ответ исходу шага — поправка 5 ведущей, заход 2)."""
        worn = self.worn_of(key)
        away = None if worn is not None and herostats.signature(worn) == herostats.signature(item) else {}
        for _i, m, side, g, sid, touched in self.line_places(slot, key, item):
            if g['cls']:
                if self.tier_vs(item, m, bar, sid)[0] == 'worse':
                    return True
                continue
            if itemcopy.veiled(m, item.get('lang')):
                continue            # нераскрытое очернённое свойство (задание 27) — не потеря: ждёт раскрытия
            attrs = touched & set(craftdesk.ATTRS)
            kind = 'unknown' if not touched else self.d._attr_kind(key, item, m, attrs, away) if attrs else 'junk'
            if kind != 'need' and self.worthy(slot, key, item, side):
                return True
        return False

    def base_aim(self, slot, key, item, bar, sides, min_lvl=0):
        """Цель дешёвого шага у базы без потерь (правило автора, задание 2, Б.3): строки на свободное стоящее место
        СИЛЬНЕЕ планки по тиру (у разных семейств и у обоих T1 — по числу) или которых на планке нет; статы, что уже
        стоят не слабее, — нет; планка — чистая база: её сущность цель не закрывает (мерят по белой). По классу: редкий
        стат слота (один, первый по списку) → класс 1 → запас → отменяемое. {сторона: [(запись, исход)]} или {}."""
        b = self.bar(slot, key, item)
        if b['what'] == 'clean' and bar is b['item']:
            bar = self.clean(item)
        have = self.stands(slot, key, item, bar)
        want, cls = self.want_of(slot), item.get('cls_id')
        found = []
        for side in sides:
            if not self.worthy(slot, key, item, side):
                continue
            for rec, g in self.side_lines(slot, key, item, side, min_lvl):
                if not g['cls'] or g.get('new') is None:
                    continue
                new = g['new']
                sid = self.line_stat(slot, g['stats'], self.d._touched(new, new['mods'][-1]), cls)
                vs, _t = self.tier_vs(new, new['mods'][-1], bar, sid)
                if vs in ('stronger', 'absent') and sid not in have:
                    found.append((side, rec, g, self.by_slot(slot, g['stats'])[0]))     # стат, ради которого строка
        # по классу важности (раздел 10, поправка 2): редкий стат слота → класс 1 → запас → отменяемое; шанс — любая
        rare = [x for x in found if x[2]['cls'] == 1 and herostats.is_rare(self.d.where, x[3], slot)]
        top = next((s for s in want if any(x[3] == s for x in rare)), None)
        rare = [x for x in rare if x[3] == top]
        # у плана со списками класс 1 — по месту в списке слота (задание 10): «складываются» раньше «если остальное равно»
        bands = sorted({(x[2]['cls'], x[2].get('tier') or 0 if self.lists else 0) for x in found})
        for group in [rare] + [[x for x in found if (x[2]['cls'], x[2].get('tier') or 0 if self.lists else 0) == b]
                               for b in bands]:
            if group:
                out = {}
                for side, rec, g, _sid in group:
                    out.setdefault(side, []).append((rec, g))
                return out
        return {}

    @staticmethod
    def band(g):
        """Ступень исхода для порядка шагов и строк цели: (класс, место в списке слота того, что решило — tier)."""
        return g['cls'], g.get('tier') or 0

    def _top(self, aim):
        """Лучший класс цели и доля веса его строк (для порядка шагов: шанс × прибавка). У плана со списками внутри
        класса — место в списке слота: строки верхнего места. (класс, прибавка, место)."""
        if not aim:
            return None, 0.0, 0
        top = min(self.band(g) for _r, g in aim)
        vals = [g.get('amount') or 0.0 for _r, g in aim if self.band(g) == top]
        w = [rec['w'] for rec, g in aim if self.band(g) == top]
        mean = sum(v * x for v, x in zip(vals, w)) / float(sum(w)) if sum(w) else 0.0
        return top[0], mean, top[1]

    def senior(self, fam_name, min_room=True, ilvl=None):
        """Ступени средства (правила grades) по порядку, младшая первой: [(название, порог)] — те, что герою падают;
        старшая — последняя. ilvl — уровень предмета: ступень с порогом выше него не годится (задание 45: игра отказывает —
        «уровень предмета слишком маленький», наблюдение автора 05.12)."""
        return [(n, lvl) for n, lvl in (self.rule.get('grades') or {}).get(fam_name) or ()
                if self.d.falls(n) and (ilvl is None or lvl <= ilvl)]

    def keep_senior(self, page, ilvl, taken, grades, chosen, floors=lambda g: (g[1],)):
        """Ступень шага: chosen — или младшая из grades, что на этом предмете даёт тот же набор строк при своих
        порогах (floors; у ловли их два): тот же результат — старшую берегут (задание 6; раздел 10, поправка 9)."""
        def pools(g):
            return tuple(frozenset(m['id'] for m in craftplan.pool(page, ilvl, None, taken, lv)) for lv in floors(g))
        want = pools(chosen)
        for g in grades:
            if g == chosen:
                return chosen
            if pools(g) == want:
                return g
        return chosen

    def catch_pairs(self, ilvl=None):
        """Ступени ловли на белой базе — пары (Сфера превращения, Сфера усиления) одной ступени, обе падают; младшая
        первой. ilvl — уровень предмета: пара с порогом выше него не годится (задание 45)."""
        grades = self.rule.get('grades') or {}
        return [(t, a) for t, a in zip(grades.get('transmute') or (), grades.get('augment') or ())
                if self.d.falls(t[0]) and self.d.falls(a[0]) and (ilvl is None or max(t[1], a[1]) <= ilvl)]

    def steps(self, slot, key, item, bar_item, in_work, *args, **kw):
        """Шаги предмета (_steps); у страницы, чьи веса — оценка (самоцветы, классы без весов poe2db: craftplan.guessed),
        каждый шаг — с пометкой est: его шанс — оценка (решение автора 2026-12-07, «Да, с пометкой»; слово —
        craftdesk.estimated)."""
        out = self._steps(slot, key, item, bar_item, in_work, *args, **kw)
        p = self.parts(item) if out else None
        if p and craftplan.guessed(p[1]):
            for s in out:
                if s.get('act') != 'emotion':
                    s['est'] = True     # у эмоции est свой: какая из нескольких строк встанет (_emotion_steps)
        return out

    def _steps(self, slot, key, item, bar_item, in_work, first=False, host=None, split=False, worn=False, floor=None,
               raw=False):
        """Шаги, которые к предмету применимы сейчас, со своей целью и шансом: [{act, stage — cheap | once | dear, side,
        tool, p, aim — [(запись, исход)], top — лучший класс цели, mean — средняя прибавка его строк, sure}]. Стадии —
        по редкости (STAGES), внутри — все годные. Цели шагов на удачу у предмета не в работе и Сферы усиления у синего
        в работе — только исходы, после которых ответ не «Продать» (keep_aim, поправка 5 ведущей; у жёлтого в работе исход
        со строкой не слабее его самого — в работе и он). first — есть ли хоть один шаг: до первого (sells). host — надетое
        после его верного шага: цели шагов жёлтого на удачу — «улучшение против улучшения» (задание 29, host_aim). split —
        Сфера возвышения по шагу на сторону с предзнаменованием стороны, как до задания 43 (К1(43): находке, когда шаг на
        обе стороны не проходит порог редкого шага). worn — предмет надет (задание 45, Б: Сфера усиления синему — не на
        сторону его редкого шага после верного). floor — задание 34, шаг 2 (лёгкий режим Desk._dear, жёлтый не в
        работе): только кость и Сфера возвышения — то, что берёт редкий шаг находки (порог floor он ставит сам). raw —
        шаг синего в работе для модуля пути, без отсева keep_aim (_raw_magic); у белого и жёлтого ничего не меняет."""
        p = self.parts(item)
        if not p or item.get('corrupted'):
            return []
        thing, page, st = p
        rarity = thing['rarity']
        ilvl = self.ilvl_of(thing)
        free = craftplan.free_of(self.cat, page, rarity, st)
        out = []
        ess = self.essence(slot, key, item) if rarity in ('normal', 'magic') else None
        after = ess[0] if ess and not in_work else None
        open_sides = [s for s in SIDES if free[s] > 0]
        t_ok = ([(n, lv) for n, lv in self.senior('transmute', ilvl=ilvl) if craftplan.pool(page, ilvl, None, frozenset(), lv)]
                if rarity == 'normal' and in_work and ess else [])
        # белый в работе: Сфера превращения и сущность — верные шаги подряд; отвечает предмет после обоих (задание 16,
        # правило 2) — он и есть предмет после верных шагов (sure)
        if rarity == 'normal' and in_work and ess and t_ok and not self.sells(slot, key, self.sure(slot, key, item)[0]):
            # белый, после верных шагов лучше планки: Сфера превращения — синий, потом его сущность наверняка (then)
            t_name = t_ok[-1][0]
            out.append({'act': 'transmute', 'stage': price_of(self.rule, 'transmute'), 'side': None, 'tool': [t_name],
                        'p': 1.0, 'aim': [], 'top': ess[1]['cls'], 'tier': ess[1].get('tier') or 0,
                        'mean': ess[1].get('amount') or 0.0, 'sure': True,
                        'then': {'act': 'essence', 'stage': price_of(self.rule, 'essence'), 'side': ess[0]['side'],
                                 'tool': [ess[0]['essence']], 'p': 1.0, 'aim': [ess], 'top': ess[1]['cls'],
                                 'tier': ess[1].get('tier') or 0,
                                 'mean': ess[1].get('amount') or 0.0, 'sure': True, 'rec': ess[0],
                                 'later': self.essence_later(item, ess[0])}})
        elif rarity == 'normal':
            # ловля: Сфера превращения, легло на другую сторону — Сфера усиления (старшие ступени, что падают)
            pairs = self.catch_pairs(ilvl)

            def caught(pair):
                (t_name, t_lvl), (a_name, a_lvl) = self.keep_senior(page, ilvl, frozenset(), pairs, pair,
                                                                    lambda g: (g[0][1], g[1][1]))
                # цель — что эти ступени могут дать (у базы — место сильнее планки); старшая пара с шансом больше нуля
                if in_work:
                    aims = {s: self.aim(slot, key, item, s, bar_item, True, min(t_lvl, a_lvl)) for s in SIDES}
                else:
                    got = self.base_aim(slot, key, item, bar_item, SIDES, min(t_lvl, a_lvl))
                    aims = {s: got.get(s) or [] for s in SIDES}
                # поправка 5 ведущей (заход 2): цели ловли — только строки, после поимки которых ответ не «Продать»; не
                # осталось ни одной — у младших пар средств (ступени не выше) их нет тем более: дальше не перебираем
                had = any(aims[s] for s in SIDES)
                if not in_work:
                    aims = {s: self.keep_aim(slot, key, item, aims[s], first) for s in SIDES}
                if had and not any(aims[s] for s in SIDES):
                    return False
                ids = {rec['id'] for s in SIDES for rec, _g in aims[s]}
                hit = lambda m: m['id'] in ids          # noqa: E731
                # по сторонам — одна формула с «Слотами» (craftplan.catch_both, поправка 9 ведущей)
                p = craftplan.catch_both(page, ilvl, hit, t_lvl, a_lvl, lambda m: self.early(item, m))[1] if ids else 0.0
                if p <= EPS:
                    return None
                aim = aims['P'] + aims['S']
                top, mean, tier = self._top(aim)
                return {'act': 'catch', 'stage': price_of(self.rule, 'transmute'), 'side': None,
                        'tool': [t_name, a_name], 'p': p, 'aim': aim, 'top': top, 'tier': tier, 'mean': mean,
                        'sure': False,
                        'lvl': min(t_lvl, a_lvl)}
            got = self.by_grade(item, pairs, caught)
            if got:
                out.append(got)
        if rarity == 'magic' and in_work and raw:
            return self._raw_magic(slot, key, item, ess, bar_item, page, st, free, ilvl)
        if rarity == 'magic':
            sure_steps = self._magic_sure(slot, key, item, ess, bar_item, in_work)
            if first and sure_steps:
                return sure_steps           # шаг есть: сущность или Сфера царей — дешевле, чем цели Сферы усиления
            augs = self.senior('augment', ilvl=ilvl)
            # задание 45, Б: надетому синему Сфера усиления — не на сторону, в которую целит его редкий шаг после верного
            dear_side = self._dear_side(slot, key, item, sure_steps, bar_item) if worn and in_work and sure_steps else None
            for s in SIDES:
                if free[s] <= 0 or s == dear_side:
                    continue

                def added(grade, s=s):
                    a_name, a_lvl = self.keep_senior(page, ilvl, st['taken'], augs, grade)
                    base = {} if in_work else self.base_aim(slot, key, item, bar_item, open_sides, a_lvl)
                    aim = self.aim(slot, key, item, s, bar_item, True, a_lvl) if in_work else (base.get(s) or [])
                    if aim:
                        # поправка 5 ведущей: и у синего в работе — исход шага получает от того же ответа не «Продать»
                        aim = self.keep_aim(slot, key, item, aim, first)
                        if not aim:
                            return False    # цели отсеяны (поправка 5): у младших ступеней их нет тем более
                    return self._augment(page, ilvl, st, s, a_name, a_lvl, aim)
                got = self.by_grade(item, augs, added)
                if got:
                    out.append(got)
                    if first:
                        return out
            out += [] if first else sure_steps
        if rarity == 'rare' and floor is not None and not in_work and not first:
            # задание 34, шаг 2 (лёгкий режим, Desk._dear): раскрытие и снятие редкому шагу находки не нужны — _dear
            # их не берёт; кость и Сфера возвышения — как у полного (по сторонам, split, спрашивают одну Сферу возвышения)
            out += [] if split else self._bone_steps(slot, key, item, thing, page, st, free, bar_item, in_work, host)
            out += self._exalt_steps(slot, key, item, thing, page, st, free, bar_item, in_work, host, split)
            return out
        if rarity == 'rare':
            # нераскрытое очернённое свойство (задание 27): кость уже брошена — следующий шаг раскрыть его
            out += self._reveal_steps(slot, key, item, bar_item, in_work, host)
            if first and out:
                return out
            out += self._bone_steps(slot, key, item, thing, page, st, free, bar_item, in_work, host)
            if first and out:
                return out
            out += self._exalt_steps(slot, key, item, thing, page, st, free, bar_item, in_work, host, split)
            if first and out:
                return out
            out += self._clear_steps(slot, key, item, bar_item, in_work)
            if first and out:
                return out
            # жидкая эмоция — у самоцвета (страница весов: crafted), у вещей частей нет: шагов нет
            out += self._emotion_steps(slot, key, item, thing, page, st, bar_item, in_work)
        return out

    def _augment(self, page, ilvl, st, s, a_name, a_lvl, aim):
        """Шаг Сферой усиления a_name (порог ступени a_lvl) на сторону s синего с целью aim. None — шанса нет."""
        ids = {rec['id'] for rec, _g in aim}
        p = craftplan.chance(craftplan.pool(page, ilvl, s, st['taken'], a_lvl), lambda m: m['id'] in ids) if ids else 0.0
        if p <= EPS:
            return None
        top, mean, tier = self._top(aim)
        return {'act': 'augment', 'stage': price_of(self.rule, 'augment'), 'side': s, 'tool': [a_name],
                'p': p, 'aim': aim, 'top': top, 'tier': tier, 'mean': mean, 'sure': False, 'lvl': a_lvl}

    def _raw_magic(self, slot, key, item, ess, bar_item, page, st, free, ilvl):
        """Шаг синего в работе для модуля пути (steps raw — решение ведущей 05.12, вариант «а»; интерфейс третьей сессии):
        без отсева keep_aim — его ответ окна о пути не знает, и синий с одной-двумя строками против сильного надетого
        шагов иначе не получал бы. Свободное место на стороне, куда ложится цель (aim), — Сфера усиления на неё: цели —
        все строки целей стороны, ступень и шанс — как без raw (keep_senior по senior('augment')); такой стороны нет —
        лучшая сущность (essence: её строка идёт в стат этапа и что-то даёт) без проверки «выше планки» и без sells после
        неё; сущности нет — Сфера царей, когда она падает и у жёлтого после неё есть цель хоть на одной стороне. Шаги —
        те же поля, что без raw. [шаг] или []."""
        out = []
        augs = self.senior('augment', ilvl=ilvl)
        for s in SIDES:
            if free[s] <= 0:
                continue

            def added(grade, s=s):
                a_name, a_lvl = self.keep_senior(page, ilvl, st['taken'], augs, grade)
                return self._augment(page, ilvl, st, s, a_name, a_lvl, self.aim(slot, key, item, s, bar_item, True, a_lvl))
            got = self.by_grade(item, augs, added)
            if got:
                out.append(got)
        if out:
            return out
        if ess:
            rec, g = ess
            return [{'act': 'essence', 'stage': price_of(self.rule, 'essence'), 'side': rec['side'],
                     'tool': [rec['essence']], 'p': 1.0, 'aim': [(rec, g)], 'top': g['cls'], 'tier': g.get('tier') or 0,
                     'mean': g.get('amount') or 0.0, 'sure': True, 'rec': rec, 'later': self.essence_later(item, rec)}]
        regal = (self.rule.get('items') or {}).get('regal')
        if self.d.falls(regal) and any(self.aim(slot, key, dict(item, rarity='rare'), s, bar_item, True) for s in SIDES):
            return [{'act': 'regal', 'stage': price_of(self.rule, 'regal'), 'side': None, 'tool': [regal], 'p': 1.0,
                     'aim': [], 'top': None, 'mean': 0, 'sure': True}]
        return []

    def _dear_side(self, slot, key, item, sure_steps, bar_item):
        """Задание 45, Б: сторона редкого шага синего после его верного шага (сущность — предмет после неё нижним числом;
        Сфера царей — жёлтый): кость или Сфера возвышения, что выбрало бы ядро предмету в работе. None — такого шага нет или
        у него нет стороны (кости герою ещё не падают, у шага цели на обеих сторонах)."""
        s0 = sure_steps[0]
        after = self.after_essence(item, s0['rec']) if s0['act'] == 'essence' else dict(item, rarity='rare')
        if after is None:
            return None
        got = self.pick([s for s in self.steps(slot, key, after, bar_item, True)
                         if s['act'] in ('bone', 'exalt') and not s.get('reveal')], 'rare')
        side = (got or {}).get('side')
        return side if side in SIDES else None

    def _magic_sure(self, slot, key, item, ess, bar_item, in_work):
        """Верные шаги синего: его сущность, если она поднимает его выше планки (или за ней есть строка подъёма); иначе
        Сфера царей, когда за ней есть шаг с целью. [шаг] или []."""
        out = []
        if ess:
            rec, g = ess
            lift = in_work or self.versus(slot, key, g['new'], bar_item) == 'better' or self._can_lift(
                slot, key, g['new'], bar_item)
            # и только если предмету после сущности (нижнее число, жёлтый) тот же ответ не «Продать» (задание 16, правило 2)
            if lift and not self.sells(slot, key, g['new']):
                out.append({'act': 'essence', 'stage': price_of(self.rule, 'essence'), 'side': rec['side'],
                            'tool': [rec['essence']], 'p': 1.0, 'aim': [(rec, g)], 'top': g['cls'],
                            'tier': g.get('tier') or 0,
                            'mean': g.get('amount') or 0.0, 'sure': True, 'rec': rec,
                            'later': self.essence_later(item, rec)})
        elif self.d.falls((self.rule.get('items') or {}).get('regal')):
            # Сфера царей — только когда ни одна сущность полезной строки не даёт и за ней есть шаг с целью
            regal = self.turn(item, 'rare', False)
            if (any(self.aim(slot, key, regal, s, bar_item, True) for s in SIDES) if in_work
                    else self._can_lift(slot, key, item, bar_item)):
                out.append({'act': 'regal', 'stage': price_of(self.rule, 'regal'), 'side': None,
                            'tool': [(self.rule.get('items') or {}).get('regal')], 'p': 1.0, 'aim': [], 'top': None,
                            'mean': 0, 'sure': True})
        return out

    def _clear_steps(self, slot, key, item, bar_item, in_work):
        """Очернённый мусор на стоящей стороне снимают наверняка — Предзнаменование света + Сфера отмены — и
        кость снова ложится на это место: шаг clear, если у кости после снятия есть цель (её шаг — then)."""
        rule = self.rule
        light, annul = (rule.get('omens') or {}).get('light'), (rule.get('items') or {}).get('annul')
        if not (light and annul and self.d.falls(light) and self.d.falls(annul)):
            return []
        i = next((n for n, m in enumerate(item.get('mods') or ()) if m.get('how') == 'desecrated'), None)
        if i is None:
            return []
        m = item['mods'][i]
        rest = craftdesk.without(self.cat, item, i)
        if self.gain(slot, key, item, rest)['cls']:
            return []
        p = self.parts(rest)
        if not p:
            return []
        thing, page, st = p
        free = craftplan.free_of(self.cat, page, 'rare', st)
        bones = self._bone_steps(slot, key, rest, thing, page, st, free, bar_item, in_work)
        if not bones:
            return []
        # у плана со списками — лучший порядком шагов (место в списке слота раньше «шанс × прибавка»)
        best = self.detail(dict(min(bones, key=self.rank_key) if self.lists else
                                max(bones, key=lambda b: b['p'] * (b['mean'] or 0.0))), slot, key, rest)
        return [{'act': 'clear', 'stage': price_of(rule, 'clear'), 'side': 'P' if m.get('gen') == 'prefix' else 'S',
                 'tool': [light, annul], 'p': best['p'], 'aim': [], 'top': best['top'], 'tier': best.get('tier') or 0,
                 'mean': best['mean'], 'sure': True,
                 'remove': self.line_words(item, i), 'then': best}]

    def emotions_of(self, page, st):
        """Жидкие эмоции жёлтого самоцвета (страница весов: crafted — ремесленные строки эмоций на этой базе), что герою
        падают: {эмоция: [запись]}; у эмоции несколько строк — какая встанет, решает случай (Алмаз: одна из трёх видов,
        правило jewels.rules.emotions.diamond; «усиление» и «+1» — префикс или суффикс). Ремесленное на предмете уже есть —
        пусто: что тогда сделает эмоция, не известно (на предмете одно ремесленное — GGG, 0.5.0)."""
        out = {}
        if st['crafted']:
            return out
        for x in (page or {}).get('crafted') or ():
            if x.get('emotion') and self.d.falls(x['emotion']):
                out.setdefault(x['emotion'], []).append(x)
        return out

    def emotion_outcomes(self, item, page, st, lines):
        """Исходы эмоции со строками lines (emotions_of) на жёлтом предмете item: [(доля, строка, номер уходящего свойства,
        предмет после)] — строка эмоции встаёт ВМЕСТО одного свойства («Removes a random modifier and Augments a Rare Basic
        Jewel with a new guaranteed Crafted modifier»); строки эмоции — поровну. Какое свойство уходит, известно, только
        когда сторона строки занята целиком: одно из свойств этой стороны, поровну (руководства игроков; jewels.rules,
        кусок 3 работы «Самоцветы»). None — исход хоть одной строки не известен (на её стороне свободное место; её группа
        уже занята на предмете) — шага нет. Предмет после — строка эмоции нижним числом, ремесленная, жёлтый."""
        free = craftplan.free_of(self.cat, page, 'rare', st)
        out = []
        for rec in lines:
            s = rec.get('side')
            if s not in SIDES or free[s] > 0 or st['taken'] & set(rec.get('fams') or ()):
                return None
            gen = 'prefix' if s == 'P' else 'suffix'
            gone = [i for i, m in enumerate(item.get('mods') or ())
                    if m.get('kind') == 'explicit' and m.get('gen') == gen]
            if not gone:
                return None
            for i in gone:
                rest = craftdesk.without(self.cat, item, i)
                new = craftdesk.with_rec(self.cat, rest, rec, 'crafted', low=True)
                if new is None:
                    return None
                out.append((1.0 / len(lines) / len(gone), rec, i, dict(new, rarity='rare', advanced=True)))
        return out

    def _emotion_steps(self, slot, key, item, thing, page, st, bar_item, in_work):
        """Жидкая эмоция на жёлтый самоцвет (кусок 3 работы «Самоцветы»): исходы — emotion_outcomes; удача — исход ЯВНО
        лучше (clearly: эмоция — редкое средство, правило «достойной базы», задание 44): у предмета в работе — его самого, у
        находки — планки. Шанс — доля удачных исходов (поровну: какое свойство уходит; у нескольких строк эмоции — ещё и
        какая встанет: est — оценка); все исходы удачны — шаг верный (sure). Цель шага — строки эмоции с удачными исходами
        (aim: [(запись, исход gain)]), by — по классам цели, new — лучший удачный исход (путь «дальше»). [шаг]"""
        if thing.get('rarity') != 'rare' or not (page or {}).get('crafted'):
            return []
        ref = item if in_work else bar_item
        out = []
        for name, lines in self.emotions_of(page, st).items():
            if not {x[0] for rec in lines for x in rec.get('st') or ()} & self.reach:
                continue                    # строки эмоции ни в один стат списка не идут — пользы нет
            outs = self.emotion_outcomes(item, page, st, lines)
            if not outs:
                continue
            wins, p = [], 0.0
            for k, rec, i, new in outs:
                if ref is None or self.clearly(slot, key, new, ref):
                    g = dict(self.gain(slot, key, new, item))
                    g['new'] = new
                    wins.append((k, rec, i, new, g))
                    p += k
            if p <= EPS or not wins:
                continue
            top = min(self.band(w[4]) for w in wins if w[4]['cls']) if any(w[4]['cls'] for w in wins) else (0, 0)
            band = [w for w in wins if self.band(w[4]) == top]
            mean = sum(w[0] * (w[4].get('amount') or 0.0) for w in band) / sum(w[0] for w in band)
            best = max(band, key=lambda w: (w[4].get('amount') or 0.0, -w[2]))
            by = {}
            for k, rec, i, new, g in wins:
                c = self.band(g)
                stats, q = by.get(c, (set(), 0.0))
                by[c] = (stats | set(g['stats']), q + k)
            sure = p >= 1.0 - EPS
            if not sure:
                continue        # эмоция на удачу — не шаг: редкое средство на удачу не советуется (решение автора 2026-12-07)
            out.append({'act': 'emotion', 'stage': price_of(self.rule, 'emotion'), 'side': best[1]['side'],
                        'tool': [name], 'p': 1.0 if sure else p, 'aim': [(rec, g) for _k, rec, _i, _n, g in band],
                        'top': top[0] or None, 'tier': top[1], 'mean': mean, 'sure': sure, 'rec': best[1],
                        'new': best[3], 'remove': [self.line_words(item, i) for i in sorted({o[2] for o in outs})],
                        'est': len(lines) > 1,
                        'by': [(c[0], self.by_slot(slot, sorted(stats)), q, c[1]) for c, (stats, q) in sorted(by.items())],
                        'pTop': by[top][1] if top in by else p})
        return out

    def outcome(self, item, rec):
        """Предмет, каким он выйдет из шага на удачу с целью rec: к нынешнему добавлена одна эта строка, каждое её число —
        нижнее в ступени, больше ничего (белый становится синим). None — строку не написать."""
        new = self.put(item, rec, low=True)
        if new is None:
            return None
        # исход шага игрок копирует подробной копией (Ctrl+Alt+C): стороны строк известны — места и потери считаются
        # (белую без своих строк могли скопировать простой копией)
        return self.turn(new, 'magic' if new.get('rarity') == 'normal' else new.get('rarity'))

    def sells(self, slot, key, x):
        """Ответ окна на не надетый предмет x — «Продать» (поправка 5 ведущей, заход 2). Тот же ответ, что _answer: шапка
        «ЛУЧШЕ» — блок не спрашивает; в работе — нет; слабее чистой базы слота, что падает сейчас, — да; потери — да;
        иначе — да, если шага нет (шаги — до первого). Кэш — на состояние."""
        sign = ('sells', slot, key, sig(x))
        if sign not in self._goes:
            self._goes[sign] = self._sells(slot, key, x)
        return self._goes[sign]

    def _sells(self, slot, key, x):
        p = self.parts(x) if x and not x.get('corrupted') and x.get('rarity') in ('normal', 'magic', 'rare') else None
        if not p:
            return False
        worn = self.worn_of(key)
        if worn is not None and herostats.signature(worn) == herostats.signature(x):
            return False
        if self.versus(slot, key, x, worn) == 'better':
            return False                        # шапка «ЛУЧШЕ»: «оставить или продать» не спрашивают
        x_sure = self.sure(slot, key, x)[0]
        b = self.bar(slot, key, x)
        bar_item = b['item']
        if self.versus(slot, key, x_sure, bar_item) == 'better':
            # в работе; на базе слабее той, что падает сейчас, — «Не вкладывать», когда шаги есть, а дешёвого шага на
            # удачу среди них нет (задание 16, правило 4; поправка 1 ведущей — только когда слабее сама база, поправка 8)
            if self.weak_of(slot, key, x_sure, b) is None or self.lines_weak(slot, key, x, x_sure, b):
                return False
            st = self.steps(slot, key, x, bar_item, True)
            return bool(st) and not any(self.plain_step(s) for s in st)
        # синий без свободного места: шаги у него — только верные (сущность, Сфера царей), их проверка — первой: нет шага
        # — «Продать» при любых словах «слабее» и потерях (ответ тот же, счёт меньше)
        thing, page, st = p
        full = thing['rarity'] == 'magic' and all(n <= 0 for n in craftplan.free_of(self.cat, page, 'magic', st).values())
        if full and not self.steps(slot, key, x, bar_item, False, first=True):
            # шага нет: «Продать», кроме верного шага к «лучше надетого» на базе не слабее падающей (поправки 2 и 8)
            if not self.sure_up(slot, key, x, x_sure, self.sure(slot, key, x)[1]):
                return True
            return self.weak_of(slot, key, x_sure, b) is not None and self.base_weak(slot, key, x, x_sure, b) is not None
        if self.weak_of(slot, key, x_sure, b) is not None:
            # слабее чистой базы слота, что падает сейчас; кроме предмета, которого слабее делают строки (поправка 8)
            return not self.lines_weak(slot, key, x, x_sure, b)
        if self.loses(slot, key, x, bar_item) or (not full and not self.steps(slot, key, x, bar_item, False, first=True)):
            # потери или шага нет: «Продать», кроме верного шага к «лучше надетого» (поправка 2 ведущей)
            return not self.sure_up(slot, key, x, x_sure, self.sure(slot, key, x)[1])
        return False

    def junk_sides(self, slot, key, x):
        """Задание 32, Б: стороны, где у предмета мусорная строка — место-потеря без пользы на стоящей стороне (places
        без планки: verdict loss; строку с пользой без планки потерей не назвать). Места — как у копии с развёрнутыми
        свойствами (advanced): у предмета, собранного программой (with_rec), иначе их нет вовсе; у строки без стороны места
        нет — и мусора тоже. frozenset — пустой, если мусора нет."""
        y = x if x.get('advanced', True) else dict(x, advanced=True)
        return frozenset(side for side, places in (self.places(slot, key, y, None) or {}).items()
                         for pl in places if pl.get('verdict') == 'loss')

    def keep_aim(self, slot, key, item, aim, first=False):
        """Цели шага на удачу (поправка 5 ведущей, заход 2): только строки, с которыми предмет, каким он выйдет из этого
        шага (outcome), получает от ответа окна не «Продать». У свойства — ступени от самой
        слабой годной (keep_tiers). first — есть ли хоть одна: старшие ступени свойств, лучшие по мере первыми, до первой
        годной. [(запись, исход)]."""
        if not aim:
            return []

        def test(rec):
            x = self.outcome(item, rec)
            return x is None or (not self.junk_aim(slot, key, x) and not self.sells(slot, key, x))
        groups = {}
        for rec, g in aim:
            groups.setdefault((tuple(rec.get('fams') or ()), tuple(x[0] for x in rec.get('st') or ())), []).append((rec, g))
        if first:
            val = lambda x: [((lo or 0) + (hi or 0)) / 2.0 for _s, lo, hi in x[0].get('st') or ()]     # noqa: E731
            heads = [max(lines, key=val) for lines in groups.values()]
            heads.sort(key=lambda x: ((self.band(x[1]) if x[1].get('cls') else (9, 0)), -(x[1].get('amount') or 0.0)))
            return next(([h] for h in heads if test(h[0])), [])
        out = []
        for lines in groups.values():
            out += self.keep_tiers(lines, test)
        return out

    def junk_low(self, slot, key, item, rec):
        """Строка rec, пойманная на item нижним числом ступени (исход шага на удачу, outcome), — на столе «мусор» или
        «лишнее» (junk_aim)."""
        bare = self.bared(slot, key, item)
        y = self.outcome(bare, rec) if bare is not item else None
        if y is not None and self.d._touched(y, y['mods'][-1]) & self.moves(slot, y.get('cls_id')) and self.gives(slot, key, y, len(y['mods']) - 1)['cls']:
            return False                    # с пользой — не мусор: сам предмет с ней собирать незачем
        x = self.outcome(item, rec)
        return x is not None and self.junk_aim(slot, key, x)

    def junk_aim(self, slot, key, x):
        sign = ('junk', slot, key, sig(x))
        if sign not in self._goes:
            self._goes[sign] = self._junk_aim(slot, key, x)
        return self._goes[sign]

    def _junk_aim(self, slot, key, x):
        """Пойманная строка исхода шага (последняя в mods) на столе — «мусор» или «лишнее» (задание 16, правило 2; то же
        правило мест, что places): без пользы на этом предмете (нижнее число ступени) и трогает статы таблицы — мусор; без
        пользы на стоящей стороне — потеря «лишнее», кроме атрибута, на котором держится требование надетого."""
        mods = x.get('mods') or ()
        if not mods or mods[-1].get('kind') != 'explicit' or mods[-1].get('gen') not in ('prefix', 'suffix'):
            return False
        i, m = len(mods) - 1, mods[-1]
        side = 'P' if m['gen'] == 'prefix' else 'S'
        touched = self.d._touched(x, m)
        if touched & self.moves(slot, x.get('cls_id')) and self.gives(slot, key, x, i)['cls']:
            return False
        attrs = touched & set(craftdesk.ATTRS)
        worn = self.worn_of(key)
        away = None if worn is not None and herostats.signature(worn) == herostats.signature(x) else {}
        kind = 'unknown' if not touched else self.d._attr_kind(key, x, m, attrs, away) if attrs else 'junk'
        return kind == 'junk' or (kind != 'need' and self.worthy(slot, key, x, side))

    @staticmethod
    def keep_tiers(lines, test):
        """Строки одного свойства цели [(запись, исход)] — ступени, с которыми путь продолжается (test(запись)): младшая
        годна — все (так у большинства свойств: одна проверка); старшая не годна — ни одной; иначе — от самой слабой
        годной, делением пополам (сильнее годной — не хуже). Порядок строк — прежний."""
        val = lambda x: [((lo or 0) + (hi or 0)) / 2.0 for _s, lo, hi in x[0].get('st') or ()]     # noqa: E731
        order = sorted(lines, key=val)
        if test(order[0][0]):
            return list(lines)
        if len(order) == 1 or not test(order[-1][0]):
            return []
        lo, hi = 1, len(order) - 1              # order[lo - 1] не годна, order[hi] годна
        while lo < hi:
            mid = (lo + hi) // 2
            if test(order[mid][0]):
                hi = mid
            else:
                lo = mid + 1
        keep = {id(x) for x in order[lo:]}
        return [x for x in lines if id(x) in keep]

    def _can_lift(self, slot, key, item, bar_item):
        """Есть ли у предмета сторона со свободным местом, где строка поднимет его выше планки (шаг к такому итогу): до
        первой такой строки — старшие ступени первыми."""
        rare = self.turn(item, 'rare', False)
        p = self.parts(rare)
        free = craftplan.free_of(self.cat, p[1], 'rare', p[2]) if p else {}
        return bool(p) and any(free[s] > 0 and self.lifting(slot, key, rare, s, bar_item, first=True) for s in SIDES)

    def _bone_steps(self, slot, key, item, thing, page, st, free, bar_item, in_work, host=None):
        """Кость (очернение) на сторону со свободным местом, одна на предмет: старшая годная из падающих;
        предзнаменование стороны — когда другая не полна; отголоски Бездны — второй набор. Вариантов три, на стороне с
        владыками — два обычных."""
        rule, cat = self.rule, self.cat
        kind, bone, b_name, b_lvl = self.bone_pick(thing, page, st)
        if not bone:
            return []
        ilvl = self.ilvl_of(thing)
        omens = rule.get('omens') or {}
        echo = omens.get('echoes') if self.d.falls(omens.get('echoes')) else None
        open_sides = [s for s in SIDES if free[s] > 0]
        out, spread = [], []
        aims = {s: self.aim(slot, key, item, s, bar_item, in_work, b_lvl, host=host, act='bone') for s in open_sides}
        for s in open_sides:
            ids = {rec['id'] for rec, _g in aims[s]}
            pred = lambda m, ids=ids: m['id'] in ids          # noqa: E731
            other = craftplan.other_side(s)
            need = craftplan.side_omen(cat, 'bone', s, free.get(other, 0))
            omen = need if need and self.d.falls(need) else None
            if need and not omen:
                # предзнаменования стороны нет (не падает): сторону выбирает случай — доля стороны × шанс на ней, цель
                # обеих сторон одним шагом
                k = craftplan.side_share(page, ilvl, s, st['taken'], b_lvl, open_sides)
                spread.append((s, k, pred, aims[s]))
                continue
            if not ids:
                # обычным строкам здесь лечь нечему: на броне (ребро) польза — строка владыки среди трёх вариантов
                # (задание 11, правка 2) — шаг обычной костью, шанс неизвестен
                liege = self._liege_bone(slot, key, item, page, st, s, b_name, omen, bar_item, in_work, kind, ilvl, b_lvl)
                if liege:
                    out.append(liege)
                continue
            p1 = craftplan.reveal(cat, page, ilvl, s, st['taken'], pred, b_lvl, 0)
            p2 = craftplan.reveal(cat, page, ilvl, s, st['taken'], pred, b_lvl, 1) if echo else None
            if p1 <= EPS:
                continue
            top, mean, tier = self._top(aims[s])
            out.append({'act': 'bone', 'stage': price_of(rule, 'bone'), 'side': s, 'tool': [b_name, omen], 'echo': echo,
                        'p': p1, 'p2': p2, 'aim': aims[s], 'top': top, 'tier': tier, 'mean': mean, 'sure': False,
                        'atleast': craftplan.reveal_draws(cat, page, ilvl, s)[1], 'lvl': b_lvl})
        if spread:
            p1 = sum(k * craftplan.reveal(cat, page, ilvl, s, st['taken'], pred, b_lvl, 0) for s, k, pred, _a in spread)
            p2 = sum(k * craftplan.reveal(cat, page, ilvl, s, st['taken'], pred, b_lvl, 1) for s, k, pred, _a in spread) if echo else None
            aim = [x for _s, _k, _p, a in spread for x in a]
            if p1 > EPS:
                top, mean, tier = self._top(aim)
                out.append({'act': 'bone', 'stage': price_of(rule, 'bone'), 'side': None, 'tool': [b_name], 'echo': echo,
                            'p': p1, 'p2': p2, 'aim': aim, 'top': top, 'tier': tier, 'mean': mean, 'sure': False,
                            'atleast': any(craftplan.reveal_draws(cat, page, ilvl, s)[1] for s, _k, _p, _a in spread),
                            'lvl': b_lvl})
        # предзнаменование владыки сужает варианты до его строк (задание 11, пункт 6)
        out += self._liege_steps(slot, key, item, page, st, free, bar_item, in_work, kind, bone, ilvl, open_sides, host)
        return out

    def _reveal_steps(self, slot, key, item, bar_item, in_work, host=None):
        """Раскрытие нераскрытого очернённого свойства (задание 27): кость брошена, строка «Очернённый префикс /
        суффикс» ждёт выбора из трёх вариантов у Колодца душ. Шаг — тот же шаг кости этой стороны на предмете без
        нераскрытой строки: ступень кости (по ней порог уровня свойства) — как выбрал бы шаг кости, цель aim — та же,
        шанс craftplan.reveal этой стороны (сторона известна — без доли стороны), отголоски Бездны — второй набор, если
        предзнаменование падает; на стороне со свойствами владык — «не меньше»; обычным строкам лечь нечему, а мера ценит
        строку владыки — шанс неизвестен (как _liege_bone; предзнаменование владыки действует при броске кости — у
        раскрытия его нет). Шаг — act bone с пометкой reveal (index — место строки), средство — место игры. [шаг] или []."""
        i, side = veiled_at(item)
        if i is None:
            return []
        rule, cat = self.rule, self.cat
        rest = craftdesk.without(cat, item, i)
        p = self.parts(rest)
        if not p:
            return []
        thing, page, st = p
        kind, bone = self.bone_of(thing)
        if not bone:
            return []
        ilvl = self.ilvl_of(thing)
        limits = rule.get('boneLimits') or {}
        grades = []
        if not limits.get('gnawedMaxItem') or ilvl <= limits['gnawedMaxItem']:
            grades.append((bone.get('gnawed'), 0))
        grades += [(bone.get('preserved'), 0), (bone.get('ancient'), limits.get('ancientMinMod') or 0)]
        # кость брошена: ступень — та, что выбрал бы шаг кости из падающих (не падает ни одна — из всех)
        grades = [(n, lvl) for n, lvl in grades if n and self.d.falls(n)] or [(n, lvl) for n, lvl in grades if n]
        if not grades:
            return []
        _b_name, b_lvl = self.keep_senior(page, ilvl, st['taken'], grades, grades[-1])
        omens = rule.get('omens') or {}
        echo = omens.get('echoes') if self.d.falls(omens.get('echoes')) else None
        well = self.game.ui('well')[1]
        step = {'act': 'bone', 'reveal': True, 'index': i, 'stage': price_of(rule, 'bone'), 'side': side, 'tool': [well],
                'sure': False, 'lvl': b_lvl}
        aim = self.aim(slot, key, rest, side, bar_item, in_work, b_lvl, host=host, act='bone')
        ids = {rec['id'] for rec, _g in aim}
        if not ids:
            # обычным строкам лечь нечему: польза — строка владыки среди вариантов, весов у них нет — шанс неизвестен
            lord = self.lord_aim(slot, key, rest, craftplan.lord_lines(page, ilvl, side, None, st['taken']), bar_item, in_work)
            if not lord:
                return []
            top = min(self.band(g) for _r, g in lord)
            mean = max(g.get('amount') or 0.0 for _r, g in lord if self.band(g) == top)
            return [dict(step, echo=None, p=0.0, p2=None, aim=lord, top=top[0], tier=top[1], mean=mean, liege=True,
                         unknown=True)]
        pred = lambda m: m['id'] in ids          # noqa: E731
        p1 = craftplan.reveal(cat, page, ilvl, side, st['taken'], pred, b_lvl, 0)
        if p1 <= EPS:
            return []
        p2 = craftplan.reveal(cat, page, ilvl, side, st['taken'], pred, b_lvl, 1) if echo else None
        top, mean, tier = self._top(aim)
        return [dict(step, echo=echo, p=p1, p2=p2, aim=aim, top=top, tier=tier, mean=mean,
                     atleast=craftplan.reveal_draws(cat, page, ilvl, side)[1])]

    def reveal_step(self, slot, key, item, bar_item, in_work):
        """Шаг раскрытия нераскрытого очернённого свойства (_reveal_steps) с известным шансом больше нуля — первый шаг
        найденного жёлтого (задание 29, К3 ведущей: кость уже в предмете — цель без host; порога нет — шаг бесплатный) и
        предмета в работе у «оставить» (Desk.keep_first). Только строки владык (шанс неизвестен) — не шаг. Шаг или None."""
        if veiled_at(item)[0] is None:
            return None
        return next((s for s in self._reveal_steps(slot, key, item, bar_item, in_work)
                     if not s.get('unknown') and (s.get('p') or 0.0) > EPS), None)

    def bone_of(self, thing):
        """Кость для класса предмета (правила bones): (род — jaw | rib | collar, запись) или (None, None)."""
        cls = (self.game.base_of(thing) or {}).get('class')
        return next(((k, b) for k, b in (self.rule.get('bones') or {}).items() if cls in (b.get('classes') or ())), (None, None))

    def _liege_steps(self, slot, key, item, page, st, free, bar_item, in_work, kind, bone, ilvl, open_sides, host=None):
        """Кость с предзнаменованием владыки (задание 11, пункт 6): все варианты раскрытия — строки этого владыки на стороне
        кости (liegeOmens: lords). Только челюсть и ключица (liegeOmens: bones), кость — Сохранившаяся (строки владык — от
        65-го уровня предмета, порог Древней лишний); когда свободна и другая сторона — с предзнаменованием стороны. Шаг —
        когда среди строк владыки на стороне есть стат списка слота (lord_aim). Строк со свободной группой не больше, чем
        вариантов (reveal), — вариантами будут все: шанс 100% (certain); больше — весов нет, «шанс неизвестен» (unknown):
        такой шаг не встаёт выше шага с известным шансом (rank_key, pick). Предзнаменование — только то, что падает там,
        где ходит герой."""
        rule, cat = self.rule, self.cat
        lo = rule.get('liegeOmens') or {}
        b_name = bone.get('preserved')
        if kind not in (lo.get('bones') or ()) or not b_name or not self.d.falls(b_name):
            return []
        draws = rule.get('reveal') or 3
        out = []
        for o_name in lo.get('names') or ():
            lord = (lo.get('lords') or {}).get(o_name)
            if not lord or not self.d.falls(o_name):
                continue
            for s in open_sides:
                lines = craftplan.lord_lines(page, ilvl, s, lord, st['taken'])
                if not lines:
                    continue
                need = craftplan.side_omen(cat, 'bone', s, free.get(craftplan.other_side(s), 0))
                omen = need if need and self.d.falls(need) else None
                if need and not omen:
                    continue            # сторону выбрал бы случай, а весов у строк владык нет
                aim = self.lord_aim(slot, key, item, lines, bar_item, in_work)
                if aim and host is not None:
                    # задание 33, В: «улучшение против улучшения» и у шага владыки найденного предмета (host_aim)
                    aim = self.host_aim(slot, key, item, aim, host, 'bone')
                if not aim:
                    continue
                known = len(lines) <= draws
                top = min(self.band(g) for _r, g in aim)
                # вариантами будут все строки: игрок берёт лучшую — прибавка верхней ступени цели без весов
                mean = max(g.get('amount') or 0.0 for _r, g in aim if self.band(g) == top)
                out.append({'act': 'bone', 'stage': price_of(rule, 'bone'), 'side': s, 'tool': [b_name, omen, o_name],
                            'echo': None, 'p': 1.0 if known else 0.0, 'p2': None, 'aim': aim, 'top': top[0], 'tier': top[1],
                            'mean': mean, 'sure': False, 'lvl': 0, 'lord': lord, 'certain': known, 'unknown': not known})
        return out

    def _liege_bone(self, slot, key, item, page, st, s, b_name, omen, bar_item, in_work, kind, ilvl, b_lvl):
        """Кость без предзнаменования владыки на сторону s, где обычным строкам лечь нечему, а мера ценит строку владыки
        (задание 11, правка 2): один из трёх вариантов раскрытия — строка владыки, весов у них нет — «шанс неизвестен»,
        шаг последний в стадии (rank_key, pick). Только где предзнаменований владык нет (ребро: броня); на челюсти и
        ключице — шаг с предзнаменованием (_liege_steps) или «Пока нечем» (liege_wait). None — такой строки нет."""
        if kind in ((self.rule.get('liegeOmens') or {}).get('bones') or ()):
            return None
        aim = self.lord_aim(slot, key, item, craftplan.lord_lines(page, ilvl, s, None, st['taken']), bar_item, in_work)
        if not aim:
            return None
        top = min(self.band(g) for _r, g in aim)
        mean = max(g.get('amount') or 0.0 for _r, g in aim if self.band(g) == top)
        return {'act': 'bone', 'stage': price_of(self.rule, 'bone'), 'side': s, 'tool': [b_name, omen], 'echo': None,
                'p': 0.0, 'p2': None, 'aim': aim, 'top': top[0], 'tier': top[1], 'mean': mean, 'sure': False, 'lvl': b_lvl,
                'liege': True, 'unknown': True}

    def liege_wait(self, slot, key, item):
        """Свободное место на стороне, где мера ценит строку владыки, а шага к ней нет, потому что средство не падает
        (задание 11, правка 2): «Пока нечем · … позже: …» — то из нужных (Сохранившаяся кость, предзнаменование стороны,
        на челюсти и ключице — предзнаменование владыки с такой строкой), что начнёт падать последним. ({name, drop},
        [стороны]) или None."""
        p = self.parts(item)
        if not p:
            return None
        thing, page, st = p
        kind, bone = self.bone_of(thing)
        if thing.get('rarity') != 'rare' or st['desecrated'] or not bone:
            return None
        lo = self.rule.get('liegeOmens') or {}
        free = craftplan.free_of(self.cat, page, 'rare', st)
        ilvl = self.ilvl_of(thing)
        sides, need = [], []
        for s in SIDES:
            if free[s] <= 0:
                continue
            aim = self.lord_aim(slot, key, item, craftplan.lord_lines(page, ilvl, s, None, st['taken']), item, True)
            if not aim:
                continue
            sides.append(s)
            need.append(bone.get('preserved'))
            if kind in (lo.get('bones') or ()):
                lords = {m.get('lord') for m, _g in aim}
                need.append(next((o for o in lo.get('names') or () if (lo.get('lords') or {}).get(o) in lords), None))
            need.append(craftplan.side_omen(self.cat, 'bone', s, free[craftplan.other_side(s)]))
        # падают с одного уровня — называется первое: предзнаменование владыки раньше предзнаменования стороны
        late = [n for n in need if n and not self.d.falls(n)]
        if not sides or not late:
            return None
        name = max(late, key=lambda n: craftplan.drop_of(self.cat, n))
        return {'name': name, 'drop': craftplan.drop_of(self.cat, name)}, sides

    def lord_aim(self, slot, key, item, lines, bar_item, in_work):
        """Цель кости с предзнаменованием владыки — строки владыки, которые мера ценит (стат списка слота): у предмета в
        работе — порядка 1–3 (как side_lines), у базы — ещё и предмет с ней лучше планки (как lifting). [(запись, исход)]"""
        out = []
        for m in lines:
            g = self.line(slot, key, item, m)
            if not g or not g['cls']:
                continue
            if not in_work:
                new = self.put(self.bared(slot, key, item), m)
                if new is None or self.versus(slot, key, new, bar_item) != 'better':
                    continue
            out.append((m, g))
        if in_work:
            return [(m, g) for m, g in out if not self.junk_low(slot, key, item, m)]     # задание 16, правило 2
        return self.keep_aim(slot, key, item, out)     # поправка 5

    def _exalt_steps(self, slot, key, item, thing, page, st, free, bar_item, in_work, host=None, split=False):
        """Сфера возвышения — старшая из падающих; на сторону, когда у другой свободной стороны цели нет и предзнаменование
        стороны падает (или другая сторона полна), иначе — куда ляжет: цель обеих сторон, шанс по весу всего набора. Задание
        43: цель на обеих свободных сторонах — один шаг (side None), без предзнаменования."""
        ilvl = self.ilvl_of(thing)
        grades = self.senior('exalt', ilvl=ilvl)          # задание 45: ступень не выше уровня предмета
        if not grades:
            return []
        open_sides = [s for s in SIDES if free[s] > 0]
        out, both = [], set()
        for s in open_sides:
            got = self._exalt_side(slot, key, item, page, st, free, bar_item, in_work, open_sides, s, grades, ilvl, host,
                                   split)
            if got and got['side'] is None:
                if got['tool'][0] in both:
                    continue            # шаг на обе стороны той же ступени — один
                both.add(got['tool'][0])
            if got:
                out.append(got)
        return out

    def _exalt_side(self, slot, key, item, page, st, free, bar_item, in_work, open_sides, s, grades, ilvl, host=None,
                    split=False):
        """Шаг Сферы возвышения на сторону s — старшей ступенью, у которой шанс на цель больше нуля. Задание 43: у другой
        свободной стороны на этой ступени тоже есть цель — шаг на обе стороны (side None) без предзнаменования стороны:
        оба места всё равно заполнят сферами, броски те же, а предзнаменование было бы потрачено. None — нет."""
        rule, cat = self.rule, self.cat
        for grade in reversed(grades):
            e_name, e_lvl = self.keep_senior(page, ilvl, st['taken'], grades, grade)
            aims = {x: self.aim(slot, key, item, x, bar_item, in_work, e_lvl, host=host, act='exalt') for x in open_sides}
            ids = {rec['id'] for rec, _g in aims[s]}
            if not ids:
                continue
            other = craftplan.other_side(s)
            if aims.get(other) and not split:
                aim = [x for side in SIDES for x in aims.get(side) or ()]
                every = {rec['id'] for rec, _g in aim}
                p = craftplan.chance(craftplan.pool(page, ilvl, None, st['taken'], e_lvl), lambda m: m['id'] in every)
                if p <= EPS:
                    continue
                top, mean, tier = self._top(aim)
                return {'act': 'exalt', 'stage': price_of(rule, 'exalt'), 'side': None, 'tool': [e_name, None], 'p': p,
                        'aim': aim, 'top': top, 'tier': tier, 'mean': mean, 'sure': False, 'lvl': e_lvl}
            need = craftplan.side_omen(cat, 'exalt', s, free.get(other, 0))
            omen = need if need and self.d.falls(need) else None
            if omen or not need:
                p = craftplan.chance(craftplan.pool(page, ilvl, s, st['taken'], e_lvl), lambda m, ids=ids: m['id'] in ids)
            else:
                every = {rec['id'] for x in open_sides for rec, _g in aims[x]}
                p = craftplan.chance(craftplan.pool(page, ilvl, None, st['taken'], e_lvl), lambda m: m['id'] in every)
            if p <= EPS:
                continue
            top, mean, tier = self._top(aims[s])
            return {'act': 'exalt', 'stage': price_of(rule, 'exalt'), 'side': s, 'tool': [e_name, omen], 'p': p,
                    'aim': aims[s], 'top': top, 'tier': tier, 'mean': mean, 'sure': False, 'lvl': e_lvl}
        return None

    def grades_of(self, act, item, thing):
        """Ступени средства шага по порядку, младшая первой: [(название, порог уровня свойства)] — все, что этому
        предмету годятся (Обглоданная кость — до уровня предмета gnawedMaxItem); падают ли — решает тот, кто читает."""
        rule = self.rule
        if act in ('augment', 'exalt', 'transmute'):
            return [(n, lvl) for n, lvl in (rule.get('grades') or {}).get(act) or ()]
        if act == 'bone':
            bone = next((b for b in (rule.get('bones') or {}).values()
                         if (self.game.base_of(thing) or {}).get('class') in (b.get('classes') or ())), None)
            if not bone:
                return []
            limits = rule.get('boneLimits') or {}
            out = [(bone.get('gnawed'), 0)] if not limits.get('gnawedMaxItem') or self.ilvl_of(thing) <= limits['gnawedMaxItem'] else []
            return [(n, lvl) for n, lvl in out + [(bone.get('preserved'), 0), (bone.get('ancient'), limits.get('ancientMinMod') or 0)] if n]
        return []

    def detail(self, s, slot, key, item):
        """Сведения шага на удачу: by — [(класс, статы, шанс)] по классам цели; p0 — без предзнаменования стороны;
        simpler — младшая ступень (и когда уже не падает); later — старшая, что ещё не падает (шанс, уровень выпадения);
        шансы — на ту же цель с теми же предзнаменованиями."""
        if s.get('sure') or not s.get('aim') or s.get('act') == 'emotion':
            return s                # у эмоции by и pTop — у шага (_emotion_steps): исходы — снятие, а не набор весов
        if s.get('lord') or s.get('liege'):
            # кость с предзнаменованием владыки: варианты — строки владыки, шанс один на все строки цели (100% или
            # неизвестен); младшей ступени и «позже» нет — кость одна, Сохранившаяся. Кость на броне ради строки владыки
            # (liege) — шанс неизвестен
            by = {}
            for rec, g in s['aim']:
                by.setdefault(self.band(g), set()).add(rec['id'])
            s['by'] = [(c[0], self.by_slot(slot, sorted({x for r, g in s['aim'] if self.band(g) == c for x in g['stats']})),
                        s['p'], c[1]) for c in sorted(by)]
            s['pTop'] = s['p']
            return s
        p = self.parts(item)
        thing, page, st = p
        ilvl = self.ilvl_of(thing)
        cat = self.cat
        if craftplan.guessed(page):
            # веса страницы — допущение «свойства вида равновероятны» (самоцветы; решение автора 2026-12-07, «Да, с
            # пометкой»): каждый шанс шага от них зависит — «оценка»
            s['est'] = True
        free = craftplan.free_of(cat, page, thing['rarity'], st)
        open_sides = [x for x in SIDES if free[x] > 0]
        side = s.get('side')
        omen = len([t for t in s['tool'] if t]) > 1 and s['act'] in ('bone', 'exalt')

        def odds(pred, lvl, with_omen=True, level=None):
            if s['act'] == 'augment':
                return craftplan.chance(craftplan.pool(page, ilvl, side, st['taken'], lvl), pred)
            if s['act'] == 'catch':
                return craftplan.catch_both(page, ilvl, pred, lvl, lvl, lambda m: self.early(item, m, level))[1]
            if s['act'] == 'exalt':
                if side and (with_omen and omen or len(open_sides) == 1):
                    return craftplan.chance(craftplan.pool(page, ilvl, side, st['taken'], lvl), pred)
                return craftplan.chance(craftplan.pool(page, ilvl, None, st['taken'], lvl), pred)
            if s['act'] == 'bone':
                sides = [side] if side else open_sides
                q = 0.0
                for x in sides:
                    # раскрытие (задание 27): сторона уже известна — без доли стороны
                    k = 1.0 if (s.get('reveal') or side and (with_omen and omen or len(open_sides) == 1)) else craftplan.side_share(
                        page, ilvl, x, st['taken'], lvl, open_sides)
                    q += k * craftplan.reveal(cat, page, ilvl, x, st['taken'], pred, lvl, 0)
                return q
            return 0.0

        lvl = s.get('lvl') or 0
        by = {}
        for rec, g in s['aim']:
            by.setdefault(self.band(g), set()).add(rec['id'])
        # по ступеням (класс, место в списке слота): (класс, статы, шанс, место)
        s['by'] = [(c[0], self.by_slot(slot, sorted({x for r, g in s['aim'] if self.band(g) == c for x in g['stats']})),
                    odds(lambda m, ids=ids: m['id'] in ids, lvl), c[1]) for c, ids in sorted(by.items())]
        if s['act'] == 'catch':
            # ловля: синий предмет держит по одному свойству на сторону, и каждая сторона получает строку по весу своего
            # набора — у каждой стороны своя верхняя ступень цели и свой шанс (задание 12, пункты 2–3)
            s['bySide'] = {}
            for x in SIDES:
                bx = {}
                for rec, g in s['aim']:
                    if rec.get('side') == x:
                        bx.setdefault(self.band(g), set()).add(rec['id'])
                if bx:
                    c = min(bx)
                    s['bySide'][x] = (c[0], self.by_slot(slot, sorted({st for r, g in s['aim'] if r.get('side') == x and
                                                                        self.band(g) == c for st in g['stats']})),
                                      odds(lambda m, ids=bx[c]: m['id'] in ids, lvl), c[1])
        every = {rec['id'] for rec, _g in s['aim']}
        hit = lambda m: m['id'] in every          # noqa: E731
        top = min(by) if by else None
        first = (lambda m: m['id'] in by[top]) if top is not None else hit
        s['pTop'] = s['by'][0][2] if s['by'] else s['p']
        if omen:
            s['p0'] = odds(first, lvl, with_omen=False)
        if s['act'] == 'bone' and s.get('echo') and side:
            s['p2'] = craftplan.reveal(cat, page, ilvl, side, st['taken'], first, lvl, 1)
        fam = self.grades_of(s['act'] if s['act'] != 'catch' else 'augment', item, thing)
        names = [n for n, _l in fam]
        tool = s['tool'][-1] if s['act'] == 'catch' else s['tool'][0]
        if tool in names:
            at = names.index(tool)
            if at > 0:
                n, lv = fam[at - 1]
                s['simpler'] = {'name': n, 'p': odds(first, lv)}
            # задание 45: ступень с порогом выше уровня предмета ему не подойдёт никогда — «позже» её нет
            up = next(((n, lv) for n, lv in fam[at + 1:] if not self.d.falls(n) and lv <= ilvl), None)
            if up:
                drop = craftplan.drop_of(cat, up[0])
                then = self.grown(item, [rec for rec, _g in s['aim'] if first(rec)], drop) or first
                s['later'] = {'name': up[0], 'p': odds(then, up[1], level=max(drop, self.d.level or 0)), 'drop': drop}
        return s

    def grown(self, item, recs, level):
        """Цель recs, когда герой дорастёт до level: у предмета со ступенями не по уровню (early) к ней прибавятся старшие
        ступени тех же свойств. Условие на запись; None — таких ступеней у предмета нет, цель та же."""
        if self.early_share(item) <= EPS:
            return None
        kind = lambda m: (tuple(m.get('fams') or ()), m.get('side'), tuple(x[0] for x in m.get('st') or ()))     # noqa: E731
        least = {}
        for m in recs:
            least[kind(m)] = min(m['lvl'], least.get(kind(m), m['lvl']))
        return lambda m: kind(m) in least and m['lvl'] >= least[kind(m)] and not self.early(item, m, max(level, self.d.level or 0))

    def after_item(self, item, s):
        """Предмет после удачного шага (для пути «дальше»): сущность и удача — их строка (у удачи — лучшая строка цели),
        Сфера превращения — синий предмет, Сфера царей — жёлтый. None — у шага нет строки."""
        if s['act'] == 'transmute':
            return dict(item, rarity='magic')
        if s['act'] == 'regal':
            return dict(item, rarity='rare')
        if s['act'] == 'emotion':
            return s.get('new')             # лучший удачный исход (_emotion_steps): ушло свойство, встала строка эмоции
        best = None
        for rec, g in s.get('aim') or ():
            if g.get('new') is not None and (best is None or self.better(g, best[1])):
                best = (rec, g)
        if best is None:
            return None
        if s['act'] == 'essence':
            return self.after_essence(item, best[0])       # каким его получит игрок (задание 16, правило 1)
        how = {'bone': 'desecrated'}.get(s['act'])
        if s.get('reveal'):
            # раскрытие (задание 27): выбранная строка встаёт на место нераскрытой
            i, _side = veiled_at(item)
            item = craftdesk.without(self.cat, item, i) if i is not None else item
        new = craftdesk.with_rec(self.cat, item, best[0], how)
        if new is not None and s['act'] in ('catch', 'augment'):
            new['rarity'] = 'magic'
        return new

    def path(self, slot, key, item, first, n=3):
        if first.get('then') and first['act'] in ('transmute', 'clear'):
            cur = self.after_item(item, first) if first['act'] == 'transmute' else None
            if first['act'] == 'clear':
                i = next((k for k, m in enumerate(item.get('mods') or ()) if m.get('how') == 'desecrated'), None)
                cur = craftdesk.without(self.cat, item, i) if i is not None else None
            return [first['then']] + (self.path(slot, key, cur, first['then'], n - 1) if cur is not None and n > 1 else [])
        return self._path(slot, key, item, first, n)

    def _path(self, slot, key, item, first, n=3):
        """Шаги дальше первого — будто каждый удался: [шаг] (не больше n). Сфера царей в конце пути не остаётся: путь
        кончается шагом с целью."""
        out, cur, s = [], item, first
        for _ in range(n):
            cur = self.after_item(cur, s) if cur is not None else None
            if cur is None:
                break
            a = self.answer(slot, key, cur)
            s = (a or {}).get('step')
            if not s:
                break
            out.append(s)
        while out and out[-1]['act'] == 'regal':
            out.pop()
        return out

    @staticmethod
    def rank_key(s):
        """Порядок шагов внутри стадии: шаг с известным шансом раньше шага, чей шанс неизвестен (задание 11, пункт 6);
        лучший класс цели и место в списке слота того, что он ловит (задание 10), потом шанс × прибавка (для порядка;
        игроку — шанс и исход)."""
        return (bool(s.get('unknown')), s['top'] if s['top'] else 9, s.get('tier') or 0, -(s['p'] * (s['mean'] or 0.0)), -s['p'])

    def pick(self, steps, rarity):
        """Шаг: первая стадия, где есть шаг (STAGES — от дешёвого к редкому), внутри — лучший по rank_key. Шаг, чей шанс
        неизвестен, — только когда шага с известным шансом нет ни в одной стадии (задание 11, пункт 6)."""
        for unknown in (False, True):
            for stage in STAGES.get(rarity) or ():
                got = sorted((s for s in steps if s['stage'] == stage and bool(s.get('unknown')) == unknown), key=self.rank_key)
                if got:
                    return got[0]
        return None

    # --- ответ ------------------------------------------------------------------------------------------------------

    def answer(self, slot, key, item):
        """Ответ о предмете — один выбор из исходов сравнений (таблица в отчёте задания 8): {kind — stop | change | next |
        done | keep | yes | no, step, bar, vs, places, losses, sure — предмет после верных шагов, steps}."""
        if not item or item.get('rarity') not in ('normal', 'magic', 'rare'):
            return None
        if item.get('corrupted'):
            return {'kind': 'stop'}
        if slot in self.d.plain:
            # свойств такому предмету не делают: обычный готов как есть (руны — своим шагом: Desk.grow_step), прочий не надеть
            worn = self.worn_of(key)
            return None if self.unfit(slot, item) else {
                'kind': 'done', 'plain': self.d.plain[slot][1], 'worn': worn is not None and herostats.signature(worn) == herostats.signature(item),
                'sure': item, 'sureSteps': [], 'bar': 'worn', 'places': None, 'losses': [], 'steps': [], 'step': None, 'inWork': True}
        sign = (slot, key, sig(item))
        if sign not in self._answers:
            self._answers[sign] = self._answer(slot, key, item)
        return self._answers[sign]

    def _answer(self, slot, key, item):
        p = self.parts(item)
        if not p:
            return None
        thing = p[0]
        worn = self.worn_of(key)
        is_worn = worn is not None and herostats.signature(worn) == herostats.signature(item)
        x_sure, sure_steps = self.sure(slot, key, item)
        out = {'worn': is_worn, 'sureSteps': sure_steps, 'sure': x_sure}
        forced = False          # поправка 8: правило 4 сняло бы предмет «Продать», а слабее его делают строки — верный шаг
        if is_worn:
            # надетый: «на замену», когда чистая база слота после верных шагов лучше него после его верных шагов
            base = self.slot_clean(slot, key)
            out['clean'] = base
            if base is not None and self.versus(slot, key, base, x_sure) == 'better':
                # места надетого — те же клетки «На столе»: что на нём стоит, видно и у предмета на замену
                out.update(kind='change', bar='clean', places=self.places(slot, key, item, None))
                return out
            bar_item, in_work, what = item, True, 'worn'
        else:
            b = self.bar(slot, key, item)
            bar_item, what = b['item'], b['what']
            vs = self.versus(slot, key, x_sure, bar_item)
            out['vs'] = vs
            in_work = vs == 'better'
            # база хуже чистой базы слота, что падает сейчас (прямым сравнением, задание 16, правило 4): не в работе —
            # синих сфер не достойна; «то же» — дальше, к ловле; в работе — ниже, у шагов
            weak = self.weak_of(slot, key, x_sure, b)
            if weak is not None and self.lines_weak(slot, key, item, x_sure, b):
                # поправка 8 ведущей: база та же или не слабее, слабее предмет делают строки, а верная сущность даёт «лучше
                # надетого» — правило 4 не о нём: не в работе — этот шаг (поправка 2), в работе — сущность не отсекается
                weak, forced = None, not in_work
                out['linesWeak'] = True     # «зачем» — «лучше надетого» (поправка 11): это проверяет шапка после шага
            if not in_work and weak is not None:
                out.update(kind='no' if thing['rarity'] == 'normal' else 'keep', bar='clean', weak=weak, losses=[])
                return out
        out['bar'] = what
        places = self.places(slot, key, item, None if is_worn else bar_item)
        losses = [pl for side in SIDES for pl in (places or {}).get(side) or () if pl.get('verdict') == 'loss']
        steps = None
        if not is_worn and not in_work and thing['rarity'] == 'magic':
            if not losses and not forced:
                steps = self.steps(slot, key, item, bar_item, False)
            if forced or ((losses or not steps) and self.sure_up(slot, key, item, x_sure, sure_steps)):
                # поправка 2 ведущей: ответ был бы «Продать» / «Не вкладывать», а верная сущность делает предмет лучше
                # надетого (база не слабее падающей) — этот шаг советуется; мерка — надетое (как у белой базы), лишние
                # строки шагу не мешают
                bar_item, in_work = worn, True
                out.update(bar='worn', sureUp=True)
                places = self.places(slot, key, item, bar_item)
                losses = [pl for side in SIDES for pl in (places or {}).get(side) or () if pl.get('verdict') == 'loss']
                steps = self._magic_sure(slot, key, item, self.essence(slot, key, item), bar_item, True)
        out['places'] = places
        rank = {sid: n for n, sid in enumerate(self.want_of(slot))}
        cls = item.get('cls_id')

        def weight(pl):
            # место со статом — по самому важному, что от него приходит (sources); без стата — по самому важному стату
            # полезной строки его стороны (строка даёт только статы, что меняет)
            if pl.get('stat'):
                return next((n for sid, n in rank.items() if pl['stat'] in self.sources(sid, cls)), len(rank))
            best = len(rank)
            for r, m in self.ranked(self.pool(item, pl['side']), slot, cls):
                if r >= best:
                    break
                g = self.line(slot, key, item, m)
                if g and g['cls']:
                    best = min([best] + [rank[x] for x in g['stats'] if x in rank])
            return best
        if len(losses) > 1:
            losses.sort(key=weight)
        out['losses'] = losses
        if not in_work and losses:
            out['kind'] = 'no' if thing['rarity'] == 'normal' else 'keep'
            return out
        if steps is None:
            steps = self.steps(slot, key, item, bar_item, in_work, worn=is_worn)
        for st in steps:
            st['base'] = not in_work
        out['steps'] = steps
        if not is_worn and in_work and weak is not None:
            # в работе, а база слабее той, что падает сейчас (задание 16, правило 4; поправка 1 ведущей): остаются только
            # дешёвые шаги на удачу; сущность и редкие средства — нет: шаги есть, а таких среди них нет — «Не вкладывать ·
            # мерка базы»
            plain = [s for s in steps if self.plain_step(s)]
            if steps and not plain:
                # причина — мерка базы, что решила (правило 5), не потеря места
                out.update(kind='no' if thing['rarity'] == 'normal' else 'keep', weak=weak, inWork=True, losses=[])
                return out
            # шаг на удачу остался: «зачем» — не верный шаг (сущность на такой базе не советуется), а что на предмете есть
            out['steps'], out['weakWork'] = plain, weak
            steps = plain
        step = self.pick(steps, thing['rarity'])
        if step is not None:
            step = self.detail(step, slot, key, item)
        out['step'] = step
        out['inWork'] = in_work
        if thing['rarity'] == 'normal':
            out['kind'] = ('next' if step['act'] == 'transmute' else 'yes') if step else 'no'
        elif step:
            out['kind'] = 'next'
        elif in_work and any(pl.get('state') == 'free' and pl.get('worthy')
                             for side in SIDES for pl in (places or {}).get(side) or ()):
            # свободное стоящее место есть — на него может лечь стат списка слота, а средства герою не падают: не «Готово»
            # (задание 10, пункт 7), а «пока нечем» — и средство, которое начнёт падать
            out['kind'], out['later'] = 'wait', self.waiting(thing['rarity'])
        else:
            # мера ценит строку владыки на свободном месте, а средство к ней не падает — тоже «пока нечем» (правка 2)
            lw = self.liege_wait(slot, key, item) if in_work else None
            if lw:
                out['kind'], out['later'], out['lichSides'] = 'wait', lw[0], lw[1]
            else:
                out['kind'] = 'done' if in_work else 'keep'
        return out

    def waiting(self, rarity):
        """Младшее средство, которое кладёт свойство на свободное место предмета этой редкости и герою ещё не падает
        (жёлтый — Сфера возвышения, синий — Сфера усиления): {name, drop — уровень выпадения} или None."""
        act = {'rare': 'exalt', 'magic': 'augment'}.get(rarity)
        for n, _lvl in (self.rule.get('grades') or {}).get(act) or ():
            if n and not self.d.falls(n):
                return {'name': n, 'drop': craftplan.drop_of(self.cat, n)}
        return None

    def slot_white(self, slot, key, named=False):
        """Белая база слота, что падает сейчас (как её ищет строка слота: лучшая по защите билда, иначе та, что
        надета, иначе первая), — одна на ответ надетому и на «Слоты». named — только у слота, чью базу называет план или
        защита. None — нет."""
        sign = (slot, key, named)
        if sign not in self._white:
            sb = self.d.slot_base(slot)
            worn = self.worn_of(key)
            base = None
            if sb and not (named and not (sb['fact'] or sb['named'])):
                base = sb['base'] if (sb['fact'] or sb['named']) else basepick.of_item(self.cat, worn) or sb['base']
            self._white[sign] = self.white(base, self.d.ilvl) if base else None
        return self._white[sign]

    def slot_clean(self, slot, key, named=False):
        """Чистая база слота (slot_white) после своих верных шагов. None — базы нет."""
        item = self.slot_white(slot, key, named)
        return self.sure(slot, key, item)[0] if item is not None else None

    # --- кандидаты -----------------------------------------------------------------------------------------------------

    def alone(self, slot, key, item):
        """Предмет после своих верных шагов, мерой от пустого слота: (предмет, исход gain против пустого слота). Сущность
        выбрана так же — герой в этом предмете."""
        x_sure, _ = self.sure(slot, key, item)
        return x_sure, self.gain(slot, key, x_sure, None)

    def rank(self, slot, key, items):
        """Кандидаты в один слот — порядок той же мерой от одной точки (слот пуст): [(номер, исход, очки к пределам)]."""
        base = self.tot(key, None)
        capped = self.capped_of(slot)
        out = []
        for n, it in enumerate(items):
            x, g = self.alone(slot, key, it)
            t = self.tot(key, x)
            pts = sum(min(t.get(s) or 0, self.caps[s]) - min(base.get(s) or 0, self.caps[s]) for s in capped)
            out.append((n, g, round(pts, 1), x))
        out.sort(key=lambda r: self.order_key(r[1]))
        return out

    def free_worthy(self, slot, key, item, white=False):
        """Сколько стоящих свободных мест у предмета (после его верных шагов): у белого Сфера превращения кладёт одно
        случайное свойство — место на стороне по весу набора (доля), так что от свободных мест вычитается доля стоящих."""
        p = self.parts(item)
        if not p:
            return 0.0
        thing, page, st = p
        free = craftplan.free_of(self.cat, page, 'rare', st)
        n = 0.0
        worth = {s: self.worthy(slot, key, item, s) for s in SIDES}
        for s in SIDES:
            if worth[s]:
                n += free[s]
        if white:
            every = craftplan.pool(page, self.ilvl_of(thing))
            total = sum(m['w'] for m in every) or 1.0
            n -= sum(m['w'] for m in every if worth.get(m['side'])) / total
        return n

    def best_pair(self, slots, items):
        """Лучшая пара для двух парных слотов (два кольца): каждый — со своей сущностью, второй — при первом на
        месте; мера — очки к пределам и счёт сравнения цепочкой, при равных — больший наименьший запас, потом больше
        стоящих свободных мест. [(i, j, очки, счёт, запас, свободные места)] лучшей первой."""
        (s1, k1), (s2, k2) = slots
        capped = list(dict.fromkeys(self.capped_of(s1) + self.capped_of(s2)))
        out = []
        free = {}
        for n, it in enumerate(items):
            x, _ = self.sure(s1, k1, it)
            free[n] = self.free_worthy(s1, k1, x, white=it.get('rarity') == 'normal')
        for i, j in itertools.permutations(range(len(items)), 2):
            a, _ = self.sure(s1, k1, items[i])
            mem = dict(self.d.worn)
            mem[k1] = {'item': a}
            saved = self.d.worn
            self.d.worn = mem
            self.d._tot = None
            self._tot, self._sure, self._gain = {}, {}, {}
            try:
                b, _ = self.sure(s2, k2, items[j])
                t = self.d.totals({k2: b})[0]
                res = herostats.compare(self.cat, self.at, s2, k2, b, {k: v for k, v in mem.items() if k != k2},
                                        self.d.extra, self.d.ilvl, self.d.lang, hero=self.d.hero, limits=self.limits,
                                        prep=self.d.prep)
            finally:
                self.d.worn = saved
                self.d._tot = None
                self._tot, self._sure, self._gain = {}, {}, {}
            base = self.d.totals({k1: None, k2: None})[0]
            pts = sum(min(t.get(s) or 0, self.caps[s]) - min(base.get(s) or 0, self.caps[s]) for s in capped)
            low = min([(t.get(s) or 0) - self.caps[s] for s in capped] or [0])
            first = self.cmp(s1, k1, a, None)
            score = ((first or {}).get('score') or 0) + ((res or {}).get('score') or 0)
            out.append((i, j, round(pts, 1), round(score, 2), round(low, 1), round(free[i] + free[j], 2)))
        out.sort(key=lambda r: (-r[2], -r[3], -r[4], -r[5]))
        return out

    # --- «Нужды» -----------------------------------------------------------------------------------------------------

    def price_d(self, r, sid):
        """Цена средства «Нужд» той же мерой: сколько статов билда без предела герой теряет (сумма долей лучшего
        аффикса с отрицательной разницей). 0 — цены нет."""
        o = r['opts'][sid]
        if not o.get('priced'):
            return 0.0
        slot = r.get('slot') or self.d.slot_of_key(r['key'])
        worn = self.worn_of(r['key'])
        new = None
        if r['kind'] == 'swap':
            c = max(o['cands'], key=lambda c: (c[1], -c[3]))
            body = self.d._rune_body(c[0], worn)
            new = craftdesk.rune_swap(self.cat, worn, r['part'], body) if body else None
        elif r['kind'] == 'new':
            # новый предмет: та же база (своё свойство — нижней границей броска) или база слота белой; с сущностью
            like = self.new_like(slot, r['key'])
            ess = (o.get('ess') or (None, None, None, None))[3]
            if like is not None and ess is not None:
                new = craftdesk.with_rec(self.cat, like, ess, 'crafted')
        if new is None or worn is None:
            return 0.0
        # сравнение меряет без вставок, а цена замены руны — с ними: вставки здесь читаются как обычные строки
        res = self.cmp(slot, r['key'], self.with_inserts(new), self.with_inserts(worn))
        want = self.want_of(slot)
        return round(-sum(ln.get('d') or 0 for ln in (res or {}).get('lines') or ()
                          if ln.get('id') in want and ln.get('id') not in self.caps and (ln.get('d') or 0) < 0), 3)

    def new_like(self, slot, key):
        """Новый предмет слота «Нужд» до сущности: та же база, что надета (своё свойство — нижней границей броска), иначе
        база слота белой. None — нет."""
        d = self.d
        like, _same, _span = d.like_for_like(self.worn_of(key), slot)
        if like is None:
            sb = d.slot_base(slot)
            like = self.white(sb['base'], d.ilvl) if sb and sb.get('base') else None
        return like

    def need_item(self, r, sid):
        """Предмет места средства r после средства нужде sid: руна в гнездо, руна на место руны (сильнейшая), сущность на
        синий, новый предмет с сущностью. None — не собрать."""
        d, o = self.d, r['opts'][sid]
        worn = r.get('item') or self.worn_of(r['key'])
        if r['kind'] == 'new':
            like = self.new_like(r.get('slot') or d.slot_of_key(r['key']), r['key'])
            ess = (o.get('ess') or (None, None, None, None))[3]
            return d.essenced(like, ess) if like is not None and ess is not None else None
        if worn is None or not o.get('cands'):
            return None
        c = max(o['cands'], key=lambda c: (c[1], -c[3])) if r['kind'] == 'swap' else d.senior(o['cands'])
        if r['kind'] == 'essence':
            return d.essenced(worn, d._erec.get((id(worn), c[0])))
        body = d._rune_body(c[0], worn)
        return craftdesk.rune_swap(self.cat, worn, r.get('part') if r['kind'] == 'swap' else None, body) if body else None

    @staticmethod
    def with_inserts(item):
        """Тот же предмет, где вставки в гнёздах — обычные строки (их вклад в собственное число предмета остаётся): так
        сравнение видит, что стоит в гнёздах."""
        new = copy.deepcopy(item)
        for m in new.get('mods') or ():
            if m.get('kind') == 'rune':
                m['kind'] = 'explicit'
        return new

    def grow_rune(self, item):
        """Встанет ли в гнездо этого предмета руна стата билда без предела (энергощит): какая-нибудь вставка, что герою
        падает и предмету годится, поднимает такой стат героя. Тогда гнездо нужно росту, а не нужде с низшим приоритетом."""
        key = next((k for k, w in self.d.worn.items() if (w or {}).get('item') is item), None)
        grow = [s for s in self.want_of(self.d.slot_of_key(key)) if s not in self.caps and s not in self.late] if key else []
        if key is None or not grow:
            return False
        sign = ('grow_rune', key, sig(item))
        if sign not in self._side:
            self._side[sign] = self._grow_rune(item, key, grow)
        return self._side[sign]

    def _grow_rune(self, item, key, grow):
        t0 = self.tot(key, item)
        for a in (self.cat.get('augments') or {}).values():
            # задание 38, 2а: только вставки, что падают в зонах и без ограничения числа (Desk.insert_falls)
            if a.get('type') not in ('Rune', 'SoulCore') or not a.get('name') or not self.d.insert_falls(a['name']):
                continue
            new = self.d.with_rune(item, a['name'])
            if new is not None:
                t1 = self.tot(key, new)
                if any((t1.get(s) or 0) > (t0.get(s) or 0) + EPS for s in grow):
                    return True
        return False

    def split(self, res, lacks, allowed=None):
        """Раздача надёжных средств нуждам lacks — точный перебор (средству — одна нужда или никакая). Порядок
        раскладов: больше закрыто целиком → у закрытых меньше потеря билда (price_d) → меньше гнёзд → меньше средств;
        потом незакрываемые подтягивают остатки без цены. Средство с ценой — только закрытой нужде; потерю другого стата с
        пределом покрывает только его запас и бросок своего свойства новой базы. allowed — номера годных средств (None —
        все). ({стат: [номер средства]}, {стат: нехватка после}, ключ).

        Одиннадцать средств на четыре нужды — миллионы раскладов, поэтому ветвь не идёт дальше, когда ответ это изменить не
        может: ключ уже хуже найденного (worse), потерю стата с пределом нечем покрыть (ruined), до такой же раздачи перебор уже
        доходил не хуже (known). Из равных раскладов остаётся тот же, первый. NODES — предел шагов на случай редкого набора:
        дальше — лучший из найденных."""
        tot, caps = self.d.totals()
        needs = self.d.by_build(list(lacks))
        idx = [i for i in range(len(res)) if (allowed is None or i in allowed) and any(s in res[i]['opts'] for s in needs)]
        price = {(i, s): self.price_d(res[i], s) for i in idx for s in needs if s in res[i]['opts']}
        best = {'key': None, 'pick': {}}
        got = {s: 0.0 for s in needs}
        paid = {s: 0 for s in needs}
        sock = {s: 0 for s in needs}
        orbs = {s: 0 for s in needs}       # задание 38: гнёзда, добавленные Сферой астромантии
        cnt = {s: 0 for s in needs}
        loss, room, pick, tail = {}, {}, {}, {}
        roomy, bar = {}, {}                # сколько запаса свойств ещё принесут средства с номера n; чьё место ещё решает им
        for n in range(len(idx) - 1, -1, -1):
            r = res[idx[n]]
            for s in needs:
                tail[(n, s)] = tail.get((n + 1, s), 0) + ((r['opts'].get(s) or {}).get('gain') or 0)
            for x in caps:
                roomy[(n, x)] = roomy.get((n + 1, x), 0) + max([hi - lo for s in needs if s in r['opts']
                                                                for lo, hi in [r['opts'][s]['room'].get(x) or (0, 0)]] or [0])
            bar[n] = bar.get(n + 1, frozenset()) | {r['key'] if r['kind'] == 'new' else ('new', r['key'])}
        seen, steps = {}, [0]

        def spare(s, more=0):
            return max(0, (tot.get(s) or 0) + got.get(s, 0) + more - caps[s])

        def worse(n, cost, priced):
            # нужде не хватит и всех оставшихся средств — она останется открытой; цена только растёт
            left = sum(lacks[s] for s in needs if got[s] + tail.get((n, s), 0) + 2 * EPS < lacks[s])
            return (round(left, 2), round(cost, 3), priced) > best['key'][:3]

        def ruined(n):
            return any(v > EPS and s in caps and
                       v - spare(s, tail.get((n, s), 0)) > room.get(s, 0) + roomy.get((n, s), 0) + 2 * EPS for s, v in loss.items())

        def known(n, cost, worn_at, news, priced):
            # то же роздано тем же нуждам, те же места заняты: дальше расклады одни и те же, а начало было не хуже
            sign = (n, tuple(round(got[s], 6) for s in needs), tuple(paid[s] > 0 for s in needs),
                    frozenset(x for x in worn_at if x in bar[n]),
                    tuple(sorted((x, round(v, 6)) for x, v in loss.items() if v > EPS)),
                    tuple(sorted((x, round(v, 6)) for x, v in room.items() if v > EPS)))
            mine = [x[s] for x in (orbs, sock, cnt) for s in needs] + [news]
            was = seen.setdefault(sign, [])
            for c, p, v in was:
                if c < cost - 5e-4 or (c < cost + 5e-4 and (p < priced or (p == priced and all(a <= b for a, b in zip(v, mine))))):
                    return True
            was.append((cost, priced, mine))
            return False

        def go(n, cost, worn_at, news=0, priced=0):
            steps[0] += 1
            if any(paid[s] and got[s] + tail.get((n, s), 0) < lacks[s] for s in needs):
                return
            if best['key'] is not None and (steps[0] > NODES or worse(n, cost, priced)) or ruined(n):
                return
            if n == len(idx):
                if any(v - spare(s) > room.get(s, 0) + EPS for s, v in loss.items() if v > EPS and s in caps):
                    return
                left = [s for s in needs if got[s] + EPS < lacks[s]]
                shut = [s for s in needs if s not in left]
                # при полном равенстве — меньше новых предметов: то, что надето, уже есть, новый ещё искать; задание 38: при том
                # же закрытии — меньше сфер (добавленное гнездо — свободное с ценой одной сферы), потом меньше гнёзд
                key = (round(sum(lacks[s] for s in left), 2), round(cost, 3), priced, sum(orbs[s] for s in shut),
                       sum(sock[s] for s in shut), sum(cnt[s] for s in shut), round(sum(lacks[s] - got[s] for s in left), 2),
                       sum(orbs[s] for s in left), sum(sock[s] for s in left),
                       sum(cnt[s] for s in left), round(max([lacks[s] - got[s] for s in left] + [0]), 2),
                       sum(1 for s in needs if not cnt[s]), news)
                if best['key'] is None or key < best['key']:
                    best['key'], best['pick'] = key, dict(pick)
                return
            if known(n, cost, worn_at, news, priced):
                return
            i = idx[n]
            r = res[i]
            hole = r['kind'] in ('rune', 'swap')
            for s in needs:
                o = r['opts'].get(s)
                if not o or (r['kind'] == 'new' and worn_at.get(r['key'])) or (
                        r['kind'] != 'new' and worn_at.get(('new', r['key']))):
                    continue
                got[s] += o['gain']
                paid[s] += bool(o['priced'])
                sock[s] += hole
                orbs[s] += bool(r.get('orb'))
                cnt[s] += 1
                for x, v in o['loss'].items():
                    loss[x] = loss.get(x, 0) + v
                for x, (lo, hi) in o['room'].items():
                    room[x] = room.get(x, 0) + hi - lo
                pick[i] = s
                w2 = dict(worn_at)
                w2[('new', r['key']) if r['kind'] == 'new' else r['key']] = True
                go(n + 1, cost + price[(i, s)], w2, news + (r['kind'] == 'new'), priced + bool(o['priced']))
                del pick[i]
                got[s] -= o['gain']
                paid[s] -= bool(o['priced'])
                sock[s] -= hole
                orbs[s] -= bool(r.get('orb'))
                cnt[s] -= 1
                for x, v in o['loss'].items():
                    loss[x] -= v
                for x, (lo, hi) in o['room'].items():
                    room[x] -= hi - lo
            # без средства — последним; при равенстве — первый найденный расклад (как в сборке 34)
            go(n + 1, cost, worn_at, news, priced)

        go(0, 0.0, {})
        out = {s: [i for i, x in best['pick'].items() if x == s] for s in needs}
        after = {s: lacks[s] - sum(res[i]['opts'][s]['gain'] for i in out[s]) for s in needs}
        return out, after, best['key']

    def above(self, r, sid):
        """Задание 10, «нужды раньше порядка» убраны: надёжное средство r идёт нужде sid только на слоте, в списке которого
        этот стат есть, и только если не забирает средство или место у стата выше по этому списку (levels). True — нужде
        его не отдают. Выше: на месте руны (свободном гнезде) руна стата выше даёт пользу, или место руны держит стат выше;
        лучшая сущность синего (мерой порядка списка) — стату выше; новый предмет — его лучшая сущность стату выше, или
        надетый на этом месте держит стат выше. У плана без списков — False (как прежде)."""
        if not self.lists:
            return False
        slot = r.get('slot') or self.d.slot_of_key(r['key'])
        lv = self.levels(slot)
        if sid not in lv:
            return True
        part = r.get('part') if r['kind'] == 'swap' else None
        sign = ('above', r['kind'], r['key'], slot, sid, (part or {}).get('mod'), (part or {}).get('line'),
                sig(r.get('item')))
        if sign not in self._side:
            self._side[sign] = self._above(r, sid, slot, lv[sid], part)
        return self._side[sign]

    def _above(self, r, sid, slot, me, part):
        key = r['key']
        worn = r.get('item') or self.worn_of(key)
        if r['kind'] == 'new':
            return self.essence_above(slot, key, sid) or self.holds_above(slot, key, sid)
        if worn is None:
            return False
        if r['kind'] == 'essence':
            got = self.essence(slot, key, worn)
            return bool(got and got[1]['cls'] == 1 and got[1]['tier'] < me)
        new = self.need_item(r, sid)
        if new is not None and self.loses_above(slot, key, new, worn, sid):
            return True
        return self.rune_above(slot, key, worn, part, me)

    def loses_above(self, slot, key, new, worn, sid):
        """Теряет ли new против worn заметно стат выше sid по списку слота (вставки — обычными строками)."""
        lv = self.levels(slot)
        me = lv.get(sid)
        if me is None or new is None or worn is None:
            return False
        res = self.cmp(slot, key, self.with_inserts(new), self.with_inserts(worn))
        return any((ln.get('d') or 0) < 0 and not ln.get('minor') and lv.get(ln.get('id'), me) < me
                   for ln in (res or {}).get('lines') or ())

    def holds_above(self, slot, key, sid):
        """Держит ли надетый на месте key (в мире расчёта) стат выше sid по списку слота: новая та же база (new_like) против
        него этот стат заметно теряет. Тогда новый предмет под нужду sid забрал бы место у стата выше."""
        if not self.lists:
            return False
        worn = self.worn_of(key)
        sign = ('holds_above', slot, key, sid, sig(worn))
        if sign not in self._side:
            like = self.new_like(slot, key) if worn is not None else None
            self._side[sign] = self.loses_above(slot, key, like, worn, sid)
        return self._side[sign]

    def essence_above(self, slot, key, sid):
        """Отдана ли лучшая сущность новой базы слота (new_like; мерой порядка списка) стату выше sid по списку слота."""
        me = self.levels(slot).get(sid) if self.lists else None
        if me is None:
            return False
        sign = ('essence_above', slot, key, sid)
        if sign not in self._side:
            like = self.new_like(slot, key)
            got = self.essence(slot, key, like) if like is not None else None
            self._side[sign] = bool(got and got[1]['cls'] == 1 and got[1]['tier'] < me)
        return self._side[sign]

    def rune_above(self, slot, key, item, part, me):
        """Нужно ли место part этого предмета (None — свободное гнездо) стату выше места me по списку слота (levels): вставка,
        что герою падает и по уровню годится, даёт на нём пользу такому стату. Перебор — только вставок со статом выше, до
        первой годной."""
        ids = set().union(*(self.ids_on(sid, item.get('cls_id')) for sid, lv in self.levels(slot).items() if lv < me))
        if not ids:
            return False
        sign = ('rune_above', slot, key, sig(item), (part or {}).get('mod'), (part or {}).get('line'), me)
        if sign not in self._side:
            got, base = False, self.with_inserts(item)
            for a in (self.cat.get('augments') or {}).values():
                # задание 38, 2а: стат выше держит гнездо только вставкой, что падает в зонах (Desk.insert_falls)
                if a.get('type') not in ('Rune', 'SoulCore') or not a.get('name') or not self.d.insert_falls(a['name']):
                    continue
                if self.d.level is not None and (a.get('level') or 0) > self.d.level:
                    continue
                body = self.d._rune_body(a['name'], item)
                if not body or not set(body.get('stats') or ()) & ids:
                    continue            # вставка не даёт ни одного стата выше
                new = craftdesk.rune_swap(self.cat, item, part, body)
                g = self.gain(slot, key, self.with_inserts(new), base) if new is not None else None
                if g and g['cls'] == 1 and g['tier'] < me:
                    got = True
                    break
            self._side[sign] = got
        return self._side[sign]

    def higher_use(self, r):
        """Нужно ли средство чему-то выше нужды с низшим приоритетом (гнездо под стат билда без предела, синий с
        сущностью порядка 1–2, новый предмет, средство с ценой). True — ей его не отдают."""
        if any(o.get('priced') for o in r['opts'].values()) or r['kind'] == 'new':
            return True
        item = self.worn_of(r['key'])
        if item is None:
            return False
        if r['kind'] in ('rune', 'swap'):
            return self.grow_rune(item)
        if r['kind'] == 'essence':
            got = self.essence(self.d.slot_of_key(r['key']), r['key'], item)
            return bool(got and got[1]['cls'] in (1, 2))
        return False
