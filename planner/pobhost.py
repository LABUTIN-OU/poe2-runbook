# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Счёт урона Path of Building (PoE2) — отдельный процесс программы, без его окна.

Path of Building — чужая свободная программа (MIT, NOTICE.md). Здесь она не переписана, а запущена: её же интерпретатор Lua
(lua51.dll) открыт через ctypes, её файлы лежат одним архивом. Свой процесс — потому что счёт держит 300–400 МБ и может упасть,
а окно программы от этого падать и ждать не должно (кто его запускает и что делает без него — pobcount.py).

Что можно этому процессу:
  * читать — только файлы своего архива: open, dofile и require у счёта заменены, настоящих у него нет;
  * писать, запускать программы, ходить в сеть, звать библиотеки Windows — ничего: этих функций у счёта нет;
  * слова игрока (названия и строки предметов, чужой план) идут счёту строками-данными и кодом не становятся.

Разговор — по каналу (multiprocessing.connection), сообщение — JSON. Герой приходит словами программы (pobcount.describe: ключи камней,
id узлов, английские строки предметов), в сборку Path of Building его превращает этот файл (hero_xml), а спрашивает о нём
pobhost.lua: всё, что программа знает о чужом формате, — в этих двух файлах. Процесс сам не считает урон героя одним числом: он отдаёт числа каждого умения, а что из них урон, решает
pobcount по своим правилам."""
import contextlib
import ctypes
import json
import os
import re
import sys
import zipfile
from xml.sax.saxutils import escape, quoteattr

DLLS = ('lua51.dll', 'lua-utf8.dll')
# функция Lua из Python. Ответ — все 64 бита: ctypes кладёт c_int в половину регистра, а Lua читает его целиком
CFUNCTION = ctypes.CFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p)
GLOBALS = -10002                # LUA_GLOBALSINDEX (Lua 5.1)
SAID = 4000                     # сколько последних символов вывода счёта помнить — для журнала ошибок
# Мусора (МБ) у счёта, пока его не убирают. Посреди вопроса уборка дороже всего, поэтому её место — между ними: в паузе — когда его больше LITTLE,
# перед фоновым вопросом — когда больше SPARE. MOST — столько его бывает с вопросом, который идёт без уборки: с большим убирает и он сам
LITTLE, SPARE, MOST = 16, 150, 500
EACH = 12                       # сколько его даёт один вариант вопроса: у чародея — столько, у стрелка — два
WORK = 4                        # во сколько раз больше памяти обходит шаг уборки, чем в нём названо (setstepmul в pobhost.lua: 400)
TURN = 256                      # шаг уборки в паузе, КБ: меньше миллисекунды — вопрос, который пришёл посреди него, этого не заметит


def blocks():
    """Код Lua программы (pobhost.lua) по кускам: {имя: код}. Номера строк в ошибках счёта — строки этого файла."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pobhost.lua'), encoding='utf-8') as f:
        first, *rest = re.split(r'^--== (\w+)\n', f.read(), flags=re.M)
    out, line = {}, first.count('\n')
    for name, code in zip(rest[::2], rest[1::2]):
        out[name] = '\n' * (line + 1) + code
        line = out[name].count('\n')
    return out


class Broken(Exception):
    """Счёт сказал ошибку Lua или не запустился."""


class Lua:
    """Интерпретатор счёта: lua51.dll Path of Building через ctypes. home — папка с библиотеками и архивом."""

    def __init__(self, home, core):
        self.files = zipfile.ZipFile(core)
        self.names = set(self.files.namelist())
        self.seen = {}
        d = self.dll = ctypes.CDLL(os.path.join(home, DLLS[0]))
        ptr, text, num, size = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_size_t
        for name, res, args in (('luaL_newstate', ptr, []), ('luaL_openlibs', None, [ptr]),
                                ('luaL_loadbuffer', num, [ptr, text, size, text]), ('lua_pcall', num, [ptr, num, num, num]),
                                ('lua_tolstring', ptr, [ptr, num, ctypes.POINTER(size)]), ('lua_settop', None, [ptr, num]),
                                ('lua_pushlstring', None, [ptr, text, size]), ('lua_setfield', None, [ptr, num, text]),
                                ('lua_pushcclosure', None, [ptr, ptr, num])):
            fn = getattr(d, name)
            fn.restype, fn.argtypes = res, args
        self.state = d.luaL_newstate()
        if not self.state:
            raise Broken('no memory for Lua')
        d.luaL_openlibs(self.state)
        self.live = self.was = 0.0      # МБ: сколько памяти счёт держит на самом деле (сразу после уборки) и сколько мусора было перед прошлым вопросом
        self._keep = CFUNCTION(self._read)
        d.lua_pushcclosure(self.state, ctypes.cast(self._keep, ptr), 0)
        d.lua_setfield(self.state, GLOBALS, b'__read')
        self.utf8 = ctypes.CDLL(os.path.join(home, DLLS[1]))
        d.lua_pushcclosure(self.state, ctypes.cast(self.utf8.luaopen_utf8, ptr), 0)
        d.lua_setfield(self.state, GLOBALS, b'__utf8')

    def _string(self, state, at):
        n = ctypes.c_size_t()
        p = self.dll.lua_tolstring(state, at, ctypes.byref(n))
        return ctypes.string_at(p, n.value) if p else None

    def _read(self, state):
        """Функция Lua __read(путь в архиве) -> содержимое или nil. state — стек того, кто позвал (у сопрограммы он свой).
        Ошибок наружу не бросает."""
        try:
            name = (self._string(state, 1) or b'').decode('utf-8', 'replace')
            if name not in self.names:
                return 0
            data = self.files.read(name)
            self.seen[name] = len(data)
            self.dll.lua_pushlstring(state, data, len(data))
            return 1
        except Exception:           # noqa: BLE001 — в кадре Lua: исключению Python уходить некуда
            return 0

    def run(self, code, **data):
        """Выполнить код счёта; data — строки-данные, что станут глобальными именами. Ответ — строка или None."""
        d, state = self.dll, self.state
        for key, value in data.items():
            raw = value if isinstance(value, bytes) else str(value).encode('utf-8')
            d.lua_pushlstring(state, raw, len(raw))
            d.lua_setfield(state, GLOBALS, key.encode('ascii'))
        raw = code.encode('utf-8')
        failed = d.luaL_loadbuffer(state, raw, len(raw), b'=pobhost.lua') or d.lua_pcall(state, 0, 1, 0)
        got = self._string(state, -1)
        d.lua_settop(state, 0)
        got = got.decode('utf-8', 'replace') if got is not None else None
        if failed:
            raise Broken((got or '?')[:SAID])
        return got

    def waste(self):
        """Сколько у счёта мусора, МБ."""
        heap = float(self.run('return __collect("count")')) / 1024
        self.live = min(self.live, heap)
        return heap - self.live

    def tidy(self, step=TURN):
        """Шаг уборки памяти, КБ. -> кончилась ли она."""
        return self.run('return __collect("step", %d) and "1" or nil' % step) is not None

    def sweep(self):
        """Убрать всё сразу (десятая доля секунды) и узнать, сколько памяти счёт держит на самом деле."""
        self.run('__collect("collect")')
        self.live += self.waste()

    @contextlib.contextmanager
    def unswept(self, variants):
        """Вопрос из стольких вариантов — без уборки памяти, когда мусора с ним станет не больше MOST; мешает накопленный — сначала убрать его."""
        need = variants * EACH
        if need <= MOST < need + self.waste():
            self.sweep()
        on = need + self.waste() <= MOST
        if on:
            self.run('__collect("stop")')
        try:
            yield
        finally:
            if on:
                self.run('__collect("restart")')

    def pay(self):
        """Перед фоновым вопросом, когда мусора больше SPARE: шаг уборки по тому, сколько его прибавилось. Вопросы подряд пауз не оставляют, и без
        этого его было 20 ГБ за три минуты."""
        was, self.was = self.was, self.waste()
        # цикл обходит всё живое: столько шага на мегабайт мусора — и он кончится, пока мусора прибавится ещё на SPARE
        if self.was > SPARE and self.tidy(max(TURN, int(1024 * self.live / WORK / SPARE * (self.was - was)))) and self.waste() > SPARE:
            self.sweep()                # убрано всё, а памяти столько же: живого стало больше — узнать, сколько

    def boot(self, lines=()):
        """Открыть Path of Building без окна (его же HeadlessWrapper.lua). lines — строки игры, которых он не знает (кусок OWN)."""
        code = blocks()
        self.run(code['FENCE'])
        self.run(code['OWN'], OWN_LINES=json.dumps(list(lines), ensure_ascii=False))
        self.run(code['SPARE'])
        self.run('dofile("HeadlessWrapper.lua")')
        if self.run('return build and "1" or nil') is None:
            raise Broken('did not start: ' + (self.run('return __said()') or '')[-SAID:])
        self.run(code['ASK'])
        self.sweep()

    def call(self, what, question=None):
        """Вопрос счёту: функция what (pobhost.lua, кусок ASK) и то, что ей сказать, — словарями."""
        got = self.run('return __call(WHAT, TEXT)', WHAT=what, TEXT=json.dumps(question or {}, ensure_ascii=False))
        return json.loads(got) if got else None


# --- герой программы -> сборка Path of Building --------------------------------------------------------------------------
# места надетого (herostats.hero_keys) -> места Path of Building; гнёзда дерева — jewels/<узел>
PLACES = {'weapon/': 'Weapon 1', 'offhand/': 'Weapon 2', 'helmet/': 'Helmet', 'body/': 'Body Armour', 'gloves/': 'Gloves',
          'boots/': 'Boots', 'belt/': 'Belt', 'amulet/': 'Amulet', 'ring1/': 'Ring 1', 'ring2/': 'Ring 2', 'ring3/': 'Ring 3',
          'flask-life/': 'Flask 1', 'flask-mana/': 'Flask 2', 'charms/1': 'Charm 1', 'charms/2': 'Charm 2',
          'charms/3': 'Charm 3', 'coins/1': "Prospero's Coin 1", 'coins/2': "Prospero's Coin 2"}
JEWEL = 'jewels/'
NAMED = ('rare', 'unique')              # у предмета такой редкости первая строка — его имя
RE_PLAIN = re.compile(r'[\x00-\x1f\x7f{}^]+')   # строки игры таких знаков не знают; у счёта они — свои пометки
LONG = 400                              # строка предмета длиннее — не строка игры
BASES = 'Metadata/Items/'               # с чего игра начинает номер базы: в каталоге программы этого начала нет
GIVES = 'Runbook: grants %s %d'         # умение предмета — своей строкой (pobhost.lua: own): по id, названия у счёта бывают свои


def plain(text):
    """Строка игрока для счёта: одна, без его служебных знаков."""
    return RE_PLAIN.sub(' ', str(text or '')).strip()[:LONG]


def item_text(item):
    """Предмет текстом, который читает Path of Building. item — {rarity, name?, base, id?, ilvl?, quality?, radius?, fixed — строки
    базы, рун и зачарований, lines — остальные, tags? — метки его свойств (все — у первой строки: предмет счёт считает по метке один
    раз), gives? — умения, что он даёт: [id, уровень]}; строка руны — ['rune', текст]; id — номер
    базы, когда её названием игра зовёт и другую: по одному названию он взял бы первую."""
    rarity = str(item.get('rarity') or 'magic').lower()
    out = ['Rarity: ' + (rarity.upper() if rarity in ('normal', 'magic', 'rare', 'unique') else 'MAGIC')]
    if rarity in NAMED:
        out.append(plain(item.get('name')) or 'Item')
    out.append(plain(item.get('base')))
    if item.get('id'):
        out.append('Base Type Id: ' + plain(BASES + re.sub('^' + BASES, '', str(item['id']), flags=re.I)))
    for name, key in (('Item Level', 'ilvl'), ('Quality', 'quality')):
        if item.get(key):
            out.append('%s: %d' % (name, int(item[key])))
    if item.get('radius'):
        out.append('Radius: ' + plain(item['radius']))
    fixed = [('{rune}' if kind == 'rune' else '') + plain(text) for kind, text in item.get('fixed') or ()]
    fixed += [GIVES % (plain(sid), int(level)) for sid, level in item.get('gives') or ()]
    out.append('Implicits: %d' % len(fixed))
    lines, tags = [plain(text) for text in item.get('lines') or ()], ','.join(re.sub('[^a-z_]', '', t) for t in item.get('tags') or ())
    own = next((n for n, (kind, _text) in enumerate(item.get('fixed') or ()) if kind == 'implicit'), None)
    if tags and (lines or own is not None):
        rows, n = (lines, 0) if lines else (fixed, own)
        rows[n] = '{tags:%s}%s' % (tags, rows[n])
    return '\n'.join(out + fixed + lines)


def place(key):
    """Место программы для счёта: ('slot', имя места) или ('node', id гнезда)."""
    key = str(key)
    return ('node', key[len(JEWEL):]) if key.startswith(JEWEL) else ('slot', PLACES.get(key, key))


BEASTS = 'BeastCompanion'                # список приручённых зверей в сборке; второй — призраков (Spectre)


class Names:
    """Ключи программы -> имена счёта (R.names): камни и умения, узлы дерева, классы. Чего счёт не знает — в lost. tame — научить его
    монстру по числам игры (pobhost.lua: R.tame)."""

    def __init__(self, table, tame=None):
        self.table, self.lost, self.tame = table, [], tame or (lambda _bound: None)
        if 'effects' not in table:
            table['effects'] = {one[3]: one for one in table['gems'].values()}

    def node(self, nid):
        got = self.table['nodes'].get(str(nid)) or (int(nid) if str(nid).isdigit() else None)
        if got is None:
            self.lost.append(['node', str(nid)])
        return got

    def entry(self, key, ids=()):
        """Запись камня у счёта или None. ids — id умений игры: они у программы и счёта одни, а ключ камня бывает и чужой
        («Elemental Penetration» — три ключа у игры и один у счёта; ключ «Снайпера» у счёта носит «Воин»)."""
        got = self.table['gems'].get(str(key))
        if got and (not ids or got[3] in ids):
            return got
        same = next((self.table['effects'][s] for s in ids or () if s in self.table['effects']), None)
        return same or (None if any(s in self.table['skills'] for s in ids or ()) else got)

    def gem(self, key, ids=()):
        """Камень: атрибуты его записи в сборке или None; умение без камня — по его id."""
        got = self.entry(key, ids)
        if got:
            return 'gemId=%s variantId=%s' % (quoteattr(got[0]), quoteattr(got[1] or ''))
        sid = next((s for s in ids or () if s in self.table['skills']), None)
        if sid:
            return 'skillId=%s' % quoteattr(sid)
        self.lost.append(['gem', str(key)])
        return None

    def monster(self, ids, name, bound=None):
        """Монстр name, которого игрок выбрал для умения с id ids: (список сборки, id монстра) или None. Одним именем игра зовёт и
        нескольких — тогда тот, что занимает меньше духа: он слабее, и урон не выйдет больше настоящего. bound — он же числами
        игры (pobcount.describe): нужен, когда такого зверя или призрака у счёта нет."""
        kind = next((self.table['chosen'][s] for s in ids or () if s in self.table['chosen']), None)
        rows = self.table['monsters'].get(str(name)) or () if kind else ()
        if kind == BEASTS:
            rows = [r for r in rows if r[2] == 'Beast']
        rows = rows or [r for r in [kind and bound and self.tame(bound)] if r]
        if not rows:
            self.lost.append(['monster', str(name)])
            return None
        return kind, min(rows, key=lambda r: (r[1], r[0]))[0]


def hero_xml(hero, names):
    """Герой программы — сборкой Path of Building: (XML, {место: номер предмета}, умения, что счёт добавит сам, с их
    поддержками, все узлы героя — вместе с узлами его предметов). Герой — pobcount.describe."""
    cls = names.table['classes'].get(str(hero.get('class')))
    if not cls:
        raise Broken('unknown class')
    asc = str(hero.get('ascendancy') or '')
    asc = asc if asc in cls[1] else ''
    nodes = [n for n in map(names.node, hero.get('nodes') or ()) if n]
    attrs = {'strength': [], 'dexterity': [], 'intelligence': []}
    for nid, attr in (hero.get('attrs') or {}).items():
        node = names.table['nodes'].get(str(nid)) or (int(nid) if str(nid).isdigit() else None)
        if node and attr in attrs:
            attrs[attr].append(str(node))
    items, slots, sockets, numbers = [], [], [], {}
    for n, (key, item) in enumerate(sorted((hero.get('items') or {}).items()), 1):
        numbers[key] = n
        items.append('<Item id="%d">\n%s\n</Item>' % (n, escape(item_text(item))))
        kind, at = place(key)
        if kind == 'node':
            node = names.node(at)
            if node:
                sockets.append('<Socket nodeId="%d" itemId="%d"/>' % (node, n))
        else:
            slots.append('<Slot name=%s itemId="%d" active="%s"/>' % (quoteattr(at), n, 'false' if item.get('idle') else 'true'))
    groups, granted, called = [], [], {}
    for n, s in enumerate(hero.get('skills') or ()):
        whom = names.monster(s.get('ids'), s['monster'], s.get('bound')) if 'monster' in s else ()
        if whom is None:                # без своего монстра счёт взял бы чужого
            continue
        if whom:
            called[whom] = None
        if s.get('own') is False:       # умение предмета или узла счёт добавит сам
            known = [(names.entry(x['gem'], x.get('ids')), x.get('level') or 1) for x in s.get('supports') or ()]
            granted.append({'ids': list(s.get('ids') or ()), 'label': str(n), 'minion': whom[1] if whom else None,
                            'call': s.get('call'), 'time': s.get('time'),
                            'supports': [{'id': g[2], 'level': int(level)} for g, level in known if g]})
            continue
        supports = [(names.gem(x['gem'], x.get('ids')), x.get('level') or 1) for x in s.get('supports') or ()]
        gem = names.gem(s.get('gem'), s.get('ids'))
        if not gem:
            continue
        rows = ['<Gem %s level="%d" quality="%d" enabled="true" count="%d"%s/>'
                % (gem, max(1, int(s.get('level') or 1)), int(s.get('quality') or 0), max(1, int(s.get('count') or 1)),
                   ''.join(' %s=%s' % (key, quoteattr(whom[1])) for key in ('skillMinion', 'skillMinionCalcs') if whom))]
        # камень умения в гнезде мета-умения — со своим уровнем
        rows += ['<Gem %s level="%d" quality="0" enabled="true" count="1"/>' % (g, int(level)) for g, level in supports if g]
        on = s.get('sets') or (1, 2, 3)
        groups.append('<Skill enabled="true" mainActiveSkill="1" label="%d" %s>%s</Skill>'
                      % (n, ' '.join('set%d="%s"' % (i, 'true' if i in on else 'false') for i in (1, 2, 3)), ''.join(rows)))
    config = []
    for key, value in sorted((hero.get('config') or {}).items()):
        said = ('boolean="%s"' % str(value).lower() if isinstance(value, bool) else 'number="%s"' % float(value)
                if isinstance(value, (int, float)) else 'string=%s' % quoteattr(plain(value)))
        config.append('<Input name=%s %s/>' % (quoteattr(plain(key)), said))
    mine = [plain(x) for x in hero.get('lines') or ()]
    if mine:
        config.append('<CustomModifierBlock enabled="true" title="Default">\n%s\n</CustomModifierBlock>' % escape('\n'.join(mine)))
    sets = ''.join('<WeaponSet%d nodes="%s"/>' % (int(k), ','.join(str(x) for x in map(names.node, v) if x))
                   for k, v in sorted((hero.get('nodeSets') or {}).items()))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<PathOfBuilding2><Build level="%d" targetVersion="0_1" className=%s '
            'mainSocketGroup="1" viewMode="CALCS" characterLevelAutoMode="false">%s</Build>'
            '<Tree activeSpec="1"><Spec treeVersion=%s classInternalId="%d" ascendancyInternalId=%s secondaryAscendClassId="0" '
            'nodes="%s" masteryEffects="">%s<Overrides><AttributeOverride strNodes="%s" dexNodes="%s" intNodes="%s"/></Overrides>'
            '<Sockets>%s</Sockets></Spec></Tree>'
            '<Skills activeSkillSet="1"><SkillSet id="1">%s</SkillSet></Skills>'
            '<Items activeItemSet="1">%s<ItemSet id="1" weaponSet="%d">%s</ItemSet></Items>'
            '<Config activeConfigSet="1"><ConfigSet id="1" title="Default">%s</ConfigSet></Config></PathOfBuilding2>'
            % (min(100, max(1, int(hero.get('level') or 1))), quoteattr(str(hero.get('class'))),
               ''.join('<%s id=%s/>' % (kind, quoteattr(mid)) for kind, mid in called), quoteattr(names.table['tree']),
               int(cls[0]), quoteattr(asc), ','.join(map(str, nodes)), sets, ','.join(attrs['strength']),
               ','.join(attrs['dexterity']), ','.join(attrs['intelligence']), ''.join(sockets), ''.join(groups), ''.join(items),
               int(hero.get('set') or 1), ''.join(slots), ''.join(config)), numbers, granted,
            nodes + [n for n in map(names.node, hero.get('anoint') or ()) if n])


class Host:
    """Открытый счёт и герой в нём: сообщения программы (pobcount.Link) — его вопросы. lines — строки игры, которым программа
    учит счёт (OWN)."""

    def __init__(self, home, core, lines=()):
        self.lua = Lua(home, core)
        self.lua.boot(lines)
        self.table = self.lua.call('names')

    def hero(self, q):
        names = Names(self.table, lambda bound: self.lua.call('tame', bound))
        xml, numbers, granted, nodes = hero_xml(q['about'], names)
        got = self.lua.call('open', {'xml': xml, 'fields': q['fields'], 'stats': q.get('stats') or [], 'granted': granted, 'nodes': nodes,
                                     'traits': q.get('traits') or [], 'lasting': q.get('lasting') or [], 'again': bool(q.get('again'))})
        seen = {key: (got.get('items') or {}).get(str(n)) for key, n in numbers.items()}
        names.lost += [['skill', label] for label in got.get('missing') or ()]
        keys = {'slot:' + place(key)[1]: key for key in numbers if place(key)[0] == 'slot'}
        for s in got.get('skills') or ():               # умение даёт предмет — место этого предмета, как его зовёт программа
            s['item'] = keys.get('slot:%s' % s.pop('slot', None))
        return {'skills': got.get('skills') or [], 'stats': got.get('stats') or [], 'lost': names.lost,
                'strange': {k: x['strange'] for k, x in seen.items() if x and x.get('strange')},
                'unknown': sorted(k for k, x in seen.items() if not x or not x.get('base'))}

    def ask(self, q):
        variants = []
        for v in q['variants']:
            one = {}
            for key, item in (v.get('swap') or {}).items():
                kind, at = place(key)
                if kind == 'node':
                    at = str(self.table['nodes'].get(at) or at)
                one.setdefault({'slot': 'swap', 'node': 'nodes'}[kind], {})[at] = item_text(item) if item else False
            if v.get('plus'):
                one['plus'] = [plain(x) for x in v['plus']]
            if v.get('spare'):
                one['spare'] = True
            if v.get('foe'):
                one['foe'] = {str(k): float(x) for k, x in v['foe'].items()}
            if v.get('later'):
                late, nodes = v['later'], self.table['nodes']
                one['later'] = {'levels': int(late['levels']), 'gems': [[str(int(n)), int(level)] for n, level in late['gems']],
                                'nodes': [x for x in (nodes.get(str(n)) or (int(n) if str(n).isdigit() else None) for n in late['nodes']) if x]}
            variants.append(one)
        with self.lua.unswept(len(variants)):
            return self.lua.call('ask', {'aims': q['aims'], 'spare': q.get('spare') or [], 'fields': q['fields'], 'variants': variants,
                                         'spells': bool(q.get('spells'))})

    def scan(self, q):
        return self.lua.call('scan', {'aims': q['aims'], 'fields': q['fields'], 'lines': [[plain(x) for x in lines] for lines in q['lines']]})

    def read(self, q):
        return self.lua.call('read', {'items': [item_text(x) for x in q.get('items') or ()],
                                      'lines': [plain(x) for x in q.get('lines') or ()]})


# --- разговор с программой -----------------------------------------------------------------------------------------------
ARG = '--damage-count'
REST = 0.02             # сколько ждать вопроса, прежде чем убирать память


def alone(pid):
    """Программы больше нет — нет и счёта: ждать её конца в своём потоке (канал рвётся и сам, но счёт может быть занят)."""
    import threading
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    owner = kernel.OpenProcess(0x00100000, False, pid)          # SYNCHRONIZE
    if owner:
        threading.Thread(target=lambda: (kernel.WaitForSingleObject(ctypes.c_void_p(owner), 0xFFFFFFFF), os._exit(0)),
                         daemon=True).start()


def pace(calm):
    """Фоновый вопрос и уборка уступают игре; вопрос окна — нет: его ответа игрок ждёт."""
    ctypes.windll.kernel32.SetThreadPriority(ctypes.c_void_p(-2), -1 if calm else 0)        # этот поток: ниже обычного, обычный


def refusal(e, **more):
    """Ответ «не смог»."""
    return json.dumps(dict(more, ok=False, why=('%s: %s' % (type(e).__name__, e))[:SAID])).encode('utf-8')


def serve(conn, host):
    """Отвечать на вопросы, пока канал открыт. Память счёта убирается между вопросами, маленькими шагами: в паузе — пока мусора не останется
    LITTLE, перед фоновыми вопросами подряд — Lua.pay. Не понял вопроса — это ответ; всё прочее (программа закрыла канал, упала библиотека
    Lua) — конец счёта: main."""
    busy, lua = {'hero': host.hero, 'ask': host.ask, 'read': host.read, 'scan': host.scan}, host.lua
    while True:
        pace(True)
        rest, done = REST, 0
        while done < 2 and lua.waste() > LITTLE and not conn.poll(rest):
            done, rest = done + lua.tidy(), 0
        if done == 2:                   # два цикла в тишине, а памяти столько же: это не мусор, а живое — у другого героя его другое число
            lua.live += lua.waste()
        q = json.loads(conn.recv_bytes().decode('utf-8'))
        pace(q.get('calm'))
        if q.get('calm'):
            lua.pay()
        try:
            got = json.dumps({'ok': True, 'got': busy[q['do']](q)}, ensure_ascii=False).encode('utf-8')
        except (Broken, KeyError, TypeError, ValueError, IndexError) as e:
            got = refusal(e)
        conn.send_bytes(got)


def own_lines(path):
    """Строки игры из файла правил path; файла нет или он испорчен — ни одной (правил тогда нет и у программы: pobcount.Rules). Файл держит
    другая программа — подождать (datafile.Patient), а не дождались — отказ: без своих строк урон был бы другим."""
    import datafile
    try:
        return json.loads(datafile.Patient()(path).decode('utf-8')).get('lines') or [] if path else []
    except (FileNotFoundError, ValueError, AttributeError):
        return []


def main(argv):
    """argv — [канал (число системы), папка счёта, файл правил или '']: запуск из pobcount.Link. Игрок этого процесса не видит, и окон об
    ошибках у него нет: сломался — сказал программе (over) и кончился, а она поднимет новый."""
    from multiprocessing.connection import PipeConnection
    ctypes.windll.kernel32.SetErrorMode(0x8003)     # SEM_FAILCRITICALERRORS, NOGPFAULTERRORBOX, NOOPENFILEERRORBOX
    conn = PipeConnection(int(argv[0]))
    alone(os.getppid())
    try:
        host = Host(argv[1], os.path.join(argv[1], 'core.zip'), own_lines(argv[2] if len(argv) > 2 else ''))
        conn.send_bytes(b'{"ok": true}')
        serve(conn, host)
    except Exception as e:      # noqa: BLE001 — сломался счёт или программа закрыла канал: прощаться не с кем
        with contextlib.suppress(OSError):
            conn.send_bytes(refusal(e, over=True))


if __name__ == '__main__':
    if len(sys.argv) in (4, 5) and sys.argv[1] == ARG:
        main(sys.argv[2:])
