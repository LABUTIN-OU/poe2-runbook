# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Руки: встанет ли предмет в эту руку при том, что в другой, — правило игры для любого класса предметов.

Правила — часть каталога hands.json (catalog/build.py собирает её из catalog/extra/hands.json и меток баз). У класса:
  hands — в какие руки он встаёт: main — основная, off — вторая (во вторую — только когда основная это разрешает);
  with  — какие классы во второй руке при нём, когда он в основной;
  pair  — вид оружия для пары: два предмета одного вида носят по одному в каждой руке (одноручная и двуручная булава —
          один вид);
  two   — двуручный (из меток баз): при нём вторая рука пуста, кроме with.
empty.with — что во второй руке при пустой основной. Исключения — свойства игры на узлах дерева, Восхождении и
предметах («Кровь гиганта», «Царь дикой природы», «Орудия власти», «Колдовская стрельба»): действуют, когда узел взят или
предмет надет. Среди них — и свойства, что закрывают или меняют другое место и требования (saying): closes — класс, чьи
другие места закрывает предмет («Невозможно использовать нагрудную броню»), а узел дерева — все («Вы не можете использовать
обереги»), opens — класс, чьи места такое свойство всё же не закрывает (предмет с наградой за каждый надетый оберег), rarity —
класс и единственная редкость, какую с ним носят («Можно использовать только обычный нательный доспех»), only — единственная
рука, в которой его держат, mixes — классы, что встают в места друг друга («Флаконы здоровья и маны можно разместить в любой
ячейке»), needs — чего требуют предметы и камни умений («Утраивает требования к характеристикам у боевого оружия»), bans — какие
умения выключает предмет («Не может использовать атаки снарядами»): skills — их имена с классами оружия, которым они бьют, local —
выключены только атаки самим этим предметом.

Имён классов в коде нет — всё в таблице. Класс в руках без правила (новый класс игры) — ответ «unknown» с просьбой
проверить в игре, а не молчаливое «можно»; проверка каталога такой класс называет.

fit — одна функция для всех мест программы (окно сравнения, «Надеть», память надетого, крафт, проверка «надеть»):
  ok      — встанет, другая рука остаётся как есть;
  swap    — встанет в основную, если вторая рука освободится: что уйдёт — gone (вторую руку ради оружия снимают, оружие
            ради второй руки — нет: такой предмет во вторую руку — no);
  no      — не встанет: code — почему (words — словами);
  unknown — правила для класса нет.
Тот же предмет, что сейчас в другой руке (скипетр из второй руки в оружие), своё место освобождает.
"""
import math
import re

from i18n import tr

MAIN, OFF = 'main', 'off'
HAND_TAGS = ('onehand', 'twohand', 'shield', 'focus', 'quiver')     # метки баз: предмет держат в руках
GEMS = 'gems'          # вместо класса предмета в правиле needs (on) и в needs(): речь о камнях умений, а не о снаряжении
MARTIAL = 'weapon'      # метка баз боевого оружия (слово игры «Martial Weapons»): топоры, луки, булавы… — не жезлы, посохи и скипетры
ONLY = 3        # класс второй руки, который встаёт не больше чем при стольких классах основной, назван списком их


def table(cat):
    """Правила рук из каталога ({} — их нет: каталог старше)."""
    return (cat or {}).get('hands') or {}


def saying(cat, field, on=None):
    """Исключения с правилом field (closes, opens, rarity, only, mixes, needs) — записями таблицы; on — id тех, что действуют (без
    него — все)."""
    return [e for e in table(cat).get('exceptions') or () if e.get(field) and (on is None or e.get('id') in on)]


def tagged(cat, cls, tag=MARTIAL):
    """У баз класса предметов cls есть метка игры tag; без неё — боевое ли это оружие. Метки классов — раз на таблицу баз."""
    bases = (cat or {}).get('bases')
    if not isinstance(bases, dict) or not cls:
        return False
    got = cat.get('_classTags')
    if got is None or got[0] is not bases:
        got = cat['_classTags'] = (bases, {})
        for b in bases.values():
            if isinstance(b, dict) and b.get('class'):
                got[1].setdefault(b['class'], set()).update(b.get('tags') or ())
    return tag in got[1].get(cls, ())


def needs(cat, on, cls=None, main=False):
    """Что действующие исключения on делают с требованиями предмета класса cls к характеристикам (правило needs таблицы рук): (во
    сколько раз они больше, {характеристики, которых он не требует}). «Кровь гиганта (Giant's Blood)» утраивает их у боевого оружия;
    с «Древохватами (Treefingers)» оружие в основной руке (main) не требует силы, а с «Вертексом (The Vertex)» никакое снаряжение не
    требует ничего. Без cls — о боевом оружии вообще, cls GEMS — о камнях умений: у них своё правило («У камней умений нет требований к
    характеристикам»), правила снаряжения их не касаются."""
    times, none = 1, set()
    for e in saying(cat, 'needs', on) if on else ():
        r = e['needs']
        if (cls == GEMS) != (r.get('on') == GEMS):
            continue
        if r.get('times') and (tagged(cat, cls, r.get('tag')) if cls else r.get('tag') == MARTIAL):
            times *= r['times']
        if not r.get('hand') or main and r['hand'] == MAIN:
            none.update(r.get('none') or ())
    return times, none


def counts(cat, line):
    """Строку узла дерева line (по-английски) считает правило needs («Triple Attribute requirements of Martial Weapons»)."""
    return any(_plain(line) == _plain(ln) for e in saying(cat, 'needs') for ln in e.get('lines') or ())


def cls_of(x):
    """Класс предмета (запись памяти, копия) или сам класс строкой; None — не узнать."""
    if isinstance(x, str):
        return x
    return (x or {}).get('cls_id') if isinstance(x, dict) else None


def _tags(x):
    return set((x or {}).get('tags') or ()) if isinstance(x, dict) else set()


def same_item(a, b):
    """Один и тот же предмет (itemcopy.same_item): у класса строкой — никогда."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    import itemcopy
    return itemcopy.same_item(a, b)


def node_words(cat, geo, nodes, swap=None):
    """Как назвать исключение рук в словах «нужен узел «…»»: {id: «Русское (English)»} — по первому узлу, который его даёт (русское —
    таблицы игры, английское — данные дерева). nodes — {id исключения: [узлы]} (exception_nodes); geo — данные дерева; swap — узлы, которые
    у класса героя другие (treeplan.face): такой узел — названием своей замены."""
    import gamedata
    import i18n
    en = dict((geo or {}).get('en') or {}, **((geo or {}).get('faces') or {}))
    pack = gamedata.names_pack(cat, i18n.SOURCE) or {}
    ru, back = pack.get('nodes') or {}, {v: k for k, v in (pack.get('names') or {}).items()}
    out = {}
    for eid, ids in nodes.items():
        first = (swap or {}).get(ids[0], ids[0]) if ids else None
        loc = ru.get(first) if ids else None
        eng = (en.get(first) or back.get(loc)) if ids else None
        out[eid] = '%s (%s)' % (loc, eng) if loc and eng and loc != eng else (loc or eng or eid)
    return out


class Rules:
    """Правила рук героя: таблица каталога, роли слотов (which) и действующие исключения (active); nodes — какие из них дал взятый
    узел дерева или Восхождения: {id исключения: узел}."""

    def __init__(self, cat, roles=None, active=(), names=None, nodes=None):
        t = table(cat)
        self.cat = cat or {}
        self.classes = t.get('classes') or {}
        self.on = bool(self.classes)
        self.empty = (t.get('empty') or {}).get('with') or []
        self.exceptions = t.get('exceptions') or []
        self.game = t.get('game') or {}
        self.roles = dict(roles or {})
        self.active = set(active or ())
        # название исключения для слов «нужен узел «…»»: {id исключения: название}
        self.names = dict(names or {})
        self.nodes = dict(nodes or {})

    # --- места и предметы, которые закрыл узел ------------------------------------------------------------------------

    def closed(self, kinds):
        """Места, которые закрыл взятый узел (правило closes): {место: почему — словами}. «Оазис (Oasis)» — «Вы не можете
        использовать обереги» — закрывает все места класса; что закрывает предмет — shuts. Предмет, который за вещь в таком месте
        даёт своё (opens: награда за каждый надетый оберег), оставляет его открытым. kinds — slotwear.kinds."""
        free = {e['opens'] for e in saying(self.cat, 'opens', self.active)}
        by = {e['closes']: e['id'] for e in saying(self.cat, 'closes', self.nodes) if e['closes'] not in free}
        return {p: tr('место закрывает «%s»') % (self.names.get(by[min(classes)]) or by[min(classes)])
                for p, classes in kinds.items() if classes and set(classes) <= set(by)} if by else {}

    def rarity(self, cls):
        """Единственная редкость, с какой сейчас носят предметы класса cls (правило rarity): (редкость, почему — строкой узла) или
        None — годится любая. «Шедевр кузнеца (Smith's Masterwork)» — «Можно использовать только обычный нательный доспех»."""
        for e in saying(self.cat, 'rarity', self.active):
            if cls in e['rarity']:
                return e['rarity'][cls], node_line(e, self.nodes.get(e['id']))
        return None

    def plain(self, kinds):
        """Места, где сейчас носят предмет только одной редкости (rarity): {место: (редкость, почему)}. kinds — slotwear.kinds."""
        if not saying(self.cat, 'rarity', self.active):
            return {}
        by = {p: [self.rarity(c) for c in classes] for p, classes in kinds.items()}
        return {p: got[0] for p, got in by.items() if got and all(got)}

    def refuses(self, item):
        """Почему предмет item сейчас не надеть, хотя место его класса открыто, — редкость не та (rarity); None — причины нет."""
        rule = self.rarity(cls_of(item)) if isinstance(item, dict) else None
        return rule[1] if rule and (item.get('rarity') or rule[0]).lower() != rule[0] else None

    # --- класс с исключениями ---------------------------------------------------------------------------------------

    def rec(self, x):
        """Правило класса предмета с действующими исключениями: dict или None — правила нет. У предмета без класса, но с
        меткой двуручного (запись старого вида) — «двуручное, вторая рука пуста»."""
        cls = cls_of(x)
        r = self.classes.get(cls) if cls else None
        if r is None:
            if 'twohand' in _tags(x):
                return {'hands': [MAIN], 'with': [], 'two': True}
            return None
        r = dict(r)
        for e in self.exceptions:
            if e.get('id') not in self.active:
                continue
            if cls in (e.get('classes') or {}):
                r.update(e.get('as') or {})
                r['pair'] = e['classes'][cls]
                r['one'] = e['id']          # двуручное держат одной рукой
            if e.get('off') == cls and OFF not in (r.get('hands') or ()):
                r['hands'] = [*(r.get('hands') or ()), OFF]     # сам он только в основную, исключение пускает и во вторую
        return r

    def classes_in(self, hand):
        """Классы, которые встают в руку hand, с действующими исключениями («Кровь гиганта» пускает двуручные топоры, булавы и
        мечи и во вторую, «Колдовская стрельба» — жезлы: при луке), — по порядку таблицы."""
        return [c for c in self.classes if hand in ((self.rec(c) or {}).get('hands') or ())]

    def held(self, x):
        """Предмет держат в руках: у класса есть правило или метка руки у базы."""
        return self.rec(x) is not None or bool(_tags(x) & set(HAND_TAGS))

    def _with(self, rm, main, off):
        """Можно ли off во второй руке при main в основной по with и исключениям: (да, код отказа исключения или None)."""
        oc = cls_of(off)
        if oc in (rm.get('with') or ()):
            return True, None
        for e in self.exceptions:
            if e.get('main') and e['main'] == cls_of(main) and e.get('off') == oc:
                if e.get('id') not in self.active:
                    return False, ('need', e.get('id'))
                bad = (e.get('notRarity') or '').lower()
                if bad and isinstance(off, dict) and (off.get('rarity') or '').lower() == bad:
                    return False, ('unique', e.get('id'))
                return True, None
        return False, None

    def partners(self, off):
        """Классы основной руки, при которых класс off встаёт во вторую (with и действующие исключения)."""
        oc = cls_of(off)
        out = [c for c in self.classes if oc in (self.rec(c).get('with') or ())]
        out += [e['main'] for e in self.exceptions
                if e.get('off') == oc and e.get('main') and e.get('id') in self.active and e['main'] not in out]
        return out

    def _opens(self, main, off):
        """Исключение, которого у героя нет, а с ним off встал бы во вторую руку при main («Кровь гиганта» — два двуручных
        меча): его id или None."""
        return next((e['id'] for e in self.exceptions if cls_of(off) in (e.get('classes') or {}) and e['id'] not in self.active
                     and Rules(self.cat, active=self.active | {e['id']}).pair(main, off)[0]), None)

    def pair(self, main, off):
        """Можно ли держать main в основной руке и off во второй (предметы или классы; None — рука пуста):
        (да / нет, код, о чём). Коды отказа: two — основная двуручная; same — два предмета одного класса, которые
        парой не носят; off-no — класс во вторую руку не встаёт (о чём — предмет: не встаёт он сам, only таблицы);
        main-no — в основную; kind — оружие разного вида;
        to-main — оружие во вторую руку при пустой основной (игра наденет его в основную); need — нужно исключение
        (о чём — его id); unique — исключение не для уникальных; only — класс второй руки встаёт лишь при немногих
        классах основной (о чём — их список); with — просто не пара; unknown — правила нет."""
        if main is None and off is None:
            return True, None, None
        rm = self.rec(main) if main is not None else None
        ro = self.rec(off) if off is not None else None
        if (main is not None and rm is None) or (off is not None and ro is None):
            return False, 'unknown', cls_of(main if main is not None and rm is None else off)
        for hand, x, code in ((OFF, off, 'off-no'), (MAIN, main, 'main-no')):
            if any(e['only'] != hand for e in own(self.cat, x, 'only')):
                return False, code, x       # «Можно держать только в правой руке»: ни пара, ни узел его сюда не пустят
        if off is None:
            return (True, None, None) if MAIN in rm.get('hands', ()) else (False, 'main-no', cls_of(main))
        if OFF not in ro.get('hands', ()):
            # такой класс пускает во вторую только исключение, которого у героя нет: одной паре (жезл — при луке) или
            # классу целиком (двуручный меч)
            need = (self._with(rm, main, off)[1] if rm else None) or ('need', self._opens(main, off))
            return (False,) + (need if need[1] else ('off-no', cls_of(off)))
        if main is None:
            if cls_of(off) in self.empty:
                return True, None, None
            if MAIN in ro.get('hands', ()):
                return False, 'to-main', cls_of(off)
            return self._only(off)
        if MAIN not in rm.get('hands', ()):
            return False, 'main-no', cls_of(main)
        if rm.get('pair') and rm.get('pair') == ro.get('pair'):
            return True, None, None
        ok, why = self._with(rm, main, off)
        if ok:
            return True, None, None
        if why:
            return False, why[0], why[1]
        # при двуручном в основной — «оружие двуручное»; но то, что встаёт лишь при двуручном (колчан — только с луком),
        # называет своих: «оружие двуручное» о нём было бы неправдой
        if rm.get('two') and not rm.get('one') and not any((self.rec(p) or {}).get('two') for p in self.partners(off)):
            return False, 'two', cls_of(main)
        if cls_of(main) == cls_of(off):
            return False, 'same', cls_of(main)
        if ro.get('pair') and MAIN in ro.get('hands', ()):
            return False, 'kind', None
        return self._only(off)

    def _only(self, off):
        """Отказ по классу второй руки: встаёт лишь при немногих классах основной — 'only' со списком, иначе 'with'."""
        only = self.partners(off)
        return (False, 'only', only) if 0 < len(only) <= ONLY else (False, 'with', None)

    def fit(self, hand, item, worn):
        """Встанет ли item в руку hand (MAIN / OFF), когда в руках worn = {MAIN: предмет или None, OFF: …}:
        {'state': ok | swap | no | unknown, 'code', 'about', 'gone' — предмет, который уйдёт (у swap; у ok — он сам: его
        перекладывают из другой руки, и та остаётся пустой), 'other' — предмет другой руки, 'hand', 'otherHand'}. None — правил
        рук нет."""
        if not self.on or hand not in (MAIN, OFF):
            return None
        other = OFF if hand == MAIN else MAIN
        o = (worn or {}).get(other)
        moved = o is not None and same_item(o, item)
        if moved:
            o = None            # тот же предмет из другой руки: его место освобождается
        main, off = (item, o) if hand == MAIN else (o, item)
        ok, code, about = self.pair(main, off)
        out = {'hand': hand, 'otherHand': other, 'other': o}
        if ok:
            return dict(out, state='ok', **({'gone': item} if moved else {}))
        if code == 'unknown':
            return dict(out, state='unknown', code=code, about=about)
        if hand == MAIN and o is not None and self.pair(item, None)[0]:
            return dict(out, state='swap', gone=o)
        if moved and code == 'to-main':
            code = 'there'      # это тот предмет, что в основной: во вторую его не переложить — основная опустеет
        return dict(out, state='no', code=code, about=about)

    def shifts(self, item, worn):
        """Новое оружие item — в основную руку, а то, что в ней (worn — как у fit), — во вторую: такая пара в игре бывает, а
        наоборот нет. Скипетр рядом с копьём держат только во второй; второй кинжал встанет туда и сам — перекладывать
        ради него нечего."""
        had = (worn or {}).get(MAIN)
        return (self.on and had is not None and not same_item(had, item) and self.pair(item, had)[0]
                and self.pair(had, item)[1] not in (None, 'unknown'))

    def takes(self, hand, cls, worn):
        """Класс cls встанет в руку hand при том, что надето, и другая рука останется (крафт ищет только такое)."""
        f = self.fit(hand, cls, worn)
        return f is None or f['state'] in ('ok', 'unknown')

    def valid(self, main, off):
        """Пара, какая в игре бывает (правила нет — не судим)."""
        ok, code, _ = self.pair(main, off)
        return ok or code == 'unknown'


# --- роли слотов и исключения героя -----------------------------------------------------------------------------------

def which(cat, slots):
    """Какой слот плана — основная рука и какой — вторая: {'main': id, 'off': id} (чего не узнать — того нет). Слот рук —
    тот, все классы которого держат в руках. Основная — слот с классом, который встаёт только в основную (жезл, самострел),
    вторая — с классом только во вторую (щит, фокус); оба слота с классами «в любую руку» (скипетры, парное оружие) —
    первый по плану основная. Слотов рук больше двух — роли у первых двух."""
    import slotwear
    t = table(cat)
    classes = t.get('classes') or {}
    if not classes:
        return {}
    # места игры (places): какая рука — говорит само место, угадывать по классам нечего
    fixed = {s['hand']: s['id'] for s in slots or () if isinstance(s, dict) and s.get('place') and s.get('hand') in (MAIN, OFF)}
    if MAIN in fixed:
        return fixed
    held = set(t.get('held') or ()) | set(classes)
    hand = [(s['id'], slotwear.classes_of(s)) for s in slots or () if isinstance(s, dict) and s.get('id')]
    hand = [(sid, cl) for sid, cl in hand if cl and all(c in held for c in cl)]

    def only(cl, h):
        return any((classes.get(c) or {}).get('hands') == [h] for c in cl)
    main = next((sid for sid, cl in hand if only(cl, MAIN)), None) or next((sid for sid, cl in hand if not only(cl, OFF)), None)
    off = (next((sid for sid, cl in hand if sid != main and only(cl, OFF)), None)
           or next((sid for sid, cl in hand if sid != main), None))
    out = {}
    if main:
        out[MAIN] = main
        if off:
            out[OFF] = off
    return out


def exception_nodes(cat, tree_lines):
    """Узлы дерева и Восхождения, которые дают исключения: {id исключения: [узлы]} — по первой строке описания свойства
    (каталог: lines) среди строк узлов (treestats.json, по-английски)."""
    want = {}
    for e in table(cat).get('exceptions') or ():
        for ln in e.get('lines') or ():
            want.setdefault(_plain(ln), set()).add(e['id'])
    out = {}
    if not want:
        return out
    for nid, lines in (tree_lines or {}).items():
        for ln in lines or ():
            for eid in want.get(_plain(ln), ()):
                out.setdefault(eid, []).append(nid)
    return {k: sorted(v) for k, v in out.items()}


def node_line(e, nid=None):
    """Строка узла nid, по которой узнаётся исключение e (lines), — игрой на языке страницы (i18n.NodeLine); у узла её нет — как в
    таблице."""
    import i18n
    got = [i18n.find_node_line(ln, nid) for ln in e.get('lines') or ()]
    return next((x for x in got if isinstance(x, i18n.NodeLine)), got[0] if got else '')


def nodes_saying(lines, tree_lines):
    """Узлы, среди строк которых есть одна из lines (по-английски): [id] по алфавиту — узел правила игры узнаётся по его
    строке (jewels.loose)."""
    want = {_plain(ln) for ln in lines}
    return sorted(nid for nid, said in (tree_lines or {}).items() if want and any(_plain(ln) in want for ln in said or ()))


def _plain(text):
    return ' '.join(str(text or '').split()).lower()


def own(cat, item, field):
    """Правила field (closes, only…) таблицы рук, которые несёт сам предмет строками своих свойств, — записями таблицы: «Можно
    держать только в правой руке» у «Эха Каландры (Echo of Kalandra)». У класса строкой своих свойств нет."""
    rows = saying(cat, field) if isinstance(item, dict) else ()
    on = active(cat, items=[item]) if rows else ()
    return [e for e in rows if e.get('id') in on]


def bans_on(cat, items):
    """Запреты на умения, которые несут предметы items строками своих свойств (правило bans таблицы рук): [(предмет, исключение)]."""
    return [(it, e) for it in items for e in own(cat, it, 'bans')] if saying(cat, 'bans') else []


def banned(en, bans):
    """Первый из запретов bans — [(предмет или его класс, исключение)] — на умение en (английское имя): (предмет, исключение); None —
    умению ничто не мешает. Запрет «этим оружием» (local) — только об умениях, что бьют оружием такого класса: щит при копье, на котором «Не
    может использовать атаки снарядами», бросают по-прежнему."""
    for x, e in bans:
        arms = (e['bans'].get('skills') or {}).get(en)
        if arms is not None and (not e['bans'].get('local') or cls_of(x) in arms):
            return x, e
    return None


def ban_line(e):
    """Запрет строкой игры — на языке страницы (i18n.GameLine): «Не может использовать атаки снарядами»."""
    import i18n
    return i18n.GameLine(e['bans'].get('said') or {'en': (e.get('lines') or [''])[0]})


def shuts(cat, sid, item, kinds):
    """Места, которые закрывает предмет item, пока он в месте sid (правило closes): «Несущий дождь (The Bringer of Rain)» —
    «Невозможно использовать нагрудную броню», «Воровская мука (Thief's Torment)» — «Невозможно использовать другие кольца». kinds —
    {место: классы, которые игра в него пускает} (slotwear.kinds); место, куда встаёт и другой класс, открыто — и то, за вещь в
    котором этот же предмет даёт своё (opens)."""
    shut = {e['closes'] for e in own(cat, item, 'closes')}
    if shut:
        shut -= {e['opens'] for e in own(cat, item, 'opens')}
    return [p for p, classes in kinds.items() if p != sid and classes and set(classes) <= shut] if shut else []


def active(cat, nodes=(), items=(), tree_lines=None):
    """Исключения, которые у героя действуют: {id}. nodes — взятые узлы дерева и Восхождения (лог); items — надетые
    предметы: строки их свойств узнаются по слою языка клиента (itemstats.line_index) — свойство исключения на
    предмете («Кровь гиганта» на «Treefingers», «Вы можете брать двуручные топоры, булавы и мечи в одну руку» на шлеме)."""
    exs = table(cat).get('exceptions') or ()
    if not exs:
        return set()
    on = set()
    taken = set(nodes or ())
    for eid, ids in exception_nodes(cat, tree_lines).items():
        if taken & set(ids):
            on.add(eid)
    by_stat = {}            # одно свойство бывает у двух исключений: «Кровь гиганта» — и о руках, и о требованиях
    for e in exs:
        for s in e.get('stats') or ():
            by_stat.setdefault(s, []).append(e['id'])
    if items:
        import itemstats
        for it in items:
            if not isinstance(it, dict) or not it.get('lang'):
                continue
            idx = itemstats.line_index(cat, it['lang'])
            for m in it.get('mods') or ():
                for sh in m.get('shapes') or ():
                    for key, _ in idx.get(itemstats.norm(sh)) or ():
                        on.update(eid for s in key.split() for eid in by_stat.get(s) or ())
    return on


# --- доля бонусов надетого предмета -----------------------------------------------------------------------------------
# Бонусы надетого предмета герой получает не всегда целиком. Меняет их два рода правил, и считает оба одно место — shares:
#   * свойство игры на узле или предмете («20% увеличение бонусов, полученных от надетого колчана», «25% усиление бонусов,
#     полученных от надетых колец и амулетов») — раздел bonuses таблицы статов каталога: какое свойство на какие предметы;
#   * правило рук (effect исключения: «50% reduced bonuses gained from Equipped Focus» у «Орудий власти») — по паре классов.
# Проценты всех источников складываются в один, «меньше» и «больше» (effect.more) множат. Как из доли выходит число героя —
# itemstats.shared; взять предмет его долей — take.

class Held(str):
    """Класс предмета, о котором известно и место на герое (place: «ring1»). Для всей программы это обычная строка класса;
    место спрашивает только доля бонусов: «усиление бонусов, полученных от левого надетого кольца»."""
    place = None


def bonus_rules(cat):
    """Свойства игры, что усиливают или забирают бонусы надетого предмета целиком (раздел bonuses таблицы статов каталога):
    {свойство: {on — классы предметов, place — только предмет этого места, to — кому бонусы вместо героя}}. {} — каталог
    старше."""
    return ((cat or {}).get('stats') or {}).get('bonuses') or {}


def held(cat, cls, place):
    """Класс предмета вместе с местом, где он надет (слот «ring1» или место памяти надетого «ring1/»). Место помнится
    только у классов, о чьём месте есть правило (bonus_rules: place), — остальным строка класса как есть."""
    placed = cat.get('_placed') if cat else ()
    if placed is None:
        placed = cat['_placed'] = {c for r in bonus_rules(cat).values() if r.get('place') for c in r['on']}
    if cls not in placed or not place:
        return cls
    out = Held(cls)
    out.place = str(place).split('/', 1)[0]
    return out


def boosted_classes(cat):
    """Классы предметов, чьи бонусы усиливает или забирает свойство игры (bonus_rules): паспорт помнит у их строк свойство
    игры — по нему доля строки считается целым числом (itemstats.shared)."""
    return {c for r in bonus_rules(cat).values() for c in r['on']}


def _effects(cat):
    """Исключения рук с долей: [(main, off, проценты, множитель ли, at_least, id, свойство игры на узле)]. Раз на каталог."""
    if not cat:
        return []
    got = cat.get('_handEffects')
    if got is None:
        got = []
        for e in table(cat).get('exceptions') or ():
            ef = e.get('effect') if isinstance(e, dict) else None
            if not isinstance(ef, dict) or not e.get('main') or not e.get('off'):
                continue
            try:
                value = float(ef.get('value') or 0)
            except (TypeError, ValueError):
                continue
            if value:
                got.append((e['main'], e['off'], value, bool(ef.get('more')), ef.get('levelsAtLeast'), e.get('id'), ef.get('stat')))
        cat['_handEffects'] = got
    return got


def effects(cat):
    """Исключения рук, при которых вещь второй руки даёт герою долю своих бонусов (effect исключения: свойство игры
    на узле — «50% reduced bonuses gained from Equipped Focus» у «Орудий власти»): [(main, off, доля, at_least, id)].
    Доля — 1 + value / 100 (не меньше 0); at_least — ниже скольких не округляется строка «+# к уровню всех … умений»."""
    return [(main, off, max(0.0, 1 + value / 100.0), least, eid) for main, off, value, _more, least, eid, _gid in _effects(cat)]


def boosts(cat, tree_values, nodes):
    """Свойства bonus_rules на взятых узлах героя: {свойство: [(число, id узла)]} — boosts героя (heromodel.context). Здесь же
    свойство правила рук («50% снижение бонусов, полученных от надетого фокуса»): узел действует и без посоха в другой руке.
    tree_values — числа узлов (treevalues.json)."""
    rules, out = set(bonus_rules(cat)) | {e[6] for e in _effects(cat) if e[6]}, {}
    if rules and tree_values:
        for nid in nodes or ():
            for gid, v in tree_values.get(nid) or ():
                if gid in rules and v:
                    out.setdefault(gid, []).append((v, nid))
    return out


def _boosts(hero, passports):
    """Свойства bonus_rules, что действуют у героя: [(свойство, число, откуда)] — узлы (hero['boosts'] — boosts) и строки
    надетых предметов (boosts паспорта). откуда — id узла или номер паспорта."""
    out = [(gid, v, node) for gid, vs in ((hero or {}).get('boosts') or {}).items() for v, node in vs]
    for i, p in enumerate(passports or ()):
        out += [(x['gid'], x['v'], i) for x in (p or {}).get('boosts') or ()]
    return out


def _reaches(rule, cls):
    """Относится ли правило бонусов к предмету класса cls: класс назван, а место, если правило его спрашивает, — его."""
    return cls in rule['on'] and rule.get('place') in (None, getattr(cls, 'place', None))


def shares(cat, classes, hero=None, passports=()):
    """Доля бонусов каждой вещи набора (classes — классы вещей, надетых вместе; место кольца — held): [(доля, at_least, id
    исключения рук или None) или None — целиком]. hero — то, что у героя не с надетого (heromodel.context: boosts),
    passports — паспорта тех же вещей по порядку: их строки усиливают бонусы других («усиление бонусов, полученных от
    левого надетого кольца» пояса). Без hero и passports — только правило рук.

    Проценты всех источников складываются: 20% и 6% узлов и 5% самоцвета — колчан герою 1,31. Бонусы, что достаются не
    герою (to: амулет при «Талисмане некроманта»), — доля 0. Правило рук — вещь класса off исключения с долей (effects) в
    наборе, где есть вещь класса его main: фокус при посохе («Орудия власти») — посох бывает только в основной руке, фокус
    только во второй, оба в наборе — это пара рук героя. Взят сам узел (его свойство среди boosts героя) — доля действует и
    при другом оружии: строка узла пары не требует."""
    eff, boosts = _effects(cat), _boosts(hero, passports)
    if not boosts and {e[1] for e in eff}.isdisjoint(classes):
        return [None] * len(classes)            # ни строк, что меняют доли, ни предмета второй руки с долей
    rules, have, out = bonus_rules(cat), {c for c in classes if c}, []
    said = {gid for gid, v, _src in boosts if v}
    for c in classes:
        pair = next((e for e in eff if c == e[1] and (e[0] in have or e[6] in said)), None)
        mine = [(rules[gid], v) for gid, v, _src in boosts if gid in rules and _reaches(rules[gid], c)]
        if not pair and not mine:
            out.append(None)
            continue
        inc, more = sum(v for r, v in mine if not r.get('to')), 1.0
        if pair:
            inc, more = (inc, 1 + pair[2] / 100.0) if pair[3] else (inc + pair[2], more)
        share = 0.0 if any(r.get('to') and v > 0 for r, v in mine) else max(0.0, (1 + inc / 100.0) * more)
        out.append(None if share == 1 else (share, pair[4] if pair else None, pair[5] if pair else None))
    return out


def take(cat, p, s, hero=None):
    """Паспорт вещи p числами героя: s — её доля из shares (None — целиком). Свойство игры («#% увеличение бонусов от …») даёт
    каждой строке целое число, правило рук (id исключения) — долю числа как есть (itemstats.shared). hero — heromodel.context: по
    его уровню (level) — строка «… за уровень» (itemstats.at_level). Ни доли, ни такой строки — тот же паспорт."""
    import itemstats
    if s:
        p = itemstats.shared(cat, p, s[0], s[1], whole=s[2] is None)
    return itemstats.at_level(cat, p, (hero or {}).get('level'))


def number(cat, sid, v, s):
    """Сколько герой получит от числа v строки стата sid на предмете с долей s (shares; None — целиком) — о предмете, которого
    ещё нет: бросок, сущность. У надетого числа героя — в его паспорте (take): там одинаковые строки сперва складываются."""
    if not s or not v:
        return v
    import itemstats
    return itemstats.share_line(cat, None, v, s[0]) if s[2] is None else itemstats.share_number(cat, sid, v, s[0], s[1])


def number_for(n, s):
    """Какое число строки даст герою не меньше n при доле s — обратное к number (числа строк целые). Доли 0 здесь не бывает:
    такой предмет герою не даёт ничего."""
    return n if not s else int(math.ceil((math.ceil(n - 1e-6) if s[2] is None else n) / s[0] - 1e-6))


def handed(cat, pairs, hero=None):
    """Набор надетого [(паспорт, класс)] числами героя: паспорт вещи с долей (shares) и со строкой «… за уровень» — take,
    остальные и паспорт, уже взятый долей, — как есть. Нет в наборе ни того, ни другого — тот же список. hero — heromodel.context."""
    import itemstats
    pairs = list(pairs)
    ps = [p for p, _ in pairs]
    sh = shares(cat, [c for _, c in pairs], hero, ps)
    if not any(sh) and not itemstats.by_level(ps):
        return pairs
    return [(take(cat, p, s, hero), c) for (p, c), s in zip(pairs, sh)]


def share_of(cat, pairs, hero=None):
    """Какая доля действует в наборе [(паспорт, класс)]: {'id' исключения рук или None, 'v' доля} или None — набор без
    доли. Окно сравнения говорит о ней строкой (числа героя в нём — с долей)."""
    for s in shares(cat, [c for _, c in pairs], hero, [p for p, _ in pairs]):
        if s:
            return {'id': s[2], 'v': s[0]}
    return None


def share_from(cat, pairs, cls, hero=None):
    """Откуда у предмета класса cls (место кольца — held) доля бонусов в наборе pairs [(паспорт, класс)]: ([id узлов],
    [(номер предмета набора, свойство его строки)]) — по ним окно сравнения называет узел или предмет. Правило рук здесь
    молчит: его источник — id исключения (shares)."""
    rules, nodes, worn = bonus_rules(cat), [], []
    for gid, v, src in _boosts(hero, [p for p, _ in pairs]):
        if v and gid in rules and _reaches(rules[gid], cls):
            out, x = (worn, (src, gid)) if isinstance(src, int) else (nodes, src)
            if x not in out:
                out.append(x)
    return nodes, worn


def away(cat, cls, hero):
    """Узлы героя, что отдают бонусы предмета класса cls не ему («Талисман некроманта»: бонусы амулета — приспешникам):
    [id узла]. Пусто — бонусы герою."""
    rules = bonus_rules(cat)
    return [node for gid, v, node in _boosts(hero, ()) if v > 0 and (rules.get(gid) or {}).get('to') and _reaches(rules[gid], cls)]


# --- слова ------------------------------------------------------------------------------------------------------------

def item_name(cat, x):
    """Как назвать предмет в строке: уникальный — именем, остальной — базой (у класса строкой — словом клиента)."""
    if isinstance(x, str):
        return class_word(cat, x)
    x = x or {}
    import gamedata
    if (x.get('rarity') or '').lower() == 'unique' and x.get('name'):
        return gamedata.item_words(cat, x)[0]
    # у волшебного предмета строка базы — его полное имя («Принуждающий Скипетр стоика деспота»): база — из данных игры
    return gamedata.base_word(cat, x) or x.get('base') or x.get('name') or class_word(cat, x.get('cls_id'))


def class_word(cat, cls):
    """Класс словом клиента («Скипетры»): страница на другом языке покажет его словом своего клиента (i18n.Names)."""
    import herostats
    return herostats.class_word(cat, cls) if cls else '?'


RE_SPACE = re.compile(r'\s+')


def moved_words(cat, item):
    """Переезд строкой под шапкой окна: надетое в основной руке item перекладывают во вторую (Rules.shifts)."""
    return tr('во вторую руку: %s') % item_name(cat, item)


def words(rules, fit, item, slot_names=None):
    """Ответ fit словами: {'why' — коротко, для кнопки руки (3–4 слова); 'line' — строка под шапкой окна сравнения}.
    slot_names — {MAIN: название слота основной руки, OFF: второй}. None — сказать нечего (ok)."""
    if not fit or fit['state'] == 'ok':
        return None
    cat = rules.cat
    names = slot_names or {}
    other = fit.get('other')
    if fit['state'] == 'swap':
        w = tr('уйдёт: %s') % item_name(cat, fit.get('gone'))
        return {'why': w, 'line': w}
    code, about = fit.get('code'), fit.get('about')
    if code == 'two':
        why = tr('оружие двуручное')
    elif code == 'same':
        why = tr('%s парой не носят') % class_word(cat, about)
    elif code == 'off-no':
        why = tr('%s во вторую руку не надеть') % item_name(cat, about)
    elif code == 'main-no':
        why = tr('%s в основную руку не надеть') % item_name(cat, about)
    elif code == 'to-main':
        why = tr('«%s» пусто — игра наденет туда') % (names.get(MAIN) or '?')
    elif code == 'there':
        why = tr('уже надет: «%s»') % (names.get(fit.get('otherHand')) or '?')
    elif code == 'kind':
        why = tr('парой носят только оружие одного вида')
    elif code == 'need':
        why = tr('нужен узел «%s»') % (rules.names.get(about) or about)
    elif code == 'unique':
        why = tr('%s — только не уникальные') % class_word(cat, cls_of(item))
    elif code == 'unknown':
        why = tr('правила рук для «%s» нет — проверьте в игре') % class_word(cat, about)
        return {'why': why, 'line': why}
    elif code == 'only':
        import i18n
        off = item if fit.get('hand') == OFF else other
        both = MAIN in ((rules.rec(off) or {}).get('hands') or ())      # жезл: в основную он встаёт и без лука
        say = tr('%s во вторую руку — только с: %s') if both else tr('%s наденутся только с: %s')
        why = say % (class_word(cat, cls_of(off)), i18n.join(', ', [class_word(cat, c) for c in about or ()]))
    else:
        main, off = (item, other) if fit.get('hand') == MAIN else (other, item)
        why = tr('%s и %s вместе не носят') % (class_word(cat, cls_of(main)), class_word(cat, cls_of(off)))
    line = why
    if other is not None and code not in ('to-main', 'there') and not isinstance(about, dict):
        # что в другой руке: «Скипетры парой не носят · «Оружие»: Скипетр стоика» — каждая часть переводится сама; предмету,
        # которого в эту руку не пустит он сам, другая рука не мешает
        line = why + ' · «' + (names.get(fit.get('otherHand')) or '?') + '»: ' + item_name(cat, other)
    return {'why': why, 'line': line}
