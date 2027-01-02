# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Картинки боссов из моделей игры (catalog/boss_pics.py, boss_model.py, game_files.py): правила разбора на сделанных
вручную байтах и разбор настоящих боссов из установленной игры (нет игры, библиотеки Oodle или таблиц клиента — пропуск).

Запуск: python -X utf8 -m unittest catalog.test_boss_pics"""
import json
import struct
import sys
import tempfile
import types
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import boss_model  # noqa: E402
import boss_pics  # noqa: E402
import game_files  # noqa: E402

ACT = '''animated_object "Metadata/Monsters/X/X.ao"
{
	// Idle = "commented_out";
	Idle = "spear_idle_01, spear_idle_02" subanim_continue "Metadata/Monsters/X/Spear.ao" "idle_close_01" append_anim "idle_add";
	Melee = "spear_attack_01";
	stance stance2
	{
		Idle = "temp_emerge_idle_01";
	}
	stance stance3
	{
		Idle = "caster_idle_01";
		stance stance4
		{
			Idle = "deep_idle";
		}
	}
}
'''


def bone_bytes(sib, child, m, name, flags=True):
    head = struct.pack('<BB16f', sib, child, *m.ravel()) + bytes([len(name)])
    return head + (b'\0' if flags else b'') + name.encode('ascii')


class ActTest(unittest.TestCase):
    def test_idle_of_the_fight(self):
        """Стойка в бою — Idle общего блока (первая из списка), держимые вещи — их анимация (subanim), добавочный слой —
        append_anim; стойки до боя и особые (блоки stance), строки комментариев — не в счёт."""
        idle, subs, add = boss_pics.act_idle(ACT)
        self.assertEqual(idle, 'spear_idle_01')
        self.assertEqual(subs, {'metadata/monsters/x/spear.ao': 'idle_close_01'})
        self.assertEqual(add, 'idle_add')

    def test_no_idle(self):
        self.assertEqual(boss_pics.act_idle('animated_object "a"\n{\n\tstance stance2\n\t{\n\t\tIdle = "x";\n\t}\n}\n'),
                         (None, {}, None))
        self.assertEqual(boss_pics.act_idle('animated_object "a"\n{\n\tIdle = "@Run";\n}\n')[0], None)

    def test_all_idles_of_the_line(self):
        """Стоек в строке бывает несколько (Ануб): по порядку, без ссылок на другие строки и без блоков stance."""
        act = 'animated_object "a"\n{\n\tIdle = "burrow_idle_01, idle_01,@Run,tail_idle_01";\n\tstance s\n\t{\n\t\tIdle = "x";\n\t}\n}\n'
        self.assertEqual(boss_pics.act_idles(act), ['burrow_idle_01', 'idle_01', 'tail_idle_01'])
        self.assertEqual(boss_pics.act_idles('animated_object "a"\n{\n\tRun = "run_01";\n}\n'), [])

    def test_next_idle_when_the_first_is_under_the_ground(self):
        """Первая стойка вся под землёй — берётся следующая из той же строки; под землёй все — первая (и отказ, как раньше)."""
        def at(z):
            return [{'pos': np.array([[0, 0, z], [1, 0, z], [0, 1, z]], float), 'faces': np.array([[0, 1, 2]])}]
        depth, real = {None: 300, 'b': 250, 'c': -80}, boss_pics._assemble
        try:
            boss_pics._assemble = lambda files, tables, variety, log, stand, holds=(): (at(depth[stand]), None, stand or 'a', [])
            files = TextFiles({'x.act': 'animated_object "a"\n{\n\tIdle = "a,b,c";\n}\n'})
            self.assertEqual(boss_pics.assemble(files, None, {'ACTFiles': ['x.act']})[2], 'c')
            depth['c'] = 90
            self.assertEqual(boss_pics.assemble(files, None, {'ACTFiles': ['x.act']})[2], 'a')
            depth[None] = -5
            self.assertEqual(boss_pics.assemble(files, None, {'ACTFiles': ['no.act']})[2], 'a')
        finally:
            boss_pics._assemble = real


class BundleTest(unittest.TestCase):
    """Чтение файла из пакета игры: распаковываются только блоки, где он лежит."""

    def files(self, data, gran, folder):
        """Файлы игры с одним пакетом п: «сжатый» блок — те же байты задом наперёд."""
        blocks = [data[i:i + gran][::-1] for i in range(0, len(data), gran)]
        head = struct.pack('<III', len(data), 0, 48 + 4 * len(blocks)) + struct.pack('<IIQQII', 0, 0, len(data), 0, len(blocks), gran) + bytes(16)
        (Path(folder) / 'п.bundle.bin').write_bytes(head + struct.pack('<%dI' % len(blocks), *map(len, blocks)) + b''.join(blocks))
        f, self.read = game_files.Files.__new__(game_files.Files), []

        def block(part, size):
            self.read.append(size)
            return part[::-1]
        f.dir, f.oodle, f.cache, f.heads = Path(folder), types.SimpleNamespace(block=block), OrderedDict(), {}
        return f

    def test_only_the_needed_blocks(self):
        """Кусок через край блоков собирается из них, последний блок короче; соседний файл того же блока — без новой распаковки."""
        data = bytes(range(256)) * 4 + b'end'
        with tempfile.TemporaryDirectory() as d:
            f = self.files(data, 100, d)
            self.assertEqual(f._part('п', 250, 120), data[250:370])
            self.assertEqual(self.read, [100, 100])
            self.assertEqual(f._part('п', 210, 30), data[210:240])
            self.assertEqual(self.read, [100, 100])
            self.assertEqual(f._part('п', 1000, 27), data[1000:])
            self.assertEqual(self.read[2:], [27])
            for o, s in ((0, 1027), (99, 2), (100, 100), (1020, 50), (1027, 5), (5, 0)):
                self.assertEqual(f._part('п', o, s), data[o:o + s], (o, s))

    def test_keeps_the_edge_blocks_only(self):
        """Держатся крайние блоки запроса, и не больше KEEP: большая текстура не вытесняет мелкие файлы."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(game_files, 'KEEP', 3):
            f = self.files(bytes(1000), 100, d)
            f._part('п', 0, 1000)
            self.assertEqual(list(f.cache), [('п', 0), ('п', 9)])
            for i in (3, 4, 0, 5):
                f._part('п', i * 100, 10)
            self.assertEqual(list(f.cache), [('п', 4), ('п', 0), ('п', 5)])


class FormatTest(unittest.TestCase):
    def test_vertex_layout(self):
        """Вершина по битам формата: 0x3C и старая (версия 1) — 32 байта, неподвижная 0x38 — 24, лишние 0x01 / 0x02 /
        0x40 — по 4 байта после весов; неизвестный бит — отказ, а не догадка."""
        self.assertEqual(boss_model.layout(0x3C), ({'normal': 12, 'tangent': 16, 'uv': 20, 'bones': 24, 'weights': 28}, 32))
        self.assertEqual(boss_model.layout(boss_model.OLD_VERTEX)[1], 32)
        self.assertEqual(boss_model.layout(0x38)[1], 24)
        self.assertEqual(boss_model.layout(0x7D)[0]['uv'], 20)
        self.assertEqual(boss_model.layout(0x27E)[1], 40)
        with self.assertRaises(ValueError):
            boss_model.layout(0x1000)

    def test_two_levels_of_detail(self):
        """DOLm с двумя уровнями детализации: счётчики треугольников и вершин — на каждый уровень, берётся первый."""
        verts = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], '<f4')
        vb = np.zeros((3, 24), np.uint8)
        vb[:, :12] = verts.view(np.uint8).reshape(3, 12)
        data = (b'DOLm' + struct.pack('<HBHI', 2, 2, 1, 0x38) + struct.pack('<IIII', 1, 3, 1, 3)
                + struct.pack('<II', 0, 3) + struct.pack('<3H', 0, 1, 2) + vb.tobytes() + b'LOD1')
        m = boss_model.geometry(data, 0, [0, 0, 0, 1, 1, 0], 'x')
        self.assertEqual(m['tri'].tolist(), [[0, 1, 2]])
        self.assertEqual(m['pos'].tolist(), verts.tolist())
        self.assertEqual(m['ranges'], [(0, 3)])

    def test_skeleton_versions(self):
        """Кость .ast: у версии 7 нет байта флагов перед именем, у 9, 11 и 12 — есть; родители — по ссылкам сын / брат."""
        eye = np.eye(4)
        for ver, flags in ((7, False), (9, True), (12, True)):
            body = (bytes([ver, 3, 0, 0, 0, 0, 0, 0]) + bone_bytes(0xFF, 1, eye, 'root', flags)
                    + bone_bytes(2, 0xFF, eye, 'L_hand', flags) + bone_bytes(0xFF, 0xFF, eye, 'R_hand', flags))
            r = boss_model.ast_bones(body)
            self.assertEqual([b['name'] for b in r['bones']], ['root', 'L_hand', 'R_hand'], ver)
            self.assertEqual(r['end'], len(body))
            self.assertEqual(boss_model.ast_parents(r['bones']), [-1, 0, 0])

    def test_old_fixed_mesh(self):
        """Старая неподвижная сетка (.fmt 8): начало индексов находится, вершины — в рамке, материал — из имён в конце."""
        pos = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 5]], '<f4')
        vb = np.zeros((4, 24), np.uint8)
        vb[:, :12] = pos.view(np.uint8).reshape(4, 12)
        vb[:, 20:24] = np.array([[0, 0], [1, 0], [0, 1], [1, 1]], '<f2').view(np.uint8).reshape(4, 4)
        head = bytes([8]) + struct.pack('<IIH', 2, 4, 1) + b'\0' * 4 + struct.pack('<6f', 0, 10, 0, 10, 0, 5)
        tail = 'CannonShape\0Art/X/Cannonc.mat\0'.encode('utf-16-le')
        data = head + struct.pack('<4I', 0, 0, 12, 0) + struct.pack('<6H', 0, 1, 2, 1, 3, 2) + vb.tobytes() + tail
        m = boss_model.fmt_mesh(data, 'x.fmt')
        self.assertEqual(m['tri'].tolist(), [[0, 1, 2], [1, 3, 2]])
        self.assertEqual(m['pos'].tolist(), pos.tolist())
        self.assertEqual(m['uv'].tolist(), [[0, 0], [1, 0], [0, 1], [1, 1]])
        self.assertEqual(m['mats'], ['Art/X/Cannonc.mat'])
        with self.assertRaises(ValueError):
            boss_model.fmt_mesh(bytes([8]) + struct.pack('<IIH', 2, 4, 2) + data[11:], 'two.fmt')

    def test_old_fixed_mesh_of_parts(self):
        """Старая сетка из двух частей (.fmt 4, лучи Бейры): границы, имена и материалы — из записей по три числа за рамкой;
        записи, в которых треугольники идут не подряд, — отказ."""
        pos = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 5]], '<f4')
        vb = np.zeros((4, 24), np.uint8)
        vb[:, :12] = pos.view(np.uint8).reshape(4, 12)
        text = 'rayShape1\0Art/X/Rays.mat\0rayShape2\0'
        names, mat = [0, text.index('rayShape2')], text.index('Art')

        def file(first):
            rows = b''.join(struct.pack('<III', n, mat, t) for n, t in zip(names, first))
            return (bytes([4]) + struct.pack('<IIH', 2, 4, 2) + b'\0' * 4 + struct.pack('<6f', 0, 10, 0, 10, 0, 5) + rows + struct.pack('<6H', 0, 1, 2, 1, 3, 2)
                    + vb.tobytes() + struct.pack('<I', len(text)) + text.encode('utf-16-le'))
        m = boss_model.fmt_old(file([0, 1]), 'rays.fmt')
        self.assertEqual(m['tri'].tolist(), [[0, 1, 2], [1, 3, 2]])
        self.assertEqual(m['ranges'], [(0, 3), (3, 3)])
        self.assertEqual(m['names'], ['rayShape1', 'rayShape2'])
        self.assertEqual(m['mats'], ['Art/X/Rays.mat'] * 2)
        for first in ([1, 0], [0, 2], [0, 0]):
            with self.assertRaises(ValueError):
                boss_model.fmt_old(file(first), 'rays.fmt')


class MovedTest(unittest.TestCase):
    """Вещь на кости со своим сдвигом, поворотом и размером (attached_object_translation, _rotation, _scale)."""
    def test_read_with_what_is_inherited(self):
        texts = {'M/Base.ao': 'version 3\nAttachedAnimatedObject\n{\n\tattached_object = "hip M/Skirt.ao"\n}\n',
                 'M/Own.ao': 'version 3\nextends "M/Base"\nAttachedAnimatedObject\n{\n\tattached_object = "spike M/Ice.ao"\n\t\tattached_object_translation = "0 269.6 0"\n'
                             '\t\tattached_object_rotation = "-0 -1.570796 0"\n\tattached_object = "<root> M/Base2.ao"\n\t\tattached_object_rotation = "ignore"\n}\n'}

        class Files:
            def text(self, path):
                return texts[path]
        info = boss_model.Reader(Files()).ao_info('M/Own.ao')
        self.assertEqual(info['attach'], [('hip', 'M/Skirt.ao'), ('spike', 'M/Ice.ao'), ('<root>', 'M/Base2.ao')])
        self.assertEqual([x is None for x in info['moved']], [True, False, True])
        bone = np.array([[1.0, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, -269.6, 1]])      # лежачая кость над полом
        tip = np.array([0.0, 0.0, -400.0, 1.0]) @ info['moved'][1] @ bone                         # верх шипа, смоделированного стоя
        np.testing.assert_allclose(tip, [0.0, 0.0, -400.0, 1.0], atol=1e-3)

    def test_order_and_size(self):
        """Сначала размер, потом вокруг z, x, y, сдвиг — последним."""
        half = np.pi / 2
        self.assertIsNone(boss_model.moved())
        m = boss_model.moved((1.0, 2.0, 3.0), (0.0, half, half), (2.0, 2.0, 2.0))
        np.testing.assert_allclose(np.array([1.0, 0, 0, 1]) @ m, [1.0, 2.0, 5.0, 1.0], atol=1e-9)      # x → y → z


class ShapeMaterialTest(unittest.TestCase):
    def test_shape_names_and_overrides(self):
        """Имена частей сетки — таблица после вершин (длины u32 + имена UTF-16, за ней — ещё таблица); .ao подменяет
        материал части по её имени (свои подмены — поверх унаследованных)."""
        names = ['headShape', 'spineShape']
        table = struct.pack('<I', 0) + struct.pack('<2I', *(2 * len(n) for n in names)) + ''.join(names).encode('utf-16-le')
        data = bytes(range(256)) * 4 + table + struct.pack('<8I', 4, 0, 0, 0, 0, 0, 0, 0)
        self.assertEqual(boss_model.shape_names(data, 2), names)
        self.assertEqual(boss_model.shape_names(bytes(range(256)) * 4, 2), [])

        class Files:
            texts = {'M/Base.ao': 'version 3\nclient\n{\n\tSkinMesh\n\t{\n\t\tskin = "A/Body.sm"\n'
                                   '\t\t\theadShape = "A/Base.mat:0"\n\t}\n}\n',
                     'M/Variant.ao': 'version 3\nextends "M/Base"\nclient\n{\n\tSkinMesh\n\t{\n'
                                      '\t\t\tspineShape = "A/Sulphite.mat:0 1"\n\t\t\tknee_L|blade|bladeShape = "A/Blade.mat:0"\n\t}\n}\n'}

            def text(self, path):
                return self.texts[path]
        info = boss_model.Reader(Files()).ao_info('M/Variant.ao')
        self.assertEqual(info['skins'], ['A/Body.sm'])
        self.assertEqual(info['shape_mats'], {'headShape': 'A/Base.mat', 'spineShape': 'A/Sulphite.mat', 'knee_L|blade|bladeShape': 'A/Blade.mat'})

    def test_names_with_bars(self):
        """Имя части бывает с «|» (у Дориани «R_shoulderpad|shoulderpad|shoulderpadShape»): таблица всё равно читается —
        иначе .ao не спрячет у этой сетки ни одной части."""
        names = ['amuletShape', 'R_shoulderpad|shoulderpad|shoulderpadShape']
        table = struct.pack('<2I', *(2 * len(n) for n in names)) + ''.join(names).encode('utf-16-le')
        data = bytes(range(256)) * 4 + table + struct.pack('<8I', 4, 0, 0, 0, 0, 0, 0, 0)
        self.assertEqual(boss_model.shape_names(data, 2), names)


class TextFiles:
    """Текстовые файлы игры для правил разбора: {путь: текст}; нет файла — KeyError, как у game_files.Files."""

    def __init__(self, texts):
        self.texts = texts

    def text(self, path):
        return self.texts[path]


def material(*params, textures=()):
    """Текст .mat: граф 2ptSpecGloss с параметрами [(имя, путь .dds или словарь)], файлы textures."""
    cps = [{'name': n, 'parameters': [p if isinstance(p, dict) else {'path': p, 'srgb': True}, {}]} for n, p in params]
    return json.dumps({'version': 4, 'textures': [{'filename': f} for f in textures],
                       'graphinstances': [{'parent': 'Metadata/Materials/2ptSpecGloss.fxgraph', 'custom_parameters': cps}]})


# оружие Палача (Art/Textures/Monsters/GuillotineExecutioner/GuillotineWeaponSpecularc.mat, сокращённо): цвет — в
# ColourSpecular_TEX, шум маски — из Art/particles
WEAPON_MAT = json.dumps({'version': 4, 'graphinstances': [
    {'parent': 'Metadata/Materials/2ptSpecGloss.fxgraph', 'custom_parameters': [
        {'name': 'ColourSpecular_TEX', 'parameters': [
            {'path': 'Art/Textures/Monsters/GuillotineExecutioner/GuillotineWeapon_ColourSpecular_BC7.dds', 'srgb': True}, {}]},
        {'name': 'NormalGlossAO_TEX', 'parameters': [
            {'path': 'Art/Textures/Monsters/GuillotineExecutioner/GuillotineWeapon_normal_DXT5.dds', 'srgb': False}, {}]}]},
    {'parent': 'Metadata/Effects/Graphs/General/Masks/MASK_TextureStatic.fxgraph', 'custom_parameters': [
        {'name': 'Texture', 'parameters': [{'path': 'Art/particles/FXLib/tileables/Noise_065_BC7.dds', 'srgb': True}]}]}]})
# Чёрная ворона (Metadata/Monsters/CrowBell/CrowBell.ao, сокращённо): колокол в боевой стойке спрятан
CROW_AO = ('version 3\nextends "Metadata/Parent"\n\nclient\n{\n\tSkinMesh\n\t{\n'
           '\t\tskin = "Art/Models/MONSTERS/BellCrow/BellCrow.sm"\n'
           '\t\t\thide_segments = "Bell_ClapperShape,Bell_mainShape"\n\t}\n}\n')


class FixedThingTest(unittest.TestCase):
    """Неподвижная вещь (коса): имена и материалы частей и группы точек — в хвосте её сетки, а покрывает её свой .ao."""

    @staticmethod
    def mesh(parts, groups):
        """Начало и хвост сетки .fmt версии 9: части [(имя, материал)], группы [(имя, точки)]."""
        text, at = '', {}
        for w in [w for row in parts for w in row] + [g for g, _p in groups]:
            if w not in at:
                at[w] = len(text)
                text += w + '\0'
        points = [p for _g, ps in groups for p in ps]
        return (bytes([9]) + struct.pack('<HBH', len(parts), len(groups), len(points)) + b'\7' * 40
                + b''.join(struct.pack('<II', at[a], at[b]) for a, b in parts) + b''.join(struct.pack('<BBI', 0, len(ps), at[g]) for g, ps in groups)
                + np.array(points, '<f4').tobytes() + struct.pack('<I', len(text)) + text.encode('utf-16-le'))

    def test_parts_and_groups(self):
        """У каждой части — свой материал, у каждой группы — свои точки (по лезвию косы идёт след); групп нет — пусто,
        а группы без хвоста — отказ."""
        parts = [('bladeShape', 'Art/Blade.mat'), ('handleShape', 'Art/Wood.mat')]
        data = self.mesh(parts, [('handle', [(0, 0, 0)]), ('blade', [(1, 2, 3), (4, 5, 6)])])
        rows, groups = boss_model.fmt_tail(data)
        self.assertEqual(rows, parts)
        self.assertEqual({k: v.tolist() for k, v in groups.items()}, {'handle': [[0, 0, 0]], 'blade': [[1, 2, 3], [4, 5, 6]]})
        self.assertEqual(boss_model.fmt_groups(data)['blade'].tolist(), [[1, 2, 3], [4, 5, 6]])
        self.assertEqual(boss_model.fmt_groups(self.mesh(parts, [])), {})
        self.assertIsNone(boss_model.fmt_tail(data[:-2]))
        with self.assertRaises(ValueError):
            boss_model.fmt_groups(data[:-2], 'x.fmt')

    def test_material_of_the_thing(self):
        """Косы Тариэля сняты с сетки другого босса, а .ao покрывает их своим материалом (FixedMesh): он и берётся. Без
        картинки цвета он — слой эффекта, и часть остаётся в материале сетки."""
        class Files(TextFiles):
            def get(self, path):
                return b''
        texts = {'scythe.ao': 'version 3\nclient\n{\n\tFixedMesh\n\t{\n\t\tfixed_mesh = "scythe.fmt"\n'
                              '\t\t\tbladeShape = "A/Own.mat:0"\n\t\t\thandleShape = "A/Glow.mat:0"\n\t}\n}\n',
                 'A/Own.mat': material(('Albedo_TEX', 'A/Own_albedo.dds')), 'A/Glow.mat': material()}
        reader = boss_model.Reader(Files(texts))
        info = reader.ao_info('scythe.ao')
        self.assertEqual((info['fixed'], info['shape_mats']), ('scythe.fmt', {'bladeShape': 'A/Own.mat', 'handleShape': 'A/Glow.mat'}))
        mesh = {'pos': np.zeros((1, 3)), 'names': ['bladeShape', 'handleShape'], 'mats': ['B/Other.mat', 'B/Wood.mat']}
        with mock.patch.object(boss_model, 'fmt_mesh', lambda data, path: dict(mesh)), \
                mock.patch.object(boss_model.Reader, 'shapes', lambda self, m, mats, *a: mats):
            self.assertEqual(reader.fixed_parts('scythe.fmt', None), ['B/Other.mat', 'B/Wood.mat'])
            self.assertEqual(reader.fixed_parts('scythe.fmt', None, 0, info['shape_mats']), ['A/Own.mat', 'B/Wood.mat'])

    def test_loose_bones_follow_the_nearest_or_their_own_root(self):
        """Кости полос, что висят прямо на корне вещи: по закону 1 — за ближайшей костью тела, по закону 2 — за корнем
        (юбка Азинии: в наклоне полосы уходили за поясницей внутрь нижней юбки)."""
        def at(*p):
            W = np.eye(4)
            W[3, :3] = p
            return W
        sk = {'bones': [{'name': n} for n in ('root', 'spine', 'phys_1', 'phys_2')], 'parents': [-1, 0, 0, 2]}
        info = {'shared': ['hip', 'back', 'child_attach'], 'groups': {'child_attach': ['root', 'spine']}}
        bind = [at(0, 0, 0), at(0, 0, -20), at(5, 0, -18), at(9, 0, -18)]
        body = {'hip': at(0, 0, 0), 'back': at(40, 0, -20)}                          # поясница уехала вбок, таз стоит
        near = boss_model.Reader.follow(sk, info, body, None, bind)
        self.assertEqual(sorted(near), [0, 1, 2])
        np.testing.assert_allclose(near[2][3, :3], [45, 0, -18])
        self.assertEqual(sorted(boss_model.Reader.follow(sk, info, body, None, bind, False)), [0, 1])

    def test_bones_follow_the_cloth(self):
        """Физическая кость ведёт себя, как ближайший к ней треугольник ткани: он повернулся и отъехал — и она; остальные — как были."""
        rest = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [100, 0, 0], [110, 0, 0], [100, 10, 0]], float)
        turn = np.array([[0.0, 1, 0], [-1, 0, 0], [0, 0, 1]])
        x = rest.copy()
        x[3:] = (rest[3:] - rest[3]) @ turn + [100, 50, 0]

        def at(*p):
            W = np.eye(4)
            W[3, :3] = p
            return W
        bind = [at(0, 0, 0), at(2, 2, 0), at(103, 3, 0), at(103, 3, 0)]
        sk = {'bones': [{'name': n} for n in ('root', 'phys_near', 'phys_far', 'far')]}
        got = boss_model.cling(sk, {'pos': rest, 'tri': np.array([[0, 1, 2], [3, 4, 5]])}, bind, bind, x)
        for i in (0, 1, 3):
            np.testing.assert_allclose(got[i], bind[i], atol=1e-9)
        np.testing.assert_allclose(got[2][3, :3], [97, 53, 0], atol=1e-9)
        np.testing.assert_allclose(got[2][:3, :3], turn, atol=1e-9)


class ColourTest(unittest.TestCase):
    def test_colour_specular_after_the_old_rules(self):
        """Цвет в параметре ColourSpecular_TEX (граф 2ptSpecGloss: оружие Палача, колокол вороны) узнаётся — после
        прежних правил, не вместо них: параметр Albedo… и файл цвета в textures идут раньше; шум из Art/particles и таблица
        цвета (без файла) — не цвет."""
        both = ('ColourSpecular_TEX', 'A/Weapon_ColourSpecular.dds')
        reader = boss_model.Reader(TextFiles({
            'weapon.mat': WEAPON_MAT,
            'albedo.mat': material(both, ('Albedo_TEX', 'A/Body_albedo.dds')),
            'named.mat': material(both, textures=['A/Body_colour.dds']),
            'fx.mat': material(('ColourMask_TEX', 'Art/particles/x_colour.dds'),
                               ('Color Look Up RGB', {k: {'points': []} for k in 'RGB'})),
        }))
        self.assertEqual(reader.colour_texture('weapon.mat'),
                         'Art/Textures/Monsters/GuillotineExecutioner/GuillotineWeapon_ColourSpecular_BC7.dds')
        self.assertEqual(reader.material_kind('weapon.mat'), 'opaque')
        self.assertEqual(reader.colour_texture('albedo.mat'), 'A/Body_albedo.dds')
        self.assertEqual(reader.colour_texture('named.mat'), 'A/Body_colour.dds')
        self.assertIsNone(reader.colour_texture('fx.mat'))
        self.assertIsNone(reader.colour_texture('no-such.mat'))

    def test_colour_beside_the_material_of_effects(self):
        """Косис собран из материалов папки эффектов: картинка Albedo… из той же папки, что материал, — его раскраска;
        картинка из другой папки эффектов — шум, как и раньше."""
        own, noise = 'Art/particles/boss/mat/Skin_colour.dds', 'Art/particles/FXLib/Noise_BC7.dds'
        reader = boss_model.Reader(TextFiles({
            'Art/particles/boss/mat/Skin.mat': material(('AlbedoTransparency_TEX', own)),
            'Art/particles/boss/mat/Mist.mat': material(('AlbedoTransparency_TEX', noise)),
            'Art/Textures/Cloak.mat': material(('AlbedoTransparency_TEX', own)),
        }))
        self.assertEqual(reader.colour_texture('Art/particles/boss/mat/Skin.mat'), own)
        self.assertIsNone(reader.colour_texture('Art/particles/boss/mat/Mist.mat'))
        self.assertIsNone(reader.colour_texture('Art/Textures/Cloak.mat'))


    def test_two_pictures_in_one_file(self):
        """Граф 2ptSpecGloss читает ColourSpecular_TEX узлом SampleTextureAtlas2: слева цвет, справа блеск. Модели достаётся
        левая половина (юбка Раздувшегося мельника, оружие Палача); обычная картинка идёт целиком."""
        from PIL import Image
        graph = json.dumps({'nodes': [{'type': 'SampleTextureAtlas2', 'custom_parameter': 'ColourSpecular_TEX'},
                                      {'type': 'SampleTexture', 'custom_parameter': 'Albedo_TEX'}]})
        both = ('ColourSpecular_TEX', 'A/Skirt_ColourSpecular.dds')
        texts = {'skirt.mat': material(both), 'body.mat': material(both, ('Albedo_TEX', 'A/Body_albedo.dds'))}
        reader = boss_model.Reader(TextFiles(dict(texts, **{'Metadata/Materials/2ptSpecGloss.fxgraph': graph})))
        self.assertEqual([reader.halved(m) for m in ('skirt.mat', 'body.mat', 'no-such.mat')], [True, False, False])
        self.assertFalse(boss_model.Reader(TextFiles(texts)).halved('skirt.mat'))           # графа нет — картинка целиком
        im = Image.new('RGB', (8, 4), (200, 0, 0))
        im.paste((57, 57, 57), (4, 0, 8, 4))                              # обычный блеск: цвета он не меняет
        im.paste((0, 0, 0), (0, 0, 4, 1))
        im.paste((57, 188, 57), (4, 0, 8, 1))                             # железо: своего цвета нет, виден блеск
        parts = [{'texture': 'A/Skirt_ColourSpecular.dds', 'half': True}, {'texture': 'A/Body_albedo.dds', 'half': False}]
        left = boss_model.colour_of(im, 'A/Skirt_ColourSpecular.dds', parts)
        self.assertEqual((left.size, sorted(left.getcolors())), ((4, 4), [(4, (0, 181, 0, 255)), (12, (200, 0, 0, 255))]))
        im.paste((0, 0, 0), (0, 0, 4, 4))                                 # вся вещь чёрная — её вид целиком в блеске
        self.assertEqual(sorted(boss_model.colour_of(im, 'A/Skirt_ColourSpecular.dds', parts).getcolors()),
                         [(4, (57, 188, 57, 255)), (12, (57, 57, 57, 255))])
        self.assertIs(boss_model.colour_of(im, 'A/Body_albedo.dds', parts), im)


class HolesTest(unittest.TestCase):
    """Альфа текстуры режет дырки, только если из неё берёт непрозрачность сам граф материала."""

    @staticmethod
    def graph(*into):
        return json.dumps({'links': [{'src': {'type': kind, 'variable': 'output'},
                                      'dst': {'type': 'AlbedoColor', 'variable': 'input', 'swizzle': part}} for kind, part in into]})

    def test_holes_only_by_the_graph(self):
        """Пила Раздувшегося мельника: проверка альфы у материала есть, а граф ставит непрозрачность числом — альфа
        текстуры там блеск. Следующий граф цепочки передаёт её дальше (Tint) или считает свою (Fade)."""
        texts = {'G/ForceAlphaTest.fxgraph': self.graph(), 'G/Tint.fxgraph': self.graph(('InputAlbedoColor', 'w')),
                 'G/Skin.fxgraph': self.graph(('Saturate', 'xyz'), ('SampleTexture', 'w')),
                 'G/Steel.fxgraph': self.graph(('Saturate', 'xyz'), ('ConstantPixel', 'w')),
                 'G/Fade.fxgraph': self.graph(('Multiply', 'w')),
                 'G/Whole.fxgraph': json.dumps({'links': [{'src': {'type': 'SampleTexture'}, 'dst': {'type': 'AlbedoColor'}}]})}
        for graphs, kind in (('ForceAlphaTest Skin', 'cutout'), ('ForceAlphaTest Steel', 'opaque'),
                             ('ForceAlphaTest Steel Tint', 'opaque'), ('ForceAlphaTest Steel Fade', 'cutout'),
                             ('ForceAlphaTest Whole', 'cutout'), ('ForceAlphaTest Lost', 'cutout'), ('Skin', 'opaque')):
            texts['x.mat'] = json.dumps({'graphinstances': [{'parent': 'G/%s.fxgraph' % g} for g in graphs.split()]})
            self.assertEqual(boss_model.Reader(TextFiles(texts)).material_kind('x.mat'), kind, graphs)

    def test_opacity_through_the_graph(self):
        """Камень в руках Менмека: один граф умножает непрозрачность на число с линейки времени — рисунка в ней от этого
        нет; другой переставляет каналы и трогает её, только когда об этом просит материал."""
        def graph(links, **values):
            ends = [[dict(zip(('type', 'index', 'variable', 'swizzle'), (x.split() + [None] * 4)[:4])) for x in line.split(' > ')]
                    for line in links.split(', ')]
            return json.dumps({'links': [{'src': a, 'dst': b} for a, b in ends],
                               'nodes': [dict({'type': 'ConstantUInt', 'index': k}, **v) for k, v in values.items()]})
        dim = 'InputAlbedoColor 0 > Multiply 0 a, %s 0 > Multiply 0 b, Multiply 0 > AlbedoColor 0 input w'
        pick = ('InputAlbedoColor 0 > SelectFloat3 0 a, SampleTexture 0 > SelectFloat3 0 b, ConstantUInt to > EqualsUInt 0 a, '
                'ConstantUInt alpha > EqualsUInt 0 b, EqualsUInt 0 > SelectFloat3 0 condition, SelectFloat3 0 > Saturate 0 input, '
                'Saturate 0 > AlbedoColor 0 input w')
        texts = {'G/ForceAlphaTest.fxgraph': self.graph(), 'G/Steel.fxgraph': self.graph(('ConstantPixel', 'w')),
                 'G/Skin.fxgraph': self.graph(('SampleTexture', 'w')), 'G/Dim.fxgraph': graph(dim % 'TimelineFloat'),
                 'G/Specks.fxgraph': graph(dim % 'SampleTexture'),
                 'G/Pick.fxgraph': graph(pick, to={'custom_parameter': 'To Channel'}, alpha={'parameters': [{'value': 1}]})}
        for graphs, channel, kind in (('Steel Dim', None, 'opaque'), ('Skin Dim', None, 'cutout'), ('Steel Specks', None, 'cutout'),
                                      ('Steel Pick', None, 'opaque'), ('Steel Pick', 2, 'opaque'), ('Steel Pick', 1, 'cutout'),
                                      ('Skin Pick', 2, 'cutout')):
            asked = [{'name': 'To Channel', 'parameters': [{'value': channel}]}] if channel else []
            texts['x.mat'] = json.dumps({'graphinstances': [{'parent': 'G/%s.fxgraph' % g, 'custom_parameters': asked}
                                                            for g in ['ForceAlphaTest'] + graphs.split()]})
            self.assertEqual(boss_model.Reader(TextFiles(texts)).material_kind('x.mat'), kind, (graphs, channel))


class HiddenPartsTest(unittest.TestCase):
    def test_hide_segments_of_a_mesh(self):
        """hide_segments — строка под skin в SkinMesh: прячет части этой сетки (у вороны — колокол); свои — поверх
        унаследованных; другая сетка блока её не наследует; строка на одном отступе со skin (у навесного плеча Узника) —
        тоже её."""
        texts = {
            'M/CrowBell.ao': CROW_AO,
            'M/Base.ao': 'version 3\nclient\n{\n\tSkinMesh\n\t{\n\t\tskin = "A/Body.sm"\n\t\t\thide_segments = "capeShape"\n'
                         '\t\tskin = "A/Hands.sm"\n\t}\n}\n',
            'M/Variant.ao': 'version 3\nextends "M/Base"\nclient\n{\n\tSkinMesh\n\t{\n\t\tskin = "A/Body.sm"\n'
                            '\t\t\thide_segments = "hoodShape, robeShape"\n\t}\n}\n',
            'M/Gib.ao': 'version 3\nclient\n{\n\tSkinMesh\n\t{\n\t\tskin = "A/Gib.sm"\n\t\thide_segments = "gibShape"\n\t}\n}\n',
        }
        reader = boss_model.Reader(TextFiles(texts))
        self.assertEqual(reader.ao_info('M/CrowBell.ao')['hide'],
                         {'art/models/monsters/bellcrow/bellcrow.sm': {'Bell_ClapperShape', 'Bell_mainShape'}})
        self.assertEqual(reader.ao_info('M/Variant.ao')['hide'], {'a/body.sm': {'capeShape', 'hoodShape', 'robeShape'}})
        self.assertEqual(reader.ao_info('M/Gib.ao')['hide'], {'a/gib.sm': {'gibShape'}})

    def test_hidden_parts_are_not_drawn(self):
        """Спрятанная .ao часть не рисуется, даже когда у её материала теперь есть цвет (колокол вороны: тот же вид
        материала, что у оружия Палача); остальные части — как были, с прежними номерами в заметках. Части прячутся до
        shapes(): вид вызова shapes() прежний (его переопределяет проба петель ударов)."""
        reader = boss_model.Reader(TextFiles({
            'bell.mat': material(('ColourSpecular_TEX', 'A/bell_ColourSpecular_DXT1.dds')),
            'body.mat': material(('Albedo_TEX', 'A/bellcrow_body_colour_DXT1.dds')),
            'shadow.mat': material(('Shadow_TEX', 'A/shadow.dds'))}))
        mesh = {'pos': np.zeros((3, 3)), 'ranges': [(0, 3), (3, 3), (6, 3), (9, 3)], 'uv': np.zeros((3, 2)),
                'tri': np.array([[0, 1, 2]] * 4),
                'names': ['Bell_ClapperShape', 'Bell_mainShape', 'bodyShape', 'shadowShape']}
        mats = ['bell.mat', 'bell.mat', 'body.mat', 'shadow.mat']
        pos = np.zeros((3, 3))
        self.assertEqual(len(reader.shapes(mesh, mats, pos, 'BellCrow.sm', 0)), 3)
        self.assertEqual(reader.visible(mesh, mats, set(), 'BellCrow.sm', 0), (mesh, mats))
        reader.notes = []
        seen, seen_mats = reader.visible(mesh, mats, {'Bell_ClapperShape', 'Bell_mainShape'}, 'BellCrow.sm', 0)
        got = reader.shapes(seen, seen_mats, pos, 'BellCrow.sm', 0)
        self.assertEqual([p['texture'] for p in got], ['A/bellcrow_body_colour_DXT1.dds'])
        self.assertEqual(reader.notes, [('shape-hidden', 'BellCrow.sm', 0, 'Bell_ClapperShape'),
                                        ('shape-hidden', 'BellCrow.sm', 1, 'Bell_mainShape'),
                                        ('shape-skipped', 'BellCrow.sm', 3, 'no-colour')])

    def test_script_shows_parts_again(self):
        """Часть, которую .ao прячет, а сценарий монстра (.ot, .otc, .ots с наследством) где-то показывает, — рисуется:
        призрак Лакланна (ShowAllMeshSegments с началом боя — все части тела), лапа паука (ShowMeshSegments, когда лапы
        отрастают), сфера скипетра Ямы (ShowAttachedMeshSegments); строки комментария не в счёт."""
        texts = {
            'M/Ghost.ot': 'version 2\nextends "Metadata/Monsters/Monster"\n\nStateMachine\n{\n\tcreate_state_fight_1 =\n'
                          '\t{\n\t\tShowAllMeshSegments( );\n\t}\n}\n',
            'Metadata/Monsters/Monster.ot': 'version 2\nextends "nothing"\n\nHideWeapons = { HideWeapons(); }\n',
            'M/Spider.ot': 'version 2\nextends "nothing"\n\non_construction_complete = { HideMeshSegments( L_legShape, '
                           'R_legShape ); }\non_state_grow_legs_1 = { ShowMeshSegments( L_legShape, R_legShape ); }\n'
                           '// on_state_x = { ShowMeshSegment( commentShape ); }\n',
            'M/Spider.otc': 'version 2\nextends "nothing"\non_state_orb_1 = { ShowAttachedMeshSegments( orbShape ); }\n',
            'M/SirenAddon.ots': 'version 2\nextends "nothing"\non_state_x_1 = { ShowMeshSegmentsBySubstring( blend ); }\n',
        }
        reader = boss_model.Reader(TextFiles(texts))
        ghost = reader.script_shows(['M/Ghost'])
        self.assertEqual((ghost['all'], ghost['names']), (True, set()))
        spider = reader.script_shows(['M/Spider', 'M/SirenAddon'])
        self.assertEqual((spider['all'], spider['names'], spider['subs']),
                         (False, {'L_legShape', 'R_legShape', 'orbShape'}, {'blend'}))
        info = {'hide': {'a/body.sm': {'R_legShape', 'tail_meshShape', 'SirenA|blend|blendShape'}}}
        reader.shows = spider
        self.assertEqual(reader.hidden_of(info, 'A/Body.sm', 0), {'tail_meshShape'})
        self.assertEqual(reader.notes[-1], ('hide-lifted', 'A/Body.sm', ['R_legShape', 'SirenA|blend|blendShape']))
        reader.shows = ghost
        self.assertEqual(reader.hidden_of(info, 'A/Body.sm', 0), set())                 # все части тела — в бою видны
        self.assertEqual(len(reader.hidden_of(info, 'A/Body.sm', 1)), 3)                # навесная вещь — своё
        self.assertEqual(reader.hidden_of(info, 'A/Other.sm', 0), set())


class PoseTest(unittest.TestCase):
    def skeleton(self):
        root, arm = np.eye(4), np.eye(4)
        arm[3, :3] = [10, 0, 0]
        bones = [{'i': 0, 'sib': 0xFF, 'child': 1, 'm': root, 'name': 'root_jntBnd'},
                 {'i': 1, 'sib': 0xFF, 'child': 0xFF, 'm': arm, 'name': 'L_hand_jntBnd'}]
        return {'bones': bones, 'parents': [-1, 0], 'tracks': None, 'add': None}

    def test_layer_over_the_stance(self):
        """Добавочный слой (append_anim) кладётся поверх стойки: поворот слоя у кисти поворачивает её вокруг плеча-корня."""
        sk = self.skeleton()
        quarter = np.array([[0, 0, 0, np.sin(np.pi / 4), np.cos(np.pi / 4)]])           # 90° вокруг z
        sk['tracks'] = {0: (None, None, None)}
        sk['add'] = {0: (None, quarter, None)}
        W = boss_model.world(sk, 0.0)
        self.assertTrue(np.allclose(W[1][3, :3], [0, 10, 0]) or np.allclose(W[1][3, :3], [0, -10, 0]))

    def test_fixed_bones_lead_their_children(self):
        """Кость навесной вещи, что встаёт по телу, ведёт своих потомков."""
        sk = self.skeleton()
        at = np.eye(4)
        at[3, :3] = [0, 0, -100]
        W = boss_model.world(sk, None, {0: at})
        self.assertEqual(W[1][3, :3].tolist(), [10, 0, -100])

    def test_bone_and_physics_named_by_the_thing(self):
        """Навесная вещь сама называет кость тела, на которой висит (attach_bone_override), и числа своей физики; и то и другое
        наследуется (extends), своё — поверх."""
        reader = boss_model.Reader(TextFiles({
            'M/Base.ao': 'version 3\nBaseAnimationEvents\n{\n\tattach_bone_override = "spine_2_jntBnd"\n}\n\nclient\n{\n'
                         '\tClientAnimationController\n\t{\n\t\tskeleton = "A/rig.ast"\n\t\tenclosure_angle = 1.200\n\t}\n}\n',
            'M/Feathers.ao': 'version 3\nextends "M/Base"\n\nclient\n{\n\tClientAnimationController\n\t{\n'
                             '\t\tenclosure_angle = 0.250\n\t\tbend_stiffness = 0.000\n\t}\n}\n'}))
        base, own = reader.ao_info('M/Base.ao'), reader.ao_info('M/Feathers.ao')
        self.assertEqual((base['over'], base['physics']), ('spine_2_jntBnd', {'enclosure_angle': 1.2}))
        self.assertEqual((own['over'], own['physics']), ('spine_2_jntBnd', {'enclosure_angle': 0.25, 'bend_stiffness': 0.0}))

    def test_technical_bone_leads_nothing(self):
        """Служебная кость тела стоит в начале координат: кости вещи на неё не опираются (бусины пояса Чёрнозева вставали у
        его ног)."""
        def at(*xyz):
            m = np.eye(4)
            m[3, :3] = xyz
            return m
        names = ['root_jntBnd', 'aux_animation_control_ratio', 'hip_jntBnd', 'phys_bead_jntBnd']
        sk = {'bones': [{'name': n} for n in names], 'parents': [-1, 0, 0, 0]}
        bind = [at(0, 0, 0), at(0, 0, 0), at(0, 0, 40), at(10, 0, 0)]              # бусина в сборке ближе к служебной кости
        body = {'aux_animation_control_ratio': at(0, 0, 0), 'hip_jntBnd': at(0, 0, -100)}
        info = {'shared': ['aux_animation_control_ratio', 'hip_jntBnd']}
        fixed = boss_model.Reader.follow(sk, info, body, None, bind)
        self.assertEqual(fixed[3][3, :3].round(6).tolist(), [10, 0, -140])

    def test_bones_of_a_thing_paired_by_order(self):
        """attachment_bones = "<кости тела…> <своя группа>": кости стоят парами по порядку, имена бывают разные (кандалы
        Замурованной ярости висели в воздухе); слова, которых у тела нет, пары не занимают; группы нет — кость та же по имени."""
        def at(*xyz):
            m = np.eye(4)
            m[3, :3] = xyz
            return m
        reader = boss_model.Reader(TextFiles({
            'M/Shackles.ao': 'version 3\nclient\n{\n\tClientAnimationController\n\t{\n'
                             '\t\tattachment_bones = "root_jntBnd L_elbow_Twist_jntBnd_2 child_attach "\n\t}\n\tBoneGroups\n\t{\n'
                             '\t\tbone_group = "child_attach false root_jntBnd L_elbow_Twist_jntBnd"\n\t}\n}\n',
            'M/Skirt.ao': 'version 3\nclient\n{\n\tClientAnimationController\n\t{\n'
                          '\t\tattachment_bones = "child_attach false hip_jntBnd spine_1_jntBnd child_attach"\n\t}\n\tBoneGroups\n\t{\n'
                          '\t\tbone_group = "child_attach false root_jntBnd torso_spine_jntBnd"\n\t}\n}\n'}))
        body = {'root_jntBnd': at(0, 0, 0), 'hip_jntBnd': at(0, 0, -90), 'spine_1_jntBnd': at(0, 0, -110),
                'L_elbow_Twist_jntBnd_1': at(60, 0, -120), 'L_elbow_Twist_jntBnd_2': at(70, 0, -110)}
        sk = {'bones': [{'name': n} for n in ('root_jntBnd', 'L_elbow_Twist_jntBnd', 'phys_skinned_1_jntBnd')], 'parents': [-1, 0, 0]}
        info = reader.ao_info('M/Shackles.ao')
        self.assertEqual(boss_model.paired(sk, info, body), {0: 'root_jntBnd', 1: 'L_elbow_Twist_jntBnd_2'})
        fixed = boss_model.Reader.follow(sk, info, body, None, [at(0, 0, 0), at(66, 0, -150), at(66, 0, -140)])
        self.assertEqual(fixed[1][3, :3].tolist(), [70, 0, -110])
        self.assertEqual(fixed[2][3, :3].tolist(), [70, 0, -100])                 # звено цепи — на своей руке, а не у ног
        near = boss_model.Reader.follow(sk, info, body, None, [at(0, 0, 0), at(66, 0, -150), at(10, 0, -10)])
        self.assertEqual(near[2][3, :3].round(6).tolist(), [14, 0, 30])              # и то, что в сборке ближе к корню вещи
        skirt = {'bones': [{'name': n} for n in ('root_jntBnd', 'torso_spine_jntBnd')], 'parents': [-1, 0]}
        self.assertEqual(boss_model.paired(skirt, reader.ao_info('M/Skirt.ao'), body), {0: 'hip_jntBnd', 1: 'spine_1_jntBnd'})
        named = {'bones': [{'name': n} for n in ('root_jntBnd', 'phys_hip_jntBnd')], 'parents': [-1, 0]}
        self.assertEqual(boss_model.paired(named, {'shared': ['hip_jntBnd', 'spine_1_jntBnd']}, body), {1: 'hip_jntBnd'})

    def test_thing_led_by_a_group_of_bones(self):
        """Вещь крепится группой костей (attachment_groups): кости двух групп стоят парами по порядку, имена бывают разные;
        группы тела и вещи бывают у родителя (extends). Нет такой группы у тела — вещь стоит по-старому."""
        reader = boss_model.Reader(TextFiles({
            'M/Boss.ao': 'version 3\nclient\n{\n\tBoneGroups\n\t{\n\t\tbone_group = "cloak_bone_group true chest_jntBnd neck_jntBnd "\n\t}\n}\n',
            'M/Map.ao': 'version 3\nextends "M/Boss"\n',
            'M/Cloak.ao': 'version 3\nclient\n{\n\tClientAnimationController\n\t{\n\t\tattachment_groups = "cloak_bone_group own_group"\n'
                          '\t\tanimation_force_factor = 100.000\n\t}\n\tBoneGroups\n\t{\n\t\tbone_group = "own_group false root_jntBnd neck_jntBnd "\n\t}\n}\n'}))
        info = reader.ao_info('M/Cloak.ao')
        self.assertEqual(info['by_group'], ('cloak_bone_group', 'own_group'))
        chest, neck = np.eye(4), np.eye(4)
        chest[3, :3], neck[3, :3] = (0, 0, -100), (0, -5, -130)
        body = boss_model.Body({'chest_jntBnd': chest, 'neck_jntBnd': neck}, reader.ao_info('M/Map.ao')['groups'])
        sk = {'bones': [{'name': n} for n in ('root_jntBnd', 'neck_jntBnd', 'phys_1_jntBnd')], 'parents': [-1, 0, 1]}
        led = boss_model.Reader.led(sk, info, body, chest)
        self.assertEqual(sorted(led), [0, 1])                                    # физическая кость строится от своей
        self.assertEqual((led[0][3, :3].tolist(), led[1][3, :3].tolist()), ([0, 0, 0], [0, -5, -30]))
        self.assertEqual(boss_model.Reader.led(sk, info, boss_model.Body({'chest_jntBnd': chest}), chest), {})
        self.assertTrue(boss_model.pulled(info))
        self.assertFalse(boss_model.pulled({'physics': {'animation_force_factor': 1.0}}))
        self.assertTrue(boss_model.pulled({'physics': {}}))

    def test_physics_after_the_mesh(self):
        """Физика в хвосте .smd: шары тела с парами-капсулами (имя шара — UTF-16) и ткань; у версии 3 перед ней имена частей.
        Непонятный хвост — None, а не догадка."""
        ball = lambda x, y, z, r, bone, name: struct.pack('<4f2I', x, y, z, r, bone, 2 * len(name)) + name.encode('utf-16-le')
        body = struct.pack('<8I', 4, 0, 2, 1, 0, 0, 0, 0) + ball(1, 2, 3, 12.5, 4, 'thigh') + ball(1, 2, 30, 15, 6, 'knee') + struct.pack('<2I', 1, 0)
        names = ['pantsShape', 'x']
        head = struct.pack('<I2I', 0, 20, 2) + ''.join(names).encode('utf-16-le')
        got = boss_model.physics_of(b'\x03' + b'mesh' + head + body, {'end': 5, 'names': names})
        self.assertEqual([(c.tolist(), r, b) for c, r, b in got['balls']], [([1, 2, 3], 12.5, 4), ([1, 2, 30], 15.0, 6)])
        self.assertEqual((got['links'], len(got['pos']), len(got['tri'])), ([(1, 0)], 0, 0))
        cloth = struct.pack('<8I', 4, 0, 0, 0, 0, 3, 3, 1) + b''.join(struct.pack('<3f4I4f', x, 0, z, 5, 7, 0, 0, 0.5, 0.5, 0, 0) for x, z in ((0, 0), (10, 0), (0, 10))) + struct.pack('<4I', 0, 1, 2, 1)
        got = boss_model.physics_of(b'\x02' + cloth, {'end': 1, 'names': ['skirt']})
        self.assertEqual((got['pos'].tolist(), got['tri'].tolist(), got['pins'].tolist()), ([[0, 0, 0], [10, 0, 0], [0, 0, 10]], [[0, 1, 2]], [1]))
        self.assertEqual((got['bones'][0].tolist(), got['weights'][2].tolist()), ([5, 7, 0, 0], [0.5, 0.5, 0, 0]))
        for bad in (cloth + b'\0', cloth[:-4], struct.pack('<8I', 4, 1, 0, 0, 0, 0, 0, 0), b''):
            self.assertIsNone(boss_model.physics_of(b'\x02' + bad, {'end': 1, 'names': []}))
        older = b'\x02' + struct.pack('<7I', 0, 0, 0, 0, 3, 3, 1) + cloth[32:]          # прежний вид: номера впереди нет (юбка Азинии)
        self.assertIsNone(boss_model.physics_of(older, {'end': 1, 'names': []}))      # сам он не читается: снятое раньше прежнее
        same = boss_model.physics_of(older, {'end': 1, 'names': []}, True)
        for k in ('pos', 'bones', 'weights', 'tri', 'pins'):
            np.testing.assert_array_equal(same[k], got[k])
        self.assertIsNone(boss_model.physics_of(older + b'\0', {'end': 1, 'names': []}, True))
        self.assertEqual(boss_model.physics_of(b'\x02' + cloth, {'end': 1, 'names': []}, True)['pins'].tolist(), [1])      # новый вид — как всегда

    def test_cloth_falls_and_lies_on_the_leg(self):
        """Полотно закреплено верхним краем: падает до отвеса, не тянется, ложится на ногу снаружи и не уходит под землю."""
        side = 6
        rest = np.array([[x * 10.0, 0, z * 10.0] for z in range(side) for x in range(side)])
        tri = np.array([t for z in range(side - 1) for x in range(side - 1) for i in [z * side + x]
                        for t in ((i, i + 1, i + side), (i + 1, i + side + 1, i + side))])
        pins = np.arange(side)
        out = rest.copy()
        out[:, 1], out[:, 2] = rest[:, 2], 0.0                                   # поднято ветром вбок
        out[:, 2] -= 60.0
        x = boss_model.fall(out, tri, pins, rest, [])
        self.assertTrue(np.allclose(x[pins], out[pins]))
        self.assertLess(np.abs(x[-side:, 1]).max(), 6.0)                         # отвес
        size = lambda p: np.linalg.norm(p[tri[:, 0]] - p[tri[:, 1]], axis=1)
        self.assertLess(np.abs(size(x) / size(rest) - 1).max(), 0.12)
        leg = (np.array([25.0, 0.0, -70.0]), 14.0, np.array([25.0, 6.0, 0.0]), 14.0)
        y = boss_model.fall(out, tri, pins, rest, [leg])
        a, r, b, _r = leg
        s = np.clip((y - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
        self.assertGreater(np.linalg.norm(y - (a + s[:, None] * (b - a)), axis=1)[side:].min(), r - 0.5)
        out[:, 2] += 40.0
        self.assertLessEqual(boss_model.fall(out, tri, pins, rest, [])[:, 2].max(), -0.9)

    def test_chain_hangs_within_its_cone(self):
        """Цепь, собранная вдоль руки, висит: первое звено отклоняется не дальше cone, следующие — от него, до отвеса; длины
        звеньев прежние, кость без phys_ стоит."""
        def at(x):
            m = np.eye(4)
            m[3, 0] = x
            return m
        sk = {'bones': [{'name': n} for n in ('root_jntBnd', 'phys_1', 'phys_2', 'phys_3')], 'parents': [-1, 0, 1, 2]}
        rest = [at(0), at(10), at(20), at(30)]
        mesh = {'pos': np.array([[45.0, 0, 0]]), 'bones': np.array([[3, 0, 0, 0]]), 'weights': np.array([[1.0, 0, 0, 0]])}
        got = [w[3, :3] for w in boss_model.hang(sk, mesh, rest, rest, None, 1.2)]
        self.assertEqual((got[0].tolist(), got[1].tolist()), ([0, 0, 0], [10, 0, 0]))
        self.assertTrue(np.allclose(got[2] - got[1], [10 * np.cos(1.2), 0, 10 * np.sin(1.2)]))
        self.assertTrue(np.allclose(got[3] - got[2], [0, 0, 10]))

    def test_bone_names_of_body_and_thing(self):
        self.assertEqual(boss_model.bone_key('aux_L_skirt_01'), 'L_skirt_01')
        self.assertEqual(boss_model.bone_key('phys_skinned_L_skirt_02_jntBnd'), 'L_skirt_02')
        self.assertEqual(boss_model.bone_key('L_elbow_jntBnd'), 'L_elbow')


class CoatTest(unittest.TestCase):
    def test_who_is_shot_with_the_material_of_the_body(self):
        """С металлом и рельефом снимаются тела, чьи петли сняты так же, — и тем же боком, и с той же вещью в руках: у связки, у её второго тела
        (form); остальные боссы — как были. Помощник без form — не босс, вещь арены тоже."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for sub in ('catalog/data', 'catalog/clips-rules', 'work/bestiary/boss-clips/9.9'):
                (root / sub).mkdir(parents=True)
            (root / 'catalog/data/current.txt').write_text('9.9-early', encoding='utf-8')
            (root / 'work/bestiary/boss-clips/9.9/bundles.json').write_text(json.dumps({'models': {'count': {'ao': ['Count.ao', 'Wolf.ao']}, 'crow': {'ao': ['Crow.ao']}}}), encoding='utf-8')
            wolf = {'monster': 'M/Wolf', 'form': True, 'coat': 1, 'yaw': {'turn': 250, 'why': 'сбоку'}}
            rules = {'count': {'bundle': 'count', 'coat': {'tint': []}, 'stances': [{'key': 'main', 'holds': [['R_Weapon', 'Sword.ao']]}],
                               'helpers': {'wolf': wolf, 'far': dict(wolf, yaw={'turn': 100, 'why': 'издали'}), 'pet': {'monster': 'M/Pet', 'coat': 1}, 'fog': {'object': 'Fog.ao', 'coat': 1}}},
                     'crow': {'bundle': 'crow'}}
            for name, rule in rules.items():
                (root / 'catalog/clips-rules' / (name + '.json')).write_text(json.dumps(rule), encoding='utf-8')
            tables = types.SimpleNamespace(mv={'M/Wolf': {'AOFiles': ['Wolf.ao']}, 'M/Pet': {'AOFiles': ['Pet.ao']}})
            self.assertEqual(boss_pics.coats_of(tables, root), {'Count.ao': ({'tint': []}, boss_pics.YAW, [('R_Weapon', 'Sword.ao')]), 'Wolf.ao': (1, 250.0, [])})

    def test_bodies_that_ride_on_the_body(self):
        """riders стойки: на какие кости сажают тела, говорит другой предмет игры, номер кости — и номер стойки. Картинка снимается с ними."""
        text = ("AddAttachedObjectToBones( 'Friend1.ao', aux_corspe_01, 141 );\nAddAttachedObjectToBones( 'Friend12.ao', aux_corspe_12, 152 );\n")
        files, told = types.SimpleNamespace(text=lambda p: {'Only.ao': text, 'None.ao': ''}[p]), {'by': 'Only.ao', 'clip': 'idle_%02d', 'why': 'запись'}
        self.assertEqual(boss_pics.boss_model.riders_of(files, told), [('aux_corspe_01', 'Friend1.ao', 'idle_01'), ('aux_corspe_12', 'Friend12.ao', 'idle_12')])
        with self.assertRaisesRegex(boss_pics.boss_model.Refused, 'None.ao'):
            boss_pics.boss_model.riders_of(files, dict(told, by='None.ao'))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for sub in ('catalog/data', 'catalog/clips-rules', 'work/bestiary/boss-clips/9.9'):
                (root / sub).mkdir(parents=True)
            (root / 'catalog/data/current.txt').write_text('9.9-early', encoding='utf-8')
            (root / 'work/bestiary/boss-clips/9.9/bundles.json').write_text(json.dumps({'models': {'king': {'ao': ['King.ao']}}}), encoding='utf-8')
            (root / 'catalog/clips-rules/king.json').write_text(json.dumps({'bundle': 'king', 'coat': 1, 'stances': [{'key': 'main', 'holds': [['hand', 'Bell.ao', 'Script']], 'riders': told}]}), encoding='utf-8')
            self.assertEqual(boss_pics.coats_of(types.SimpleNamespace(mv={}), root), {'King.ao': (1, boss_pics.YAW, [('hand', 'Bell.ao'), told])})

    def test_the_bodies_of_the_phases(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'calc.json'
            path.write_text(json.dumps({'bosses': {'count': {'phases': [{'id': 'M/Count'}, {'id': 'M/Wolf'}]}, 'crow': {}}}), encoding='utf-8')
            self.assertEqual((boss_pics.phase_ids(path), boss_pics.phase_ids(Path(tmp) / 'нет.json')), ({'count': ['M/Count', 'M/Wolf']}, {}))


class PictureTest(unittest.TestCase):
    def test_ground_and_fit(self):
        """Под землёй (z игры > 0) не рисуется; картинка — квадрат 112, модель по центру, ноги на нижнем крае."""
        from PIL import Image
        pos = np.array([[0, 0, -10], [1, 0, -10], [0, 1, -10], [0, 0, 50], [1, 0, 50], [0, 1, 50]], float)
        part = {'pos': pos, 'uv': np.zeros((6, 2)), 'faces': np.array([[0, 1, 2], [3, 4, 5]]), 'texture': 't.dds',
                'cutout': False, 'from': 'x', 'depth': 0}

        class Files:
            def image(self, path):
                return Image.new('RGBA', (4, 4), (200, 200, 200, 255))

        with tempfile.TemporaryDirectory() as tmp:
            got = boss_pics.export([part], Files(), Path(tmp))
            self.assertEqual((got['faces'], got['cut']), (1, 1))
            with np.load(Path(tmp) / 'mesh.npz') as d:
                self.assertTrue((d['pos'][:, 2] > 0).all())          # Blender: z вверх — над землёй
            im = Image.new('RGBA', (480, 600), (0, 0, 0, 0))
            im.paste((180, 180, 180, 255), (200, 100, 260, 400))
            im.save(Path(tmp) / 'r.png')
            pic, lum = boss_pics.fit(Path(tmp) / 'r.png', 112)
        a = np.asarray(pic)[:, :, 3]
        self.assertEqual(pic.size, (112, 112))
        ys, xs = np.nonzero(a > 10)
        self.assertEqual(ys.max(), 111)                              # ноги — на нижнем крае
        self.assertEqual(ys.min(), 0)                                # высокий — во всю высоту
        self.assertLessEqual(abs((xs.min() + xs.max()) / 2 - 55.5), 1)
        self.assertAlmostEqual(lum, 180 / 255, places=2)

    def test_rules(self):
        """Правила отказа: навесная часть в стороне от остальной модели, поза сборки тела, тёмный снимок (у материала со
        свечением — с этим словом)."""
        def part(src, depth, lo, hi):
            return {'pos': np.array([lo, hi, hi], float), 'faces': np.array([[0, 1, 2]]), 'from': src, 'depth': depth}
        body = part('a/Body.sm', 0, [0, 0, -200], [100, 100, 0])
        robe = part('a/Robe.sm', 1, [0, 0, -100], [100, 280, 0])          # длинные полы назад — не в стороне
        skirt = part('a/Skirt.sm', 1, [0, 0, -100], [100, 100, 500])        # ушла на 500 вниз — в стороне
        self.assertIsNone(boss_pics.stray([body, robe]))
        self.assertEqual(boss_pics.stray([body, robe, skirt]), 'Skirt.sm')

        class R:
            notes = []
        r = R()
        self.assertIsNone(boss_pics.verdict(r, 0.4, parts=[body]))
        r.notes = [('bind-pose', 'x.ao', 0)]
        self.assertIn('поза сборки', boss_pics.verdict(r, 0.4))
        r.notes = [('bind-pose', 'sword.ao', 1)]                         # меч без своей анимации — не огрех
        self.assertIsNone(boss_pics.verdict(r, 0.4))
        r.notes = [('glow', 'm.mat')]
        self.assertIn('свечение', boss_pics.verdict(r, 0.1))
        r.notes = []
        self.assertNotIn('свечение', boss_pics.verdict(r, 0.1))

    def test_icons_from_the_set(self):
        """Значки программы — из общего набора: 112×112, у записи из двух названных боссов — boss-<слаг>.webp и
        boss-<слаг>--2.webp по порядку имени; рядом с каждым — картинка набора байт в байт (boss-<слаг>[--2]-512.webp,
        кадр в развёрнутых ударах); часть без картинки (ok: false) — её прежние значок и картинка 512 убираются."""
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            sets, out = Path(tmp) / 'set', Path(tmp) / 'icons'
            sets.mkdir()
            out.mkdir()
            for name, colour in (('M_A_Shaman.webp', (200, 100, 50, 255)), ('M_A_Giant.webp', (50, 100, 200, 255))):
                Image.new('RGBA', (512, 512), colour).save(sets / name, 'WEBP', quality=80)
            index = {'M/A/Shaman': {'file': 'M_A_Shaman.webp', 'ok': True}, 'M/A/Giant': {'file': 'M_A_Giant.webp', 'ok': True}}
            got = boss_pics.icons_of('ranbu', ['M/A/Shaman', 'M/A/Giant'], index, sets, out)
            self.assertEqual(got, ['boss-ranbu.webp', 'boss-ranbu-512.webp',
                                   'boss-ranbu--2.webp', 'boss-ranbu--2-512.webp'])
            with Image.open(out / 'boss-ranbu--2.webp') as im:
                self.assertEqual(im.size, (112, 112))
            # картинка 512 — файл набора как есть, без пережатия
            self.assertEqual((out / 'boss-ranbu-512.webp').read_bytes(), (sets / 'M_A_Shaman.webp').read_bytes())
            self.assertEqual((out / 'boss-ranbu--2-512.webp').read_bytes(), (sets / 'M_A_Giant.webp').read_bytes())
            index['M/A/Giant'] = {'file': 'M_A_Giant.webp', 'ok': False, 'why': 'снимок тёмный'}
            self.assertEqual(boss_pics.icons_of('ranbu', ['M/A/Shaman', 'M/A/Giant'], index, sets, out),
                             ['boss-ranbu.webp', 'boss-ranbu-512.webp'])
            self.assertEqual(sorted(p.name for p in out.iterdir()), ['boss-ranbu-512.webp', 'boss-ranbu.webp'])
        self.assertEqual((boss_pics.id_file('Metadata/Monsters/X/Y_'), boss_pics.icon_name('a', 0), boss_pics.icon_name('a', 2)),
                         ('Metadata_Monsters_X_Y_.webp', 'boss-a.webp', 'boss-a--3.webp'))
        # длинное имя — последняя часть Id: путь к снимку в комплекте переноса иначе выходит за 259 знаков, предел Windows
        long = 'Metadata/Monsters/Conquerors/Maraketh/FarudinExecutionerConquerorsRareMission'
        self.assertEqual([boss_pics.id_file(x) for x in (long, 'M/' + 'x' * 65, 'M/' + 'x' * 66)],
                         ['FarudinExecutionerConquerorsRareMission.webp', 'M_' + 'x' * 65 + '.webp', 'x' * 66 + '.webp'])
        self.assertEqual((boss_pics.big_name('a', 0), boss_pics.big_name('a', 1)),
                         ('boss-a-512.webp', 'boss-a--2-512.webp'))

    def test_one_file_for_one_monster(self):
        """Набор версии: у каждого Id свой файл, и он на месте, — короткое имя длинного Id чужой снимок не затирает."""
        saved = boss_pics.set_dir() / 'index.json'
        if not saved.is_file():
            self.skipTest('нет набора снимков (work/bestiary/boss-pics)')
        index = json.loads(saved.read_text(encoding='utf-8'))
        names = [x['file'] for x in index.values() if x['file']]
        self.assertEqual((len(names), [n for n in names if not (saved.parent / n).is_file()]), (len(set(names)), []))
        self.assertEqual(len({boss_pics.id_file(vid) for vid in index}), len(index))

    def test_figure_boxes(self):
        """Рамка фигуры — по непрозрачным точкам (от ALPHA из 255: еле видная кайма — не фигура); рамки всех картинок
        512 папки — в BOXES рядом с ними (строка на картинку, LF), значки 112 не в счёт; пустая картинка — без рамки."""
        from PIL import Image
        im = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
        im.paste((200, 100, 50, 255), (100, 40, 300, 512))
        im.paste((200, 100, 50, boss_pics.ALPHA - 1), (0, 0, 512, 10))
        self.assertEqual(boss_pics.figure_box(im), [100, 40, 300, 512])
        self.assertIsNone(boss_pics.figure_box(Image.new('RGBA', (512, 512), (0, 0, 0, 0))))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            im.save(out / 'boss-ranbu-512.webp', 'WEBP', lossless=True)
            im.save(out / 'boss-ranbu--2-512.webp', 'WEBP', lossless=True)
            im.save(out / 'boss-ranbu.webp', 'WEBP', lossless=True)
            Image.new('RGBA', (512, 512), (0, 0, 0, 0)).save(out / 'boss-empty-512.webp', 'WEBP', lossless=True)
            got = boss_pics.write_boxes(out)
            self.assertEqual(got, {'ranbu': [100, 40, 300, 512], 'ranbu--2': [100, 40, 300, 512]})
            raw = (out / boss_pics.BOXES).read_bytes()
            self.assertNotIn(b'\r', raw)
            self.assertEqual(json.loads(raw), got)
            self.assertEqual(raw.count(b'\n'), len(got) + 2)

    def test_named_parts_of_a_record(self):
        """Id частей записи и их порядок — из расчёта сайта (name.parts[].id, по порядку имени), а не из ids файла
        ударов (у Ранбу там первым великан); нет частей — разновидность записи; нет монстра — причина."""
        t = boss_pics.Tables.__new__(boss_pics.Tables)
        t.mv = {i: {'Id': i} for i in ('M/V/Shaman', 'M/V/Giant', 'M/W/Boss')}
        t.by_short = {i.rsplit('/', 1)[-1]: [i] for i in t.mv}
        with tempfile.TemporaryDirectory() as tmp:
            calc = Path(tmp) / 'calc.json'
            calc.write_text(json.dumps({'bosses': {'ranbu': {'name': {'parts': [{'ru': 'Ранбу', 'id': 'M/V/Shaman'},
                                                                                {'ru': 'Гаркам', 'id': 'M/V/Giant'}]}},
                                                   'butcher': {'name': {'parts': [{'ru': 'Мясник'}]}}}}), encoding='utf-8')
            parts = boss_pics.site_parts(calc)
        self.assertEqual(parts, {'ranbu': ['M/V/Shaman', 'M/V/Giant']})
        recs = {'ranbu': {'key': 'boss-ranbu', 'ids': ['Giant', 'Shaman']}, 'w': {'key': 'M/W/Boss', 'ids': ['Boss']},
                'butcher': {'key': 'boss-butcher', 'ids': []}}
        ids, why = boss_pics.boss_ids(recs, t, parts)
        self.assertEqual(ids, {'ranbu': ['M/V/Shaman', 'M/V/Giant'], 'w': ['M/W/Boss'], 'butcher': []})
        self.assertIn('нет монстра', why['butcher'])
        self.assertEqual(boss_pics.site_parts(Path('нет-такого.json')), {})

    def test_glow_by_the_colour_table(self):
        """Свечение материала — маска Glow_TEX через таблицу цвета материала; цвет хранится делённым на силу."""
        from PIL import Image

        class Files:
            def image(self, path):
                return Image.fromarray(np.array([[0, 128, 255]], np.uint8), 'L').convert('RGB')
        table = {'R': [{'time': 0, 'value': 0}, {'time': 1, 'value': 3}], 'G': [{'time': 0, 'value': 0}, {'time': 1, 'value': 1}],
                 'B': [{'time': 0, 'value': 0}, {'time': 1, 'value': 0}]}
        im, k = boss_pics.glow_image(Files(), ('glow.dds', table))
        px = np.asarray(im)
        self.assertEqual(k, 3.0)
        self.assertEqual(px[0, 0].tolist(), [0, 0, 0])
        self.assertEqual(px[0, 2].tolist(), [255, 85, 0])               # (3, 1, 0) / 3
        self.assertLessEqual(abs(int(px[0, 1, 0]) - 128), 1)
        # таблица с ненулевым началом (у «боссового» материала Морвака при пустой маске уже красный): рисуется только то,
        # что добавляет маска — пустая маска не светится
        red = dict(table, R=[{'time': 0, 'value': 0.55}, {'time': 1, 'value': 5.0}])
        im, k = boss_pics.glow_image(Files(), ('glow.dds', red))
        px = np.asarray(im)
        self.assertEqual(px[0, 0].tolist(), [0, 0, 0])
        self.assertAlmostEqual(k, 4.45)

    def test_body_frame_when_a_held_thing_is_big(self):
        """Вещь в руках (кость оружия или объект, названный оружием) раздувает кадр: тело без неё меньше двух третей —
        кадр по телу. Короткое оружие и большие крылья (не в руках) кадр не меняют."""
        def part(lo, hi, attach=None):
            return {'pos': np.array([lo, hi, [lo[0], hi[1], hi[2]]], float), 'faces': np.array([[0, 1, 2]]), 'attach': attach}
        body = part([0, 0, -200], [60, 60, 0])
        staff = part([0, 0, -430], [20, 20, 0], ('aux_attach', 'M/Witch/attachments/WitchWeapon.ao'))
        sword = part([0, 0, -220], [20, 20, -100], ('R_Weapon', 'M/Sword.ao'))
        wings = part([-300, 0, -250], [300, 20, -100], ('root_jntBnd', 'M/Wings.ao'))
        self.assertTrue(boss_pics.held(staff) and boss_pics.held(sword) and not boss_pics.held(wings))
        self.assertEqual(boss_pics.body_frame([body, staff]), [True, False])
        self.assertIsNone(boss_pics.body_frame([body, sword]))
        self.assertIsNone(boss_pics.body_frame([body, wings]))
        self.assertIsNone(boss_pics.body_frame([staff]))

    def test_fit_by_the_body_box(self):
        """Кадр по телу: квадрат по рамке тела, ноги тела на нижнем крае, длинная вещь уходит за край."""
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            im = Image.new('RGBA', (720, 900), (0, 0, 0, 0))
            im.paste((180, 180, 180, 255), (300, 600, 380, 800))           # тело 80×200
            im.paste((90, 60, 30, 255), (390, 100, 400, 820))              # посох во всю высоту
            im.save(Path(tmp) / 'r.png')
            whole, _l = boss_pics.fit(Path(tmp) / 'r.png', 112)
            pic, _lum = boss_pics.fit(Path(tmp) / 'r.png', 112, box=[300, 600, 380, 800])
        a, b = np.asarray(whole)[:, :, 3], np.asarray(pic)[:, :, 3]
        grey = lambda x: (np.asarray(x)[:, :, :3].astype(int) - 180).__abs__().sum(2) < 30     # точки тела
        self.assertLess(grey(whole).any(1).sum(), 40)                       # по всей модели — тело мелкое
        self.assertGreater(grey(pic).any(1).sum(), 100)                     # по телу — во всю высоту
        self.assertTrue(b[111].any() and b[0].any())                        # ноги внизу; посох ушёл за верхний край

    def test_right_hand_is_right(self):
        """Оси игры левые, снимок из Blender зеркальный: картинка поворачивает его лицом — и целиком, и в кадре по телу."""
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            im = Image.new('RGBA', (720, 900), (0, 0, 0, 0))
            im.paste((60, 60, 60, 255), (300, 600, 380, 800))              # тело
            im.paste((230, 230, 230, 255), (300, 600, 320, 800))           # светлый бок — слева
            im.paste((230, 30, 30, 255), (500, 400, 520, 420))             # вещь — далеко справа
            im.save(Path(tmp) / 'r.png')
            for box in (None, [300, 600, 380, 800]):
                pic = np.asarray(boss_pics.fit(Path(tmp) / 'r.png', 112, box=box)[0]).astype(int)
                x = lambda on: np.nonzero(on)[1].mean()
                light, dark = x((pic[:, :, :3].min(2) > 200) & (pic[:, :, 3] > 200)), x((pic[:, :, :3].max(2) < 90) & (pic[:, :, 3] > 200))
                self.assertGreater(light, dark, box)
                if box is None:
                    self.assertLess(x((pic[:, :, 0] > 200) & (pic[:, :, 1] < 60) & (pic[:, :, 3] > 200)), dark)
                else:
                    self.assertAlmostEqual((light + dark) / 2, 56, delta=20)      # рамка тела перевёрнута вместе со снимком

    def test_held_back_picture(self):
        """Картинка, которую набор не ставит по решению, а не из-за сборки: модель не собирается вовсе, причина — в строке."""
        vid, why = next(iter(boss_pics.HELD_BACK.items()))
        tables = types.SimpleNamespace(mv={vid: {'AOFiles': ['M/A.ao']}})
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(boss_pics, 'assemble', side_effect=AssertionError):
            row = boss_pics.shoot(vid, None, tables, Path(tmp) / 'x')
        self.assertEqual((row['ok'], row['why'], row['pic']), (False, why, None))

    def test_unique_notes(self):
        """Заметки без повторов — и со списками внутри (кадр по телу называет вещи в руках)."""
        got = boss_pics.unique_notes([('glow', 'a.mat'), ('glow', 'a.mat'), ('body-frame', ('W.ao',)),
                                      ('body-frame', ('W.ao',)), ('x', ['y'])])
        self.assertEqual(got, [['glow', 'a.mat'], ['body-frame', ('W.ao',)], ['x', ['y']]])

    def test_variety_of_a_record(self):
        """Разновидность записи: ключ — Id разновидности (босс карты), иначе первый id; неоднозначный id — отказ."""
        t = boss_pics.Tables.__new__(boss_pics.Tables)
        t.mv = {'M/A/BossMAP_': {'Id': 'M/A/BossMAP_'}, 'M/A/Boss': {'Id': 'M/A/Boss'}, 'M/B/Twin': {'Id': 'M/B/Twin'},
                'M/C/Twin': {'Id': 'M/C/Twin'}}
        t.by_short = {}
        for i in t.mv:
            t.by_short.setdefault(i.rsplit('/', 1)[-1], []).append(i)
        self.assertEqual(t.variety({'key': 'M/A/BossMAP_', 'ids': ['Boss', 'BossMAP_']})['Id'], 'M/A/BossMAP_')
        self.assertEqual(t.variety({'key': 'boss-a', 'ids': ['Boss']})['Id'], 'M/A/Boss')
        with self.assertRaises(boss_model.Refused):
            t.variety({'key': 'boss-b', 'ids': ['Twin']})
        with self.assertRaises(boss_model.Refused):
            t.variety({'key': 'boss-c', 'ids': []})


DAT = boss_pics.dat_dir(ROOT)
REAL = ((game_files.GAME / 'Bundles2' / '_.index.bin').is_file() and game_files.OODLE.is_file()
        and (DAT / 'MonsterVarieties.json.gz').is_file())


@unittest.skipUnless(REAL, 'нет установленной игры, библиотеки Oodle или таблиц клиента (work/dat/<версия>)')
class RealModelsTest(unittest.TestCase):
    """Разбор настоящих моделей — пять боссов с огрехами пробы, исправленными правилами (README пробы, раздел прогона)."""

    @classmethod
    def setUpClass(cls):
        cls.files = game_files.Files()
        cls.tables = boss_pics.Tables(DAT)
        cls.recs = boss_pics.bosses(ROOT)

    def model(self, slug):
        parts, reader, idle, _held = boss_pics.assemble(self.files, self.tables, self.tables.variety(self.recs[slug]))
        return parts, reader, idle

    def test_right_bones_are_at_minus_x(self):
        """Почему картинку поворачивают: модель смотрит в −y, z вниз, а правые кости у неё со стороны −x — оси игры левые."""
        sk = boss_model.Reader(self.files).skeleton('Art/Models/MONSTERS/BoneCultists/BoneCultists_Necromancer/rig.ast')
        at = {b['name'].lower(): W[3, 0] for b, W in zip(sk['bones'], boss_model.world(sk))}
        pairs = [(at[n], at[n.replace('_l_', '_r_')]) for n in at if '_l_' in n and n.replace('_l_', '_r_') in at]
        self.assertGreater(len(pairs), 10)
        self.assertTrue(all(left > right for left, right in pairs))

    def test_bone_snake_all_meshes(self):
        """Костяной змей (Тор Гул): все семь сеток SkinMesh (у пробы — только первая рука); хвост — под землёй."""
        parts, reader, idle = self.model('tor-gul')
        meshes = {p['from'].rsplit('/', 1)[-1] for p in parts if p['depth'] == 0}
        self.assertEqual(meshes, {'GSSBArmA.sm', 'GSSBArmB.sm', 'GSSBArmC.sm', 'GSSBChest.sm', 'GSSBHead.sm',
                                  'GSSBNeck.sm', 'GSSBTail.sm'})
        self.assertEqual(idle, 'idle_01')
        z = np.concatenate([p['pos'][np.unique(p['faces'])][:, 2] for p in parts])
        self.assertGreater((z > boss_pics.GROUND).mean(), 0.05)
        self.assertIsNone(boss_pics.verdict(reader, 1.0, parts=parts))

    def test_spear_in_the_hand(self):
        """Гадюка Напуаци на карте: стойка в бою из файла действий (spear_idle_01, у пробы — caster_idle_01), копьё — со
        своей анимацией (idle_close_01) и у кисти."""
        parts, reader, idle = self.model('viper-napuatzi-map')
        self.assertEqual(idle, 'spear_idle_01')
        self.assertIn('idle_close_01', reader.subs.values())
        body = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts if p['depth'] == 0])
        spear = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts if 'Spear' in p['from']])
        # копьё — в руке: его рамка заходит в рамку тела (у пробы стояло отдельно)
        self.assertTrue(((spear.min(0) < body.max(0)) & (spear.max(0) > body.min(0))).all())
        self.assertIsNone(boss_pics.verdict(reader, 1.0, parts=parts))

    def test_things_on_the_bones_they_name(self):
        """Посох Гнилого друида — в его руке, а не над ней (кость называет сама вещь); пояс Чёрнозева — на поясе, а не у ног
        (служебная кость не в счёт)."""
        parts, _reader, _idle = self.model('rotten-druid')
        staff = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts if 'Staff' in p['from']])
        body = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts if p['depth'] == 0])
        self.assertLess(abs(staff[:, 2].mean() - body[:, 2].mean()), 60)
        parts, _reader, _idle = self.model('blackjaw')
        skirt = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts if 'BlackJawSkirt' in p['from']])
        body = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts if p['depth'] == 0])
        away = np.array([np.sqrt(((body - q) ** 2).sum(1).min()) for q in skirt[::max(1, len(skirt) // 300)]])
        self.assertGreater((away < 8).mean(), 0.6)

    def test_gem_fades_only_at_death(self):
        """Шар в руках Менмека — целый, как у Зикоатля: своим материалом он гаснет, только когда босс умирает."""
        parts, _reader, _idle = self.model('menmek') if 'menmek' in self.recs else (None, None, None)
        if parts is None:
            self.skipTest('в списке боссов ещё нет Менмека')
        self.assertEqual([p['texture'] for p in parts if p['cutout'] and 'VaalBossStatue' in p['texture']], [])

    def test_bangles_follow_the_arms(self):
        """Бодах: браслеты (attachment_bones) встают по рукам тела, а не по своей анимации с масштабом ×27 (у пробы — доска
        на полмодели)."""
        parts, reader, _idle = self.model('bodach')
        bangles = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts if 'ForearmBangles' in p['from']])
        body = np.concatenate([p['pos'][np.unique(p['faces'])] for p in parts if p['depth'] == 0])
        self.assertTrue((bangles.min(0) >= body.min(0) - 40).all() and (bangles.max(0) <= body.max(0) + 40).all())
        self.assertIsNone(boss_pics.stray(parts))

    def test_layer_lowers_the_arms(self):
        """Дориани: стойка idle_01 — неподвижная заготовка с руками в стороны; живую позу даёт добавочный слой."""
        parts, reader, idle = self.model('doryani')
        self.assertEqual((idle, reader.append), ('idle_01', 'idle_01_additive'))
        sk_path = reader.ao_info(self.tables.variety(self.recs['doryani'])['AOFiles'][0])['skeleton']
        plain = reader.skeleton(sk_path, 'idle_01')
        layered = reader.skeleton(sk_path, 'idle_01', 'idle_01_additive')
        hand = [b['name'] for b in plain['bones']].index('L_wrist_jntBnd')
        width = abs(boss_model.world(plain, 0.0)[hand][3, 0])
        self.assertLess(abs(boss_model.world(layered, 0.0)[hand][3, 0]), width * 0.75)

    @unittest.skipUnless(boss_pics.calc_path(ROOT).is_file(), 'нет расчёта сайта (work/site/src/bosses)')
    def test_ranbu_is_the_shaman_first(self):
        """«Ранбу, Бледная шаманка и Гаркам, дубина Ранбу»: две картинки по порядку имени — шаманка, потом великан (в ids
        файла ударов первым стоит великан: по нему одна картинка была бы чужой)."""
        ids, _why = boss_pics.boss_ids({'ranbu-the-pale-shaman': self.recs['ranbu-the-pale-shaman']}, self.tables,
                                       boss_pics.site_parts(boss_pics.calc_path(ROOT)))
        self.assertEqual([i.rsplit('/', 1)[-1] for i in ids['ranbu-the-pale-shaman']],
                         ['CannibalTribeShamanLandmarkNamed', 'CannibalTribeGiantLandmarkNamed'])

    def test_witch_is_framed_by_the_body(self):
        """Ведьма-болотница: посох в два её роста — кадр по телу, посох уходит за край."""
        parts, _reader, _idle = self.model('ignagduk')
        body = boss_pics.body_frame(parts)
        self.assertTrue(body)
        self.assertEqual({p['attach'][1].rsplit('/', 1)[-1] for p, b in zip(parts, body) if not b},
                         {'IgnagdukBogWitchWeapon.ao'})

    @unittest.skipUnless(boss_pics.calc_path(ROOT).is_file(), 'нет расчёта сайта (work/site/src/bosses)')
    def test_sulphite_golem_has_its_own_texture(self):
        """Магманор и Сульфирокс — одна сетка; Сульфирокс подменяет материал частей в своём .ao — своя текстура."""
        ids, _why = boss_pics.boss_ids({'magmanore': self.recs['magmanore']}, self.tables,
                                       boss_pics.site_parts(boss_pics.calc_path(ROOT)))
        tex = []
        for vid in ids['magmanore']:
            parts, _r, _i, _h = boss_pics.assemble(self.files, self.tables, self.tables.mv[vid])
            tex.append({p['texture'].rsplit('/', 1)[-1] for p in parts})
        self.assertEqual(len(tex), 2)
        self.assertNotEqual(tex[0], tex[1])

    def test_old_formats_of_held_things(self):
        """Кедрон: скелет топора — .ast версии 9; Бейра: серп — старая .fmt версии 7; обе вещи собраны."""
        parts, reader, _idle = self.model('caedron')
        self.assertFalse([n for n in reader.notes if n[0] == 'attach-failed'])
        self.assertTrue(any('SunClanCleaver' in p['from'] for p in parts))
        parts, reader, _idle = self.model('beira-of-the-rotten-pack')
        self.assertFalse([n for n in reader.notes if n[0] == 'attach-failed'])
        self.assertTrue(any(p['from'].endswith('ForestHagSickle.fmt') for p in parts))

    def test_worn_things_stand_as_the_file_says(self):
        """Палица Тормунда висит со своим размером 0,9 и сдвигом 6,35 вдоль кости — с закона ткани 2; у снятых раньше всё по-прежнему."""
        def mace(law):
            reader = boss_model.Reader(self.files)
            reader.law = law
            part = next(p for p in reader.parts_of('Metadata/Monsters/CourtGuards/Conquerors/Knight/CourtGuardMissionKnight.ao') if p['from'].endswith('MissionKnightWeapon.fmt'))
            return part['pos']
        was, now = mace(1), mace(2)
        self.assertAlmostEqual(np.linalg.norm(now - now.mean(0), axis=1).max() / np.linalg.norm(was - was.mean(0), axis=1).max(), 0.9, places=4)

    def test_bosses_that_had_no_picture(self):
        """Косис (материалы из папки эффектов), Олрот (юбка — .smd версии 2) и Ануб (первая стойка под землёй) собираются."""
        def built(vid):
            parts, reader, idle, _h = boss_pics.assemble(self.files, self.tables, self.tables.mv['Metadata/Monsters/' + vid])
            self.assertFalse([n for n in reader.notes if n[0] in ('attach-failed', 'shape-skipped')], vid)
            self.assertTrue(boss_pics.above(parts), vid)
            return parts, idle
        parts, _idle = built('LeagueDelirium/DeliriumDemonBossFinal')
        self.assertEqual(len(parts), 5)
        parts, _idle = built('LeagueExpeditionNew/Olroth/Olroth')
        skirt = [p for p in parts if p['from'].endswith('JamanratheGreat_Skirt.sm')]
        self.assertTrue(skirt)
        self.assertLess(max(np.ptp(p['pos'][:, 2]) for p in skirt), 160)
        self.assertEqual(built('LeagueIncursionNew/Garrison/ShakariPinata')[1], 'idle_01')

    def test_hood_sits_on_the_head(self):
        """Плащи Медведя и Тиберия крепятся группой костей: голова плаща стоит там, где голова тела (раньше капюшон сползал
        набок и закрывал лицо)."""
        for vid in ('Metadata/Monsters/LeagueExpeditionNew/Medved/MedvedBoss',
                    'Metadata/Monsters/TwilightOrderSoldiers/TwilightOrderGuardBoss'):
            seen, real = [], boss_model.skin
            with mock.patch.object(boss_model, 'skin', lambda pos, bones, w, a, b: seen.append((len(b), b)) or real(pos, bones, w, a, b)):
                parts, reader, _idle, _h = boss_pics.assemble(self.files, self.tables, self.tables.mv[vid])
            cloak = next(p['attach'][1] for p in parts if 'cloak' in p.get('attach', ('', ''))[1].lower())
            names = lambda ao: [b['name'] for b in reader.skeleton(reader.ao_info(ao)['skeleton'])['bones']]
            mine, his = names(cloak), names(self.tables.mv[vid]['AOFiles'][0])
            body = next(w for n, w in seen if n == len(his))
            pose = next(w for n, w in seen if n == len(mine))
            chest = body[his.index('chest_jntBnd')]
            for bone in ('head_jntBnd', 'neck_jntBnd', 'L_shoulder_jntBnd'):
                self.assertTrue(np.allclose(pose[mine.index(bone)] @ chest, body[his.index(bone)], atol=0.01), (vid, bone))

    def test_skirt_lies_over_the_legs(self):
        """Олрот: полы юбки — ткань по данным игры (сетка физики, закреплённые точки, капсулы ног): ни одна точка не внутри ног
        и не под землёй."""
        seen, real = [], boss_model.fall
        with mock.patch.object(boss_model, 'fall', lambda x, tri, pins, rest, balls, *a, **k: seen.append((real(x, tri, pins, rest, balls, *a, **k), pins, balls)) or seen[-1][0]):
            boss_pics.assemble(self.files, self.tables, self.tables.mv['Metadata/Monsters/LeagueExpeditionNew/Olroth/Olroth'])
        self.assertTrue(any(len(x) == 66 for x, _p, _b in seen))
        for x, pins, balls in seen:
            self.assertEqual(len(balls), 6)
            free = np.setdiff1d(np.arange(len(x)), pins)
            self.assertLess(x[free, 2].max(), 0.0)
            for a, ra, b, rb in balls:
                s = np.clip((x - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
                deep = ra + s * (rb - ra) - np.linalg.norm(x - (a + s[:, None] * (b - a)), axis=1)
                self.assertLess(deep[free].max(), 0.5)

    def test_executioner_holds_the_guillotine(self):
        """Палач и Воплощение Смерти: гильотина (часть GuillotineWeaponShape, цвет — в ColourSpecular_TEX) на снимке;
        частей «без цвета» у модели больше нет."""
        for slug in ('executioner', 'incarnation-of-death'):
            parts, reader, _idle = self.model(slug)
            self.assertIn('GuillotineWeapon_ColourSpecular_BC7.dds', [p['texture'].rsplit('/', 1)[-1] for p in parts], slug)
            self.assertFalse([n for n in reader.notes if n[0] == 'shape-skipped' and n[3] == 'no-colour'], slug)

    def test_crow_bell_stays_hidden(self):
        """Чёрная ворона и Колокольщик: цвет колокола (bellSpecularc.mat, тот же вид материала) теперь узнаётся, но
        колокол .ao прячет (hide_segments), а сценарий не показывает — на снимке его нет, как и было."""
        for slug in ('black-crow', 'crowbell'):
            parts, reader, _idle = self.model(slug)
            self.assertTrue(reader.colour_texture('Art/Textures/Monsters/BellCrow/bellSpecularc.mat'))
            self.assertFalse([p for p in parts if 'bell_ColourSpecular' in p['texture']], slug)
            self.assertEqual(sorted(n[3] for n in reader.notes if n[0] == 'shape-hidden'),
                             ['Bell_ClapperShape', 'Bell_mainShape'], slug)
            self.assertEqual(len(parts), 2, slug)

    def test_ghost_is_whole_in_the_fight(self):
        """Лакланн вечностенающий: .ao прячет все 11 частей призрака, а сценарий с началом боя показывает их все
        (ShowAllMeshSegments) — снимок как был, все части на месте (иначе картинки у босса не стало бы)."""
        parts, reader, _idle = self.model('lachlann-of-endless-lament')
        self.assertTrue(reader.shows['all'])
        self.assertEqual(len([p for p in parts if p['from'].endswith('BitterGuyGhost.sm')]), 11)
        self.assertFalse([n for n in reader.notes if n[0] == 'shape-hidden'])

    def test_amulet_hidden_by_names_with_bars(self):
        """Дориани в прошлом: имена частей с «|» читаются, амулет сетки тела (его прячет .ao, сценарий не показывает) не
        рисуется — амулет на нём один, навесное ожерелье (Necklace.ao), а не два друг в друге."""
        parts, reader, _idle = self.model('doryani')
        self.assertEqual(sorted(n[3] for n in reader.notes if n[0] == 'shape-hidden'),
                         ['amuletShape', 'amulet_glassShape', 'amulet_necklaceShape'])
        self.assertFalse([n for n in reader.notes if n[0] == 'hide-unread'])
        amulets = {p['from'].rsplit('/', 1)[-1] for p in parts if 'Amulet' in p['texture']}
        self.assertEqual(amulets, {'Necklace.sm'})


if __name__ == '__main__':
    unittest.main()
