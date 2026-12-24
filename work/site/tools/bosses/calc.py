# -*- coding: utf-8 -*-
"""Расчёт ударов всех боссов раздела «Боссы»: таблицы игры одной версии → сохранённый расчёт этой версии.

    python -X utf8 work/site/tools/bosses/calc.py <проект> [--version 0.5.5.10] [--report <файл>] [--out <файл>]
                                                           [--no-marks]

--out — проба: расчёт в этот файл; current.txt (версия, которую показывает сайт) и slugs.json не трогаются.
--no-marks — только с --out: без красных меток «нельзя заблокировать» (версия игры, клиента которой уже нет).

Читает таблицы игры (`work/bestiary/gamedata/<версия>/`, их выгружает fetch.py; красные метки «нельзя заблокировать»
туда же пишет marks.py — без них расчёт останавливается), имена на языках клиента из
каталога программы (`catalog/sources/<версия>`, `catalog/data/<версия>`), список боссов справочника программы
(`knowledge/landmarks.json`, записи вида boss) и ручной слой `work/site/src/bosses/manual.json`. Пишет сохранённый
расчёт `work/site/src/bosses/calc-<версия>.json` — из него и только из него собираются страницы (build_site.py);
таблица адресов `work/site/src/bosses/slugs.json` только дополняется: адрес страницы, раз выданный боссу, не меняется.
Ручной слой расчёт не трогает.

Что откуда — RULES.md рядом: формулы, правила движка, что подтверждено и чем."""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from gamedata import Tables, catalog_path  # noqa: E402

SPELL_CONST = 3.885209          # множитель урона чар монстров (тот же у PoB и poe2db; сверено до единицы)
CRIT_BONUS = 30                 # «Critical Damage Bonus +30%» монстров (poe2db)
# разделы списка: акты кампании (в 0.5 — 1–4 и интерлюдии; в 1.0 — 1–6, интерлюдий нет), вершинные, карты. Раздел без
# боссов в расчёт версии не пишется
SECTIONS = ('act1', 'act2', 'act3', 'act4', 'act5', 'act6', 'interludes', 'pinnacle', 'maps')
INTERLUDE_ZONES = ('P1_', 'P2_', 'P3_')     # зоны интерлюдий 0.5 (в таблице зон игры у них акт 6)
TYPES = ('physical', 'fire', 'cold', 'lightning', 'chaos')

SPELL_KEY = re.compile(r'^spell_(minimum|maximum)_base_(physical|fire|cold|lightning|chaos)_damage$')
DOT_KEY = re.compile(r'^base_(physical|fire|cold|lightning|chaos)_damage_to_deal_per_minute$')
CONV_SKILL = re.compile(r'^active_skill_base_(physical|fire|cold|lightning)_damage_%_to_convert_to_(fire|cold|lightning|chaos)$')
CONV_OTHER = re.compile(r'^non_skill_base_(physical|fire|cold|lightning)_damage_%_to_convert_to_(fire|cold|lightning|chaos)$')
# множитель атаки куска, у которого два источника расходятся (таблица версии и poe2db), — большее, пока они не сойдутся
# (безопасная сторона, RULES.md, правило 8): {id куска: (множитель в десятитысячных, откуда он)}
LARGER_READING = {
    'MPACountessDreamBossWindowShardStormProj': (3000, 'poe2db 11.12.2026: Attack Damage 130%; таблица 1.0.0.2: -6500'),
}
# «…% урона как дополнительный урон <типа>» (1.0: active_skill_base_all_damage_%_to_gain_as_fire у Тракса) — удар больше
GAIN_SKILL = re.compile(r'^active_skill_base_(all|physical|fire|cold|lightning)_damage_%_to_gain_as_(fire|cold|lightning|chaos)$')
NO_DAMAGE = {'base_deal_no_damage', 'spell_skills_deal_no_damage', 'base_deal_no_spell_damage'}
FINAL = {'active_skill_damage_+%_final'}                                   # ×(1 + v/100) ко всему удару
CENTRE = {'voll_slam_damage_+%_final_at_centre'}                           # в центре больнее, у края — без прибавки
FIRST_RING = {'newshocknova_first_ring_damage_+%_final'}                   # первое кольцо больнее: наибольший — оно
# статы со словом damage, которые числа удара по герою не меняют: накопление шока, оглушения, заморозки; урон по
# приспешникам игрока; отложенный показ урона; «не может замораживать»; пролом брони; и рост получаемого героем урона
# от дебаффа (это следствие попадания, а не его сила)
IGNORE = {
    'is_area_damage', 'melee_defer_damage_prediction', 'monster_penalty_against_minions_damage_+%_final_vs_player_minions',
    'hit_damage_stun_multiplier_+%', 'active_skill_hit_damage_stun_multiplier_+%_final', 'melee_hit_damage_stun_multiplier_+%',
    'active_skill_hit_damage_freeze_multiplier_+%_final', 'hit_damage_freeze_multiplier_+%',
    'active_skill_shock_as_though_damage_+%_final', 'active_skill_chill_as_though_damage_+%_final',
    'active_skill_electrocutes_as_though_dealt_damage_+%_final', 'base_lightning_damage_can_electrocute',
    'cold_damage_cannot_freeze', 'armour_break_physical_damage_%_dealt_as_armour_break',
    'physical_damage_taken_+%', 'fire_damage_taken_+%', 'damage_taken_+%_final_from_self',
    'avarius_beam_stacking_increased_damage_taken_+%', 'base_deal_no_damage_over_time',
    'corrupted_blood_on_hit_%_average_damage_to_deal_per_minute_per_stack', 'shield_charge_damage_+%_maximum',
    'monster_immune_to_damage_in_lava_text', 'cannot_be_damaged_by_things_outside_radius',
    'ignore_cannot_be_damaged_by_enemies',
    # 1.0: флаг «кувырок избегает всего урона» — факт о том, что спасает (fact_of), а не сила удара; вампиризм монстра;
    # порча крови после попадания (как corrupted_blood_… выше — следствие попадания, а не его сила)
    'dodge_roll_can_avoid_all_damage', 'base_life_leech_from_physical_attack_damage_permyriad_vs_bleeding_enemies',
    'inflict_%_of_damage_as_corrupted_blood_on_hit',
}
# виды умений-атак (ActiveSkills): урон — от урона монстра его уровня
ATTACK_KINDS = {
    'melee', 'geometry_attack', 'empty_action_attack', 'empty_action_attack_2', 'empty_action_attack_3',
    'empty_action_attack_4', 'empty_action_attack_no_los', 'monster_projectile_weapon', 'effect_driven_attack',
    'geometry_projectiles_attack', 'dash_attack_to_target', 'table_charge', 'shield_charge', 'tracking_slam',
    # виды, которые poe2db помечает как атаку (Attack), сверено 2026-12-01: CrowbellLeapSlam, BitterGuyBrutusSlam,
    # BalbalaWhirl, ViperNapuatziLightningSpear; бросок камня и удар с накоплением — по имени вида того же рода
    'leap_slam', 'brutus_ground_slam', 'blade_flurry', 'viper_napuatzi_lightning_spear',
    'monster_projectile_weapon_no_los', 'supercharged_slam',
}
def is_attack(x):
    """Атака: тип умения игры Attack (так отличают и игра, и poe2db). Типов в таблицах версии нет — по виду умения
    (ATTACK_KINDS)."""
    if x.get('types') is not None:
        return 'Attack' in x['types']
    return x['skill'] in ATTACK_KINDS


# имя из игры не берётся у видов, название которых не говорит, что видит игрок (обычная атака, рывок со щитом
# у монстра без щита, рывок со столом)
NO_GAME_NAME = {'melee', 'shield_charge', 'table_charge', 'dash_to_target', 'dash_attack_to_target'}

# --- имя удара по id умения ------------------------------------------------------------------------------------------
TOKEN = re.compile(r'[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+')
GENERIC = {'Boss', 'Monster', 'Monsters', 'Unique', 'Map', 'MAP', 'Act', 'Interlude', 'League', 'Abyss', 'Metadata'}
# пометки вариантов одного приёма: вблизи / издалека, слева / справа, большой / малый, запуск / конец…
VARIANT = {'Triggered', 'Trigger', 'Near', 'Far', 'Medium', 'Left', 'Right', 'Random', 'Large', 'Small', 'Big',
           'Sides', 'Side', 'Impact', 'Start', 'End', 'Loop', 'Initial', 'Final', 'GA', 'GS', 'GT', 'Version',
           'Alt', 'New', 'Copy', 'Player', 'Targeted', 'Enemy', 'Moving', 'Turn', 'No', 'Appear', 'Forward',
           'Backward', 'Backwards', 'Mid', 'Long', 'Short'}


def stem(effect_id, own):
    """Слова id умения без пометки вида (GS, GA, EAA…), без имени босса (own — слова его id), без пометок варианта и
    номеров: «GSWifeMonsterDelayedBlastLarge» → «DelayedBlast». Пусто — значит, в id нет ничего, кроме этого."""
    words = TOKEN.findall(effect_id)
    if words and words[0].isupper() and len(words[0]) >= 2:
        words = words[1:]
    # пометка фазы «P2», «P1» (LumeriusBossP2FireDonut…, BeastP1Denial… в 1.0) — номер, а не слово приёма; иначе все
    # приёмы фазы сливались бы в один стебель «P»
    words = [w for i, w in enumerate(words) if not (w == 'P' and i + 1 < len(words) and words[i + 1].isdigit())]
    while words and (words[0] in GENERIC or any(_kin(words[0], w) for w in own)):
        words = words[1:]
    kept = [w for w in words if w not in VARIANT and not w.isdigit() and w not in GENERIC]
    return ''.join(kept) or ''.join(w for w in words if not w.isdigit()) or effect_id


def _kin(token, word):
    """Слово id умения — то же, что слово id монстра, или его форма («Azmerian» у «Azmeri»)."""
    if token == word:
        return True
    return len(word) >= 4 and len(token) >= 4 and (token.startswith(word) or word.startswith(token))


def own_words(mid):
    """Слова id монстра, которые повторяют умения в начале своих id («WifeMonster», «KulemakBoss», «SwollenMiller»)."""
    out = set()
    for part in mid.split('/')[2:]:
        out.update(TOKEN.findall(part))
    return out - {'Boss', 'Monster'} | {'Boss', 'Monster'}


# --- урон одного куска ----------------------------------------------------------------------------------------------
def spell_factor(s, level):
    return SPELL_CONST * s['baseEff'] * (1 + s['incEff'] * (level - 1)) * (1 + s['dmgIncEff']) ** (level - 1)


def level_row(s, level):
    """Строка набора статов для монстра этого уровня: последняя, чей ActorLevel не выше; одна — она."""
    rows = sorted(s['levels'], key=lambda r: r['actorLevel'] or 0)
    fit = [r for r in rows if (r['actorLevel'] or 0) <= level]
    return (fit or rows)[-1] if rows else None


def convert(types, conv_skill, conv_other):
    """Перевод урона: сначала умения (до 100%), потом прочий — в остаток; затем стихии → хаос. -> (типы, {тип: сколько в него перешло})."""
    out = {t: list(v) for t, v in types.items()}
    moved = {}
    for src in ('physical', 'lightning', 'cold', 'fire'):
        if src not in out:
            continue
        sk = {dst: v for (s, dst), v in conv_skill.items() if s == src and v}
        ot = {dst: v for (s, dst), v in conv_other.items() if s == src and v}
        total_sk = sum(sk.values())
        if total_sk > 100:
            sk = {k: v * 100.0 / total_sk for k, v in sk.items()}
            total_sk = 100
        room = 100 - total_sk
        total_ot = sum(ot.values())
        if total_ot > room:
            ot = {k: v * room / total_ot for k, v in ot.items()} if total_ot else {}
        share = dict(sk)
        for k, v in ot.items():
            share[k] = share.get(k, 0) + v
        if not share:
            continue
        lo, hi = out.pop(src)
        kept = 100 - sum(share.values())
        if kept > 0:
            out[src] = [lo * kept / 100.0, hi * kept / 100.0]
        for dst, v in share.items():
            cur = out.setdefault(dst, [0.0, 0.0])
            cur[0] += lo * v / 100.0
            cur[1] += hi * v / 100.0
            got = moved.setdefault(dst, [0.0, 0.0])
            got[0] += lo * v / 100.0
            got[1] += hi * v / 100.0
    return out, moved


class Monster:
    """Монстр одной разновидности: множитель урона, разброс, сопротивления, умения."""

    def __init__(self, T, mid):
        self.T, self.id = T, mid
        self.v = T.variety(mid)
        if self.v is None:
            raise KeyError(mid)
        self.mult = self.v['DamageMultiplier'] / 100.0
        self.spread = T.monster_type(self.v)['DamageSpread'] / 100.0
        self.own = own_words(mid)
        self.increased = 0          # «damage_+%» из модов разновидности (увеличение урона)
        self.conv = {}              # перевод урона монстра из модов: (из, в) -> %
        self.mod_doubt = []
        for key in ('Mods', 'Special_Mods', 'Mods2'):
            for mi in self.v.get(key) or []:
                for st, val in T.mod(mi)['stats']:
                    v0 = val[0] if isinstance(val, list) else val
                    if st == 'damage_+%':
                        self.increased += v0
                    elif st and CONV_OTHER.match(st):
                        m = CONV_OTHER.match(st)
                        self.conv[(m.group(1), m.group(2))] = self.conv.get((m.group(1), m.group(2)), 0) + v0
                    elif st and 'damage' in st and st not in IGNORE:
                        self.mod_doubt.append(st)
        seen, self.effects = set(), []
        for e in self.v['GrantedEffects'] or []:
            if e is not None and e not in seen:
                seen.add(e)
                self.effects.append(T.effect(e))

    def piece(self, x, level):
        """Кусок удара на уровне level: {'types': {тип: [мин, макс]}, 'how': 'hit'|'dot', 'avoid', 'centre',
        'doubt': [почему число под сомнением], 'rules': [правила движка без подтверждения]}; None — урона нет."""
        # главный набор статов умения — его урон (так и у poe2db). Дополнительные наборы (AdditionalStatSets) у атак —
        # чужие варианты общего умения (у MeleeAtAnimationSpeedBoss «ComboTEMP40…180» с множителями 40–180%): в число
        # не идут. Дополнительный набор со своим уроном чар — вторая часть того же умения (снаряд и его вторичный
        # снаряд): наибольшая из частей.
        if not x['sets']:
            return None
        best = self._set_damage(x, x['sets'][0], level)
        for s in x['sets'][1:]:
            row = level_row(s, level)
            if not row or not any(k and (SPELL_KEY.match(k) or DOT_KEY.match(k)) for k in row['float']):
                continue
            got = self._set_damage(x, s, level)
            if got and (best is None or total(got['types']) > total(best['types'])):
                best = got
        return best

    def _set_damage(self, x, s, level):
        """Урон набора статов. Атака, у которой в том же наборе урон во времени (удар и горящая земля после него: у
        poe2db у такого куска оба числа — «Attack Damage …» и «Deals … per second»), — большее из удара и урона в
        секунду, как между кусками одного удара (RULES.md, правило 7)."""
        got = self._set_damage_one(x, s, level, False)
        if got and got['how'] == 'dot' and is_attack(x):
            hit = self._set_damage_one(x, s, level, True)
            if hit and total(hit['types']) > total(got['types']):
                return hit
        return got

    def _set_damage_one(self, x, s, level, as_hit):
        row = level_row(s, level)
        if row is None:
            return None
        keys = set(s['implicit']) | set(s['constant']) | set(row['float']) | set(row['additional']) | set(row['flags'])
        keys.discard(None)
        stats = dict(s['constant'])
        stats.update(row['additional'])
        floats = row['float']
        spell = {k: v for k, v in floats.items() if k and SPELL_KEY.match(k)}
        dot = {} if as_hit else {k: v for k, v in floats.items() if k and DOT_KEY.match(k)}
        if keys & NO_DAMAGE and not spell and not dot:
            return None
        doubt, rules = list(self.mod_doubt), []
        types, how = {}, 'hit'
        if spell:
            f = spell_factor(s, level) * self.mult
            for k, v in spell.items():
                m = SPELL_KEY.match(k)
                types.setdefault(m.group(2), [0.0, 0.0])[0 if m.group(1) == 'minimum' else 1] = v * f
        elif dot:
            f = spell_factor(s, level) * self.mult / 0.06 / 60.0
            for k, v in dot.items():
                t = DOT_KEY.match(k).group(1)
                types[t] = [v * f, v * f]
            how = 'dot'
        elif is_attack(x):
            base = self.T.monster_stats(level)['Damage'] * self.mult
            mult = row['baseMultiplier'] or 0
            if x['id'] in LARGER_READING:
                mult = max(mult, LARGER_READING[x['id']][0])      # два чтения — большее (правило 8)
            more = 1 + mult / 10000.0
            types['physical'] = [base * (1 - self.spread) * more, base * (1 + self.spread) * more]
        else:
            return None
        # прочие статы с уроном: известные — в расчёт, незнакомые — число под сомнением
        conv_skill, conv_other = {}, dict(self.conv) if is_attack(x) else {}
        gain = {}                   # (из какого типа или all, в какой) -> % урона как дополнительный урон
        final, centre = 1.0, None
        for k in sorted(keys):
            if not k or k in IGNORE or SPELL_KEY.match(k) or DOT_KEY.match(k) or k in NO_DAMAGE:
                continue
            v = stats.get(k, 0)
            if CONV_SKILL.match(k):
                m = CONV_SKILL.match(k)
                conv_skill[(m.group(1), m.group(2))] = conv_skill.get((m.group(1), m.group(2)), 0) + v
            elif GAIN_SKILL.match(k):
                m = GAIN_SKILL.match(k)
                gain[(m.group(1), m.group(2))] = gain.get((m.group(1), m.group(2)), 0) + v
            elif CONV_OTHER.match(k):
                m = CONV_OTHER.match(k)
                conv_other[(m.group(1), m.group(2))] = conv_other.get((m.group(1), m.group(2)), 0) + v
            elif k in FINAL:
                final *= 1 + v / 100.0
            elif k in CENTRE or k in FIRST_RING:
                centre = 1 + v / 100.0
            elif 'damage' in k or 'convert' in k or 'gain_as' in k:
                doubt.append(k)
        if self.increased:
            final *= 1 + self.increased / 100.0
        types = {t: [lo * final, hi * final] for t, (lo, hi) in types.items()}
        # «…% урона как дополнительный <тип>»: доля урона до перевода — сверху, своим типом (RULES.md, правило 6)
        gained, gained_other = {}, {}
        for (src, dst), v in sorted(gain.items()):
            for t, (lo, hi) in types.items():
                if v and src in ('all', t):
                    for into in ((gained, gained_other) if t != dst else (gained,)):
                        cur = into.setdefault(dst, [0.0, 0.0])
                        cur[0] += lo * v / 100.0
                        cur[1] += hi * v / 100.0
        types, moved = convert(types, conv_skill, conv_other)
        for dst, (lo, hi) in gained.items():
            cur = types.setdefault(dst, [0.0, 0.0])
            cur[0] += lo
            cur[1] += hi
        for dst, (lo, hi) in gained_other.items():
            # урон, ставший этим типом из другого, — и прибавка по уровню монстра, как у переведённого (правило 2)
            cur = moved.setdefault(dst, [0.0, 0.0])
            cur[0] += lo
            cur[1] += hi
        extra_bonus = 0.0
        if moved:
            # прибавка по уровню монстра — той части, что стала стихией (MoreElementalDamage) или хаосом (MoreChaosDamage).
            # Игра её не подтверждает и не опровергает; считается с ней — безопасная сторона, решение автора 2026-12-01
            # (RULES.md, правило 2)
            ms = self.T.monster_stats(level)
            for t, (lo, hi) in moved.items():
                more = (ms['MoreChaosDamage'] if t == 'chaos' else ms['MoreElementalDamage']) / 100.0
                if more:
                    types[t] = [types[t][0] + lo * more, types[t][1] + hi * more]
                    extra_bonus += hi * more
        out = {'types': {t: [round(lo, 2), round(hi, 2)] for t, (lo, hi) in types.items() if hi > 0}, 'how': how,
               'avoid': avoid_of(keys, how), 'doubt': sorted(set(doubt)), 'rules': rules, 'extra': round(extra_bonus, 2)}
        if centre:
            out['centre'] = round(centre, 4)
        return out if out['types'] else None


def avoid_of(keys, how):
    """Что спасает от куска удара — по флагам умения в файлах игры (вид умения не знает; см. fact_of)."""
    if how == 'dot':
        return 'ground'
    return fact_of(keys, None) or 'unknown'


# --- что спасает: только факты из файлов игры ------------------------------------------------------------------------
# Два ответа. Вид удара ('avoid', group_avoid): спасает ли кувырок и откуда выйти; строгость — «нельзя избежать» < «выход
# из области» < «кувырок» < удар вблизи или снаряд, у удара из нескольких кусков — самый строгий из их фактов. И три защиты
# ('def', defences): уклонение, блок, кувырок — у каждой своё «да», «нет» или «не найдено» (RULES.md, «Что спасает»).
STRICT = {'none': 0, 'area': 1, 'roll': 2, 'strike': 3}
NO_EVADE = 'base_skill_cannot_be_avoided_by_dodge_roll_or_evaded_or_blocked'
NONE_FLAGS = {NO_EVADE, 'base_skill_cannot_be_avoided_by_dodge_roll_or_blocked'}
NO_BLOCK = 'base_cannot_be_blocked'
ALWAYS_HIT = 'global_always_hit'        # у игры — «Нельзя уклониться»
# «кувырок»: флаг 0.5 и флаг 1.0 «кувырок избегает всего урона умения» (у Тракса, Сайро, Зверя — часто вместе с первым)
ROLL_FLAGS = {'base_skill_can_be_avoided_by_dodge_roll', 'dodge_roll_can_avoid_all_damage'}
PROJECTILE_KINDS = {'monster_spark', 'ball_lightning', 'viper_napuatzi_lightning_spear'}
MELEE_KINDS = {'melee', 'blade_flurry'}
CHARGE_KINDS = {'shield_charge', 'table_charge'}


def set_keys(x):
    """Статы и флаги главного набора умения (с первой строкой уровней)."""
    s = x['sets'][0] if x['sets'] else None
    if not s:
        return set()
    keys = set(s['implicit']) | set(s['constant'])
    if s['levels']:
        keys |= set(s['levels'][0]['additional']) | set(s['levels'][0]['flags'])
    keys.discard(None)
    return keys


def fact_of(keys, kind, mark=False):
    """Факт из файлов игры о том, что спасает от куска: 'none' | 'roll' | 'area' | 'strike' | None (фактов нет).
    mark — красная метка игры «нельзя заблокировать» на анимации, из которой бьёт кусок (marks.py): True — стоит,
    False — нет, None — стоит не во всех стойках, и его ли она, файлы не говорят."""
    if keys & NONE_FLAGS:
        return 'none'
    if keys & ROLL_FLAGS:
        return 'roll'
    if 'is_area_damage' in keys:
        return 'area'
    if kind in MELEE_KINDS or is_projectile(keys, kind):
        # удар вблизи или снаряд: кувырок спасает; 'roll' — уклонение и блок не спасают (стат или метка)
        return 'roll' if no_block(keys, mark) else 'strike'
    return None


def is_projectile(keys, kind):
    return 'base_is_projectile' in keys or 'projectile' in (kind or '') or kind in PROJECTILE_KINDS


def own_animation(x):
    """Бьёт из своей анимации: удар вблизи, рывок, снаряд. У остальных урон на место ставит событие чужой анимации, а своя у
    них записана для вида («Буря костей» Азинии — анимация «Отложенных взрывов»): без метки в ней ничего не доказано."""
    return x['skill'] in MELEE_KINDS | CHARGE_KINDS or is_projectile(set_keys(x), x['skill'])


def no_block(keys, mark):
    """Красный приём: стат «блок не берёт» или красная метка игры на анимации — у игры это одно и то же (RULES.md)."""
    return bool(mark) or NO_BLOCK in keys


def group_avoid(pieces):
    """Вид удара: самое строгое из фактов ВСЕХ его кусков (флаг запуска удара — тоже факт: «Подрыв трупа» помечен «нельзя
    избежать» на запуске, а урон наносят куски с флагом области; так же метка на замахе запуска — и у того, что он
    пускает); 'strike' — только если факт есть у каждого куска с уроном. pieces — [(умение, урон, метка)]: урон — чем
    считается его число ('hit' или 'dot'), True — числа нет, но признак урона есть, False — урона нет."""
    facts = [fact_of(set_keys(x), x['skill'], mark) for x, dmg, mark in pieces]
    known = [f for f in facts if f]
    if not known:
        return 'unknown'
    best = min(known, key=lambda f: STRICT[f])
    if best == 'strike':
        if any(dmg and not f for (_x, dmg, _mark), f in zip(pieces, facts)):
            return 'unknown'
        if any(no_block(set_keys(x), mark) for x, dmg, mark in pieces):
            return 'roll'
    return best


# кувырок — по виду удара; у 'unknown' ответа нет
ROLL = {'strike': 1, 'roll': 1, 'area': 0, 'beam': 0, 'none': 0}


def settled(T, mid, cards):
    """Сходится ли счёт красных меток у тела: каждая помеченная анимация — у красного удара, и у каждого удара, которому блок
    запретил стат, метка видна. Сходится — вспышек, о которых файлы молчат, у этого монстра нет. cards — его удары с уроном,
    каждый — список умений."""
    clips, blind = set(), False
    for pieces in cards:
        keys = set().union(*map(set_keys, pieces))
        shown = any(T.mark(mid, x['id']) for x in pieces)
        if shown or keys & (NONE_FLAGS | {NO_BLOCK}):
            clips |= set().union(*(T.red_clips(mid, x['id']) for x in pieces))
        blind |= NO_BLOCK in keys and not shown
    return not blind and T.red_clips(mid) <= clips


def no_flash(T, mid, pieces, even):
    """Доказано ли, что красной вспышки у удара этого монстра нет (RULES.md, «Красная метка»): у монстра ни следа красных
    приёмов — или ни один кусок не помечен и не под вопросом, и либо все куски бьют из своих анимаций и метки в них нет,
    либо анимация хоть одного известна и счёт меток тела сходится (even — settled)."""
    if T.no_red(mid):
        return True
    known = [T.shown(mid, x['id']) for x in pieces]
    if any(T.mark(mid, x['id']) is not False for x in pieces) or not any(known):
        return False
    return even or all(known) and all(map(own_animation, pieces))


def defences(avoid, pieces, clear):
    """Ответы трёх защит [уклонение, блок, кувырок]: 1 — спасает, 0 — нет, None — в данных игры не найдено. None вместо
    списка — урон во времени: от него спасает только уход из зоны.
    С версии игры 0.3.0 уклонение и блок работают от любого попадания, и по области тоже, кроме приёмов с красной вспышкой
    (RULES.md). clear — доказано ли, что вспышки у удара нет: не доказано — ни обещания, ни отказа. Запрет любого куска
    снимает защиту со всего удара. pieces — как у group_avoid."""
    if avoid == 'ground':
        return None
    keys = [set_keys(x) for x, _dmg, _mark in pieces]
    red = any(no_block(k, mark) for k, (_x, _dmg, mark) in zip(keys, pieces))
    # попадание: у умения тип Hit (нет ни одного типа — его число считается ударом), и число — не урон во времени
    hits = [k for k, (x, dmg, _mark) in zip(keys, pieces)
            if dmg and dmg != 'dot' and ('Hit' in x['types'] if x.get('types') else dmg == 'hit')]
    works = 1 if clear and hits else None
    evade = 0 if red or any(ALWAYS_HIT in k for k in hits) or any(NO_EVADE in k for k in keys) else works
    block = 0 if red or any(k & NONE_FLAGS for k in keys) else works
    return [evade, block, ROLL.get(avoid)]


# признак урона у куска без числа: множитель атаки, стат урона, флаг области (а не «урона нет» в самом умении);
# пролом брони физическим уроном — тоже признак: ломает броню урон, который кусок наносит
NOT_SIGN = IGNORE - {'is_area_damage', 'armour_break_physical_damage_%_dealt_as_armour_break'}


# виды умений без урона — названный список: смена стойки, призыв, перемещение, превращение, появление
NO_DAMAGE_KINDS = {'change_to_stance1', 'change_to_stance2', 'change_to_stance3', 'change_to_stance4',
                   'change_to_stance5', 'summon_specific_monsters_on_target', 'summon_specific_monsters_in_front',
                   'summon_specific_monsters_on_self', 'move_daemon', 'transform', 'spawn_object', 'walk_emerge',
                   'face_last_target', 'translate_rotate', 'do_nothing', 'izaro_warp', 'monster_dodge',
                   'monster_dodge_target'}


def damage_sign(x):
    s = x['sets'][0] if x['sets'] else None
    if not s or x['skill'] in NO_DAMAGE_KINDS:
        return False
    keys = set_keys(x)
    if keys & NO_DAMAGE:
        return False
    if s['levels'] and s['levels'][0]['baseMultiplier']:
        return True
    return any('damage' in k and k not in NOT_SIGN for k in keys)


BEAM_KINDS = {'trigger_beam', 'single_ground_laser', 'avarius_divine_beam'}


def is_beam(pieces):
    """Луч: вид умения — луч, или в id куска слово Beam / Laser (число попаданий в файлах нет: число — за попадание)."""
    return any(x['skill'] in BEAM_KINDS or {'Beam', 'Beams', 'Laser', 'Lasers'} & set(TOKEN.findall(x['id']))
               for x in pieces)


def top(types):
    return max((hi for lo, hi in types.values()), default=0)


def total(types):
    """Весь удар: сумма верха разброса по типам (перевод урона его не меняет)."""
    return sum(hi for lo, hi in types.values())


def cooldown(x):
    pl = x['perLevel']
    ms = max((r['Cooldown'] or 0) for r in pl) if pl else 0
    return round(ms / 1000.0, 2) if ms else 0


# --- список боссов -------------------------------------------------------------------------------------------------
def split_title(t):
    m = re.match(r'^([^()]*?)\s*\(([^()]*)\)', t)
    return (m.group(1).strip(), m.group(2).strip()) if m else (t.split(':')[0].strip(), '')


def program_languages(root):
    """Языки программы — те же, что у сайта (build_site.py): английский, русский, дальше по коду."""
    codes = [p.stem for p in sorted((Path(root) / 'planner' / 'lang').glob('*.json'))
             if p.stem != 'raw' and re.fullmatch(r'[a-z]{2,3}(-[A-Za-z]{2,4})?', p.stem)]
    order = {'en': 0, 'ru': 1}
    return sorted(codes, key=lambda c: (order.get(c, 2), c))


def boss_list(T, manual, langs, root):
    """Строки списка: раздел, ключ (id записи справочника или монстра), id монстров, место(а), уровни."""
    mv = T.catalog_table('MonsterVarieties')
    names = {mid: {l: mv['Name'][l][i] for l in langs} for i, mid in enumerate(mv['Id'])}
    areas = T.world_areas()
    zone_names = {l: T.area_names(l) for l in langs if l != 'en'}

    def zone(code):
        a = areas.get(code) or {}
        out = {'en': a.get('name') or code}
        for l in langs:
            if l != 'en':
                out[l] = zone_names[l].get(code) or out['en']
        return out

    marks = json.loads((Path(root) / 'knowledge' / 'landmarks.json').read_text(encoding='utf-8'))['landmarks']
    lm = manual.get('landmarks') or {}
    rows, by_mark = [], {}
    for r in marks:
        if r.get('kind') != 'boss':
            continue
        fix = lm.get(r['id']) or {}
        if fix.get('drop'):
            continue
        a = areas.get(r['zone']) or {}
        ru, en = split_title(r['title'])
        level = a.get('area_level')
        if r['zone'] in ('G1_8', 'G1_9'):
            lv = {'kind': 'pair', 'list': [level, level + 1]}
        elif r['zone'].startswith(INTERLUDE_ZONES):
            lv = {'kind': 'interlude', 'list': [level, level + 4, level + 8]}
        else:
            lv = {'kind': 'fixed', 'list': [level]}
        if r['zone'].startswith(INTERLUDE_ZONES):
            section = 'interludes'
        elif isinstance(a.get('act'), int) and 'act%d' % a['act'] in SECTIONS:
            section = 'act%d' % a['act']
        else:
            raise SystemExit('босс %s: зона %s — акт %r, раздела для него нет (SECTIONS в calc.py)' % (
                r['id'], r['zone'], a.get('act')))
        place = {'zone': r['zone'], 'name': zone(r['zone']), 'levels': list(lv['list'])}
        if fix.get('merge'):
            # тот же босс ещё раз, в другой зоне: второе место его строки, его уровень — ещё одна кнопка уровня
            host = by_mark[fix['merge']]
            host['places'].append(place)
            host['levels']['list'] = sorted(set(host['levels']['list']) | set(place['levels']))
            continue
        if fix.get('ids'):
            ids = fix['ids']
        else:
            zb = a.get('bosses') or []
            ids = [b for b in zb if names.get(b, {}).get('ru') == ru or names.get(b, {}).get('en') == en]
            if not ids and ' and ' in en:
                ids = list(zb)
        event = bool(fix.get('ids')) and fix.get('event', False)
        row = {'key': r['id'], 'section': section,
               'ids': ids, 'places': [place], 'levels': lv, 'sort': level or 0, 'title': {'ru': ru, 'en': en},
               'event': event, 'forms': bool(fix.get('forms'))}
        if event:
            place['event'] = {'ru': ru, 'en': en}
        rows.append(row)
        by_mark[r['id']] = row
    for code, a in sorted(areas.items()):
        if 'pinnacle_boss' in T.zone_tags(code):
            for b in a.get('bosses') or []:
                rows.append({'key': b, 'section': 'pinnacle', 'ids': [b], 'sort': a.get('area_level') or 0,
                             'places': [{'zone': code, 'name': zone(code), 'levels': [a.get('area_level')]}],
                             'levels': {'kind': 'fixed', 'list': [a.get('area_level')]}})
    tiers = json.loads(T.catalog('data', 'waystones.json').read_text(encoding='utf-8'))['tiers']
    tier_levels = [(int(t), x['area']) for t, x in sorted(tiers.items(), key=lambda kv: int(kv[0]))]
    maps, order = {}, []
    for code, a in sorted(areas.items()):
        if not code.startswith('Map') or 'pinnacle_boss' in T.zone_tags(code):
            continue
        for b in a.get('bosses') or []:
            n = names.get(b) or {}
            if not n.get('ru') or n['ru'].startswith('[') or 'DNT' in (n.get('en') or ''):
                continue
            key = (n['ru'], n['en'])
            if key not in maps:
                maps[key] = {'ids': [], 'zones': []}
                order.append(key)
            if b not in maps[key]['ids']:
                maps[key]['ids'].append(b)
            if code not in maps[key]['zones']:
                maps[key]['zones'].append(code)
    for key in order:
        m = maps[key]
        rows.append({'key': m['ids'][0], 'section': 'maps', 'ids': m['ids'], 'sort': 0, 'forms': True,
                     'places': [{'zone': z, 'name': zone(z)} for z in m['zones']],
                     'levels': {'kind': 'tier', 'list': [lv for _, lv in tier_levels],
                                'tiers': [t for t, _ in tier_levels]}})
    for r in rows:
        r['ids'] = list(dict.fromkeys(r['ids']))
        r['names'] = [dict(names[i], id=i) for i in r['ids'] if names.get(i)]
    return rows


def slug_of(en):
    """Адрес страницы от английского имени: до первой запятой, без «The» в начале, строчными, дефисами."""
    head = en.split(',')[0].strip()
    head = re.sub(r'^the\s+', '', head, flags=re.I)
    head = head.replace("'", '').replace('’', '')
    return re.sub(r'[^a-z0-9]+', '-', head.lower()).strip('-')


# --- удары босса ---------------------------------------------------------------------------------------------------
def attacks_of(T, row, manual):
    """Удары строки списка на каждом её уровне: ([удары с числом], [приёмы без урона из ручного слоя],
    [удары без числа — число под сомнением или в данных его нет], счёт кусков). Ручной слой (manual['monsters'][id])
    собирает куски в удары сам; куски, которых он не называет, и все куски остальных боссов — по общему правилу:
    куски с одним стеблем id (stem) — один удар, его число — наибольший кусок, сумм нет.
    Формы одного босса (одно английское имя у нескольких разновидностей) — один набор ударов; пара разных боссов —
    удары каждого отдельно (ключ с номером монстра).
    Каждый кусок босса — в ударе, в «Других приёмах» или без признака урона (запуск, призыв, перемещение, стойка):
    счёт — {'placed', 'silent', 'unplaced'}; кусок с признаком урона, не попавший никуда, — ошибка (check.py).
    'marked' счёта — удары, обещание которых сменила красная метка: [(ключ, без метки, с меткой)]."""
    monsters = []
    for mid in row['ids']:
        try:
            monsters.append(Monster(T, mid))
        except KeyError:
            continue
    if not monsters:
        return [], [], [], {'placed': 0, 'silent': 0, 'unplaced': [], 'marked': []}
    levels = row['levels']['list']
    worst = levels[-1]
    en = {}
    for mon in monsters:
        en.setdefault(T.catalog_name(mon.id, 'en'), len(en))
    groups, order = {}, []
    hand_attacks, hand_others = [], []
    forms = row.get('forms')
    marks = {}                  # (чей, кусок) -> красные метки: у форм одного босса файлы действий свои
    owners = []                 # [(монстр, чей)]
    for mon in monsters:
        who = en[T.catalog_name(mon.id, 'en')] if len(en) > 1 and not forms else None
        owners.append((mon, who))
        for x in mon.effects:
            marks.setdefault((who, x['id']), set()).add(T.mark(mon.id, x['id']))
        hand = (manual.get('monsters') or {}).get(mon.id)
        if hand and hand.get('same_as'):
            # та же разновидность под другим именем (карта): тот же набор умений — тот же ручной слой
            hand = (manual.get('monsters') or {}).get(hand['same_as'])
        named = set()
        if hand:
            ids = {x['id']: x for x in mon.effects}
            for h in hand.get('attacks') or []:
                hand_attacks.append((h, [(mon, ids[p]) for p in h['pieces'] if p in ids], who))
                named.update(h['pieces'])
            for h in hand.get('others') or []:
                hand_others.append((h, [(mon, ids[p]) for p in h['pieces'] if p in ids], who))
                named.update(h['pieces'])
        for x in mon.effects:
            if x['id'] in named:
                continue          # кусок, который ручной слой уже собрал в удар или приём
            key = stem(x['id'], mon.own)
            gk = (who, key)
            if gk not in groups:
                groups[gk] = {'stem': key, 'pieces': [], 'who': who}
                order.append(gk)
            if not any(x['id'] == y['id'] and m.mult == mon.mult for m, y in groups[gk]['pieces']):
                groups[gk]['pieces'].append((mon, x))
    # приём с более длинным стеблем, начало которого — стебель другого приёма того же монстра («EpicThrustProj» у
    # «EpicThrust», «SwordSlamCascade» у «SwordSlam»), — часть того же удара
    def words_of(st):
        return TOKEN.findall(st)
    for gk in sorted(order, key=lambda k: -len(words_of(k[1]))):
        w = words_of(gk[1])
        for n in range(len(w) - 1, 0, -1):
            head = (gk[0], ''.join(w[:n]))
            if head in groups and head != gk:
                for mp in groups[gk]['pieces']:
                    if mp not in groups[head]['pieces']:
                        groups[head]['pieces'].append(mp)
                del groups[gk]
                order.remove(gk)
                break
    attacks, others, doubtful = [], [], []
    count = {'placed': 0, 'silent': 0, 'unplaced': [], 'marked': []}

    def mark_of(who, x):
        """Метка куска — самая строгая у форм: есть хоть у одной — есть; неясна хоть у одной — неясна."""
        got = marks[(who, x['id'])]
        return True if True in got else None if None in got else False

    # счёт красных меток каждого тела — по всем его ударам с уроном
    cards = [(who, {x['id'] for _, x in pieces}) for _h, pieces, who in hand_attacks + hand_others] + \
        [(g['who'], {x['id'] for _, x in g['pieces']}) for g in groups.values()]
    even = {}
    for mon, who in owners:
        mine = [[x for x in mon.effects if x['id'] in ids] for whose, ids in cards if whose == who]
        even[mon.id] = settled(T, mon.id, [xs for xs in mine if any(damage_sign(x) or mon.piece(x, worst) for x in xs)])

    def clear_of(who, pieces):
        """Доказано ли, что красной вспышки у удара нет, — у каждой формы босса, у которой он есть."""
        ids = {x['id'] for _, x in pieces}
        mine = [(mon.id, [x for x in mon.effects if x['id'] in ids]) for mon, whose in owners if whose == who]
        return all(no_flash(T, mid, xs, even[mid]) for mid, xs in mine if xs)

    def build(pieces, key, name, who, hand=None):
        """Удар из кусков: числа на каждом уровне. Нет ни одного куска с числом: есть признак урона — удар без числа
        (unknown), нет — None (приём без урона)."""
        hand = hand or {}
        cd = max([cooldown(x) for _, x in pieces] or [0])
        cd = hand.get('cd', cd)
        dmg = [(x, (mon.piece(x, worst) or {}).get('how') or damage_sign(x), mark_of(who, x)) for mon, x in pieces]
        avoid = hand.get('avoid') or group_avoid(dmg)
        plain = hand.get('avoid') or group_avoid([(x, d, False) for x, d, _ in dmg])      # то же без красных меток
        clear = clear_of(who, pieces)
        # луч — если кусок, давший число, — луч (в серии ударов с одним лучом остальные удары лучом не становятся)
        beam_ids = {x['id'] for _, x in pieces if is_beam([x])}
        def unknown():
            # число не считается ни на одном куске (или не на каждом уровне), а признак урона есть: удар без числа
            out = {'key': key, 'name': name, 'monster': pieces[0][0].id, 'pieces': [x['id'] for _, x in pieces],
                   'avoid': avoid, 'def': defences(avoid, dmg, clear), 'cd': cd, 'unknown': True}
            if who is not None:
                out['who'] = who
            if not hand:
                game = game_name([x for _, x in pieces])
                if game:
                    out['game'] = game
            return out

        if not any(mon.piece(x, worst) for mon, x in pieces):
            if not any(d for _, d, _ in dmg):
                return None
            if avoid != plain:
                count['marked'].append((key, plain, avoid))
            return unknown()
        by_level, last = {}, None
        for lv in levels:
            parts = []
            for mon, x in pieces:
                p = mon.piece(x, lv)
                if p:
                    p['from'] = x['id']
                    parts.append(p)
            if not parts:
                return unknown()
            best = max(parts, key=lambda p: total(p['types']) * p.get('centre', 1))
            how = hand.get('how', best['how'])
            if not hand and best['from'] in beam_ids and how == 'hit':
                how = 'beam'          # луч: число — за попадание (сколько попаданий, в файлах нет)
            entry = {'types': best['types'], 'how': how,
                     'doubt': sorted({d for p in parts for d in p['doubt']}), 'rules': []}
            if best.get('extra'):
                # сколько в числе удара прибавки к урону, ставшему стихией или хаосом (правило 2, для отчёта)
                entry['bonus'] = round(best['extra'] * best.get('centre', 1), 1)
            if best.get('centre'):
                # удар больнее в центре: наибольший — в центре, у края — без прибавки
                entry['edge'] = best['types']
                entry['types'] = {t: [lo * best['centre'], hi * best['centre']] for t, (lo, hi) in best['types'].items()}
            if hand.get('edge'):
                pe = [p for p in parts if p['from'] in hand['edge']]
                if pe:
                    entry['edge'] = max(pe, key=lambda p: total(p['types']))['types']
            if hand.get('parts'):
                entry['parts'] = []
                for part in hand['parts']:
                    pp = [p for p in parts if p['from'] in part['pieces']]
                    if pp:
                        entry['parts'].append({'label': part['label'],
                                               'types': max(pp, key=lambda p: total(p['types']))['types']})
            for k in ('types', 'edge'):
                if k in entry:
                    entry[k] = {t: [round(lo, 2), round(hi, 2)] for t, (lo, hi) in entry[k].items()}
            by_level[str(lv)] = entry
            last = best
        how = by_level[str(worst)]['how']
        if how == 'dot' and not hand.get('avoid'):
            avoid = 'ground'
        elif how == 'beam' and not hand.get('avoid') and plain != 'roll':
            avoid = 'beam'
        elif avoid != plain:
            count['marked'].append((key, plain, avoid))
        out = {'key': key, 'name': name, 'monster': pieces[0][0].id, 'pieces': [x['id'] for _, x in pieces],
               'avoid': avoid, 'def': defences(avoid, dmg, clear), 'cd': cd, 'levels': by_level}
        if who is not None:
            out['who'] = who
        for k in ('hits', 'per', 'rate', 'note', 'hear'):
            if k in hand:
                out[k] = hand[k]
        if not hand:
            game = game_name([x for _, x in pieces])
            if game:
                out['game'] = game
        return out

    def tally(pieces, shown):
        for mon, x in pieces:
            if shown:
                count['placed'] += 1
            elif damage_sign(x) or mon.piece(x, worst) is not None:
                count['unplaced'].append(x['id'])
            else:
                count['silent'] += 1

    for h, pieces, who in hand_attacks:
        a = build(pieces, h['key'], h['name'], who, h) if pieces else None
        if a and a.get('unknown'):
            doubtful.append(a)
        elif a:
            attacks.append(a)
        tally(pieces, bool(a))
    for h, pieces, who in hand_others:
        o = {'key': h['key'], 'name': h['name'], 'pieces': h['pieces'],
             'cd': h.get('cd', max([cooldown(x) for _, x in pieces] or [0]))}
        if 'note' in h:
            o['note'] = h['note']
        others.append(o)
        tally(pieces, True)
    used = {}
    for gk in order:
        g = groups[gk]
        key = re.sub(r'(?<!^)(?=[A-Z])', '-', g['stem']).lower()
        if g['who'] is not None:
            key = '%d-%s' % (g['who'] + 1, key)
        n = used.get(key, 0)
        used[key] = n + 1
        if n:
            key = '%s-%d' % (key, n + 1)
        a = build(g['pieces'], key, g['stem'], g['who'])
        tally(g['pieces'], bool(a))
        if not a:
            continue
        if a.get('unknown') or any(e['doubt'] for e in a['levels'].values()):
            doubtful.append(a)
            continue
        attacks.append(a)
    return attacks, others, doubtful, count


def game_names(root, version, langs, english):
    """Название умения игрока на языках клиента (каталог программы: catalog/data/<версия>/names-<код>.json.gz,
    английское → на языке клиента). Нет хотя бы на одном языке — None: тогда имя своё, по общему правилу."""
    import gzip
    out = {'en': english}
    for code in langs:
        if code == 'en':
            continue
        path = catalog_path(root, 'data', version, 'names-%s.json.gz' % code)
        if not path.is_file():
            return None
        key = 'names:' + code
        if key not in _NAMES:
            with gzip.open(path, 'rt', encoding='utf-8') as f:
                _NAMES[key] = json.load(f).get('names') or {}
        local = _NAMES[key].get(english)
        if not local:
            return None
        out[code] = local
    return out


_NAMES = {}


def game_name(pieces):
    """Название из игры: вид умения (ActiveSkills) — умение игрока со своим названием (кроме видов в NO_GAME_NAME).
    -> английское название (на языки страниц его переводит таблица названий каталога программы)."""
    for x in pieces:
        if x['skill'] and x['skill'] not in NO_GAME_NAME and x['name'] and not x['name'].startswith('['):
            return x['name']
    return None


# --- главное -------------------------------------------------------------------------------------------------------
def main(argv):
    root = Path(argv[0]).resolve()
    version = argv[argv.index('--version') + 1] if '--version' in argv else \
        (root / 'catalog' / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
    if version.endswith('-early'):
        version = version[:-len('-early')]          # ранний каталог: таблицы игры — той же версии
    # --out <файл>: проба — расчёт в этот файл; раздел не переключается (current.txt), адреса страниц не дописываются
    trial = Path(argv[argv.index('--out') + 1]).resolve() if '--out' in argv else None
    if '--no-marks' in argv and not trial:
        raise SystemExit('--no-marks — только с --out: сайт без красных меток обещал бы блок там, где игра его не даёт')
    T = Tables(version, root, marks='--no-marks' not in argv)
    src = root / 'work' / 'site' / 'src' / 'bosses'
    manual = json.loads((src / 'manual.json').read_text(encoding='utf-8'))
    langs = program_languages(root)
    rows = boss_list(T, manual, langs, root)

    slugs_path = src / 'slugs.json'
    slugs = json.loads(slugs_path.read_text(encoding='utf-8')) if slugs_path.is_file() else {}
    taken = set(slugs.values())
    bosses, sections = {}, {s: [] for s in SECTIONS}
    report = {'pages': 0, 'no_page': [], 'attacks': 0, 'doubtful': {}, 'rules': {}, 'game_names': 0, 'marked': []}
    for row in rows:
        if not row['names'] and row.get('title'):
            row['names'] = []
        names = row['names']
        en_name = row['title']['en'] if row.get('title') and not row.get('event') else \
            (names[0]['en'] if names else row['key'])
        if row['key'] not in slugs:
            # до запятой; занято — полное имя; и оно занято (тот же босс на картах) — с пометкой раздела
            full = re.sub(r'[^a-z0-9]+', '-', re.sub(r'^the\s+', '', en_name, flags=re.I).replace("'", '').lower()).strip('-')
            tries = [slug_of(en_name), full, full + '-' + {'maps': 'map', 'pinnacle': 'pinnacle'}.get(
                row['section'], row['places'][0]['zone'].lower().replace('_', '-'))]
            s = next((t for t in tries if t and t not in taken), None)
            n = 2
            while s is None:
                s = '%s-%d' % (tries[-1], n) if '%s-%d' % (tries[-1], n) not in taken else None
                n += 1
            slugs[row['key']] = s
            taken.add(s)
        slug = slugs[row['key']]
        attacks, others, doubtful, count = attacks_of(T, row, manual)
        for a in attacks + doubtful:
            if a.get('game'):
                names_of = game_names(root, version, langs, a['game'])
                if names_of:
                    a['gameNames'] = names_of
        hand = {}
        for mid in row['ids']:
            hand.update((manual.get('monsters') or {}).get(mid, {}).get('boss') or {})
        name = boss_name(row, names, langs, manual)
        mons = [m for m in row['ids'] if T.variety(m)]
        resist = T.resists(T.variety(mons[0])) if mons else {}
        if len(mons) > 1 and any(T.resists(T.variety(m)) != resist for m in mons[1:]):
            resist = None
        b = {'section': row['section'], 'key': row['key'], 'ids': row['ids'], 'name': name,
             'places': row['places'], 'levels': row['levels'], 'resist': resist, 'attacks': attacks,
             'others': others + [held(d, row) for d in doubtful],
             'pieces': {'placed': count['placed'], 'silent': count['silent'], 'unplaced': count['unplaced']},
             'sort': row['sort']}
        b.update({k: v for k, v in hand.items() if k in ('cond', 'lead', 'her', 'stages', 'eyebrow', 'maps')})
        if set(row['ids']) & set(manual.get('her') or ()):
            b['her'] = True
        if row.get('event'):
            b['event'] = True
        has = [a for a in attacks if not any(e['rules'] for e in a['levels'].values())]
        b['page'] = bool(has)
        if not row['ids']:
            b['why'] = 'no-monster'
        elif not attacks and not doubtful:
            b['why'] = 'no-attacks'
        elif not has:
            b['why'] = 'all-doubtful'
        bosses[slug] = b
        sections[row['section']].append(slug)
        if b['page']:
            report['pages'] += 1
        else:
            report['no_page'].append((slug, b.get('why')))
        report['attacks'] += len(attacks)
        report['game_names'] += sum(1 for a in attacks if a.get('game'))
        if doubtful:
            report['doubtful'][slug] = [(d['key'], 'no number in the data' if d.get('unknown') else
                                         sorted({x for e in d['levels'].values() for x in e['doubt']})) for d in doubtful]
        report['placed'] = report.get('placed', 0) + count['placed']
        report['silent'] = report.get('silent', 0) + count['silent']
        report['marked'] += [(slug,) + m for m in count['marked']]
        if count['unplaced']:
            report.setdefault('unplaced', {})[slug] = count['unplaced']
        ruled = [a['key'] for a in attacks if any(e['rules'] for e in a['levels'].values())]
        if ruled:
            report['rules'][slug] = ruled
    for s in SECTIONS:
        if s != 'maps':
            sections[s].sort(key=lambda k: bosses[k]['sort'])
    out = {'game': version, 'langs': langs, 'critBonus': CRIT_BONUS,
           'sections': [{'id': s, 'bosses': sections[s]} for s in SECTIONS if sections[s]], 'bosses': bosses}
    if trial:
        trial.write_text(dump(out), encoding='utf-8')
        print('trial -> %s (current.txt and slugs.json untouched)' % trial)
    else:
        (src / ('calc-%s.json' % version)).write_text(dump(out), encoding='utf-8')
        (src / 'current.txt').write_text(version + '\n', encoding='utf-8')
        slugs_path.write_text(json.dumps(dict(sorted(slugs.items())), ensure_ascii=False, indent=1) + '\n',
                              encoding='utf-8')
    if T.tags_version != version:
        print('zone tags (pinnacle arenas): %s — the early catalogue has none' % (
            'from %s, the early catalogue\'s base' % T.tags_version if T.tags_version else 'NOT FOUND'))
    print('bosses %d, pages %d, attacks %d with a number (game names %d), %d without a number at %d bosses' % (
        len(bosses), report['pages'], report['attacks'], report['game_names'],
        sum(len(v) for v in report['doubtful'].values()), len(report['doubtful'])))
    # каждый кусок босса — на странице (в ударе или «Других приёмах») или без признака урона; иначе — ошибка
    print('pieces: %d on the pages, %d without a sign of damage (launch, summon, movement, stance), %d with a sign '
          'of damage on no page' % (report['placed'], report['silent'], sum(len(v) for v in report.get('unplaced', {}).values())))
    for slug, ids in sorted(report.get('unplaced', {}).items()):
        print('  NOT PLACED %s: %s' % (slug, ', '.join(ids)))
    # красная метка сменила вид удара (strike → roll), а стата base_cannot_be_blocked нет: список каждой версии — отсюда
    print('red mark, no stat: %d attacks changed' % len(report['marked']) if T.marks else 'red marks: NOT READ (--no-marks)')
    for slug, key, was, now in sorted(report['marked']):
        print('  %s %s: %s -> %s' % (slug, key, was, now))
    cards = [a['def'] for b in bosses.values() for a in b['attacks'] + b['others'] if 'def' in a]
    said = [d for d in cards if d and d != [None] * 3]
    print('defences, attacks (saves / fails / not found): %s; no answer at all %d, damage over time %d' % (
        ', '.join('%s %s' % (name, ' / '.join(str(sum(d[i] is x for d in said)) for x in (1, 0, None)))
                  for i, name in enumerate(('evasion', 'block', 'dodge roll'))),
        cards.count([None] * 3), cards.count(None)))
    if '--report' in argv:
        Path(argv[argv.index('--report') + 1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    return 0


def held(d, row):
    """Удар без числа — в «Другие приёмы»: тип урона, если он посчитан (число под сомнением), иначе тип не найден."""
    out = {'key': d['key'], 'name': d['name'], 'monster': d['monster'], 'pieces': d['pieces'], 'cd': d['cd'],
           'avoid': d['avoid'], 'def': d['def'], 'held': True}
    if d.get('unknown'):
        out['unknown'] = True
    else:
        out['types'] = d['levels'][str(row['levels']['list'][-1])]['types']
        out['doubt'] = sorted({x for e in d['levels'].values() for x in e['doubt']})
    if d.get('who') is not None:
        out['who'] = d['who']
    if d.get('gameNames'):
        out['gameNames'] = d['gameNames']
    return out


def tidy(x):
    """Числа расчёта — до десятых: на странице они целые, десятые нужны только самым малым ударам."""
    if isinstance(x, float):
        return round(x, 1)
    if isinstance(x, list):
        return [tidy(v) for v in x]
    if isinstance(x, dict):
        return {k: tidy(v) for k, v in x.items()}
    return x


def dump(out):
    """Сохранённый расчёт: шапка, потом босс — строка (версии сравниваются построчно)."""
    head = {k: v for k, v in out.items() if k != 'bosses'}
    lines = ['{', ' "head": ' + json.dumps(head, ensure_ascii=False, separators=(',', ':')) + ',', ' "bosses": {']
    items = list(out['bosses'].items())
    for i, (slug, b) in enumerate(items):
        lines.append('  %s: %s%s' % (json.dumps(slug), json.dumps(tidy(b), ensure_ascii=False, separators=(',', ':')),
                                     ',' if i < len(items) - 1 else ''))
    lines += [' }', '}', '']
    return '\n'.join(lines)


def boss_name(row, names, langs, manual):
    """Имя босса на языках клиента: одна разновидность — её имя; пара или событие — имена через «и» (слово «и» —
    у сборки, здесь — список имён)."""
    if not names:
        t = row.get('title') or {}
        return {'parts': [{l: t.get(l) or t.get('en') or row['key'] for l in langs}]}
    seen, parts = set(), []
    for n in names:
        if n['en'] in seen:
            continue
        seen.add(n['en'])
        parts.append(n)
    if len(parts) > 1 and (row.get('forms') or (not row.get('event') and row.get('title')
                                                and ' and ' not in row['title']['en'])):
        parts = parts[:1]            # формы одного босса — одно имя (первой формы)
    if len(parts) > 1 and row.get('title') and not row.get('event'):
        t = row['title']['en']
        parts.sort(key=lambda n: t.find(n['en'].split(',')[0].split(' of ')[0].split()[-1]) % 10000)
    return {'parts': parts}


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
