# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел сайта «Боссы»: строка защит удара — уклонение, блок, кувырок, у каждой свой ответ.

Уклонение и блок работают от любого попадания, кроме приёмов с красной меткой игры. Метку читает
work/site/tools/bosses/marks.py из файлов анимаций, ответы считает calc.py, карточку рисует pages.py. Проверяется разбор
файлов, чья метка, когда доказано, что её нет, правило ответов, сохранённый расчёт сайта (обещание — только доказанное) и
карточка. Правила — RULES.md там же.

Запуск: python -X utf8 -m unittest catalog.test_boss_marks"""
import contextlib
import gzip
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'work' / 'site' / 'tools' / 'bosses'
SRC = ROOT / 'work' / 'site' / 'src' / 'bosses'
EPK = 'Metadata/Effects/Spells/unblockable_marker/epk/unblockable.epk'


def load_tools():
    """marks.py (в нём calc и gamedata раздела) и pages.py. Имя gamedata есть и у программы (planner): на время загрузки её
    модуль убирается, потом он и пути поиска — как были, чтобы не задеть другие проверки того же прогона."""
    names, path = ('gamedata', 'biomes', 'calc', 'marks', 'pages'), list(sys.path)
    held = {n: sys.modules.pop(n, None) for n in names}
    sys.path.insert(0, str(TOOLS))
    try:
        import marks
        import pages
        return marks, pages
    finally:
        sys.path[:] = path
        for n in names:
            sys.modules.pop(n, None)
            if held[n] is not None:
                sys.modules[n] = held[n]


marks, pages = load_tools() if (TOOLS / 'marks.py').is_file() else (None, None)
calc = marks and marks.calc
there = unittest.skipUnless(marks, 'нет инструментов раздела «Боссы» рядом (work/site/tools)')


class Game:
    """Файлы игры для проверки: {путь: текст}."""

    def __init__(self, files):
        self.files = files
        self.text, self.has, self.where = files.__getitem__, files.__contains__, str


def body(animations, extends='Metadata/Parent', views=''):
    """Текст .ao: animations — {анимация: [события]}; событие — время метки, имя события или готовый словарь."""
    def event(e):
        if isinstance(e, dict):
            return e
        return {'type': 'StandardEventType', 'time': 1.0, 'name': e} if isinstance(e, str) else \
            {'type': 'EffectPackEventType', 'time': e, 'filename': EPK}
    rows = [{'name': n, 'events': [event(e) for e in ev]} for n, ev in animations.items()]
    return 'version 3\nextends "%s"\n\nAnimationController\n{\n%s\tanimations = \'%s\'\n}\n' % (
        extends, views, json.dumps(rows))


def skill(kind, *stats, types=('Hit',)):
    """Умение в виде calc.py: вид, типы и статы главного набора."""
    return {'id': kind, 'skill': kind, 'types': types, 'sets': [{'implicit': list(stats), 'constant': {}, 'levels': []}]}


def tables(red, read=True):
    """Таблицы игры 9.9, где есть только красные метки (red — содержимое их файла, None — файла нет)."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / 'work' / 'bestiary' / 'gamedata' / '9.9'
        folder.mkdir(parents=True)
        for name, data in (('MonsterVarieties', []), ('UnblockableMarks', red)):
            if data is not None:
                (folder / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(data).encode('utf-8')))
        T = calc.Tables('9.9', tmp, marks=read)
        T.no_red('Boss')                # файл читается при первом вопросе — пока папка есть
        return T


@there
class FileTest(unittest.TestCase):
    """Разбор файла действий .act и событий .ao."""

    ACT = '''animated_object "Metadata/Monsters/Boss.ao"
{
    movement_speed 117
    Idle = "idle_01";
    // Slam = "old_slam_01";
    Melee = "attack_01, attack_02";
        then "attack_03";
    Slam = "slam_01" subanim "Metadata/Monsters/Pet.ao" "tantrum_01";
    Roar = "@Slam";
    stance stance3
    {
        Slam = "slam_big_01" effect "Metadata/Effects/dust.ao";
    }
}
action_set monster'''

    def test_every_animation_of_an_action(self):
        """Перечисление, продолжение then, ссылка на другое действие, своя строка стойки; закомментированного нет."""
        acts = marks.parse_act(self.ACT)

        def names(action, block='common'):
            return [c for c, _things in marks.rows_of(acts, action, block)]
        self.assertEqual(names('Melee'), ['attack_01', 'attack_02', 'attack_03'])
        self.assertEqual(names('Slam'), ['slam_01'])
        self.assertEqual(names('Slam', 'stance3'), ['slam_big_01'])
        self.assertEqual(names('Roar'), ['slam_01'])
        self.assertEqual(names('Roar', 'stance3'), ['slam_big_01'])
        self.assertEqual(names('Melee', 'stance3'), ['attack_01', 'attack_02', 'attack_03'])
        self.assertEqual(marks.rows_of(acts, 'Slam', 'common'), [('slam_01', [('Metadata/Monsters/Pet.ao', 'tantrum_01')])])

    def test_events_of_the_body_its_ancestors_and_windows(self):
        """События собираются у тела и предков; отрезок view_of берёт только своё окно и без исключённых видов."""
        cut = ('\tview_of = "long_01"\n\t\tview_name = "start"\n\t\tview_end = 2000\n'
               '\tview_of = "long_01"\n\t\tview_name = "finish"\n\t\tview_begin = 2000\n'
               '\tview_of = "long_01"\n\t\tview_name = "finish_dark"\n\t\tview_begin = 2000\n'
               '\t\tview_exclude_event = "EffectPackEvent"\n')
        client = marks.Client(Game({
            'Metadata/Monsters/Boss.ao': body({'slam_01': [0.2]}, 'Metadata/Monsters/Base', cut),
            'Metadata/Monsters/Base.ao': body({'slam_01': ['contact'], 'long_01': ['contact', 3.5], 'idle_01': []})}))
        client.read(['Metadata/Monsters/Boss.ao'])
        clips = client.clips('Metadata/Monsters/Boss.ao')
        self.assertEqual((clips['slam_01']['at'], clips['slam_01']['hit']), ([0.2], True))
        self.assertEqual((clips['idle_01']['at'], clips['idle_01']['hit']), ([], False))
        self.assertEqual((clips['long_01']['at'], clips['long_01']['hit']), ([3.5], True))
        self.assertEqual((clips['start']['at'], clips['start']['hit']), ([], True))
        self.assertEqual((clips['finish']['at'], clips['finish']['hit']), ([1.5], False))
        self.assertEqual(clips['finish_dark']['at'], [])

    def test_missing_file_stops(self):
        """Файла нет в игре — стоп, а не «метки нет»."""
        with self.assertRaises(SystemExit):
            marks.Client(Game({})).read(['Metadata/Monsters/Boss.ao'])


@there
class WhoseTest(unittest.TestCase):
    """Чья метка, когда у действия своя анимация в каждой стойке."""

    @staticmethod
    def whose(kind, **blocks):
        return marks.whose(kind, {b: [('clip', {'at': [0.0] if 'метка' in w else [], 'hit': 'удар' in w}) for w in rows]
                                  for b, rows in blocks.items()})

    def test_one_stance(self):
        """Стойка одна: метка хоть у одной анимации строки — его."""
        self.assertIs(self.whose('melee', common=['удар метка']), True)
        self.assertIs(self.whose('melee', common=['удар', 'удар метка']), True)
        self.assertIs(self.whose('melee', common=['удар']), False)
        self.assertIs(self.whose('melee'), False)

    def test_the_hit_event_tells_the_stance(self):
        """Два случая 1.0.0.5: удар Божественного арбитра (вблизи) и бомба Арбитра пепла (снаряд). Метка стоит
        в другой стойке, у анимации без события удара: это другой приём того же действия."""
        self.assertIs(self.whose('melee', common=['метка'], stance2=['удар']), False)
        self.assertIs(self.whose('geometry_projectiles_spell', common=['удар'], stance3=['метка']), False)
        self.assertIs(self.whose('melee', common=['метка удар'], stance2=['нет']), True)

    def test_unclear(self):
        """Файлы не говорят — неясно: обе анимации бьют или вид, который бьёт не событием анимации."""
        self.assertIsNone(self.whose('melee', common=['удар метка'], stance2=['удар']))
        self.assertIsNone(self.whose('monster_projectile_spell', common=['удар метка'], stance3=['нет']))
        self.assertIs(self.whose('monster_projectile_spell', common=['метка'], stance3=['удар метка']), True)


@there
class KindTest(unittest.TestCase):
    """Вид удара: от него — ответ кувырка и строка «выход из …»."""

    def test_mark_is_the_same_as_the_stat(self):
        """Удар вблизи и снаряд с меткой — 'roll', как со статом «блок не берёт»; другие факты метка не меняет."""
        for kind in ('melee', 'geometry_projectiles_spell', 'monster_projectile_weapon'):
            self.assertEqual([calc.fact_of(set(), kind, mark) for mark in (False, None, True)], ['strike', 'strike', 'roll'])
            self.assertEqual(calc.fact_of({'base_cannot_be_blocked'}, kind), 'roll')
        for stat, fact in (('is_area_damage', 'area'), ('base_skill_can_be_avoided_by_dodge_roll', 'roll'),
                           ('base_skill_cannot_be_avoided_by_dodge_roll_or_blocked', 'none')):
            for mark in (False, True, None):
                self.assertEqual(calc.fact_of({stat}, 'melee', mark), fact)
        self.assertIsNone(calc.fact_of(set(), 'empty_action_spell', True))      # сама по себе метка вида не называет

    def test_strictest_piece_decides(self):
        """Удар из кусков: самый строгий факт; 'strike' — только если факт есть у каждого куска с уроном."""
        melee, ball, start = skill('melee'), skill('monster_projectile_spell'), skill('empty_action_spell')
        area = skill('geometry_attack', 'is_area_damage')
        self.assertEqual(calc.group_avoid([(melee, 'hit', False), (ball, 'hit', False)]), 'strike')
        self.assertEqual(calc.group_avoid([(melee, 'hit', False), (ball, 'hit', True)]), 'roll')
        self.assertEqual(calc.group_avoid([(start, False, True), (ball, 'hit', False)]), 'roll')
        self.assertEqual(calc.group_avoid([(melee, 'hit', True), (area, 'hit', False)]), 'area')
        self.assertEqual(calc.group_avoid([(start, 'hit', False), (ball, 'hit', False)]), 'unknown')
        self.assertEqual(calc.group_avoid([(start, 'hit', True)]), 'unknown')


@there
class ProofTest(unittest.TestCase):
    """Когда доказано, что красной вспышки у удара нет (calc.no_flash). Одной анимации без метки мало: у удара по области она
    бывает чужой."""

    WAVE = ('geometry_attack', ('is_area_damage',), ['wave_01'])
    SLAM = ('geometry_attack', ('base_cannot_be_blocked',), ['slam_01'])

    def said(self, skills, cards, marked=(), whose=None, clean=False):
        """(сходится ли счёт меток, [доказано ли у каждого удара]). skills — {умение: (вид, статы, анимации)}, cards — удары из
        умений, marked — всё помеченное у тела, whose — {умение: чья метка в его анимации}, обычно — его."""
        rows = {sid: [[c, [0.5] if c in marked else [], True] for c in clips]
                for sid, (_kind, _stats, clips) in skills.items()}
        T = tables({'monsters': {'Boss': {sid: {'own': (whose or {}).get(sid, True), 'rows': {'common': r}}
                                          for sid, r in rows.items() if any(at for _c, at, _hit in r)}},
                    'marks': {'Boss': list(marked)}, 'seen': {'Boss': [sid for sid, r in rows.items() if r]},
                    'clean': ['Boss'] if clean else []})
        cards = [[dict(skill(skills[sid][0], *skills[sid][1]), id=sid) for sid in card] for card in cards]
        even = calc.settled(T, 'Boss', cards)
        return even, [calc.no_flash(T, 'Boss', card, even) for card in cards]

    def test_a_hit_from_its_own_animation(self):
        """Удар вблизи, рывок и снаряд бьют из своей анимации: метки в ней нет — доказано, что бы ни горело рядом. Удару по
        области этого мало."""
        cards = [['Bite'], ['Wave'], ['Bite', 'Wave'], ['Bite', 'Stone']]
        for kind in ('melee', 'blade_flurry', 'shield_charge', 'monster_projectile_spell', 'monster_spark'):
            boss = {'Bite': (kind, (), ['bite_01']), 'Wave': self.WAVE, 'Stone': ('monster_projectile_spell', (), [])}
            self.assertEqual(self.said(boss, cards, marked=['roar_01']), (False, [True, False, False, False]), kind)

    def test_the_marks_of_the_body_add_up(self):
        """Каждая метка — у красного удара, и у каждого запрета блока она видна: хватает известной анимации. Лишняя метка (и на
        вещи) или запрет без метки — не доказано ничего."""
        boss = {'Slam': self.SLAM, 'Wave': self.WAVE, 'Rain': ('geometry_attack', (), []),
                'Stone': ('monster_projectile_spell', (), [])}
        cards = [['Slam'], ['Wave'], ['Rain'], ['Wave', 'Rain'], ['Stone']]
        self.assertEqual(self.said(boss, cards, marked=['slam_01']), (True, [False, True, False, True, False]))
        for marked in (['slam_01', 'roar_01'], ['slam_01', 'Ape.ao'], []):
            self.assertEqual(self.said(boss, cards, marked=marked), (False, [False] * 5), marked)
        # метка в другой стойке — чужая: красного удара к ней нет, и счёт не сходится
        self.assertEqual(self.said({'Wave': self.WAVE}, [['Wave']], marked=['wave_01'], whose={'Wave': False}),
                         (False, [False]))

    def test_a_marked_or_unclear_piece(self):
        """Помеченный кусок или кусок, про который неясно, чья метка, — не доказано у всего удара, и при сошедшемся счёте."""
        boss = {'Slam': self.SLAM, 'Bite': ('melee', (), ['bite_01'])}
        self.assertEqual(self.said(boss, [['Slam', 'Bite']], marked=['slam_01']), (True, [False]))
        self.assertEqual(self.said({'Bite': ('melee', (), ['bite_01'])}, [['Bite']], marked=['bite_01'], whose={'Bite': None}),
                         (False, [False]))
        boss = {'Slam': self.SLAM, 'Bite': ('melee', (), ['slam_01']), 'Wave': self.WAVE}
        self.assertEqual(self.said(boss, [['Slam'], ['Bite', 'Wave']], marked=['slam_01'], whose={'Bite': None}), (True, [False] * 2))

    def test_a_boss_without_a_trace_of_red(self):
        """Ни меток, ни запретов у босса нет — доказано у любого удара, и без анимации в файлах."""
        self.assertEqual(self.said({'Rain': ('geometry_attack', (), [])}, [['Rain']], clean=True)[1], [True])


@there
class DefencesTest(unittest.TestCase):
    """Три ответа: уклонение, блок, кувырок. 1 — спасает, 0 — не работает, None — в данных игры не найдено."""

    AREA, MELEE = skill('geometry_attack', 'is_area_damage'), skill('melee')
    NONE = skill('geometry_attack', 'base_skill_cannot_be_avoided_by_dodge_roll_or_blocked')

    def test_a_hit_without_the_red_mark(self):
        """Доказано, что метки нет: уклонение и блок спасают от любого попадания, по области и луча тоже (правило 0.3.0);
        кувырок — по виду удара."""
        for avoid, roll in (('strike', 1), ('roll', 1), ('area', 0), ('beam', 0), ('unknown', None)):
            self.assertEqual(calc.defences(avoid, [(self.AREA, 'hit', False)], True), [1, 1, roll], avoid)
        self.assertEqual(calc.defences('none', [(self.NONE, 'hit', False)], True), [1, 0, 0])

    def test_red_takes_both(self):
        """Красный приём — метка или стат, хоть у одного куска и хоть у запуска без урона: ни уклонения, ни блока."""
        start, stat = skill('empty_action_spell', types=('Spell',)), skill('empty_action_spell', 'base_cannot_be_blocked')
        for pieces in ([(self.AREA, 'hit', True)], [(self.AREA, 'hit', False), (start, False, True)],
                       [(self.AREA, 'hit', False), (stat, False, False)]):
            for clear in (True, False):
                self.assertEqual(calc.defences('area', pieces, clear), [0, 0, 0])
                self.assertEqual(calc.defences('roll', pieces, clear), [0, 0, 1])

    def test_not_proven_is_neither_yes_nor_no(self):
        """Метка не видна, но и доказать, что её нет, нечем — «не найдено», а кувырок отвечает как обычно."""
        self.assertEqual(calc.defences('area', [(self.AREA, 'hit', False)], False), [None, None, 0])
        self.assertEqual(calc.defences('strike', [(self.MELEE, 'hit', None)], False), [None, None, 1])
        self.assertEqual(calc.defences('none', [(self.NONE, 'hit', False)], False), [None, 0, 0])
        self.assertEqual(calc.defences('unknown', [(self.AREA, 'hit', False)], False), [None, None, None])

    def test_own_bans(self):
        """«Нельзя уклониться» снимает только уклонение и только у куска, который бьёт; прежний флаг со словом evaded —
        все три."""
        sure = skill('melee', 'global_always_hit')
        self.assertEqual(calc.defences('strike', [(sure, 'hit', False)], True), [0, 1, 1])
        self.assertEqual(calc.defences('strike', [(self.MELEE, 'hit', False), (sure, False, False)], True), [1, 1, 1])
        old = skill('melee', 'base_skill_cannot_be_avoided_by_dodge_roll_or_evaded_or_blocked')
        self.assertEqual(calc.defences('none', [(old, 'hit', False)], True), [0, 0, 0])

    def test_only_a_hit_is_evaded(self):
        """Обещание — только попаданию: тип умения Hit, а нет ни одного типа — число считается ударом. Урон во времени и
        умение без типа Hit ничего не обещают; у удара-зоны полосы нет вовсе."""
        spell, bare = skill('geometry_spell', types=('Spell',)), skill('oshabi_orb_projectile', types=())
        self.assertEqual(calc.defences('area', [(spell, 'hit', False)], True), [None, None, 0])
        self.assertEqual(calc.defences('area', [(self.AREA, 'dot', False)], True), [None, None, 0])
        self.assertEqual(calc.defences('area', [(spell, 'hit', False), (self.AREA, 'dot', False)], True), [None, None, 0])
        self.assertEqual(calc.defences('area', [(self.AREA, False, False)], True), [None, None, 0])
        self.assertEqual(calc.defences('strike', [(bare, 'hit', False)], True), [1, 1, 1])
        self.assertEqual(calc.defences('strike', [(bare, True, False)], True), [None, None, 1])
        self.assertIsNone(calc.defences('ground', [(self.AREA, 'dot', False)], True))


@there
class NewVersionTest(unittest.TestCase):
    """Список получается из файлов игры: другие файлы — другой список, правок в коде не нужно."""

    ACT = 'animated_object "B.ao"\n{\n Bite = "bite_01";\n Melee = "attack_01";\n ChargeStart = "run_01"; ChargeEnd = "ram_01";\n}'
    SKILLS = [('SomeBite', 'melee', 'Bite'), ('SomeAttack', 'melee', None), ('SomeAlt', 'melee', 'NotInFile'),
              ('SomeRam', 'shield_charge', None), ('SomeStone', 'monster_projectile_spell', None)]

    def list_of(self, **clips):
        base = {'bite_01': ['contact'], 'attack_01': ['contact'], 'run_01': [], 'ram_01': ['contact']}
        client = marks.Client(Game({'B.act': self.ACT, 'B.ao': body({n: base[n] + clips.get(n, []) for n in base})}))
        found, seen, _things = marks.collect(client, {'Boss': ('B.act', 'B.ao')}, lambda mid: self.SKILLS)
        self.seen = seen['Boss']
        return {sid: r['own'] for sid, r in found['Boss'].items()}

    def test_list_follows_the_files(self):
        self.assertEqual(self.list_of(), {})
        self.assertEqual(self.list_of(bite_01=[0.1]), {'SomeBite': True})
        # обычная атака без своего действия (или его нет в файле) — действие Melee; рывок — его три действия
        self.assertEqual(self.list_of(attack_01=[0.0]), {'SomeAttack': True, 'SomeAlt': True})
        self.assertEqual(self.list_of(ram_01=[0.0]), {'SomeRam': True})

    def test_known_animation(self):
        """Про кого известно, что метки нет: анимация каждой строки действия — среди событий тела. Снаряда без действия
        там нет, и анимации, про которую тело молчит, — тоже."""
        self.list_of()
        self.assertEqual(self.seen, {'SomeBite', 'SomeAttack', 'SomeAlt', 'SomeRam'})
        client = marks.Client(Game({'B.act': self.ACT, 'B.ao': body({'bite_01': [], 'run_01': []})}))
        _found, seen, _things = marks.collect(client, {'Boss': ('B.act', 'B.ao')}, lambda mid: self.SKILLS)
        self.assertEqual(seen['Boss'], {'SomeBite'})

    def test_looks_of_one_body(self):
        """Тел у монстра несколько — облики (лоза Сгнившего друида): события анимаций у всех одни и те же — годится любое; у одного
        другие — стоп, а не первое попавшееся."""
        same, red = body({'bite_01': ['contact']}), body({'bite_01': ['contact', 0.5]})
        client = marks.Client(Game({'B1.ao': same, 'B2.ao': same, 'Red.ao': red}))
        self.assertEqual(marks.body_of(client, 'Boss', ['B.act'], ['B1.ao', 'B2.ao']), ('B.act', 'B1.ao'))
        self.assertEqual(marks.body_of(client, 'Boss', ['B.act'], ['B1.ao']), ('B.act', 'B1.ao'))
        for acts, bodies in ((['B.act'], ['B1.ao', 'Red.ao']), (['B.act'], []), ([], ['B1.ao']), (['B.act', 'C.act'], ['B1.ao'])):
            with self.assertRaisesRegex(SystemExit, '^Boss: '):
                marks.body_of(client, 'Boss', acts, bodies)

    def test_no_trace_of_red(self):
        """Босс без следа красных приёмов: ни метки на теле, даже в анимации, которую не играет ни одно умение, ни метки на
        вещи, ни стата у умений."""
        put = {'type': 'AttachedAnimatedObjectEventType', 'time': 1.5, 'filename': 'Ape.ao', 'animation': 'ape_idle'}

        def clean(stats=(), ape=(), **clips):
            files = {'B.act': self.ACT, 'Ape.ao': body({'ape_slam': list(ape), 'ape_idle': []}),
                     'B.ao': body({'bite_01': ['contact', put], **clips})}
            client = marks.Client(Game(files))
            client.read(['B.act', 'B.ao'])
            red = marks.marked(client, {'Boss': ('B.act', 'B.ao')})
            return red['Boss'], marks.clean(red, lambda mid: [{'is_area_damage'}, set(stats)])
        self.assertEqual(clean(), ([], ['Boss']))
        self.assertEqual(clean(other_01=[2.0]), (['other_01'], []))
        self.assertEqual(clean(ape=[2.0]), (['Ape.ao'], []))
        self.assertEqual(clean(stats=['base_cannot_be_blocked']), ([], []))

    @staticmethod
    def triggers(*rows):
        """Файл таблицы запусков: число строк, строки по 20 байт (номер, ссылка, прочее), конец."""
        body = b''.join(n.to_bytes(4, 'little') + (b'\xfe' * 8 if ref is None else ref.to_bytes(8, 'little')) + bytes(8)
                        for n, ref in rows)
        return len(rows).to_bytes(4, 'little') + body + b'\xbb' * 8

    def test_launch_table(self):
        """Кто кого пускает — из файла игры; столбец ссылок не тот, что в выгрузке таблиц, — стоп."""
        raw = self.triggers((3, None), (1144, 8653), (1449, 0))
        self.assertEqual(marks.launch_table(raw, [None, 8653, 0]), {1144: 8653, 1449: 0})
        for seen in ([None, 8653, 1], [None, 8653]):
            with self.assertRaises(SystemExit):
                marks.launch_table(raw, seen)
        with self.assertRaises(SystemExit):
            marks.launch_table(self.triggers((3, None), (3, 8653)), [None, 8653])

    def test_mark_goes_with_the_launch(self):
        """Снаряд вылетает из анимации того, кто его пускает: метка запуска — и его, по цепочке тоже (1.0.0.5: Кабала)."""
        def after(launch, **own):
            found = {'Boss': {sid: {'own': w, 'action': sid} for sid, w in own.items()}}
            marks.by_launch(found, {'Boss': set()}, [('Boss', a, b) for a, b in launch])
            return {sid: (r['own'], r.get('by')) for sid, r in found['Boss'].items()}
        self.assertEqual(after([('Spin', 'Ball')], Spin=True), {'Spin': (True, None), 'Ball': (True, 'Spin')})
        self.assertEqual(after([('Spin', 'Ball')], Spin=False), {'Spin': (False, None)})
        self.assertEqual(after([('Spin', 'Ball')], Spin=None, Ball=False), {'Spin': (None, None), 'Ball': (None, 'Spin')})
        self.assertEqual(after([('Spin', 'Ball')], Spin=None, Ball=True), {'Spin': (None, None), 'Ball': (True, None)})
        self.assertEqual(after([('A', 'B'), ('C', 'B'), ('B', 'D')], A=True, C=None)['D'], (True, 'B'))
        seen = {'Boss': {'A'}}
        marks.by_launch({'Boss': {}}, seen, [('Boss', 'A', 'B'), ('Boss', 'B', 'D'), ('Boss', 'C', 'E')])
        self.assertEqual(seen, {'Boss': {'A', 'B', 'D'}})       # известна анимация запуска — известна и пущенного

    def test_mark_on_a_thing_is_shown_not_counted(self):
        """Метка на вещи, которую ведёт анимация (облик гориллы у Итзары), в расчёт не идёт, но названа со временем."""
        put = {'type': 'AttachedAnimatedObjectEventType', 'time': 1.5, 'filename': 'Ape.ao', 'animation': 'ape_slam'}
        client = marks.Client(Game({'B.act': self.ACT, 'Ape.ao': body({'ape_slam': [2.0], 'ape_idle': []}),
                                    'B.ao': body({'bite_01': ['contact', put]})}))
        found, _seen, things = marks.collect(client, {'Boss': ('B.act', 'B.ao')}, lambda mid: self.SKILLS)
        self.assertEqual(found, {'Boss': {}})
        self.assertEqual(marks.on_things(client, things), [('Boss', 'SomeBite', 'bite_01', 3.5, 'Ape.ao')])

    def test_no_table_stops_the_calc(self):
        """Меток версии нет или они прежнего вида — расчёт останавливается и называет команду; --no-marks — только для
        пробы, и тогда про уклонение и блок не доказано ничего."""
        both = {'common': [['a_01', [0.5], True]], 'stance2': [['a_02', [], True]]}
        red = {'monsters': {'Boss': {'A': {'own': None, 'rows': both},
                                     'D': {'own': True, 'rows': {'common': [['d_01', [0.1], False]]}}}, 'Calm': {}},
               'marks': {'Boss': ['a_01', 'd_01', 'lost_01'], 'Calm': []}, 'seen': {'Boss': ['A', 'C', 'D'], 'Calm': []},
               'clean': ['Calm']}
        T = tables(red)
        self.assertEqual([T.mark('Boss', x) for x in 'ABCD'], [None, False, False, True])
        self.assertEqual([T.shown('Boss', x) for x in 'ABCD'], [False, False, True, False])
        self.assertEqual([T.red_clips('Boss', x) for x in 'ABCD'], [{'a_01'}, set(), set(), {'d_01'}])
        self.assertEqual((T.red_clips('Boss'), T.red_clips('Calm')), ({'a_01', 'd_01', 'lost_01'}, set()))
        self.assertEqual((T.no_red('Boss'), T.no_red('Calm')), (False, True))
        with self.assertRaisesRegex(SystemExit, 'marks.py'):
            T.mark('NewBoss', 'A')
        for old in (None, *({k: v for k, v in red.items() if k != gone} for gone in ('marks', 'seen', 'clean'))):
            with self.assertRaisesRegex(SystemExit, 'marks.py .*--version 9.9'):
                tables(old)
        blind = tables(None, read=False)
        self.assertEqual((blind.mark('Boss', 'A'), blind.shown('Boss', 'A'), blind.no_red('Boss'), blind.red_clips('Boss')),
                         (False, False, False, set()))
        with self.assertRaisesRegex(SystemExit, '--out'):
            calc.main([str(ROOT), '--version', '9.9', '--no-marks'])


VERSION = (SRC / 'current.txt').read_text(encoding='utf-8').strip() if (SRC / 'current.txt').is_file() else None


@there
@unittest.skipUnless(VERSION and (ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION).is_dir(),
                     'нет таблиц игры рядом (work/bestiary/gamedata)')
class SavedCalcTest(unittest.TestCase):
    """Сохранённый расчёт сайта: каждое «спасает» и «не работает» доказано файлами игры."""

    @classmethod
    def setUpClass(cls):
        saved = json.loads((SRC / ('calc-%s.json' % VERSION)).read_text(encoding='utf-8'))['bosses']
        cls.bosses = saved
        cls.saved = {(slug, a['key']): a for slug, b in saved.items() for a in b['attacks'] + b['others']}
        cls.tables = calc.Tables(VERSION, ROOT)

    def forms(self, slug, a):
        """[(монстр, его куски этого удара)] — у каждой формы босса, в бою которой удар есть."""
        index, out = self.tables.effect_by_id(), []
        for mid in self.bosses[slug]['ids']:
            own = set((self.tables.variety(mid) or {}).get('GrantedEffects') or ())
            out.append((mid, [p for p in a['pieces'] if index[p] in own]))
        return [(mid, mine) for mid, mine in out if mine]

    def test_every_answer_is_proven(self):
        """«Спасает» — у каждой формы босса доказано, что метки нет; «не работает» — есть метка, стат или свой запрет; красный
        приём — всегда «не работает»."""
        T, wrong, index = self.tables, [], self.tables.effect_by_id()
        for (slug, key), a in self.saved.items():
            if not a.get('def'):
                continue
            forms = self.forms(slug, a)
            keys = set().union(*(calc.set_keys(T.effect(index[p])) for p in a['pieces']))
            red = 'base_cannot_be_blocked' in keys or any(T.mark(mid, p) for mid, mine in forms for p in mine)
            clear = all(T.no_red(mid) or any(T.shown(mid, p) for p in mine) and all(T.mark(mid, p) is False for p in mine)
                        for mid, mine in forms)
            for said, ban in zip(a['def'], ({calc.ALWAYS_HIT, calc.NO_EVADE}, calc.NONE_FLAGS)):
                if (red and said != 0) or (said == 1 and not clear) or (said == 0 and not (red or keys & ban)):
                    wrong.append((slug, key, a['def'], red, clear))
        self.assertEqual(wrong, [])

    def test_proof_on_hits_known_to_be_red(self):
        """Проба доказательства там, где ответ известен: у удара, которому блок запретил стат, стат прячется — обещать уклонение
        и блок расчёт не должен. На 1.0.0.5 обещает у 8 из 276; больше 5 % — доказательству верить нельзя."""
        T, index, plain = calc.Tables(VERSION, ROOT), self.tables.effect_by_id(), calc.set_keys
        manual = json.loads((SRC / 'manual.json').read_text(encoding='utf-8'))
        rows = {r['key']: r for r in calc.boss_list(T, manual, calc.program_languages(ROOT), ROOT)}

        def no_red(mid):                # без спрятанного стата и тело могло бы стать «чистым»
            own = [T.effect(e) for e in T.variety(mid)['GrantedEffects'] or () if e is not None]
            return not T.red_clips(mid) and not any(calc.NO_BLOCK in calc.set_keys(x) for x in own)

        known, wrong = 0, []
        for (slug, key), a in self.saved.items():
            if not a.get('def') or not any(calc.NO_BLOCK in plain(T.effect(index[p])) for p in a['pieces']):
                continue
            known += 1
            with mock.patch.object(T, 'no_red', no_red), mock.patch.object(
                    calc, 'set_keys', lambda x: plain(x) - {calc.NO_BLOCK} if x['id'] in a['pieces'] else plain(x)):
                attacks, _others, doubtful, _count = calc.attacks_of(T, rows[self.bosses[slug]['key']], manual)
            if 1 in next(x for x in attacks + doubtful if x['key'] == key)['def'][:2]:
                wrong.append((slug, key))
        self.assertGreater(known, 100)
        self.assertLess(len(wrong), known * 0.05, wrong)

    def test_no_card_without_an_answer(self):
        """Поле есть у каждого удара, пустое — только у урона во времени; кувырок следует виду удара."""
        for k, a in self.saved.items():
            self.assertEqual('def' in a, 'avoid' in a, k)
            if 'avoid' in a:
                self.assertEqual(a['def'] is None, a['avoid'] == 'ground' or 'measured' in a, k)
                if a['def']:
                    self.assertEqual(a['def'][2], {'strike': 1, 'roll': 1, 'unknown': None}.get(a['avoid'], 0), k)

    def test_saved_calc_is_fresh(self):
        """Строка защит сохранённого расчёта — та, что выходит из таблиц и меток сейчас (удары, которые есть в обоих)."""
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            calc.main([str(ROOT), '--version', VERSION, '--out', str(Path(tmp) / 'calc.json')])
            now = json.loads((Path(tmp) / 'calc.json').read_text(encoding='utf-8'))['bosses']
        now = {(slug, a['key']): (a.get('avoid'), a.get('def')) for slug, b in now.items() for a in b['attacks'] + b['others']}
        both = set(now) & set(self.saved)
        self.assertGreater(len(both), 1000)
        self.assertEqual({k: now[k] for k in both}, {k: (self.saved[k].get('avoid'), self.saved[k].get('def')) for k in both},
                         'пересчитать: python -X utf8 work/site/tools/bosses/calc.py .')

    @unittest.skipUnless(VERSION in ('1.0.0.5', '1.0.1.2.2'), 'список — для 1.0.0.5 и 1.0.1.2.2')
    def test_known_hits(self):
        """1.0.0.5, проверено по анимациям 22.12.2026. В 1.0.1.2.2 ответы у всех 1912 прежних ударов те же (24.12.2026)."""
        red = (('viper-napuatzi', 'serpent-strike'), ('viper-napuatzi-map', 'serpent-strike'), ('morwyn', 'serpent-strike'),
               ('torvian', 'twin-axe'), ('brakkus', 'twin-axe'), ('ursea', 'melee-at-animation-speed'),
               ('margot', 'melee-at-animation-speed'), ('xesht', 'flick-projectile'),
               ('precursor-extractor', 'lightning-cyclone'))
        known = {k: ('roll', [0, 0, 1]) for k in red}                           # метка есть, стата нет: только кувырок
        known.update({k: ('strike', [1, 1, 1]) for k in (                       # метка рядом — другого приёма
            ('arbiter-of-ash', 'wing-bomb-mega'), ('arbiter-of-divinity', 'ao-d-p-sucker-punch-emerge'),
            ('ytzara', 'flurry'), ('brambleghast', 'orb-projectile'))})         # и снаряд умения без единого типа
        known.update({('bloated-miller', 'melee-trample-combo'): ('area', [1, 1, 0]),        # по области, метки нет
                      ('bloated-miller', 'charge'): ('area', [0, 0, 0]),                      # по области, красный
                      ('bloated-miller', 'combo'): ('area', [None, None, 0]),                 # анимации в файлах нет
                      ('asala', 'upward-arrows'): ('strike', [None, None, 1]),                # похож на помеченный
                      ('ytzara', 'slash'): ('area', [None, None, 0]),                         # метка на облике гориллы
                      ('asinia', 'cone'): ('roll', [None, None, 1]),                          # известна анимация, но чужая
                      ('kabala', 'spell-nova'): ('area', [0, 0, 0]),                          # взрыв клинков: сами они не ранят
                      ('manassa', 'spell-nova'): ('area', [0, 0, 0]),
                      ('torvian', 'axe'): ('none', [1, 0, 0]),                                # запрет кувырка и блока
                      ('jamanra', 'ball'): ('beam', [1, 1, 0])})
        self.assertEqual({k: (self.saved[k]['avoid'], self.saved[k]['def']) for k in known}, known)


@there
@unittest.skipUnless(VERSION, 'нет расчёта раздела')
class CardTest(unittest.TestCase):
    """Карточка сайта: все три защиты на своих местах, ответ — из расчёта."""

    CLASS = {'on': 1, 'off': 0, 'ask': None}

    @classmethod
    def setUpClass(cls):
        codes = sorted(p.stem for p in (ROOT / 'planner' / 'lang').glob('*.json') if p.stem != 'raw')
        cls.sec = pages.Section(ROOT, [{'code': c, 'dir': c + '/', 'name': c} for c in codes])

    def card(self, code, slug, a):
        html = self.sec.card(code, self.sec.bosses[slug], a, 'x', None, [], a.get('avoid'), None, 3)
        strip = re.findall(r'<li class="(\w+)" title="([^"]+)">.*?<span aria-hidden="true">([^<]+)</span>', html)
        return strip, re.search(r'<p class="hc-yes( unknown)?">', html), len(re.findall(r' class="hc-(?!cd|tys|ty)[a-z]+[" ]', html))

    def test_the_strip_says_what_the_calculation_says(self):
        """Каждый удар: значки — ответы расчёта по порядку; ни одного ответа — слова «не найдено»; мест всегда поровну."""
        places = set()
        for slug, b in self.sec.bosses.items():
            for a in b['attacks'] + b['others']:
                strip, yes, n = self.card('ru', slug, a)
                places.add(n)
                want = a.get('def') if any(x is not None for x in a.get('def') or ()) else []
                self.assertEqual([self.CLASS[c] for c, _t, _w in strip], want, (slug, a['key']))
                self.assertEqual(bool(yes and yes.group(1)), a.get('avoid') == 'unknown' and not want, (slug, a['key']))
        self.assertEqual(len(places), 1, places)

    def test_words_of_every_language(self):
        """«Спасает», «не работает» и «не найдено» — разные слова; у «не найдено» защита — вопросом."""
        slug, b = next((s, b) for s, b in self.sec.bosses.items() if b['attacks'])
        for code in self.sec.words:
            said = {}
            for x in (1, 0, None):
                strip, _yes, _n = self.card(code, slug, dict(b['attacks'][0], avoid='area', **{'def': [x] * 2 + [0]}))
                self.assertEqual(len(strip), 3)
                said[x] = strip[0]
            (_c1, yes, name), (_c0, no, plain), (_c, ask, question) = said[1], said[0], said[None]
            self.assertEqual(name, plain, code)
            self.assertEqual(len({yes, no, ask}), 3, code)
            self.assertTrue(name in question and question != name and re.search('[?？]', question), (code, question))
            self.assertNotIn('{', ''.join(yes + no + ask + question), code)

    def test_old_calc_stops(self):
        """Расчёт прежнего вида, без ответов, — стоп, а не страницы без строки защит."""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'work' / 'site' / 'src' / 'bosses'
            src.mkdir(parents=True)
            (src / 'current.txt').write_text('9.9', encoding='utf-8')
            old = {'head': {}, 'bosses': {'b': {'attacks': [{'key': 'a', 'avoid': 'area'}], 'others': []}}}
            (src / 'calc-9.9.json').write_text(json.dumps(old), encoding='utf-8')
            with self.assertRaisesRegex(SystemExit, 'calc.py'):
                pages.Section(tmp, [])


if __name__ == '__main__':
    unittest.main()
