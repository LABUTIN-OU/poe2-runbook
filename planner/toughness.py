# -*- coding: utf-8 -*-
"""Выживаемость героя одним числом: сколько ударов он выдерживает в среднем — обычного монстра своего уровня и сильнейших боссов, что ждут
его впереди (Foes), поровну: среднее геометрическое двух чисел. Боссов впереди нет — одни монстры.

    живучесть = запас / (шанс получить удар × доля удара после блока и отклонения × избегание снарядов × что доходит от удара)

запас — здоровье, энергощит и рунический барьер вместе; шанс получить удар — по уклонению; заблокированный удар урона не наносит,
отклонённый слабее; что доходит — по составу урона обычного монстра (MIX): физический режет броня, стихии — сопротивления героя, хаос
снимает энергощит вдвое. Сравнение вещей (herostats.compare) меряет этим числом все статы защиты: сами по себе они складываются долями
лучших аффиксов, и 600 уклонения, с которыми герой уклоняется от 8 ударов из ста, перевешивали бы 1100 энергощита.

Строки, что меняют сам удар, — черты героя (heromodel.traits, раздел taken таблицы статов): «44% уклонения также дарует уменьшение
получаемого урона хаосом», «40% брони также применяется…», «33% шанс избежать снаряда», «физический урон… неудачлив», отклонение от
уклонения и брони, «+6% к предотвращаемому урону от отклонённых ударов», «Вы получаете 25% урона от заблокированных ударов». Они в том
же числе, от чего бы ни пришли.

«Увеличение … пока ваш компаньон находится в вашем присутствии» действует в половине обычных монстров: зверь идёт рядом. У босса герой
бегает один, и там его в счёте нет (crowd).

Блок — шанс, что есть у героя всегда («Chance to Block» подсказок игры), итогом модели: число щита, прибавки узлов и предметов, не выше
максимума (50%). Поднятый щит блокирует наверняка, но это действие игрока, и в числе его нет; прибавок «если недавно …», «пока окружены» —
тоже.

Числа — свои, без счёта урона: у героя, чей урон программа не считает, живучесть та же. Сопротивление действует до предела героя, и
излишек сверх него живучести не прибавляет. Сопротивление хаосу — четвёртое из них: в ударе хаоса меньше, чем любой стихии (MIX), зато щит
под ним уходит вдвое быстрее, и герою на энергощите та же прибавка даёт вдвое больше, чем герою на здоровье. Мера — натуральный
логарифм: множители складываются, и вклад каждого стата виден отдельно (parts), а «туда» и «обратно» — одно число с разным знаком.

Формулы: шанс уклониться от удара монстра = 95% × уклонение / (уклонение + 4 × меткость) — у удара героя по монстру формула другая
(invest, меткость); шанс отклонить = 150% − 150% × меткость / (меткость + 0,12 × отклонение), до 95%, отклонённый удар слабее на 40%;
отклонение = (уклонение и броня своими долями) × увеличение; доля стата, что гасит другой урон, — как броня против своего вида урона, до
сопротивления (Path of Building, CalcDefence: monsterHitChance, deflectChance, armourReduction; оба шанса сверены с poe.ninja на 75
героях: расходятся не больше чем на 0,5 пункта). Меткость монстра по уровню — таблица игры (herodamage: levels). Уклонение, блок и
отклонение действуют на все удары, кроме ударов с красной вспышкой («Blocking completely prevents the damage of an incoming Hit … Some
Skills used by Bosses cannot be blocked. These are indicated by a red glow»: подсказка игры «Block»).
"""
import hashlib
import math

import bossdanger
import herodamage

POOL = ('life', 'es', 'ward')
EVASION, ARMOUR, DEFLECT = 'evasion', 'armour', 'base_deflection_rating_of_evasion_rating'     # DEFLECT — % уклонения в отклонение
CHAOS = 'res_chaos'
RES = ('res_fire', 'res_cold', 'res_lightning', CHAOS)
BLOCK = 'block'         # шанс блока, %
STATS = POOL + (EVASION, DEFLECT, BLOCK, ARMOUR) + RES
SKIN = 'skin'           # черты героя, что меняют удар (state), — часть числа без своего стата
BLOCKED = 'blocked'     # черты о самом блоке (at): (какая доля заблокированного удара доходит, удачлив ли шанс) — часть вклада блока
NEAR = 'near'           # пока рядом компаньон (heromodel.totals): во сколько раз больше уклонение, броня и энергощит (BESIDE)
BESIDE = (EVASION, ARMOUR, 'es')
CAPS = 'caps'           # пределы сопротивлений и максимум блока героя: сколько прибавит лучший аффикс (best)
ASIDE = ('bypassDot', 'moreDot', 'crit')        # черты об уроне во времени и о критическом ударе: живучесть — об обычном ударе
# чьи вклады считаются вместе: стат -> статы, от которых его вклад зависит. Хаос снимает щит вдвое, а сколько в ударе хаоса, решают
# броня и сопротивления; от части ударов боссов не уйти (RED) — уклонение, отклонение и блок спасают от одних и тех же остальных; у героя
# с чертами связаны все (herostats.compare, craftcore._firm)
LINKED = dict({s: frozenset(POOL + (ARMOUR,) + RES) for s in POOL + (ARMOUR,) + RES},
              **{s: frozenset((EVASION, DEFLECT, BLOCK)) for s in (EVASION, DEFLECT, BLOCK)})
MAPS = 65               # с этого уровня монстры — карт (craftplan.MAPS_FROM)
# из чего состоит урон, что убивает героя вне боёв с боссами, по уровню монстра: {уровень: доли (KINDS)}; между уровнями — по прямой, дальше
# краёв — крайний. До карт — сами монстры по таблицам игры 1.0.1 (стихии поровну: какой из них больше, решает зона). На картах — прямой счёт
# смерти (work/damage/f2-exam/mix): удары монстров стай, взрывы редких монстров их же свойствами (один на дюжину ударов: 17 свойств из 36
# бьют стихией сами) и прибавка путевого камня складываются за короткий бой до лечения, и доли таковы, что перемена сопротивления стоит столько же
# здоровья, сколько в этом счёте. Уровень здесь главный: игра прибавляет стихиям монстров 17% до 65-го, 100% на 70-м, 200% на 75-м и 300% с 80-го
# (DefaultMonsterStats.MoreElementalDamage). У боссов — свои удары (Foes). Тот же состав у советов о ресурсах (invest)
KINDS = ('physical', 'fire', 'cold', 'lightning', 'chaos')
MIX = {MAPS - 1: (0.6, 0.37 / 3, 0.37 / 3, 0.37 / 3, 0.03), 65: (0.66, 0.12, 0.06, 0.11, 0.05), 68: (0.58, 0.16, 0.07, 0.13, 0.06),
       70: (0.52, 0.19, 0.08, 0.15, 0.06), 75: (0.38, 0.26, 0.10, 0.20, 0.06), 80: (0.29, 0.32, 0.11, 0.22, 0.06)}
PROJECTILES = 0.2       # каждый пятый удар обычного монстра — снаряд (те же таблицы: на картах 14–22%, в кампании 12–15%)
SOFTER = 40             # на сколько процентов слабее отклонённый удар (BasePercentDamageDeflected)
RED = 0.3               # такая часть сильнейших ударов боссов — с красной вспышкой: от них не уклониться, их не заблокировать и не отклонить
MOST, LEAST = 0.95, 0.05        # предел шанса уклониться и отклонить; меньше этого шанса получить удар не бывает
# удар, чей урон бросают дважды и берут меньший, в среднем слабее на столько: низ разброса у монстров — 2/3 верха, у молнии — 1/3
ROLL, ROLLS = 1 / 15.0, {'lightning': 1 / 6.0}

TOP = 82                # обычных монстров выше на картах нет. С этим пределом шансы уклониться и отклонить у героев 94–99 уровня сходятся с poe.ninja


def foe(hero):
    """Какого уровня обычный монстр, против которого меряют героя (heromodel.context): его собственного, но не выше TOP. None — уровня нет."""
    level = (hero or {}).get('level')
    return min(level, TOP) if level else None


def mix(level):
    """Доли видов урона у монстра такого уровня (MIX): [(вид, доля)]."""
    marks = sorted(MIX)
    level = max(marks[0], min(marks[-1], level))
    top = next(m for m in marks if m >= level)
    low = max(m for m in marks if m <= level)
    k = (level - low) / float(top - low) if top > low else 0.0
    return tuple((kind, a + (b - a) * k) for kind, a, b in zip(KINDS, MIX[low], MIX[top]))


def of(cat, hero, soak):
    """Счёт живучести для героя (heromodel.context) или None — нет его уровня или таблицы монстров. soak — броня → доля
    физического удара монстра (foe), которую она гасит."""
    level = foe(hero)
    if not level or not cat:
        return None
    levels = cat.get('_monster_levels')
    if levels is None:
        # раз на каталог: «Крафт» сравнивает вещи тысячами, а load_cat каждый раз смотрит, не сменился ли файл
        levels = (herodamage.load_cat(cat) or {}).get('levels') or {}
        if not levels.get('accuracy'):
            return None
        cat['_monster_levels'] = levels
    return Toughness(herodamage.level_value({'levels': levels}, 'accuracy', level), soak, level, hero.get('foes'))


def luck(rolls, kind):
    """Во сколько раз меняется в среднем урон удара вида kind, когда его бросают дважды: rolls — {вид: шанс, %} (heromodel.traits)."""
    return 1 - max(-100, min(100, rolls.get(kind, 0))) / 100.0 * ROLLS.get(kind, ROLL)


class Skin:
    """Как удар ложится на героя с такими чертами (heromodel.traits): из каких частей он состоит и чем каждая гасится."""

    def __init__(self, hero):
        """hero — bossdanger.hero_of; сколько доходит через сопротивления, скажут числа героя (blows)."""
        t = hero.get('traits') or {}
        self.hero, self.soaks, self.bypass, self._blows = hero, tuple(t.get('soak') or ()), hero.get('bypass') or 0, {}
        self.rolls = dict(t.get('rolls') or ())
        more = hero.get('armourMore', 1)
        deflect = {of: pct / 100.0 for of, pct in t.get('deflect') or ()}
        self.armour, self.ward = deflect.get('armour', 0) / more, deflect.get('ward', 0)       # отклонение от брони и барьера, долей
        self.inc = max(0.0, 1 + (t.get('deflectInc') or 0) / 100.0)
        self.softer = max(0, min(100, SOFTER + (t.get('deflectMore') or 0))) / 100.0
        self.avoid = 1 - PROJECTILES * min(100, t.get('avoid') or 0) / 100.0
        self.least = max(LEAST, 1 - t.get('evadeCap', 100) / 100.0)

    def blow(self, level):
        """Удар монстра такого уровня (mix) по этому герою — раз на уровень: (чего броня не гасит — [(хаос ли, доля удара, сопротивление)],
        что гасит — [(…, доли брони, уклонения и щита, предел, less)])."""
        got = self._blows.get(level)
        if got is not None:
            return got
        hero, t = self.hero, self.hero.get('traits') or {}
        cap, less = hero.get('armourCap', 0.9), hero.get('less') or 0
        bare = {'physical', *(hero.get('noRes') or ())}         # чему сопротивление героя не помеха
        turns = (hero.get('turn') or {}).get(True) or ()
        open_, soft = [], []
        for kind, share in mix(level):
            hit = {kind: 1.0}
            for frm, to, x in turns:
                if frm == kind:
                    hit[kind], hit[to] = hit[kind] - x, hit.get(to, 0) + x
            for to, x in hit.items():
                weight, res = share * x * hero.get('more', 1) * luck(self.rolls, kind), None if to in bare else 'res_' + to
                if weight <= 0 or to == 'chaos' and hero.get('ci'):
                    continue
                by = {of: pct / 100.0 for of, what, pct in t.get('soak') or () if what == to}
                if to == 'physical':
                    by['armour'] = by.get('armour', 0) + 1
                if by:
                    soft.append((to == 'chaos', weight, res, by.get('armour', 0) / x, by.get('evasion', 0) / x, by.get('es', 0) / x,
                                 cap if to == 'physical' else 0.9, less if to == 'physical' else 0))
                else:
                    open_.append((to == 'chaos', weight, res))
        got = self._blows[level] = open_, soft
        return got


PLAIN = Skin({})
_SKINS = {}             # черты героя -> Skin: у сравнений «Крафта» они одни и те же


def skin_of(hero):
    """Skin героя (bossdanger.hero_of); черт нет — None."""
    traits = hero.get('traits')
    if not traits:
        return None
    key = tuple(sorted(traits.items())), hero.get('ci')
    got = _SKINS.get(key)
    if got is None:
        if len(_SKINS) > 500:
            _SKINS.clear()
        got = _SKINS[key] = Skin(hero)
    return got


class Foes:
    """Сильнейшие удары боссов, что ждут героя впереди (bossdanger.strongest): вторая половина живучести (Toughness.worth). bosses —
    [[(вид, сколько попаданий, [(тип, верх разброса)])]] по боссам, crit — множитель крита монстра. Каждый босс весит одинаково, и каждый
    его удар — тоже. str — подпись для памяти, что живёт дольше состояния (craftdesk.memo_sig)."""

    def __init__(self, crit, bosses):
        self.crit, self.bosses, self._blows = crit, [list(rows) for rows in bosses if rows], {}
        # средний их удар до защиты: с ним и эта половина живучести — урон, который герой выдерживает, как и первая (worth)
        once = lambda how, n: 1 if how in bossdanger.PER_SECOND else crit * (1 if how == 'beam' else n)     # noqa: E731
        self.raw = sum(once(how, n) * sum(x for _t, x in types) / len(rows) for rows in self.bosses for how, n, types in rows) / max(1, len(self.bosses))
        self.sig = hashlib.md5(repr((crit, self.bosses)).encode('utf-8')).hexdigest()

    def __str__(self):
        return self.sig

    def on(self, skin):
        """Эти удары по герою с такими чертами (Blow) — раз на черты."""
        got = self._blows.get(skin)
        if got is None:
            if len(self._blows) > 500:
                self._blows.clear()
            got = self._blows[skin] = Blow(self, skin)
        return got


class Blow:
    """Удары боссов (Foes), как они ложатся на героя с такими чертами (Skin). Правила удара — bossdanger (stone_parts, through); что от чисел
    героя не зависит, сложено заранее: на сравнение остаётся несколько умножений — «Крафт» спрашивает об этом десятки тысяч раз."""

    def __init__(self, foes, skin):
        hero, crit = skin.hero, 1 + (foes.crit - 1) * skin.hero.get('crit', 1)
        bare = {'physical', *(hero.get('noRes') or ())}
        open_, soft, self.dark, self.long, self._kept = {}, {}, [], 0.0, {}
        for rows in foes.bosses:
            for how, n, types in rows:
                hit, whole = how != 'dot', how not in bossdanger.PER_SECOND and how != 'beam'
                mult = hero.get('more', 1) * (1 if hit else hero.get('moreDot', 1)) * (1 if how in bossdanger.PER_SECOND else crit)
                base = {kind: x * (luck(skin.rolls, kind) if hit else 1) for kind, x in types}       # урон во времени не бросают
                turns = (hero.get('turn') or {}).get(hit) or ()
                came = [(to, base.get(frm, 0) * x) for frm, to, x in turns]
                for frm in {frm for frm, _to, _x in turns} & base.keys():
                    base[frm] *= 1 - sum(x for f, _to, x in turns if f == frm)
                for to, x in came:
                    base[to] = base.get(to, 0) + x
                for kind, x in base.items():
                    if x <= 0 or kind == 'chaos' and hero.get('ci'):
                        continue
                    d, w = x * mult, (n if whole else 1) / (len(rows) * float(len(foes.bosses)))
                    if hit and (kind == 'physical' or any(what == kind for _of, what, _pct in skin.soaks)):
                        soft.setdefault(kind, []).append((w * d, bossdanger.ARMOUR * d))
                    else:
                        open_[kind] = open_.get(kind, 0.0) + w * d
                    if kind == 'chaos':
                        if whole:
                            self.dark.append((w / n, n * d, bossdanger.ARMOUR * d))
                        else:
                            self.long += w * d
        res = lambda kind: None if kind in bare else 'res_' + kind      # noqa: E731
        self.open_, self.soft = [(x, res(kind)) for kind, x in sorted(open_.items())], []
        for kind, rows in sorted(soft.items()):
            by = {of: pct / 100.0 for of, what, pct in skin.soaks if what == kind}
            if kind == 'physical':
                by['armour'] = by.get('armour', 0) + 1
            self.soft.append((kind, rows, res(kind), (by.get('armour', 0), by.get('evasion', 0), by.get('es', 0)),
                              hero.get('armourCap', 0.9) if kind == 'physical' else 0.9, (hero.get('less') or 0) if kind == 'physical' else 0))
        self.past, self.bare = hero.get('bypass') or 0, 'chaos' in bare

    def _keep(self, key, make):
        got = self._kept.get(key)
        if got is None:
            if len(self._kept) > 20000:
                self._kept.clear()
            got = self._kept[key] = make()
        return got

    def share(self, at):
        """Какую долю запаса героя с числами at (Toughness.at) снимает такой удар в среднем."""
        both, es, points = 0.0, at['es'], 0
        for weight, res in self.open_:
            both += weight if res is None else weight * (1 - at[res] / 100.0)
        for kind, rows, res, (by_armour, by_evasion, by_es), cap, less in self.soft:
            p = at[ARMOUR] * by_armour + at[EVASION] * by_evasion + es * by_es
            x = self._keep((kind, p), lambda: sum(w * (1 - min(cap, p / (p + d) + less)) for w, d in rows))      # noqa: B023
            both += x if res is None else x * (1 - at[res] / 100.0)
            if kind == 'chaos':
                points = p
        rest = at['life'] + at['ward']
        pool, whole = rest + es, both
        if es > 0:
            whole += self.dark_of(points, es, rest, (1 if self.bare else 1 - at[CHAOS] / 100.0) * (1 - self.past))
            if self.past and rest > 0:
                whole = max(whole, pool * self.past * both / rest)      # урон мимо щита кончает здоровье раньше, чем кончится щит
        return whole / pool


    def race(self, at):
        """Тот же удар для перебора рун (Toughness.race): функция (уклонение, броня, щит, здоровье с барьером) → сколько он весит на каждый
        недостающий до 100% процент (огонь, холод, молния), сколько — от прочего и сколько сверх того снимает хаос со щита."""
        at_, fixed, soft = {e: n for n, e in enumerate(RES[:3])}, [0.0, 0.0, 0.0, 0.0], []
        for x, res in self.open_:
            n = at_.get(res, 3)
            fixed[n] += x / 100.0 if n < 3 else x * (1 if res is None else 1 - at[res] / 100.0)
        for kind, rows, res, (a, e, s), cap, less in self.soft:
            n = at_.get(res, 3)
            soft.append((kind, rows, n, 0.01 if n < 3 else 1 if res is None else 1 - at[res] / 100.0, a, e, s, cap, less))
        left = (1 if self.bare else 1 - at[CHAOS] / 100.0) * (1 - self.past)

        def blow(evasion, armour, es, rest):
            out, points = list(fixed), 0
            for kind, rows, n, k, a, e, s, cap, less in soft:
                p = armour * a + evasion * e + es * s
                out[n] += k * self._keep((kind, p), lambda: sum(w * (1 - min(cap, p / (p + d) + less)) for w, d in rows))      # noqa: B023
                if kind == 'chaos':
                    points = p
            return out, self.dark_of(points, es, rest, left) if es > 0 else 0
        return blow

    def dark_of(self, points, es, rest, left):
        """Сколько хаос снимает со щита es сверх своего урона (хаос снимает щит вдвое): попадание — ещё столько же, пока есть щит; урон во
        времени — по доле щита в запасе."""
        if not self.dark and not self.long:
            return 0
        return self.long * left * es / (2 * (rest + es) - es) + self._keep(('dark', points, es, left), lambda: sum(
            w * min(x * left * (1 - min(0.9, points / (points + d) if points else 0)), es / 2.0) for w, x, d in self.dark))


class Toughness:
    def __init__(self, accuracy, soak, level=1, foes=None):
        """accuracy — меткость монстра, soak — броня → доля физического удара, которую она гасит (of); level — уровень монстра: из чего состоит
        его урон (mix); foes — сильнейшие удары боссов впереди (Foes) или None."""
        self.accuracy, self.soak, self.level, self.foes, self._soaked = float(accuracy), soak, level, foes, {}

    def soaked(self, points):
        """Какую долю физического удара гасит столько брони (soak) — раз на число: у сравнений «Крафта» они повторяются."""
        got = self._soaked.get(points)
        if got is None:
            got = self._soaked[points] = self.soak(points) if points > 0 else 0
        return got

    def state(self, tot, traits=None):
        """Числа защиты героя из итогов модели (heromodel.totals) и его черт (heromodel.traits: занятое здоровье, щит не выше брони…):
        {стат: число, skin — как на него ложится удар (Skin); черт нет — нет и поля}; None — запаса нет."""
        def n(sid):
            return (tot.get(sid) or {}).get('total') or 0
        ward = tot.get('ward') or {}
        # барьер, который урон обходит (idle), не защищает; тот, что герой тратит на умения, — защищает, пока полон
        out = self.at(bossdanger.hero_of(dict({s: n(s) for s in ('life', 'es', ARMOUR) + RES}, traits=traits, ward=0 if ward.get('idle') else n('ward')),
                                          {s: tot[s]['cap'] for s in RES if (tot.get(s) or {}).get('cap') is not None}),
                      n(EVASION), n(DEFLECT), n(BLOCK))
        if out is not None:
            near = tuple((tot.get(s) or {}).get('near') or 1 for s in BESIDE)
            if near != (1, 1, 1):
                out[NEAR] = near
            most = (tot.get(BLOCK) or {}).get('most')
            if most is not None:
                out[CAPS] = dict(out[CAPS], **{BLOCK: most})
        return out

    @staticmethod
    def eased(traits):
        """(Какая доля прибавки брони, какая — щита, какая — здоровья доходит до чисел state) у героя с такими чертами; None — щит связан с бронёй («не поднимается выше
        брони») или часть урона принимает мана, и хватит ли её, зависит от здоровья: числа надо считать заново. Уклонение доходит всё."""
        t = traits or {}
        if t.get('esCap') or t.get('mana'):
            return None
        return (0 if t.get('armourGone') else 1 + (t.get('armour') or 0) / 100.0, 0 if t.get('esGone') else 1,
                0 if t.get('ci') else (100 - min(100, t.get('reserved') or 0)) / 100.0)

    @staticmethod
    def at(hero, evasion, deflect=0, block=0):
        """Числа защиты (state) героя bossdanger.hero_of; сопротивления — не выше их предела. deflect — отклонение в процентах уклонения
        своим статом плана: это та же строка, что у черт, а не ещё одна. block — шанс блока, уже не выше максимума."""
        if hero is None:
            return None
        cap = hero['cap']
        out = {'life': hero['life'], 'es': hero['es'], 'ward': hero['ward'], EVASION: evasion, DEFLECT: deflect, BLOCK: block,
               ARMOUR: hero['armour'] * hero.get('armourMore', 1), CAPS: cap}
        for sid in RES:
            out[sid] = min(hero['res'][sid[4:]], cap[sid[4:]])
        skin = skin_of(hero)
        if skin is not None:
            traits = hero.get('traits') or {}
            out[SKIN] = skin
            out[DEFLECT] = next((x for of, x in traits.get('deflect') or () if of == EVASION), deflect)
            if traits.get('blocked') or traits.get('blockLuck'):
                out[BLOCKED] = min(100, traits.get('blocked') or 0) / 100.0, bool(traits.get('blockLuck'))
        return out

    def hit(self, evasion, least=LEAST):
        """Шанс получить удар, долей."""
        evasion = max(0, evasion)
        return max(least, 1 - MOST * evasion / (evasion + 4 * self.accuracy))

    def deflected(self, rating):
        """Шанс отклонить удар, долей: rating — отклонение героя."""
        return min(MOST, max(0.0, 1.5 * (1 - self.accuracy / (self.accuracy + 0.12 * max(0, rating)))))

    @staticmethod
    def blocked(at):
        """Какую долю урона гасит блок героя с числами at: заблокированный удар урона не наносит, если нет черты BLOCKED."""
        chance, (past, lucky) = at.get(BLOCK, 0) / 100.0, at.get(BLOCKED) or (0, False)
        return (1 - (1 - chance) ** 2 if lucky else chance) * (1 - past)

    def missed(self, at):
        """Какая доля урона обычных ударов доходит до героя с числами at вообще: шанс получить удар, блок, отклонение, избегание снарядов."""
        skin = at.get(SKIN) or PLAIN
        rating = (at[EVASION] * at[DEFLECT] / 100.0 + at[ARMOUR] * skin.armour + at['ward'] * skin.ward) * skin.inc
        return self.hit(at[EVASION], skin.least) * (1 - self.blocked(at)) * (1 - skin.softer * self.deflected(rating)) * skin.avoid

    def blows(self, at):
        """Сколько таких ударов, если каждый доходит, выдерживает запас героя: щит уходит под хаосом вдвое быстрее (bossdanger.through)."""
        skin = at.get(SKIN) or PLAIN
        open_, soft = skin.blow(self.level)
        other, chaos, armour, evasion, es = 0.0, 0.0, at[ARMOUR], at[EVASION], at['es']
        for dark, weight, res in open_:
            x = weight if res is None else weight * (1 - at[res] / 100.0)
            if dark:
                chaos += x
            else:
                other += x
        for dark, weight, res, by_armour, by_evasion, by_es, cap, less in soft:
            points = armour * by_armour + evasion * by_evasion + es * by_es
            x = weight * (1 - min(cap, self.soaked(points) + less)) * (1 if res is None else 1 - at[res] / 100.0)
            if dark:
                chaos += x
            else:
                other += x
        rest, both = at['life'] + at['ward'], other + chaos
        if es <= 0:
            return rest / both
        shield, past = es / (other + 2 * chaos), skin.bypass
        if past and (past >= 1 or past * both * shield >= (1 - past) * rest):
            return rest / (past * both)         # урон мимо щита кончает здоровье раньше, чем кончится щит
        return shield + rest / both

    def dread(self, at, reach=None):
        """Какую долю запаса снимает сильный удар босса впереди (foes) в среднем, вместе с шансом его получить: от части ударов (RED) не уйти.
        reach — missed этих чисел, когда она уже есть. None — боссов впереди нет."""
        got = self.foes.on(at.get(SKIN) or PLAIN).share(at) if self.foes is not None else 0
        return got * (RED + (1 - RED) * (self.missed(at) if reach is None else reach)) if got > 0 else None

    @staticmethod
    def crowd(at):
        """Числа героя среди обычных монстров: рядом компаньон (NEAR)."""
        return dict(at, **{s: at[s] * k for s, k in zip(BESIDE, at[NEAR])}) if at.get(NEAR) else at

    def reach(self, at):
        """Доля ударов, что доходят (missed): (обычных монстров, боссов)."""
        crowd, boss = self.crowd(at), self.missed(at)
        return boss if crowd is at else self.missed(crowd), boss

    def worth(self, at, reach=None):
        """Выживаемость героя с числами at (state), логарифмом: сколько урона он выдерживает — от обычных монстров и от сильнейших ударов
        боссов поровну. reach — reach этих чисел, когда она уже есть."""
        mobs, bosses = self.reach(at) if reach is None else reach
        mob, boss = math.log(self.blows(self.crowd(at)) / mobs), self.dread(at, bosses)
        return mob if boss is None else (mob + math.log(self.foes.raw / boss)) / 2

    def race(self, at):
        """Живучесть для перебора рун (runeset): функция (уклонение, броня, щит, здоровье с барьером) → функция (огонь, холод, молния) → во сколько раз
        живуч герой. Прочее — у героя at; больше число — больше и worth. Что от рун не зависит, сложено заранее: перебор спрашивает десятки раз
        на одно сравнение."""
        skin = at.get(SKIN) or PLAIN
        open_, rows = skin.blow(self.level)
        at_, fixed, soft = {e: n for n, e in enumerate(RES[:3])}, [0.0, 0.0, 0.0, 0.0, 0.0], []         # огонь, холод, молния, прочее, хаос
        for dark, x, res in open_:
            n = 4 if dark else at_.get(res, 3)
            fixed[n] += x / 100.0 if n < 3 else x * (1 if res is None else 1 - at[res] / 100.0)
        for dark, x, res, a, e, s, cap, less in rows:
            n = 4 if dark else at_.get(res, 3)
            soft.append((n, x / 100.0 if n < 3 else x * (1 if res is None else 1 - at[res] / 100.0), a, e, s, cap, less))
        past, foes = skin.bypass, self.foes.on(skin).race(at) if self.foes is not None else None
        bossy = self.foes.on(skin).past if self.foes is not None else 0
        far, passed = 4 * self.accuracy, (1 - self.blocked(at)) * skin.avoid
        turned, by_armour, by_ward = at[DEFLECT] / 100.0, skin.armour, at['ward'] * skin.ward

        near = at.get(NEAR)

        def missed(evasion, armour):
            ev = evasion if evasion > 0 else 0
            return (max(skin.least, 1 - MOST * ev / (ev + far)) * passed
                    * (1 - skin.softer * self.deflected((evasion * turned + armour * by_armour + by_ward) * skin.inc)))

        def hero(evasion, armour, es, rest):
            # bev, bar, bes — среди обычных монстров, рядом с компаньоном (crowd)
            bev, bar, bes = (evasion * near[0], armour * near[1], es * near[2]) if near else (evasion, armour, es)
            hits = list(fixed)
            for n, x, a, e, s, cap, less in soft:
                hits[n] += x * (1 - min(cap, self.soaked(bar * a + bev * e + bes * s) + less))
            fire, cold, light, plain, dark = hits
            reach = missed(evasion, armour)
            mobs = missed(bev, bar) if near else reach
            (bf, bc, bz, bp), extra = foes(evasion, armour, es, rest) if foes is not None else ((0, 0, 0, 0), 0)
            often, pool = RED + (1 - RED) * reach, rest + es
            thin = bossy if es > 0 and rest > 0 else 0

            def worth(f, c, z):
                other = plain + fire * (100 - f) + cold * (100 - c) + light * (100 - z)
                both = other + dark
                if bes <= 0:
                    n = rest / both
                else:
                    shield = bes / (other + 2 * dark)
                    n = rest / (past * both) if past and (past >= 1 or past * both * shield >= (1 - past) * rest) else shield + rest / both
                blow = bp + bf * (100 - f) + bc * (100 - c) + bz * (100 - z)
                share = (blow + extra) / pool
                if thin:
                    share = max(share, thin * blow / rest)
                return n / mobs / (share * often) if share > 0 else (n / mobs) ** 2
            return worth
        return hero

    def parts(self, was, now, listed):
        """{стат: на сколько (логарифмом) меняет живучесть он} — сумма и есть перемена живучести. listed — статы, что слот ищет:
        остальные остаются прежними. Что меняют черты (skin) и отклонение, которого план своим статом не назвал, — у того стата,
        через который они и спасают: уклонения, нет его в списке — брони, запаса; черты блока — у блока. Статы меняются по одному, туда и
        обратно по порядку, и вклад — среднее: то, что двое делают вместе, делится пополам."""
        order = [s for s in (EVASION, ARMOUR) + POOL + RES + (BLOCK,) if s in listed]
        home = {DEFLECT: DEFLECT if DEFLECT in listed else next(iter(order), None)}
        home[SKIN] = home[NEAR] = next(iter(order), home[DEFLECT])
        home[BLOCKED] = BLOCK if BLOCK in listed else home[SKIN]
        moved = [k for k in (SKIN, NEAR, DEFLECT, BLOCKED) + tuple(order) if was.get(k) != now.get(k) and home.get(k, k) is not None]
        out = dict.fromkeys(STATS, 0.0)
        if not moved:
            return out
        reach = {}      # доля ударов, что доходят: от здоровья, щита и сопротивлений не зависит

        def worth(at):
            k = at.get(SKIN), at.get(NEAR), at[EVASION], at[DEFLECT], at[ARMOUR], at['ward'], at.get(BLOCK), at.get(BLOCKED)
            if k not in reach:
                reach[k] = self.reach(at)
            return self.worth(at, reach[k])
        first, last = worth(was), worth(dict(was, **{k: now.get(k) for k in moved}))
        for way in (moved, moved[::-1]):
            at, past = dict(was), first
            for k in way[:-1]:
                at[k] = now.get(k)
                x = worth(at)
                out[home.get(k, k)] += (x - past) / 2
                past = x
            out[home.get(way[-1], way[-1])] += (last - past) / 2
        return out

    def best(self, at, units):
        """Сколько живучести даёт лучший аффикс защиты: units — {стат: лучший его аффикс числом героя}; сопротивление — до предела, блок —
        до максимума."""
        base, caps = self.worth(at), at.get(CAPS) or {}
        most = lambda s: caps.get(s[4:] if s in RES else s, math.inf)     # noqa: E731
        return max([self.worth(dict(at, **{s: min(at[s] + n, most(s))})) - base for s, n in units.items() if n and s in at] or [0])
