# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Число самого текста и знак в строке свойства. Игра пишет в строке не одно число свойства — «раз в 6 секунд», «… в радиусе
3 м», «+1% … за каждые 3 камня», — а увеличение и уменьшение на иных языках пишет одной и той же фразой. Прежде таблица фраз
каталога ставила «#» на любое число, а такую фразу считала уменьшением: с монеты «оборона» программа брала 4 секунды вместо
12%, «Вызывает увеличенное на 80% накопление оглушения» читала как −80, а в списке монет писала «раз в 1 секунд». Теперь «#»
во фразе — только место числа свойства, число текста — текстом, знак — по описанию игры (catalog/build.py, settle_phrases), и
читают строку одним местом (itemstats.own_line, read_line). Нашлось 22.12.2026.

Тексты игры здесь пишет dat_items.describe — другой код, чем сборщик фраз: строка с вещи — такая, какой её видит игрок.
Запуск: python -m unittest planner.test_gamewords"""
import collections
import gzip
import json
import os
import re
import sys
import types
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = Path(HERE).parent
sys.path.insert(0, HERE)
sys.path.insert(0, str(ROOT / 'catalog'))
import build  # noqa: E402
import coins  # noqa: E402
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftplan  # noqa: E402
import dat_items  # noqa: E402
import gamedata  # noqa: E402
import itemcopy  # noqa: E402
import itemstats  # noqa: E402
import modsref  # noqa: E402
import pinned  # noqa: E402

RE_NUMBER = re.compile(r'\d+(?:[.,]\d+)?')
GUARD = 'gain_guard_equal_to_%_of_damage_blocked_on_block'
VAMPIRE = 'assassin_coin_mod_strikes_are_vampirically_boosted_once_every_6_sec'
CAP = 'base_spell_critical_strike_chance_cap_is_15%'
SHADES = 'apply_X_stacks_of_critical_weakness_on_enemies_within_3m_of_shades_you_create'
IGNITE = 'ignite_proliferation_radius_15'
COMBO = 'repeat_last_step_of_combo_attack'
NEAR = 'deadeye_projectile_damage_+%_final_max_as_distance_travelled_decreases'
FAR = 'deadeye_projectile_damage_+%_final_max_as_distance_travelled_increases'
FIRE, COLD, LIGHTNING = ('maximum_%s_resistance_+1_per_X_corresponding_support' % x for x in ('fire', 'cold', 'lightning'))
STUN = 'local_hit_damage_stun_multiplier_+%'
MINION = 'minion_commanded_skill_damage_+%'
CHANCE = 'spell_skills_fire_2_additional_projectiles_final_chance_%'
FREEZE = 'quarterstaff_hit_damage_freeze_multiplier_+%'
RAGE = 'rage_loss_delay_ms_+'
APEX = 'ascendancy_chronomancer_apex_of_the_moment_base_slow_aura_value'

# Строки, на которых ошибки нашлись 22.12.2026, — на языках, где сборка 1.0.0.41 читала их неверно, — и похожие, что читались
# верно и должны так и остаться: язык клиента, строка каталога, текст с вещи, число свойства (None — своего числа строка не
# пишет: такое свойство на вещи есть или его нет).
FACTS = [
    # одна фраза и у увеличения, и у уменьшения: читалась минусом
    ('ru', STUN, 'Вызывает увеличенное на 80% накопление оглушения', 80),
    ('de', MINION, 'Kreaturen verursachen 30% erhöhten Schaden mit Befehls-Fertigkeiten', 30),
    ('es', MINION, 'Los esbirros infligen el daño aumentado un 30% con las habilidades de órdenes', 30),
    ('ko', MINION, '소환수가 명령 스킬로 주는 피해 30% 증가', 30),
    ('de', 'heist_enchantment_mana_mod_effect_+%', '25% erhöhte Magnituden von expliziten Mana-Modifikatoren', 25),
    ('ja', FREEZE, 'クォータースタッフによる凍結蓄積が40%増加する', 40),
    ('ja', 'radius_notable:' + FREEZE,
     '範囲内のノータブルパッシブスキルはクォータースタッフによる凍結蓄積が12%増加するも付与する', 12),
    ('ja', 'fishing_line_strength_+%', '釣り糸の強度が20%減少する', 20),
    ('ja', 'ascendancy_titan_damage_reduction_rating_from_body_armour_+%_final', '装備中の鎧から得られるアーマーが50%上昇する', 50),
    ('ru', 'fire_damage_resistance_%_when_on_low_life', '+25% к сопротивлению огню при малом количестве здоровья', 25),
    # первое число строки — не число свойства
    ('ru', GUARD, 'Дарует оборону на 4 секунды в размере 12% от заблокированного урона', 12),
    ('en', GUARD, 'Gain Guard for 4 seconds equal to 12% of Damage Blocked', 12),
    ('ja', GUARD, 'ブロックしたダメージの12%と同量のガードを4秒間獲得する', 12),
    ('ru', FIRE, '+1% к максимуму сопротивления огню за каждые 3 размещенных где-либо красных камня поддержки', 3),
    ('ru', COLD, '+1% к максимуму сопротивления холоду за каждые 3 размещенных где-либо синих камня поддержки', 3),
    ('ru', LIGHTNING, '+1% к максимуму сопротивления молнии за каждые 3 размещенных где-либо зеленых камня поддержки', 3),
    ('en', FIRE, '+1% to Maximum Fire Resistance per 3 Red Support Gems Socketed', 3),
    ('ko', FIRE, '슬롯과 무관하게 장착 중인 빨간색 보조 젬 3개당 화염 저항 최대치 +1%', 3),
    ('en', FAR, 'Projectiles deal 0% more Hit damage to targets in the first 3.5 metres of their movement, scaling up with '
     'distance travelled to reach 10% after 7 metres', 10),
    ('de', FAR, 'Projektile verursachen 0% mehr Trefferschaden bei Zielen in den ersten 3.5 Metern ihrer Bewegung und skalieren '
     'hoch bis zu 10% nach einer zurückgelegten Distanz von 7 Metern', 10),
    ('es', NEAR, 'Los proyectiles infligen un 0% más de daño con impactos a los objetivos que estén en los primeros 3.5 metros '
     'de su movimiento, y esto se reduce según la distancia recorrida hasta alcanzar un 9% más de daño después de 7 metros', 9),
    ('ko', NEAR, '투사체가 처음 3.5미터 이동할 때 대상에게 주는 명중 피해 9% 증폭, 이후 이동 거리에 따라 감소하여 7미터 이후 0% 도달', 9),
    ('de', 'skill_glory_gain_per_2_seconds', 'Fertigkeiten, die Ruhm erfordern, generieren alle 2 Sekunden 3 Ruhm', 3),
    ('ja', 'life_recovery_rate_+%_per_5%_missing_life', '喪失中の未リザーブライフ5%ごとにライフ回復レートが6%増加する', 6),
    ('ja', 'arcane_surge_effect_on_self_+%_per_10%_missing_mana',
     '喪失マナ10%ごとにプレイヤーに対するアーケインサージの効果が8%増加する', 8),
    ('ja', 'enemy_cold_damage_taken_+%_per_freeze_consumed_in_past_8_seconds',
     '過去8秒間に敵から凍結を消費した回数ごとにその敵が受ける冷気ダメージが5%増加する', 5),
    ('ru', 'lose_%_of_life_loss_over_4_seconds_instead',
     'При получении удара предотвращает потерю 9% здоровья, это здоровье  теряется в течение 4 секунд', 9),
    ('tr', CHANCE, 'Büyü yeteneklerinin ek 2 atış fırlatma şansı %35', 35),
    ('ru', CHANCE, 'Умения чар с 35% шансом могут выпустить 2 дополнительных снаряда', 35),
    ('de', SHADES, 'Verursacht bei Gegnern innerhalb von 3 Metern Eurer erzeugter Schatten 1 Stapel kritische Schwäche', 1),
    ('ru', SHADES, 'Накладывает 1 заряда(-ов) критической уязвимости на врагов в радиусе 3 м от созданных вами теней', 1),
    # число стоит в тексте, а своего у свойства нет: на вещи оно есть
    ('ru', VAMPIRE, 'Ваши удары подпитываются вампирами раз в 6 секунд(-ы)', None),
    ('ru', CAP, 'Максимальный базовый шанс критического удара для чар равен 15%', None),
    ('ru', COMBO, '64 Завершающие удары можно выполнить дважды подряд', None),
    ('ja', COMBO, '最終ストライクを2回連続して行えるようになる', None),
    # «на 1 секунду позже» — отдельная фраза игры для единицы, и единица в ней — число свойства
    ('ru', RAGE, 'Изначальная потеря свирепости начинается на 1 секунду позже', 1),
    ('ru', RAGE, 'Изначальная потеря свирепости начинается на 3 секунд(-ы) позже', 3),
    # уменьшения остались уменьшениями, и на тех же языках
    ('ru', 'base_movement_velocity_+%', '10% снижение скорости передвижения', -10),
    ('de', 'base_movement_velocity_+%', '10% verringerte Bewegungsgeschwindigkeit', -10),
    ('es', 'base_movement_velocity_+%', 'Velocidad de movimiento reducida un 10%', -10),
    ('ja', 'base_movement_velocity_+%', '移動スピードが10%減少する', -10),
    ('ko', 'base_movement_velocity_+%', '이동 속도 10% 감소', -10),
    ('de', 'base_fire_damage_resistance_%', '-10% zu Feuerwiderstand', -10),
    ('ru', 'curse_delay_+%', 'На 20% быстрее активация проклятия', -20),
    ('en', 'curse_delay_+%', '20% faster Curse Activation', -20),
    ('en', 'curse_delay_+%', '20% slower Curse Activation', 20),
    ('ru', APEX, 'Враги в вашем присутствии  замедляются на 10%', -10),
]


class World:
    """Каталог версии игры, её описания свойств на всех языках клиента и числа свойств — как их бросает игра."""

    def __init__(self, cat):
        self.cat, self.name = cat, cat['version']
        self.src = ROOT / 'catalog' / 'sources' / Path(cat['dir']).name
        text = gzip.decompress((self.src / 'dat' / 'stat_descriptions.csd.gz').read_bytes()).decode('utf-16')
        every, twice = [], set()
        build.parse_csd(text, every=every)
        self.blocks, self.of = {}, {}
        for codes, by in every:
            block = {lang: [self._variant(codes, *v) for v in vs] for lang, vs in by.items()}
            if self.blocks.setdefault(codes, block) != block:
                twice.add(codes)            # два описания с разными словами: какими пишет клиент, по файлу не сказать
        for codes in twice:
            del self.blocks[codes]
        for codes in self.blocks:
            for c in codes:
                self.of.setdefault(c, []).append(codes)
        self.wraps = {lang: build.radius_wraps(str(self.src), lang) for lang in cat['lang']}
        self.raw = {mid: {s['id']: (s.get('min'), s.get('max')) for s in m.get('stats') or ()}
                    for mid, m in json.loads((self.src / 'mods.json').read_text(encoding='utf-8')).items()}
        self.ends = {}          # стат -> {1: число больше нуля, -1: число меньше нуля}, какие игра ему даёт
        for stats in self.raw.values():
            for sid, ends in stats.items():
                self.ends.setdefault(sid, {}).update((1 if x > 0 else -1, x) for x in ends if x)

    @staticmethod
    def _variant(codes, template, conds, words):
        """Вариант описания — каким его читает dat_items.describe."""
        hands, n = [], 0
        while n < len(words):
            numbered = n + 1 < len(words) and words[n + 1].isdigit()
            hands.append((words[n], int(words[n + 1]) if numbered else None))
            n += 2 if numbered else 1
        return {'conds': ([c for c in conds if dat_items.RE_COND.fullmatch(c)] + ['#'] * len(codes))[:len(codes)],
                'flags': [c for c in conds if not dat_items.RE_COND.fullmatch(c)] + [w for w in words if w in build.CSD_ASIDE],
                'text': template, 'handlers': hands}

    def said(self, key, lang, raw):
        """Строка каталога key на клиенте языка lang с числами статов raw ({стат: число игры}); её у игры нет — None."""
        kind, inner = build.radius_inner(key)
        ids = tuple(inner.split())
        codes = ids if ids in self.blocks else next((c for c in self.of.get(ids[0], ()) if set(ids) <= set(c)), None)
        if codes is None or (kind and kind not in self.wraps[lang]):
            return None
        by = self.blocks[codes]
        line = dat_items.describe((codes, by.get(lang) or by['en']), [raw.get(c) or 0 for c in codes])
        return (self.wraps[lang][kind].replace('{0}', line) if kind else line) if line else None

    def tiers(self, every=False):
        """Строки семейств на концах ступеней: [(семейство, ключ, запись семейства, {стат: число игры}, [число каталога на
        каждый стат ключа])] — у первой ступени и у последней, every — у каждой."""
        for name, fam in self.cat['mods'].items():
            for key in fam.get('lines') or ():
                ids = [key] if build.radius_inner(key)[0] else key.split()
                at = [fam['stats'].index(s) if s in fam['stats'] else None for s in ids]
                last = len(fam['mods']) - 1
                for n, m in enumerate(fam['mods']):
                    # числа ступени — как их держит игра, со знаком: в памяти у «меньше — лучше» это размер уменьшения
                    told = [gamedata.said_span(self.cat, fam['stats'][k], *m['vals'][k]) if k is not None else None for k in at]
                    for end in (0, 1):
                        if every or (n, end) in ((0, 0), (last, 1)):
                            yield name, key, fam, {s: v[end] for s, v in self.raw[m['id']].items()}, [
                                x[end] if x else None for x in told]


_WORLDS = {}


def world(version=None):
    """Мир версии: version — закреплённый за проверками 0.5.5.10, иначе — текущий; каталога или источников его нет — None."""
    if version not in _WORLDS:
        cat = pinned.catalog() if version else gamedata.load(ROOT / 'catalog' / 'data')
        _WORLDS[version] = World(cat) if cat and (ROOT / 'catalog' / 'sources' / Path(cat['dir']).name / 'dat' /
                                                  'stat_descriptions.csd.gz').is_file() else None
    return _WORLDS[version]


def numbers(text):
    return [float(x.replace(',', '.')) for x in RE_NUMBER.findall(text)]


def read(cat, lang, text, allowed=None):
    """Строка копии вещи — программой: (ключ, числа свойств, знак); каталог её не знает — None."""
    line = itemcopy.stat_line(text)
    return itemstats.read_line(cat, lang, line['shape'], line['values'], allowed)


def same_line(cat, lang, key, shape, values, text):
    """Строка, которую программа написала сама (форма и числа), читается так же, как строка игры text: те же числа, тот же знак.
    Число, сказанное словами («дополнительный снаряд»), — единица."""
    game = itemcopy.stat_line(text)
    one, two = (itemstats.read_line(cat, lang, sh, vals, (key,)) for sh, vals in ((shape, values), (game['shape'], game['values'])))
    return bool(one and two) and one[0] == two[0] and all(
        abs((1 if a is None else a) - (1 if b is None else b)) < 0.011 for a, b in zip(one[1], two[1]))


def written(cat, key, lang, nums):
    """Строка каталога key с числами свойств nums — как её пишет сама программа (itemstats.game_phrase)."""
    told = [n for n in nums if n is not None]
    phrase, spots, less = itemstats.game_phrase(cat, key, lang, bool(told) and all(n < 0 for n in told))
    says = {spot: '%g' % (abs(n) if less else n) for spot, n in zip(spots, nums) if isinstance(spot, int) and n is not None}
    first, *rest = phrase.split('#')
    return first + ''.join(says.get(n, '#') + piece for n, piece in enumerate(rest))


class ReadCase:
    """Чтение вещи: число свойства каждой ступени — число строки, которую пишет игра."""
    version = None

    def setUp(self):
        self.w = world(self.version)
        if not self.w:
            self.skipTest('нет каталога версии игры или его источников')

    def test_every_tier_reads_as_the_game_writes_it(self):
        """Все строки свойств вещей на всех языках клиента: на русском и английском — каждая ступень, на прочих — первая и
        последняя. Числа стата игра не пишет — только у свойства, что есть или нет (единица)."""
        w, bad, seen = self.w, [], 0
        for lang in w.cat['lang']:
            for _name, key, fam, raw, want in w.tiers(every=lang in ('ru', 'en')):
                text = w.said(key, lang, raw)
                if not text:        # ноль строки не даёт
                    continue
                got = read(w.cat, lang, text, fam['lines'])
                seen += 1
                nums = [1 if g is None else g for g in got[1]] if got else None
                if not got or got[0] != key or any(n is not None and abs(n - g) > 0.011 for n, g in zip(want, nums)):
                    bad.append((lang, key, text, want, got))
        self.assertEqual(bad[:5], [], '%d из %d' % (len(bad), seen))
        self.assertGreater(seen, 15000)

    def test_a_copy_finds_its_affix(self):
        """Копия с этой строкой на базе, где свойство бывает, узнаёт семейство: число самого текста узнаванию не мешает."""
        w, bad, seen, long = self.w, [], 0, 0
        bases = sorted(w.cat['bases'].values(), key=lambda b: b['name'])
        home = {}
        for name, fam in w.cat['mods'].items():
            if len(fam.get('lines') or ()) == 1:
                home[name] = next((b['name'] for b in bases if gamedata.tiers(fam, b.get('tags') or ())), None)
        for lang, pack in w.cat['lang'].items():
            for name, key, fam, raw, _want in w.tiers():
                text = w.said(key, lang, raw) if home.get(name) else None
                if not text:
                    continue
                # свойство в две строки копия отдаёт двумя (itemcopy.join_lines собирает их в одну)
                rows = [itemcopy.stat_line(x) for x in text.split('\n')]
                item = {'lang': lang, 'rarity': 'rare', 'base': (pack.get('bases') or {}).get(home[name]) or home[name], 'plain': [],
                        'mods': [{'kind': 'explicit', 'gen': fam['gen'], 'lines': [x['text'] for x in rows],
                                  'shapes': [x['shape'] for x in rows], 'values': [x['values'] for x in rows],
                                  'ranges': [x['ranges'] for x in rows]}]}
                itemcopy.identify(w.cat, item)
                got = item['mods'][0]['fam']
                seen += 1
                long += len(rows) > 1
                line = itemcopy.stat_line(text)
                # одними словами бывают написаны и два свойства одной вещи (японский клиент) — тогда годится любое
                same = {k for k, _told in itemstats.fitting(w.cat, lang, line['shape'], line['values'])[0]}
                if key not in same or not got or not same & set(w.cat['mods'][got]['lines']):
                    bad.append((lang, name, text, got))
        self.assertEqual(bad[:5], [], '%d из %d, в две строки %d' % (len(bad), seen, long))
        self.assertGreater(seen, 5000)
        if any(coins.family(w.cat, name) for name in home):
            self.assertGreater(long, 20)        # монеты Просперо: такие свойства есть на каждом языке

    def test_a_decrease_stays_a_decrease(self):
        """Знак каждой строки одного стата, какую знает каталог (уникальные предметы, руны и карты — тоже), — знак числа,
        которое игра этому стату даёт: увеличение — плюс, уменьшение — минус. Где язык пишет их одной фразой, а бывает и то и
        другое, их не различить: это плюс. Строка без числа — свойство есть (плюс), если у минуса нет своих слов."""
        w, bad, same, less, seen = self.w, [], 0, 0, 0
        for lang, pack in w.cat['lang'].items():
            for key in pack['stats']:
                stat = build.radius_inner(key)[1]
                if ' ' in stat or (stat,) not in w.blocks:
                    continue
                ends = w.ends.get(stat) or {}
                for sign, x in ends.items():
                    text, back = w.said(key, lang, {stat: x}), w.said(key, lang, {stat: -x})
                    # не для этой проверки: место числа, которого у свойства нет (у игры по-португальски «por {1} segundo»), и
                    # каталог 0.5.5.10 — он собран до того, как сборщик стал чистить сломанную разметку игры («{Fire|fogo]»)
                    if not text or '{' in text or any(re.search(r'[\[\]{}|]', s) for s in pack['stats'][key]):
                        continue
                    got = read(w.cat, lang, text, (key,))
                    seen += 1
                    same += text == back
                    less += sign < 0
                    told = got[1] if got else None
                    want = sign if back != text or len(ends) == 1 and told != [None] else 1
                    if not got or got[0] != key or (got[2] if told == [None] else 1 if told[0] > 0 else -1) != want:
                        bad.append((lang, key, x, text, got))
        self.assertEqual(bad[:5], [], '%d из %d, одной фразой %d' % (len(bad), seen, same))
        self.assertGreater(seen, 10000)
        self.assertGreater(less, 1000)
        self.assertGreater(same, 1000)

    def test_the_numbers_of_an_item_stand_in_order(self):
        """У вещей и вставок i-е число строки — число i-го её стата: так их берут «Крафт» и «Свойства» (ступень, порог). Не по
        порядку числа стоят только у монет Просперо — их читают и пишут по местам (places)."""
        w = self.w
        coin = {key for name, fam in w.cat['mods'].items() if coins.family(w.cat, name) for key in fam.get('lines') or ()}
        parts = [w.cat['implicits'], w.cat['augments'], w.cat['craft'].get('pages'), w.cat.get('jewels'), w.cat.get('flasks'),
                 w.cat.get('waystones'), {name: fam for name, fam in w.cat['mods'].items() if not coins.family(w.cat, name)}]
        used = set()

        def walk(x):
            if isinstance(x, dict):
                used.update(k for k in x.get('lines') or () if isinstance(k, str))
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(parts)
        self.assertGreater(len(used), 500)
        for lang, pack in w.cat['lang'].items():
            for key, by in (pack.get('places') or {}).items():
                for phrase, spots in by.items():
                    order = [x for x in spots if isinstance(x, int)]
                    if key in used - coin:
                        self.assertTrue(all(x == n for n, x in enumerate(spots) if isinstance(x, int)), (lang, key, phrase, spots))
                    self.assertTrue(all(x < phrase.count('#') for x in order), (lang, key, phrase, spots))


class ReadTest(ReadCase, unittest.TestCase):
    version = pinned.VERSION


class ReadNewTest(ReadCase, unittest.TestCase):
    def test_the_plus_stands_where_the_game_writes_it(self):
        """Знак «+» у чисел каждой строки, какая бывает на предмете (уникальные — тоже), — как в тексте игры, на каждом языке свой: по-русски
        «+20% к бонусу критического урона», по-английски «20% increased …». Прежде знак был один на все языки — от английской строки, и
        у 108 свойств предметов его теряли."""
        w, bad, seen, signed = self.w, [], collections.Counter(), collections.Counter()
        by_stat, raw = {}, {}
        for key in w.cat['lang']['en']['stats']:
            if not build.radius_inner(key)[0]:
                by_stat.setdefault(key.split()[0], []).append(key)
        for stats in w.raw.values():            # строка — числами того свойства, где все они больше нуля
            top = {s: v[1] for s, v in stats.items() if v[1] and v[1] > 0}
            for s in top:
                for key in by_stat.get(s, ()):
                    if key not in raw and all(x in top for x in key.split()):
                        raw[key] = {x: top[x] for x in key.split()}
        sign = lambda text: re.findall(r'(?<![\d.,–])([+-]?)\d+(?:[.,]\d+)?', text)           # noqa: E731
        for lang in w.cat['lang']:
            for key, stats in raw.items():
                text = w.said(key, lang, stats)
                nums = [gamedata.said_span(w.cat, s, stats[s], stats[s])[0] * gamedata.way(w.cat, s) for s in key.split()]
                got = itemstats.write_line(w.cat, key, nums, lang) if text else None
                # строку, которую игра пишет другим числом (число словами, имя вместо номера), судят другие проверки
                if not got or RE_NUMBER.findall(text) != RE_NUMBER.findall(got[0]):
                    continue
                seen[lang] += 1
                signed[lang] += '+' in sign(text)
                if sign(got[0]) != sign(text):
                    bad.append((lang, key, text, got[0]))
        self.assertEqual(bad[:8], [], '%d из %d' % (len(bad), sum(seen.values())))
        self.assertGreater(min(seen.values()), 2000)
        self.assertGreater(min(signed.values()), 150)

    def test_the_plus_of_two_languages(self):
        """«Лесной покров» по-английски без знака, по-русски — с ним; у нуля знак тоже пишется. Копия на одном языке становится строкой
        другого со знаком того языка."""
        cat, key = self.w.cat, 'attack_critical_strike_multiplier_+'
        ru, en = (itemstats.game_line(cat, key, 20, lang) for lang in ('ru', 'en'))
        self.assertTrue(ru.startswith('+20%'), ru)
        self.assertTrue(en.startswith('20%'), en)
        self.assertEqual(itemcopy.line_on(cat, 'en', en, 'ru'), ru)
        self.assertEqual(itemcopy.line_on(cat, 'ru', ru, 'en'), en)
        self.assertEqual(itemcopy.line_on(cat, 'en', '0(0-20)%' + en[3:], 'ru'), '+0(0-20)%' + ru[4:])

    def test_a_catalogue_without_the_signs(self):
        """Каталог прежней версии знаков языка не хранит: знак, как прежде, — по английскому виду числа, у первого числа строки."""
        made = {'lang': {'ru': {'stats': {'life': ['# к здоровью'], 'speed': ['#% повышение скорости']}}, 'en': {'stats': {}}},
                'mods': {'a': {'lines': ['life', 'speed'], 'fmt': ['+#', '#%']}}}
        self.assertEqual([itemstats.game_line(made, k, 5, 'ru') for k in ('life', 'speed')], ['+5 к здоровью', '5% повышение скорости'])


class FactsTest(unittest.TestCase):
    """Те самые строки: какими их скопирует игрок — и что программа с ними делает."""

    def setUp(self):
        self.cat = gamedata.load(ROOT / 'catalog' / 'data')
        if not self.cat or VAMPIRE not in self.cat['lang']['en']['stats']:
            self.skipTest('в каталоге нет монет Просперо (игра 1.0)')

    def test_the_lines_that_were_read_wrong(self):
        for lang, key, text, want in FACTS:
            with self.subTest(text=text):
                got = read(self.cat, lang, text, (key,))
                self.assertEqual(got[:2], (key, [want]), text)
                self.assertEqual(got[2], -1 if want is not None and want < 0 else 1, text)
                self.assertEqual(itemstats.own_line(self.cat, lang, text, (), (key,))[0].count('#'), 0 if want is None else 1)

    def test_the_window_measures_the_number_of_the_property(self):
        """Паспорт вещи: 12% обороны, а не 4 секунды; «оглушение» — плюс 80, а не минус; свойство без числа — единица."""
        full, problems = gamedata.with_stats(self.cat, [], [gamedata.prop_id(self.cat, k) for k in (GUARD, STUN, FIRE, CAP)])
        self.assertEqual(problems, [])

        def passport(key, text, again=False):
            line = itemcopy.stat_line(text)
            item = {'lang': 'ru', 'rarity': 'rare', 'cls_id': 'Ring', 'base': None, 'plain': [], 'mods': [
                {'kind': 'explicit', 'gen': 'suffix', 'lines': [text], 'shapes': [line['shape']], 'values': [line['values']]}]}
            for _ in range(2 if again else 0):
                itemcopy.game_lines(full, item)
            return itemstats.passport(full, item)['stats'].get(gamedata.prop_id(self.cat, key))
        rows = {key: text for lang, key, text, _want in FACTS if lang == 'ru' and key in (GUARD, STUN, FIRE, CAP)}
        for again in (False, True):         # запись надетого прежней сборкой: числа строки — все, фразой игры она ещё не стала
            self.assertEqual({k: passport(k, t, again) for k, t in rows.items()}, {GUARD: 12, STUN: 80, FIRE: 3, CAP: 1}, again)

    def test_the_games_phrase_of_a_line(self):
        """Строка — фразой игры: число текста остаётся текстом, в числах — одни числа свойства; второй раз — то же самое."""
        text = 'Накладывает 1 заряда(-ов) критической уязвимости на врагов в радиусе 3 м от созданных вами теней'
        line = itemcopy.stat_line(text)
        self.assertEqual(line['values'], [1, 3])
        own = itemstats.own_line(self.cat, 'ru', line['shape'], line['values'])
        self.assertEqual(own, (text.replace('Накладывает 1', 'Накладывает #'), [1]))
        self.assertEqual(itemstats.own_line(self.cat, 'ru', *own), own)
        # аффикс не опознан, а текст пишут две строки — общая: у неё чисел самого текста меньше
        vampire = itemcopy.stat_line('Ваши удары подпитываются вампирами раз в 6 секунд(-ы)')
        self.assertEqual(itemstats.own_line(self.cat, 'ru', vampire['shape'], vampire['values']), (vampire['shape'], [6]))
        self.assertEqual(itemstats.own_line(self.cat, 'ru', vampire['shape'], vampire['values'], (VAMPIRE,)), (vampire['text'], []))
        # число самого текста другое — строка не эта: «в радиусе 3 м» у другой фразы той же формы
        two = 'Каждые 7 секунд дарует 5 чего-то'
        line = itemcopy.stat_line(two)
        self.assertEqual(itemstats.own_line(self.cat, 'ru', line['shape'], line['values']), ('Каждые # секунд дарует # чего-то', [7, 5]))

    def test_the_same_text_with_a_new_number_of_its_own(self):
        """Игра сменила число самого текста, а каталог ещё прежний («оборону на 6 секунд», «равен 20%»): строка та же, и число
        свойства — на том же месте. У строк, что отличаются только этим числом, гадать нельзя: такой каталог не знает."""
        self.assertEqual(read(self.cat, 'ru', 'Дарует оборону на 6 секунды в размере 14% от заблокированного урона')[:2], (GUARD, [14]))
        self.assertEqual(read(self.cat, 'ru', 'Максимальный базовый шанс критического удара для чар равен 20%')[:2], (CAP, [None]))
        made = {'lang': {'xx': {'stats': {'quarter_25%': ['25% пополам'], 'half_50%': ['50% пополам']}}}}
        self.assertEqual(read(made, 'xx', '50% пополам')[:2], ('half_50%', [None]))
        self.assertIsNone(read(made, 'xx', '40% пополам'))

    def test_the_line_of_the_known_affix_comes_first(self):
        """Один и тот же текст пишут и своя строка свойства («раз в 6 секунд»), и общая («раз в N секунд»). У опознанного аффикса
        это строка его семейства, у прочего — общая: число стоит в строке. Другое число — своя строка не годится."""
        made = {'lang': {'xx': {'stats': {'any_x': ['раз в # секунд'], 'every_6': ['раз в 6 секунд']}}}}
        self.assertEqual(read(made, 'xx', 'раз в 6 секунд')[:2], ('any_x', [6]))
        self.assertEqual(read(made, 'xx', 'раз в 6 секунд', ('every_6',))[:2], ('every_6', [None]))
        self.assertEqual(read(made, 'xx', 'раз в 7 секунд', ('every_6',))[:2], ('any_x', [7]))

    def test_the_decimal_comma(self):
        """Запятая и точка в дробном числе самого текста — одно и то же, в копии и во фразе («a até 1,5 metro»)."""
        text = next(x for lang, key, x, _want in FACTS if (lang, key) == ('de', FAR))
        self.assertEqual(read(self.cat, 'de', text.replace('3.5', '3,5'))[:2], (FAR, [10]))
        made = {'lang': {'xx': {'stats': {'near': ['# a até 1,5 metro'], 'far': ['# a até 2,5 metro']}}}}
        for key, texts in (('near', ('7 a até 1,5 metro', '7 a até 1.5 metro')), ('far', ('7 a até 2,5 metro', '7 a até 2.5 metro'))):
            for x in texts:
                self.assertEqual(read(made, 'xx', x)[:2], (key, [7]), x)
        own = itemstats.own_line(made, 'xx', '# a até # metro', [7, 1.5])
        self.assertEqual((own, itemstats.own_line(made, 'xx', *own)), (('# a até 1,5 metro', [7]), ('# a até 1,5 metro', [7])))

    def test_an_insert_is_known_by_its_line(self):
        """Вставка в гнезде узнаётся по строке предмета на всех языках клиента: число самого текста («倒した敵1体ごとに 5 …», «+1 к
        броне за единицу силы») узнаванию не мешает. Числа вставки в каталоге — числа её английского текста; строка без цифр и
        строка, где игра число пересчитывает, — не для этой проверки."""
        w = world()
        if not w:
            self.skipTest('нет источников данных игры')
        bases = sorted(w.cat['bases'].values(), key=lambda x: x['name'])
        same, rows = {}, []
        for a in w.cat['augments'].values():
            for category, body in (a.get('on') or {}).items():
                vals = body.get('vals')
                if a.get('name') and vals and len(vals) == len(body['stats']):
                    same.setdefault((tuple(body['lines']), tuple(map(abs, vals))), set()).add(a['name'])
                    base = next((x for x in bases if gamedata.augment_fits(category, x['class'], tuple(x.get('tags') or ()), a['on'])), None)
                    rows += [(a['name'], body, base)] if base else []
        bad, seen = [], 0
        for lang, pack in w.cat['lang'].items():
            for name, body, base in rows:
                raw = dict(zip(body['stats'], body['vals']))
                texts = [w.said(key, lang, raw) for key in body['lines']]
                if not all(texts) or any('\n' in x for x in texts):
                    continue
                told = [n for x in texts for n in numbers(x)]
                if not told or any(abs(v) not in told for v in body['vals']):
                    continue
                lines = [itemcopy.stat_line(x) for x in texts]
                item = itemcopy.identify(w.cat, {
                    'lang': lang, 'rarity': 'rare', 'base': (pack.get('bases') or {}).get(base['name']) or base['name'], 'plain': [],
                    'mods': [{'kind': 'rune', 'lines': texts, 'shapes': [x['shape'] for x in lines], 'values': [x['values'] for x in lines]}]})
                got = {p.get('name') for p in itemstats.rune_parts(w.cat, item)}
                seen += 1
                if not got & same[tuple(body['lines']), tuple(map(abs, body['vals']))]:
                    bad.append((lang, name, texts, got))
        self.assertEqual(bad[:5], [], '%d из %d' % (len(bad), seen))
        self.assertGreater(seen, 3000)


class MarkupTest(unittest.TestCase):
    """В самом переводе игры разметка местами сломана («[CullingStrike|İnfaz Darbesi»): до 25.12.2026 обрывок ключа видел игрок —
    13 свойств предметов на шести языках. Чистит его одно правило — и в каталоге, и в копии вещи (itemstats.unmark)."""

    def setUp(self):
        self.cat = gamedata.load(ROOT / 'catalog' / 'data')
        if not self.cat or VAMPIRE not in self.cat['lang']['en']['stats']:
            self.skipTest('нет каталога игры 1.0')

    def test_no_phrase_keeps_a_piece_of_markup(self):
        torn, seen = [], 0
        for lang, pack in self.cat['lang'].items():
            for part in ('stats', 'less', 'places'):
                for key, shapes in (pack.get(part) or {}).items():
                    seen += len(shapes)
                    torn += [(lang, part, key, x) for x in shapes if re.search(r'[\[\]{}|]', x)]
        self.assertEqual(torn, [])
        self.assertGreater(seen, 50000)

    def test_no_line_of_the_game_log_keeps_it(self):
        """Тексты свойств для журнала игры (наборы log-*): кроме мест чисел, скобок в них нет."""
        torn, seen = [], 0
        for path in sorted(Path(self.cat['dir']).glob('log-*.json.gz')):
            for key, texts in json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))['stat'].items():
                seen += len(texts)
                torn += [(path.name, key, x) for x in texts if re.search(r'[\[\]|]', x) or re.search(r'[{}]', re.sub(r'\{\d*(?::[^{}]*)?\}', '', x))]
        self.assertEqual(torn, [])
        self.assertGreater(seen, 10000)

    def test_a_copied_line_is_known_with_the_markup_and_without(self):
        """Клиент может написать сломанную фразу и как есть: строка узнаётся в обоих видах, а на странице стоит слово."""
        for lang, key, raw, clean, want in (
                ('tr', 'local_culling_strike', '[CullingStrike|İnfaz Darbesi', 'İnfaz Darbesi', None),
                ('pt', 'wand_mod_fire_spell_damage_+%_final', 'ㅤ+12% de dano de {Fire|fogo] mágico', 'ㅤ+12% de dano de fogo mágico', 12),
                ('ru', 'crits_have_culling_strike', 'Ваши Критические удары] имеют эффект Добивание',
                 'Ваши Критические удары имеют эффект Добивание', None)):
            for text in (raw, clean):
                got = read(self.cat, lang, text, (key,))         # по-турецки то же пишет и свойство флакона — чьё, решает предмет
                self.assertEqual(got and got[:2], (key, [want]), text)
                self.assertEqual(itemcopy.stat_line(text)['text'], clean)
            if want is None:
                self.assertEqual(itemstats.game_phrase(self.cat, key, lang)[0], clean)


class WriteTest(unittest.TestCase):
    """Строки, которые программа пишет сама: список монет, «Крафт», окно, «Свойства»."""

    def setUp(self):
        self.w = world()
        if not self.w or VAMPIRE not in self.w.cat['lang']['en']['stats']:
            self.skipTest('нет источников данных игры 1.0')
        self.cat = self.w.cat

    def test_a_written_line_has_the_numbers_of_the_game(self):
        """Каждая строка свойства на всех языках с числами ступени: числа в ней — те же, что пишет игра, и «#» не остаётся. Где
        игра обходится словами («дополнительную атаку» вместо «атак: 1»), цифр у неё меньше."""
        bad, seen = [], 0
        for lang in self.cat['lang']:
            for _name, key, _fam, raw, nums in self.w.tiers():
                text = self.w.said(key, lang, raw)
                if not text:
                    continue
                mine = written(self.cat, key, lang, nums)
                seen += 1
                a, b = numbers(mine), numbers(text)
                if '#' in mine or len(b) >= len(a) and (len(a) != len(b) or any(abs(x - y) > 0.011 for x, y in zip(a, b))):
                    bad.append((lang, key, mine, text))
        self.assertEqual(bad[:5], [], '%d из %d' % (len(bad), seen))
        self.assertGreater(seen, 10000)

    def test_the_coin_list(self):
        def said(key, lang='ru'):
            name = next(n for n, f in self.cat['mods'].items() if coins.family(self.cat, n) and key in ' '.join(f.get('lines') or ()))
            return coins.lines(self.cat, name, lang)
        self.assertEqual(said(VAMPIRE), ['Ваши удары подпитываются вампирами раз в 6 секунд(-ы)'])
        self.assertEqual(said(CAP)[-1], 'Максимальный базовый шанс критического удара для чар равен 15%')
        self.assertEqual(said(GUARD), ['Дарует оборону на 4 секунды в размере 10–12% от заблокированного урона'])
        self.assertEqual(said(SHADES), ['Накладывает 1 заряда(-ов) критической уязвимости на врагов в радиусе 3 м от созданных вами теней'])
        self.assertEqual(said(FIRE), ['+1% к максимуму сопротивления огню за каждые 3 размещенных где-либо красных камня поддержки'])
        self.assertEqual(said(APEX), ['Враги в вашем присутствии  замедляются на 10%'])
        self.assertEqual(said('has_killstreak_inevitable_criticals', 'en'), [
            'Gain 10% increased Critical Hit Chance each second, up to 40%. This Critical Hit Chance is lost whenever you '
            'Critically Hit'])
        self.assertEqual(said(FAR, 'de'), [
            'Projektile verursachen 0% mehr Trefferschaden bei Zielen in den ersten 3.5 Metern ihrer Bewegung und skalieren hoch bis '
            'zu 9–10% nach einer zurückgelegten Distanz von 7 Metern'])
        for lang in self.cat['lang']:
            for name in self.cat['mods']:
                self.assertFalse([x for x in coins.lines(self.cat, name, lang) if '#' in x], (lang, name))

    def test_the_lines_the_craft_desk_writes_itself(self):
        """«Крафт» строит пробный предмет сам — свойство страницы весов, вставка, собственное свойство базы: числа стоят на своих
        местах, «#» не остаётся, и с пробного предмета читаются те же числа, что в записи."""
        rows, bad = {}, []
        for page in self.cat['craft']['pages'].values():
            for part in page.values():
                for r in part if isinstance(part, list) else ():
                    if isinstance(r, dict) and r.get('st') and r.get('lines'):
                        rows.setdefault(tuple(r['lines']), r)
        inserts = {tuple(r['lines']): r for a in self.cat['augments'].values() for r in a['on'].values() if r.get('lines')}
        self.assertGreater(len(rows), 300)
        for lang in self.cat['lang']:
            item = {'lang': lang, 'mods': [], 'tags': []}
            for r in rows.values():
                want = {s: abs(lo + hi) / 2.0 for s, lo, hi in r['st'] if lo is not None and hi is not None}
                m = (craftdesk.with_rec(self.cat, item, r) or {'mods': [None]})['mods'][-1]
                for shape, values, text in zip(m['shapes'], m['values'], m['lines']) if m else ():
                    key, nums, _sign = itemstats.read_line(self.cat, lang, shape, values, r['lines'])
                    wrong = [(s, v) for s, v in zip(key.split(), nums) if s in want and (v is None or abs(abs(v) - want[s]) > 1e-6)]
                    if '#' in text or wrong:
                        bad.append((lang, text, wrong))
            for r in inserts.values():
                m = craftdesk.rune_mod(self.cat, item, r)
                bad += [(lang, text) for text in (m or {}).get('lines') or () if '#' in text]
            desk = types.SimpleNamespace(cat=self.cat, game=modsref.game_of(self.cat, lang))
            for b in self.cat['bases'].values():
                text = craftdesk.Desk.implicit_words(desk, b)
                if '#' in text:
                    bad.append((lang, b.get('name'), text))
        self.assertEqual(bad[:5], [], len(bad))
        desk = types.SimpleNamespace(cat=self.cat, game=modsref.game_of(self.cat, 'ru'), rule=craftplan.rules(self.cat))
        hammer = craftcore.Core.white(desk, 'Ironwood Greathammer', 80)
        self.assertEqual(craftdesk.Desk.implicit_words(desk, desk.game.base('Ironwood Greathammer')),
                         'Вызывает увеличенное на 30–50% накопление оглушения')
        m = hammer['mods'][0]
        self.assertEqual(itemstats.read_line(self.cat, 'ru', m['shapes'][0], m['values'][0])[:2], (STUN, [30]))

    def test_the_craft_desk_writes_an_insert_as_the_game_does(self):
        """Строка вставки, которую «Крафт» пишет сам (rune_mod — пробному предмету, rune_said — игроку), читается так же, как
        строка этой вставки на вещи: «25% уменьшение влияния …» — это −25. До 22.12.2026 числа вставок (vals) были без знака, а
        фраза — первой из написаний: идол «-20% к сопротивлению всем стихиям» выходил прибавкой 20%."""
        w = world()
        if not w:
            self.skipTest('нет источников данных игры')
        bad, seen, harm = [], 0, set()
        for name, a in w.cat['augments'].items():
            for body in (a.get('on') or {}).values():
                vals = body.get('vals')
                if not vals or not body.get('lines') or len(body['text']) != len(body['lines']):
                    continue
                raw = dict(zip(body['stats'], vals))
                words = [[' '.join(re.sub(r'\+(?=\d)', '', x).split()) for x in (w.said(key, 'en', raw) or '', text)]
                         for key, text in zip(body['lines'], body['text'])]
                if any(x != y for x, y in words):
                    continue            # число в описании пересчитано (секунды из миллисекунд): числа игры отсюда не взять
                if min(vals) < 0:
                    harm.add(name)
                for lang in w.cat['lang']:
                    texts = [w.said(key, lang, raw) for key in body['lines']]
                    m = craftdesk.rune_mod(w.cat, {'lang': lang, 'mods': [], 'tags': []}, body)
                    desk = types.SimpleNamespace(cat=w.cat, lang=lang, _rune_body=lambda *_x, b=body: b)
                    said = craftdesk.Desk.rune_said(desk, name, {})
                    seen += 1
                    if not m or not all(same_line(w.cat, lang, key, sh, vs, t) for key, sh, vs, t in zip(
                            body['lines'], m['shapes'], m['values'], texts)) or said != ' · '.join(m['lines']):
                        bad.append((lang, name, m and m['lines'], said, texts))
        self.assertEqual(bad[:5], [], '%d из %d' % (len(bad), seen))
        self.assertGreater(seen, 3000)
        self.assertGreater(len(harm), 10)

    def test_the_own_property_of_a_base_as_the_game_writes_it(self):
        """Собственное свойство базы: строка «Крафта» (implicit_words) и пробный белый предмет (Core.white) — фразой, которая
        говорит эти числа, на всех языках. До 22.12.2026 — первой из написаний: у боевого посоха «на одно проклятие меньше»
        вместо «больше» на девяти языках, «всегда» (100%) вместо 20%."""
        w = world()
        if not w:
            self.skipTest('нет источников данных игры')
        rule, bad, seen, done = craftplan.rules(w.cat), [], 0, set()
        for base in w.cat['bases'].values():
            ids = tuple(base.get('implicits') or ())
            recs = [(w.raw.get(i), w.cat['implicits'].get(i) or {}) for i in ids]
            if not any(rec.get('lines') for _raw, rec in recs) or ids in done or not all(raw for raw, _rec in recs):
                continue
            done.add(ids)
            for lang in w.cat['lang']:
                desk = types.SimpleNamespace(cat=w.cat, game=modsref.game_of(w.cat, lang), rule=rule)
                lines, texts = [], []
                for raw, rec in recs:
                    low = {s: min(x, key=lambda v: abs(v or 0)) for s, x in raw.items()}
                    vals = {s: min(x, key=abs) for s, x in zip(rec.get('stats') or (), rec.get('vals') or ())}
                    for key in rec.get('lines') or ():
                        lines.append((key, itemstats.write_line(w.cat, key, [vals.get(s) for s in key.split()], lang, own=True)))
                        texts.append(w.said(key, lang, low))
                if not all(texts):
                    continue
                seen += 1
                own = tuple(desk.game.base(base['name']).get('implicits') or ()) == ids     # одно имя бывает у двух баз
                if lang == 'ru' and own:
                    mods = (craftcore.Core.white(desk, base['name'], 80) or {}).get('mods') or ()
                    lines += [(key, (None, sh, vs)) for (key, _got), (sh, vs) in zip(
                        lines, [x for m in mods for x in zip(m['shapes'], m['values'])])]
                    if mods:
                        texts += texts
                shown = craftdesk.Desk.implicit_words(desk, base).split(' · ')
                if len(lines) != len(texts) or '#' in ''.join(shown) or not all(
                        got and same_line(w.cat, lang, key, got[1], got[2], t) for (key, got), t in zip(lines, texts)):
                    bad.append((lang, base['name'], shown, lines, texts))
        self.assertEqual(bad[:5], [], '%d из %d' % (len(bad), seen))
        self.assertGreater(seen, 1000)

    def test_a_line_is_said_by_the_phrase_of_its_number(self):
        """Написаний у строки несколько: слова «одно», «весь», «меньше» — только у своего числа."""
        line = itemstats.game_line
        curse = 'number_of_additional_curses_allowed'
        self.assertEqual([line(self.cat, curse, n, 'ru') for n in (1, 2, -1)], [
            'Вы можете наложить дополнительное проклятие', 'Вы можете наложить дополнительных проклятий: 2',
            'Вы можете наложить на одно проклятие меньше'])
        self.assertEqual([line(self.cat, 'damage_blocked_%_recouped_as_mana', n, 'ru') for n in (30, 100)], [
            '30% заблокированного урона восполняется в виде маны', 'Заблокированный урон восполняется в виде маны'])
        self.assertEqual(line(self.cat, 'base_resist_all_elements_%', [(-25, -20)], 'ru'), '-25–-20% к сопротивлению всем стихиям')
        self.assertEqual(line(self.cat, 'base_resist_all_elements_%', [(5, 10)], 'ru'), '+5–10% к сопротивлению всем стихиям')
        self.assertEqual(line(self.cat, 'local_charges_used_+%', [(-15, -10)], 'ru'), '10–15% уменьшение количества используемых зарядов')
        # форма и числа — те же, что у копии вещи с этой строкой: минус текста стоит в форме, число — без него
        for nums, lang in (([-20], 'ru'), ([20], 'en'), ([-20], 'ja'), ([20], 'ko')):
            text, shape, values = itemstats.write_line(self.cat, 'base_resist_all_elements_%', nums, lang)
            self.assertEqual({'shape': shape, 'values': values}, {k: itemcopy.stat_line(text)[k] for k in ('shape', 'values')}, text)
            self.assertEqual(itemstats.read_line(self.cat, lang, shape, values)[1], nums)
        self.assertIsNone(itemstats.write_line(self.cat, 'base_resist_all_elements_%', [None], 'ru'))
        self.assertIsNone(itemstats.write_line(self.cat, 'base_resist_all_elements_%', [5], 'xx', own=True))

    def test_one_and_many(self):
        """«Имеет 1 ячейку для оберегов», но «Имеет 2 ячейки …»: каждую строку предмета, где слова зависят от числа, программа пишет
        на всех языках теми же словами, что игра. До 25.12.2026 слово было одно на все числа."""
        line, bad, seen, lines = itemstats.game_line, [], 0, itemstats.item_lines(self.cat)
        self.assertEqual([line(self.cat, 'local_charm_slots', n, 'ru') for n in (1, 2, 3)],
                         ['Имеет 1 ячейку для оберегов', 'Имеет 2 ячейки для оберегов', 'Имеет 3 ячейки для оберегов'])
        self.assertEqual([line(self.cat, 'local_charm_slots', n, 'de') for n in (1, 2, [(1, 3)])],
                         ['Hat 1 Phiolen-Platz', 'Hat 2 Phiolen-Plätze', 'Hat 1–3 Phiolen-Plätze'])
        self.assertEqual([line(self.cat, 'rage_loss_delay_ms_+', n, 'fr') for n in (1, 1.5)],
                         ['La perte inhérente de Rage démarre 1 seconde plus tard', 'La perte inhérente de Rage démarre 1.5 secondes plus tard'])
        for lang, pack in self.cat['lang'].items():
            for key in sorted(set(pack.get('when') or ()) & set(lines)):
                ids = [build.radius_inner(key)[1]] if build.radius_inner(key)[0] else key.split()
                for n in (1, 2, 3, 5, -1, -2, -5):
                    # число игры — в её единицах: сколько их в числе строки, видно по самой строке («на 0 секунд» — не то)
                    texts = [self.w.said(key, lang, {s: n * per for s in ids}) for per in (1, 10, 60, 1000)]
                    text = next((x for x in texts if x and '#' not in x and (abs(n) in numbers(x) or not numbers(x))), None)
                    if not text:
                        continue
                    mine = line(self.cat, key, [gamedata.way(self.cat, s) * n for s in ids], lang)
                    seen += 1
                    a, b = ([' '.join(re.sub(r'[-+](?=\d)', '', x or '').replace('ㅤ', ' ').split())] for x in (mine, text))
                    if a != b:
                        bad.append((lang, key, n, mine, text))
        self.assertEqual(bad[:5], [], '%d из %d' % (len(bad), seen))
        self.assertGreater(seen, 800)

    def test_the_type_of_a_line_is_one_for_all_its_tiers(self):
        """У типа строки на месте числа «N» — слова для многих, даже у ступени «1»; у самой ступени — слова её числа."""
        fam = next(f for f in self.cat['mods'].values() if f.get('lines') == ['grenade_skill_cooldown_count_+'])
        rec = lambda n: {'lines': fam['lines'], 'fmt': fam['fmt'], 'st': [(fam['stats'][0], n, n)]}       # noqa: E731
        game = craftplan.Game(self.cat, 'ru')
        self.assertEqual([game.text(rec(n)) for n in (1, 2)], ['+1 заряд использования умений гранат', '+2 заряда использования умений гранат'])
        self.assertEqual([game.shape(rec(n)) for n in (1, 2)], ['+N заряда использования умений гранат'] * 2)
        self.assertEqual([modsref.shape(game, rec(n)) for n in (1, 2)], [['+N заряда использования умений гранат']] * 2)

    def test_the_conditions_of_the_game_file(self):
        for cond, yes, no in (('#', (0, -5, 7.5), ()), ('1', (1, 1.0), (0, 2, 1.1)), ('2|#', (2, 100), (1, 0, -3)), ('#|-1', (-1, -9), (0, 1)),
                              ('2|99', (2, 99), (1, 100)), ('!0', (1, -1), (0,)), ('0.001|#', (0.5, 1), (0, -1))):
            self.assertEqual([gamedata.accepts(cond, x) for x in yes + no], [True] * len(yes) + [False] * len(no), cond)
        self.assertIsNone(gamedata.phrase_for(self.cat, 'ru', 'local_charm_slots', [None]))
        self.assertIsNone(gamedata.phrase_for(self.cat, 'ru', 'base_movement_velocity_+%', [5]))

    def test_a_negative_number_has_its_own_words(self):
        line = itemstats.game_line
        self.assertEqual(line(self.cat, 'local_charges_used_+%', -17, 'ru'), '17% уменьшение количества используемых зарядов')
        self.assertEqual(line(self.cat, APEX, 10, 'ru'), 'Враги в вашем присутствии  замедляются на 10%')
        self.assertEqual(line(self.cat, 'curse_delay_+%', 20, 'en'), '20% faster Curse Activation')
        self.assertEqual(line(self.cat, 'base_fire_damage_resistance_%', -10, 'ru'), '-10% к сопротивлению огню')
        self.assertEqual(line(self.cat, 'base_fire_damage_resistance_%', 10, 'ru'), '+10% к сопротивлению огню')

    def test_a_property_without_a_number_is_a_flag(self):
        """Число в тексте — ещё не число свойства: монета «раз в 6 секунд» есть или её нет, порога «от N» у неё не бывает."""
        for key in (VAMPIRE, CAP, IGNITE, COMBO):
            self.assertTrue(gamedata.is_flag(self.cat, key), key)
        for key in (GUARD, FIRE, SHADES):
            self.assertFalse(gamedata.is_flag(self.cat, key), key)

    def test_a_name_in_an_old_plan_is_still_that_property(self):
        """План, где свойство выбрано прежней сборкой: название — из прежнего написания, с «#» на месте числа текста."""
        for key, old in ((GUARD, 'Дарует оборону на секунды в размере от заблокированного урона'),
                         (FIRE, '1 к максимуму сопротивления огню за каждые размещенных где-либо красных камня поддержки'),
                         (GUARD, 'Дарует оборону на 4 секунды в размере от заблокированного урона')):
            d = {'id': gamedata.prop_id(self.cat, key), 'name': old[:gamedata.MAX_STAT_NAME], 'lines': [key]}
            self.assertEqual(gamedata.def_prop(self.cat, d), key, old)
        self.assertIsNone(gamedata.def_prop(self.cat, {'id': gamedata.prop_id(self.cat, GUARD), 'name': 'Моя оборона', 'lines': [GUARD]}))

    def test_every_name_the_editor_could_give_is_known(self):
        """Название из любой фразы любого свойства на каждом языке — как его пишет страница (propName: не длиннее 60 знаков) и как
        писала до 22.12.2026, когда перенос строки стоял в фразе двумя знаками «\\n»."""
        lines, seen, lost = gamedata.affix_lines(self.cat), 0, []
        for lang, pack in self.cat['lang'].items():
            for key, shapes in pack['stats'].items():
                if key not in lines:
                    continue
                sid = gamedata.prop_id(self.cat, key) or gamedata.prop_key_id(key)
                for shape in shapes:
                    for text in {shape, shape.replace('\n', '\\n')}:
                        name = re.sub(r'\s+', ' ', re.sub(r'[+#%]', ' ', text)).strip()
                        name, seen = (name[:1].upper() + name[1:])[:gamedata.MAX_STAT_NAME], seen + 1
                        if gamedata.def_prop(self.cat, {'id': sid, 'name': name, 'lines': [key]}) != key:
                            lost.append((lang, key, name))
        self.assertGreater(seen, 9000)
        self.assertEqual(lost, [])


if __name__ == '__main__':
    unittest.main()
