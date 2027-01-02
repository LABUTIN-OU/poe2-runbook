# -*- coding: utf-8 -*-
"""Расчёт ударов всех боссов раздела «Боссы»: таблицы игры одной версии → сохранённый расчёт этой версии.

    python -X utf8 work/site/tools/bosses/calc.py <проект> [--version 0.5.5.10] [--report <файл>] [--out <файл>]
                                                           [--no-marks]

--out — проба: расчёт в этот файл; current.txt (версия, которую показывает сайт) и slugs.json не трогаются.
--no-marks — только с --out: без красных меток «нельзя заблокировать» и без ударов невидимых помощников (версия игры,
клиента которой уже нет).

Читает таблицы игры (`work/bestiary/gamedata/<версия>/`, их выгружает fetch.py; красные метки «нельзя заблокировать» и
невидимых помощников туда же пишет marks.py — без них расчёт останавливается), имена на языках клиента из
каталога программы (`catalog/sources/<версия>`, `catalog/data/<версия>`), список боссов справочника программы
(`knowledge/landmarks.json`, записи вида boss), зоны и метки зон той же версии (`work/dat/<версия>/`) и ручной слой
`work/site/src/bosses/manual.json`. Кто в разделе — RULES.md, «Кто в разделе»; боссов файлов игры, которых раздел не
взял и о которых ручной слой не говорит почему, расчёт перечисляет в конце (NOT IN THE SECTION, unlisted). Пишет сохранённый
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
import biomes  # noqa: E402
from gamedata import Tables, catalog_path  # noqa: E402

SPELL_CONST = 3.885209          # множитель урона чар монстров (тот же у PoB и poe2db; сверено до единицы)
CRIT_BONUS = 30                 # «Critical Damage Bonus +30%» монстров (poe2db)
# разделы списка: акты кампании (в 0.5 — 1–4 и интерлюдии; в 1.0 — 1–6, интерлюдий нет), испытания Восхождения, храм
# Атзири, вершинные, карты, контент карт (боссы без своей зоны: Разлом, маяки ваал…). Раздел без боссов в расчёт версии
# не пишется
SECTIONS = ('act1', 'act2', 'act3', 'act4', 'act5', 'act6', 'interludes', 'trials', 'temple', 'pinnacle', 'maps', 'content')
INTERLUDE_ZONES = ('P1_', 'P2_', 'P3_')     # зоны интерлюдий 0.5 (в таблице зон игры у них акт 6)
LEVEL_STEP = 5                  # уровень боя задаёт ключ или герой: край, каждый пятый уровень, край (ladder)
# названия контента карт, которых нет в EndgameMapContent: id контента → строка клиента (ClientStrings)
CONTENT_STRINGS = {'CorruptedNexus': 'EndgameMapContentNameNexus', 'Cleansed': 'EndgameMapContentNameSanctified'}
# пометка раздела в адресе страницы, когда имя (и до запятой, и полное) уже занято; прочие разделы — зона босса
SLUG_MARK = {'maps': 'map', 'content': 'map', 'pinnacle': 'pinnacle'}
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
# сила чар и урона в секунду — одна у всех монстров: множитель урона разновидности — только у атак (RULES.md, правило 1)
SPELL_STRENGTH = 0.67
# чары, которых ни одна запись боя не застала на герое, а прежнее число — смертельное: пока не измерены — большее из двух
# чтений, как у удара неясного вида (правило 1): {id умения: что известно}
UNMEASURED = {
    'GSYamaTimeFreezeSlam': 'Белый Яма, «Удар с остановкой времени»: шесть боёв 1.0, герой каждый раз в безопасном кольце (25.12.2026)',
}
# «…% урона как дополнительный урон <типа>» (1.0: active_skill_base_all_damage_%_to_gain_as_fire у Тракса) — удар больше
GAIN_SKILL = re.compile(r'^active_skill_base_(all|physical|fire|cold|lightning)_damage_%_to_gain_as_(fire|cold|lightning|chaos)$')
NO_DAMAGE = {'base_deal_no_damage', 'spell_skills_deal_no_damage', 'base_deal_no_spell_damage'}
# «урона не наносит», а урон попадания рядом записан (RULES.md, правило 11). У этих видов измерено: снаряд сам не ранит, ранит
# взрыв, который он вызывает, — у взрыва своё умение и своё число. {вид умения: где измерено}. У прочих видов записанное число
# остаётся (безопасная сторона): записи нет, а у monster_projectile_spell записи говорят разное — осколок Ямы не ранит, а осколок
# его двойника бывает и сильнее взрыва
FLAG = 'base_deal_no_damage'
MUTE_KINDS = {
    'decelerating_projectile': 'Кабала: gkN-b1225TM, семь клинков сквозь героя, 6,9–75,8 с',
}
# взмахи слабее главного набора статов умения уменьшают его число, только когда измерены (RULES.md, правило 12).
# {(умение, номер набора): где измерено}
SWINGS_MEASURED = {
    ('MeleeAtAnimationSpeedBoss', 2): 'Сайро, ×0,6: aCyF6mm38Zg 39,0 с',
    ('MeleeAtAnimationSpeedBoss', 3): 'Элзара, ×0,8: 9xD5YuWJmR4 227,5–236,6 с, 9nf9DYTEgb8 643,3 и 699,5 с',
}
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
    # 1.0.1, новые боссы раздела: урон по тотемам (мод Августа и Тиберия) — не по герою; хаос не снимает двойной
    # энергощит самого босса (Косис); наименьшая сила шока — следствие попадания; номер картинки попадания (Бледный Ангел);
    # «вблизи слабее» у снаряда Утреда — число удара наибольшее, издалека
    'damage_vs_tiki_totems_+%', 'base_chaos_damage_does_not_damage_energy_shield_extra_hard',
    'shock_minimum_damage_taken_increase_%', 'damage_hit_effect_index',
    'monster_reverse_point_blank_damage_-%_at_minimum_range',
}
INCREASED = 'damage_+%'                                                    # увеличение урона монстра: все прибавки складываются
# статы урона из файла тела (.ot), которые удара не меняют: они у каждого монстра игры (monster.ot) — оглушение, критический
# удар, кровотечение на ходу, предел защиты самого монстра — или о том, что по телу не бьют, или об уроне, который отражён в
# него самого (призрачная пушка капитана Хартлина)
BODY_IGNORE = {
    'base_critical_hit_damage_bonus', 'bleeding_moving_damage_%_of_base_override', 'maximum_physical_damage_reduction_%',
    'melee_defer_damage_prediction', 'melee_hit_damage_stun_multiplier_+%_final_from_ot',
    'physical_hit_damage_stun_multiplier_+%_final_from_ot', 'base_cannot_be_damaged',
    'physical_reflect_damage_taken_+%', 'elemental_reflect_damage_taken_+%',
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


def stem(effect_id, own, called=()):
    """Слова id умения без пометки вида (GS, GA, EAA…), без имени босса (own — слова его id), без пометок варианта и
    номеров: «GSWifeMonsterDelayedBlastLarge» → «DelayedBlast». Пусто — значит, в id нет ничего, кроме этого.
    called — слова имени, которых в id монстра нет, и в начале, и в конце (ручной слой, words): умения Чолотля зовутся
    «BlackJaw…», умения Валена — «TwilightExecutioner…»."""
    words = TOKEN.findall(effect_id)
    if words and words[0].isupper() and len(words[0]) >= 2:
        words = words[1:]
    # пометка фазы «P2», «P1» (LumeriusBossP2FireDonut…, BeastP1Denial… в 1.0) — номер, а не слово приёма; иначе все
    # приёмы фазы сливались бы в один стебель «P»
    words = [w for i, w in enumerate(words) if not (w == 'P' and i + 1 < len(words) and words[i + 1].isdigit())]
    while words and (words[0] in GENERIC or words[0] in called or any(_kin(words[0], w) for w in own)):
        words = words[1:]
    while len(words) > 1 and words[-1] in called:
        words = words[:-1]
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
        kind = T.monster_type(self.v)
        self.spread = kind['DamageSpread'] / 100.0
        self.base = 'MinionDamage' if kind.get('IsSummoned') else 'Damage'      # столбец, от которого его атака (правило 9)
        self.hands = {}             # {умение из его карточек: Monster, который им на деле бьёт} — помощник (attacks_of)
        self.own = own_words(mid)
        self.increased = 0          # увеличение урона: из модов разновидности и из файла её тела
        self.conv = {}              # перевод урона монстра оттуда же: (из, в) -> %
        self.mod_doubt = []
        given = [stat for key in ('Mods', 'Special_Mods', 'Mods2') for mi in self.v.get(key) or [] for stat in T.mod(mi)['stats']]
        for st, val in given + [stat for stat in T.body(mid).items() if stat[0] not in BODY_IGNORE]:
            v0 = val[0] if isinstance(val, list) else val
            if st == INCREASED:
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
        # главный набор статов умения — его урон (так и у poe2db). Дополнительный (AdditionalStatSets) со своим уроном чар —
        # вторая часть того же умения (снаряд и его вторичный снаряд), а у удара вблизи дополнительные — сила отдельных
        # взмахов (_swung): наибольшая из частей.
        if x['id'] in self.hands:
            return self.hands[x['id']].piece(x, level)      # бьёт помощник: его телом и его силой (правило 9)
        best = None
        for s in self._own_sets(x, level):
            got = self._set_damage(x, s, level)
            if got and (best is None or total(got['types']) > total(best['types'])):
                best = got
        return best

    def parts(self, x, level):
        """Всё, чем умение ранит на уровне level: у каждого набора статов — попадание и урон в секунду порознь (удар и
        горящая земля после него). Из них piece берёт одно число удара, hidden — то, что герою может быть больнее."""
        if x['id'] in self.hands:
            return self.hands[x['id']].parts(x, level)
        got = [self._set_damage_one(x, s, level, how) for s in self._own_sets(x, level) for how in ('hit', 'dot')]
        return [p for p in got if p]

    def _own_sets(self, x, level):
        """Наборы статов, чей урон — урон самого умения: главный (у удара вблизи — наборы его взмахов) и дополнительные со
        своим уроном чар."""
        own = self._swung(x, level)
        return own + [s for s in x['sets'][1:] if s not in own and any(
            k and (SPELL_KEY.match(k) or DOT_KEY.match(k)) for k in (level_row(s, level) or {}).get('float', ()))]

    def _used(self, x):
        """Номера наборов статов, которыми бьют взмахи удара вблизи: у каждого взмаха номер — в файле тела (marks.py, blows).
        О взмахах файлы молчат или такого номера у умения нет — главный (0)."""
        count = len(x['sets'])
        used = self.T.swings(self.id, x['id']) if x['skill'] in MELEE_KINDS and count > 1 else None
        return list(dict.fromkeys(i if i < count else 0 for i in used or (0,)))

    def _swung(self, x, level):
        """Наборы статов, по которым считается удар вблизи (RULES.md, правило 12), — наборы его взмахов. Главный, которым не бьёт
        ни один взмах, уходит, когда взмахи измерены (SWINGS_MEASURED) или не слабее его ни для какого героя (covers); иначе он
        остаётся рядом с ними: вниз — только по замеру."""
        main, used = x['sets'][:1], self._used(x)
        own = [x['sets'][i] for i in used] if main else []
        if 0 in used or all((x['id'], i) in SWINGS_MEASURED for i in used):
            return own
        ours, whole = ([p for p in (self._set_damage(x, s, level) for s in sets) if p] for sets in (own, main))
        return own if all(any(covers(a, b) for a in ours) for b in whole) else main + own

    def unproven(self, x, level):
        """Главным набором не бьёт ни один взмах, а записи, что взмахи слабее, нет: он остаётся в числе (правило 12)."""
        if x['id'] in self.hands:
            return self.hands[x['id']].unproven(x, level)
        return 0 not in self._used(x) and x['sets'][0] in self._swung(x, level)

    def _set_damage(self, x, s, level):
        """Урон набора статов. Атака, у которой в том же наборе урон во времени (удар и горящая земля после него: у
        poe2db у такого куска оба числа — «Attack Damage …» и «Deals … per second»), — большее из удара и урона в
        секунду, как между кусками одного удара (RULES.md, правило 7)."""
        got = self._set_damage_one(x, s, level)
        if got and got['how'] == 'dot' and is_attack(x):
            hit = self._set_damage_one(x, s, level, 'hit')
            if hit and total(hit['types']) > total(got['types']):
                return hit
        return got

    def _set_damage_one(self, x, s, level, only=None):
        """Урон набора статов; only — одно попадание ('hit') или один урон в секунду ('dot'). Чары бьют или атака, файлы не
        говорят (тип «атака», а число попадания — чар) — большее из двух чтений (RULES.md, правило 1)."""
        got = self._read_set(x, s, level, only)
        if got and got['spell'] and got['how'] == 'hit' and (is_attack(x) or x['id'] in UNMEASURED):
            return max(got, self._read_set(x, s, level, only, own=True), key=lambda p: total(p['types']))
        return got

    def _read_set(self, x, s, level, only=None, own=False):
        """Одно чтение набора: сила чар и урона в секунду — SPELL_STRENGTH; own — множитель монстра, как у атаки."""
        row = level_row(s, level)
        if row is None:
            return None
        keys = set(s['implicit']) | set(s['constant']) | set(row['float']) | set(row['additional']) | set(row['flags'])
        keys.discard(None)
        stats = dict(s['constant'])
        stats.update(row['additional'])
        floats = row['float']
        spell = {} if only == 'dot' else {k: v for k, v in floats.items() if k and SPELL_KEY.match(k)}
        dot = {} if only == 'hit' else {k: v for k, v in floats.items() if k and DOT_KEY.match(k)}
        if FLAG in keys and x['skill'] in MUTE_KINDS:
            spell = {}              # снаряд сам не ранит: урон рядом с флагом не действует (правило 11)
        if keys & NO_DAMAGE and not spell and not dot:
            return None
        doubt, rules = list(self.mod_doubt), []
        types, how = {}, 'hit'
        strength = self.mult if own else SPELL_STRENGTH
        if spell:
            f = spell_factor(s, level) * strength
            for k, v in spell.items():
                m = SPELL_KEY.match(k)
                types.setdefault(m.group(2), [0.0, 0.0])[0 if m.group(1) == 'minimum' else 1] = v * f
        elif dot:
            f = spell_factor(s, level) * strength / 0.06 / 60.0
            for k, v in dot.items():
                t = DOT_KEY.match(k).group(1)
                types[t] = [v * f, v * f]
            how = 'dot'
        elif only != 'dot' and is_attack(x):
            base = self.T.monster_stats(level)[self.base] * self.mult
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
        if how == 'dot':
            # перевод урона, «урон как дополнительный» и «больнее в центре» — только у попаданий (RULES.md, «Формулы»)
            conv_skill, conv_other, gain, centre = {}, {}, {}, None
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
        # прибавка по уровню монстра к стихиям (MoreElementalDamage) и хаосу (MoreChaosDamage) — ко всему такому урону, каким бы он
        # ни был сначала (RULES.md, правило 2); у атаки он весь — из физического, а чтение множителем монстра — прежнее число
        extra_bonus, ms = 0.0, self.T.monster_stats(level)
        for t, (lo, hi) in (moved if own else {t: v for t, v in types.items() if t != 'physical'}).items():
            more = (ms['MoreChaosDamage'] if t == 'chaos' else ms['MoreElementalDamage']) / 100.0
            if more:
                types[t] = [types[t][0] + lo * more, types[t][1] + hi * more]
                extra_bonus += hi * more
        out = {'types': {t: [round(lo, 2), round(hi, 2)] for t, (lo, hi) in types.items() if hi > 0}, 'how': how,
               'avoid': avoid_of(keys, how), 'doubt': sorted(set(doubt)), 'rules': rules, 'extra': round(extra_bonus, 2),
               'part': (self.id, x['id'], x['sets'].index(s), how), 'spell': bool(spell)}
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


# виды умений без урона — названный список: смена стойки, призыв, перемещение, превращение, появление. move_daemon сам не
# бьёт, но выпускает помощника, который бьёт своим умением (helped)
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


def flagged(x):
    """Умение с флагом «урона не наносит», у которого урон попадания всё-таки записан (правило 11). Снаряд измеренного вида
    (MUTE_KINDS) — кусок удара, которым он взрывается: взрыв, которого слова id с ним не связывают, называет ручной слой
    (launched), иначе снаряд остался бы ни на одной странице."""
    return FLAG in set_keys(x) and any(v and k and SPELL_KEY.match(k) for r in x['sets'][0]['levels'] for k, v in r['float'].items())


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


def biggest(parts):
    """Кусок, который даёт число удара: наибольший; у удара «больнее в центре» — по центру."""
    return max(parts, key=lambda p: total(p['types']) * p.get('centre', 1), default=None)


def added(many):
    """Куски, которые достают героя разом: урон каждого типа складывается, и низ разброса, и верх."""
    out = {}
    for types in many:
        for t, (lo, hi) in types.items():
            was = out.get(t, (0, 0))
            out[t] = [was[0] + lo, was[1] + hi]
    return out


def covers(a, b):
    """Кусок a не слабее куска b ни для какого героя: бьёт так же, и каждого типа урона в нём не меньше — и у низа разброса,
    и у верха."""
    return a['how'] == b['how'] and all(t in a['types'] and a['types'][t][0] >= lo and a['types'][t][1] >= hi
                                        for t, (lo, hi) in b['types'].items())


def hidden(best, parts):
    """Куски, которых за числом удара best не видно, а какому-то герою они больнее: все, кого не перекрывает другой
    (covers). Удар на 5 856 холодом герою с 75% сопротивления — 1 464, а кусок на 2 928 холодом и 2 928 физическим — 3 660.
    parts — [(кусок, его число)]; ответ — какие куски."""
    out = []
    for i, p in parts:
        if not any(covers(q, p) for q in [best] + [q for _i, q in out]):
            out = [(j, q) for j, q in out if not covers(p, q)] + [(i, p)]
    return [i for i, _p in out]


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


def ladder(low, high):
    """Уровни боя от low до high — там, где уровень задаёт ключ испытания или уровень героя: оба края и каждый пятый
    уровень между ними."""
    return [low] + list(range(low // LEVEL_STEP * LEVEL_STEP + LEVEL_STEP, high, LEVEL_STEP)) + [high] * (high > low)


def grown(low, flags):
    """Уровни зоны кампании, которую по ходу сюжета поднимают флаги заданий: младший low и на сколько поднимает каждый
    флаг (flags — zone_facts). Порядок заданий выбирает игрок, поэтому возможен любой набор флагов."""
    levels = {low}
    for up in flags:
        levels |= {x + up for x in levels}
    return sorted(levels)


def content_names(T, root, langs):
    """{id контента карты: {язык: название}} словами клиента: значок узла атласа (EndgameMapContent.Name — из файла
    биомов версии, а нет его ещё — из тех же таблиц, что читает biomes.py) и строки клиента (CONTENT_STRINGS)."""
    path = Path(root) / 'work' / 'bestiary' / 'biomes' / ('names-%s.json' % T.version)
    if path.is_file():
        names = json.loads(path.read_text(encoding='utf-8'))
    else:
        names = biomes.build(root, T.version)[1]
    out = {i: {l: (names['content'].get(l) or {}).get(i) or en for l in langs} for i, en in names['content']['en'].items()}
    strings = T.catalog_table('ClientStrings')
    at = {x: i for i, x in enumerate(strings['Id'])}
    for key, sid in CONTENT_STRINGS.items():
        if sid in at:
            # «[CorruptedNexus|Средоточие Порчи]» — слово игры со своим id: на экране только текст
            out[key] = {l: re.sub(r'\[[^\[\]|]*\|([^\[\]]*)\]', r'\1', strings['Text'][l][at[sid]]) for l in langs}
    return out


def by_name(ids, names):
    """[[id одного имени]] по порядку: разновидности с одним именем на английском и русском — формы одного босса.
    Заглушки файлов игры («[DNT-UNUSED] …») не берутся."""
    out = {}
    for mid in ids:
        n = names.get(mid) or {}
        if not n.get('ru') or n['ru'].startswith('[') or 'DNT' in (n.get('en') or ''):
            continue
        out.setdefault((n['ru'], n['en']), []).append(mid)
    return list(out.values())


def arena_levels(code, level, rule):
    """Уровни арены вершинного босса. Свой (level) — у зоны в таблице; он же единственный, пока ручной слой (rule, manual.json,
    zones) не говорит другого: repeat — уровень повторного боя (по заданию босса бьют на уровне зоны, потом — на этом), each —
    [от, до], когда уровень арене даёт путевой камень или карта со входом: каждый из них возможен."""
    if rule.get('repeat'):
        if not level or rule['repeat'] <= level:
            raise SystemExit('manual.json, zones: у %s повторный бой (%s) не выше первого (%s) — уровень зоны в игре сменился: '
                             'сверить оба (RULES.md, «Уровень боя»)' % (code, rule['repeat'], level))
        return {'kind': 'repeat', 'list': [level, rule['repeat']]}
    if rule.get('each'):
        low, high = rule['each']
        return {'kind': 'range', 'list': list(range(low, high + 1))}
    return {'kind': 'fixed', 'list': [level]}


def boss_list(T, manual, langs, root):
    """Строки списка: раздел, ключ (id записи справочника или монстра), id монстров, место(а), уровни.

    Кто попадает в список (RULES.md, «Кто в разделе»): записи справочника вида boss; боссы зон, которых игра называет в
    таблице зон (WorldAreas.Bosses), — все зоны, кроме названных в ручном слое с причиной (zones → drop); боссы, которых
    ни одна зона не называет, — поимённо из ручного слоя (placed), с доказательством. Кого список не взял, говорит
    unlisted."""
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

    facts, rules, more = T.zone_facts() or {}, manual.get('zones') or {}, []

    def by_story(code):
        """Уровни боя в зоне кампании: растёт по ходу сюжета — каждый возможный, на своём уровне и бьёт босс; не растёт —
        один."""
        level, flags = (areas.get(code) or {}).get('area_level'), (facts.get(code) or {}).get('flags')
        return {'kind': 'range', 'list': grown(level, flags)} if flags else {'kind': 'fixed', 'list': [level]}

    def arena(code):
        return arena_levels(code, (areas.get(code) or {}).get('area_level'), rules.get(code) or {})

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
            lv = by_story(r['zone'])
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

    tiers = json.loads(T.catalog('data', 'waystones.json').read_text(encoding='utf-8'))['tiers']
    tier_levels = [(int(t), x['area']) for t, x in sorted(tiers.items(), key=lambda kv: int(kv[0]))]

    def levels_of_tiers():
        return {'kind': 'tier', 'list': [lv for _, lv in tier_levels], 'tiers': [t for t, _ in tier_levels]}

    def act_of(code):
        act = (areas.get(code) or {}).get('act')
        return 'act%d' % act if isinstance(act, int) and 'act%d' % act in SECTIONS else None

    def kind_of(code):
        """Раздел и уровни зоны вне кампании, арен с меткой и карт Map…: место на атласе у зоны-карты — карта (тиры, как у
        цитаделей); прочая зона конца игры со своим уровнем выше карт — арена вершинного босса."""
        f, level = facts.get(code) or {}, (areas.get(code) or {}).get('area_level') or 0
        if f.get('atlas') and f['map'] and not f['unique']:
            return 'maps', levels_of_tiers()
        if level > tier_levels[0][1]:
            return 'pinnacle', arena(code)
        return None, None

    def add(ids, codes=(), section=None, levels=None, content=None, forms=False, rarity=None):
        """Строка босса ids: зоны codes (несколько — места одной строки) или контент карты content; раздел и уровни —
        названные ручным слоем или по первой зоне. rarity — игра ставит его на арену не уникальным монстром («rare»)."""
        code = codes[0] if codes else None
        a, rule = areas.get(code) or {}, rules.get(code) or {}
        section, span = section or rule.get('section'), levels or rule.get('levels')
        if content or section == 'maps':
            section, lv = section or 'content', levels_of_tiers()
        elif section == 'pinnacle':
            lv = arena(code)
        elif span:
            lv = {'kind': 'range', 'list': ladder(*span)}
        elif act_of(code):
            section, lv = section or act_of(code), by_story(code)
        else:
            section, lv = kind_of(code)
        if section not in SECTIONS or not lv:
            raise SystemExit('босс %s: зона %s (акт %r) — раздел %r, уровни %r: правила для неё нет (RULES.md, «Кто в '
                             'разделе»)' % (ids[0], code, a.get('act'), section, lv))
        places = [{'zone': 'content:' + content, 'name': contents[content]}] if content else \
            [{'zone': c, 'name': zone(c)} for c in codes]
        if section != 'maps':
            for place in places:
                place['levels'] = list(lv['list'])
        more.append({'key': ids[0], 'section': section, 'ids': list(ids), 'places': places, 'levels': lv,
                     'sort': 0 if section in ('maps', 'content') else a.get('area_level') if section == 'pinnacle' else lv['list'][0],
                     'forms': forms or len(ids) > 1,
                     'rarity': rarity})

    # боссы зон, которых игра называет в таблице зон, а записи справочника у них нет; кого ручной слой ставит в эту зону
    # сам (со своим уровнем — Мастер испытаний), того берёт он
    placed = (manual.get('placed') or ()) if facts else ()
    shown, own = {i for r in rows for i in r['ids']}, {(c, i) for x in placed for c in x.get('zones') or () for i in x['ids']}
    for code, a in sorted(areas.items()):
        if not facts or code.startswith('Map') or 'pinnacle_boss' in T.zone_tags(code) or (rules.get(code) or {}).get('drop'):
            continue
        for ids in by_name([i for i in a.get('bosses') or () if (code, i) not in own], names):
            if act_of(code) and shown & set(ids) or not (act_of(code) or (rules.get(code) or {}).get('section') or kind_of(code)[0]):
                continue                            # стоит в строке справочника; или зона, которой правило не знает (unlisted)
            add(ids, [code])
    # боссы, которых ни одна зона не называет: поимённо, с доказательством (ручной слой)
    contents = content_names(T, root, langs) if any(x.get('content') for x in placed) else {}
    for x in placed:
        ids, codes = [i for i in x['ids'] if names.get(i) and T.variety(i)], [c for c in x.get('zones') or () if c in areas]
        if not ids or not (codes or x.get('content') in contents):
            continue                                # версия игры без этого монстра, зоны или контента
        for one in ([ids] if x.get('forms') else [[i] for i in ids]):
            add(one, codes, x.get('section'), x.get('levels'), x.get('content'), bool(x.get('forms')), x.get('rarity'))

    rows += [r for r in more if r['section'] not in ('pinnacle', 'maps', 'content')]
    for code, a in sorted(areas.items()):
        if 'pinnacle_boss' in T.zone_tags(code):
            for b in a.get('bosses') or []:
                lv = arena(code)
                rows.append({'key': b, 'section': 'pinnacle', 'ids': [b], 'sort': a.get('area_level') or 0,
                             'places': [{'zone': code, 'name': zone(code), 'levels': list(lv['list'])}], 'levels': lv})
    rows += [r for r in more if r['section'] == 'pinnacle']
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
                     'places': [{'zone': z, 'name': zone(z)} for z in m['zones']], 'levels': levels_of_tiers()})
    # карта лиги с боссом того же имени, что у другой карты («Караш»), — своя строка: монстр другой, удары не смешиваются
    rows += [r for r in more if r['section'] in ('maps', 'content')]
    rows = one_fight(rows, manual, T)
    taken = set()
    for r in rows:
        r['ids'] = list(dict.fromkeys(r['ids']))
        r['names'] = [dict(names[i], id=i) for i in r['ids'] if names.get(i)]
        if r['key'] in taken:                       # тот же монстр ещё в одном разделе (Олрот: гробница и карта) — своя строка
            r['key'] += '@' + r['places'][0]['zone']
        taken.add(r['key'])
    return rows


def one_fight(rows, manual, T):
    """Босс, который в бою меняет тело, а с ним и имя (граф Жеонор кончает бой порочным волком), — одна строка: у файлов игры это
    разные монстры, и каждый стал бы своим боссом. Кто с кем — ручной слой, phases: bodies — тела босса по порядку боя, в каждом
    списке — монстр кампании, карты…; монстры одного боя стоят в списках на одном месте. Строка первого тела берёт остальные, их
    собственные строки уходят. list — фазы для страницы (stages_of): чьё это тело, каким монстром нарисована картинка фазы (look; без
    него — само тело), какие умения относятся к ней, когда в одном теле бьются две фазы (pieces), и удары, которые есть и у неё (also)."""
    for x in manual.get('phases') or ():
        for n, first in enumerate(x['bodies'][0]):
            rest = [body[n] for body in x['bodies'][1:]]
            host = next((r for r in rows if first in r['ids']), None)
            if not host or not all(T.variety(i) for i in rest):
                continue                            # версия игры без этого боя
            alone = [r for r in rows if r is not host and r['ids'] and set(r['ids']) <= set(rest)]
            zones = {p['zone'] for p in host['places']}
            if any(not zones & {p['zone'] for p in r['places']} for r in alone):
                raise SystemExit('manual.json, phases: у %s и %s нет общей зоны боя' % (first, ', '.join(rest)))
            host['ids'], host['forms'] = host['ids'] + [i for i in rest if i not in host['ids']], True
            host['phases'] = [dict({k: p[k] for k in ('name', 'pieces') if k in p}, id=(p.get('look') or x['bodies'][p['body']])[n], monster=x['bodies'][p['body']][n],
                                   **({'also': [{k: a[k] for k in ('key', 'name', 'of')} for a in p['also']]} if 'also' in p else {})) for p in x['list']]
            rows = [r for r in rows if not any(r is a for a in alone)]
    return rows


def stages_of(row, attacks, others, doubtful, monsters, count):
    """Чья фаза у каждого удара (phase — номер в phases строки): удар — фазы того тела, чьи это умения; у тела, в котором бьются две
    фазы, — той, что назвала умение удара (pieces), прочие — первой. also — удар, который есть и у другой фазы того же тела (обычный
    удар графа и волка — одно умение, а движения разные): своя карточка с теми же числами."""
    stages = row['phases']
    own = {m.id: {x['id'] for x in m.effects} for m in monsters}

    def stage(a):
        body = a.pop('who', None) or next((m for m, ids in own.items() if ids & set(a['pieces'])), monsters[0].id)
        mine = [n for n, p in enumerate(stages) if p['monster'] == body]
        return next((n for n in mine if set(stages[n].get('pieces') or ()) & set(a['pieces'])), mine[0])
    for a in attacks + others + doubtful:
        a['phase'] = stage(a)
    for n, p in enumerate(stages):
        for x in p.get('also') or ():
            a = next((a for a in attacks if set(x['of']) & set(a['pieces']) and stages[a['phase']]['monster'] == p['monster']), None)
            if a is None:
                count['lost'].append((p['id'], x['of']))        # игра изменилась: удара, который повторяет эта фаза, нет
                continue
            attacks.append(dict(a, key=x['key'], name=x['name'], phase=n))


def unlisted(T, rows, manual):
    """Кого список не взял и почему не сказано: ([id монстров с полосой здоровья босса (MonsterVarieties.BossHealthBar)],
    [(зона, её боссы из WorldAreas.Bosses, которых в этой зоне раздел не показывает)]). Намеренно не взятые — в ручном
    слое с причиной: монстры — left (ids — поимённо; like — правило id, с same — только если босс с тем же английским
    именем на странице есть), зоны — zones → drop. Оба списка пусты — раздел полон: каждый босс файлов игры либо на
    странице, либо назван с причиной. Севиры в разделе не было весь 1.0, и никто об этом не говорил — для этого список."""
    mv = T.catalog_table('MonsterVarieties')
    english = dict(zip(mv['Id'], mv['Name']['en']))
    shown = {i for r in rows for i in r['ids']}
    called = {english.get(i) for i in shown}
    left = manual.get('left') or ()
    known = {i for x in left for i in x.get('ids') or ()}
    rules = [(re.compile(x['like']), bool(x.get('same'))) for x in left if x.get('like')]

    def told(mid):
        return mid in known or any(rx.search(mid) and (not same or english.get(mid) in called) for rx, same in rules)

    bars = [r['Id'] for r in T.table('MonsterVarieties') if r.get('BossHealthBar') and r['Id'] not in shown and not told(r['Id'])]
    at = {(p['zone'], i) for r in rows for p in r['places'] for i in r['ids']}
    drop = {c for c, x in (manual.get('zones') or {}).items() if x.get('drop')}
    zones = [(code, [i for i in a.get('bosses') or () if (code, i) not in at and not told(i)])
             for code, a in sorted(T.world_areas().items()) if code not in drop]
    return bars, [(code, ids) for code, ids in zones if ids]


def slug_of(en):
    """Адрес страницы от английского имени: до первой запятой, без «The» в начале, строчными, дефисами."""
    head = en.split(',')[0].strip()
    head = re.sub(r'^the\s+', '', head, flags=re.I)
    head = head.replace("'", '').replace('’', '')
    return re.sub(r'[^a-z0-9]+', '-', head.lower()).strip('-')


# --- удары босса ---------------------------------------------------------------------------------------------------
def helped(T, mon, level, dead=()):
    """Удары невидимых помощников босса: {id умения: (умение, [умения босса, которые помощника выпускают], помощник)}. Умение
    вида move_daemon само не бьёт: оно выпускает помощника — отдельного монстра, и урон наносит его умение; помощник бывает и у
    помощника (золотая лава повелителей кузни). Бьёт помощник своей силой (RULES.md, правило 9): третьим — его Monster; одно
    умение у двух помощников — у того, кому оно сильнее. dead — приёмы, которых в игре нет (gone_of): их запуски никого не
    выпускают."""
    out = {}

    def send(effect, start, path):
        mid = T.helper(effect)
        if mid is None or mid in path or T.variety(mid) is None:
            return
        aid = Monster(T, mid)
        for x in aid.effects:
            if x['skill'] == 'move_daemon':
                send(x['id'], start, path + (mid,))
                continue
            hit = aid.piece(x, level)
            if hit or damage_sign(x):
                _x, starts, was = out.setdefault(x['id'], (x, [], aid))
                if start not in starts:
                    starts.append(start)
                if was is not aid and hit and total(hit['types']) > total((was.piece(x, level) or {'types': {}})['types']):
                    out[x['id']] = (x, starts, aid)

    for x in mon.effects:
        if x['skill'] == 'move_daemon' and x['id'] not in dead:
            send(x['id'], x['id'], ())
    return out


def is_move(x):
    """Пустое действие — движение босса: само оно не ранит, хотя множитель атаки 100% в таблице стоит у каждого, а тип
    «попадание» — ни у одного (RULES.md, «Движение и его удар»)."""
    return (x['skill'] or '').startswith('empty_action')


def is_launch(x):
    """Запуск приёма: играет анимацию босса, а урон ставит другое умение."""
    return is_move(x) or x['skill'] in ('geometry_trigger', 'move_daemon')


def gone_of(T, mon, manual):
    """Приёмы, которых в игре больше нет (ручной слой, gone; RULES.md, «Удары, которых в игре нет»): (их куски у этого
    монстра, [записи, которым файлы игры больше не верны]). Запись держится, пока действия запуска нет в файле действий
    монстра: вернула его игра — удар снова на странице, и расчёт об этом говорит."""
    dead, back, own = set(), [], {x['id'] for x in mon.effects}
    for x in (manual.get('gone') or ()) if T.marks else ():
        if mon.id in x['ids']:
            if all(e not in own or T.unplayed(mon.id, e) for e in x['launch']):
                dead.update(own & set(x['pieces']))
            else:
                back.append(x)
    return dead, back


def hands_of(T, mon, manual):
    """Умения из списка самого босса, которыми на деле бьёт его помощник — дух, шар, рука (ручной слой, hands; RULES.md, правило 9):
    ({умение: Monster помощника}, [(помощник, [чего у него или у босса больше нет])]). Без записи боя такое умение — босса: число
    ниже не ставится."""
    out, lost, own = {}, [], {x['id'] for x in mon.effects}
    for h in manual.get('hands') or ():
        if mon.id not in h['ids']:
            continue
        aid = Monster(T, h['who']) if T.variety(h['who']) else None
        both = own & {x['id'] for x in aid.effects} if aid else set()
        lack = [p for p in h['pieces'] if p not in both]
        if lack:
            lost.append((h['who'], lack))
        out.update({p: aid for p in h['pieces'] if p in both})
    return out, lost


def harmless_of(mon, manual):
    """Умения, у которых в таблицах есть множитель атаки, а урона они не наносят (ручной слой, harmless; RULES.md, «Приёмы без
    урона»): (умения этого монстра, [каких из названных у него больше нет])."""
    named = [p for x in manual.get('harmless') or () if mon.id in x['ids'] for p in x['pieces']]
    own = {x['id'] for x in mon.effects}
    return own & set(named), [p for p in named if p not in own]


def moves_of(mon, manual):
    """Движения этого монстра, о которых файлы молчат, а говорит ручной слой (moves; RULES.md, «Движение и его удар»): ({движение:
    [умения, которыми оно бьёт, — из других карточек]}, {движения, чей удар не найден: число карточки остаётся у них}, [каких из
    названных у него больше нет])."""
    own = {x['id'] for x in mon.effects}
    mine = [x for x in manual.get('moves') or () if mon.id in x['ids']]
    named = [p for x in mine for p in (*x['move'], *(x.get('hits') or ()))]
    fires = {m: [h for h in x['hits'] if h in own] for x in mine if x.get('hits') for m in x['move'] if m in own}
    return fires, {m for x in mine if not x.get('hits') for m in x['move'] if m in own}, [p for p in named if p not in own]


def scene_of(mon, manual):
    """Помощники, которых ставит сама сцена боя этого босса (ручной слой, scene; RULES.md, «Помощники, которых ставит сцена
    боя»): ни одна таблица игры не связывает их с умением босса, поэтому связь, удары и записи боёв названы поимённо."""
    return [x for x in manual.get('scene') or () if mon.id in x['ids']]


def partners_of(row, manual):
    """Напарники босса (ручной слой, partners; RULES.md, «Напарники босса»): второй боец того же боя. Игрок его видит, а своей полосы
    здоровья у него нет, и своей строки в разделе тоже: он — часть этого боя."""
    return [x for x in manual.get('partners') or () if set(x['ids']) & set(row['ids'])]


def join_partners(T, row, manual, attacks, others, doubtful, count):
    """Удары напарников босса — за ударами самого босса; у каждого сказано, чей он (mate). Прежних ударов это не касается: напарник —
    свой монстр, и его удары считает тот же attacks_of — его телом, его силой, его красными метками. Куски в удары собирает запись:
    умение с признаком урона, о котором она молчит, — среди 'unplaced', удар, куска которого в таблицах версии нет, — среди 'lost',
    как у помощников сцены."""
    worst = row['levels']['list'][-1]
    for p in partners_of(row, manual):
        mon = Monster(T, p['who']) if T.variety(p['who']) else None
        skills = {x['id']: x for x in mon.effects} if mon else {}
        lacks = {h['key']: [e for e in h['pieces'] if e not in skills] for h in p['hits']}
        count['lost'] += [(p['who'], lack) for lack in lacks.values() if lack]
        if not mon:
            continue
        hits = [dict(h, key='%s-%s' % (p['key'], h['key'])) for h in p['hits'] if not lacks[h['key']]]
        keys = {h['key'] for h in hits}
        twice = sorted(keys & {a['key'] for a in attacks + others + doubtful})
        if twice:
            raise SystemExit('manual.json, partners: удар с ключом «%s» у %s уже есть' % (twice[0], ', '.join(row['ids'])))
        got, _hand, held, own = attacks_of(T, {'ids': [p['who']], 'levels': row['levels']}, {'monsters': {p['who']: {'attacks': hits}}})
        for a in got + held:
            if a['key'] in keys:
                doubt = a.get('unknown') or any(e['doubt'] for e in a['levels'].values())
                (doubtful if doubt else attacks).append(dict(a, mate=p['who']))
        count['placed'] += sum(len(h['pieces']) for h in hits)
        for k in ('marked', 'mute', 'flagged', 'unproven', 'idle'):
            count[k] += [x for x in own[k] if x[0] in keys]
        said = {e for h in p['hits'] for e in h['pieces']} | set(p.get('not') or ())
        sent = {sid: x for sid, (x, _starts, _aid) in helped(T, mon, worst).items()}
        count['unplaced'] += [e for e, x in {**skills, **sent}.items() if e not in said and (
            e in sent or mon.piece(x, worst) or damage_sign(x))]


def join_measured(row, manual, attacks, others, doubtful, count):
    """Урон в секунду, которого в файлах игры нет ни у одного умения босса, а записи боёв его показали (ручной слой, measured;
    RULES.md, «Урон, измеренный по записям боёв») — последними, с пометкой measured: по ней страница пишет «≈» и откуда число.
    Запись говорит, сколько здоровья в секунду теряли герои с сопротивлениями res; в расчёте, как у всех ударов, — урон до них.
    Сопротивлений на записи не видно — res пуст, и в taken сам урон до них: физический — числом (сопротивления его не режут), прочий —
    границами [от, до], точнее такие записи не говорят.
    Замер верен только на своём уровне: есть у боя уровень без замера — удара на странице нет, он среди 'unmeasured'."""
    for x in manual.get('measured') or ():
        mid = next((m for m in row['ids'] if m in x['ids']), None)
        for h in x['hits'] if mid else ():
            levels = row['levels']['list']
            if any(str(lv) not in h['taken'] for lv in levels):
                count['unmeasured'].append((h['key'], levels))
                continue
            if any(a['key'] == h['key'] for a in attacks + others + doubtful):
                raise SystemExit('manual.json, measured: удар с ключом «%s» у %s уже есть — его число теперь в файлах игры?' % (
                    h['key'], mid))
            # сопротивлений не видно — стихию одним числом не записать: сколько её герой отразил, неизвестно
            if x['res'] is None and any(t != 'physical' and not isinstance(n, list)
                                        for lv in levels for t, n in h['taken'][str(lv)].items()):
                raise SystemExit('manual.json, measured: у удара «%s» (%s) сопротивлений героев нет (res), а урон стихией — одним числом: '
                                 'нужны границы [от, до]' % (h['key'], mid))
            both = lambda n: n if isinstance(n, list) else [n, n]
            whole = lambda t, n: n if t == 'physical' or x['res'] is None else n / (1 - x['res'] / 100.0)
            out = {'key': h['key'], 'name': h['name'], 'monster': mid, 'pieces': [], 'avoid': h['avoid'], 'def': None, 'cd': 0,
                   'levels': {str(lv): {'types': {t: [whole(t, v) for v in both(n)] for t, n in h['taken'][str(lv)].items()}, 'how': 'dot',
                                        'doubt': [], 'rules': []} for lv in levels}, 'measured': True}
            who = next((a['who'] for a in attacks if a['monster'] == mid and a.get('who') is not None), None)
            if who is not None:
                out['who'] = who                    # бой двух боссов: чей это урон
            attacks.append(out)
            count['measured'].append((h['key'], {str(lv): h['taken'][str(lv)] for lv in levels}))


def attacks_of(T, row, manual):
    """Удары строки списка на каждом её уровне: ([удары с числом], [приёмы без урона из ручного слоя],
    [удары без числа — число под сомнением или в данных его нет], счёт кусков). Ручной слой (manual['monsters'][id])
    собирает куски в удары сам; куски, которых он не называет, и все куски остальных боссов — по общему правилу:
    куски с одним стеблем id (stem) — один удар, его число — наибольший кусок, сумм нет — кроме удара, где сумма измерена (sum
    ручного слоя).
    Формы одного босса (одно английское имя у нескольких разновидностей) — один набор ударов; пара разных боссов —
    удары каждого отдельно (ключ с номером монстра).
    Умения невидимых помощников (helped) — такие же куски, только бьёт ими помощник, своей силой (hands монстра); запуск, у
    приёма которого своего урона нет, стоит в ударе, который он наносит: у него анимация, красная метка и перезарядка. Помощник,
    которого ставит сцена боя (scene_of), — отдельный монстр: бьёт своей силой, а его удары и их имена собраны в ручном слое. Так
    же и напарник босса, которого игрок видит (join_partners): его удары стоят последними, и у каждого названо, чей он (mate).
    Умение из списка босса, которым бьёт помощник, называет ручной слой (hands_of), умение, которое не ранит, — тоже (harmless_of).
    Каждый кусок босса — в ударе, в «Других приёмах» или без признака урона (запуск, призыв, перемещение, стойка):
    счёт — {'placed', 'silent', 'unplaced'}; кусок с признаком урона, не попавший никуда, — ошибка (check.py). 'flagged' и 'unproven'
    счёта — удары, чьё число ни одна запись не проверила: стоит со снаряда с флагом «урона не наносит» (правило 11) и с главного
    набора статов, хотя взмахи слабее (правило 12); 'tied' — связанные запуски ручного слоя (launched). 'gone' счёта —
    куски приёмов, которых в игре нет (gone_of), 'back' — такие приёмы, которые игра вернула, 'mute' — удары на странице, у
    запуска которых действия в файлах тоже нет: [(ключ, [запуски])], смотреть на записях боёв. 'lost' — удары помощников сцены,
    которых по таблицам этой версии не собрать: [(помощник, [чего нет])] — на страницу они не идут (check.py — ошибка).
    'measured' — урон, измеренный по записям боёв: [(ключ, {уровень: сколько снимало})], 'unmeasured' — он же, но не на этих
    уровнях боя (join_measured): [(ключ, [уровни])]. 'harmless' — куски, которые не ранят (harmless_of), 'hands' — какие куски чей
    помощник бьёт по ручному слою: [(кусок, помощник)]. 'moved' — удары, которые ручной слой отдал карточке их движения (moves_of):
    [(движение, удар)], 'idle' — удары, чьё число даёт настоящий кусок, а не движение: [(ключ, [движения])], 'unfound' — удары, у
    которых числом осталось движение, потому что его удар не найден: [(ключ, [движения])].
    'marked' счёта — удары, обещание которых сменила красная метка: [(ключ, без метки, с меткой)]."""
    monsters = []
    for mid in row['ids']:
        try:
            monsters.append(Monster(T, mid))
        except KeyError:
            continue
    if not monsters:
        return [], [], [], {'placed': 0, 'silent': 0, 'unplaced': [], 'marked': [], 'gone': [], 'back': [], 'mute': [],
                            'lost': [], 'tied': [], 'flagged': [], 'unproven': [], 'measured': [], 'unmeasured': [],
                            'harmless': [], 'hands': [], 'moved': [], 'idle': [], 'unfound': []}
    levels = row['levels']['list']
    worst = levels[-1]
    en = {}
    for mon in monsters:
        en.setdefault(T.catalog_name(mon.id, 'en'), len(en))
    groups, order = {}, []
    hand_attacks, hand_others = [], []
    forms, stages = row.get('forms'), row.get('phases')
    marks = {}                  # (чей, кусок) -> красные метки: у форм одного босса файлы действий свои
    owners = []                 # [(монстр, чей)]
    links = {}                  # чей это кусок (tag) -> запуски: какими умениями босс выпускает помощника, который им бьёт
    aids = []                   # [(чей, монстр, умение помощника)] — после своих ударов: свои от них не зависят
    placed = {}                 # чей это кусок (tag) -> помощник сцены: бьёт он сам, своим телом и своей силой
    gone, back, lost, unsaid, harmless, handed = [], [], [], [], [], []
    fires, unfound = [], set()  # движения ручного слоя: [(чей, движение, его удары из других карточек)], {(чей, движение без удара)}
    ours = {mon.id for mon in monsters}

    def tag(who, m, x):
        """Чей это кусок: умение босса и его невидимых помощников — по id, помощника сцены — ещё и по самому помощнику: тем же
        умением может бить и босс (both ручного слоя: выстрел капитана Хартлина и залп его призрачных пушек)."""
        return (who, x['id']) if m.id in ours else (who, m.id, x['id'])

    def hurts(pieces):
        return any(m.piece(x, worst) or damage_sign(x) for m, x in pieces)

    def dealt(pieces, lv):
        """Чем бьёт удар на этом уровне — по куску, который даёт число: попаданием или уроном в секунду, какими типами."""
        best = biggest([p for p in (m.piece(x, lv) for m, x in pieces) if p])
        return best and (best['how'], set(best['types']))

    def one_move(who, a, b):
        """Могут ли куски помощника (a) быть одним ударом с кусками b, раз слова их id сошлись. Нужно и то, и другое:
        - помощника выпускает этот самый приём: у повелителей кузни «Раскол» и волны лавы (умение помощника тоже зовётся
          Sunder, а выпускает его боевой клич) — разные удары;
        - бьёт он тем же, чем приём, на каждом уровне. Число удара — наибольший кусок, и молния помощника вытеснила бы
          физическую «Обсидиановую бурю» Яманры-Чудовища: герою с сопротивлением молнии она казалась бы безопасной."""
        ids = {x['id'] for _m, x in (*a, *b)}
        sent = {s for i in ids for s in links.get((who, i), ())}
        if not (sent & ids or all((who, x['id']) in links for _m, x in b)):
            return False
        return not hurts(b) or all(dealt(a, lv) == dealt(b, lv) for lv in levels)

    def put(who, mon, x, aid=False):
        """Кусок — в группу своего стебля; aid — кусок помощника."""
        key = stem(x['id'], mon.own, (manual.get('words') or {}).get(mon.id) or ())
        while aid and (who, key) in groups and not one_move(who, [(mon, x)], groups[who, key]['pieces']):
            key += 'Daemon'                 # слова те же, что у другого удара, а удар — свой
        gk = (who, key)
        if gk not in groups:
            groups[gk] = {'stem': key, 'pieces': [], 'who': who}
            order.append(gk)
        if not any(x['id'] == y['id'] and m.mult == mon.mult for m, y in groups[gk]['pieces']):
            groups[gk]['pieces'].append((mon, x))

    for mon in monsters:
        # тела одного босса (phases): удары каждого собираются отдельно — «Меч» волка не вбирает «Взрыв меча» графа
        who = mon.id if stages else en[T.catalog_name(mon.id, 'en')] if len(en) > 1 and not forms else None
        owners.append((mon, who))
        dead, returned = gone_of(T, mon, manual)
        back += [x for x in returned if x not in back]
        gone += [x['id'] for x in mon.effects if x['id'] in dead and x['id'] not in gone]
        safe, off = harmless_of(mon, manual)
        harmless += [x['id'] for x in mon.effects if x['id'] in safe and x['id'] not in harmless]
        mon.hands, lack = hands_of(T, mon, manual)
        handed += [h for h in ((p, aid.id) for p, aid in mon.hands.items()) if h not in handed]
        blows, blind, none = moves_of(mon, manual)
        fires += [f for f in ((who, m, hs) for m, hs in blows.items()) if f not in fires]
        unfound |= {(who, m) for m in blind}
        lost += lack + [(mon.id, x) for x in (off, none) if x]
        for x in mon.effects:
            marks.setdefault((who, x['id']), set()).add(T.mark(mon.id, x['id']))
        ids = {x['id']: x for x in mon.effects}
        sent = {sid: xs for sid, xs in helped(T, mon, worst, dead).items() if sid not in ids}     # есть и у босса — уже собран
        for sid, (x, starts, aid) in sent.items():
            mon.hands[sid] = aid
            links.setdefault((who, sid), []).extend(s for s in starts if s not in links.get((who, sid), ()))
            marks.setdefault((who, sid), set()).update(T.mark(mon.id, s) for s in starts)     # метка — на анимации запуска
            ids[sid] = x
        hand = (manual.get('monsters') or {}).get(mon.id)
        if hand and hand.get('same_as'):
            # та же разновидность под другим именем (карта): тот же набор умений — тот же ручной слой
            hand = (manual.get('monsters') or {}).get(hand['same_as'])
        named = set()
        if hand:
            for h in hand.get('attacks') or []:
                hand_attacks.append((h, [(mon, ids[p]) for p in h['pieces'] if p in ids], who))
                named.update(h['pieces'])
            for h in hand.get('others') or []:
                hand_others.append((h, [(mon, ids[p]) for p in h['pieces'] if p in ids], who))
                named.update(h['pieces'])
        for x in mon.effects:
            if x['id'] not in named | dead | safe:      # named — кусок, который ручной слой уже собрал сам
                put(who, mon, x)
        aids += [(who, mon, x) for sid, (x, _starts, _aid) in sent.items() if sid not in named]

    def words_of(st):
        return TOKEN.findall(st)

    def fold(keys, fits):
        """Приём с более длинным стеблем, начало которого — стебель другого приёма того же монстра («EpicThrustProj» у
        «EpicThrust», «SwordSlamCascade» у «SwordSlam»), — часть того же удара."""
        for gk in sorted(keys, key=lambda k: -len(words_of(k[1]))):
            w = words_of(gk[1])
            for n in range(len(w) - 1, 0, -1):
                head = (gk[0], ''.join(w[:n]))
                if head in groups and head != gk and fits(gk[0], groups[gk]['pieces'], groups[head]['pieces']):
                    for mp in groups[gk]['pieces']:
                        if mp not in groups[head]['pieces']:
                            groups[head]['pieces'].append(mp)
                    del groups[gk]
                    order.remove(gk)
                    break

    fold(order, lambda *_: True)
    # запуски, которых слова id с их ударом не связывают (ручной слой, launched): своего урона нет — запуск встаёт куском этого
    # удара; есть — остаётся своей карточкой, а удару без своей перезарядки отдаёт свою (fired)
    fired, tied = {}, []
    for x in manual.get('launched') or ():
        for who in dict.fromkeys(w for _m, w in owners):
            home = {y['id']: gk for gk in order if gk[0] == who for _m, y in groups[gk]['pieces']}
            to = home.get(x['hit'])
            for start in x['by'] if to else ():
                at = home.get(start)
                if at in (None, to):
                    continue
                tied.append((x['hit'], start))
                if hurts(groups[at]['pieces']):
                    fired.setdefault((who, x['hit']), []).append(start)
                    continue
                groups[to]['pieces'] += [mp for mp in groups[at]['pieces'] if mp[1]['id'] == start]
                groups[at]['pieces'] = [mp for mp in groups[at]['pieces'] if mp[1]['id'] != start]
                if not groups[at]['pieces']:
                    order.remove(at)
                    del groups[at]
    # удар, которым бьёт движение, а слова id с ним не связывают (ручной слой, moves), — кусок карточки этого движения
    given = []
    for who, move, hits in fires:
        home = {y['id']: gk for gk in order if gk[0] == who for _m, y in groups[gk]['pieces']}
        to = home.get(move)
        for hit in hits if to else ():
            at = home.get(hit)
            if at in (None, to):
                continue
            given.append((move, hit))
            groups[to]['pieces'] += [mp for mp in groups[at]['pieces'] if mp[1]['id'] == hit]
            groups[at]['pieces'] = [mp for mp in groups[at]['pieces'] if mp[1]['id'] != hit]
            if not groups[at]['pieces']:
                order.remove(at)
                del groups[at]
    mine = set(order)               # свои удары собраны так, как если бы помощников не было; дальше — куски помощников
    for who, mon, x in aids:
        put(who, mon, x, aid=True)
    fold([gk for gk in order if gk not in mine], one_move)
    # помощники, которых ставит сцена боя: каждый удар — отдельная карточка, прежних ударов она не касается
    for mon, who in owners:
        own = {x['id'] for x in mon.effects}
        for s in scene_of(mon, manual):
            aid = Monster(T, s['who']) if T.variety(s['who']) else None
            skills = {x['id']: x for x in aid.effects} if aid else {}
            for h in s['hits']:
                starts, gk = h.get('launch') or [], (who, h['name'])
                lack = [p for p in h['pieces'] if p not in skills] + [p for p in starts if p not in own]
                if lack:
                    lost.append((s['who'], lack))       # игра изменилась: удар проверить заново, а не показать прежним
                    continue
                if gk in groups and 'body' not in groups[gk] or bool(h.get('both')) != any(
                        p in own or (who, p) in links for p in h['pieces']):
                    raise SystemExit('manual.json, scene: «%s» у %s — удар с этим именем или этим умением у босса уже есть (бьют им '
                                     'и босс, и помощник — both; у босса его нет — без both)' % (h['name'], mon.id))
                if gk not in groups:
                    groups[gk] = {'stem': h['name'], 'pieces': [], 'who': who, 'body': mon.id,
                                  'called': s['who'] if h.get('called') else None}
                    order.append(gk)
                groups[gk].update((k, h[k]) for k in ('cd', 'hits', 'note') if k in h)
                for p in h['pieces']:
                    if not any(p == x['id'] and m.id == aid.id for m, x in groups[gk]['pieces']):
                        groups[gk]['pieces'].append((aid, skills[p]))
                    own_tag = tag(who, aid, skills[p])
                    placed[own_tag] = aid
                    links.setdefault(own_tag, []).extend(e for e in starts if e not in links.get(own_tag, ()))
                    # метка — на анимации запуска и на теле самого помощника
                    marks.setdefault(own_tag, set()).update([T.mark(aid.id, p)] + [T.mark(mon.id, e) for e in starts])
            named = {p for h in s['hits'] for p in h['pieces']} | set(s.get('not') or ()) | {
                p for p, m in mon.hands.items() if m.id == s['who']}
            unsaid += [p for p, x in skills.items() if p not in named and p not in unsaid
                       and (aid.piece(x, worst) or damage_sign(x))]
        # помощник, чьей рукой бьёт умение босса (hands): о прочих его ранящих умениях тоже сказано — они и у босса, или у
        # помощника, которого босс выпускает, или в записи сцены о нём же
        for aid in {m.id: m for p, m in mon.hands.items() if (p, m.id) in handed}.values():
            told_of = {p for s in scene_of(mon, manual) if s['who'] == aid.id for p in s.get('not') or ()} | own | set(mon.hands)
            told_of |= {p for s in scene_of(mon, manual) if s['who'] == aid.id for h in s['hits'] for p in h['pieces']}
            unsaid += [x['id'] for x in aid.effects if x['id'] not in told_of and x['id'] not in unsaid
                       and (aid.piece(x, worst) or damage_sign(x))]
    # запуск помощника, у приёма которого своего урона нет, — кусок удара, который помощник наносит
    if links:
        home = {tag(gk[0], m, x): gk for gk in order for m, x in groups[gk]['pieces']}
        idle = {gk for gk in order if not hurts(groups[gk]['pieces'])}
        moved = set()
        for hit, starts in links.items():
            for s in starts:
                at = home.get((hit[0], s))
                if at in idle and at != home[hit]:
                    to = groups[home[hit]]['pieces']
                    to += [mp for mp in groups[at]['pieces'] if mp[1]['id'] == s and mp not in to]
                    moved.add((at, s))
        for at, s in moved:
            groups[at]['pieces'] = [mp for mp in groups[at]['pieces'] if mp[1]['id'] != s]
        for gk in [gk for gk in order if not groups[gk]['pieces']]:
            order.remove(gk)
            del groups[gk]
    attacks, others, doubtful = [], [], []
    # unsaid — умение помощника сцены с признаком урона, о котором ручной слой молчит: та же ошибка, что кусок босса без места
    count = {'placed': 0, 'silent': 0, 'unplaced': unsaid, 'marked': [], 'gone': gone, 'back': back, 'mute': [], 'lost': lost,
             'tied': tied, 'flagged': [], 'unproven': [], 'measured': [], 'unmeasured': [], 'harmless': harmless,
             'hands': handed, 'moved': given, 'idle': [], 'unfound': []}

    def mark_of(who, m, x):
        """Метка куска — самая строгая у форм: есть хоть у одной — есть; неясна хоть у одной — неясна."""
        got = marks[tag(who, m, x)]
        return True if True in got else None if None in got else False

    def shown_by(who, pieces):
        """Умения самого босса, по анимациям которых игрок видит удар: его куски, а у кусков помощника — их запуски."""
        return {x['id'] for m, x in pieces if m.id in ours} | {s for m, x in pieces for s in links.get(tag(who, m, x), ())}

    # счёт красных меток каждого тела — по всем его ударам с уроном
    cards = [(who, pieces) for _h, pieces, who in hand_attacks + hand_others] + \
        [(g['who'], g['pieces']) for g in groups.values()]
    cards = [(who, shown_by(who, pieces), any(tag(who, m, x) in links for m, x in pieces)) for who, pieces in cards]
    even = {}
    for mon, who in owners:
        mine = [([x for x in mon.effects if x['id'] in ids], aided) for whose, ids, aided in cards if whose == who]
        even[mon.id] = settled(T, mon.id, [xs for xs, aided in mine if xs and (
            aided or any(damage_sign(x) or mon.piece(x, worst) for x in xs))])
    for aid in {m.id: m for g in groups.values() for m, x in g['pieces'] if tag(g['who'], m, x) in placed}.values():
        even[aid.id] = settled(T, aid.id, [[x] for x in aid.effects if damage_sign(x) or aid.piece(x, worst)])

    def clear_of(who, pieces):
        """Доказано ли, что красной вспышки у удара нет, — у каждой формы босса, у которой он есть. У помощника сцены — и на его
        собственном теле, а не найдено, какой приём босса его ставит, — доказано, только когда помощник бьёт из своей
        анимации или у босса нет ни следа красных приёмов."""
        ids = shown_by(who, pieces)
        mine = [(mon.id, [x for x in mon.effects if x['id'] in ids]) for mon, whose in owners if whose == who]
        for m, x in pieces:
            if tag(who, m, x) in placed:
                if not no_flash(T, m.id, [x], even[m.id]):
                    return False
                if not links[tag(who, m, x)] and not T.shown(m.id, x['id']) and not all(T.no_red(mid) for mid, _xs in mine):
                    return False
        return all(no_flash(T, mid, xs, even[mid]) for mid, xs in mine if xs)

    def build(pieces, key, name, who, hand=None, group=None):
        """Удар из кусков: числа на каждом уровне. Нет ни одного куска с числом: есть признак урона — удар без числа
        (unknown), нет — None (приём без урона). group — удар помощника сцены: чьё это тело на странице (body — босса), чьим
        именем он зовётся (called) и что называет сама запись: перезарядку (cd), сколько раз удар попадает в героя (hits),
        записку карточки (note)."""
        hand, group = hand or {}, group or {}
        cd = max([cooldown(x) for _, x in pieces] or [0])
        first = {s for m, x in pieces for s in fired.get(tag(who, m, x), ())}
        if first and not cd:                # своей перезарядки у удара нет — та, что у приёма, который его выпускает (launched)
            cd = min(cooldown(x) for mon, whose in owners if whose == who for x in mon.effects if x['id'] in first)
        sent = {x['id']: links[tag(who, m, x)] for m, x in pieces if tag(who, m, x) in links}
        if sent and not any(mon.piece(x, worst) or damage_sign(x) for mon, x in pieces if x['id'] not in sent):
            # бьют одни помощники, а выпускают их разные приёмы: перезарядка — наименьшая из их запусков (без неё — нет)
            starts = {s for ids in sent.values() for s in ids}
            if starts:                      # запуска не найдено — перезарядка самого помощника
                cd = min(cooldown(x) for mon, whose in owners if whose == who for x in mon.effects if x['id'] in starts)
        cd = hand.get('cd', group.get('cd', cd))
        # движение само не ранит: число — у настоящих кусков, если оно у них есть на каждом уровне (RULES.md, «Движение и его
        # удар»). Чей удар в движении, не найдено (moves без hits) — число прежнее, оно у движения; сумма (sum) — ровно по списку
        # ручного слоя. «Что спасает» — по всем кускам: каким ударом бьёт движение, файлы не говорят, и обещать лишнего нельзя
        moves = {x['id'] for _m, x in pieces if is_move(x)}
        real = [(mon, x) for mon, x in pieces if x['id'] not in moves]
        blind = sorted(i for i in moves if (who, i) in unfound)
        if blind:
            count['unfound'].append((key, blind))
        if blind or hand.get('sum') or not all(any(mon.piece(x, lv) for mon, x in real) for lv in levels):
            real = pieces
        elif any(mon.piece(x, worst) for mon, x in pieces if x['id'] in moves):
            count['idle'].append((key, sorted(moves)))
        dmg = [(x, (mon.piece(x, worst) or {}).get('how') or damage_sign(x), mark_of(who, mon, x)) for mon, x in pieces]
        avoid = hand.get('avoid') or group_avoid(dmg)
        plain = hand.get('avoid') or group_avoid([(x, d, False) for x, d, _ in dmg])      # то же без красных меток
        clear = clear_of(who, pieces)
        # луч — если кусок, давший число, — луч (в серии ударов с одним лучом остальные удары лучом не становятся)
        beam_ids = {x['id'] for _, x in pieces if is_beam([x])}

        def told(out):
            """Чей это удар и как он зовётся: чем бьёт помощник -> какими умениями босс его выпускает (helpers), факты ручного
            слоя, помощники сцены (scene: умение -> кто бьёт), имя помощника в клиенте (called) или умения игрока (game)."""
            if who is not None:
                out['who'] = who
            if sent:
                out['helpers'] = sent
            for k in ('hits', 'per', 'rate', 'note', 'hear', 'sum') if 'levels' in out else ():
                if k in hand:
                    out[k] = hand[k]
            if group:
                out['scene'] = {x['id']: m.id for m, x in pieces if tag(who, m, x) in placed}
                if group['called']:
                    out['called'] = group['called']
                out.update((k, group[k]) for k in ('hits', 'note') if k in group and 'levels' in out)
            elif not hand:
                game = game_name([x for _, x in pieces])
                if game:
                    out['game'] = game
            return out

        def unknown():
            # число не считается ни на одном куске (или не на каждом уровне), а признак урона есть: удар без числа
            return told({'key': key, 'name': name, 'monster': group.get('body') or pieces[0][0].id,
                         'pieces': [x['id'] for _, x in pieces], 'avoid': avoid, 'def': defences(avoid, dmg, clear), 'cd': cd,
                         'unknown': True})

        if not any(mon.piece(x, worst) for mon, x in pieces):
            if not any(d for _, d, _ in dmg):
                return None
            if avoid != plain:
                count['marked'].append((key, plain, avoid))
            return unknown()
        by_level, seen = {}, []
        silent, held = {x['id'] for _, x in pieces if flagged(x)}, set()

        def number(p):
            """Число куска: урон по типам, чем бьёт и, если больнее в центре, — урон у края."""
            how = hand.get('how', p['how'])
            if not hand and p['from'] in beam_ids and how == 'hit':
                how = 'beam'          # луч: число — за попадание (сколько попаданий, в файлах нет)
            out = {'types': p['types'], 'how': how}
            if p.get('centre'):
                # удар больнее в центре: наибольший — в центре, у края — без прибавки
                out['edge'] = p['types']
                out['types'] = {t: [lo * p['centre'], hi * p['centre']] for t, (lo, hi) in p['types'].items()}
            return out

        def whose(x, p):
            """Чьё это число (from): умения, а у отдельного взмаха удара вблизи — его набора статов (правило 12)."""
            i = p['part'][2]
            return x['sets'][i].get('id') or x['id'] if i and x['skill'] in MELEE_KINDS else x['id']

        def neat(e):
            for k in ('types', 'edge'):
                if k in e:
                    e[k] = {t: [round(lo, 2), round(hi, 2)] for t, (lo, hi) in e[k].items()}
            return e

        for lv in levels:
            parts = []
            for mon, x in real:
                p = mon.piece(x, lv)
                if p:
                    p['from'] = x['id']
                    parts.append(p)
            if not parts or hand.get('sum') and len(parts) < len(pieces):
                return unknown()
            best = biggest(parts)
            shown = number(best)
            if hand.get('sum'):             # снаряд и его взрыв достают героя разом (RULES.md, правило 11)
                shown['types'] = added(p['types'] for p in parts)
                best = dict(best, extra=sum(p.get('extra') or 0 for p in parts))
            if best['from'] in silent and biggest([p for p in parts if p['from'] not in silent] + [best]) is best:
                held.add(best['from'])
            entry = {'types': shown['types'], 'how': shown['how'],
                     'doubt': sorted({d for p in parts for d in p['doubt']}), 'rules': []}
            if best.get('extra'):
                # сколько в числе удара прибавки уровня к стихиям и хаосу (правило 2, для отчёта)
                entry['bonus'] = round(best['extra'] * best.get('centre', 1), 1)
            if 'edge' in shown:
                entry['edge'] = shown['edge']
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
            by_level[str(lv)] = neat(entry)
            seen.append((entry, best['part'], [(q['part'], neat(dict(number(dict(q, **{'from': x['id']})), **{'from': whose(x, q)})))
                                               for mon, x in real for q in mon.parts(x, lv)]))
        # куски, которых за числом не видно (hidden): понадобился хоть на одном уровне — записан на каждом, и названо, чьё
        # число показано: на одном уровне больше один кусок, на другом — другой, а строка карточки — всегда один и тот же
        kept = {i for entry, _best, whole in seen for i in hidden(entry, whole)}
        if kept:
            kept |= {best for _entry, best, _whole in seen}
            for entry, best, whole in seen:
                entry['from'] = next(p['from'] for i, p in whole if i == best)
                entry['more'] = [p for i, p in whole if i in kept and i != best]
        if held and not hand.get('sum'):        # число карточки держится на снаряде с флагом «урона не наносит» (правило 11)
            count['flagged'].append((key, sorted(held)))
        how, blow = by_level[str(worst)]['how'], None
        if how == 'dot' and not hand.get('avoid'):
            struck = {i[1] for i, p in seen[-1][2] if i in kept and p['how'] != 'dot'}
            if struck:                      # число — урон в секунду, а рядом с ним и само попадание
                blow = defences(avoid, [(x, 'hit' if x['id'] in struck else d, mark) for x, d, mark in dmg], clear)
            avoid = 'ground'
        elif how == 'beam' and not hand.get('avoid') and plain != 'roll':
            avoid = 'beam'
        elif avoid != plain:
            count['marked'].append((key, plain, avoid))
        out = {'key': key, 'name': name, 'monster': group.get('body') or pieces[0][0].id,
               'pieces': [x['id'] for _, x in pieces], 'avoid': avoid, 'def': defences(avoid, dmg, clear), 'cd': cd,
               'levels': by_level}
        if blow:
            out['blow'] = blow                  # три защиты попадания, которое записано рядом с уроном в секунду
        return told(out)

    def tally(pieces, shown):
        for mon, x in pieces:
            if shown:
                count['placed'] += 1
            elif damage_sign(x) or flagged(x) and x['skill'] in MUTE_KINDS or mon.piece(x, worst) is not None:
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
        if g['who'] is not None and not stages:
            key = '%d-%s' % (g['who'] + 1, key)
        n = used.get(key, 0)
        used[key] = n + 1
        if n:
            key = '%s-%d' % (key, n + 1)
        a = build(g['pieces'], key, g['stem'], g['who'], group=g if 'body' in g else None)
        tally(g['pieces'], bool(a))
        if not a:
            continue
        if a.get('unknown') or any(e['doubt'] for e in a['levels'].values()):
            doubtful.append(a)
            continue
        attacks.append(a)
    for a in attacks + doubtful:
        mute = sorted({x['id'] for mon, who in owners if who == a.get('who') for x in mon.effects
                       if x['id'] in a['pieces'] and is_launch(x) and T.unplayed(mon.id, x['id'])})
        if mute:
            count['mute'].append((a['key'], mute))
        weak = sorted({x['id'] for mon, who in owners if who == a.get('who') for x in mon.effects
                       if x['id'] in a['pieces'] and mon.unproven(x, worst)})
        if weak:
            count['unproven'].append((a['key'], weak))
    join_partners(T, row, manual, attacks, others, doubtful, count)
    join_measured(row, manual, attacks, others, doubtful, count)
    if stages:
        stages_of(row, attacks, others, doubtful, monsters, count)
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
            tries = [slug_of(en_name), full, full + '-' + SLUG_MARK.get(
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
            if a.get('called'):         # удар помощника сцены зовётся именем этого помощника в клиенте
                a['gameNames'] = {code: T.catalog_name(a['called'], code) for code in langs}
        hand = {}
        for mid in row['ids']:
            hand.update((manual.get('monsters') or {}).get(mid, {}).get('boss') or {})
        name = boss_name(row, names, langs, manual)
        mons = [m for m in row['ids'] if T.variety(m)]
        rarity = row.get('rarity') or 'unique'
        resist = T.resists(T.variety(mons[0]), rarity) if mons else {}
        if len(mons) > 1 and any(T.resists(T.variety(m), rarity) != resist for m in mons[1:]):
            resist = None
        b = {'section': row['section'], 'key': row['key'], 'ids': row['ids'], 'name': name,
             'places': row['places'], 'levels': row['levels'], 'resist': resist, 'attacks': attacks,
             'others': others + [held(d, row) for d in doubtful],
             'pieces': {'placed': count['placed'], 'silent': count['silent'], 'unplaced': count['unplaced']},
             'sort': row['sort']}
        if row.get('rarity'):           # игра ставит его редким монстром: сопротивления и здоровье — редкого
            b['rarity'] = row['rarity']
        if row.get('phases'):           # фазы по порядку боя: имя — слово раздела, id — чьё тело на картинке фазы
            # called — как это тело зовёт клиент, если не так, как босса страницы («Жеонор, порочный волк»): по этому имени его ищут
            # прочее — по чему удары разошлись по фазам (stages_of): по сохранённому расчёту их пересчитывают заново
            b['phases'] = [dict({k: p[k] for k in ('id', 'name', 'monster', 'pieces', 'also') if k in p}, **(
                {} if T.catalog_name(p['id'], 'en') == name['parts'][0]['en'] else {'called': {c: T.catalog_name(p['id'], c) for c in langs}}))
                for p in row['phases']]
        # напарники, чьи удары на странице: имя — клиента, а нет его там — слово раздела (words.<код>.json); коротко — для программы
        mates = [p for p in partners_of(row, manual) if any(a.get('mate') == p['who'] for a in attacks + doubtful)]
        if mates:
            b['mates'] = [{'id': p['who'], 'name': p.get('name') or {c: T.catalog_name(p['who'], c) for c in langs}, 'short': p['short']}
                          for p in mates]
        for k in ('gone', 'harmless'):              # куски приёмов, которых в игре нет, и тех, что не ранят: их нет намеренно
            if count[k]:
                b['pieces'][k] = count[k]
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
        report.setdefault('helpers', {}).update({'%s %s' % (slug, a['key']): a['helpers'] for a in attacks + doubtful
                                                 if a.get('helpers') and not a.get('scene')})
        report.setdefault('scene', {}).update({'%s %s' % (slug, a['key']): (a['scene'], a['helpers'])
                                               for a in attacks + doubtful if a.get('scene')})
        report.setdefault('mates', {}).update({'%s %s' % (slug, a['key']): a['mate'] for a in attacks + doubtful if a.get('mate')})
        if count['lost']:
            report.setdefault('lost', {})[slug] = count['lost']
        for k in ('gone', 'harmless', 'hands', 'moved'):
            if count[k]:
                report.setdefault(k, {})[slug] = count[k]
        if count['back']:
            report.setdefault('back', {})[slug] = [x['pieces'] for x in count['back']]
        report.setdefault('mute', []).extend((slug,) + m for m in count['mute'])
        for name in ('flagged', 'unproven', 'measured', 'unmeasured', 'idle', 'unfound'):
            report.setdefault(name, []).extend((slug,) + m for m in count[name])
        report.setdefault('tied', set()).update(count['tied'])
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
    # удары, у которых рядом с числом записаны другие куски (hidden): какой хуже, решают сопротивления и броня героя
    kept = [slug for slug, b in bosses.items() for a in b['attacks'] if any('more' in e for e in a['levels'].values())]
    print('a piece that some hero takes harder than the number shown: %d attacks at %d bosses' % (len(kept), len(set(kept))))
    if T.marks:
        print('hits of invisible helpers: %d attacks' % len(report['helpers']))
        for name, sent in sorted(report['helpers'].items()):
            print('  %s: %s' % (name, '; '.join('%s <- %s' % (sid, ', '.join(starts)) for sid, starts in sent.items())))
        for slug, ids in sorted(report.get('gone', {}).items()):
            print('  not in the game any more (manual.json, gone) %s: %s' % (slug, ', '.join(ids)))
        for slug, ids in sorted(report.get('harmless', {}).items()):
            print('  deals no damage, seen on recordings (manual.json, harmless) %s: %s' % (slug, ', '.join(ids)))
        for slug, got in sorted(report.get('hands', {}).items()):
            print('  a skill of the boss that its helper hits with (manual.json, hands) %s: %s' % (slug, '; '.join(
                '%s of %s' % (p, mid.rsplit('/', 1)[-1]) for p, mid in got)))
        # тех же улик файлов, что у снятых приёмов, мало: смотреть на записях боёв (RULES.md, «Удары, которых в игре нет»)
        print('launch without its action in the boss files, still on the page: %d attacks' % len(report['mute']))
        for slug, key, ids in sorted(report['mute']):
            print('  %s %s: %s' % (slug, key, ', '.join(ids)))
        for slug, lists in sorted(report.get('back', {}).items()):
            print('  BACK IN THE GAME %s: %s — the files no longer say it is gone, the attack is on the page again: check '
                  'manual.json, gone' % (slug, '; '.join(', '.join(x) for x in lists)))
    else:
        print('hits of invisible helpers: NOT READ (--no-marks)')
    print('hits of helpers the scene of the fight places (manual.json, scene): %d attacks' % len(report['scene']))
    for name, (beings, sent) in sorted(report['scene'].items()):
        print('  %s: %s' % (name, '; '.join('%s of %s <- %s' % (sid, mid.rsplit('/', 1)[-1], ', '.join(sent[sid]) or 'launch not found')
                                            for sid, mid in beings.items())))
    print('hits of partners seen beside the boss (manual.json, partners): %d attacks' % len(report['mates']))
    for name, mid in sorted(report['mates'].items()):
        print('  %s: %s' % (name, mid.rsplit('/', 1)[-1]))
    for slug, lacks in sorted(report.get('lost', {}).items()):
        for mid, lack in lacks:
            print('  LOST %s: %s — these tables have no %s: check the fight again (manual.json, scene, partners, hands, harmless, moves)' % (
                slug, mid, ', '.join(lack)))
    for hit, start in sorted({(x['hit'], s) for x in manual.get('launched') or () for s in x['by']} - report['tied']):
        print('  LOST %s <- %s — no boss has both: check the skills again (manual.json, launched)' % (hit, start))
    # этих чисел в файлах игры нет: сменит их игра — таблицы новой версии не скажут, только новые записи боёв
    print('damage per second measured on fight recordings, not in the game files (manual.json, measured): %d attacks — in a new '
          'version check them on new recordings' % len(report['measured']))
    for slug, key, at in sorted(report['measured']):
        amount = lambda n: '–'.join('%d' % v for v in (n if isinstance(n, list) else [n]))
        print('  %s %s: %s' % (slug, key, '; '.join('level %s — %s' % (lv, ', '.join('%s %s' % (t, amount(n)) for t, n in ts.items()))
                                                    for lv, ts in at.items())))
    for slug, key, levels in sorted(report['unmeasured']):
        print('  NOT MEASURED %s %s: the fight is at level %s now — measure again (manual.json, measured)' % (
            slug, key, ', '.join(map(str, levels))))
    # движение босса само не ранит (RULES.md, «Движение и его удар»): у скольких ударов число теперь не его и какие удары ему отданы
    print('the movement gives no number, a real piece has one: %d attacks at %d bosses' % (
        len(report['idle']), len({slug for slug, _key, _ids in report['idle']})))
    for slug, got in sorted(report.get('moved', {}).items()):
        print('  a hit of the movement, taken from another attack (manual.json, moves) %s: %s' % (slug, '; '.join(
            '%s <- %s' % (hit, move) for move, hit in got)))
    # числа, которые ни одна запись не проверила (RULES.md, правила 11 и 12, «Движение и его удар»)
    for name, said in (('flagged', 'the number is of a piece with the flag «no damage», no recording — it stays'),
                       ('unproven', 'swings weaker than the main stat set, no recording — the main set stays'),
                       ('unfound', 'the hit of the movement is not found (manual.json, moves) — the number of the movement stays')):
        print('%s: %d attacks' % (said, len(report[name])))
        for slug, key, ids in sorted(report[name]):
            print('  %s %s: %s' % (slug, key, ', '.join(ids)))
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
    # босс файлов игры, которого нет ни в разделе, ни в ручном слое с причиной (work/dat версии нет — зон не проверить)
    if T.zone_facts():
        bars, zones = unlisted(T, rows, manual)
        print('whole section: %d monsters with a boss life bar and %d zones with a boss — neither shown nor explained in '
              'manual.json' % (len(bars), len(zones)))
        for mid in bars:
            print('  NOT IN THE SECTION %s' % mid)
        for zone, ids in zones:
            print('  NOT IN THE SECTION, zone %s: %s' % (zone, ', '.join(ids)))
        report['unlisted'] = {'bars': bars, 'zones': zones}
    else:
        print('whole section: NOT CHECKED — no game tables of zones in work/dat/%s' % version)
    if '--report' in argv:
        report['tied'] = sorted(report['tied'])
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
    for k in ('who', 'mate', 'phase'):
        if d.get(k) is not None:
            out[k] = d[k]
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
