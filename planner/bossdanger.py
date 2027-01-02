# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Насколько босс опасен герою: уровень (слова окна путевого камня), удары трёх видов — «убьёт», «может убить», «не
убьёт» — долей от запаса героя (здоровье, энергощит и рунический барьер), защита босса (его сопротивления); на шаге карт — сколько боссов тира
какого вида. У боя одна задача — показать сложность и риск (слова автора после сборки 102): ступени «как защититься»
здесь нет — улучшаться герой идёт в «Крафт».

Числа ударов — только из каталога (catalog/data/<версия>/bosses.json.gz: сохранённый расчёт раздела «Боссы» сайта,
сборщик catalog/build_bosses.py; верх и низ разброса); числа героя — модель «Крафта» (craftdesk.Desk.totals). Правила —
задание work/bestiary/TASK-boss-kinds-2026-12-03.md (макет work/bestiary/boss-notes-mock, принят автором):

  число удара      — урон по герою; броня режет физический удар A / (A + 10 × D), не больше 90%; сопротивление — не
                     выше предела; у урона во времени ни крита, ни брони. Хаос снимает энергощит вдвое (вики игры,
                     «Energy shield»): удар снимает O + C + min(C, щит / 2) — хаос C ложится на щит первым (порядок типов
                     в ударе неизвестен), остальное O — как есть; урон во времени и луч — щит уходит со скоростью O + 2C,
                     здоровье — O + C. Иммунитет к хаосу: урон хаосом 0, здоровье 1. Рунический барьер — последний
                     запас: смертельный урон идёт в него вместо здоровья (подсказка игры «Рунический барьер»), любым
                     типом — как есть, хаос вдвое его не снимает; барьер, который урон обходит (руна), запасу не прибавляет;
  черты героя      — строки узлов и надетого, что меняют сам удар или запас (heromodel.traits, раздел taken таблицы статов):
                     «N% урона проходит мимо энергощита» — эта доля b снимает здоровье сразу: удар убивает и тогда, когда щит
                     ещё цел, а b × (O + C) не меньше здоровья; «Reserves N% of Life» — запас без занятого здоровья; «N% физического
                     урона принимается как урон хаосом» — до брони и сопротивлений (один урон меняет тип один раз; случайная
                     стихия — та, от которой защита героя слабее); предел брони, больший крит и урон по герою, отдельно —
                     больший урон во времени; энергощит, который герой жертвует сам, как только он полон, — не запас;
                     «Постепенный урон обходит ваш энергетический щит» — b только у урона во времени, вся; «Удары по вам
                     разрушают броню» — брони против ударов нет (ломает ли удар её раньше, чем бьёт, неизвестно: худшее);
                     «N% брони также применяется к урону от стихий», «N% уклонения также дарует уменьшение урона хаосом» — эта
                     доля гасит удар, как броня физический: A / (A + 10 × D), где D — урон этого вида, до сопротивления (Path of
                     Building, CalcDefence); уменьшение физического урона сверх брони — вместе с ней не больше её предела;
  три меры удара   — hi: сильнейшее попадание с критом (+30%; у серии критует каждое попадание) — число строки; top:
                     сильнейшее без крита; lo: слабейшее без крита (низ разброса). Свойства камня — на все три (прибавка к
                     бонусу крита — только на hi);
  вид удара        — «убьёт» (one): пропуск равен смерти — lo снимает всё; луч — слабейшими попаданиями за ONE_HITS;
                     урон во времени — слабейший за ONE_SECONDS с; серия и комбинация — одним слабейшим попаданием.
                     «Может убить» (may): hi снимает всё — «от N%» (N — lo), если и top снимает, иначе «только критом»;
                     луч — сильнейшими за BEAM_HITS попаданий («убьют a–b попаданий»); урон во времени — сильнейший за
                     DOT_SECONDS с («убьёт за a–b с»); серия — вся серия сильнейшими. «Не убьёт» (safe) — остальное;
  частые попадания — луч, что бьёт чаще ONE_HITS раз в секунду (often: ограда Яманры — каждые 0,1 с): число файла — уже за
                     секунду (catalog/build_bosses.py, OFTEN), вид и слова — как у урона во времени. Но это попадания:
                     прибавки камня, пробивание и щит — по их правилам, броня — как против одного удара на всю сумму
                     (сторона худшего); крит в сумме десятков попаданий теряется — его нет;
  уровень          — СМЕРТЕЛЬНО: есть удар «убьёт»; ТЯЖЕЛО: есть «может убить»; СНОСНО: самый сильный (число строки) от
                     половины запаса; ЛЕГКО — меньше. Тир: СМЕРТЕЛЬНО — боссов с «убьёт» половина и
                     больше; ТЯЖЕЛО — есть босс с «убьёт» или «может убить»; дальше — по уровням боссов;
  удар из кусков   — у части ударов каталог держит несколько кусков (большой — холодом, второй — наполовину физический;
                     удар и горящая земля после него): какой герою хуже, решают его сопротивления и броня. Строка удара —
                     одна, её числа — худшего куска для этого героя: сначала по виду, потом по проценту (worst_piece);
  строки           — «убьёт», «может убить», «не убьёт», внутри — по убыванию процента; у строки — чем бьёт (типы урона,
                     больший вклад первым.

Низа разброса в файле нет (каталог формата 1) — вид удара не выдумывается: боя без счёта нет, блок говорит «данных об
ударах нет». Слов страницы здесь нет: модуль отдаёт числа, имена (на языке страницы, из каталога) и что сделать; слова —
у страницы «Игра» (index.html, T())."""
import math
from pathlib import Path

ELEMS = ('fire', 'cold', 'lightning', 'chaos')
RANDOM = ('fire', 'cold', 'lightning')      # «as Damage of a Random Element»: стихии
ARMOUR = 10.0           # броня A гасит долю удара D: A / (A + ARMOUR × D) — любого, и босса, и обычного монстра (то же число — effect.times
                        # брони в таблице статов; сверено с окном персонажа автора 2026-12-01: 231 брони на 25-м уровне — 33%)
TYPES = ('physical',) + ELEMS        # типы урона по порядку сайта (колонка «Тип урона»)
LEVELS = ('easy', 'fair', 'hard', 'deadly')
KINDS = ('one', 'may', 'safe')       # вид удара: убьёт, может убить, не убьёт
ONE_HITS = 3            # луч «убьёт» — слабейшими попаданиями за столько (слова автора 2026-12-03: «я бы сказал что за 3»)
ONE_SECONDS = 1         # урон во времени «убьёт» — слабейший за столько секунд («ваншотом 1 секунду»)
BEAM_HITS = 6           # луч «может убить» — сильнейшими попаданиями за столько
DOT_SECONDS = 3         # урон во времени «может убить» — сильнейший за столько секунд
CRIT_CHANCE = 0.05      # шанс крита у удара монстра (Path of Building: enemyCritChance)
TOP = 5                 # защиту от босса меряют по стольким его сильнейшим ударам (strongest)
AHEAD = (-1, 6)         # и боссами, чей уровень боя — от уровня зоны героя − 1 до + 6
MAPS_TOP = 80           # выше этого уровня зоны ударов боссов карт в расчёте нет
PER_SECOND = ('dot', 'often')       # число удара — за секунду: урон во времени и частые попадания

_FILES = {}


def load(cat):
    """Удары боссов из каталога (bosses.json.gz в папке версии каталога) или None — файла нет. Читается один раз, а занятый
    другой программой — при следующем обращении (datafile)."""
    if not cat or not cat.get('dir'):
        return None
    import datafile         # здесь, а не наверху: модуль загружают и один, по пути к файлу (catalog/test_boss_measured.py)
    return datafile.load(_FILES, Path(cat['dir']) / 'bosses.json.gz', lambda body: Data(datafile.packed(body)))


class Data:
    """Файл ударов: боссы по слагу, по ключу расчёта (id записи справочника) и по id монстра игры."""

    def __init__(self, body):
        self.game = body['game']
        # формат 2: у числа удара и низ разброса — вид удара по герою; формат 1 (старый каталог) — вида не выдумываем
        self.kinds = (body.get('version') or 1) >= 2
        self.crit = 1 + (body.get('crit') or 0) / 100.0
        self.langs = list(body['langs'])
        self.ands = list(body.get('and') or [])
        self.units = body.get('units') or {}
        self.names = body['names']
        self.bosses = body['bosses']
        self.by_key = {b['key']: s for s, b in self.bosses.items()}
        self.by_monster = {}
        for s, b in self.bosses.items():
            for m in b.get('ids') or ():
                self.by_monster.setdefault(m, []).append(s)
        self.maps = [s for s, b in self.bosses.items() if b['section'] == 'maps']
        # боссы контента карт (Разлом, маяки ваал, Делириум…): на карте они сверх её босса — в счёт боссов тира не идут,
        # но в поиске «Карта или босс» есть (content_rows)
        self.content = [s for s, b in self.bosses.items() if b['section'] == 'content']
        # зона -> боссы, которых туда ставит расчёт; ключ записи — id монстра (у записи справочника бой показывает цель
        # плана)
        self.placed_at = {}
        for s, b in self.bosses.items():
            if '/' in b['key']:
                for p in b['places']:
                    self.placed_at.setdefault(p['zone'], []).append(s)
        # биомы карт (таблицы игры EndgameMapBiomes / EndgameMapLocations): [{id, name по языкам}], код зоны -> [id]
        self.biomes = body.get('biomes') or []
        # название значка узла атласа «мощный босс карты» по языкам (EndgameMapContent.Name) или None
        self.powerful = body.get('powerful')
        self.map_biomes = body.get('mapBiomes') or {}
        # порядок биомов в строке карты — как на странице «Карты» сайта: сначала земля (вода, гора, трава, лес, болото,
        # пустыня, океан, остров), потом города (id …City: эзомитов, фаридунцев, ваал, крепость Разлома, Ориат) — внутри
        # каждой части по таблице игры
        self.biome_rank = {b['id']: (b['id'].endswith('City'), i) for i, b in enumerate(self.biomes)}
        self.memo = {}          # удары босса на уровне, готовые к счёту (threats); пары одного боя (joined)

    def lang(self, code):
        """Номер языка в списках имён: язык страницы, нет его — английский."""
        return self.langs.index(code) if code in self.langs else self.langs.index('en') if 'en' in self.langs else 0

    def unit(self, key, li):
        """Единица числа удара словами сайта на языке li («в секунду»); '' — одиночный удар."""
        return (self.units.get(key) or [''] * (li + 1))[li] if key else ''

    def joined_name(self, slugs, li):
        """Имя боя: один босс — его имя, пара одной карты — имена через «и» языка."""
        names = list(dict.fromkeys(self.bosses[s]['name'][li] for s in slugs))
        return (self.ands[li] if li < len(self.ands) else ' & ').join(names)

    def zone_bosses(self, zone, monsters):
        """Боссы зоны: monsters — id монстров зоны из каталога (areas.json, bosses). Монстр, который есть у нескольких
        записей расчёта (босс акта и он же на карте), — запись, у которой эта зона среди мест; иначе — та, что накрывает
        больше монстров зоны (пара). Запись, чьих монстров целиком накрывает другая запись зоны, — не отдельно. После них —
        боссы, которых в эту зону ставит расчёт, а таблица зон игры не называет (комнаты храма Атзири, второй босс зоны)."""
        out = []
        ms = [m for m in monsters or () if m in self.by_monster]
        for m in ms:
            cands = self.by_monster[m]
            here = [s for s in cands if any(p['zone'] == zone for p in self.bosses[s]['places'])]
            pick = here or sorted(cands, key=lambda s: (-len(set(self.bosses[s]['ids']) & set(ms)),
                                                        self.bosses[s]['section'] == 'maps', s))[:1]
            for s in pick:
                if s not in out:
                    out.append(s)
        out += [s for s in self.placed_at.get(zone, ()) if s not in out]
        return [s for s in out if not any(o != s and set(self.bosses[s]['ids']) < set(self.bosses[o]['ids']) for o in out)]


# --- герой -------------------------------------------------------------------------------------------------------

def hero_of(tot, caps, ci=False):
    """Числа героя для счёта: {life, es, ward, pool, armour, res, cap, ci, traits?} из итогов «Крафта» (Desk.totals); None — модели
    нет. ward — рунический барьер; 0 — его нет, урон его обходит или герой тратит его сам и к удару барьера может не быть (idle
    итогов). pool — весь запас: столько снимает смерть.
    ci — взят узел «Иммунитет к хаосу» (Chaos Inoculation: waystone.hero_traits, а в чертах — ci): здоровье 1 — итоги модели этого не
    знают, — урон хаосом 0. traits — черты героя (traits итогов, heromodel.traits): life, es и pool — то, что у героя на деле
    есть (без занятого здоровья; с маной, что принимает урон вместо него, — behind_mana; щит, что не поднимается выше брони, — не
    больше брони, а жертвуемый — 0), как и armour (броня,
    которую удары ломают, — 0), и поля счёта удара: bypass — доля мимо щита, bypassDot — она же у урона во времени, odd — удар считать с чертами (stone_parts): turn — {попадание или нет: [(какой урон, каким, доля)]},
    more, moreDot (урона во времени), armourMore — множители, armourCap — предел снижения бронёй долей, noRes — стихии, урону
    которых сопротивление героя не помеха; soak — чем он гасит удары каждого вида, как бронёй: {вид: (доля его брони, очки от уклонения и
    щита)}, less — на какую долю слабее физический урон сверх брони; crit — множитель бонуса крита."""
    if not tot or tot.get('life') is None:
        return None
    life, es, t = tot.get('life') or 0, tot.get('es') or 0, tot.get('traits') or {}
    ci = ci or bool(t.get('ci'))
    armour = tot.get('armour') or 0
    if t.get('esGone'):
        es = 0
    elif t.get('esCap'):
        es = min(es, armour)
    if t.get('armourGone'):
        armour = 0
    ward = 0 if 'ward' in (tot.get('idle') or ()) else tot.get('ward') or 0
    if ci:
        life = 1
    elif life and t.get('reserved'):
        life = max(1, math.floor(life * (100 - min(100, t['reserved'])) / 100.0))
    if life and t.get('mana'):
        life = behind_mana(life, *t['mana'])
    if life + es <= 0:
        return None
    out = {'life': life, 'es': es, 'ward': ward, 'pool': life + es + ward, 'armour': armour,
           'res': {e: tot.get('res_' + e) or 0 for e in ELEMS},
           'cap': {e: (caps or {}).get('res_' + e, 75) for e in ELEMS}, 'ci': bool(ci)}
    if t:
        out['traits'] = t
        out['bypass'] = min(100, t.get('bypass') or 0) / 100.0
        out['bypassDot'] = min(100, (t.get('bypass') or 0) + (t.get('bypassDot') or 0)) / 100.0
        out['more'], out['moreDot'], out['armourMore'] = (1 + (t.get(k) or 0) / 100.0 for k in ('more', 'moreDot', 'armour'))
        out['armourCap'], out['crit'] = min(90, t.get('armourCap', 90)) / 100.0, 1 + (t.get('crit') or 0) / 100.0
        out['noRes'], out['less'] = tuple(t.get('noRes') or ()), (t.get('less') or 0) / 100.0
        out['soak'] = _soaks(t.get('soak') or (), {'evasion': tot.get('evasion') or 0, 'es': es})
        out['turn'] = {hit: _turns(t.get('turn') or (), hit, out) for hit in (True, False)}
        out['odd'] = any(k in t for k in ('turn', 'more', 'moreDot', 'armour', 'armourCap', 'noRes', 'soak', 'less'))
    return out


def behind_mana(life, pct, mana):
    """Сколько урона выдержит здоровье life, когда pct процентов его принимает мана («6% от получаемого урона берётся сначала из маны вместо
    здоровья»): на каждые 94 здоровья уходит ещё 6 маны. Кончилась мана — урон снова идёт в одно здоровье, поэтому больше, чем
    здоровье и мана вместе, не выходит. Слова автора 01.01.2027: «6% из маны это -6% из жизни, а значит это прямое влияние на
    выживаемость»."""
    return math.floor(min(life * 100.0 / (100 - pct), life + mana) if pct < 100 else life + mana)


BARE = {'physical': (1.0, 0.0)}      # у героя без таких строк броня гасит один физический урон, и гасит вся


def _soaks(rows, have):
    """Строки «N% брони (уклонения, щита) также применяется к урону …» (traits, soak): {вид урона: (доля брони, очки от остального)}; have —
    сколько у героя уклонения и щита."""
    out = dict(BARE)
    for of, to, pct in rows:
        share, more = out.get(to, (0.0, 0.0))
        out[to] = (share + pct / 100.0, more) if of == 'armour' else (share, more + have[of] * pct / 100.0)
    return out


def _turns(rows, hit, hero):
    """Строки «N% урона … принимается как …» (traits, turn) одного вида урона (hit — от попаданий): [(какой, каким, доля)] — вместе от
    одного типа не больше всего его урона; случайная стихия — та, от которой герой защищён хуже."""
    weak = min(RANDOM, key=lambda e: 0 if e in hero['noRes'] else min(hero['res'][e], hero['cap'][e]))
    rows = [(frm, weak if to == 'random' else to, pct) for frm, to, pct, hits in rows if hit or not hits]
    whole = {}
    for frm, _to, pct in rows:
        whole[frm] = whole.get(frm, 0) + pct
    return [(frm, to, pct / float(max(100, whole[frm]))) for frm, to, pct in rows if frm != to]


def hero_key(hero):
    """Признак чисел героя для памяти посчитанного: те же числа — те же ответы."""
    if hero is None:
        return None
    return (hero['life'], hero['es'], hero.get('ward') or 0, hero['armour'], tuple(hero['res'][e] for e in ELEMS),
            tuple(hero['cap'][e] for e in ELEMS), bool(hero.get('ci')), tuple(sorted((hero.get('traits') or {}).items())),
            tuple(sorted((hero.get('soak') or {}).items())))


# --- удары -------------------------------------------------------------------------------------------------------

def parts(types, hero, k=1.0, how='hit', st=None):
    """Урон по герою от одного попадания (types — [(тип, число разброса)]); k — крит: (не хаосом, хаосом) — хаос снимает
    энергощит вдвое. У героя с иммунитетом к хаосу урон хаосом — 0. st — свойства путевого камня (stone_parts); там же —
    черты героя, что меняют удар (hero_of, odd)."""
    if st or hero.get('odd'):
        return stone_parts(types, hero, k, how, st or {})
    other = chaos = 0.0
    res, cap, a = hero['res'], hero['cap'], hero['armour']
    for t, hi in types:
        d = hi * k
        if t == 'physical':
            if a and how != 'dot':
                d *= 1 - min(0.9, a / (a + ARMOUR * d))
        else:
            d *= 1 - min(res[t], cap[t]) / 100.0
        if t == 'chaos':
            chaos += 0.0 if hero.get('ci') else d
        else:
            other += d
    return other, chaos


def stone_parts(types, hero, k, how, st):
    """parts со свойствами путевого камня. st (waystone.hit_mods): dmg — урон монстров +X% (весь урон); extra — {тип: X}:
    X% всего урона удара сверх, этим типом; pen — пробивание сопротивлений стихиям; maxres — предел сопротивлений героя
    ниже на X (и хаоса: в клиенте «maximum Player Resistances»); abreak — пробой брони: худший случай — брони нет. Прибавка
    к бонусу крита (critm) — в k (split). Правила игры (вики, «Damage conversion», «Penetration»): прибавку «в виде
    дополнительного урона» и пробивание получают только попадания, не урон во времени; пробивание не опускает
    сопротивление ниже 0%. Без свойств, меняющих удар, — то же число, что parts без камня. Черты героя (hero_of): «N%
    физического урона принимается как урон хаосом» — от того, что удар несёт до брони и сопротивлений, больший урон по
    герою, броня сильнее против удара и её предел."""
    hit = how != 'dot'
    base = dict(types)
    extra = st.get('extra') or {}
    if hit and extra:
        total = sum(base.values())
        for e in sorted(extra):
            base[e] = base.get(e, 0) + total * extra[e] / 100.0
    turn = (hero.get('turn') or {}).get(hit)
    if turn:
        came = {}
        for frm, to, share in turn:
            came[to] = came.get(to, 0) + (base.get(frm) or 0) * share
        left = {t: d * (1 - sum(share for frm, _to, share in turn if frm == t)) for t, d in base.items()}
        base = {t: left.get(t, 0) + came.get(t, 0) for t in TYPES if t in left or came.get(t)}
    inc = (1 + (st.get('dmg') or 0) / 100.0) * hero.get('more', 1) * (1 if hit else hero.get('moreDot', 1))
    res, cap, bare = hero['res'], hero['cap'], hero.get('noRes') or ()
    a, most = 0 if st.get('abreak') else hero['armour'] * hero.get('armourMore', 1), hero.get('armourCap', 0.9)
    soak, less = hero.get('soak') or BARE, hero.get('less') or 0
    drop, pen = st.get('maxres') or 0, (st.get('pen') or 0) if hit else 0
    other = chaos = 0.0
    for t, hi in base.items():
        d = hi * inc * k
        share, more = soak.get(t) or (0, 0)
        points = a * share + more if hit else 0
        cut = points / (points + ARMOUR * d) if points else 0
        if t == 'physical':
            d *= 1 - min(most, cut + less)
        else:
            d *= 1 - min(0.9, cut)
            r = 0 if t in bare else min(res[t], cap[t] - drop)
            if pen and t != 'chaos' and r > 0:
                r = max(0, r - pen)
            d *= 1 - r / 100.0
        if t == 'chaos':
            chaos += 0.0 if hero.get('ci') else d
        else:
            other += d
    return other, chaos


def taken(types, hero, k=1.0, how='hit'):
    """Урон по герою от одного попадания (types — [(тип, верх разброса)]); k — крит. Число сайта — без героя: щит здесь
    не при чём."""
    other, chaos = parts(types, hero, k, how)
    return other + chaos


def through(how, other, chaos, hero):
    """Сколько удар снимает с запаса героя (хаос снимает щит вдвое). Удар (серия) — O + C + min(C, щит / 2):
    хаос ложится на щит первым (порядок типов внутри удара неизвестен — худший случай). Урон во времени (в секунду) и луч
    (за попадание) — запас, делённый на время до смерти: щит уходит со скоростью O + 2C, остальное (здоровье и рунический
    барьер) — O + C. Без хаоса или без щита — просто O + C. Доля b мимо щита (bypass; у урона во времени своя — bypassDot) снимает
    остальное сразу: оно кончилось раньше щита — герой мёртв, и удар стоит всего запаса."""
    es, both, b = hero['es'], other + chaos, hero.get('bypassDot' if how == 'dot' else 'bypass') or 0
    if es <= 0 or both <= 0 or not (chaos or b):
        return both
    rest = hero['pool'] - es                # здоровье и рунический барьер
    if how == 'beam' or how in PER_SECOND:
        sec = es / ((1 - b) * (other + 2 * chaos)) if b < 1 else math.inf      # щит кончится через столько
        lost = b * both * sec if b else 0                                       # а остального к тому времени уйдёт столько
        return hero['pool'] / (rest / (b * both) if b and lost >= rest else sec + (rest - lost) / both)
    whole = both + min((1 - b) * chaos, es / 2.0)
    return max(whole, hero['pool'] * b * both / rest) if b and rest else whole


def threats(data, boss, level):
    """Удары босса на уровне боя, готовые к счёту: [(удар, [кусок])] — раз на босса и уровень (память в data). Кусок — (how,
    сколько попаданий, per, [(тип, верх разброса)], [(тип, низ)] или None — низа в файле нет: каталог формата 1). Первый —
    число страницы сайта, серия и комбинация — о нём; остальные — куски того же удара, которые какому-то герою больнее
    него (calc.py, hidden)."""
    key = (id(boss), level)
    got = data.memo.get(key)
    if got is None or got[0] is not boss:
        out = []
        lv = str(level)
        for a in boss['attacks']:
            e = a['lv'].get(lv)
            if e:
                first = (e[0], a.get('hits') or 1, a.get('per'), sorted(e[1].items()), sorted(e[2].items()) if len(e) > 2 else None)
                out.append((a, [first] + [(how, 1, None, sorted(hi.items()), sorted(lo.items()))
                                          for how, hi, lo in (e[3] if len(e) > 3 else ())]))
        got = data.memo[key] = (boss, out)
    return got[1]


def crit_of(data, st=None, hero=None):
    """Множитель крита монстра: прибавка расчёта (+30%) и бонус крита камня (critm) — у героя с «Hits against you have 50% more
    Critical Damage Bonus» весь этот бонус больше."""
    k = data.crit + st['critm'] / 100.0 if st and st.get('critm') else data.crit
    return 1 + (k - 1) * hero['crit'] if (hero or {}).get('crit', 1) != 1 else k


def split(data, how, n, types, hero, st=None):
    """Наибольший урон по герою (не хаосом, хаосом): урон во времени и частые попадания — в секунду, без крита; луч — за попадание; удар —
    вся серия. st — свойства путевого камня (stone_parts): прибавка к бонусу крита — к множителю крита."""
    if how in PER_SECOND:
        return parts(types, hero, 1.0, how, st)
    other, chaos = parts(types, hero, crit_of(data, st, hero), how, st)
    if how == 'beam':
        return other, chaos
    return other * n, chaos * n


def value(data, how, n, types, hero, st=None):
    """Сколько удар снимает с запаса героя (through): урон во времени — в секунду, луч — за попадание,
    удар — вся серия. Без щита — наибольший урон по герою, как у сайта. st — свойства путевого камня."""
    other, chaos = split(data, how, n, types, hero, st)
    return through(how, other, chaos, hero)


def unit_of(how, n, per):
    """Ключ единицы числа удара (слова — Data.unit): урон во времени и частые попадания — в секунду, луч — за попадание, серия — n ударов,
    комбинация — за серию, одиночный удар — ''."""
    if how in PER_SECOND:
        return 'u_sec'
    if how == 'beam':
        return 'u_hit'
    return ('u_hits_%d' % n) if n > 1 else 'u_combo' if per else ''


def _through(how, types, hero, k, st, times=1.0):
    other, chaos = parts(types, hero, k, how, st)
    return through(how, other * times, chaos * times, hero)


def kind(data, how, n, per, types, lows, hero, st=None):
    """Вид удара по герою (правила — в начале модуля): {cls — one | may | safe, why — почему «может убить»: roll («от
    N%»), crit («только критом»), hits (луч: «убьют a–b попаданий»), sec (урон во времени: «убьёт за a–b с»), '' — нет;
    a, b — попаданий или секунд (у луча «убьёт» за 2–3 — a), hi — число строки (сильнейшее с критом: урон во времени —
    в секунду, луч — за попадание, удар — вся серия), o, c — оно же не хаосом и хаосом, lo — слабейшее (у «от N%» — N)}.
    Серия (n ударов) и комбинация (per — два удара): «убьёт» — одно слабейшее попадание; «может убить» — вся серия
    сильнейшими с критом."""
    pool = hero['pool']
    kc = crit_of(data, st, hero)
    out = {'cls': 'safe', 'why': '', 'a': None, 'b': None}
    if how in PER_SECOND:
        o, c = parts(types, hero, 1.0, how, st)
        hi = through(how, o, c, hero)
        lo = _through(how, lows, hero, 1.0, st)
        fast, slow = (pool / hi if hi > 0 else math.inf), (pool / lo if lo > 0 else math.inf)
        if slow <= ONE_SECONDS:
            out['cls'] = 'one'
        elif fast <= DOT_SECONDS:
            out.update(cls='may', why='sec', a=fast, b=slow)
    elif how == 'beam':
        o, c = parts(types, hero, kc, how, st)
        hi = through(how, o, c, hero)
        top, lo = _through(how, types, hero, 1.0, st), _through(how, lows, hero, 1.0, st)
        fast = int(pool // hi) + 1 if hi > 0 else math.inf
        slow = int(pool // lo) + 1 if lo > 0 else math.inf
        if slow <= ONE_HITS:
            out.update(cls='one', a=slow if slow > 1 else None)
        elif hi >= pool:
            out.update(cls='may', why='roll' if top >= pool else 'crit')
        elif fast <= BEAM_HITS:
            out.update(cls='may', why='hits', a=fast, b=slow)
    else:
        # серия — числа одного попадания, n раз; комбинация — числа всех её ударов, одно попадание — половина
        one = 0.5 if per and n == 1 else 1.0
        o, c = parts(types, hero, kc, how, st)
        o, c = o * n, c * n
        hi = through(how, o, c, hero)
        top, lo = _through(how, types, hero, 1.0, st, n), _through(how, lows, hero, 1.0, st, n)
        if _through(how, lows, hero, 1.0, st, one) >= pool:
            out['cls'] = 'one'
        elif hi >= pool:
            out.update(cls='may', why='roll' if top >= pool else 'crit')
    out.update(hi=hi, o=o, c=c, lo=lo)
    return out


def worst_piece(data, pieces, hero, st=None):
    """Худший для героя кусок удара (threats): (кусок, его вид — kind). Порядок — тот же, что у строк: сначала вид («убьёт»,
    «может убить», «не убьёт»), потом процент; поровну — первый, число страницы сайта."""
    return min(((p, kind(data, *p, hero, st)) for p in pieces), key=lambda x: (KINDS.index(x[1]['cls']), -x[1]['hi']))


def heaviest(data, pieces, hero, st=None):
    """Сколько удар снимает с запаса героя наибольшим из кусков (value): мера «станет ли удар слабее»."""
    return max(value(data, how, n, types, hero, st) for how, n, _per, types, _lows in pieces)


def strongest(data, fights, hero):
    """Удары боссов fights [(слаг, уровень боя)], по которым меряют защиту героя hero: {слаг: [куски удара (threats)]} — TOP сильнейших.
    Удара, что убьёт и при пределе сопротивлений, здесь нет: вещи от него не спасут, от него уходят. Набор один на все сравнения этого
    героя, иначе прибавка здоровья сменила бы его. Сильнейшие — для героя, у которого все три стихии равны средней из его: иначе у героя с
    огнём 75% огненных ударов в наборе почти не было бы, и потеря огня казалась бы даром."""
    full, out = dict(hero, res=dict(hero['cap'])), {}
    even = sum(min(hero['res'][e], hero['cap'][e]) for e in RANDOM) / len(RANDOM)
    even = dict(hero, res=dict(hero['res'], **dict.fromkeys(RANDOM, even)))
    for key, level in fights:
        boss = data.bosses.get(key)
        rows = [(heaviest(data, pieces, even), pieces) for _a, pieces in threats(data, boss, level)
                if heaviest(data, pieces, full) < hero['pool']] if boss else []
        rows.sort(key=lambda x: -x[0])
        if rows:
            out[key] = [pieces for _x, pieces in rows[:TOP]]
    return out


def felt(data, strikes, hero):
    """Удары strikes (strongest) для toughness.Foes: [[(вид, сколько попаданий, [(тип, верх разброса)])]] — у каждого тот кусок, что герою hero
    больнее."""
    return [[max(((how, n, types) for how, n, _per, types, _lows in pieces), key=lambda p: value(data, *p, hero)) for pieces in rows]
            for _key, rows in sorted(strikes.items())]


def rows_of(data, boss, level, hero, st=None):
    """Удары босса против героя на уровне боя: [{key, n — номер имени, how, unit, value — число строки по герою, pct —
    доля от запаса, cls, why, a, b, lo — слабейшее в процентах, o, c, hits, types — для type_split, pieces —
    все куски удара}]: «убьёт», «может убить», «не убьёт», внутри — по убыванию процента. Удар — одна строка, сколько бы
    кусков у него ни было: её числа — худшего для этого героя (worst_piece). st — свойства путевого камня (stone_parts).
    Низа разброса в файле нет — [] (вид удара не выдумываем)."""
    pool, rows = hero['pool'], []
    for a, pieces in threats(data, boss, level):
        if pieces[0][4] is None:
            return []
        (how, n, per, types, _lows), k = worst_piece(data, pieces, hero, st)
        rows.append({'key': a['key'], 'n': a['n'], 'how': how, 'unit': unit_of(how, n, per), 'value': k['hi'],
                     'pct': k['hi'] / pool * 100, 'lo': k['lo'] / pool * 100, 'cls': k['cls'], 'why': k['why'],
                     'a': k['a'], 'b': k['b'], 'o': k['o'], 'c': k['c'], 'hits': n, 'types': types, 'pieces': pieces})
    rows.sort(key=lambda r: (KINDS.index(r['cls']), -r['pct']))
    return rows


def type_split(data, how, n, types, hero, st=None):
    """Урон удара по герою по типам: {тип: число} — split по одному типу (прибавка камня «в виде дополнительного урона» —
    своим типом, как в stone_parts: только попадания). Сумма — то же, что split, без правила «хаос снимает энергощит
    вдвое» (оно не про тип). Тип, что герою ничего не снимает (хаос при иммунитете), — 0."""
    base, one = dict(types), st
    if st and st.get('extra'):
        one = dict(st, extra={})
        if how != 'dot':
            total = sum(base.values())
            for e in sorted(st['extra']):
                base[e] = base.get(e, 0) + total * st['extra'][e] / 100.0
    return {t: sum(split(data, how, n, [(t, hi)], hero, one)) for t, hi in base.items()}


def types_of(data, r, hero, st=None):
    """Чем бьёт удар строки r (rows_of): типы урона, что что-то снимают герою, больший вклад первым (type_split); поровну —
    по порядку сайта."""
    got = type_split(data, r['how'], r['hits'], r['types'], hero, st)
    return sorted((t for t, x in got.items() if x > 0), key=lambda t: (-got[t], TYPES.index(t)))


def tally(rows):
    """Сколько ударов какого вида: {one, may, safe}."""
    out = {k: 0 for k in KINDS}
    for r in rows:
        out[r['cls']] += 1
    return out


def level_of(rows):
    """Слово уровня боя: СМЕРТЕЛЬНО — есть удар «убьёт»; ТЯЖЕЛО — есть «может убить»; СНОСНО — самый сильный (число
    строки) от половины запаса; ЛЕГКО — меньше. Ударов нет — None."""
    if not rows:
        return None
    c = tally(rows)
    return 'deadly' if c['one'] else 'hard' if c['may'] else 'fair' if max(r['pct'] for r in rows) >= 50 else 'easy'


# --- уровень боя -------------------------------------------------------------------------------------------------

def pick_level(cands, level):
    """Уровень расчёта для уровня боя: он сам, если посчитан; иначе ближайший посчитанный выше (сторона худшего);
    выше всех — наибольший; неизвестен — наибольший."""
    cands = sorted(cands)
    if level is None:
        return cands[-1]
    if level in cands:
        return level
    return next((c for c in cands if c >= level), cands[-1])


def fight_level(boss, zone, seen, interludes=None, ahead=None):
    """Уровень боя. zone — код зоны шага босса (его место среди мест босса; нет — первое место); seen — {код зоны:
    уровень по логу этого забега}. Растущая зона кампании, в которую герой ещё придёт, — уровень по правилу игры (ahead —
    функция: код зоны -> уровень или None; core.fight_zone_level). Прочие: зона уже была — её уровень из лога. Не была:
    пара Дрейвен — Азиния — худший (вторая из пары на 1 выше); интерлюдия — её прибавка по логу, если в её зонах герой
    уже был, иначе +4 за каждую другую уже начатую (interludes — {'P1': прибавка по логу, …}); бой с выбором уровня (карты,
    испытания, храм, растущая зона) — наибольший; прочее — уровень расчёта. Вершинный босс (repeat): первый бой — ниже,
    после победы над ним — выше. Герой его ещё не победил (ahead — функция) — уровень из лога, а не был там — первого боя;
    победил (ahead — False) — повторного, что бы ни сказал лог о прошлом заходе; неизвестно (None) — повторного: он больнее."""
    place = next((p for p in boss['places'] if p['zone'] == zone), None) if zone else None
    if place is None and boss['places']:
        place = boss['places'][0]
    cands = (place or {}).get('levels') or boss['levels']
    code = (place or {}).get('zone')
    grown = ahead(code) if ahead and boss['kind'] in ('pair', 'range') else None
    if grown:
        return pick_level(cands, grown)
    if boss['kind'] == 'repeat':
        return pick_level(cands, (seen.get(code) or min(cands)) if ahead else None)
    if code in seen:
        return pick_level(cands, seen[code])
    if boss['kind'] == 'interlude' and code and len(cands) > 1:
        mine = code.split('_')[0]
        if mine in (interludes or {}):
            return pick_level(cands, min(cands) + interludes[mine])
        others = len([p for p in (interludes or {}) if p != mine])
        return sorted(cands)[min(others, len(cands) - 1)]
    if boss['kind'] in ('pair', 'tier', 'range'):
        return max(cands)
    return min(cands)


def interlude_shift(levels, base):
    """Прибавка уровня каждой начатой интерлюдии: {'P1': 4, …} по уровню её зоны в логе (levels — {код: уровень})
    против уровня каталога (base — {код: уровень})."""
    out = {}
    for code, lv in levels.items():
        if code[:1] == 'P' and '_' in code and base.get(code):
            out.setdefault(code.split('_')[0], lv - base[code])
    return out


# --- блок босса --------------------------------------------------------------------------------------------------

def joined(data, slugs):
    """Удары нескольких записей одного боя (пара боссов одной карты) — как у одного босса: счёт и строки общие."""
    if len(slugs) == 1:
        return data.bosses[slugs[0]]
    key = ('joined', tuple(slugs))
    if key not in data.memo:
        data.memo[key] = {'attacks': [a for s in slugs for a in data.bosses[s]['attacks']]}
    return data.memo[key]


def resist_of(data, slugs, li):
    """Защита босса: сопротивления каждого босса боя [{name, res — {стихия: %} (пусто — сопротивлений нет)}] — только у
    тех, чьи сопротивления известны (в файле нет ключа: у монстров боя они разные — строки нет)."""
    return [{'name': data.bosses[s]['name'][li], 'res': dict(data.bosses[s]['resist'])}
            for s in dict.fromkeys(slugs) if isinstance(data.bosses[s].get('resist'), dict)]


def shown(pct):
    """Доля в процентах для страницы — до десятой; меньше 100 не становится 100 (99,96 → 99,9): число не спорит с видом
    удара (правка ведущей после пробы: «Число меньше 100 не печатается как 100»)."""
    r = round(pct, 1)
    return 99.9 if pct < 100 <= r else r


def row_out(data, r, hero, li, st=None):
    """Строка удара для страницы: {key — ключ удара расчёта (по нему страница находит петлю удара: server._clips_of), name,
    unit, pct, cls, why, a, b, lo, types — чем бьёт, больший вклад первым}. Числа урона «по вам» странице не нужно (слова
    автора после 102): только доля запаса."""
    return {'key': r['key'], 'name': data.names[r['n']][li], 'unit': r['unit'], 'pct': shown(r['pct']), 'cls': r['cls'], 'why': r['why'], 'a': r['a'], 'b': r['b'], 'lo': shown(r['lo']),
            'types': types_of(data, r, hero, st)}


def block(data, slugs, level, hero, li):
    """Удары одного босса (или пары одной карты: slugs — несколько записей, удары вместе) на уровне боя против героя:
    {lv, c — сколько ударов какого вида, m, top — самый сильный в процентах, rows — строки (row_out), resist — защита
    босса (resist_of), chaos — урон хаосом есть, а у героя щит}. Ударов на этом уровне нет или нет низа разброса
    (каталог формата 1) — None."""
    boss = joined(data, slugs)
    rows = rows_of(data, boss, level, hero)
    if not rows:
        return None
    return {'lv': level_of(rows), 'c': tally(rows), 'm': len(rows), 'top': max(r['pct'] for r in rows),
            'rows': [row_out(data, r, hero, li) for r in rows],
            'resist': resist_of(data, slugs, li),
            # условие «хаос снимает энергощит вдвое» (подсказка слова уровня) — там, где правило что-то меняет: урон
            # хаосом есть, щит есть
            'chaos': hero['es'] > 0 and any(r['c'] > 0 for r in rows)}


# --- боссы карт тира ---------------------------------------------------------------------------------------------

def stage(data, hero, zone_level, st=None):
    """Боссы карт на уровне зоны: [(слаг, уровень, сколько ударов какого вида, всего, строки)] и сколько боссов какого
    вида (worst). st — свойства путевого камня (stone_parts)."""
    out = fights(data, data.maps, hero, zone_level, st)
    return out, worst([x[2] for x in out])


def fights(data, slugs, hero, zone_level, st=None):
    """Бои боссов slugs на уровне зоны — строками stage; босс без ударов на этом уровне — не строка."""
    out = []
    for s in slugs:
        rows = rows_of(data, data.bosses[s], zone_level, hero, st)
        if rows:
            out.append((s, level_of(rows), tally(rows), len(rows), rows))
    return out


def worst(counts):
    """Боссы по худшему удару: {one — есть «убьёт», may — только «может убить», safe — ни того, ни другого}."""
    out = {k: 0 for k in KINDS}
    for c in counts:
        out['one' if c['one'] else 'may' if c['may'] else 'safe'] += 1
    return out


def deadly(data, how, n, types, k, hero, st=None):
    """С каким шансом удар, если попал, убьёт героя; k — его вид (kind). «Убьёт» — 1, «не убьёт» — 0, «может убить» — доля
    бросков урона, что убивают, с шансом крита. У урона во времени броска нет, а луч бьёт не раз: у них — ровный переход от
    «убьёт» к «не убьёт» по секундам и попаданиям."""
    if k['cls'] != 'may':
        return float(k['cls'] == 'one')
    within = lambda x: max(0.0, min(1.0, x))        # noqa: E731
    pool, lo = hero['pool'], k['lo']
    if how in PER_SECOND:
        return within((DOT_SECONDS - pool / ((lo + k['hi']) / 2)) / (DOT_SECONDS - ONE_SECONDS))
    top, crit = _through(how, types, hero, 1.0, st, 1 if how == 'beam' else n), crit_of(data, st, hero)
    # доля бросков от слабейшего до сильнейшего, что убивают, когда каждый больше в by раз
    roll = lambda by: within((by * top - pool) / (by * (top - lo))) if top > lo else float(by * top >= pool)      # noqa: E731
    out = (1 - CRIT_CHANCE) * roll(1.0) + CRIT_CHANCE * roll(crit)
    if how == 'beam':
        out = max(out, within((BEAM_HITS - pool / ((lo + top) / 2)) / (BEAM_HITS - ONE_HITS)))
    return out


def stage_danger(data, hero, zone_level, st=None):
    """Боссы карт на уровне зоны против героя: {one, may, safe — сколько их какого вида (как worst у stage); risk — то же одним
    числом: средний по боссам шанс, что сильнейший удар убьёт, если попал (deadly), целыми процентами}. Защита растёт — risk
    только падает, а боссы перетекают из вида в вид: виды — его расшифровка (слова автора 2026-12-30: «расшифровка некого
    единого параметра, а не два независимых»). 0 и 100 — только когда таковы все. Низа разброса в файле нет — None."""
    if not data.kinds:
        return None
    out, risk = {k: 0 for k in KINDS}, 0.0
    for s in data.maps:
        met = [(p, kind(data, *p, hero, st)) for _a, pieces in threats(data, data.bosses[s], zone_level) if pieces[0][4] is not None for p in pieces]
        if not met:
            continue
        cls = min((k['cls'] for _p, k in met), key=KINDS.index)
        out[cls] += 1
        if cls == 'may':
            risk += max(deadly(data, p[0], p[1], p[3], k, hero, st) for p, k in met)
        risk += cls == 'one'
    total = sum(out.values())
    if not total:
        return dict(out, risk=0)
    pct = 100 * risk / total
    return dict(out, risk=int(pct) if pct in (0, 100) else min(99, max(1, int(pct + 0.5))))


def stage_level(c, any_fair):
    """Слово уровня тира: СМЕРТЕЛЬНО — боссов с ударом «убьёт» половина и больше; ТЯЖЕЛО — есть босс с «убьёт» или
    «может убить»; СНОСНО — есть босс уровня СНОСНО; иначе ЛЕГКО."""
    total = sum(c.values())
    return ('deadly' if c['one'] and c['one'] * 2 >= total else 'hard' if c['one'] or c['may']
            else 'fair' if any_fair else 'easy')


def map_rows(data, bosses, li, content=()):
    """Карты тира для поиска «Карта или босс»: строка — карта, не название (правка ведущего 5). Карта — зоны с одним
    названием на языке страницы и одним набором боссов: варианты одной карты (обычная и квестовая «Медная цитадель»,
    «Башня Предтеч» разных биомов) — одна строка, удары каждого босса по разу; пара боссов одной зоны — одна строка,
    удары обоих. Разные карты с одним названием («Ручей» — Creek и Spring; «Башня Предтеч» — обычная и первая башня
    атласа) — разные строки, у каждой biomes — биомы её зон названиями игры (окно узла атласа пишет «Биом: …»): по ним
    игрок отличит одну от другой; у неодноимённых biomes нет, у карты без биома — пустой список. На странице не на
    английском у строки ещё mapEn и bossEn — английские названия карты и босса: поле «Карта или босс» ищет и по ним.
    bosses — stage(): строки ударов уже посчитаны. content — боссы контента карт (fights(data.content)): строка на каждого,
    место — название контента («Маяки ваал»), content: True; у одноимённых строк контента twin: True — отличает их имя
    босса. also — имена других фаз боссов карты на языке страницы и английские («Жеонор, порочный волк» у графа): на странице их нет,
    а поле ищет и по ним. [{map, biomes?, twin?, content?, boss, mapEn?, bossEn?, also?, keys — слаги боссов, lv, c — сколько ударов
    какого вида, m, top}], по названию."""
    rows_at = {}
    en = data.lang('en')
    at, name_at, en_at = {}, {}, {}  # зона -> её боссы (по порядку stage), её название на языке страницы и по-английски
    for s, _lvl, _c, _m, rows in bosses:
        rows_at[s] = rows
        for p in data.bosses[s]['places']:
            got = at.setdefault(p['zone'], [])
            if s not in got:
                got.append(s)
            name_at.setdefault(p['zone'], p['name'][li])
            en_at.setdefault(p['zone'], p['name'][en])
    maps = {}                        # (название, набор боссов) -> (боссы по порядку, зоны)
    for z, slugs in at.items():
        maps.setdefault((name_at[z], frozenset(slugs)), (slugs, []))[1].append(z)
    same = {}
    for name, _set in maps:
        same[name] = same.get(name, 0) + 1
    sep = data.ands[li] if li < len(data.ands) else ' & '
    out = []
    for (name, _set), (slugs, zones) in maps.items():
        rows = [r for s in slugs for r in rows_at[s]]
        rec = {'map': name, 'boss': sep.join(dict.fromkeys(data.bosses[s]['name'][li] for s in slugs)),
               'keys': list(slugs), 'lv': level_of(rows), 'c': tally(rows), 'm': len(rows),
               'top': shown(max(r['pct'] for r in rows))}
        if li != en:
            rec['mapEn'] = ' '.join(dict.fromkeys(en_at[z] for z in zones))
            rec['bossEn'] = (data.ands[en] if en < len(data.ands) else ' & ').join(
                dict.fromkeys(data.bosses[s]['name'][en] for s in slugs))
        also = list(dict.fromkeys(names[i] for s in slugs for names in data.bosses[s].get('also') or () for i in (li, en)))
        if also:
            rec['also'] = also
        if same[name] > 1:
            rec['biomes'] = biome_names(data, zones, li)
        out.append(rec)
    out += content_rows(data, content, li, en, set(same))
    # одноимённые — рядом: сначала с биомами (по их названиям), карта без биома — последней; боссы одного контента — по имени
    out.sort(key=lambda r: (_name_key(r['map']), not r.get('biomes'), [_name_key(x) for x in r.get('biomes') or ()],
                            _name_key(r['boss']) if r.get('content') else ''))
    return out


def content_rows(data, content, li, en, maps):
    """Строки боссов контента карт для поиска «Карта или босс» (map_rows): бой у каждого свой — шесть боссов маяков ваал не
    бьются вместе. maps — названия карт: строка контента, чьё название есть и у карты, — тоже одноимённая (twin)."""
    names = [data.bosses[s]['places'][0]['name'][li] for s, *_ in content]
    out = []
    for (s, lv, c, m, rows), name in zip(content, names):
        b = data.bosses[s]
        rec = {'map': name, 'boss': b['name'][li], 'keys': [s], 'lv': lv, 'c': c, 'm': m, 'content': True,
               'top': shown(max(r['pct'] for r in rows))}
        if li != en:
            rec['mapEn'], rec['bossEn'] = b['places'][0]['name'][en], b['name'][en]
        if names.count(name) > 1 or name in maps:
            rec['twin'] = True
        out.append(rec)
    return out


def biome_names(data, zones, li):
    """Биомы зон карты названиями игры на языке li, по порядку страницы «Карты» сайта (Data.biome_rank)."""
    ids = {i for z in zones for i in data.map_biomes.get(z, ())}
    got = sorted((b for b in data.biomes if b['id'] in ids), key=lambda b: data.biome_rank[b['id']])
    return [b['name'][li] for b in got]


def _name_key(x):
    return x.lower().replace('ё', 'е')


def biome_rows(data, bosses, li):
    """Где безопаснее (макет 2, biome_rows): строка на биом — сколько у него карт с боссом, на каких из них ни один удар
    босса не «убьёт» и не «может убить» (пара боссов одной карты — по ударам обоих), какая доля ударов боссов биома
    «убьёт» или «может убить». Биомы с одним и тем же набором карт (вода и океан) — одной строкой. Первым — биом, где
    доля таких карт выше; поровну — где опасных ударов меньше. bosses — stage(): строки ударов уже посчитаны. [{name,
    maps, safe — названия карт, share}]."""
    if not data.biomes:
        return []
    by_zone = {}
    for s, _lvl, _c, _m, rows in bosses:
        for p in data.bosses[s]['places']:
            by_zone.setdefault(p['zone'], [p['name'][li], []])[1].extend(rows)
    groups = {}
    for bio in data.biomes:
        zones = frozenset(z for z in by_zone if bio['id'] in data.map_biomes.get(z, ()))
        if zones:
            groups.setdefault(zones, []).append(bio['name'][li])
    sep = data.ands[li] if li < len(data.ands) else ' & '
    out = []
    for zones, names in groups.items():
        bad = sum(1 for z in zones for r in by_zone[z][1] if r['cls'] != 'safe')
        total = sum(len(by_zone[z][1]) for z in zones)
        # разные карты на языке страницы бывают названы одинаково («Ручей» — Creek и Spring): игрок видит на атласе только
        # название, поэтому название — в списке, лишь когда босс не опасен ни на одной карте биома с этим названием
        ok = {}
        for z in zones:
            name = by_zone[z][0]
            ok[name] = ok.get(name, True) and all(r['cls'] == 'safe' for r in by_zone[z][1])
        safe = sorted((n for n, good in ok.items() if good), key=_name_key)
        out.append({'name': sep.join(names), 'maps': len(zones), 'safe': safe, 'share': bad / total if total else 0.0})
    out.sort(key=lambda x: (-len(x['safe']) / x['maps'], x['share']))
    return out


def tier_block(data, hero, zone_level, li):
    """«Боссы карт T<N>»: уровень и сколько боссов какого вида по худшему удару (c: «с одного удара убьют N из M боссов ·
    могут убить ещё K»); где безопаснее — по биомам (карты, где ни один удар босса не «убьёт» и не «может убить»; у пары
    одной карты — по ударам обоих); сколько боссов какого уровня; карты по названию для поиска (у каждой — бой её боссов
    на этом уровне считает сервер отдельным запросом), среди них — боссы контента карт (Разлом, маяки ваал…): в счёт
    боссов тира они не идут — на карте они сверх её босса. Как защититься от боссов тира, здесь нет: совет «чем добрать» —
    дело «Крафта» (слова автора 2026-12-03). Боссов карт на уровне нет (или нет низа разброса в файле) — None."""
    bosses, c = stage(data, hero, zone_level)
    total = len(bosses)
    if not total:
        return None
    groups = [{'lv': key, 'n': sum(1 for x in bosses if x[1] == key)} for key in ('deadly', 'hard', 'fair', 'easy')
              if any(x[1] == key for x in bosses)]
    return {'lv': stage_level(c, any(x[1] == 'fair' for x in bosses)), 'c': c, 'm': total, 'groups': groups,
            'maps': map_rows(data, bosses, li, fights(data, data.content, hero, zone_level)),
            'biomes': biome_rows(data, bosses, li),
            'chaos': hero['es'] > 0 and any(r['c'] > 0 for x in bosses for r in x[4])}


# --- путевой камень: боссы карт его тира с его свойствами ---------------------------------------------------------

def _measured(data, hero, zone_level):
    """Чем меряют удары боссов карт на уровне зоны: [куски удара] по порядку, босс за боссом. У удара из кусков — те, что
    бьют так же, как худший для героя без камня (worst_piece): попадание с уроном в секунду одной мерой не сравнить."""
    out = []
    for s in data.maps:
        for _a, pieces in threats(data, data.bosses[s], zone_level):
            how = worst_piece(data, pieces, hero)[0][0] if len(pieces) > 1 else pieces[0][0]
            out.append([p for p in pieces if p[0] == how])
    return out


def _values(data, hero, blows, st):
    """Меры ударов blows (_measured) по порядку: у удара — наибольший из кусков (heaviest)."""
    return [heaviest(data, pieces, hero, st) for pieces in blows]


def more(before, after):
    """На сколько процентов в среднем больше урона по герою: среднее отношения мер одних и тех же ударов (с камнем / без)
    минус 1; ударов, что что-то снимают, нет — 0."""
    got = [b / a for a, b in zip(before, after) if a > 0]
    return (sum(got) / len(got) - 1) * 100 if got else 0.0


def stone_tier(data, hero, zone_level, li, st, singles):
    """«Боссы карт T<N> с этим камнем» в окне путевого камня: тот же счёт, что у tier_block, со свойствами камня st
    (stone_parts), и рядом — то же без камня.

    {lv, c, m — уровень и сколько боссов какого вида с камнем; c0 — без камня; maps — карты для поиска (map_rows с
    камнем; и боссы контента карт — свойства камня действуют и на них), у каждой c0 — сколько её ударов какого вида без камня, resist — защита её боссов (resist_of),
    lead — записка сайта о бое, когда она есть и босс на карте один, как у боя «Игры» (server._bz_fight); hits — {слаг:
    строки ударов босса с камнем (row_out) и pct0 — число строки, то есть того же куска, без камня}; more — {ключ: на сколько процентов в среднем больше урона по герою от ударов боссов
    тира с одним этим свойством} (singles — {ключ: st одного свойства}); chaos — есть урон хаосом и щит}. Боссов карт на
    уровне зоны нет (или нет низа разброса в файле) — None."""
    full, c1 = stage(data, hero, zone_level, st)
    total = len(full)
    if not total:
        return None
    base, c0 = stage(data, hero, zone_level) if st else (full, c1)
    extra = fights(data, data.content, hero, zone_level, st)
    extra0 = fights(data, data.content, hero, zone_level) if st else extra
    counts0 = {s: c for s, _lvl, c, _m, _rows in base + extra0}
    lead = lambda slugs: {'lead': b['lead'][li] for b in (data.bosses[slugs[0]],) if len(slugs) == 1 and b.get('lead')}      # noqa: E731
    maps = [dict(m, c0={k: sum(counts0.get(s, {}).get(k, 0) for s in m['keys']) for k in KINDS},
                 resist=resist_of(data, m['keys'], li), **lead(m['keys'])) for m in map_rows(data, full, li, extra)]
    pool, hits = hero['pool'], {}
    for s, _lvl, _c, _m, rows in full + extra:
        hits[s] = [dict(row_out(data, r, hero, li, st),
                        pct0=shown(value(data, r['how'], r['hits'], r['types'], hero) / pool * 100)) for r in rows]
    blows = _measured(data, hero, zone_level)
    before = _values(data, hero, blows, None)
    # «Где безопаснее» и «Боссов: …» в карточке камня не нужны (слова автора 2026-12-03: «там интересует конкретный
    # босс… в игре нужно быстро принимать решения») — они в блоке боссов «Игры» (tier_block)
    return {'lv': stage_level(c1, any(x[1] == 'fair' for x in full)), 'c': c1, 'm': total, 'c0': c0,
            'maps': maps, 'hits': hits, 'more': {key: more(before, _values(data, hero, blows, one))
                                                 for key, one in (singles or {}).items()},
            'chaos': hero['es'] > 0 and any(r['c'] > 0 for x in full for r in x[4])}
