# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Эффекты ударов в петлях боссов (catalog/boss_fx.py и effect_*.py): правила чтения графов, счёта частиц, света и наложения —
на маленьких примерах, сделанных вручную; настоящие удары Гориана — из установленной игры (нет игры или таблиц — пропуск).

Запуск: python -X utf8 -m unittest catalog.test_boss_fx"""
import json
import math
import re
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import boss_clips as bc  # noqa: E402
import boss_fx as F  # noqa: E402
import boss_pics  # noqa: E402
import effect_draw as D  # noqa: E402
import effect_graph as G  # noqa: E402
import effect_light as L  # noqa: E402
import effect_old as O  # noqa: E402
import effect_sim as X  # noqa: E402
import game_files  # noqa: E402

LOOK = [0.0, 0.0, 200.0]


def graph(nodes, links=()):
    """Граф из коротких записей: узел — (тип, номер, этап, прочее), связь — ((тип, номер, выход), (тип, номер, вход, этап))."""
    return G.Graph('проба', {
        'nodes': [dict({'type': t, 'index': i, 'stage': s}, **more) for t, i, s, more in nodes],
        'links': [{'src': {'type': a, 'index': i, 'variable': v, 'stage': ''.join(own)}, 'dst': {'type': b, 'index': j, 'variable': w, 'stage': s}}
                  for (a, i, v, *own), (b, j, w, s) in links]})


def answer(g, key, values=None, env=None, lib=None):
    """Ответ одного узла графа g со значениями материала values."""
    inst = G.Inst(g, values, 1)
    return G.Run(lib or types.SimpleNamespace(skip=lambda *a: None, recipe=2), [inst], {}, env or X.Env()).node(inst, key)


def paint_of(meta, stage='Texturing', **colours):
    """Граф, который красит: AlbedoColor, EmissiveColor и другие — ровным цветом; meta — способ рисования."""
    nodes, links = [], []
    for i, (name, value) in enumerate(colours.items()):
        nodes += [('ConstantFloat4', i, '', {'parameters': [{'value': list(value)}]}), (name, 0, stage, {})]
        links.append((('ConstantFloat4', i, 'output'), (name, 0, 'input', stage)))
    g = graph(nodes, links)
    g.meta.update(meta)
    return g


def shop(**materials):
    """Библиотека из готовых графов: материал — список графов."""
    said = []
    return types.SimpleNamespace(recipe=1, gain={}, shade={}, matt={}, bright={}, veil={}, dim={}, away={}, over=None, above=0.0, said=said, skipped={}, skip=lambda inst, why: said.append(why),
                                 material=lambda path, start=100: [G.Inst(g, None, start + k) for k, g in enumerate(materials[path])])


SHINE = {'overriden_blend_mode': 'Additive', 'lighting_disabled': True}


class GraphTest(unittest.TestCase):
    def test_picture_that_nobody_named(self):
        """Картинку не назвали ни граф, ни материал — она чёрная; назвали, но она не прочиталась — серая. Связкам с recipe 1 серая и
        неназванная: так они сняты."""
        key, env = ('SampleInputTexture', 0, ''), X.Env()
        env.texture = lambda path, srgb: None
        for recipe, named, seen in ((2, None, 0.0), (2, 'нет.dds', 0.5), (1, None, 0.5), (1, 'нет.dds', 0.5)):
            g = graph([('InputTexture', 0, '', {'parameters': [{'srgb': False}], 'custom_parameter': 'Шум'}), key + ({'parameters': [{}]},)],
                      [(('InputTexture', 0, 'out_texture'), ('SampleInputTexture', 0, 'in_texture', ''))])
            out = answer(g, key, [{'name': 'Шум', 'parameters': [{'path': named}]}] if named else None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=recipe))
            self.assertEqual(out['color'].a.tolist(), [[seen] * 4])

    def test_graph_asks_how_the_layer_is_laid(self):
        """Мягкий край умножает сам цвет только там, где он уже умножен на непрозрачность."""
        env, key = X.Env(), ('IsBlendModePremultipliedAlphaBlend', 0, '')
        for mode, yes in ((None, False), ('AlphaBlend', False), ('PremultipliedAlphaBlend', True)):
            env.mode = mode
            self.assertEqual(bool(answer(graph([key + ({},)]), key, None, env).a[0, 0]), yes)

    def test_turned_thing_knows_its_axes(self):
        """Предмет повёрнут — графы видят его поворот: свет трубки луча считается вдоль неё самой. Кто стоит прямо, поворота не называет."""
        env, rows = X.Env(), [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]
        read = lambda name: answer(graph([(name, 0, '', {})]), (name, 0, ''), None, env)
        self.assertEqual(read('ModelTransformDecompose')['rotation'].a.tolist(), [[1, 0, 0, 0, 1, 0, 0, 0, 1]])
        env.rows, env.origin, env.scale = np.array(rows), (5.0, 6.0, 7.0), 2.0
        self.assertEqual(read('ModelTransformDecompose')['rotation'].a.reshape(3, 3).tolist(), rows)
        self.assertEqual(read('ObjectTransform').a.reshape(4, 4).tolist(), [[0, 2, 0, 0], [-2, 0, 0, 0], [0, 0, 2, 0], [5, 6, 7, 1]])
        env.grow = np.array([1.0, 0.25, 1.0])                                                       # луч втрое-вчетверо короче, чем в файле
        self.assertEqual(read('ObjectTransform').a.reshape(4, 4).tolist(), [[0, 2, 0, 0], [-0.5, 0, 0, 0], [0, 0, 2, 0], [5, 6, 7, 1]])
        self.assertEqual(read('ModelTransformDecompose')['scale'].a.tolist(), [[2.0, 0.5, 2.0]])      # на эту меру игра умножает рисунок луча
        was = answer(graph([('ModelTransformDecompose', 0, '', {})]), ('ModelTransformDecompose', 0, ''), None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=1))
        self.assertEqual(was['rotation'].a.reshape(3, 3).tolist(), np.eye(3).tolist())             # связки с recipe 1 сняты без поворота
        self.assertEqual(was['scale'].a.tolist(), [[1.0, 1.0, 1.0]])

    def test_empty_parameter_is_zero(self):
        """Параметр не назван — число графа; назван пустым — ноль: файлы игры нулей не пишут."""
        g = graph([('ConstantFloat', 0, '', {'parameters': [{'value': 5.0}], 'custom_parameter': 'Сила'})])
        key = ('ConstantFloat', 0, '')
        self.assertEqual(answer(g, key).a[0, 0], 5.0)
        self.assertEqual(answer(g, key, [{'name': 'Сила', 'parameters': [{}]}]).a[0, 0], 0.0)
        self.assertEqual(answer(g, key, [{'name': 'Сила', 'parameters': [{'value': 2.0}]}]).a[0, 0], 2.0)
        self.assertEqual(answer(g, key, [{'name': 'Другое', 'parameters': [{}]}]).a[0, 0], 5.0)

    def test_curves(self):
        self.assertEqual(float(G.Curve({'points': []}).at(np.array([0.4]))[0]), 1.0)          # нетронутый множитель
        line = G.Curve({'points': [{'time': 0.0, 'value': 2.0, 'type': 'Linear'}, {'time': 1.0, 'value': 4.0, 'type': 'Linear'}]})
        np.testing.assert_allclose(line.at(np.array([0.0, 0.25, 1.0, 3.0])), [2.0, 2.5, 4.0, 4.0])
        soft = G.Curve({'points': [{'time': 0.0, 'value': 0.0, 'type': 'Flat'}, {'time': 1.0, 'value': 1.0, 'type': 'Flat'}]})
        self.assertLess(float(soft.at(np.array([0.1]))[0]), 0.05)
        same = G.Curve({'points': [{'time': 0.0, 'value': 0.0, 'type': 'Smooth'}, {'time': 1.0, 'value': 1.0, 'type': 'Smooth'}]})
        x = np.array([0.1, 0.5, 0.8])
        np.testing.assert_allclose(same.at(x), soft.at(x))                                     # Smooth на концах полог
        own = G.Curve({'points': [{'time': 0.0, 'value': 0.0, 'type': 'CustomSmooth', 'dt': 1.0}, {'time': 1.0, 'value': 1.0, 'type': 'Custom', 'left_dt': 1.0}]})
        np.testing.assert_allclose(own.at(x), x)
        mid = G.Curve({'points': [{'time': 0.0, 'value': 0.0, 'type': 'Linear'}, {'time': 0.5, 'value': 0.8, 'type': 'Smooth'}, {'time': 1.0, 'value': 1.0, 'type': 'Linear'}]})
        self.assertAlmostEqual((float(mid.at(np.array([0.501]))[0]) - float(mid.at(np.array([0.499]))[0])) / 0.002, 1.0, places=2)

    def test_smooth_step(self):
        x = np.array([0.0, 0.3, 0.7, 1.0])
        np.testing.assert_allclose(G.smooth_step(x, 0.0, 0.0), x, atol=1e-9)
        np.testing.assert_allclose(G.smooth_step(x, 0.5, 0.0), x, atol=1e-9)
        hard = G.smooth_step(x, 0.5, 1.0)
        self.assertLess(hard[1], 0.01)
        self.assertGreater(hard[2], 0.99)
        np.testing.assert_allclose(G.smooth_step(x, 0.7, 0.5), [0.0, 0.7 * (3 / 7) ** 3, 0.7, 1.0], atol=1e-9)
        self.assertAlmostEqual(float(G.smooth_step(np.array([1.0]), 1.5, 0.5)[0]), 1.5 * (1 / 1.5) ** 3)      # середина за краем: до неё не доходит

    def test_power_of_a_negative_base(self):
        self.assertAlmostEqual(float(G._pow(np.array([-0.5]), 2.0)[0]), 0.25)
        self.assertTrue(np.isfinite(G._pow(np.array([0.0]), -1.0)[0]))

    def test_hue(self):
        red = np.array([[1.0, 0.0, 0.0]])
        np.testing.assert_allclose(G.turn_hue(0.0, 0.5, 0.5, red), red, atol=1e-9)
        np.testing.assert_allclose(G.turn_hue(120.0, 0.5, 0.5, red), [[0.0, 1.0, 0.0]], atol=1e-9)
        r, g, b = G.turn_hue(1.113 * 360.0, 0.5, 0.5, red)[0]
        self.assertTrue(r > g > 0 > b)

    def test_transform_and_places(self):
        """Место кости — сдвиг строкой на поворот; векторы игры — строки."""
        W = np.array([[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
        np.testing.assert_allclose(np.array([1.0, 0.0, 0.0]) @ W, [0.0, 1.0, 0.0])
        q = G.quat_axis(np.array([[0.0, 0.0, 1.0]]), np.array([[math.pi / 2]]))
        np.testing.assert_allclose(G.quat_rotate(np.array([[1.0, 0.0, 0.0]]), q), [[0.0, 1.0, 0.0]], atol=1e-9)

    def test_ground_relief(self):
        """Рельеф земли — из текстуры, названной в разборе: по нему рвутся края волн. Нет текстуры — ровный пол."""
        g = graph([('ConstantFloat2', 0, '', {'parameters': [{'value': [0.25, 0.25]}]}), ('SampleTileGroundNormalTexture', 0, '', {'parameters': [{}]})],
                  [(('ConstantFloat2', 0, 'output'), ('SampleTileGroundNormalTexture', 0, 'uv', ''))])
        env, asked = X.Env(), []
        picture = [np.tile(np.array([[[0.8, 0.3, 0.6, 0.2]]], np.float32), (4, 4, 1))]
        env.texture = lambda path, srgb: asked.append((path, srgb)) or picture
        env.sample = lambda run, tex, uv, d, lod=None: np.tile(tex[0][0, 0], (len(uv), 1))
        lib = types.SimpleNamespace(recipe=1, relief='земля.dds', skip=lambda *a: None)
        got = answer(g, ('SampleTileGroundNormalTexture', 0, ''), env=env, lib=lib)
        self.assertEqual(asked, [('земля.dds', False)])
        np.testing.assert_allclose(got['normal'].a[0], [0.8, 0.3], atol=1e-6)
        self.assertAlmostEqual(float(got['ambient_occlusion'].a[0, 0]), 0.6, places=5)

    def test_picture_held_at_its_edge(self):
        """Где игра не повторяет рисунок, за краем стоит его крайняя точка: кольцу волны иначе достались бы лучи из середины. Какие оси
        держать, говорит имя выборки в узле графа; связкам с recipe 1 рисунок повторяется всегда."""
        img = np.repeat(np.linspace(0.0, 1.0, 8, dtype=np.float32)[:, None, None], 4, 2) * np.ones((1, 8, 1), np.float32)      # темно сверху, светло снизу
        spot = np.array([[0.5, -0.4], [0.5, 1.4], [0.5, 0.5]])
        np.testing.assert_allclose(D.bilinear(img, spot, (False, True))[:, 0], [0.0, 1.0, 0.5], atol=1e-6)
        self.assertGreater(D.bilinear(img, spot)[0, 0], 0.5)
        across = np.array([[-0.3, 0.0625], [1.3, 0.0625]])
        np.testing.assert_allclose(D.bilinear(img.transpose(1, 0, 2), across, (True, False))[:, 0], [0.0, 1.0], atol=1e-6)
        named = lambda name: G.Inst(graph([('SampleTexture', 0, '', {'parameters': [{'path': 'a.dds'}, {'value': name}]})]), None, 1)
        run = lambda recipe: types.SimpleNamespace(lib=types.SimpleNamespace(recipe=recipe))
        self.assertEqual([G._edges(run(2), named(n), ('SampleTexture', 0, '')) for n in ('SamplerLinearWrapClampWrap', 'SamplerLinearClamp', 'SamplerLinearWrap')], [(False, True), (True, True), None])
        self.assertIsNone(G._edges(run(1), named('SamplerLinearClamp'), ('SampleTexture', 0, '')))

    def test_two_pictures_in_one_file(self):
        """SampleTextureAtlas2: rgba0 — левая половина файла, rgba1 — та же точка правой; картинка повторяется в своей половине."""
        g = graph([('ConstantFloat2', 0, '', {'parameters': [{'value': [1.5, 0.25]}]}), ('SampleTextureAtlas2', 0, '', {'parameters': [{'path': 'две.dds'}]})],
                  [(('ConstantFloat2', 0, 'output'), ('SampleTextureAtlas2', 0, 'uv', ''))])
        env = X.Env()
        env.texture = lambda path, srgb: path
        env.sample = lambda run, tex, uv, d, lod=None: np.concatenate([uv, uv * 0], 1)
        got = answer(g, ('SampleTextureAtlas2', 0, ''), env=env)
        np.testing.assert_allclose([got['rgba0'].a[0], got['rgba1'].a[0]], [[0.25, 0.25, 0, 0], [0.75, 0.25, 0, 0]], atol=1e-6)

    def test_dust_keeps_its_brightness(self):
        """У зоны берётся оттенок пыли, яркость у всех боссов одна."""
        lib = G.Library(None)
        for zone in ((0.55, 0.33, 0.22), (0.1, 0.1, 0.1), (0.0, 0.0, 0.0)):
            lib.zone(zone)
            self.assertAlmostEqual(sum(lib.dust) / 3, G.DUST if sum(zone) else 0.0, places=6)
            self.assertAlmostEqual(sum(lib.stone) / 3, G.STONE if sum(zone) else 0.0, places=6)
            self.assertAlmostEqual(sum(lib.soil) / 3, G.SOIL if sum(zone) else 0.0, places=6)
        lib.zone((0.6, 0.3, 0.3))
        self.assertAlmostEqual(lib.dust[0] / lib.dust[1], 2.0)
        plain = lib.dust, lib.stone, lib.soil                    # правило связки прибавляет света только пыли
        lib.zone((0.6, 0.3, 0.3), 4.0)
        np.testing.assert_allclose([lib.dust, lib.stone, lib.soil], [np.multiply(plain[0], 4.0), plain[1], plain[2]])

    def test_share_of_a_graphs_light(self):
        """Граф добавляет к свечению только свою долю; то, что светило до него, прежнее."""
        first, second = (G.Inst(paint_of({}, EmissiveColor=v), None, k) for k, v in enumerate(((0.2, 0.2, 0.2, 0.0), (1.2, 0.2, 0.0, 0.0))))
        second.gain = 0.5
        run = G.Run(shop(), [first, second], {}, X.Env())
        run.stage('Texturing')
        np.testing.assert_allclose(run.state['EmissiveColor'].a[0, :3], [0.7, 0.2, 0.1])

    def test_part_of_a_mesh(self):
        """Кусок целой сетки знает своё место и размер; лишний номер — не кусок."""
        g = graph([('ConstantUInt', 0, '', {'parameters': [{'value': 1}]}), ('GetVertexGroup', 0, '', {}), ('ConstantUInt', 1, '', {'parameters': [{'value': 5}]}), ('GetVertexGroupBindingPose', 0, '', {})],
                  [(('ConstantUInt', 0, 'output'), ('GetVertexGroup', 0, 'index', '')), (('ConstantUInt', 1, 'output'), ('GetVertexGroupBindingPose', 0, 'index', ''))])
        env = X.Env()
        env.groups = np.array([[1.0, 2, 3], [4, 5, 6]]), np.array([[0.1, 0.1, 0.1], [0.3, 0.2, 0.1]])
        got = answer(g, ('GetVertexGroup', 0, ''), env=env)
        np.testing.assert_allclose((got['position'].a[0], got['scale'].a[0]), ([4, 5, 6], [0.3, 0.2, 0.1]))
        self.assertTrue(got['valid'].a[0, 0])
        self.assertFalse(answer(g, ('GetVertexGroupBindingPose', 0, ''), env=env)['valid'].a[0, 0])
        self.assertRaises(G.NoNode, answer, g, ('GetVertexGroup', 0, ''))

    def test_small_nodes(self):
        """Простые узлы молний и камней: прямая через две точки, разность с числом, три числа — вектором, край луча."""
        line = G._on_line(np.array([[1.0, 0.0]]), np.array([[3.0, 1.0]]), np.array([[1.0], [2.0], [5.0]]))
        np.testing.assert_allclose(line[:, 0], [0.0, 0.5, 2.0])
        g = graph([('ConstantFloat', 0, '', {'parameters': [{'value': 5.0}]}), ('SubtractConst', 0, '', {'parameters': [{'value': 2.0}]}),
                   ('CoordsToFloat3', 0, '', {}), ('ConstantVertex4', 0, '', {'parameters': [{'value': [1.0, 2.0, 3.0, 4.0]}]})],
                  [(('ConstantFloat', 0, 'output'), ('SubtractConst', 0, 'a', '')), (('ConstantFloat', 0, 'output'), ('CoordsToFloat3', 0, 'y', '')),
                   (('SubtractConst', 0, 'output'), ('CoordsToFloat3', 0, 'z', ''))])
        np.testing.assert_allclose(answer(g, ('CoordsToFloat3', 0, '')).a, [[0.0, 5.0, 3.0]])
        np.testing.assert_allclose(answer(g, ('ConstantVertex4', 0, '')).a, [[1.0, 2.0, 3.0, 4.0]])
        ray, view = np.array([[0.0, 1.0, 0.0]]), np.array([[0.0, 0.0, 1.0]])                    # луч вдоль y, смотрим вдоль z
        edge = lambda n: float(G.ray_edge(np.array([n], float), view, ray)[0, 0])
        self.assertAlmostEqual(edge([0.0, 0.0, -1.0]), 1.0)                                       # середина луча
        self.assertAlmostEqual(edge([1.0, 0.0, 0.0]), 0.0)                                        # край
        self.assertAlmostEqual(edge([0.0, 1.0, 0.0]), 0.0)                                        # торец, видимый сбоку
        self.assertAlmostEqual(edge([0.6, 0.0, -0.8]), 0.4)

    def test_nodes_of_the_statue(self):
        """Узлы лучей и искр статуи: угол, ближайшая точка коробки, толчок в точку тела, прежнее проявление, ветер."""
        near = G._box_near(None, None, np.array([[3.0, 0.2, 0.0], [0.4, 0.0, 0.1]]), np.zeros((1, 3)), np.array([[2.0, 2.0, 2.0]]), np.array([[0.0, 0.0, 0.0, 1.0]]))
        np.testing.assert_allclose(near['output'], [[1.0, 0.2, 0.0], [1.0, 0.0, 0.1]])
        np.testing.assert_allclose(near['normal'], [[1.0, 0.0, 0.0]] * 2)
        self.assertEqual(near['inside_box'].ravel().tolist(), [False, True])
        blow = G._point_blow(None, None, np.zeros((1, 3)), np.array([[0.0, 0.0, 0.0], [-2.0, 0.0, 0.0]]), np.array([[1e-4, 2e-4, 0.0]]), np.array([[1.0]]))
        np.testing.assert_allclose(blow['velocity'], [[1.0, 2.0, 0.0], [1.0, 0.0, 0.0]], atol=1e-9)
        np.testing.assert_allclose(blow['angular_velocity'], [[0.0, 0.0, 0.0], [0.0, 0.0, -1.0]], atol=1e-9)      # поперёк плеча — вращение
        g = graph([('ConstantFloat4', 0, '', {'parameters': [{'value': [1.0, 0.0, 0.0, 0.8]}]}), ('FadeByTime', 0, 'Texturing', {'parameters': [{'value': [2.0, 1.0, 0.5, 0.0]}]})],
                  [(('ConstantFloat4', 0, 'output'), ('FadeByTime', 0, 'in_albedo', 'Texturing'))])

        def shown(t):
            env = X.Env()
            env.t1 = t
            return round(float(answer(g, ('FadeByTime', 0, 'Texturing'), env=env)['out_albedo'].a[0, 3]), 6)
        self.assertEqual([shown(t) for t in (0.0, 0.25, 1.0, 2.5, 3.0, 9.0)], [0.0, 0.4, 0.8, 0.8, 0.3, -0.2])      # набирает, держит, сходит

    def test_own_random_numbers(self):
        """Свои случайные числа узла: у каждой частицы — свои, при повторе — те же, у вещи — одно на всю."""
        g = graph([('UniqueRandomValue', 0, '', {}), ('UniqueRandomValue', 1, '', {}), ('ObjectSeed', 0, '', {})])
        env = X.Env()
        env.seed = 0.37
        run = G.Run(types.SimpleNamespace(recipe=1, skip=lambda *a: None), [G.Inst(g, None, 1)], {'@seed': G.V(G.PART, np.array([[0.1], [0.2], [0.1]]))}, env)
        a, b = (run.node(run.insts[0], ('UniqueRandomValue', i, '')).a for i in (0, 1))
        self.assertEqual(a.shape, (3, 3))
        np.testing.assert_array_equal(a[0], a[2])
        self.assertTrue((np.abs(a[0] - a[1]) > 1e-6).all() and (np.abs(a[0] - b[0]) > 1e-6).all())
        self.assertTrue(((a >= 0) & (a < 1)).all())
        self.assertEqual(float(run.node(run.insts[0], ('ObjectSeed', 0, '')).a[0, 0]), 0.37)
        env.lines = {G.SHARE: 0.25}
        g = graph([('AnimationData', 0, '', {})])
        self.assertEqual(float(answer(g, ('AnimationData', 0, ''), env=env)['animation_percent'].a[0, 0]), 0.25)

    def test_pictures_in_a_circle(self):
        """Огонь по кругу: последний кадр перетекает в первый, целая часть номера ничего не меняет."""
        size = np.array([[2.0, 2.0]])
        a, b, w = G._looped(np.array([[0.0], [0.875], [3.875]]), size)
        np.testing.assert_allclose(np.concatenate([a, b, w], 1), [[0, 1, 0], [3, 0, 0.5], [3, 0, 0.5]])
        a, b, w = G._frames(np.array([[1.0]]), size)                                              # а один раз — до последнего
        np.testing.assert_allclose([a[0, 0], b[0, 0]], [3, 3])

    def test_unknown_node_leaves_the_graph_out(self):
        """Узел, которого читатель не знает, выключает свой граф — и он назван; остальные графы работают."""
        g = graph([('НеизвестныйУзел', 0, '', {}), ('AlbedoColor', 0, 'Texturing', {})],
                  [(('НеизвестныйУзел', 0, 'output'), ('AlbedoColor', 0, 'input', 'Texturing'))])
        lib = G.Library(None)
        inst = G.Inst(g, None, 1)
        run = G.Run(lib, [inst], {}, X.Env())
        run.stage('Texturing')
        self.assertTrue(inst.dead)
        self.assertEqual(lib.skipped, {('проба', 'НеизвестныйУзел'): 1})
        self.assertNotIn('AlbedoColor', run.state)


    def known(self, nodes, links, key, env=None, recipe=3):
        """Ответ узла в связке с этим recipe."""
        return answer(graph(nodes, links), key, None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=recipe))

    def test_turn_and_back(self):
        """Поворот строками — обратно в четвёрку чисел: тот же, и на пол-оборота тоже."""
        for q in ([0.1, -0.2, 0.3, 0.9], [0.0, 0.0, 1.0, 0.0], [0.5, 0.5, -0.5, -0.5], [1.0, 0.0, 0.0, 0.0]):
            q = np.array(q) / np.linalg.norm(q)
            got = G.quat_of(G.quat_rows(q[None]))
            self.assertGreaterEqual(got[3], 0.0)
            self.assertAlmostEqual(abs(float(got @ q)), 1.0, places=9)

    def test_nodes_of_the_reaper(self):
        """Матрица раскладывается на место, размер и поворот, матрицы перемножаются, целое выбирается по условию; стен на полу съёмки нет."""
        env = X.Env()
        env.origin, env.scale, env.rows = (5.0, 6.0, -7.0), 2.0, [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]      # четверть оборота
        got = self.known([('ObjectTransform', 0, '', {}), ('Decompose4x4', 0, '', {})], [(('ObjectTransform', 0, 'output'), ('Decompose4x4', 0, 'input', ''))], ('Decompose4x4', 0, ''), env)
        np.testing.assert_allclose(got['position'].a, [[5.0, 6.0, -7.0]])
        np.testing.assert_allclose(got['scale'].a, [[2.0, 2.0, 2.0]])
        np.testing.assert_allclose(G.quat_rows(got['rotation_quat'].a)[0], np.ravel(env.rows), atol=1e-6)
        twice = self.known([('ModelTransformDecompose', 0, '', {}), ('Multiply3x3', 0, '', {})],
                           [(('ModelTransformDecompose', 0, 'rotation'), ('Multiply3x3', 0, k, '')) for k in 'ab'], ('Multiply3x3', 0, ''), env)
        np.testing.assert_allclose(twice.a, [[-1, 0, 0, 0, -1, 0, 0, 0, 1]], atol=1e-6)
        for on, want in ((True, 8), (False, 3)):
            pick = [('ConstantBool', 0, '', {'parameters': [{'value': on}]})] + [('ConstantInt', i, '', {'parameters': [{'value': v}]}) for i, v in enumerate((3, 8))]
            links = [(('ConstantBool', 0, 'output'), ('SelectInt', 0, 'condition', ''))] + [(('ConstantInt', i, 'output'), ('SelectInt', 0, k, '')) for i, k in enumerate('ab')]
            self.assertEqual(int(self.known(pick + [('SelectInt', 0, '', {})], links, ('SelectInt', 0, '')).a[0, 0]), want)
        self.assertEqual(float(self.known([('SceneCollidersLineOfSight', 0, '', {})], [], ('SceneCollidersLineOfSight', 0, '')).a[0, 0]), 1.0)
        self.assertEqual(float(self.known([('SceneColliderCollisionPlane', 0, '', {})], [], ('SceneColliderCollisionPlane', 0, ''))['collision'].a[0, 0]), 0.0)

    def test_node_known_since(self):
        """Узел, разобранный позже, — только связкам с новым recipe: у снятых раньше граф с ним по-прежнему пропущен, и картинка та же."""
        nodes = [('ConstantFloat4', 0, '', {'parameters': [{'value': [0.0, 3.0, 0.0, 4.0]}]}), ('Normalize4', 0, '', {})]
        links = [(('ConstantFloat4', 0, 'output'), ('Normalize4', 0, 'input', ''))]
        np.testing.assert_allclose(self.known(nodes, links, ('Normalize4', 0, '')).a, [[0.0, 0.6, 0.0, 0.8]], atol=1e-6)
        with self.assertRaises(G.NoNode):
            self.known(nodes, links, ('Normalize4', 0, ''), recipe=2)
        self.assertEqual({n for n in G.SINCE if not (n in G.OPS or n in G.SOURCES or n in G.LAZY or n in D.DrawEnv.nodes)}, set())

    def test_four_numbers_from_the_game(self):
        """DynamicFloat4 — четыре числа, которые задаёт игра (ветер места): пока их никто не задал, они из графа, а не названные и там — ноль."""
        env, key = X.Env(), ('DynamicFloat4', 0, '')
        env.lines = {'ветер': [1.0, 2.0, 3.0, 4.0]}
        one = lambda name, own: self.known([key + ({'custom_dynamic': [{'name': name, 'default_parameter': own}]},)], [], key, env).a.tolist()
        self.assertEqual((one('ветер', {}), one('другой', {'value': [0.0, 0.5, 0.0, 1.0]}), one('другой', {})), ([[1.0, 2.0, 3.0, 4.0]], [[0.0, 0.5, 0.0, 1.0]], [[0.0]]))

    def test_steady_hash(self):
        """Hash3i3fStable — тот же случай, что Hash33Stable: по трём числам три, и для тех же чисел те же."""
        def noise(name):
            nodes = [('ConstantFloat3', 0, '', {'parameters': [{'value': [1.0, 2.0, 5.0]}]}), (name, 0, '', {})]
            return self.known(nodes, [(('ConstantFloat3', 0, 'output'), (name, 0, 'pos', ''))], (name, 0, ''))['noise'].a
        self.assertEqual(noise('Hash3i3fStable').shape, (1, 3))
        np.testing.assert_array_equal(noise('Hash3i3fStable'), noise('Hash33Stable'))

    def test_colours_drawn_apart(self):
        """SampleDispersedTexture: красный — на своём месте рисунка, зелёный — на полсдвига дальше, синий — на целый; непрозрачность — средняя."""
        env, key = X.Env(), ('SampleDispersedTexture', 0, '')
        env.texture = lambda path, srgb: path
        env.sample = lambda run, tex, uv, d, lod=None: np.concatenate([uv[:, :1]] * 4, 1)
        nodes = [('InputTexture', 0, '', {'parameters': [{'path': 'a.dds'}]}), key + ({},)] + [('ConstantFloat2', i, '', {'parameters': [{'value': v}]}) for i, v in enumerate(([0.2, 0.0], [0.4, 0.0]))]
        links = [(('InputTexture', 0, 'out_texture'), ('SampleDispersedTexture', 0, 'tex', ''))] + [(('ConstantFloat2', i, 'output'), ('SampleDispersedTexture', 0, k, '')) for i, k in enumerate(('uv', 'uv_dispersion'))]
        np.testing.assert_allclose(self.known(nodes, links, key, env)['dispersed_color'].a, [[0.2, 0.4, 0.6, 0.4]], atol=1e-6)

    def test_frame_with_repeats(self):
        """Рамка с повторами: её величина идёт по кругу через узлы внутри столько раз, сколько сказано, и номер круга внутри известен."""
        own = {'group_id': '<Group>_0'}
        nodes = [('<Group>', 0, '', {'input_slots': [{'name': '<loop_count>'}, {'name': 'сумма', 'loop': True}]}), ('ConstantInt', 0, '', {'parameters': [{'value': 4}]}),
                 ('ConstantFloat', 0, '', {'parameters': [{'value': 1.0}]}), ('MultiplyConst', 0, '', {'parameters': [{'value': 2.0}], **own}), ('Add', 0, '', dict(own)),
                 ('AddConst', 0, '', {'parameters': [{'value': 0.5}]})]
        links = [(('ConstantInt', 0, 'output'), ('<Group>', 0, '<loop_count>', '')), (('ConstantFloat', 0, 'output'), ('<Group>', 0, 'сумма', '')),
                 (('<Group>', 0, 'сумма'), ('MultiplyConst', 0, 'a', '')), (('MultiplyConst', 0, 'output'), ('Add', 0, 'a', '')), (('<Group>', 0, '<loop_index>'), ('Add', 0, 'b', '')),
                 (('Add', 0, 'output'), ('<Group>', 0, 'сумма', '')), (('<Group>', 0, 'сумма'), ('AddConst', 0, 'a', ''))]
        self.assertAlmostEqual(float(self.known(nodes, links, ('AddConst', 0, '')).a[0, 0]), 27.5)       # 1 → 2+0 → 4+1 → 10+2 → 24+3

    def test_switches_of_the_animation(self):
        """Величина добавки к телу и выключатель берут своё у анимации, а пока её нет — из графа."""
        env = X.Env()
        env.lines = {'сила': 0.7, 'вкл': 1.0}
        one = lambda t, name, v: self.known([(t, 0, '', {'custom_dynamic': [{'name': name, 'default_parameter': {'value': v}}]})], [], (t, 0, ''), env).a[0, 0]
        self.assertAlmostEqual(float(one('EpkFloat', 'сила', 0.2)), 0.7)
        self.assertAlmostEqual(float(one('EpkFloat', 'другая', 0.2)), 0.2)
        self.assertEqual([bool(one('DynamicBool', *a)) for a in (('вкл', 0.0), ('другой', 0.0), ('другой', 1.0))], [True, False, True])

    def test_vertex_that_moves(self):
        """VertexDeform: вершина уходит туда, куда её ведёт группа, а нормаль наклоняется вслед за соседними точками."""
        nodes = [('VertexDeform', 0, '', {}), ('ConstantFloat3', 0, '', {'parameters': [{'value': [2.0, 0.0, 5.0]}]}), ('ModelTransformDecompose', 0, '', {}),
                 ('CoordsToFloat3', 0, '', {'group_id': 'VertexDeform_0'}), ('Add3', 0, '', {'group_id': 'VertexDeform_0'})]
        links = [(('ConstantFloat3', 0, 'output'), ('VertexDeform', 0, 'vertex_world_pos', '')), (('ModelTransformDecompose', 0, 'rotation'), ('VertexDeform', 0, 'model_tbn_basis', '')),
                 (('VertexDeform', 0, 'in_world_pos'), ('Add3', 0, 'a', '')), (('CoordsToFloat3', 0, 'output'), ('Add3', 0, 'b', '')), (('Add3', 0, 'output'), ('VertexDeform', 0, 'out_world_pos', ''))]
        g = graph(nodes, links)
        g.links[('CoordsToFloat3', 0, '')] = {'z': [('', ('VertexDeform', 0, ''), 'in_world_pos', 'x')]}      # z растёт вместе с x: плоскость встаёт под 45°
        got = answer(g, ('VertexDeform', 0, ''), None, D.DrawEnv(None, None), types.SimpleNamespace(skip=lambda *a: None, recipe=3))
        np.testing.assert_allclose(got['deformed_world_pos'].a, [[2.0, 0.0, 7.0]], atol=1e-5)
        axes = got['deformed_tbn_basis'].a.reshape(3, 3)
        np.testing.assert_allclose(axes, [[math.sqrt(0.5), 0, math.sqrt(0.5)], [0, 1, 0], [-math.sqrt(0.5), 0, math.sqrt(0.5)]], atol=1e-3)


class CountTest(unittest.TestCase):
    def test_count_is_groups(self):
        """particles_count — число групп (лент, цепочек), в каждой group_size частиц."""
        rnd = np.random.default_rng(1)
        self.assertEqual(X.number_of({'particles_count': 16, 'group_size': 8}, rnd), (128, 8))
        self.assertEqual(X.number_of({'particles_count': 1, 'group_size': 61}, rnd), (61, 61))
        self.assertEqual(X.number_of({}, rnd), (1, 1))
        for _ in range(20):
            n, g = X.number_of({'particles_count_min': 12, 'particles_count_max': 16, 'group_size': 4}, rnd)
            self.assertTrue(48 <= n <= 64 and n % 4 == 0 and g == 4)

    def test_old_trail(self):
        """Лента прежнего формата: семь чисел подряд (и разброс) под своим именем; новая запись — точки кривой."""
        rows = '0 0.5 1 1 1 0.5 0'
        lay, = D.trail_layers('1\n{\n\tmaterial "Art/лента.mat"\n\tsegment_duration 0.4\n\topacity %s\n\temit_scale %s 0.25\n}\n' % (rows, rows))
        self.assertEqual(lay['material'], 'Art/лента.mat')
        for name in ('color_a', 'emit_scale'):
            x, y = lay[name]
            np.testing.assert_allclose(x, np.linspace(0, 1, 7))
            np.testing.assert_allclose(y, [0, 0.5, 1, 1, 1, 0.5, 0])

    def test_old_particles(self):
        """Частицы прежнего формата: ряды по семи точкам жизни, цвет — прозрачность и три канала, короткая запись дополняется."""
        text = '3\n{\n\tPointEmitter\n\t"Art/дым.mat"\n\tmesh_filename "Art/круг.fmt"\n\tblend_type AlphaBlend\n\tparticle_duration 1.5\n' \
               '\topacity 0 1 0.5 0.5 0.5 0.5 0\n\tcolour ffffff ff8000ff ffffff ffffff ffffff ffffff ffffff\n}\n'
        e, = F.old_pet(text)
        self.assertEqual((e['material'], e['mesh_filename'], e['particle_duration']), ('Art/дым.mat', 'Art/круг.fmt', 1.5))
        self.assertEqual(e['colour'][0], [1.0, 1.0, 1.0, 0.0])
        np.testing.assert_allclose(e['colour'][1], [128 / 255, 0.0, 1.0, 1.0])
        self.assertAlmostEqual(float(F.over(e['opacity'], 1 / 12)), 0.5)
        self.assertEqual(float(F.over(3.0, 0.7)), 3.0)
        np.testing.assert_allclose(F.over(e['colour'], 1 / 6), e['colour'][1])

    def test_mixed_file(self):
        """В одном файле бывают и прежние частицы, и новые."""
        text = '1\n{\n\t"Art/старая.mat"\n\tparticle_duration 1\n}\n{"gpu_emitters": [{"update_material": "a.mat"}, {}]}\n'
        kit = types.SimpleNamespace(files=types.SimpleNamespace(text=lambda p: text), pets={}, olds={})
        self.assertEqual(len(F.Kit.pet(kit, 'x.pet')), 2)
        self.assertEqual([e['material'] for e in kit.olds['x.pet']], ['Art/старая.mat'])


class PassMeshTest(unittest.TestCase):
    def test_pass_has_its_own_mesh(self):
        """overwrite_mesh — да или нет: при «да» проход рисует свою сетку particle_mesh, при «нет» — сетку испускателя. Проход без материала
        не рисует ничего, испускатель из одних таких — тоже."""
        look = {'render_material': 'м.mat'}
        ems = [{'particle_mesh': 'общая', 'update_material': 'a/б.mat', 'render_passes': [dict(look, overwrite_mesh=False), dict(look, overwrite_mesh=True, particle_mesh='своя'), look, {'render_material': ''}]},
               {'update_material': 'a/в.mat', 'render_passes': [{'render_material': ''}, {}]}]
        kit = types.SimpleNamespace(pet=lambda p: ems, mesh=lambda m: m, lib=None, textures=types.SimpleNamespace(get=None))
        old = X.Emitter, D.Pass
        X.Emitter, D.Pass = lambda *a: types.SimpleNamespace(), lambda lib, em, p, mesh: mesh
        try:
            e, = F.Kit.emitters(kit, 'x/y.pet', None, 0.0, 1)
        finally:
            X.Emitter, D.Pass = old
        self.assertEqual(e.passes, ['общая', 'своя', 'общая'])


class EndlessTest(unittest.TestCase):
    """Испускатель нового формата с is_continuous рожает по кругу, пока его не выключат; без него — один круг."""

    def births(self, node, frames=90, fps=30.0, **own):
        """Сколько частиц родилось в каждом кадре."""
        n = own.get('count', 4)
        e = types.SimpleNamespace(**{'duration': 1.0, 'burst': 0.0, 'emitting': True, 'new': True, 'endless': False, 'life': (0.2, 0.2), 'count': n, 'group': 1,
                                     'spawned': None, **own})
        if e.spawned is None:
            e.spawned = lambda t: X.Emitter.spawned(e, t)
        ratio, alive, out = np.full((n, 1), -1.0), np.zeros((n, 1), bool), []
        got = {'particle_seed': np.linspace(0.1, 0.9, n)[:, None], 'particle_seed2': np.full((n, 1), 0.5), 'particle_seed3': np.linspace(0.0, 0.9, n)[:, None],
               'particle_duration': np.full((n, 1), 0.2)}
        old = X._args
        for k in range(frames):
            e.t0, e.t1, e.dt = k / fps, (k + 1) / fps, 1 / fps
            X._args = lambda run, inst, key, names: [{**got, 'lifetime_ratio': ratio, 'is_alive': alive * 1.0}[x] for x in names.split()]
            try:
                r = X.NODES[node](types.SimpleNamespace(env=e), None, None)
            finally:
                X._args = old
            born = r['out_respawned'].a
            alive = r['out_alive'].a.astype(bool)
            ratio = np.where(alive, np.where(born, 0.0, ratio) + r['out_delta'].a, -1.0)
            alive, e.new = alive & (ratio < 1), False
            out.append(int(born.sum()))
        return out

    def test_goes_on(self):
        """Частицы живут 0,2 с, испускатель — секунду: обычный смолкает через секунду, бесконечный рожает и на третьей."""
        once = self.births('ComputeParticleLifetimeStateBegin')
        ever = self.births('ComputeParticleLifetimeStateBegin', endless=True)
        self.assertEqual(sum(once[31:]), 0)
        self.assertGreater(sum(ever[60:]), 10)
        self.assertGreater(sum(once[:31]), 0)

    def test_switched_off(self):
        """Выключенный бесконечный больше не рожает."""
        self.assertEqual(sum(self.births('ComputeParticleLifetimeStateBegin', endless=True, emitting=False)), 0)

    def test_per_second(self):
        """Столько-то в секунду: за каждый круг поровну."""
        rate = (np.linspace(0, 1, 5), np.linspace(0, 6.0, 5))
        once = self.births('ComputeParticlePerSecondBegin', rate=rate, count=8)
        ever = self.births('ComputeParticlePerSecondBegin', rate=rate, count=8, endless=True)
        self.assertEqual((sum(once[:30]), sum(once[30:])), (6, 0))
        self.assertEqual([sum(ever[k:k + 30]) for k in (0, 30, 60)], [6, 6, 6])

    def test_rounds(self):
        """Событие из самого начала повторённой анимации включает испускатели на каждом круге; бесконечный — один раз."""
        thing = types.SimpleNamespace(round=lambda t, spans: 1.0)
        show = types.SimpleNamespace(kit=types.SimpleNamespace(pet=lambda p: {'смесь': [{'is_continuous': True}, {}, {}], 'вечный': [{'is_continuous': True}]}[p]))
        go = lambda *a: F.Show._rounds(show, thing, *a, [])
        self.assertEqual(go('смесь', 0.0, 3.0, False), [(0.0, None), (1.0, [1, 2]), (2.0, [1, 2])])
        self.assertEqual(go('вечный', 0.0, 3.0, False), [(0.0, None)])
        self.assertEqual(go('смесь', 0.0, 1.0, False), [(0.0, None)])                          # один круг
        self.assertEqual(go('смесь', 0.0, 3.0, True), [(0.0, None)])                           # у события свой конец
        self.assertEqual(go('смесь', 0.0, 2.5, False)[-1][0], 2.0)                             # начатый круг тоже
        thing.round = lambda t, spans: None
        self.assertEqual(go('смесь', 0.4, 3.0, False), [(0.4, None)])                          # не с начала: такие события shows повторяет само


class StretchTest(unittest.TestCase):
    """Испускатель нового формата с пометкой scale_emitter_duration идёт столько, сколько событие, которое его включило."""

    def made(self, whole=None, recipe=1, **more):
        em = {'emitter_duration_min': 1.5, 'emitter_duration_max': 1.5, 'particle_duration_min': 0.2, 'particle_duration_max': 0.4, 'count_tye': 'PPS', 'update_material': 'ход',
              'particles_per_second': {'points': [{'time': 0.0, 'value': 10.0, 'type': 'Linear'}, {'time': 1.0, 'value': 10.0, 'type': 'Linear'}], 'variance': 0.0}, **more}
        lib = types.SimpleNamespace(recipe=recipe, engine=lambda *names: [], material=lambda path: [], skip=lambda *a: None)
        return X.Emitter(lib, em, lambda t: X.Place(bones=[[0.0, 0.0, 0.0]]), 0.0, 5, whole=whole)

    def test_as_long_as_its_event(self):
        """Растянутый рожает в секунду столько же, сколько и нерастянутый; без пометки и у события без конца всё по файлу. Частицы живут своё всегда."""
        both = {'scale_emitter_duration': True, 'scale_particle_duration': True}
        for more, whole, long, life in (({}, None, 1.5, 0.4), ({}, 6.0, 1.5, 0.4), (both, None, 1.5, 0.4), ({'scale_emitter_duration': True}, 6.0, 6.0, 0.4),
                                        ({'scale_particle_duration': True}, 6.0, 1.5, 0.4), (both, 6.0, 6.0, 0.4)):
            e = self.made(whole, **more)
            self.assertAlmostEqual(e.duration, long)
            self.assertAlmostEqual(e.life[1], life)
            self.assertAlmostEqual(e.spawned(long), 10 * long, places=3)
            self.assertGreaterEqual(e.count, 10 * long)


    def test_pauses(self):
        """Испускатель с паузами: то работает, то молчит, каждый раз наугад от и до; у связок, снятых раньше, — без пауз, как снято."""
        gap = {'interval': {'min_active': 0.2, 'max_active': 0.4, 'min_pause': 0.5, 'max_pause': 1.0}}
        old, e = self.made(**gap), self.made(recipe=3, **gap)
        steps = [(k / 30, (k + 1) / 30) for k in range(900)]
        self.assertTrue(all(old.works(a, b) for a, b in steps))
        on = np.array([e.works(a, b) for a, b in steps])
        self.assertTrue(on[0])
        turns = np.flatnonzero(np.diff(on.astype(int)))
        long = np.diff(np.concatenate([[-1], turns])) / 30                     # работа, пауза, работа…
        self.assertTrue(((long[0::2] > 0.16) & (long[0::2] < 0.47)).all() and ((long[1::2] > 0.43) & (long[1::2] < 1.04)).all())
        self.assertEqual([e.works(a, b) for a, b in steps[:50]], on[:50].tolist())        # назад по времени — то же самое

    def test_word_for_the_count(self):
        """Как считать частицы, в новых файлах игры записано без опечатки (count_type), в старых — с ней; счёт выражением — отказ, а не догадка."""
        self.assertEqual([X.kind_of(em) for em in ({'count_type': 'PPS'}, {'count_tye': 'Fixed'}, {})], ['PPS', 'Fixed', None])
        e = self.made(count_tye=None, count_type='PPS')
        self.assertAlmostEqual(e.spawned(1.5), 15.0, places=3)
        self.assertRaises(ValueError, self.made, count_tye=None, count_type='Expression', particles_count_expr='2 * x')


class LockTest(unittest.TestCase):
    def test_locks(self):
        """Привязка: Enabled — всё время, EmitOnly — только при рождении, прежняя запись — да или нет."""
        got = X.locks_of({'lock_translation': True, 'lock_movement_to_bone': 'Enabled', 'lock_rotation': 'EmitOnly', 'lock_scale_x': 'Enabled', 'lock_scale_y': 'Disabled', 'lock_condition': 2})
        self.assertEqual({k for k, v in got.items() if v is True}, {'translation', 'movement_bone', 'emit_rotation', 'scale_x', 'emit_scale_x'})
        self.assertEqual(got['condition'], 2)

    def test_ball_keeps_its_look(self):
        """Живой испускатель не прерван, погасший — прерван: по этому знаку частица держит свой возраст весь полёт."""
        flags = X.NODES['ReadParticleEmitterFlags']
        for on in (True, False):
            run = types.SimpleNamespace(uniform=lambda v: v, env=types.SimpleNamespace(emitting=on, reverse=False, endless=not on))
            got = flags(run, None, None)
            self.assertEqual((got['is_alive'], got['is_interrupted']), (1.0, 0.0) if on else (0.0, 1.0))
            self.assertEqual(got['is_infinite'], 0.0 if on else 1.0)


class FlightTest(unittest.TestCase):
    def test_arc(self):
        f = F.Flight([0, 0, -300], [100, -400, 0], 1.0, 0.4, 3000.0)
        np.testing.assert_allclose(f.at(1.0), [0, 0, -300])
        np.testing.assert_allclose(f.at(1.4), [100, -400, 0], atol=1e-9)
        np.testing.assert_allclose(f.at(9.0), [100, -400, 0], atol=1e-9)                       # упал и лежит
        self.assertLess(f.at(1.2)[2], -150.0)                                                  # середина дуги выше прямой (z вниз)

    def test_forward(self):
        """«Вперёд» модели (−y) смотрит туда, куда летит."""
        for way in ([0, -1, 0], [0, 1, 0], [1, 0, 0], [0.3, -0.5, 0.8]):
            got = G.quat_rotate(np.array([[0.0, -1.0, 0.0]]), F.turn_to(way)[None])[0]
            np.testing.assert_allclose(got, np.asarray(way) / np.linalg.norm(way), atol=1e-6)


class BirthTest(unittest.TestCase):
    """Частицы прежнего формата: когда они рождаются."""

    def test_births(self):
        ring = {'emitter_duration': 0.01, 'particles_per_second': 319.153}
        self.assertEqual(len(F.births_of(ring)), 3)
        self.assertLess(max(F.births_of(ring)), 0.0101)
        rare = {'emitter_duration': 1.2, 'particles_per_second': 5.739}
        np.testing.assert_allclose(F.births_of(rare), [k / 5.739 for k in range(1, 7)], atol=0.005)
        np.testing.assert_allclose(F.births_of(rare, 1.25), [k / 5.739 * 1.25 for k in range(1, 7)], atol=0.006)
        self.assertEqual(F.births_of({'emitter_duration': 1.0, 'particles_per_second': 0.0}), [])


class OldFlightTest(unittest.TestCase):
    """Частицы прежнего формата, которые летят; кости, которые оставляют след; объекты эффектов из файла действий."""

    STILL = {'particle_duration': 2.0, 'emitter_duration': 1.0, 'emit_scale': 1.0, 'scale': 10.0, 'mesh_filename': '', 'kind': 'PointEmitter',
             'face_type': 'FaceCamera'}

    def flock(self, births=(0.0,), bones=((0.0, 0.0, 0.0),), **more):
        return F.Flock(dict(self.STILL, **more), D.CARD, lambda t: X.Place(bones=[list(b) for b in bones]), 0.0, list(births), 5)

    def test_kind_of_the_emitter(self):
        text = '1\n{\n\tLineEmitter\n\t"Art/пыль.mat"\n\tparticle_duration 1\n}\n{\n\t"Art/дым.mat"\n\tparticle_duration 1\n}\n'
        self.assertEqual([(e['kind'], e['material']) for e in F.old_pet(text)], [('LineEmitter', 'Art/пыль.mat'), ('PointEmitter', 'Art/дым.mat')])

    def test_who_flies(self):
        """Отпечаток на земле растёт на месте; летит то, у чего есть скорость, вращение или растяжение."""
        self.assertFalse(F.flies(self.STILL))
        self.assertFalse(F.flies(dict(self.STILL, velocity_up=0.4, stretch=1.0)))
        for more in ({'velocity_along': 30.0}, {'up_acceleration_graph': [0.0, -5.0]}, {'rotation_speed': 0.2}, {'stretch': [1.0, 2.0]}):
            self.assertTrue(F.flies(dict(self.STILL, **more)), more)

    def test_births_of_what_flies(self):
        """Редкая вспышка даёт одну частицу; бесконечный испускатель повторяет свой ряд, пока длится объект."""
        rare = {'emitter_duration': 0.1, 'particles_per_second': 3.0}
        self.assertEqual(F.births_of(rare), [])
        self.assertEqual(F.flow_of(rare, 9.0), [0.0])
        self.assertEqual(F.flow_of(dict(rare, particles_per_second=0.0), 9.0), [])
        got = np.array(F.flow_of({'emitter_duration': 1.0, 'particles_per_second': [20.0, 20.0, 0.0, 0.0], 'is_infinite': 1}, 3.0))
        self.assertAlmostEqual(len(got), 30, delta=1)
        self.assertLess((got % 1).max(), 0.68)

    def test_path_of_a_particle(self):
        """Летит от места рождения вдоль костей испускателя, а земля тянет её вниз (z — вниз)."""
        f = self.flock(bones=((0.0, 0.0, 0.0), (10.0, 0.0, 0.0)), velocity_along=100.0, up_acceleration_graph=-50.0)
        np.testing.assert_allclose(f.snap(1.0)['pos'][0], [100.0, 0.0, 25.0], atol=0.2)
        self.assertIsNone(f.snap(2.01))
        late = self.flock([0.5], velocity_up=40.0)
        self.assertIsNone(late.snap(0.4))
        np.testing.assert_allclose(late.snap(1.5)['pos'][0], [0.0, 0.0, -40.0], atol=0.2)

    def test_born_along_the_line(self):
        """LineEmitter рождает по всей линии костей, PointEmitter — у первой."""
        bones = ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (10.0, 40.0, 0.0))
        line = self.flock([0.0] * 60, bones, kind='LineEmitter').pos
        self.assertLess(line[:, 0].min(), 3.0)
        self.assertGreater(line[:, 1].max(), 30.0)
        self.assertTrue(((line[:, 1] == 0) | (np.abs(line[:, 0] - 10) < 1e-9)).all())
        self.assertEqual(float(np.abs(self.flock([0.0] * 9, bones).pos).max()), 0.0)

    def test_pages_of_the_picture(self):
        """Половина жизни — пятый кадр из восьми."""
        uv = self.flock(number_of_frames=4, number_of_frames_y=2, anim_speed=1.0).snap(1.0)['uv'][0]
        np.testing.assert_allclose([uv.min(0), uv.max(0)], [[0.0, 0.5], [0.25, 1.0]], atol=1e-9)

    def test_sweep_between_nodes(self):
        """Кости следа между узлами идут прямо, до начала и после конца стоят на краях; узел считается один раз."""
        asked = []
        sweep = F.Sweep(lambda t: asked.append(t) or [[240.0 * t, 0.0, 0.0]], 1.0, 1.5)
        for t, x in ((0.3, 240.0), (1.0, 240.0), (1.1, 264.0), (1.1 + 0.5 / 240, 264.5), (7.0, 360.0)):
            np.testing.assert_allclose(sweep.at(t), [[x, 0.0, 0.0]], atol=1e-6)
        n = len(asked)
        sweep.at(1.1)
        self.assertEqual(len(asked), n)

    def test_trail_tied_to_the_boss(self):
        """Слой locked_to_parent едет с боссом: оставленное держится за него; у остальных лежит там, где легло."""
        root = lambda t: np.array([100.0 * t, 0.0, 0.0])
        bones = lambda t: np.array([[0.0, 0.0, -9.0], [0.0, 5.0, -9.0]]) + root(t)
        free, tied = F.Sweep(bones, 0.0, 1.0), F.Sweep(bones, 0.0, 1.0, root)
        np.testing.assert_allclose(free.seen(0.5)(0.25)[:, 0], [25.0, 25.0], atol=1e-6)
        np.testing.assert_allclose(tied.seen(0.5)(0.25)[:, 0], [50.0, 50.0], atol=1e-6)
        kit = types.SimpleNamespace(lib=shop(м=[paint_of(SHINE)]), trail=lambda path: [{'material': 'м', 'locked_to_parent': k} for k in '01'])
        show = F.Show.__new__(F.Show)
        show.kit, show.items, show._seed = kit, [], lambda: 1
        show.ribbon('a/след.trl', bones, 0.0, 1.0, root)
        self.assertEqual([it[2][1].root is root for it in show.items], [False, True])

    def test_objects_of_the_action_file(self):
        text = 'Walk = "walk_01";\n\tSlam = "slam_01" effect "a/slam.ao" "animate";\n// Old = "slam_01" effect "a/old.ao";\n' \
               'Charge = "charge_01, charge_02" mask "arm" effect_detached "a/dust.ao";\nSlam2 = "slam_01" effect "a/slam.ao" "animate";\n'
        self.assertEqual(F.acts_of(text), {'slam_01': [('a/slam.ao', 'animate')], 'charge_01': [('a/dust.ao', None)], 'charge_02': [('a/dust.ao', None)]})


class LaterTest(unittest.TestCase):
    """Частицы прежнего формата версий 2–4: вместо рядов — кривые, свои испускатели, оси и привязка к кости."""

    TEXT = 'version 3\n{\n\tSphereEmitter\n\t"Art/искры.mat"\n\tparticle_duration 2\n\temitter_duration 1\n\tblend_mode AdditiveBlend\n' \
           '\trotation_lock_type Velocity\n\tface_type XYLock\n\topacity 3 0 0 Linear 0.5 1 Linear 1 0 Linear\n\tcolour\n' \
           '\t2 0 1 Linear 1 0 Linear\n\t2 0 0.5 Linear 1 0.5 Linear\n\t2 0 0 Linear 1 0 Linear\n\t2 0 1 Linear 1 1 Linear\n}\n'
    E = {'version': 3, 'particle_duration': 2.0, 'emitter_duration': 1.0, 'emit_scale': 1.0, 'scale': 10.0, 'mesh_filename': '', 'kind': 'PointEmitter',
         'face_type': 'FaceCamera', 'material': 'м'}

    def flock(self, births=(0.0,), place=None, stop=None, slow=1.0, **more):
        return O.Flock(dict(self.E, **more), D.CARD, place or (lambda t: X.Place(bones=[[0.0, 0.0, 0.0]])), 0.0, list(births), 5, 1.0, slow, stop)

    def test_records(self):
        """Кривая — под своим именем, цвет — четыре кривые строками ниже; способ смешивания и привязка названы по-своему."""
        e, = F.old_pet(self.TEXT)
        self.assertEqual((e['version'], e['kind'], e['material'], e['blend_type'], e['rotation_locked']), (3, 'SphereEmitter', 'Art/искры.mat', 'Additive', 1.0))
        self.assertAlmostEqual(float(F.over(e['opacity'], 0.25)), 0.5)
        np.testing.assert_allclose(F.over(e['colour'], 0.5), [0.5, 0.5, 0.0, 1.0], atol=1e-6)
        self.assertEqual(F.old_pet(self.TEXT.replace('particle_duration 2', 'particle_duration 2\n\tlock_mode 000111000'))[0]['lock_mode'], '000111000')      # пометки, а не число
        self.assertNotIn('version', F.old_pet(self.TEXT.replace('version 3', '1').replace('opacity 3 0 0 Linear 0.5 1 Linear 1 0 Linear', 'opacity 1'))[0])

    def test_births(self):
        """Первая частица — сразу; бесконечный испускатель идёт по кругу до выключения; у emit_interval есть паузы; конечный под событием
        из самого начала повторённого отрезка срабатывает на каждом круге."""
        e = {'emitter_duration': 1.0, 'particles_per_second': np.array([10.0, 10.0])}
        np.testing.assert_allclose(O.births(e, 9.0), np.arange(10) / 10, atol=0.01)
        self.assertEqual(len(O.births(dict(e, is_infinite=1.0), 2.5)), 25)
        np.testing.assert_allclose(O.births(e, 9.0, 2.0), np.arange(10) / 5, atol=0.02)
        got = np.array(O.births(dict(e, is_infinite=1.0, emit_interval=[0.2, 0.2, 0.3, 0.3, 0.1, 0.1]), 2.0))
        self.assertTrue(len(got) and (got >= 0.1).all() and ((got - 0.1) % 0.5 < 0.2 + 1e-6).all())
        two = lambda flag: O.births(dict(e, is_infinite=1.0, emit_interval=[0.2, 0.0, 0.3, 0.0, flag]), 2.0)      # версия 2: пять чисел, последнее — «сперва молчит»
        np.testing.assert_allclose(two(1), np.array(two(0))[:len(two(1))] + 0.3, atol=1e-6)
        self.assertEqual((round(two(0)[0], 6), round(two(1)[0], 6)), (0.0, 0.3))
        rare = {'emitter_duration': 0.1, 'particles_per_second': np.array([1.0, 1.0])}
        self.assertEqual(O.births(rare, 3.0), [0.0])
        np.testing.assert_allclose(O.births(rare, 3.0, 1.0, 1.0), [0.0, 1.0, 2.0])
        self.assertEqual(O.births(dict(rare, particles_per_second=np.zeros(2)), 3.0), [])

    def test_where_they_are_born(self):
        """Круг — на ободе и наружу, столб — внутри и от оси, шар — на поверхности: наружу или внутрь; линия — поровну по длине; шаг —
        через равные доли; одна точка — летит куда угодно, две — в конусе вокруг второй; чужой вид — отказ."""
        rnd, ring, ball = np.random.default_rng(3), [np.array(p, float) for p in ([20, 0, 0], [0, 0, 0], [0, 20, 0])], [np.zeros(3), np.array([0.0, 7.0, 0.0])]
        lost = [O.birth('PointEmitter', [np.ones(3), np.ones(3)], rnd)[1] for _ in range(50)]                     # кости совпали: направления нет
        np.testing.assert_allclose(np.linalg.norm(lost, axis=1), 1.0)
        self.assertLess(np.abs(np.mean(lost, 0)).max(), 0.4)
        for _ in range(20):
            at, way = O.birth('CircleEmitter', ring, rnd)
            self.assertAlmostEqual(np.linalg.norm(at), 20.0)
            np.testing.assert_allclose(way, at / 20)
            at, way = O.birth('CylinderEmitter', [np.zeros(3), np.array([30.0, 40.0, -90.0])], rnd, 1.0)
            self.assertTrue(math.hypot(*at[:2]) <= 50.0 and -90.0 <= at[2] <= 0.0)
            np.testing.assert_allclose(way, at * [1, 1, 0] / math.hypot(*at[:2]))
            for kind, side in (('SphereEmitter', 1), ('SphereSurfaceEmitter', -1)):
                at, way = O.birth(kind, ball, rnd)
                self.assertAlmostEqual(np.linalg.norm(at), 7.0)
                np.testing.assert_allclose(way, at / 7 * side)
            self.assertGreater(O.birth('PointEmitter', ball, rnd, 0.3)[1][1], math.cos(0.3) - 1e-9)
        ways = np.array([O.birth('PointEmitter', ball[:1], rnd)[1] for _ in range(60)])
        self.assertTrue((ways.min(0) < -0.3).all() and (ways.max(0) > 0.3).all())
        path = [np.zeros(3), np.array([10.0, 0, 0]), np.array([10.0, 90.0, 0])]      # длинный кусок получает больше, чем короткий
        self.assertGreater(sum(O.birth('LineEmitter', path, rnd)[0][1] > 0 for _ in range(200)), 160)
        np.testing.assert_allclose([O.birth('LineEmitter', path, rnd, 0.0, k, 30.0)[0] for k in range(4)], [[0, 0, 0], [10, 20, 0], [10, 50, 0], [10, 80, 0]], atol=1e-9)
        np.testing.assert_allclose(O.birth('CircleEmitter', ring, rnd, 0.0, 3, math.pi / 6)[0], [20.0, 0.0, 0.0], atol=1e-9)
        self.assertRaises(ValueError, O.birth, 'BoxEmitter', ring, rnd)

    def test_how_it_stands(self):
        """Размер, поворот и оси — одной матрицей: спрайт на полу остаётся в его плоскости, повёрнутый по движению тянется вдоль него
        верхом картинки вперёд, сетка в плоскости пола тянется вдоль движения целиком; лицом к камере — ровно к ней."""
        cam, at, way = types.SimpleNamespace(pos=np.array([0.0, 500.0, -400.0]), up=np.array([0.0, 0.0, -1.0])), np.array([[30.0, 0.0, 0.0]]), np.array([[0.0, 6.0, -8.0]])
        put = lambda face, solid=False, size=(2.0, 6.0, 2.0), turn=0.0, w=None: O.stand(face, solid, np.array([size]), np.array([turn]), w, at, cam)[0]
        for turn in (0.0, 1.1):
            m = put('XYLock', turn=turn) @ np.stack([O.EAST, O.AHEAD, O.UP]).T      # растяжение — вдоль оси мира, а не повёрнутой картинки
            np.testing.assert_allclose(m[:2, 2], 0.0, atol=1e-9)
            np.testing.assert_allclose(np.linalg.norm(m[:2], axis=0), [2.0, 6.0, 0.0], atol=1e-9)
        for face in ('XYLock', 'YZLock', 'FaceCamera', 'ZLock'):
            up = -put(face, w=way)[1]
            self.assertGreater(up @ way[0], 0.0, face)
            self.assertLessEqual(np.linalg.norm(up), 6.0 + 1e-9)
        look = G.unit(cam.pos - at)[0]
        np.testing.assert_allclose(put('FaceCamera', turn=0.7)[2] / 2, look, atol=1e-9)
        np.testing.assert_allclose(put('FaceCamera')[:2] @ look, 0.0, atol=1e-9)
        for face, own in (('XYLock', 2), ('YZLock', 2), ('XZLock', 1), ('FaceCamera', 2)):
            long = put(face, True, w=way)[own]                   # длинной стороной вдоль движения — его осью z или y
            if face != 'FaceCamera':
                np.testing.assert_allclose(np.abs(long / np.linalg.norm(long)), np.abs(way[0]) / 10, atol=1e-9, err_msg=face)
        ahead = D.Camera([0.0, 0.0, 0.0], 500.0).forward[:2]     # камера игры смотрит вдоль x + y мира, как бы ни была повёрнута наша
        np.testing.assert_allclose(ahead / np.linalg.norm(ahead), (O.EAST + O.AHEAD)[:2] / math.sqrt(2), atol=1e-9)
        still = put('NoLock', True, (1.0, 1.0, 1.0), 0.4)        # без своей плоскости — просто повёрнута
        np.testing.assert_allclose(still @ still.T, np.eye(3), atol=1e-9)

    def test_one_random_number(self):
        """Разброс всех величин и отражения — от одного случайного числа частицы: отражена вдоль x — значит, она из меньших."""
        f = self.flock([0.0] * 40, scale_variance=5.0, stretch_variance=0.5, random_flip_x=1.0, random_flip_y=1.0)
        wide, high = np.array([[m[0] @ m[0], m[1] @ m[1]] for m in f.snap(0.1)['map'](types.SimpleNamespace(pos=np.array([0.0, 9e3, -9e3]), up=np.array([0.0, 0.0, -1.0])))]).T ** 0.5
        np.testing.assert_allclose(wide, 10 + (2 * f.chance - 1) * 5, atol=1e-9)
        np.testing.assert_allclose(high / wide, 1 + (2 * f.chance - 1) * 0.5, atol=1e-9)
        self.assertTrue(((f.flip[:, 0] < 0) == (f.chance < 0.5)).all() and ((f.flip[:, 1] < 0) == (f.chance * 2 % 1 < 0.5)).all())
        self.assertTrue((self.flock([0.0] * 9, flip_mode='Rotate', random_flip_x=1.0, random_flip_y=1.0).flip[:, 2] != 0).all())

    def test_first_moments_are_not_shown(self):
        """Игра показывает испускатель со второго своего кадра — тех, кто родился позже, видно сразу."""
        self.assertIsNone(self.flock().snap(O.BORN - 0.001))
        self.assertIsNotNone(self.flock().snap(O.BORN))
        self.assertIsNotNone(self.flock([0.0, 0.5]).snap(0.501))

    def test_pages_by_the_clock(self):
        """Без anim_play_once кадры листаются по часам — столько в секунду, по кругу и с кадра наугад; с ним — один раз за жизнь."""
        page = lambda f, t: (lambda uv: tuple(np.round(uv.min(0) * [4, 2]).astype(int)))(f.snap(t)['uv'][0])
        f = self.flock(number_of_frames=4, number_of_frames_y=2, anim_speed=8.0)
        f.first[:] = 3.0
        self.assertEqual([page(f, t) for t in (0.05, 0.13, 0.63, 0.99)], [(3, 0), (0, 1), (0, 0), (2, 0)])
        once = self.flock(number_of_frames=4, number_of_frames_y=2, anim_speed=8.0, anim_play_once=1.0)
        self.assertEqual([page(once, t) for t in (0.05, 0.6, 1.99)], [(0, 0), (2, 0), (3, 1)])

    def test_rides_with_its_bone(self):
        """Частица, привязанная к кости, едет с ней; свободная остаётся там, где родилась."""
        place = lambda t: X.Place(bones=[[100.0 * t, 0.0, 0.0]])
        np.testing.assert_allclose(self.flock([0.5], place).snap(1.0)['pos'][0], [50.0, 0.0, 0.0])
        for own in ({'is_locked_to_bone': 1.0}, {'is_locked_movement_to_bone': 1.0}, {'lock_mode': '1' * 9}):
            np.testing.assert_allclose(self.flock([0.5], place, **own).snap(1.0)['pos'][0], [100.0, 0.0, 0.0])

    def test_hurries_after_its_emitter(self):
        """Испускатель выключен — рождённые доживают своё во столько раз быстрее, сколько записано; до этого возраст обычный."""
        slow, fast = self.flock(stop=1.0), self.flock(stop=1.0, anim_speed_scale_on_death=10.0)
        self.assertIsNotNone(fast.snap(0.99))
        self.assertIsNotNone(slow.snap(1.5))
        self.assertIsNotNone(fast.snap(1.05))
        self.assertIsNone(fast.snap(1.2))
        self.assertIsNotNone(self.flock(anim_speed_scale_on_death=10.0).snap(1.2))      # никто не выключал

    def test_stretched_by_its_bone(self):
        """Молния вытянута — и только вытянута, а не раздута — по кости: сетка в 500 единиц на длину от земли до верхней точки."""
        place = lambda t: X.Place(bones=[[0.0, 0.0, 0.0], [0.0, 0.0, -1000.0]])
        m = self.flock(place=place, scale_to_bone_length=500.0, face_type='YZLock', rotation_lock_type='Velocity', velocity_along=1.0).snap(0.1)['map'](None)[0]
        np.testing.assert_allclose(np.linalg.norm(m, axis=1), [10.0, 20.0, 10.0], atol=1e-6)

    def test_what_lies(self):
        """Плашмя лежит спрайт в плоскости пола, пока он не выше LIFT; стоящий и летящий — нет."""
        self.assertTrue(self.flock(face_type='XYLock').lies())
        self.assertFalse(self.flock(face_type='XZLock').lies())
        self.assertFalse(self.flock().lies())
        self.assertFalse(self.flock(face_type='XYLock', place=lambda t: X.Place(bones=[[0.0, 0.0, -F.LIFT - 1.0]])).lies())

    def layers(self, *own, unseen=(), z=0.0):
        """Слои файла в том виде, в каком их кладёт Show.flock: [(порядок, подъём, самая низкая точка)]."""
        kit = types.SimpleNamespace(lib=shop(м=[paint_of(SHINE)], т=[paint_of({'overriden_blend_mode': 'Multiplicitive'})]), files=None, mesh=lambda p: D.CARD,
                                    old=lambda p: [{**self.E, 'particles_per_second': np.array([1.0, 1.0]), 'face_type': 'XYLock', **o} for o in own])
        show = F.Show(kit)
        show.unseen = set(unseen)
        show.flock('a.pet', lambda t: X.Place(bones=[[0.0, 0.0, z]]), 0.0, 1.0)
        return [(skins[0].order, getattr(skins[0], 'lift', 0.0), snap.__self__) for _kind, _start, (skins, snap) in show.items]

    def test_lies_under_the_rest(self):
        """Лежащее — под остальными и приподнято ровно настолько, чтобы пол его не резал; затемнение — под светом."""
        (one, up, flock), (two, _up, _flock), (dark, _u, _f) = self.layers({}, {}, {'material': 'т', 'face_type': 'FaceCamera'})
        self.assertTrue(one < two < 5 and dark < one)
        self.assertEqual((up, float(flock.pos[0, 2])), (F.ABOVE, -F.ABOVE))
        (_o, up, flock), = self.layers({}, z=-6.5)              # уже над полом: не трогаем
        self.assertEqual((up, float(flock.pos[0, 2])), (0.0, -6.5))

    def test_layer_that_goes_with_its_emitter(self):
        """effects.unseen: слой не рисуется вовсе, а с after: «stop» — пропадает вместе со своим испускателем."""
        self.assertEqual(self.layers({}, unseen=[('a.pet', 'м')]), [])
        (_o, _l, flock), = self.layers({}, unseen=[('a.pet', 'м', 'stop')])
        self.assertIsNotNone(flock.snap(0.99))
        self.assertIsNone(flock.snap(1.03))


class ClockTest(unittest.TestCase):
    """Объект эффекта на часах игры: отрезки анимаций сменяют друг друга (Thing.spans, Show.play)."""

    def thing(self, **more):
        th = F.Thing.__new__(F.Thing)
        long = {'start': 1.0, 'idle': 0.5, 'fadeout': 0.25, 'blank': 0.0}
        th.path, th.default, th.after, th.views, th.length = 'метка.ao', 'start', {'start': 'idle'}, {}, long.__getitem__
        th.every = {'start': [{'type': 'ParticleEffectEventType', 'filename': 'a.pet', 'time': 0.0}, {'type': 'StandardEventType', 'name': 'contact', 'time': 0.4}],
                    'idle': [{'type': 'ParticleEffectEventType', 'filename': 'b.pet', 'time': 0.0}, {'type': 'ParticleEffectEventType', 'filename': 'c.pet', 'time': 0.1, 'end_time': 0.3}]}
        th.size, th.lift, th.lamps, th.burns, th.groups, th.sockets = 1.0, 0.0, [], {}, {}, {}
        th.where = lambda group, t, spans, reach=None: np.array([[10.0, 0.0, 0.0]])
        for k, v in more.items():
            setattr(th, k, v)
        return th

    def test_spans(self):
        """Сам — от первой анимации по on_end; последняя повторяется до until, за ней — конец; пустому объекту — отказ."""
        th = self.thing()
        self.assertEqual(th.spans(), [('start', 0.0, 1.0), ('idle', 1.0, 1.5)])
        self.assertEqual(th.spans(until=3.0, end='fadeout'), [('start', 0.0, 1.0), ('idle', 1.0, 3.0), ('fadeout', 3.0, 3.25)])
        self.assertEqual(th.spans(until=0.4), [('start', 0.0, 0.4)])
        self.assertEqual(th.spans(['idle']), [('idle', 0.0, 0.5)])
        self.assertRaises(ValueError, th.spans, ['blank'])

    def test_one_animation_of_a_group(self):
        """Имени, которого у объекта нет, он не играет — берёт свою default_animation; за именем группы — одна из её анимаций, по весам. Случай
        спрашивают, только когда есть из чего выбирать: у объектов без групп он идёт прежним чередом."""
        asked = []
        seed = lambda: asked.append(1) or len(asked)
        th = self.thing(clips={'start': [], 'idle': []}, sets={'пути': [('start', 1.0), ('idle', 3.0)]}, _clip=lambda clip: None)
        self.assertEqual([th.pick(c, seed) for c in ('idle', 'нет такой', None)], ['idle', 'start', 'start'])
        self.assertEqual(asked, [])
        th.default = 'пути'
        got = [th.pick('нет такой', seed) for _ in range(400)]
        self.assertEqual((set(got), len(asked)), ({'start', 'idle'}, 400))
        self.assertAlmostEqual(got.count('idle') / 400, 0.75, delta=0.08)

    def test_groups_from_the_file(self):
        """Группы анимаций — из текста объекта: имя и анимации с весами, переносы строк — как в файлах игры."""
        text = 'version 3\r\nextends "Metadata/Parent"\r\n\r\nAnimationController\r\n{\r\n\tdefault_animation = "пути"\r\n\tgroup = "пути"\r\n\tgroup_entry = "первый 1"\r\n\tgroup_entry = "второй 2.5"\r\n\tgroup = "другая"\r\n\tgroup_entry = "третий 1"\r\n}\r\n'
        th = F.Thing(types.SimpleNamespace(files=types.SimpleNamespace(text=lambda path: text)), 'снаряд.ao')
        self.assertEqual((th.default, th.sets), ('пути', {'пути': [('первый', 1.0), ('второй', 2.5)], 'другая': [('третий', 1.0)]}))

    def test_view_longer_than_its_animation(self):
        """Отрезок с событиями позже конца своей анимации длится до названного конца: кости уже стоят, а извержения идут. Без таких событий
        конец отрезка — конец анимации."""
        th = self.thing(views={'вся': ('start', 0.0, 4500.0, ()), 'пустая': ('start', 0.0, 4500.0, ()), 'часть': ('start', 500.0, 800.0, ())})
        th.every = dict(th.every, вся=[{'type': 'ParticleEffectEventType', 'filename': 'a.pet', 'time': 4.0}], пустая=[{'type': 'ParticleEffectEventType', 'filename': 'a.pet', 'time': 0.9}])
        self.assertEqual([th.track(k) for k in ('вся', 'пустая', 'часть')], [('start', 0.0, 4.5), ('start', 0.0, 1.0), ('start', 0.5, 0.30000000000000004)])

    def test_events_of_a_repeated_span(self):
        """Событие из самого начала повторённого отрезка — одно на все круги, остальные — на каждом; конец отрезка кончает всё."""
        th = self.thing()
        got = [(e['filename'], round(t0, 3), round(t1, 3), named) for e, t0, t1, named in th.shows(th.spans(until=2.2), ('ParticleEffectEventType',))]
        self.assertEqual(got, [('a.pet', 0.0, 1.0, False), ('b.pet', 1.0, 2.2, False), ('c.pet', 1.1, 1.3, True), ('c.pet', 1.6, 1.8, True), ('c.pet', 2.1, 2.2, True)])
        self.assertEqual([th.round(t, th.spans(until=2.2)) for t in (0.0, 1.0, 1.1)], [1.0, 0.5, None])
        self.assertEqual(th.moment('contact', th.spans()), 0.4)
        self.assertEqual(th.moment('fadeout', th.spans(until=3.0, end='fadeout')), 3.0)      # не событие, а анимация: миг, когда она начнётся
        self.assertRaises(KeyError, th.moment, 'smash', th.spans())

    def show(self, th):
        mesh = dict(D.CARD, place=np.arange(len(D.CARD['pos'])))
        th.posed, th.fires = (lambda m, x, spans, reach=None: m['pos']), (lambda: {})
        kit = types.SimpleNamespace(thing=lambda p: th, dress=lambda p: [(mesh, 'м')], pet=lambda p: [], old=lambda p: [], lib=shop(м=[paint_of(SHINE)]))
        return F.Show(kit)

    def test_object_on_the_ground(self):
        """Стоит с первого до последнего мгновения отрезков, проступает за appear секунд, размер — свой и правила."""
        th = self.thing(size=2.0)
        show = self.show(th)
        show.stay('метка.ao', np.array([50.0, 0.0, 0.0]), 1.0, th.spans(), appear=0.5, size=3.0)
        (_kind, start, (_skins, state)), = show.items
        self.assertEqual((start, state(0.9), state(2.6)), (1.0, None, None))
        self.assertEqual([round(state(t)['fade'], 3) for t in (1.0, 1.25, 2.0)], [0.0, 0.5, 1.0])
        self.assertEqual((state(2.0)['scale'], state(2.0)['origin'].tolist()), (6.0, [50.0, 0.0, 0.0]))
        self.assertAlmostEqual(state(1.5)['lines'][G.SHARE], 0.5)

    def test_bones_fade_the_picture(self):
        """Четвёртая дорожка кости — сдвиг рисунка и непрозрачность: так проступают линии от стен к шару у статуи ваал. Между ключами — прямо,
        после последнего — как в нём; точка сетки берёт среднее своих костей по весам. Первые связки (recipe 1) сняты без неё."""
        row = lambda bone, keys: bytes(1) + struct.pack('<8I', bone, 0, 0, 0, 0, 0, len(keys), 0) + np.array(keys, '<f4').tobytes()
        tints = {}
        self.assertEqual(F.boss_model.ast_tracks(row(0, []) + row(1, [[0, 0, 0, 0], [30, 0.5, -1, 1]]), 2, tints=tints), {0: (None, None, None), 1: (None, None, None)})
        self.assertEqual({b: k.tolist() for b, k in tints.items()}, {1: [[0, 0, 0, 0], [30, 0.5, -1, 1]]})
        th = self.thing(_clip=lambda clip: ({'bones': [{'name': 'a'}, {'name': 'b'}], 'tints': tints if clip == 'start' else {}}, 30.0, 45.0))
        mesh = dict(D.CARD, bones=np.array([[0, 1]] * 4), weights=np.array([[1.0, 0.0], [0.0, 1.0], [2.0, 2.0], [0.0, 3.0]]))
        got = th.tint(mesh, 0.5, th.spans())
        np.testing.assert_allclose(got['colour'], [[1, 1, 1, 1], [1, 1, 1, 0.5], [1, 1, 1, 0.75], [1, 1, 1, 0.5]])
        np.testing.assert_allclose(got['uv'] - mesh['uv'], [[0, 0], [0.25, -0.5], [0.125, -0.25], [0.25, -0.5]])
        self.assertEqual(th.tint(mesh, 1.2, th.spans()), {})                                                       # в idle кости рисунка не трогают
        show = self.show(th)
        show.kit.dress = lambda p: [(dict(mesh, place=np.arange(4)), 'м')]
        for recipe, seen in ((1, None), (2, [1.0, 0.0, 0.5, 0.0])):                                                 # в первый миг вторая кость ещё не видна
            show.items, show.kit.lib.recipe = [], recipe
            show.stay('метка.ao', np.zeros(3), 1.0, th.spans())
            snap = show.items[0][2][1](1.0)
            self.assertEqual(snap['colour'][:, 3].tolist() if 'colour' in snap else None, seen)

    def test_same_things_share_their_casts(self):
        """Одинаково летящих сколько угодно, а частицы нового формата считаются на первых из них; повторы их события — внутри одного счёта."""
        th = self.thing()
        show = self.show(th)
        show.kit.pet = lambda p: [{'is_continuous': True}, {}]
        show.kit.emitters = lambda file, place, t, seed, stop, only=None, whole=None: [(file, round(t, 2), only, whole and round(whole, 2))]
        for x in (0.0, 100.0, 200.0):
            show.play('метка.ao', lambda t, x=x: ([x, 0.0, 0.0], (0.0, 0.0, 0.0, 1.0)), 0.0, th.spans(until=2.0), same=('прямо', 2))
        got = [what for kind, _start, what in show.items if kind == 'всплеск']
        self.assertEqual([at.tolist() for _cast, at in got], [[0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [200.0, 0.0, 0.0]])
        self.assertTrue(got[0][0] is got[2][0] and got[0][0] is not got[1][0])
        self.assertEqual(got[0][0].ems, [('a.pet', 0.0, None, None), ('b.pet', 1.0, None, None), ('b.pet', 1.5, [1], None), ('c.pet', 1.1, None, 0.2), ('c.pet', 1.6, None, 0.2)])  # сколько длится событие — только у того, чей конец назван

    def test_red_hot_thing(self):
        """effects.hits.light: раскалённый светит до своего события, потом гаснет за десятую секунды."""
        th = self.thing()
        show = self.show(th)
        show.stay('комета.ao', np.array([50.0, 0.0, 0.0]), 1.0, th.spans(), ember={'bone': 'хвост', 'rgb': [1.0, 0.25, 0.05], 'radius': 700, 'until': 'contact'})
        lamp, = show.lamps
        self.assertEqual((lamp.at(0.9), lamp.at(1.6)), (None, None))
        at, rgb, radius = lamp.at(1.2)
        self.assertEqual((at.tolist(), rgb.tolist(), radius), ([60.0, 0.0, 0.0], [1.0, 0.25, 0.05], 700.0))
        self.assertAlmostEqual(lamp.at(1.45)[1][0], 0.5)

    def test_projectile(self):
        """Снаряд играет, пока летит, и бьёт там, куда упал; луч мимо цели удара не ставит."""
        th = self.thing()
        show, row = self.show(th), {'AOFiles': ['шар.ao'], 'LoopAnimationIds': ['idle'], 'ImpactAnimationIds': ['fadeout']}
        flight = F.Flight([0.0, 0.0, -100.0], [0.0, -300.0, 0.0], 0.0, 0.3, 0.0)
        show.fly(row, flight)
        self.assertEqual([round(start, 3) for _k, start, _w in show.items], [0.0, 0.3])
        show.fly(row, flight, False)
        self.assertEqual(len(show.items), 3)


class LightTest(unittest.TestCase):
    AO = '''client
{
	Lights
	{
		light = "point"
		bone_name = "head"
		state = "on"
		colour = "0.4 0.1 0.1"
		position = "0 0 -20"
		radius = 300
		state = "green"
		colour = "0.2 0.3 0.1"
		radius = 300
		state = "off"
		colour = "0 0 0"
	}
	AttachedAnimatedObject
	{
		attached_object = "head_jnt Metadata/лампа.ao"
	}
	on_spit_01 = { GetAttachedAOByType( 'Metadata/лампа.ao' ).SetLightState( green, 0.1 ); }
	on_end_spit_01 = { GetAttachedAOByType( 'Metadata/лампа.ao' ).SetLightState( on, 0.5 ); }
}'''

    def test_fall(self):
        """Свет сходит в ноль у края, и край зависит от яркости источника."""
        d = np.array([0.0, 50.0, 150.0, 290.0, 5000.0])
        k = L.reach(d, np.array([0.4, 0.1, 0.1]), 300.0)
        self.assertAlmostEqual(k[0], L.PEAK)
        self.assertTrue((np.diff(k) < 0).all() and k[-1] == 0.0)
        self.assertEqual(L.reach(np.array([400.0]), np.array([0.1, 0.0, 0.0]), 300.0)[0], 0.0)
        self.assertGreater(L.reach(np.array([400.0]), np.array([4.0, 0.0, 0.0]), 300.0)[0], 0.0)
        self.assertEqual(L.reach(np.array([1.0]), np.zeros(3), 300.0)[0], 0.0)

    def test_records(self):
        light, = L.lights_in(self.AO)
        self.assertEqual((light['bone'], light['usual'], sorted(light['states'])), ('head', 'on', ['green', 'off', 'on']))
        self.assertEqual(L.attached_in(self.AO), [('head_jnt', 'Metadata/лампа.ao')])
        self.assertEqual(L.turns_in(self.AO), [('spit_01', False, 'Metadata/лампа.ao', 'green', 0.1), ('spit_01', True, 'Metadata/лампа.ao', 'on', 0.5)])

    def test_loop_closes(self):
        """К концу петли свет возвращается к тому, с которым она начинается."""
        light, = L.lights_in(self.AO)
        lamp = L.Lamp(light, lambda t: (np.eye(4), np.zeros(3)), 'on', [(1.0, 'green', 0.1)], 4.0)
        np.testing.assert_allclose(lamp.at(0.5)[1], [0.4, 0.1, 0.1])
        np.testing.assert_allclose(lamp.at(2.0)[1], [0.2, 0.3, 0.1])
        np.testing.assert_allclose(lamp.at(4.0)[1], [0.4, 0.1, 0.1])
        np.testing.assert_allclose(lamp.at(0.5)[0], [0.0, 0.0, -20.0])
        off = L.Lamp(light, lambda t: (np.eye(4), np.zeros(3)), 'off')
        self.assertIsNone(off.at(1.0))

    def test_flare(self):
        """Свет эффекта — по ключам его анимации, от начала до конца."""
        light = {'place': np.array([[0.0, 0, 0, -40]]), 'colour': np.array([[0.0, 0, 0, 0], [30, 0.7, 0, 0]]),
                 'radius': np.array([[0.0, 50], [30, 450]]), 'fps': 30, 'length': 1.0}
        f = L.Flare(light, [10.0, 0.0, 0.0], 2.0)
        self.assertIsNone(f.at(1.9))
        at, rgb, radius = f.at(2.5)
        np.testing.assert_allclose(at, [10.0, 0.0, -40.0])
        self.assertAlmostEqual(rgb[0], 0.35)
        self.assertAlmostEqual(radius, 250.0)
        self.assertIsNone(f.at(3.1))

    def test_flare_of_a_repeated_animation(self):
        """Свет объекта, который повторяет анимацию: дорожка начинается снова, место — в осях объекта и в его размере."""
        light = {'place': np.array([[0.0, 0, 0, -40]]), 'colour': np.array([[0.0, 0, 0, 0], [30, 1.0, 0, 0]]), 'radius': np.array([[0.0, 100]]), 'fps': 30, 'length': 1.0}
        f = L.Flare(light, lambda t: (np.array([5.0, 0.0, 0.0]), np.eye(3), 2.0), 1.0, 9.0, 0.0, 1.0, 2.0)
        at, rgb, radius = f.at(1.25)                            # вдвое быстрее: полсекунды дорожки
        self.assertEqual((at.tolist(), radius), ([5.0, 0.0, -80.0], 200.0))
        self.assertAlmostEqual(rgb[0], 0.5)
        self.assertAlmostEqual(f.at(1.75)[1][0], 0.5)           # второй круг
        self.assertIsNone(f.at(9.1))

    def test_light_never_burns_stronger_than_its_ceiling(self):
        """У самого источника сила — PEAK, дальше только меньше: и у тусклого, и у яркого."""
        for rgb in ([0.1, 0.0, 0.0], [1.0, 0.25, 0.05]):
            k = L.reach(np.linspace(0.0, 900.0, 40), np.array(rgb), 700.0)
            self.assertEqual(float(k.max()), L.PEAK)
            self.assertTrue((np.diff(k) <= 0).all())

    def test_lamp_put_out_by_the_rule(self):
        """effects.dark гасит источник названной кости, остальные горят; кость без источника — отказ."""
        texts = {'босс.ao': self.AO, 'metadata/лампа.ao': self.AO.replace('"head"', '"jaw"').split('AttachedAnimatedObject')[0] + '}'}
        kit = types.SimpleNamespace(files=types.SimpleNamespace(text=lambda p: texts[p.lower()]))
        lamps = lambda *dark: F.lamps_on(kit, 'босс.ao', [], ['head', 'jaw'], lambda t: np.zeros(3), 2.0, dark)
        self.assertEqual([len(lamps()), len(lamps('head')), len(lamps('jaw')), len(lamps('head', 'jaw'))], [2, 1, 1, 0])
        self.assertRaises(KeyError, lamps, 'tail')

    def test_lamp_switched_on_by_the_scenario(self):
        """effects.lamps: источник, который в бою включает сценарий, горит в названном состоянии весь круг; один объект, прикреплённый
        дважды, включается один раз; место — точка на кости. Нет такого источника или состояния — отказ."""
        block = 'Lights { light = "point" bone_name = "камень" state = "off" colour = "0.003 0 0" radius = 150 state = "on" colour = "3 0 0" radius = 150 } '
        kit = types.SimpleNamespace(files=types.SimpleNamespace(text=lambda p: 'client { ' + block * 2 + '}'))
        W = np.eye(4)
        W[3, :3] = [5.0, 0.0, -100.0]
        spans = [(0.0, 2.0, 'анимация', lambda t: [W], 0.0)]
        lamps = lambda fight, sockets=None, name='камень': F.lamps_on(kit, 'босс.ao', spans, [name], lambda t: np.zeros(3), 2.0, (), 1.0, fight, sockets)
        shine = lambda found: [x is not None and round(float(x[1][0]), 3) for x in (l.at(0.5) for l in found)]
        self.assertEqual(shine(lamps({})), [0.003, 0.003])
        self.assertEqual(shine(lamps({'камень': 'on'})), [3.0, 0.003])
        socket = lamps({'камень': 'on'}, {'камень': ('jaw', [0.0, -50.0, 0.0])}, 'jaw')
        self.assertEqual(shine(socket), [3.0, False])
        np.testing.assert_allclose(socket[0].at(0.5)[0], [5.0, -50.0, -100.0])
        self.assertRaises(KeyError, lamps, {'хвост': 'on'})
        self.assertRaises(KeyError, lamps, {'камень': 'нет такого'})

    def test_halo_of_a_shining_body(self):
        """Отсвет раскалённого тела: сила идёт по ломаной от включения, вне своего времени его нет."""
        h = L.Halo(lambda t: np.array([0.0, t, -50.0]), [2.0, 0.5, 0.0], 80, [[0, 0], [0.5, 1], [1.5, 0]], 1.0, 3.0)
        self.assertEqual([h.at(t) for t in (0.5, 1.0, 2.5, 3.5)], [None] * 4)
        at, rgb, radius = h.at(1.25)
        np.testing.assert_allclose(at, [0.0, 1.25, -50.0])
        np.testing.assert_allclose(rgb, [1.0, 0.25, 0.0])
        self.assertEqual(radius, 80.0)

    def test_shine_needs_a_facing_side(self):
        lamp = [(np.array([0.0, 0.0, -100.0]), np.array([0.5, 0.5, 0.5]), 300.0)]
        up, down = np.array([[0.0, 0.0, -1.0]], np.float32), np.array([[0.0, 0.0, 1.0]], np.float32)
        p = np.zeros((1, 3), np.float32)
        self.assertGreater(L.shine(lamp, p, up)[0, 0], 0.0)
        self.assertEqual(L.shine(lamp, p, down)[0, 0], 0.0)


class DrawTest(unittest.TestCase):
    def setUp(self):
        self.cam = D.Camera(LOOK, 1500.0)

    def test_layers_over_depth(self):
        """Слой важнее глубины: то, что игра кладёт поверх, видно и позади ближнего."""
        near = {'pix': np.array([0]), 'z': np.array([10.0]), 'rgb': np.array([[1.0, 0.0, 0.0]]), 'a': np.array([1.0]), 'order': 3}
        far = {'pix': np.array([0]), 'z': np.array([90.0]), 'rgb': np.array([[0.0, 1.0, 0.0]]), 'a': np.array([1.0]), 'order': 5}
        np.testing.assert_allclose(D.lay(np.zeros((1, 3)), [far, near])[0], [0.0, 1.0, 0.0])
        far['order'] = 3
        np.testing.assert_allclose(D.lay(np.zeros((1, 3)), [far, near])[0], [1.0, 0.0, 0.0])

    def test_half_covering(self):
        half = {'pix': np.array([1]), 'z': np.array([5.0]), 'rgb': np.array([[0.2, 0.2, 0.2]]), 'a': np.array([0.5]), 'order': 5}
        out = D.lay(np.full((2, 3), 0.4), [half])
        np.testing.assert_allclose(out, [[0.4] * 3, [0.4] * 3])

    def test_shared_edge_once(self):
        """Общий край двух треугольников достаётся одному: прозрачный квадрат ложится ровно."""
        xy = np.array([[1.0, 1.0], [9.0, 1.0], [9.0, 9.0], [1.0, 9.0]])
        _t, pix, w = D.raster(xy, np.array([[0, 1, 2], [0, 2, 3]]), 12)
        self.assertEqual(len(pix), 64)
        self.assertEqual(len(np.unique(pix)), 64)
        np.testing.assert_allclose(w.sum(1), 1.0, atol=1e-5)

    def test_discs_are_round(self):
        """Край плоского диска становится вдвое чаще и остаётся на своей окружности; камень — не диск."""
        n = 24
        t = np.arange(n) * 2 * math.pi / n
        ring = np.stack([np.cos(t), np.sin(t), t * 0], 1)
        disc = {'pos': np.concatenate([[[0.0, 0, 0]], ring * 5]), 'uv': np.concatenate([[[0.5, 0.5]], 0.5 + ring[:, :2] / 2]), 'cuts': None,
                'tri': np.stack([np.zeros(n, int), 1 + np.arange(n), 1 + (np.arange(n) + 1) % n], 1), 'nrm': np.tile([0.0, 0, 1], (n + 1, 1)), 'tan': np.tile([1.0, 0, 0, 1], (n + 1, 1))}
        self.assertTrue(D.is_disc(disc))
        finer = D.rounder(disc)
        r = np.linalg.norm(finer['pos'], axis=1)
        self.assertEqual(int((r > 4.999).sum()), 2 * n)
        self.assertEqual(len(finer['tri']), 4 * n)
        np.testing.assert_allclose(np.linalg.norm(finer['uv'][r > 4.999] - 0.5, axis=1), 0.5, atol=1e-9)
        stone = dict(disc, pos=disc['pos'] + np.array([0, 0, 1.0]) * np.arange(n + 1)[:, None])
        self.assertFalse(D.is_disc(stone))

    def test_smear(self):
        """Размытие нарисованного: ровное место не меняется, рядом с ярким — тянет его свет вдоль вектора."""
        side = 48
        cam = D.Camera([0.0, 0.0, 0.0], 100 / D.HALF)
        picture = np.full((side * side, 3), 0.2)
        cam.picture = picture
        env = types.SimpleNamespace(camera=cam, blow=0.0)
        spot = np.array([[0.0, 0.0, 0.0]])
        def smear(way):
            args = {'world_pos': G.V(G.PIX, spot), 'world_blur_vec': G.V(G.PIX, np.array([way], float))}
            run = types.SimpleNamespace(env=env, dtype=np.float32, arg=lambda i, k, name, size: args[name], same=lambda *v: (G.PIX, [x.a for x in v]))
            return D.DrawEnv.nodes['WorldspaceMotionBlur'](run, None, None)['blur_color'].a[0]
        np.testing.assert_allclose(smear([60, 0, 0]), 0.2, atol=1e-6)
        u = cam.screen(spot + [60, 0, 0], side)[0, 0]
        x = np.tile(np.arange(side), side)
        picture[(x > min(u, side / 2) + 2) & (x < max(u, side / 2) - 2)] = 1.0            # яркая полоса на пути, но не в самой точке
        self.assertGreater(smear([60, 0, 0])[0], 0.4)
        np.testing.assert_allclose(smear([0, 0, 0]), 0.2, atol=1e-6)

    def test_blow_of_a_hit(self):
        """Размытие в миг удара идёт тремя шагами, сдвинутыми от точки экрана к точке: раскалённое рассыпается белыми точками — доля их
        видна цветом, остальной свет идёт только в сияние."""
        hot = lambda r: np.where((r > 0.30) & (r < 0.34), 40.0, 0.0) * np.ones((1, 3))      # узкая раскалённая полоса на пути
        white, spare = D._blow(hot, 3, 1.0)
        steps = [(i + (g + 0.5) / D.GRAINS) / 3 for g in range(D.GRAINS) for i in range(3)]
        hits = sum(0.30 < r < 0.34 for r in steps)
        self.assertEqual(hits, 1)                              # одна точка экрана из восьми
        np.testing.assert_allclose(white, 1 / D.GRAINS, atol=1e-6)
        np.testing.assert_allclose(white + spare, 40.0 * (5 / 6) / 1.5 / D.GRAINS, rtol=1e-6)
        np.testing.assert_allclose(D._blow(lambda r: np.full((2, 3), 0.25), 3, 1.0)[0], 0.25, atol=1e-6)        # ровное место прежнее
        np.testing.assert_allclose(D._blow(lambda r: np.full((2, 3), 0.25), 3, 2.0)[0], 0.5, atol=1e-6)         # effects.bright правила

    def test_blow_takes_everything_opaque(self):
        """Размывается весь непрозрачный кадр: и искры, что легли позже размытия, и свет ярче белого, но не то, что за телом; прозрачные
        слои ложатся сверху. У связок с recipe 1 такого слоя нет."""
        side = 4
        fr = D.Frame(np.full((side * side, 3), 0.1, np.float32), np.full(side * side, 10.0), types.SimpleNamespace(), side, 1.0, None)
        fr.extra = np.zeros((side * side, 3), np.float32)
        fr.extra[7] = 5.0                                      # раскалённая прожилка тела
        took = []

        def shade(em, snap, camera, *a):
            took.append(camera.picture.copy())
            return {'pix': np.array([5]), 'z': np.array([9.0]), 'front': np.array([9.0]), 'rgb': np.array([[0.6, 0.6, 0.6]], np.float32), 'a': np.ones(1, np.float32), 'extra': np.array([[2.0, 0, 0]], np.float32)}
        fr.add([types.SimpleNamespace(smears=True, order=D.FIRST, shade=shade)], None, None)
        self.assertEqual((took, fr.soft), ([], []))            # ждёт, пока нарисуют остальное
        spark = {'pix': np.array([1, 2]), 'z': np.array([1.0, 99.0]), 'front': np.array([1.0, 99.0]), 'rgb': np.ones((2, 3), np.float32), 'a': np.ones(2, np.float32), 'extra': np.full((2, 3), 3.0, np.float32), 'order': 5}
        smoke = {'pix': np.array([5]), 'z': np.array([1.0]), 'front': np.array([1.0]), 'rgb': np.zeros((1, 3), np.float32), 'a': np.full(1, 0.5, np.float32), 'order': 5}
        fr.soft += [spark, smoke]
        fr.sparks.append(spark)
        fr.finish()
        np.testing.assert_allclose(took[0][[0, 1, 2, 7]].mean(1), [0.1, 4.0, 0.1, 5.1], rtol=1e-6)
        np.testing.assert_allclose((fr.colour[5], fr.extra[5]), ([0.3, 0.3, 0.3], [1.0, 0.0, 0.0]), rtol=1e-6)    # дым лёг сверху
        blur = graph([('WorldspaceMotionBlur', 0, '', {})])
        blur.meta['overriden_blend_mode'] = 'GBufferSurfaces'
        lib, card = shop(м=[blur]), {'pos': D.CARD['pos'], 'uv': D.CARD['uv'], 'nrm': D.CARD['nrm'], 'tan': D.CARD['tan'], 'tri': D.CARD['tri'], 'cuts': None}
        self.assertEqual([D.Skin(lib, card, 'м').smears, D.Skin(lib, card, 'м').mode], [False, 'GBufferSurfaces'])
        lib.recipe = 2
        self.assertEqual([D.Skin(lib, card, 'м').smears, D.Skin(lib, card, 'м').mode, D.Skin(lib, card, 'м').order], [True, 'AlphaBlend', D.FIRST])
        trail = D.Ribbon(lib, {'material': 'м'}, 1)             # смаз за взмахом — лента, а не вспышка
        self.assertEqual([trail.smears, trail.mode], [False, 'GBufferSurfaces'])

    def test_folded_trail_covers_itself(self):
        """Лента, сложенная вдвое: куски в одной точке закрывают друг друга — непрозрачность не больше единицы, а край остаётся краем."""
        blur = graph([('WorldspaceMotionBlur', 0, '', {})])
        blur.meta['overriden_blend_mode'] = 'GBufferSurfaces'
        lib, wide = shop(м=[blur]), 2 * D.FINE
        whole, half = [y * wide + x for y in range(D.FINE) for x in range(D.FINE)], [D.FINE + y * wide for y in range(D.FINE)]
        pix = np.array(whole * 3 + half * 2)                    # левая точка кадра накрыта трижды, у правой — одна кромка, дважды
        f = {'pix': pix, 'z': np.ones(len(pix)), 'front': np.ones(len(pix)), 'rgb': np.full((len(pix), 3), 0.5), 'glow': np.zeros((len(pix), 3)), 'a': np.ones(len(pix))}
        for recipe, a in ((1, [3.0, 2.0 / D.FINE]), (2, [1.0, 1.0 / D.FINE])):
            lib.recipe = recipe
            trail = D.Ribbon(lib, {'material': 'м'}, 1)
            trail._band, trail.earth, trail.solid = (lambda *_: f), False, lambda: False
            got = trail.shade(None, None, types.SimpleNamespace(picture=None), 2, np.ones(4), 1.0, None)
            np.testing.assert_allclose(got['a'], a, atol=1e-5)
            np.testing.assert_allclose(got['rgb'], 0.5)

    def test_only_the_facing_side(self):
        """Изнанку сеток игра не рисует: полые сетки у неё двойные, вторая сторона — отдельные треугольники. Волне нужны обе: по
        записи боя она вдвое сильнее, чем с одной лицевой."""
        square, side = np.array([[-90.0, -90, -50], [90, -90, -50], [90, 90, -50], [-90, 90, -50]]), 64
        down = np.array([[0, 1, 2], [0, 2, 3]])                 # обход, чья лицевая сторона смотрит в землю
        up, both = down[:, ::-1], np.concatenate([down, down[:, ::-1]])
        x, y = self.cam.screen(np.array([[10.0, 0.0, -50.0]]), side)[0, :2].astype(int)

        def seen(tri, colour=(0.1, 0.0, 0.0, 1.0), cull=True, **meta):
            mesh = {'pos': square, 'uv': np.zeros((4, 2)), 'nrm': np.tile([0.0, 0, -1], (4, 1)), 'tan': np.tile([1.0, 0, 0, 1], (4, 1)), 'tri': tri, 'cuts': None}
            skin = D.Skin(shop(м=[paint_of(dict(SHINE, **meta), AlbedoColor=colour)]), mesh, 'м', cull=cull)
            fr = D.Frame(np.zeros((side * side, 3)), np.full(side * side, 1e9), self.cam, side, 1.0, None)
            fr.add([skin], None, {'local': square, 'origin': [0.0, 0.0, 0.0], 't': 0.0, 'start': 0.0})
            return round(float((fr.move() if fr.moves else fr.finish())[y * side + x, 0]), 4)
        self.assertEqual((seen(up), seen(down), seen(both)), (0.1, 0.0, 0.1))
        self.assertEqual((seen(down, cull=False), seen(down, render_state_overwrite={'cull_mode': 'none'})), (0.1, 0.1))
        wave = dict(colour=(0.3, 0.0, 0.0, 0.0), overriden_blend_mode='Shimmer')
        self.assertEqual((seen(up, **wave), seen(down, **wave), seen(both, **wave)), (0.3, 0.3, 0.6))

    def test_edge_glow_is_one_sided(self):
        """Отблеск края (Френель): к камере лицом — самый слабый, боком — полный; изнанка — тоже полный, а не как лицо."""
        cam = types.SimpleNamespace(pos=[0.0, 0.0, -100.0])
        def edge(normal):
            nodes = [('ConstantFloat3', 0, '', {'parameters': [{'value': [0.0, 0.0, 0.0]}]}), ('ConstantFloat3', 1, '', {'parameters': [{'value': normal}]}),
                     ('FresnelFactor', 0, '', {'parameters': [{'value': 0.1}]})]
            links = [(('ConstantFloat3', i, 'output'), ('FresnelFactor', 0, name, '')) for i, name in enumerate(('world_pos', 'world_normal'))]
            return float(answer(graph(nodes, links), ('FresnelFactor', 0, ''), env=D.DrawEnv(None, cam))['fresnel_factor'].a.ravel()[0])
        self.assertAlmostEqual(edge([0.0, 0.0, -1.0]), 0.1, places=4)
        self.assertAlmostEqual(edge([0.0, math.sqrt(0.75), -0.5]), 0.1 + 0.9 * 0.5 ** 5, places=4)
        self.assertAlmostEqual(edge([1.0, 0.0, 0.0]), 1.0, places=4)
        self.assertAlmostEqual(edge([0.0, 0.0, -0.5]), 0.1 + 0.9 * 0.5 ** 5, places=4)      # смешанная из двух короче единицы: такой и берётся
        self.assertAlmostEqual(edge([0.0, 0.0, 1.0]), 1.0, places=4)

    def test_wave_moves_only_its_place(self):
        side = 32
        picture = np.random.default_rng(3).random((side, side, 3))
        move = np.zeros((side, side, 4), np.float32)
        np.testing.assert_array_equal(D.bend(picture, move, self.cam), picture)
        move[8:12, 8:12, 0] = 0.5
        out = D.bend(picture, move, self.cam)
        same = (out == picture).all(2)
        self.assertFalse(same[8:12, 8:12].any())
        self.assertEqual(int((~same).sum()), 16)

    def test_fine_waves_over_rough(self):
        """Лента искажает чаще точек кадра: сетка сдвигов тогда мельче, волна крупнее ложится на неё целыми точками. За телом сдвига нет."""
        side, n = 4, D.FINE
        fr = D.Frame(np.zeros((side * side, 3)), np.full(side * side, 10.0), None, side, 1.0, None)
        push = lambda *x: np.array([[v, 0, 0, 0] for v in x], np.float32)
        fr.moves.append((np.array([side + 1]), np.array([1.0]), push(0.5), 1))
        np.testing.assert_allclose(fr.move()[:, 0], np.eye(1, side * side, side + 1)[0] * 0.5)
        wide = side * n
        first = n * wide + n                                   # левая верхняя мелкая точка той же точки кадра
        fr.moves.append((np.array([first, 0]), np.array([1.0, 99.0]), push(0.25, 0.25), n))
        fr.fine = n
        got = fr.move()[:, 0].reshape(wide, wide)
        want = np.zeros((wide, wide))
        want[n:2 * n, n:2 * n] = 0.5
        want[n, n] += 0.25
        np.testing.assert_allclose(got, want)

    def test_wave_mixes_colours_not_places(self):
        """Соседние точки волны тянут картинку в разные стороны: глаз видит смесь того, что они взяли, а не место посередине."""
        from PIL import Image
        side, big = 8, 8 * F.SCALE
        scene = F.Scene.__new__(F.Scene)
        scene.side, scene.dist = side, 200 / D.HALF
        cam = D.Camera([0.0, 0.0, 0.0], 200 / D.HALF)
        colour = np.zeros((big, big, 3), np.float32)
        colour[:, big // 2:] = 1.0                             # слева темно, справа светло
        fr = D.Frame(colour.reshape(-1, 3), np.full(big * big, 1e9), cam, big, 1.0, None)
        x, y, step = 2 * F.SCALE, 2 * F.SCALE, big / 2 / (D.WIDE[0] * D.BENT * big / 400)      # точка кадра (2, 2); сдвиг на полкадра
        at = np.array([(y + b) * big + x + a for b in range(F.SCALE) for a in range(F.SCALE)])
        fr.moves.append((at, np.ones(len(at)), np.array([[step * (1 if i % 2 else -1), 0, 0, 0] for i in range(len(at))], np.float32), 1))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(F, 'glare', lambda c, calm, half, width, top=None: np.zeros_like(calm)):
            scene.save(fr, np.zeros((side, side, 3)), Path(d) / 'a.png')
            got = np.asarray(Image.open(Path(d) / 'a.png')).astype(int)[..., 0]
        self.assertEqual(int(got[2, 2]), int(round(float(D.to_srgb(np.array([0.5]))[0]) * 255)))
        self.assertEqual((int(got[2, 1]), int(got[2, 6])), (0, 255))

    def test_picture_of_a_wave_turned_edge_on(self):
        """Там, где лента или волна к камере ребром, рисунок лежит мельче — и берётся размытее, чем рядом. Во сколько раз его сжал
        сам материал, учтено."""
        env, tex = D.DrawEnv(None, None), [np.zeros((256, 256, 4), np.float32)]
        env.count, env.part_of = 1, {G.PIX: np.zeros(4, np.int64)}
        env.near = ((np.array([0, 1, 2]), np.array([1, 2, 3])),)
        env.plain, env.keen = np.array([[k / 256, 0.0] for k in range(4)]), 0.0
        env.slope = np.array([[[0.0, k / 256], [0.0, 0.0]] for k in (1, 2, 8, 0.1)], np.float32)
        np.testing.assert_allclose(env.level(env.plain, tex), [0, 1, 3, 0], atol=1e-3)
        np.testing.assert_allclose(env.level(env.plain * 4, tex), [2, 3, 5, 0], atol=1e-3)

    def test_wave_shows_separate_copies(self):
        """Волна тянет картинку не больше чем на пятнадцать ровных шагов: искра видна рядом отдельных копий. И тянет то, что ярче
        белого, — срезанная до белого искра в волне погасла бы."""
        side, x0 = 240, 200
        cam = D.Camera([0.0, 0.0, 0.0], 500 / D.HALF)          # точка кадра — чуть больше четырёх единиц
        light = np.zeros((side, side, 3), np.float32)
        light[120, x0] = 10.0
        move = np.zeros((side, side, 4), np.float32)
        move[..., 2] = 3.0
        row = D.bend(np.minimum(light, 1.0), move, cam, light)[120, :, 0]
        on = row > 0
        self.assertEqual(int((on[1:] & ~on[:-1]).sum()), 15)
        far = 3.0 * D.BENT * D.WIDE[0] * side / 1000
        self.assertLess(abs(np.flatnonzero(on)[0] - (x0 - far)), 3)
        self.assertEqual(int(row[x0 + 1:].max()), 0)
        dull = D.bend(np.minimum(light, 1.0), move, cam)[120, :, 0]
        np.testing.assert_allclose(row, dull * 10, rtol=1e-4)
        move[..., 2] = 0.1                                     # слабая волна — меньше шагов
        few = D.bend(np.minimum(light, 1.0), move, cam, light)[120, :, 0]
        self.assertAlmostEqual(float(few.sum()), 10.0, places=3)

    def test_screen_of_the_game(self):
        """Искажение считается в долях экрана игры: взгляд — в его середине."""
        np.testing.assert_allclose(self.cam.project(np.array([self.cam.look]))[0, :2], [0.5, 0.5], atol=1e-6)
        side = self.cam.look + self.cam.right * D.WIDE[0] / 2
        self.assertAlmostEqual(self.cam.project(side[None])[0, 0], 1.0, places=5)

    def test_dust_is_lighter_in_the_spot(self):
        side = 64
        depth = self.cam.floor_depth(side).ravel()
        k = self.cam.bright(np.arange(side * side), depth, side)[:, 0]
        self.assertGreater(k.max(), 1.0 + 0.9 * D.SPOT)
        self.assertAlmostEqual(k.min(), 1.0, places=5)

    def test_what_lies_beyond_the_spot(self):
        """Пол за пятном света не виден, а то, что поднялось над ним, видно."""
        side = 64
        pix = np.array([side * side - 1])
        floor = self.cam.floor_depth(side).ravel()[pix]
        self.assertLess(self.cam.lying(pix, floor, side)[0], 0.05)
        high = self.cam.floor_depth(side, -D.HIGH).ravel()[pix]
        self.assertAlmostEqual(self.cam.lying(pix, high, side)[0], 1.0, places=5)

    @staticmethod
    def dds(levels):
        """Текстура DX10 в один канал: уровни — квадраты чисел 0…255."""
        n = len(levels[0])
        head = bytearray(148)
        head[:4] = b'DDS '
        struct.pack_into('<II', head, 12, n, n)
        struct.pack_into('<I', head, 28, len(levels))
        head[84:88] = b'DX10'
        struct.pack_into('<I', head, 128, 61)
        return bytes(head) + b''.join(np.asarray(m, np.uint8).tobytes() for m in levels)

    def test_small_copies_from_the_file(self):
        """Уменьшенные копии — из файла: мелкие капли в них художник уберёг, сами они не усредняются."""
        raw = self.dds([np.zeros((4, 4)), np.full((2, 2), 255)])
        mips = D.pictures(raw)
        self.assertEqual([m.shape for m in mips], [(4, 4, 4), (2, 2, 4)])
        self.assertEqual((mips[0][0, 0, 0], mips[1][0, 0, 0], mips[1][0, 0, 3]), (0.0, 1.0, 1.0))
        self.assertEqual([m.shape[0] for m in D.Textures(lambda p: raw).get('x.dds')], [4, 2, 1])

    def test_ready_picture_is_still_read(self):
        """Готовая картинка берётся из общего хранилища, но файл читается: его отпечаток нужен каждой петле."""
        asked, store = [], {}
        read = lambda p: asked.append(p) or self.dds([np.zeros((2, 2))])
        one, two = D.Textures(read, decoded=store).get('x.dds'), D.Textures(read, decoded=store).get('x.dds')
        self.assertIs(one, two)
        self.assertEqual(asked, ['x.dds', 'x.dds'])

    def test_lost_texture_is_named(self):
        said = []

        def lost(path):
            raise KeyError(path)
        self.assertIsNone(D.Textures(lost, said.append).get('нет.dds'))
        self.assertIn('нет.dds', said[0])

    def test_grains_are_drawn_finer(self):
        """Широкая ровная пыль рисуется в размере петли, а россыпь крупинок — мельче: иначе каждая станет чёрной точкой. Волна — всегда в полном."""
        class Run:
            state, memo, held = {}, {}, {}
        flat, tri = np.array([[-300.0, -300.0, 0.0], [300.0, -300.0, 0.0], [300.0, 300.0, 0.0], [-300.0, 300.0, 0.0]]), np.array([[0, 1, 2], [0, 2, 3]])
        even = lambda side: (np.arange(200, 260)[:, None] * side + np.arange(200, 260)).ravel()                 # ровное пятно
        line = lambda side: np.arange(100, 400) * side + 250                                                    # линия в одну точку
        for grain, pix, want in ((0.1, even, [(True, 480)]), (2.0, even, [(True, 480), (False, 480)]), (0.1, line, [(True, 480), (False, 480), (False, 960), (False, 1920)])):
            p, asked = D.Pass.__new__(D.Pass), []
            p.mode, p.cut, p.lib = 'AlphaBlend', None, types.SimpleNamespace(recipe=1)

            def points(run, env, full, pos, scr, tri, owner, camera, side, coarse, *a, **k):
                asked.append((coarse, side))
                n = len(pix(side))
                return {'pix': pix(side), 'z': np.ones(n), 'front': np.ones(n), 'a': np.ones(n), 'rgb': np.ones((n, 3)), 'glow': np.zeros((n, 3)), 'who': np.zeros(n, int)}, grain
            p._points, p.solid = points, lambda: False
            draw = lambda: p._cover(Run(), None, lambda name, k: flat, tri, np.zeros(4, int), np.zeros(4, bool), self.cam, 480, None, 1.0)
            draw()
            self.assertEqual(asked, want)
        asked.clear()
        p.bends = True                                         # сдвиги волны не сводятся: ей другой размер не годится никогда
        draw()
        self.assertEqual(asked, [(False, 480)])

    def test_thin_line_is_whole(self):
        """Молния у́же точки кадра — сплошная, и света в ней столько, сколько в её площади: такое считается чаще точек кадра."""
        side, (cam, floor) = 200, self.flat()                  # точка кадра — две единицы
        snap = {'pos': np.array([[0.0, 0.0, -5.0]]), 'size': np.array([[300.0, 0.7]]), 'angle': np.array([0.3]), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}
        for mode in ('Additive', 'AlphaBlend', 'AlphaTest'):
            f = D.Swarm(shop(молния=[paint_of({'overriden_blend_mode': mode, 'lighting_disabled': True}, EmissiveColor=(1, 1, 1, 1))]), D.CARD, 'молния').shade(None, snap, cam, side, floor, 1.0, None)
            self.assertEqual(len(np.unique(f['pix'])), len(f['pix']), mode)
            x = np.unique(f['pix'] % side)
            self.assertEqual(len(x), np.ptp(x) + 1, mode)      # ни одного разрыва по всей длине
            self.assertAlmostEqual(len(x) * 2, 300 * math.cos(0.3), delta=8)
            share = f['part'] if mode == 'AlphaTest' else f['a']
            self.assertAlmostEqual(float(share.sum()) * 4, 300 * 0.7, delta=25, msg=mode)
            self.assertLess(float(share.max()), 0.95)

    def test_hot_thread_in_a_wide_tube(self):
        """Трубка луча видна вся, а светится в ней нить у́же точки: тонкость такого слоя — по раскалённому, иначе нить рвётся в пунктир.
        Ровное раскалённое пятно и нить не ярче белого чаще не считаются; у связок с recipe 1 — как было."""
        side, p = 100, D.Pass.__new__(D.Pass)
        pix = (np.arange(20, 80)[:, None] * side + np.arange(20, 80)).ravel()
        for recipe, mode, light, wide, want in ((2, 'AlphaBlend', 8.0, 1, True), (1, 'AlphaBlend', 8.0, 1, False), (2, 'AlphaBlend', 0.5, 1, False),
                                                (2, 'AlphaBlend', 8.0, 20, False), (2, 'Additive', 8.0, 1, True)):
            p.mode, p.cut, p.lib = mode, None, types.SimpleNamespace(recipe=recipe)
            glow = np.zeros((len(pix), 3), np.float32)
            glow[np.abs(pix % side - 50) < wide / 2] = light
            f = {'pix': pix, 'a': np.full(len(pix), 0.2, np.float32), 'rgb': np.zeros_like(glow), 'glow': glow}
            self.assertEqual(p._thin(f, side), want, (recipe, mode, light, wide))

    def test_thin_bright_line_is_white_only_in_its_width(self):
        """Линия впятеро ярче белого и у́же точки кадра видна не ярче, чем белая той же ширины: на экране игры каждая точка срезана до
        белого. Остальной свет не пропадает — он светит сиянием; широкой линии это не касается."""
        side, (cam, floor), black = 200, self.flat(), lambda: np.zeros((200 * 200, 3), np.float32)
        snap = lambda wide: {'pos': np.array([[0.0, 0.0, -5.0]]), 'size': np.array([[300.0, wide]]), 'angle': np.array([0.3]), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}
        for mode in ('Additive', 'AlphaBlend', 'AlphaTest'):
            got = []
            for light in (0.2, 5.0):
                line = D.Swarm(shop(молния=[paint_of({'overriden_blend_mode': mode, 'lighting_disabled': True}, AlbedoColor=(0, 0, 0, 1), EmissiveColor=(light, light, light, 1))]), D.CARD, 'молния')
                fr = D.Frame(black(), floor.copy(), cam, side, 1.0, None)
                fr.add([line], None, snap(0.7))
                got.append((float(np.minimum(fr.finish(), 1.0)[:, 0].sum()), float(fr.extra[:, 0].sum())))
            (plain, none), (bright, more) = got
            self.assertEqual(none, 0.0, mode)
            self.assertTrue(0.7 < bright * 4 / 300 < 0.7 + 1.0, (mode, bright * 4 / 300))      # ширина белой линии: сама и не больше точки экрана игры
            self.assertAlmostEqual((bright + more) / plain, 25.0, delta=0.25, msg=mode)
        wide = D.Swarm(shop(молния=[paint_of({'overriden_blend_mode': 'Additive', 'lighting_disabled': True}, EmissiveColor=(5, 5, 5, 1))]), D.CARD, 'молния')
        fr = D.Frame(black(), floor.copy(), cam, side, 1.0, None)
        fr.add([wide], None, snap(40.0))
        self.assertGreater(float(fr.finish().max()), 4.9)
        self.assertEqual(float(fr.extra.max()), 0.0)

    def test_veins_are_drawn_finer(self):
        """Вырезанный камень, у которого светятся склоны рельефа, считается чаще точек кадра, каким бы ровным он ни казался: на
        крупной сетке рельеф сглажен, и прожилки гаснут. Без рельефа или без вырезания — как раньше."""
        relief, (cam, floor) = graph([('FresnelFactor', 0, '', {}), ('NormalTexToTbn', 0, '', {})], []), self.flat()
        snap = {'pos': np.array([[1.0, 1.0, -5.0]]), 'size': np.array([[80.0, 60.0]]), 'angle': np.array([0.3]), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}
        for mode, more, want in (('AlphaTest', [relief], [200, 400, 800]), ('AlphaTest', [], [200]), ('AlphaBlend', [relief], [200])):
            w = D.Swarm(shop(камень=[paint_of({'overriden_blend_mode': mode, 'lighting_disabled': True}, EmissiveColor=(1, 1, 1, 1)), *more]), D.CARD, 'камень')
            asked, own = [], w._points
            w._points = lambda *a, **k: asked.append(a[8]) or own(*a, **k)
            w.shade(None, snap, cam, 200, floor, 1.0, None)
            self.assertEqual(asked, want)

    def test_share_of_the_shine(self):
        """gloss записи effects.shade убавляет блик отдельно от света."""
        side, (cam, floor), got = 200, self.flat(), []
        snap = {'pos': np.array([[1.0, 1.0, -5.0]]), 'size': np.array([[80.0, 60.0]]), 'angle': np.array([0.3]), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}
        for matt in ({}, {'камень': 0.5}, {'камень': 0.0}):
            lib = shop(камень=[paint_of({'overriden_blend_mode': 'AlphaTest'}, AlbedoColor=(0, 0, 0, 1), SpecularColor=(0.5, 0.5, 0.5, 1))])
            lib.matt = matt
            got.append(float(D.Swarm(lib, D.CARD, 'камень').shade(None, snap, cam, side, floor, 1.0, None)['rgb'].mean()))
        self.assertGreater(got[0], 0.0)
        self.assertAlmostEqual(got[1], got[0] / 2, places=5)
        self.assertEqual(got[2], 0.0)

    def test_wide_stays_as_it_was(self):
        """Всё, что шире двух точек кадра, рисуется точка в точку как раньше, и мелкие искры тоже."""
        side, (cam, floor) = 200, self.flat()
        for size, mode in (([80.0, 60.0], 'Additive'), ([80.0, 60.0], 'AlphaTest'), ([6.0, 1.0], 'Additive')):
            snap = {'pos': np.array([[1.0, 1.0, -5.0]]), 'size': np.array([size]), 'angle': np.array([0.3]), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}
            got = []
            for fines in (True, False):
                w = D.Swarm(shop(пятно=[paint_of({'overriden_blend_mode': mode, 'lighting_disabled': True}, EmissiveColor=(1, 1, 1, 1))]), D.CARD, 'пятно')
                w.fines = fines
                got.append(w.shade(None, snap, cam, side, floor, 1.0, None))
            self.assertEqual(set(got[0]), set(got[1]))
            for k in got[0]:
                np.testing.assert_array_equal(got[0][k], got[1][k])

    def test_share_of_a_cut_out(self):
        """Вырезанное, посчитанное чаще, закрывает только свою долю точки: сквозь остальное видно то, что под ним."""
        side, (cam, floor) = 200, self.flat()
        snap = {'pos': np.array([[0.0, 0.0, -5.0]]), 'size': np.array([[300.0, 0.7]]), 'angle': np.array([0.3]), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}
        line = D.Swarm(shop(нить=[paint_of({'overriden_blend_mode': 'AlphaTest', 'lighting_disabled': True}, AlbedoColor=(0, 0, 0, 1), EmissiveColor=(1, 1, 1, 1))]), D.CARD, 'нить')
        fr = D.Frame(np.full((side * side, 3), 0.5), floor.copy(), cam, side, 1.0, None)
        fr.add([line], None, snap)
        got = fr.finish().max(1)
        self.assertAlmostEqual(float((got - 0.5).sum()) * 4, 0.5 * 300 * 0.7, delta=15)
        self.assertLess(float(got.max()), 0.98)
        self.assertEqual(float(got.min()), 0.5)

    def test_trail_is_twice_its_size(self):
        """Лента расходится на свой размер в обе стороны от пути и живёт segment_duration секунд."""
        flat = D.Camera([0.0, 0.0, 0.0], 200 / D.HALF, pitch=89.9, yaw=180.0)
        t = D.Trail(shop(лента=[paint_of(SHINE, EmissiveColor=(1, 1, 1, 1))]), {'material': 'лента', 'segment_duration': '0.5', 'scale': (np.array([0.0, 1.0]), np.array([20.0, 20.0]))}, 3)
        side, way = 200, lambda x: np.array([300.0 * x - 60, 0.0, -1.0])
        for now, long in ((0.4, 120.0), (1.0, 150.0)):          # след короче своей жизни и целиком
            f = t.shade(None, {'t': now, 't0': 0.0, 't1': 1.0, 'path': lambda x, now=now: way(x) - way(now) + [60, 0, 0]}, flat, side, flat.floor_depth(side).ravel() + 9, 1.0, None)
            y, x = f['pix'] // side, f['pix'] % side
            unit = side / 2 / 200.0                             # точек кадра в единице
            self.assertAlmostEqual((y.max() - y.min() + 1) / unit, 40.0, delta=2.5)
            self.assertAlmostEqual((x.max() - x.min() + 1) / unit, long, delta=3.0)
        self.assertIsNone(t.shade(None, {'t': 3.0, 't0': 0.0, 't1': 1.0, 'path': way}, flat, side, flat.floor_depth(side).ravel(), 1.0, None))

    def flat(self, side=200):
        """Камера прямо сверху: 1 точка кадра = 2 единицы; у неё ровный пол ниже всего, что рисуем."""
        cam = D.Camera([0.0, 0.0, 0.0], 200 / D.HALF, pitch=89.9, yaw=180.0)
        return cam, cam.floor_depth(side).ravel() + 9

    def test_ribbon_between_the_bones(self):
        """Лента следа лежит между костями группы, поперёк — от первой до последней, и живёт segment_duration секунд."""
        side, (cam, floor) = 200, self.flat()
        t = D.Ribbon(shop(лента=[paint_of(SHINE, EmissiveColor=(1, 1, 1, 1))]), {'material': 'лента', 'segment_duration': '0.5'}, 3)
        for now, long in ((0.4, 120.0), (1.0, 150.0)):
            bones = lambda x, now=now: np.array([[60 - 300 * (now - x), y, -1.0] for y in (-30.0, 10.0, 30.0)])
            f = t.shade(None, {'t': now, 't0': 0.0, 't1': 1.0, 'path': bones}, cam, side, floor, 1.0, None)
            y, x = np.divmod(f['pix'], side)
            self.assertAlmostEqual((np.ptp(y) + 1) * 2, 60.0, delta=5)
            self.assertAlmostEqual((np.ptp(x) + 1) * 2, long, delta=6)

    def test_edge_of_the_ribbon_is_smooth(self):
        """Лента считается чаще точек кадра: у косого края точки закрыты частью, а закрытая площадь — та же, что у самой ленты."""
        side, (cam, floor) = 200, self.flat()
        t = D.Ribbon(shop(лента=[paint_of(SHINE, EmissiveColor=(1, 1, 1, 1))]), {'material': 'лента', 'segment_duration': '1'}, 3)
        f = t.shade(None, {'t': 1.0, 't0': 0.0, 't1': 1.0, 'path': lambda x: np.array([[200 * x - 100, 60 * x + y, -1.0] for y in (-30.0, 30.0)])},
                    cam, side, floor, 1.0, None)
        self.assertEqual(len(np.unique(f['pix'])), len(f['pix']))
        self.assertTrue(((f['a'] > 0.2) & (f['a'] < 0.8)).any())
        self.assertAlmostEqual(f['a'].sum() * 4, 200 * 60, delta=200)

    def test_ribbon_turned_over(self):
        """reverse_bone_group: рисунок лежит от последней кости к первой — яркая кромка следа руки у пальцев, а не у локтя."""
        side, (cam, floor) = 200, self.flat()
        face, glow = ({'type': t, 'index': 0, 'stage': 'Texturing'} for t in ('InputTrailUVStandingNormalized', 'EmissiveColor'))
        edge = G.Graph('проба', {'nodes': [face, glow], 'links': [{'src': dict(face, variable='output', swizzle='y'), 'dst': dict(glow, variable='input', swizzle='x')}]})
        edge.meta.update(SHINE)
        bones = lambda x: np.array([[300 * x - 60, y, -1.0] for y in (-30.0, 30.0)])
        got = []
        for turned in ('0', '1'):
            t = D.Ribbon(shop(лента=[edge]), {'material': 'лента', 'segment_duration': '0.5', 'reverse_bone_group': turned}, 3)
            f = t.shade(None, {'t': 0.4, 't0': 0.0, 't1': 1.0, 'path': bones}, cam, side, floor, 1.0, None)
            y, red = f['pix'] // side, (f['rgb'] + f['glow'])[:, 0]
            got.append([red[y < np.median(y)].mean(), red[y > np.median(y)].mean()])
        np.testing.assert_allclose(got[0], got[1][::-1], atol=0.05)
        self.assertGreater(abs(got[0][0] - got[0][1]), 0.3)

    def test_row_of_bones_is_even(self):
        """Ряд костей делится поровну по длине, кривая проходит через каждую кость."""
        p, long = D.across([[0.0, 0, 0], [30.0, 0, 0]], 4)
        np.testing.assert_allclose(p[:, 0], [0, 10, 20, 30])
        self.assertEqual(long, 30.0)
        p, long = D.across([[0.0, 0, 0], [10.0, 10, 0], [20.0, 0, 0]], 5)
        np.testing.assert_allclose(p[[0, 2, 4]], [[0, 0, 0], [10, 10, 0], [20, 0, 0]], atol=1e-9)
        self.assertGreater(p[1, 1], 5.0)
        self.assertEqual(D.across([[1.0, 2, 3]] * 3, 4)[1], 0.0)

    def test_swarm_draws_every_particle(self):
        """Стая: у каждой частицы своё место, размер и поворот."""
        side, (cam, floor) = 200, self.flat()
        s = D.Swarm(shop(искра=[paint_of(SHINE, EmissiveColor=(1, 1, 1, 1))]), D.CARD, 'искра')
        snap = {'pos': np.array([[-80.0, 0, -5], [60.0, 40.0, -5], [60.0, -60.0, -5]]), 'size': np.array([[20.0, 20], [60.0, 10], [60.0, 10]]),
                'angle': np.array([0.0, 0.0, math.pi / 2]), 'chance': np.zeros(3), 'colour': np.ones((3, 4)), 't': 0.0, 'start': 0.0}
        got = []
        for k in range(3):
            one = {n: v[k:k + 1] if isinstance(v, np.ndarray) else v for n, v in snap.items()}
            y, x = np.divmod(s.shade(None, one, cam, side, floor, 1.0, None)['pix'], side)
            got.append(((np.ptp(x) + 1) * 2, (np.ptp(y) + 1) * 2))
        np.testing.assert_allclose(got, [[20, 20], [60, 10], [10, 60]], atol=3)
        self.assertAlmostEqual(len(np.unique(s.shade(None, snap, cam, side, floor, 1.0, None)['pix'])) * 4, 400 + 600 + 600, delta=80)

    def test_depth_written_closer(self):
        """Граф ZBias пишет глубину ближе к камере: пол режет частицу не по линии касания, а настолько же глубже. Другой граф со своей
        глубиной ничего не сдвигает, но назван в пропусках."""
        side, own = 240, lambda name: graph([('OutCustomDepth', 0, '', {}), ('ConstantPixel', 1, '', {'custom_parameter': name, 'parameters': [{'value': 0.15}]})])
        snap = {'pos': np.zeros((1, 3)), 'size': np.array([[400.0, 400.0]]), 'angle': np.zeros(1), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}
        low = []
        for recipe, more, shift in ((1, [], 0.0), (1, [own('DepthChange')], 15.0), (2, [own('- Z Bias')], 15.0), (1, [own('- Z Bias')], 0.0)):
            lib = shop(дым=[paint_of(SHINE, EmissiveColor=(1, 1, 1, 1)), *more])
            lib.skipped, lib.recipe = {}, recipe
            s = D.Swarm(lib, D.CARD, 'дым')
            f = s.shade(None, snap, self.cam, side, self.cam.floor_depth(side).ravel(), 1.0, None)
            np.testing.assert_allclose((f['z'] - f['front']) * self.cam.ray_length(f['pix'], side), shift / self.cam.lean, atol=0.01)
            low.append(self.cam.points(f['pix'], f['z'], side)[:, 2].max())
        self.assertEqual(sum(why == 'OutCustomDepth' for _path, why in lib.skipped), 1)
        np.testing.assert_allclose(low, [0.0] + [15 / self.cam.lean * math.sin(math.radians(40))] * 2 + [0.0], atol=3.0)
        snap['axes'] = np.stack([self.cam.right, -self.cam.up, self.cam.forward])[None]       # та же картинка, но держит её не взгляд, а своя плоскость
        f = D.Swarm(shop(дым=[paint_of(SHINE, EmissiveColor=(1, 1, 1, 1)), own('DepthChange')]), D.CARD, 'дым').shade(None, snap, self.cam, side, self.cam.floor_depth(side).ravel(), 1.0, None)
        np.testing.assert_allclose((f['z'] - f['front']) * self.cam.ray_length(f['pix'], side), 15.0, atol=0.01)

    def test_fade_of_the_game_camera(self):
        """Спрайт, повёрнутый к камере, тает у пола по мере камеры игры: она смотрит круче, и пол за той же точкой спрайта ближе. Сдвиг
        своей глубины идёт вдоль взгляда и от наклона не зависит. Лента и сетка меряются своим лучом."""
        side, run = 400, types.SimpleNamespace(dtype=np.float64)
        pix = np.array([side * (side // 2 - 7) + side // 2])                   # чуть выше середины кадра
        for pitch in (D.TILT, 40.0, 25.0):
            cam = D.Camera([0.0, 0.0, 0.0], 5000.0, pitch=pitch)
            top = cam.points(pix, np.array([5000.0]), side).astype(float)      # точка спрайта, чья середина стоит на полу
            up = float((top @ cam.up)[0])
            env = D.DrawEnv(None, cam)
            env.scene, env.pixel, env.rays = cam.floor_depth(side).ravel(), pix, cam.ray_length(pix, side)
            gap = lambda p: float(env.depth_gap(run, p)[0, 0])
            self.assertAlmostEqual(gap(top) / up, 1 / math.tan(math.radians(pitch)), delta=0.06)
            env.lean = cam.lean
            self.assertAlmostEqual(gap(top) / up, 1 / math.tan(math.radians(D.TILT)), delta=0.06)
            was, env.toward = gap(top), 15.0
            self.assertAlmostEqual(gap(top - cam.forward * 15.0), was + 15.0, delta=0.1)
        self.assertAlmostEqual(D.Camera([0.0, 0.0, 0.0], 500.0, pitch=D.TILT).lean, 1.0)
        lib = types.SimpleNamespace(recipe=1, engine=lambda *names: [], material=lambda path: [], gain={}, shade={}, bright={}, veil={}, away={}, over=None, above=0.0)
        for face, want in (('Camera', cam.lean), ('Velocity_Camera', cam.lean), (None, 1.0)):
            self.assertEqual(D.Pass(lib, {}, {'render_material': 'дым', 'face_lock': face}, None).slant(cam), want)

    def test_smoke_of_the_small_frame(self):
        """Способы DownScaled… игра рисует в уменьшенный кадр: рисунок такого дыма не подробнее точки того кадра, сколько бы точек ни было в нашем."""
        n, cam = 256, D.Camera([0.0, 0.0, 300.0], 100 / D.HALF)
        mips = [np.full((n >> k, n >> k, 4), k / 10, np.float32) for k in range(9)]                       # значение — номер уменьшенной копии
        uv, pic, glow = ({'type': t, 'index': 0, 'stage': g} for t, g in (('InputUV', 'Texturing'), ('SampleTexture', ''), ('EmissiveColor', 'Texturing')))
        snap = {'pos': np.array([[0.0, 0.0, -300.0]]), 'angle': np.zeros(1), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}
        for wide in (100.0, 150.0):
            got = {}
            for mode in ('AlphaBlend', 'DownScaledAlphaBlend'):
                look = G.Graph('дым', {'nodes': [uv, dict(pic, parameters=[{'path': 'дым.dds'}]), glow],
                                       'links': [{'src': dict(uv, variable='output'), 'dst': dict(pic, variable='uv')}, {'src': dict(pic, variable='rgba'), 'dst': dict(glow, variable='input')}]})
                look.meta.update({'overriden_blend_mode': mode, 'lighting_disabled': True})
                s = D.Swarm(shop(дым=[look]), D.CARD, 'дым')
                for side in (240, 480):
                    f = s.shade(None, dict(snap, size=np.array([[wide, wide]])), cam, side, np.full(side * side, 1e9), 1.0, types.SimpleNamespace(get=lambda path, srgb: mips))
                    got[mode, side] = float(f['glow'].mean()) * 10
            for side in (240, 480):
                self.assertAlmostEqual(got['DownScaledAlphaBlend', side], math.log2(D.SMALL * n / wide), delta=0.05)
                self.assertLess(got['AlphaBlend', side], got['DownScaledAlphaBlend', side] - 0.7)

    def test_order_is_of_the_points_themselves(self):
        """Записанная глубина решает, что частицу заслоняет; какой слой сверху — сама точка."""
        one = lambda z, front, *rgb: {'pix': np.array([0]), 'z': np.array([z]), 'front': np.array([front]), 'rgb': np.array([rgb]), 'a': np.ones(1), 'order': 5}
        for wall, want in ((9.0, [1.0, 0.0, 0.0]), (6.0, [0.0, 1.0, 0.0]), (4.0, [0.0, 0.0, 0.0])):
            fr = D.Frame(np.zeros((4, 3)), np.full(4, wall), None, 2, 1.0, None)
            fr.soft = [one(8.0, 8.0, 1.0, 0.0, 0.0), one(10.0, 5.0, 0.0, 1.0, 0.0)]
            np.testing.assert_allclose(fr.finish()[0], want)

    def test_layer_that_darkens(self):
        """Способ Multiplicitive умножает кадр на свой цвет: белое не видно, чёрное гасит."""
        for colour, want in ((1.0, 0.04), (0.5, 0.02), (0.0, 0.0)):
            got = self.on_the_floor(0.04, D.LOW * 2, mode='Multiplicitive', plain=(colour, colour, colour, 1.0))
            np.testing.assert_allclose(got, [want] * 3, atol=1e-4)

    def test_hidden_part_of_a_layer_does_not_shine(self):
        """Где цвет уже умножен, непрозрачность ниже нуля значит «этого куска нет»: так молния гаснет отрезками. Ровно ноль у прибавления света
        светится, а у PremultipliedAlphaBlend — нет: иначе лучи Зикоатля были бы досками, а на записи боя это молнии."""
        for mode in D.OWN:
            for alpha, want in ((0.0, 0.3), (-0.0005, 0.3), (-0.2, 0.2)) if mode not in D.LEAST else ((0.0, 0.2), (0.002, 0.2), (-0.2, 0.2), (0.01, 0.298)):
                got = self.on_the_floor(0.2, D.LOW * 2, mode=mode, plain=(0.1, 0.1, 0.1, alpha))
                np.testing.assert_allclose(got, [want] * 3, atol=1e-4, err_msg='%s %s' % (mode, alpha))

    def test_veil_lightens_the_black(self):
        """effects.veil: на чёрный слой ложится дымка — столько же и на светлый; у материала без записи — ничего."""
        haze, high = (0.008, 0.018, 0.016), D.LOW * 2
        for look in ({'plain': (0.0, 0.0, 0.0, 1.0)}, {'plain': (0.3, 0.3, 0.3, 1.0)}, {'AlbedoColor': (0.0, 0.0, 0.0, 1.0)}):
            bare, hazy, other = (self.on_the_floor(0.2, high, veil=v, **look) for v in (None, {'лужа': haze}, {'другой': haze}))
            np.testing.assert_allclose(hazy - bare, haze, atol=1e-5, err_msg=str(look))
            np.testing.assert_array_equal(other, bare)

    def test_furrow_is_the_floor_itself(self):
        """Борозда идёт по земле и красится под неё: ровное место — цвета самого пола, склон — светлее или темнее; выше земли это уже не пол."""
        side, (cam, floor) = 200, self.flat()
        cam.picture = np.tile(np.array([[0.03, 0.04, 0.05]]), (side * side, 1))
        g = paint_of({}, AlbedoColor=(0.5, 0.3, 0.1, 1.0))
        g.nodes['SampleTileGroundTexture', 0] = dict(next(iter(g.nodes.values())), type='SampleTileGroundTexture')
        t = D.Ribbon(shop(земля=[g]), {'material': 'земля', 'segment_duration': '5'}, 3)
        strip = lambda tilt=0.0, up=0.0: t.shade(None, {'t': 0.5, 't0': 0.0, 't1': 1.0, 'path': lambda x: np.array(
            [[100 * x, -30.0, -1.0 - up], [100 * x, 30.0, -1.0 - up - tilt]])}, cam, side, floor, 1.0, None)['rgb']
        np.testing.assert_allclose(strip().mean(0), [0.03, 0.04, 0.05], rtol=0.02)
        self.assertGreater(abs(strip(tilt=12.0).mean() / 0.04 - 1), 0.05)
        high = strip(up=60.0).mean(0)
        self.assertGreater(high[0], high[2])

    def skin(self, packs=(), gain=None, **materials):
        """Квадрат перед камерой с этими материалами — часть тела босса."""
        half = 100.0
        pos = np.array([[-half, half, -50], [half, half, -50], [half, -half, -50], [-half, -half, -50]])
        mesh = {'pos': None, 'raw': pos, 'uv': np.array([[0.0, 0], [1, 0], [1, 1], [0, 1]]), 'tri': np.array([[0, 1, 2], [0, 2, 3]]), 'cuts': None}
        lib = shop(**materials)
        lib.gain = gain or {}
        return D.Glow(lib, mesh, 'тело', packs), {'local': pos, 'origin': [0.0, 0, 0], 't': 0.0, 'start': 0.0, 'lines': {}}

    def body_frame(self, side, skin, snap, colour=0.2):
        cam = D.Camera([0.0, 0.0, -50.0], 200 / D.HALF)
        pos, tri = snap['local'], skin.mesh['tri']
        depth = np.minimum(cam.floor_depth(side).ravel(), D.depth_map(cam.screen(pos, side), tri, side))
        return D.Frame(np.full((side * side, 3), colour), depth, cam, side, 1.0, None, (pos, tri))

    def test_body_shines_by_itself(self):
        """Свечение тела — сверх кадра, свет ярче белого — отдельно; за непрозрачным эффектом его нет."""
        skin, snap = self.skin(тело=[paint_of({}, EmissiveColor=(3.0, 0.5, 0.0, 0.0))])
        self.assertTrue(skin.ever())
        side = 64
        fr = self.body_frame(side, skin, snap)
        fr.hidden[side * (side // 2):] = True                   # нижнюю половину заслонил камень
        fr.glow([(skin, snap)])
        mid = side * (side // 2 - 4) + side // 2
        np.testing.assert_allclose(fr.colour[mid], [1.2, 0.7, 0.2], atol=1e-5)
        np.testing.assert_allclose(fr.extra[mid], [2.0, 0.0, 0.0], atol=1e-5)
        np.testing.assert_allclose(fr.colour[mid + side * 8], 0.2)
        np.testing.assert_allclose(fr.colour[0], 0.2)
        part = fr.colour[:, 0]                                  # край считается мельче точки: есть и половинные
        self.assertTrue(((part > 0.25) & (part < 1.15)).any())

    def test_smoke_covers_the_bright_body(self):
        skin, snap = self.skin(тело=[paint_of({}, EmissiveColor=(3.0, 0.0, 0.0, 0.0))])
        fr = self.body_frame(64, skin, snap)
        fr.glow([(skin, snap)])
        mid = 64 * 28 + 32
        fr.soft.append({'pix': np.array([mid]), 'z': np.array([1.0]), 'front': np.array([1.0]), 'rgb': np.zeros((1, 3)), 'a': np.array([0.75]), 'order': 5})
        fr.finish()
        self.assertAlmostEqual(float(fr.extra[mid, 0]), 0.5, places=5)
        self.assertAlmostEqual(float(fr.colour[mid, 0]), 0.3, places=5)

    def test_glow_added_for_a_while(self):
        """Добавка к материалу тела светит только между своими событиями, со своей долей у каждого графа; без свечения части нет."""
        eyes, neck = paint_of({}, EmissiveColor=(0.0, 0.4, 0.0, 0.0)), paint_of({}, EmissiveColor=(0.0, 1.4, 0.0, 0.0))
        eyes.path, neck.path = 'графы/глаза.fxgraph', 'графы/шея.fxgraph'
        skin, snap = self.skin([(1.0, 2.0, 'яд')], {('яд', 'шея.fxgraph'): 0.25}, тело=[paint_of({}, AlbedoColor=(1, 1, 1, 1))], яд=[eyes, neck])
        seen = []
        for t in (0.5, 1.0, 1.9, 2.0):
            fr = self.body_frame(64, skin, dict(snap, t=t))
            fr.glow([(skin, dict(snap, t=t))])
            seen.append(round(float(fr.colour[64 * 28 + 32, 1]) - 0.2, 3))
        self.assertEqual(seen, [0.0, 0.65, 0.65, 0.0])          # 0,4 + (1,4 − 0,4) · 0,25
        self.assertFalse(self.skin(тело=[paint_of({}, AlbedoColor=(1, 1, 1, 1))])[0].ever())

    def test_glow_of_a_pass_over_the_body(self):
        """Отдельный проход рисует тело поверх себя: его свет — в меру непрозрачности, свет под ним — в остальную; у складываемого оба целы;
        без своего способа он закрывает прежнее целиком. Незнакомый способ — пропуск с причиной."""
        def seen(way, share, over=True):
            own = paint_of({}, EmissiveColor=(0.0, 0.2, 0.0, 0.0))
            wave = paint_of({'overriden_blend_mode': way} if way else {}, AlbedoColor=(1, 1, 1, share), EmissiveColor=(0.0, 0.6, 0.0, 0.0))
            skin, snap = self.skin([(0.0, 1.0, 'волна', over)], тело=[own], волна=[wave])
            fr = self.body_frame(64, skin, snap)
            fr.glow([(skin, snap)])
            return round(float(fr.colour[64 * 28 + 32, 1]) - 0.2, 4), dict(skin.lib.skipped)
        self.assertEqual(seen('AlphaBlend', 0.25)[0], 0.3)      # 0,2 · 0,75 + 0,6 · 0,25
        self.assertEqual(seen('AlphaBlend', 0.0)[0], 0.2)
        self.assertEqual(seen('Additive', 0.25)[0], 0.35)
        self.assertEqual(seen('PremultipliedAlphaBlend', 0.25)[0], 0.75)
        self.assertEqual(seen(None, 0.25)[0], 0.6)
        self.assertEqual(seen('AlphaBlend', 0.25, False)[0], 0.6)               # дописано к материалу тела
        light, why = seen('Multiplicitive', 0.25)
        self.assertEqual((light, list(why)), (0.2, [('тело', 'проход поверх тела: способ Multiplicitive')]))

    def dimmed(self, part=0.25, by='pack', share=1.0, value=1.0, lamp=None, light=0.0):
        """Цвет кадра там, где часть тела светит и свет съёмки на ней убавлен: (зелёный, красный)."""
        own = paint_of({}, EmissiveColor=(0.0, light, 0.0, 0.0))
        wave = paint_of({'overriden_blend_mode': 'AlphaBlend'}, AlbedoColor=(1, 1, 1, share), EmissiveColor=(0.0, 0.0, 0.0, 0.0))
        skin, snap = self.skin([(0.0, 1.0, 'волна', True)] if by == 'pack' else (), тело=[own], волна=[wave])
        skin.lib.dim = {'тело': (part, by)}
        fr = self.body_frame(64, skin, snap)
        if lamp is not None:
            fr.colour = fr.colour + lamp
            fr.lamp = np.full_like(fr.colour, lamp)
        fr.glow([(skin, dict(snap, lines={'glow': value}))])
        return [round(float(v), 4) for v in fr.colour[64 * 28 + 32, [1, 0]]]

    def test_studio_light_gives_way_to_the_glow(self):
        """effects.dim: проход поверх тела убавляет свет съёмки, пока он плотнее половины — целиком; величина анимации — в меру себя.
        Своего света тела и света ламп это не трогает."""
        self.assertEqual(self.dimmed(), [0.05, 0.05])           # 0,2 · 0,25
        self.assertEqual(self.dimmed(share=0.5), [0.05, 0.05])
        self.assertEqual(self.dimmed(share=0.25), [0.125, 0.125])
        self.assertEqual(self.dimmed(by='glow'), [0.05, 0.05])
        self.assertEqual(self.dimmed(by='glow', value=0.5), [0.125, 0.125])
        self.assertEqual(self.dimmed(by='glow', value=0.0), [0.2, 0.2])
        self.assertEqual(self.dimmed(by='glow', light=0.3), [0.35, 0.05])
        self.assertEqual(self.dimmed(by='glow', lamp=0.1), [0.15, 0.15])

    def test_hollow_body_shines_once(self):
        """Полая сетка хранит обе стороны: с front светит только повёрнутая к камере, без него — обе, как было. bright — во сколько раз."""
        def seen(front, turned=False, bright=None):
            skin, snap = self.skin(тело=[paint_of({}, EmissiveColor=(0.0, 0.1, 0.0, 0.0))])
            tri = skin.mesh['tri'][:, ::-1] if turned else skin.mesh['tri']
            mesh = dict(skin.mesh, tri=tri if turned else np.concatenate([tri, tri[:, ::-1]]))
            skin.lib.bright = bright or {}
            both = D.Glow(skin.lib, mesh, 'тело', (), 0, front)
            fr = self.body_frame(64, both, snap)
            fr.glow([(both, snap)])
            return round(float(fr.colour[64 * 28 + 32, 1]) - 0.2, 4)
        self.assertEqual((seen(False), seen(True)), (0.2, 0.1))
        self.assertEqual(seen(True, bright={'тело': 3.0}), 0.3)
        self.assertEqual({seen(True, True), round(seen(True) - seen(True, True), 4)}, {0.0, 0.1})

    def test_material_that_takes_its_colour_away(self):
        """Где материал гасит свой цвет, темнеет и готовый кадр; сквозь дыру (AlphaTest) не светится ничего."""
        plain = paint_of({}, 'Texturing_Init', AlbedoColor=(0.5, 0.5, 0.5, 1.0))
        dark = paint_of({}, AlbedoColor=(0.125, 0.125, 0.125, 1.0), EmissiveColor=(0.1, 0, 0, 0))
        skin, snap = self.skin(тело=[plain, dark])
        fr = self.body_frame(64, skin, snap)
        fr.glow([(skin, snap)])
        np.testing.assert_allclose(fr.colour[64 * 28 + 32], [0.15, 0.05, 0.05], atol=1e-5)
        hole = paint_of({'overriden_blend_mode': 'AlphaTest'}, AlbedoColor=(0.0, 0.0, 0.0, 0.2), EmissiveColor=(0.1, 0, 0, 0))
        skin, snap = self.skin(тело=[plain, hole])
        fr = self.body_frame(64, skin, snap)
        fr.glow([(skin, snap)])
        np.testing.assert_allclose(fr.colour[64 * 28 + 32], 0.2, atol=1e-5)

    def test_colour_under_the_surface(self):
        """Материал перенёс цвет тела в подповерхностный слой: это всё ещё цвет тела, кадр не темнеет — у recipe 3; прежним рисунок повторяется."""
        plain = paint_of({}, 'Texturing_Init', AlbedoColor=(0.5, 0.5, 0.5, 1.0))
        soft = lambda k: paint_of({}, AlbedoColor=(0.0, 0.0, 0.0, 1.0), SubsurfaceColor=(k, k, k), EmissiveColor=(0.1, 0, 0, 0))
        for recipe, k, want in ((3, 0.5, 0.2), (3, 0.125, 0.05), (2, 0.5, 0.0), (1, 0.5, 0.0)):
            skin, snap = self.skin(тело=[plain, soft(k)])
            skin.lib.recipe = recipe
            fr = self.body_frame(64, skin, snap)
            fr.glow([(skin, snap)])
            np.testing.assert_allclose(fr.colour[64 * 28 + 32], [want + 0.1, want, want], atol=1e-5, err_msg='recipe %d' % recipe)

    def test_material_sees_the_body_before_its_bones(self):
        """На этапе до костей место точки тела — из файла сетки, в её размере: маска добавки к телу не сползает у босса, который крупнее своей модели.
        Прежним приёмам рисунок повторяется: там это место в мире."""
        plain = paint_of({}, 'Texturing_Init', AlbedoColor=(0.5, 0.5, 0.5, 1.0))
        k = ('MultiplyConst3', 0, '', {'parameters': [{'value': -0.01}]})
        where = graph([('InputVertexPosition', 0, 'VertexInit', {}), k, ('EmissiveColor', 0, 'Texturing', {})],
                      [(('InputVertexPosition', 0, 'output.xyz', 'VertexInit'), ('MultiplyConst3', 0, 'a', '')), (('MultiplyConst3', 0, 'output'), ('EmissiveColor', 0, 'input', 'Texturing'))])
        lift = graph([('InputVertexPosition', 0, 'VertexInit', {}), ('AddConst4', 0, '', {'parameters': [{'value': [0.0, 0.0, -4.0, 0.0]}]}), ('VertexPosition', 0, 'VertexInit', {})],
                     [(('InputVertexPosition', 0, 'output', 'VertexInit'), ('AddConst4', 0, 'a', '')), (('AddConst4', 0, 'output'), ('VertexPosition', 0, 'input', 'VertexInit'))])
        for recipe, want in ((3, 0.25), (2, 0.5), (1, 0.5)):       # квадрат стоит в -50, а в файле сетки он вдвое меньше: -25
            skin, snap = self.skin(тело=[plain, where])
            skin.mesh['raw'], skin.mesh['size'], skin.lib.recipe = snap['local'] / 2, 2.0, recipe
            fr = self.body_frame(64, skin, snap)
            got = skin.shade(None, dict(snap), fr.camera, 64, fr.depth, 1.0, None)
            self.assertAlmostEqual(float(got['glow'][:, 2].mean()), want, places=5, msg='recipe %d' % recipe)
        depth = {}
        for name, mats, up in (('ровно', [plain, where], 0.0), ('поднято', [plain, where, lift], 0.0), ('выше само', [plain, where], 8.0)):
            skin, snap = self.skin(тело=mats)
            skin.mesh['raw'], skin.mesh['size'], skin.lib.recipe = snap['local'] / 2, 2.0, 3
            snap['local'] = snap['local'] - [0.0, 0.0, up]
            fr = self.body_frame(64, skin, snap)
            depth[name] = float(skin.shade(None, dict(snap), fr.camera, 64, fr.depth, 1.0, None)['z'].mean())
        self.assertAlmostEqual(depth['поднято'], depth['выше само'], places=3)      # сдвиг на 4 в файле — 8 у босса, который вдвое крупнее
        self.assertGreater(depth['ровно'] - depth['поднято'], 4.0)

    def test_light_of_what_flies(self):
        """Сеткам — весь свет съёмки; спрайтам любого способа рисования и хвостам снарядов — столько же, сколько пыли."""
        def air(mode, mesh, kind=D.Pass):
            p = object.__new__(kind)
            p.mode, p.mesh, p.path, p.lib = mode, mesh, 'камень.mat', types.SimpleNamespace(shade=shade, bright={}, veil={}, away={}, over=None, above=0.0)
            return p.air()
        shade = {}
        stone = dict(D.CARD)
        self.assertEqual([air(m, stone) for m in ('Opaque', 'AlphaTestWithShadow')], [1.0, 1.0])
        self.assertEqual({air(m, s) for m in ('AlphaBlend', 'AlphaTest', 'AlphaTestNoGI') for s in (D.QUAD, D.CARD)}, {D.HAZE})
        self.assertEqual(air('Additive', D.QUAD), D.HAZE * D.ADDED)
        tail = D.Trail(shop(хвост=[paint_of({'overriden_blend_mode': 'AlphaTest'})]), {'material': 'хвост', 'segment_duration': '0.5', 'scale': (np.array([0.0, 1.0]), np.array([20.0, 20.0]))}, 7)
        self.assertEqual((tail.mode, tail.air()), ('AlphaTest', D.HAZE))
        shade = {'камень.mat': 0.3}                                       # правило связки названо для материала — оно и главное
        self.assertEqual([air(m, stone) for m in ('Opaque', 'AlphaTestWithShadow')], [0.3, 0.3])

    def test_fade_comes_from_the_vertices(self):
        """Свет, который граф считает в вершинах, доходит до точек кадра; нет его — ноль."""
        def seen(link):
            g = graph([('ConstantFloat', 0, '', {'parameters': [{'value': 0.25}]}), ('OutputVertexFade', 0, '', {}), ('FromVertexFade', 0, '', {}), ('EmissiveColor', 0, 'Texturing', {})],
                      link + [(('FromVertexFade', 0, 'out_fade'), ('EmissiveColor', 0, 'input', 'Texturing'))])
            g.meta.update(SHINE)
            p = D.Skin(shop(м=[g]), D.QUAD, 'м')
            c = D.Camera(LOOK, 400.0)
            f = p.shade(None, {'local': D.QUAD['pos'], 'origin': c.look, 'scale': 20.0, 't': 0.0, 'start': 0.0, 'nrm': D.QUAD['nrm'], 'tan': D.QUAD['tan']}, c, 32,
                        np.full(32 * 32, 1e9, np.float32), 1.0, D.Textures(lambda p: b''))
            return float(f['glow'].max())
        self.assertAlmostEqual(seen([(('ConstantFloat', 0, 'output'), ('OutputVertexFade', 0, 'in_fade', ''))]), 0.25, places=5)
        self.assertEqual(seen([]), 0.0)

    def test_arena_far_from_the_start_of_the_map(self):
        """effects.away: графы видят место точки от начала карты — арена от него далеко, вверх по экрану; на экране всё там же, взгляд тот же."""
        def seen(away, *nodes, links):
            g = graph([('InputWorldPos', 0, 'Texturing', {}), ('EmissiveColor', 0, 'Texturing', {}), *nodes], links)
            g.meta.update(SHINE)
            lib = shop(м=[g])
            lib.away = away
            c = D.Camera(LOOK, 400.0)
            return D.Skin(lib, D.QUAD, 'м').shade(None, {'local': D.QUAD['pos'], 'origin': c.look * [1, 1, 0] + [80.0, 80.0, 0.0], 'scale': 10.0, 't': 0.0, 'start': 0.0, 'nrm': D.QUAD['nrm'],
                                                         'tan': D.QUAD['tan']}, c, 32, np.full(32 * 32, 1e9, np.float32), 1.0, D.Textures(lambda p: b''))
        place = [(('InputWorldPos', 0, 'output', 'Texturing'), ('EmissiveColor', 0, 'input', 'Texturing'))]
        near, far, other = (seen(a, links=place) for a in ({}, {'м': 1000.0}, {'т': 1000.0}))
        self.assertEqual(near['pix'].tolist(), far['pix'].tolist())
        np.testing.assert_allclose((far['glow'] - near['glow'])[:, :2], np.tile([342.02, 939.69], (len(near['pix']), 1)), atol=0.01)
        np.testing.assert_array_equal(near['glow'], other['glow'])
        self.assertGreater(near['glow'][:, :2].min(), 0.0)
        edge = [('FresnelFactor', 0, '', {'parameters': [{'value': 0.1}]}), ('ConstantFloat3', 0, '', {'parameters': [{'value': [0.0, 0.0, -1.0]}]})]
        look = [(('InputWorldPos', 0, 'output', 'Texturing'), ('FresnelFactor', 0, 'world_pos', '')), (('ConstantFloat3', 0, 'output'), ('FresnelFactor', 0, 'world_normal', '')),
                (('FresnelFactor', 0, 'fresnel_factor'), ('EmissiveColor', 0, 'input', 'Texturing'))]
        a, b = (seen(away, *edge, links=look)['glow'] for away in ({}, {'м': 1000.0}))
        self.assertGreater(a.max(), 0.1)
        np.testing.assert_allclose(a, b, atol=1e-3)

    def test_picture_with_depth(self):
        """Рисунок с глубиной: сдвигается вдоль взгляда на глубину рельефа, а глядя прямо сверху — никуда."""
        g = graph([('InputTexture', 0, '', {'parameters': [{'path': 'рельеф'}]}), ('ConstantFloat', 0, '', {'parameters': [{'value': 8.0}]}),
                   ('ConstantInt', 0, '', {'parameters': [{'value': 9}]}), ('ParallaxDecal', 0, '', {}), ('WorldPos', 0, 'UVSetup', {}), ('UV', 0, 'UVSetup', {}),
                   ('InputWorldPos', 0, 'UVSetup', {}), ('InputUV', 0, 'UVSetup', {})],
                  [(('InputTexture', 0, 'out_texture'), ('ParallaxDecal', 0, 'heightmap', '')), (('ConstantFloat', 0, 'output'), ('ParallaxDecal', 0, 'height_offset', '')),
                   (('ConstantInt', 0, 'output'), ('ParallaxDecal', 0, 'steps_count', ''))])
        run = types.SimpleNamespace
        env = X.Env()
        env.camera = run(pos=np.array([0.0, -300.0, -300.0]))
        env.axes = lambda: (np.array([[100.0, 0.0, 0.0]] * 2), np.array([[0.0, 100.0, 0.0]] * 2))
        env.texture = lambda path, srgb: [np.zeros((4, 4, 4), np.float32)]
        env.sample = lambda run, tex, uv, d, lod: np.zeros((len(uv), 4))
        inst = G.Inst(g, None, 1)
        r = G.Run(run(recipe=1, skip=lambda *a: None), [inst], {}, env)
        r.phase = G.PIX
        links = inst.graph.links[('ParallaxDecal', 0, '')]
        links['in_world_pos'] = [('', ('Точка', 0, ''), 'x', '')]
        r.memo[(1, ('Точка', 0, ''))] = {'x': G.V(G.PIX, np.array([[0.0, 0.0, 0.0], [0.0, -300.0, 0.0]])), 'y': G.V(G.PIX, np.zeros((2, 2)))}
        links['in_uv'] = [('', ('Точка', 0, ''), 'y', '')]
        links['height_mask'] = [('x', ('ConstantInt', 0, ''), 'output', '')]
        got = r.node(inst, ('ParallaxDecal', 0, ''))
        np.testing.assert_allclose(got['out_uv'].a[0], [0.0, 0.08], atol=2e-3)                    # под 45° — на саму глубину
        np.testing.assert_allclose(got['out_uv'].a[1], [0.0, 0.0], atol=1e-6)
        np.testing.assert_allclose(got['out_world_pos'].a[0], [0.0, 8.0, 8.0], atol=0.2)

    def test_axes_of_a_posed_mesh(self):
        """Нормаль и касательные — по треугольникам позы; на шве развёртки точек две, а нормаль одна."""
        pos = np.array([[0.0, 0, 0], [2, 0, 0], [2, 0, 1], [0, 0, 1], [2, 0, 0], [2, 2, 0], [2, 2, 1], [2, 0, 1]])
        uv = np.array([[0.0, 0], [1, 0], [1, 1], [0, 1], [0, 0], [1, 0], [1, 1], [0, 1]])
        tri = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]])
        place = np.unique(pos, axis=0, return_inverse=True)[1].reshape(-1)
        nrm, tan = D.axes_of(pos, uv, tri, place)
        np.testing.assert_allclose(nrm[0], [0, -1, 0], atol=1e-6)
        np.testing.assert_allclose(tan[0, :3], [1, 0, 0], atol=1e-6)
        np.testing.assert_allclose(nrm[1], nrm[4])              # общий угол двух стен
        self.assertGreater(min(abs(nrm[1, 0]), abs(nrm[1, 1])), 0.4)
        np.testing.assert_allclose(np.cross(nrm[0], tan[0, :3]) * tan[0, 3], [0, 0, -1], atol=1e-6)      # вторая — против v

    def test_light_from_inside(self):
        """Свечение толщи: прозрачная показывает светящийся слой целиком, мутная — ничего; наискось слой виден сдвинутым."""
        env, asked = D.DrawEnv(None, types.SimpleNamespace(pos=[0.0, 0.0, -100.0])), []
        env.texture = lambda path, srgb: [np.ones((4, 4, 4), np.float32)]
        env.sample = lambda run, tex, uv, d, lod=None: asked.append(np.asarray(uv)[0].copy()) or np.tile([[0.5, 0.25, 0.0, 1.0]], (len(uv), 1))
        up, basis = [0.0, 0.0, -1.0], [10.0, 0, 0, 0, 10.0, 0, 0, 0, -1.0]

        def look(absorb, normal=up, own=(0.0, 0.0, 0.0), index=1.0):
            numbers = {'world_pos': (3, [0.0, 0, 0]), 'uv': (2, [0.5, 0.5]), 'outer_world_normal': (3, normal), 'inner_world_normal': (3, up), 'diffuse_color': (3, own), 'absorb': (1, absorb),
                       'refraction_index': (1, index), 'glow_color': (3, [1.0, 1, 1]), 'glow_depth': (1, 2.0)}
            nodes = [('SubsurfaceGlow', 0, '', {'parameters': [{'path': 'слой.dds'}]})]
            links = []
            for i, (name, (k, v)) in enumerate(numbers.items()):
                kind = 'ConstantFloat' + ('' if k == 1 else str(k))
                nodes.append((kind, i, '', {'parameters': [{'value': v if k == 1 else list(v)}]}))
                links.append(((kind, i, 'output'), ('SubsurfaceGlow', 0, name, '')))
            inst = G.Inst(graph(nodes, links), None, 1)
            run = G.Run(shop(), [inst], {}, env)
            arg = run.arg
            run.arg = lambda i, k, name, size: run.uniform(basis) if name == 'tbn_basis' else arg(i, k, name, size)
            return run.node(inst, ('SubsurfaceGlow', 0, ''))['emission'].a[0]
        np.testing.assert_allclose(look(0.0), [0.5, 0.25, 0.0], atol=1e-4)
        np.testing.assert_allclose(asked[-1], [0.5, 0.5], atol=1e-4)
        self.assertLess(look(50.0).max(), 1e-3)
        np.testing.assert_allclose(look(0.7), np.array([0.5, 0.25, 0.0]) * math.exp(-1.4), atol=1e-3)
        self.assertGreater(look(0.7, own=(1.0, 1.0, 1.0))[0], look(0.7)[0])
        look(0.0, normal=[0.6, 0.0, -0.8], index=1.5)
        self.assertGreater(abs(asked[-1][0] - 0.5), 0.02)

    def test_cloud_scatters_the_lamp(self):
        """Клуб рассеивает свет источника во все стороны: та его сторона, что отвёрнута от вспышки, вдвое темнее, а не чёрная. У камня
        она остаётся тёмной; связкам с recipe 1 рисунок повторяется прежним."""
        side, (cam, floor) = 200, self.flat()
        snap = {'pos': np.array([[1.0, 1.0, -5.0]]), 'size': np.array([[60.0, 60.0]]), 'angle': np.array([0.3]), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}

        def light(recipe, mode, lamps):
            lib = shop(клуб=[paint_of({'overriden_blend_mode': mode}, AlbedoColor=(0.5, 0.5, 0.5, 1))])
            lib.recipe, cam.lamps = recipe, lamps
            return float(D.Swarm(lib, D.CARD, 'клуб').shade(None, snap, cam, side, floor, 1.0, None)['rgb'][:, 0].max())
        at = lambda z: [(np.array([1.0, 1.0, z]), np.array([1.0, 0.0, 0.0]), 300.0)]
        got = {k: [light(*k, at(z)) - light(*k, []) for z in (-45.0, 35.0)] for k in ((1, 'AlphaBlend'), (2, 'AlphaBlend'), (2, 'AlphaTest'))}      # вспышка со стороны камеры и за клубом
        cam.lamps = ()
        front, behind = got[2, 'AlphaBlend']
        self.assertAlmostEqual(behind / front, (D.CLOUD - 1.0) / (D.CLOUD + 1.0), places=2)
        self.assertAlmostEqual(front, got[1, 'AlphaBlend'][0], places=3)
        for k in ((1, 'AlphaBlend'), (2, 'AlphaTest')):
            self.assertGreater(got[k][0], 0.1)
            self.assertAlmostEqual(got[k][1], 0.0, places=4)

    def test_ground_under_the_lamp(self):
        """Огонь босса освещает землю её цветом, и только в пятне света; тело — его собственным."""
        side = 32
        scene = F.Scene.__new__(F.Scene)
        scene.big, scene.light = side, 1.0
        cam = D.Camera([0.0, 0.0, 0.0], 200 / D.HALF)
        cam.lamps = [(np.array([0.0, 0.0, -30.0]), np.array([0.5, 0.0, 0.0]), 300.0)]
        floor, none = cam.floor_depth(side).ravel(), np.full(side * side, np.inf)
        dark = np.zeros((side * side, 3))
        one, two = (scene.lit(dark, floor, none, dark, cam, soil)[:, 0] for soil in ((0.1, 0.1, 0.1), (0.2, 0.1, 0.1)))
        self.assertGreater(one.max(), 0.0)
        np.testing.assert_allclose(two, one * 2, rtol=1e-5)
        self.assertGreater(one.argmax() // side, side // 2 - 4)

    def placed(self, skin, snap):
        """Где вершины оказались в мире после всех этапов материала."""
        got = {}

        def cover(own, run, env, full, tri, *_rest, **_more):
            got.update(pos=full('VertexPosition', 3).astype(float), nrm=full('VertexNormal', 3).astype(float))
        with mock.patch.object(type(skin), '_cover', cover):
            skin.shade(None, dict({'t': 0.0, 'start': 0.0}, **snap), self.cam, 64, None, 1.0, None)
        return got

    def moved_to(self, stage):
        """Материал, который на этапе stage ставит каждую вершину в точку 1, 2, 3."""
        g = graph([('ConstantFloat4', 0, '', {'parameters': [{'value': [1.0, 2.0, 3.0, 1.0]}]}), ('VertexPosition', 0, stage, {})],
                  [(('ConstantFloat4', 0, 'output'), ('VertexPosition', 0, 'input', stage))])
        g.meta.update(SHINE)
        return shop(м=[g])

    def test_material_sees_the_mesh_in_its_own_axes(self):
        """До места в мире (Animation) графы двигают вершины в осях самой сетки, после (WorldTransform) — в мире. Спрайт
        прежнего формата осей не имеет: у него всё в мире."""
        rows = np.array([[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])      # четверть оборота
        at, own = np.array([100.0, 0.0, 0.0]), np.array([1.0, 2.0, 3.0])
        one = {'pos': at[None], 'size': np.full((1, 3), 2.0), 'angle': np.zeros(1), 'axes': rows[None], 'chance': np.zeros(1), 'colour': np.ones((1, 4))}
        put = lambda stage, **more: self.placed(D.Swarm(self.moved_to(stage), D.CARD, 'м'), dict(one, **more))['pos']
        np.testing.assert_allclose(put('Animation'), np.tile(own, (4, 1)), atol=1e-6)
        local = D.CARD['pos'] @ rows                            # объект на часах игры: поза уже повёрнута
        thing = {'local': local, 'rows': rows, 'origin': at, 'scale': 2.0, 'nrm': D.CARD['nrm'] @ rows, 'tan': D.CARD['tan']}
        got = lambda lib, **more: self.placed(D.Skin(lib, D.CARD, 'м'), dict(thing, **more))
        np.testing.assert_allclose(got(self.moved_to('Animation'))['pos'], np.tile(own * 2 @ rows + at, (4, 1)), atol=1e-6)
        long = np.array([1.0, 0.25, 1.0])                       # луч растянут: вместе с сеткой растянут и сдвиг, что дал граф
        np.testing.assert_allclose(got(self.moved_to('Animation'), local=(D.CARD['pos'] * long) @ rows, grow=tuple(long))['pos'], np.tile((own * long) * 2 @ rows + at, (4, 1)), atol=1e-6)
        np.testing.assert_allclose(got(self.moved_to('Animation'), rows=None)['pos'], np.tile(own, (4, 1)), atol=1e-6)
        np.testing.assert_allclose(got(shop(м=[paint_of(SHINE)]))['pos'], local * 2 + at, atol=1e-6)      # ничего не двигает — стоит как стоял

    def test_points_of_a_mesh_have_their_own_colour(self):
        """colour снимка — один на всю сетку или свой у каждой точки (его дают кости: Thing.tint); без него сетка белая и видна вся."""
        got, own = [], np.array([[1.0, 1.0, 1.0, a] for a in (0.0, 0.25, 0.5, 1.0)])
        snap = {'local': D.CARD['pos'], 'origin': np.zeros(3), 'scale': 1.0, 't': 0.0, 'start': 0.0}
        with mock.patch.object(D.Skin, '_cover', lambda skin, run, env, full, *_rest, **_more: got.append(full('VertexColor', 4).astype(float))):
            for more in ({}, {'colour': (0.5, 1.0, 1.0, 0.25)}, {'colour': own}):
                D.Skin(shop(м=[paint_of(SHINE)]), D.CARD, 'м').shade(None, dict(snap, **more), self.cam, 64, None, 1.0, None)
        for seen, wanted in zip(got, (np.ones((4, 4)), np.tile([0.5, 1.0, 1.0, 0.25], (4, 1)), own)):
            np.testing.assert_allclose(seen, wanted, atol=1e-6)

    def test_a_particle_with_its_own_matrix(self):
        """Частица версий 2–4: сдвиг — в осях самой сетки, потом матрица и место; нормали — обратной матрицей, у сеток по движению — той
        же; графы до места в мире видят вершины в осях сетки, после — в мире."""
        m, at, own = np.array([[0.0, 4.0, 0.0], [-2.0, 0.0, 0.0], [0.0, 3.0, 1.0]]), np.array([100.0, 0.0, -7.0]), np.array([1.0, 2.0, 3.0])
        one = {'pos': at[None], 'map': lambda camera: m[None], 'shift': (0.0, -0.5, 0.0), 'solid': True, 'facing': False, 'chance': np.zeros(1), 'colour': np.ones((1, 4))}
        put = lambda lib, **more: self.placed(D.Swarm(lib, D.CARD, 'м'), dict(one, **more))
        still = shop(м=[paint_of(SHINE)])
        np.testing.assert_allclose(put(still)['pos'], (D.CARD['pos'] + [0.0, -0.5, 0.0]) @ m + at, atol=1e-6)
        np.testing.assert_allclose(put(self.moved_to('Animation'))['pos'], np.tile((own + [0.0, -0.5, 0.0]) @ m + at, (4, 1)), atol=1e-6)
        np.testing.assert_allclose(put(self.moved_to('WorldTransform'))['pos'], np.tile(own, (4, 1)), atol=1e-6)
        n = D.CARD['nrm'][0]
        np.testing.assert_allclose(put(still)['nrm'][0], G.unit((n @ np.linalg.inv(m).T)[None])[0], atol=1e-6)
        np.testing.assert_allclose(put(still, swept=True)['nrm'][0], G.unit((n @ m)[None])[0], atol=1e-6)
        np.testing.assert_allclose(put(still, solid=False)['nrm'][0], G.unit(np.linalg.inv(m).T[2:])[0], atol=1e-6)      # у спрайта — третья ось: к камере

    def test_a_mirrored_particle_shows_the_same_side(self):
        """Плоскость пола ставит сетку зеркально. Видна и тогда сторона, чья нормаль смотрит на камеру, а не изнанка: иначе шар
        Повелителя Ямы был чёрным, а вихрь в кольце его бури — впятеро слабее, чем на записи боя."""
        square, up, side = np.array([[-90.0, -90, 0], [90, -90, 0], [90, 90, 0], [-90, 90, 0]]), np.array([[0, 2, 1], [0, 3, 2]]), 64
        x, y = self.cam.screen(np.array([[10.0, 0.0, -50.0]]), side)[0, :2].astype(int)

        def seen(tri, *maps):
            mesh = {'pos': square, 'uv': np.zeros((4, 2)), 'nrm': np.tile([0.0, 0, -1], (4, 1)), 'tan': np.tile([1.0, 0, 0, 1], (4, 1)), 'tri': tri, 'cuts': None}
            skin, n = D.Swarm(shop(м=[paint_of(SHINE, AlbedoColor=(0.1, 0.0, 0.0, 1.0))]), mesh, 'м', cull=True), len(maps)
            fr = D.Frame(np.zeros((side * side, 3)), np.full(side * side, 1e9), self.cam, side, 1.0, None)
            fr.add([skin], None, {'pos': np.tile([0.0, 0.0, -50.0], (n, 1)), 'map': lambda camera: np.array([np.diag(m) for m in maps], float), 'shift': (0.0, 0.0, 0.0), 'solid': True,
                                  'facing': False, 'chance': np.zeros(n), 'colour': np.ones((n, 4)), 't': 0.0, 'start': 0.0})
            return round(float(fr.finish()[y * side + x, 0]), 4)
        plain, mirror = (1, 1, 1), (-1, 1, 1)
        self.assertEqual((seen(up, plain), seen(up, mirror)), (0.1, 0.1))
        self.assertEqual((seen(up[:, ::-1], plain), seen(up[:, ::-1], mirror)), (0.0, 0.0))
        self.assertEqual((seen(up, plain, mirror), seen(up[:, ::-1], plain, mirror)), (0.2, 0.0))      # у каждой частицы — своя сторона: видны обе

    def test_ground_is_a_little_above_the_studio_floor(self):
        """Что игра кладёт на землю, у связки с effects.floor лежит чуть над полом съёмки, у остальных — вровень с ним."""
        g = graph([('ConstantFloat4', 0, '', {'parameters': [{'value': [7.0, 8.0, -90.0, 1.0]}]}), ('TerrainHeightMap', 0, '', {})],
                  [(('ConstantFloat4', 0, 'output'), ('TerrainHeightMap', 0, 'world_pos', ''))])
        for env, z in ((D.DrawEnv(None, None), 0.0), (D.DrawEnv(None, None, F.ABOVE), -F.ABOVE)):
            np.testing.assert_allclose(answer(g, ('TerrainHeightMap', 0, ''), env=env)['projected_world_pos'].a, [[7.0, 8.0, z]])

    def test_which_way_a_sprite_looks(self):
        """Поворот к камере — графом игры; каким ещё не умеем, назван в пропусках, а не молча остался как родился."""
        asked, lib = [], shop(м=[paint_of(SHINE)])
        lib.skipped, lib.engine = {}, lambda *names: asked.append(names) or []
        turned = lambda face: D.Pass(lib, {}, {'render_material': 'м', 'face_lock': face}, None).facing
        self.assertEqual([turned('Camera_Fixed'), turned('None'), turned('Camera_Z')], [True, False, False])
        self.assertIn('face_camera_fixed', asked[0])
        self.assertEqual(lib.skipped, {('м', 'face_lock Camera_Z'): 1})
        del asked[:]                                                        # на пол, вдоль скорости и вдоль пути — не к камере: у пола они тают своим лучом
        self.assertEqual([turned(k) for k in ('Z', 'Velocity', 'Along_Fixed', 'Along_Camera')], [False, False, False, True])
        self.assertEqual([names[1:] for names in asked], [('face_z', 'render_transform'), ('face_velocity', 'render_transform'), ('face_along_fixed', 'render_transform'), ('face_along_camera',)])
        self.assertEqual(len(lib.skipped), 1)

    def on_the_floor(self, floor, height=0.0, stand=False, more=None, mode='AlphaBlend', over=None, veil=None, above=0.0, **colours):
        """Цвет середины квадрата, лежащего на полу (или на высоте height, или торчащего): stand — ребром, more — ещё один такой же повыше."""
        square = np.array([[-90.0, -90, 0], [90, -90, 0], [90, 90, 0], [-90, 90, 0]])
        pos, nrm, tri = square, [0.0, 0.0, -1.0], np.array([[0, 1, 2], [0, 2, 3]])
        if stand:
            pos, nrm = square[:, [0, 2, 1]], [0.0, -1.0, 0.0]
        if more:
            pos, tri = np.concatenate([pos, square + [400.0, 0, -more]]), np.concatenate([tri, tri + 4])
        n, side = len(pos), 64
        mesh = {'pos': pos, 'uv': np.zeros((n, 2)), 'nrm': np.tile(nrm, (n, 1)), 'tan': np.tile([1.0, 0, 0, 1], (n, 1)), 'tri': tri, 'cuts': None}
        meta = {'lighting_disabled': True} if 'plain' in colours else {}
        colours = {'AlbedoColor': colours.pop('plain')} if meta else colours
        lib = shop(лужа=[paint_of(meta, **colours)])
        lib.over, lib.veil, lib.above = over, veil or {}, above
        skin = D.Skin(lib, mesh, 'лужа', mode=mode)
        fr = D.Frame(np.full((side * side, 3), floor), np.full(side * side, 1e9), self.cam, side, 1.0, None)
        fr.add([skin], None, {'local': pos, 'origin': [0.0, 0.0, -height], 't': 0.0, 'start': 0.0})
        x, y = self.cam.screen(np.array([[10.0, 0.0, -height - (20.0 if stand else 0.0)]]), side)[0, :2]
        return fr.finish()[int(y) * side + int(x)]

    def test_lying_layer_gets_the_light_of_the_floor(self):
        """Связка с effects.floor: лежащее темнее или светлее пола ровно во столько раз, во сколько его цвет темнее или светлее земли, —
        как бы ярко ни светила съёмка. На высоте, на которую такую связку поднимают над полом, оно всё ещё лежит, а то, что выше LOW, — нет."""
        from effect_graph import SOIL
        paint = lambda k: {'AlbedoColor': (SOIL * k,) * 3 + (1.0,)}
        for k in (0.1, 0.5, 1.0, 1.5):
            np.testing.assert_allclose(self.on_the_floor(0.04, over=1.0, **paint(k)), [0.04 * k] * 3, rtol=1e-3)
            np.testing.assert_allclose(self.on_the_floor(0.04, 2.0, over=1.0, above=2.0, **paint(k)), [0.04 * k] * 3, rtol=1e-3)
        high = [self.on_the_floor(0.04, D.LOW * 2, over=o, **paint(0.5)) for o in (None, 1.0)]
        np.testing.assert_allclose(*high, atol=1e-6)
        self.assertGreater(high[0][0], 0.03)                    # половина цвета земли, а светлее, чем вышло бы от света пола (0,02)

    def test_burnt_ground_is_the_floor_itself(self):
        """Слой, который берёт цвет у земли (SampleTileGroundTexture), у связки с effects.floor красит тем полом, что под ним: где следа нет,
        пол прежний, хоть у слоя и рельеф, и блик; у остальных связок земля — ровная грязь."""
        def spot(burnt, tilt=0.0, over=1.0, floor=(0.03, 0.04, 0.05)):
            put = lambda i, *v: ('ConstantFloat4', i, '', {'parameters': [{'value': list(v)}]})
            g = graph([('SampleTileGroundTexture', 0, '', {}), put(0, burnt, burnt, burnt, 1.0), put(1, tilt, 0.0, 1.0, 0.0), put(2, 0.04, 0.04, 0.04, 0.0), ('Multiply4', 0, '', {}),
                       ('AlbedoColor', 0, 'Texturing', {}), ('TbnNormal', 0, 'Texturing', {}), ('SpecularColor', 0, 'Texturing', {})],
                      [(('SampleTileGroundTexture', 0, 'rgba'), ('Multiply4', 0, 'a', '')), (('ConstantFloat4', 0, 'output'), ('Multiply4', 0, 'b', '')),
                       (('Multiply4', 0, 'output'), ('AlbedoColor', 0, 'input', 'Texturing')), (('ConstantFloat4', 1, 'output'), ('TbnNormal', 0, 'input', 'Texturing')),
                       (('ConstantFloat4', 2, 'output'), ('SpecularColor', 0, 'input', 'Texturing'))])
            pos, side = np.array([[-90.0, -90, 0], [90, -90, 0], [90, 90, 0], [-90, 90, 0]]), 64
            lib = shop(след=[g])
            lib.over, lib.ground = over, (0.0125, 0.0135, 0.0165)
            fr = D.Frame(np.tile(np.array([floor]), (side * side, 1)), np.full(side * side, 1e9), self.cam, side, 1.0, None)
            fr.add([D.Skin(lib, {'pos': pos, 'uv': np.zeros((4, 2)), 'nrm': np.tile([0.0, 0.0, -1.0], (4, 1)), 'tan': np.tile([1.0, 0, 0, 1], (4, 1)), 'tri': np.array([[0, 1, 2], [0, 2, 3]]), 'cuts': None},
                           'след', mode='AlphaBlend')], None, {'local': pos, 'origin': [0.0, 0.0, 0.0], 't': 0.0, 'start': 0.0})
            x, y = self.cam.screen(np.array([[10.0, 0.0, 0.0]]), side)[0, :2]
            return fr.finish()[int(y) * side + int(x)]
        np.testing.assert_allclose(spot(1.0), [0.03, 0.04, 0.05], rtol=1e-3)
        np.testing.assert_allclose(spot(1.0, tilt=0.7), [0.03, 0.04, 0.05], rtol=1e-3)
        self.assertLess(spot(0.3)[1], 0.03)
        self.assertGreater(abs(spot(0.3, tilt=0.7)[1] / spot(0.3)[1] - 1), 0.03)          # где земля зачернена, рельеф виден
        self.assertLess(spot(1.0, over=None)[1], 0.03)

    def test_shine_of_what_lies_on_the_floor(self):
        """Трещины и лужи светят во столько раз ярче, во сколько пол съёмки светлее земли; брызги над полом — как в игре."""
        red = dict(plain=(0.05, 0.0, 0.0, 1.0))
        np.testing.assert_allclose(self.on_the_floor(0.04, **red), [0.05 * D.OVER[0], 0, 0], atol=1e-5)
        np.testing.assert_allclose(self.on_the_floor(0.04, D.LOW * 2, **red), [0.05, 0, 0], atol=1e-5)
        np.testing.assert_allclose(self.on_the_floor(0.04, stand=True, **red), [0.05, 0, 0], atol=1e-5)
        np.testing.assert_allclose(self.on_the_floor(0.04, more=60.0, **red), [0.05, 0, 0], atol=1e-5)
        lit = dict(AlbedoColor=(0.0, 0.0, 0.0, 1.0), EmissiveColor=(0.0, 0.1, 0.0, 0.0))
        self.assertAlmostEqual(float(self.on_the_floor(0.04, **lit)[1] - self.on_the_floor(0.04, D.LOW * 2, **lit)[1]), 0.1 * (D.OVER[1] - 1), places=2)
        two = self.on_the_floor(0.0, plain=(0.02, 0.01, 0.0, 1.0))                # у смешанного сияния оттенок остаётся своим
        np.testing.assert_allclose(two, np.array([2.0, 1.0, 0.0]) * 0.01 * (2 * D.OVER[0] + D.OVER[1]) / 3, atol=1e-5)
        for times in (1.0, 3.0):                                # effects.floor правила — вместо общей меры
            np.testing.assert_allclose(self.on_the_floor(0.04, over=times, **red), [0.05 * times, 0, 0], atol=1e-5)

    def test_puddle_is_never_darker_than_the_floor(self):
        """Отражённый лужей свет гаснет до яркости пола, а не до черноты; на ярком полу она светлеет вместе с ним, оттенок остаётся своим."""
        paint = dict(AlbedoColor=(0.5, 0.3, 0.1, 1.0))
        with mock.patch.object(D, 'LYING', 1.0):
            own = self.on_the_floor(0.0, **paint)
        self.assertGreater(own[0], 0.2)
        np.testing.assert_allclose(self.on_the_floor(0.0, **paint), own * D.LYING, atol=1e-5)
        np.testing.assert_allclose(self.on_the_floor(0.05, **paint), own * (D.LYING + (1 - D.LYING) * 0.05 / own[0]), atol=1e-5)
        np.testing.assert_allclose(self.on_the_floor(0.9, **paint), [0.9, 0.54, 0.18], atol=1e-5)

    def test_what_lies_is_lit_like_the_ground_under_it(self):
        """Плиты между трещинами отражают почти как голая земля — и на полу съёмки остаются почти его цвета, даже если свет на них тусклый."""
        from effect_graph import SOIL
        with mock.patch.object(D.Pass, '_light', staticmethod(lambda get, st, albedo, *a: albedo * 0)):
            np.testing.assert_allclose(self.on_the_floor(0.04, AlbedoColor=(SOIL / 2, SOIL / 4, 0.0, 1.0)), [0.02, 0.01, 0.0], atol=1e-5)
            np.testing.assert_allclose(self.on_the_floor(0.04, AlbedoColor=(SOIL * 2, SOIL, 0.0, 1.0)), [0.04, 0.02, 0.0], atol=1e-5)
            np.testing.assert_allclose(self.on_the_floor(0.04, D.LOW * 2, AlbedoColor=(SOIL, SOIL, SOIL, 1.0)), [0.0, 0.0, 0.0], atol=1e-5)

    def test_lifted_for_the_soft_edge_still_lies(self):
        """Вещь прежнего формата приподнята над полом только ради мягкого края: всё, что верно для лежащего, верно и для неё."""
        red = dict(plain=(0.05, 0.0, 0.0, 1.0))
        with mock.patch.object(D.Pass, 'lift', D.LOW):
            np.testing.assert_allclose(self.on_the_floor(0.04, D.LOW, **red), [0.05 * D.OVER[0], 0, 0], atol=1e-5)

    def test_nothing_is_brighter_than_white(self):
        """Точка ярче белого весит при сведении как белая: иначе одна искра засветила бы весь квадрат."""
        from PIL import Image
        side = 8
        scene = F.Scene.__new__(F.Scene)
        scene.side, scene.dist = side, 200 / D.HALF
        big = side * F.SCALE
        fr = D.Frame(np.zeros((big * big, 3)), np.zeros(big * big), None, big, 1.0, None)
        fr.colour[0] = 40.0
        with tempfile.TemporaryDirectory() as d, mock.patch.object(F, 'glare', lambda c, calm, half, width, top=None: np.zeros_like(calm)):
            scene.save(fr, np.zeros((side, side, 3)), Path(d) / 'a.png')
            got = np.asarray(Image.open(Path(d) / 'a.png'))
        self.assertEqual(int(got[0, 0, 0]), int(round(float(D.to_srgb(np.array([1.0 / F.SCALE ** 2]))[0]) * 255)))
        self.assertEqual(int(got[1:].max()), 0)

    def test_glow(self):
        """Сияние — только вокруг того, что добавили эффекты: спокойный кадр остаётся прежним."""
        calm = np.full((32, 32, 3), 0.9)
        self.assertEqual(float(np.abs(F.glare(calm, calm, 540.0)).max()), 0.0)
        lit = calm.copy()
        lit[16, 16] = 40.0
        g = F.glare(lit, calm, 540.0)[..., 0]
        self.assertGreater(g[16, 16], g[16, 17])
        self.assertGreater(g[16, 17], 0.0)

    def test_wide_glow(self):
        """Сияние recipe 2 — шире прежнего, а света в нём столько же; яркое берётся с крупного кадра: сведённая искра светила бы слабее."""
        side, half = 120, 540.0
        calm, lit = np.zeros((side, side, 3)), np.zeros((side, side, 3))
        lit[60, 60] = 40.0
        near, wide = (F.glare(lit, calm, half, n)[..., 0] for n in (1, 2))
        self.assertGreater(near[60, 60], wide[60, 60] * 10)
        self.assertGreater(wide[60, 80], near[60, 80] * 10)
        spread = lambda g: float(np.sqrt((g[60] * (np.arange(side) - 60) ** 2).sum() / g[60].sum()))
        self.assertGreater(spread(wide), spread(near) * 3)
        big = np.zeros((side * 2, side * 2, 3))
        big[120, 120] = 40.0                                   # та же яркость на четверти точки
        np.testing.assert_allclose(F.glare(big, calm, half, 2), F.glare(lit, calm, half, 2) / 4, atol=1e-9)

    def test_glow_after_the_wave(self):
        """recipe 2: светится то, что вышло после волны удара, вместе со светом ярче белого; точка и после волны не ярче белого."""
        side, took = 8, []
        scene = F.Scene.__new__(F.Scene)
        scene.side, scene.dist, scene.recipe = side, 200 / D.HALF, 2
        big, cam = side * F.SCALE, D.Camera([0.0, 0.0, 0.0], 200 / D.HALF)
        fr = D.Frame(np.zeros((big * big, 3), np.float32), np.full(big * big, 1e9), cam, big, 1.0, None)
        fr.colour[:big] = 9.0                                  # раскалённая верхняя строка
        fr.extra = np.zeros((big * big, 3), np.float32)
        fr.extra[:big] = 1.0
        step = 4 / (D.WIDE[1] * D.BENT * big / 400)            # волна берёт цвет четырьмя строками выше
        at = np.arange(big) + 4 * big
        fr.moves.append((at, np.ones(big), np.tile(np.float32([0, -step, 0, 0]), (big, 1)), 1))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(F, 'glare', lambda c, calm, half, recipe: took.append((c, recipe)) or np.zeros_like(calm)):
            scene.save(fr, np.zeros((side, side, 3)), Path(d) / 'a.png')
            from PIL import Image
            got = np.asarray(Image.open(Path(d) / 'a.png')).astype(int)[..., 0]
        (light, recipe), = took
        self.assertEqual((len(light), recipe), (big, 2))
        np.testing.assert_allclose(light[[0, 1, 4, 5], 3, 0], [10.0, 0.0, 10.0, 0.0], atol=1e-4)
        half_white = int(round(float(D.to_srgb(np.array([0.5]))[0]) * 255))      # строка — половина точки кадра петли
        self.assertEqual((int(got[0, 3]), int(got[2, 3])), (half_white, half_white))


    def test_trail_no_longer_than_its_way(self):
        """trail_length: быстрый взмах тащит за собой короткую дугу, а не весь путь за свой срок; медленный кончается по сроку. Снятым раньше — только срок."""
        layer = {'material': 'лента', 'segment_duration': '0.5', 'trail_length': '100', 'duration_length_ratio': '1'}
        for recipe, speed, want in ((3, 1000.0, 0.1), (3, 100.0, 0.5), (2, 1000.0, 0.5)):
            lib = shop(лента=[paint_of(SHINE, EmissiveColor=(1, 1, 1, 1))])
            lib.recipe = recipe
            when, gone = D.Trail(lib, dict(layer), 3).knots(lambda t: np.array([speed * t, 0.0, 0.0]), 0.5, 1.0)
            self.assertAlmostEqual(when[0], 1.0)
            self.assertAlmostEqual(1.0 - when[-1], want, delta=0.005)
            self.assertEqual(gone is None, recipe < 3)
            if gone is not None:
                self.assertAlmostEqual(gone[-1], min(1.0, speed * 0.5 / 100), delta=0.03)
                self.assertTrue((np.diff(gone) >= 0).all())

    def test_faces_of_the_engine(self):
        """Повороты частиц, у которых в движке свой граф: он и берётся, а ставит ли он вершины сам — видно по нему; снятым раньше — никакого."""
        own = types.SimpleNamespace(writes={'': [('VertexPosition', 0, '')]})
        lib = types.SimpleNamespace(recipe=3, ENGINE='движок/', graph=lambda path: own if path.endswith('face_camera_z.fxgraph') else types.SimpleNamespace(writes={}))
        self.assertEqual(D.face_graph(lib, 'Camera_Z'), ('face_camera_z', True))
        self.assertEqual(D.face_graph(lib, 'Z_Fixed'), ('face_z_fixed', False))
        self.assertEqual(D.face_graph(lib, 'Velocity_Camera'), (D.FACING['Velocity_Camera'], True))
        self.assertIsNone(D.face_graph(lib, 'Кубарем'))
        lib.recipe = 2
        self.assertIsNone(D.face_graph(lib, 'Camera_Z'))

    def test_share_of_a_layer_without_light(self):
        """Слой без освещения светит своим цветом: доля из effects.glow убавляет и его — но только у recipe 3."""
        side, (cam, floor) = 200, self.flat()
        snap = {'pos': np.array([[1.0, 1.0, -5.0]]), 'size': np.array([[80.0, 60.0]]), 'angle': np.array([0.3]), 'chance': np.zeros(1), 'colour': np.ones((1, 4)), 't': 0.0, 'start': 0.0}

        def seen(recipe, part):
            lib = shop(молния=[paint_of({'overriden_blend_mode': 'AlphaBlend', 'lighting_disabled': True}, AlbedoColor=(0.8, 0.4, 0.2, 1), EmissiveColor=(0.2, 0.2, 0.2, 0))])
            lib.recipe, lib.gain = recipe, {('молния', ''): part}
            f = D.Swarm(lib, D.CARD, 'молния').shade(None, snap, cam, side, floor, 1.0, None)
            return np.array([float(np.max(f[k])) for k in ('rgb', 'glow')])
        np.testing.assert_allclose(seen(2, 0.5) / seen(2, 1.0), [1.0, 0.5], rtol=1e-5)
        np.testing.assert_allclose(seen(3, 0.5) / seen(3, 1.0), [0.5, 0.5], rtol=1e-5)
        np.testing.assert_allclose(seen(3, 1.0), seen(2, 1.0), rtol=1e-6)

    def test_no_more_than_opaque(self):
        """Непрозрачность выше единицы сделала бы свет под слоем отрицательным — у recipe 3 она срезана."""
        got = []
        for recipe in (2, 3):
            cam = D.Camera([0.0, 0.0, 0.0], 200 / D.HALF)
            fr = D.Frame(np.full((64, 3), 0.5), np.full(64, 1e9), cam, 8, 1.0, None)
            f = {'pix': np.array([9]), 'z': np.array([10.0]), 'front': np.array([10.0]), 'rgb': np.array([[0.1, 0.1, 0.1]]), 'glow': np.zeros((1, 3)), 'a': np.array([1.5])}
            p = types.SimpleNamespace(shade=lambda *a, f=f: dict(f), lib=types.SimpleNamespace(recipe=recipe), mode='AlphaBlend', order=5, bends=False, smears=False, lit=False, cut=None, solid=lambda: False)
            fr.add([p], None, {'t': 0.0, 'start': 0.0})
            fr.finish()
            got.append(round(float(fr.colour[9, 0]), 4))
        self.assertEqual(got, [-0.1, 0.1])                      # 0,5 · (1 − 1,5) + 0,15 — и ровно цвет слоя

    def test_pass_by_itself(self):
        """Проход StandAlone — тело ещё раз поверх себя одним этим материалом: свечения самого тела в нём нет, а порог, которым
        вырезан рисунок тела, его полупрозрачность не режет."""
        own = paint_of({'overriden_blend_mode': 'AlphaTest'}, AlbedoColor=(1, 1, 1, 1), EmissiveColor=(0.0, 0.2, 0.0, 0.0))
        for over, want in ((True, 0.2), (D.ALONE, 0.05)):
            shade = paint_of({'overriden_blend_mode': 'AlphaBlend'}, AlbedoColor=(0, 0, 0, 0.25), EmissiveColor=(0.0, 0.0, 0.0, 0.0))
            skin, snap = self.skin([(0.0, 1.0, 'тень', over)], тело=[own], тень=[shade])
            self.assertGreater(skin.holes, 0.25)
            fr = self.body_frame(64, skin, snap)
            fr.glow([(skin, snap)])
            got = float(fr.colour[64 * 28 + 32, 1])
            if over == D.ALONE:
                self.assertAlmostEqual(got, (0.2 + 0.2) * 0.75, places=3)       # кадр и свет тела — на три четверти под тенью
            self.assertAlmostEqual(skin.holes, (skin.cut or D.TEST) / 255.0)     # порог тела — на месте

    def test_long_blur_is_smooth(self):
        """long не даёт размытию быть длиннее, чем на записи боя, step — расставить копии гребёнкой."""
        side, x0 = 240, 200
        cam = D.Camera([0.0, 0.0, 0.0], 500 / D.HALF)
        light, move = np.zeros((side, side, 3), np.float32), np.zeros((side, side, 4), np.float32)
        light[120, x0] = 1.0
        move[..., 2] = 3.0
        far = lambda **more: np.flatnonzero(D.bend(light, move, cam, **more)[120, :, 0] > 0)
        whole, short, even = far(), far(long=1.5), far(long=1.5, step=1.0)
        self.assertAlmostEqual((x0 - short[0]) / (x0 - whole[0]), 0.5, delta=0.03)
        self.assertGreater(int(np.diff(short).max()), 1)                       # пятнадцать копий порознь
        self.assertEqual(int(np.diff(even).max()), 1)                          # сплошная полоса

    def test_glow_of_the_third_way(self):
        """Сияние recipe 3 у́же, чем у recipe 2, ближнее весит больше дальнего, предела у него нет: втрое ярче — светит вдевятеро сильнее; оттенок остаётся."""
        side, half = 120, 540.0
        calm = np.zeros((side, side, 3))

        def halo(v, n):
            lit = calm.copy()
            lit[60, 60] = np.array([0.5, 0.5, 2.0]) * v
            return F.glare(lit, calm, half, n)
        spread = lambda g: float(np.sqrt((g[60, :, 2] * (np.arange(side) - 60) ** 2).sum() / g[60, :, 2].sum()))
        self.assertLess(spread(halo(10, 3)), spread(halo(10, 2)) * 0.8)
        near = lambda n: halo(10, n)[60, 62, 2] / halo(10, n)[60, 72, 2]        # в 18 единицах от точки против 108
        self.assertGreater(near(3), near(2) * 5)
        np.testing.assert_allclose(halo(30, 3), halo(10, 3) * (30 * 29.7) / (10 * 9.7), rtol=1e-6)
        np.testing.assert_allclose(halo(30, 3)[60, 64, 2] / halo(30, 3)[60, 64, 0], 4.0, rtol=1e-6)


class Row(dict):
    """Строка таблицы игры: поля, которых тест не назвал, — пустые."""


def tables():
    """Таблицы с одним снарядом, одной лужей и одним ударом по земле."""
    t = {
        'Stats': [Row(Id='projectile_spread_radius'), Row(Id='projectile_uses_contact_direction'),
                  Row(Id='active_skill_base_area_of_effect_radius'), Row(Id='projectile_ballistic_gravity_override')],
        'GrantedEffectStatSets': [Row(ConstantStats=[0], ConstantStatsValues=[7], ImplicitStats=[1]), Row(ConstantStats=[2], ConstantStatsValues=[15]),
                                  Row(ConstantStats=[3], ConstantStatsValues=[900])],
        'MonsterProjectileAttack': [Row(Id=11, Projectile=0), Row(Id=14, Projectile=0)],
        'Projectiles': [Row(AOFiles=['шар.ao'], LoopAnimationIds=['fly'], ImpactAnimationIds=['hit'], ProjectileSpeed=1500)],
        'GeometryAttack': [Row(Id=12, Animation=[1])],
        'MiscAnimated': [Row(Id='Выход', AOFile='выход.ao'), Row(Id='Всплеск', AOFile='всплеск.ao')],
        'WorldAreas': [Row(Bosses_MonsterVarietiesKeys=[5], Environment=0), Row(Bosses_MonsterVarietiesKeys=[5], Environment=1)],
        'Environments': [Row(Base_ENVFile='без пыли.env'), Row(Base_ENVFile='с пылью.env')],
    }
    ge = {'Шар': {'StatSet': 0, 'SkillID': 11}, 'Удар': {'StatSet': 1, 'SkillID': 12}, 'Лужа': {'StatSet': 1, 'SkillID': 13},
          'Дуга': {'StatSet': 2, 'SkillID': 14}}
    env = {'без пыли.env': '1 {"area": {}}', 'с пылью.env': '1 {"area": {"dust_color": [0.6, 0.3, 0.3]}}'}
    return types.SimpleNamespace(table=t.__getitem__, ge=ge, files=types.SimpleNamespace(text=env.__getitem__))


class RuleTest(unittest.TestCase):
    def test_pictures_taken_as_they_are(self):
        """effects.raw: у названного материала картинки берутся без пересчёта из sRGB, у остальных — как помечены; в отпечаток поле входит, только
        когда оно есть; материал, которого в игре нет, и запись без причины — ошибка."""
        mat = {'graphinstances': [{'parent': 'g.fxgraph', 'custom_parameters': [{'name': 'Рисунок', 'parameters': [{'path': 'a.dds', 'srgb': True, 'format': 'BC1'}, {}]},
                                                                                {'name': 'Цвет', 'parameters': [{'value': [1.0, 0.5, 0.2], 'srgb': True}]}]}]}
        lib = G.Library(types.SimpleNamespace(text=lambda path: json.dumps(mat if path.endswith('.mat') else {'nodes': [], 'links': []})))
        lib.raw = frozenset(['луч.mat'])
        marks = lambda path: [[p.get('srgb') for p in v] for v in lib.material(path)[0].values.values()]
        self.assertEqual((marks('луч.mat'), marks('шар.mat')), ([[False, None], [True]], [[True, None], [True]]))
        one = {'material': 'луч.mat', 'why': 'на записи ярче'}
        files = types.SimpleNamespace(text=lambda path: path if path == 'луч.mat' else '')
        self.assertEqual((F.raw_of(files, {}), F.raw_of(files, {'raw': [one]})), ([], ['луч.mat']))
        for bad in ({'material': 'луч.mat'}, dict(one, material='нет.mat'), dict(one, times=2)):
            self.assertRaises(KeyError, F.raw_of, files, {'raw': [bad]})

    def test_dust_of_a_place_from_the_calculation(self):
        """Стражей храма Атзири своими боссами не называет ни одно место: пыль — у места из расчёта; серая там — та же, что
        без настроек; место, которое называет босса само, важнее."""
        g = tables()
        g.table('Environments').append(Row(Base_ENVFile='серая.env'))
        g.table('WorldAreas').extend([Row(Id='храм', Environment=1), Row(Id='шахта', Environment=2), Row(Id='лес', Environment=0)])
        text = g.files.text
        g.files.text = lambda path: '1 {"area": {"dust_color": [0.5, 0.5, 0.5]}}' if path == 'серая.env' else text(path)
        g.calc = {k: {'places': [{'zone': z} for z in zones]} for k, zones in
                  (('страж', ['лес', 'храм']), ('шахтёр', ['шахта', 'храм']), ('никто', ['нет такого']), ('без мест', []))}
        place = lambda who, *pages: F.zone_path(g, {'variety': {'_index': who}, 'pages': list(pages)})
        self.assertEqual([place(7, k) for k in ('страж', 'шахтёр', 'никто', 'без мест')], ['с пылью.env', None, None, None])
        self.assertEqual((place(5, 'шахтёр'), place(7)), ('с пылью.env', None))

    def test_numbers_from_the_tables(self):
        g = tables()
        ball = F.shot_of(g, {'event': 'contact', 'skill': 'Шар', 'land': ['Удар'], 'pool': {'skill': 'Лужа', 'object': 'лужа.ao'}})
        self.assertEqual((ball['speed'], ball['spread'], ball['gravity'], ball['ahead']), (1500.0, 70.0, F.GRAVITY, True))
        self.assertEqual((ball['thing']['AOFiles'], ball['land']), (['шар.ao'], ['всплеск.ao']))
        self.assertEqual(ball['pool'], {'object': 'лужа.ao', 'size': 150.0})
        arc = F.shot_of(g, {'event': 'contact', 'skill': 'Дуга'})
        self.assertEqual((arc['gravity'], arc['ahead'], arc['land']), (900.0, False, []))
        self.assertEqual(F.shot_of(g, {'event': 'x', 'skill': 'Удар', 'mark': True})['land'], ['всплеск.ao'])
        self.assertEqual(F.shot_of(g, {'event': 'x', 'misc': 'Выход'})['land'], ['выход.ao'])

    def test_rule_with_a_mistake(self):
        """Опечатка в правиле и умение, которого в игре нет, — отказ, а не тихо пропущенный эффект."""
        g = tables()
        for bad in ({'event': 'x', 'skill': 'Шар', 'pol': 1}, {'event': 'x'}, {'event': 'x', 'skill': 'Нет такого'}, {'event': 'x', 'misc': 'Нет такого'}):
            self.assertRaises(KeyError, F.shot_of, g, bad)

    def test_moment_without_an_event(self):
        """Мгновение, которого среди событий анимации нет, правило называет секундами от её начала. Снаряду событие нужно: только
        оно знает, откуда он вылетает."""
        g = tables()
        out = F.shot_of(g, {'at': 0.04, 'misc': 'Выход', 'why': 'запись боя'})
        self.assertEqual((out['at'], out['event'], out['land']), (0.04, None, ['выход.ao']))
        start = F.shot_of(g, {'at': 0.0, 'misc': 'Выход'})      # ноль — тоже названная секунда: самое начало
        self.assertEqual(F.moments_of(start, [], 'emerge', 1.2), [{'time': 0.0}])
        self.assertRaises(KeyError, F.moments_of, dict(start, at=1.2), [], 'emerge', 1.2)
        events = [{'name': 'x', 'time': 0.5}, {'name': 'y', 'time': 0.6}, {'name': 'x', 'time': 1.2}]
        self.assertEqual(F.moments_of(F.shot_of(g, {'event': 'x', 'misc': 'Выход'}), events, 'emerge', 1.2), events[:1])
        self.assertNotIn('at', F.shot_of(g, {'event': 'x', 'misc': 'Выход'}))
        for bad in ({'misc': 'Выход'}, {'event': 'x', 'at': 0.1, 'misc': 'Выход'}, {'at': 0.1, 'skill': 'Шар'}):
            self.assertRaises(KeyError, F.shot_of, g, bad)

    def test_facts(self):
        """Отпечаток петли видит числа таблиц: другая скорость снаряда — другая петля; чужая анимация её не трогает."""
        g, plan = tables(), {'variety': {'_index': 5}}
        body = types.SimpleNamespace(groups={}, span=lambda c: ({'rvota': 'bite'}.get(c, c), 0, 1))
        rules = {'effects': {'hits': {'bite': [{'event': 'vomit', 'skill': 'Шар'}], 'other': [{'event': 'x', 'misc': 'Выход'}]},
                             'packs': {'bite': [{'from': 'a', 'to': 'b', 'pack': 'x.epk'}]}}}
        loop = {'seq': [('rvota', 1), (bc.UNDER, 1)]}
        one = F.facts(g, plan, loop, body, rules)
        self.assertEqual((one['zone'], list(one['hits']), one['hits']['rvota'][0]['speed'], len(one['packs']['rvota'])), ('с пылью.env', ['rvota'], 1500.0, 1))
        self.assertEqual(bc.canon(one), bc.canon(json.loads(bc.canon(one))))
        g.table('Projectiles')[0]['ProjectileSpeed'] = 1600
        self.assertNotEqual(bc.canon(F.facts(g, plan, loop, body, rules)), bc.canon(one))
        self.assertEqual(F.dust_of(g.files, one['zone']), (0.6, 0.3, 0.3))
        self.assertIsNone(F.dust_of(g.files, 'без пыли.env'))

    def test_share_of_glow(self):
        """effects.glow: доля света материала или одного его графа; ошибка в записи — отказ, другое число — другая петля."""
        files = types.SimpleNamespace(text=lambda p: '{"graphinstances": [{"parent": "графы/Шея.fxgraph"}]}')
        one, two = {'material': 'a.mat', 'part': 0.2, 'why': 'запись боя'}, {'material': 'b.mat', 'graph': 'Шея.fxgraph', 'part': 0.5, 'why': '…'}
        self.assertEqual(F.glow_of(files, {'glow': [one, two]}), {('a.mat', ''): 0.2, ('b.mat', 'Шея.fxgraph'): 0.5})
        self.assertEqual(F.glow_of(files, {}), {})
        for bad in (dict(one, prat=1), dict(one, part=1.0), dict(one, part=0), dict(two, graph='Глаза.fxgraph')):
            self.assertRaises(KeyError, F.glow_of, files, {'glow': [bad]})
        g, body = tables(), types.SimpleNamespace(groups={}, span=lambda c: (c, 0, 1))
        zones, g.files = g.files, types.SimpleNamespace(text=lambda p: files.text(p) if p.endswith('.mat') else zones.text(p))
        plan, loop = {'variety': {'_index': 5}}, {'seq': [('bite', 1)]}
        hits = {'hits': {'bite': [{'event': 'vomit', 'skill': 'Шар'}]}}
        said = [bc.canon(F.facts(g, plan, loop, body, {'effects': dict(hits, **more)})) for more in ({}, {'glow': [one]}, {'glow': [dict(one, part=0.3)]}, {'glow': [dict(one, why='другие слова')]})]
        self.assertNotIn('glow', json.loads(said[0]))
        self.assertEqual(len(set(said)), 3)
        self.assertEqual(said[1], said[3])                      # пояснение кадров не меняет

    def told(self, more):
        """Отпечатки петли при каждой записи effects из more; правил и частиц стольких, сколько названо."""
        g = tables()
        zones, g.files = g.files, types.SimpleNamespace(text=lambda p: '…' if p.endswith(('.mat', '.pet')) and 'нет' not in p else None if 'нет' in p else zones.text(p))
        plan, loop, body = {'variety': {'_index': 5}}, {'seq': [('bite', 1)]}, types.SimpleNamespace(span=lambda c: (c, 0, 1), groups={'grp_head': ['head']})
        hits = {'hits': {'bite': [{'event': 'vomit', 'skill': 'Шар'}]}}
        return g.files, [bc.canon(F.facts(g, plan, loop, body, {'effects': dict(hits, **m)})) for m in more]

    def test_splashes_the_recording_does_not_show(self):
        """effects.unseen: названный файл частиц не рисуется, кто бы его ни пустил; файла нет или лишнее поле — отказ; другие слова
        кадров не меняют."""
        one = {'file': 'a.pet', 'why': 'запись боя'}
        files, said = self.told([{}, {'unseen': [one]}, {'unseen': [dict(one, why='…')]}])
        self.assertNotIn('unseen', json.loads(said[0]))
        self.assertNotEqual(said[0], said[1])
        self.assertEqual(said[1], said[2])
        self.assertEqual([F.unseen_of(files, {}), F.unseen_of(files, {'unseen': [one]})], [set(), {'a.pet'}])
        for bad in ({'file': 'a.pet'}, dict(one, part=1), dict(one, file='нет.pet')):
            self.assertRaises(KeyError, F.unseen_of, files, {'unseen': [bad]})

    def test_one_layer_of_a_file(self):
        """effects.unseen с material: один слой файла прежнего формата, after: «stop» — он пропадает вместе с испускателем."""
        text = '1\n{\n\t"а.mat"\n\tparticle_duration 1\n}\n{\n\t"б.mat"\n\tparticle_duration 1\n}\n'
        files, one = types.SimpleNamespace(text=lambda p: text), {'file': 'x.pet', 'material': 'б.mat', 'why': 'запись боя'}
        self.assertEqual(F.unseen_of(files, {'unseen': [one, dict(one, material='а.mat', after='stop')]}), {('x.pet', 'б.mat'), ('x.pet', 'а.mat', 'stop')})
        for bad in (dict(one, material='нет.mat'), dict(one, after='end'), {'file': 'x.pet', 'after': 'stop', 'why': '…'}):
            self.assertRaises(KeyError, F.unseen_of, files, {'unseen': [bad]})

    def test_brighter_layer_of_the_rule(self):
        """effects.bright: во сколько раз слой ярче; ошибка — отказ, другое число — другая петля, другие слова — нет."""
        one = {'material': 'a.mat', 'times': 2.4, 'why': 'запись боя'}
        files, said = self.told([{}, {'bright': [one]}, {'bright': [dict(one, times=2.5)]}, {'bright': [dict(one, why='…')]}])
        self.assertNotIn('bright', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (3, said[3]))
        self.assertEqual([F.bright_of(files, {}), F.bright_of(files, {'bright': [one]})], [{}, {'a.mat': 2.4}])
        for bad in ({'material': 'a.mat', 'times': 2.4}, dict(one, part=1), dict(one, times=1), dict(one, times=11), dict(one, material='нет.mat')):
            self.assertRaises(KeyError, F.bright_of, files, {'bright': [bad]})

    def test_dimmed_studio_light_of_the_rule(self):
        """effects.dim: до какой доли убывает свет съёмки и что его ведёт; ошибка — отказ, другое число — другая петля, другие слова — нет."""
        one = {'material': 'a.mat', 'part': 0.1, 'by': 'glow', 'why': 'запись боя'}
        files, said = self.told([{}, {'dim': [one]}, {'dim': [dict(one, part=0.2)]}, {'dim': [dict(one, by='pack')]}, {'dim': [dict(one, why='…')]}])
        self.assertNotIn('dim', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (4, said[4]))
        self.assertEqual([F.dim_of(files, {}), F.dim_of(files, {'dim': [one]})], [{}, {'a.mat': (0.1, 'glow')}])
        for bad in ({'material': 'a.mat', 'part': 0.1, 'by': 'glow'}, dict(one, part=1), dict(one, part=-0.1), dict(one, by=''), dict(one, material='нет.mat'), dict(one, times=2)):
            self.assertRaises(KeyError, F.dim_of, files, {'dim': [bad]})
        self.assertRaises(KeyError, F.dim_of, files, {'dim': [one, one]})

    def test_recipe_of_the_rule(self):
        """effects.recipe: каким рисованием снята связка; без него — прежним, и паспорт петли прежний; другого номера нет — отказ."""
        _files, said = self.told([{}, {'recipe': 1}, {'recipe': 2}])
        self.assertEqual((said[0] == said[1], json.loads(said[0])['recipe'], json.loads(said[2])['recipe']), (True, 1, 2))
        for bad in (0, 4, '2', None):
            self.assertRaises(KeyError, F.recipe_of, {'recipe': bad})

    def test_flash_of_a_hit(self):
        """light записи с misc: вспышка раскалённого в точке удара — свой цвет, высота up и ломаная силы; у снарядов и без ломаной — отказ."""
        g = tables()
        light = {'rgb': [35, 47, 240], 'radius': 120, 'up': 25, 'line': [[0, 0], [0.02, 1], [0.085, 0]], 'why': 'запись боя'}
        out = F.shot_of(g, {'event': 'x', 'misc': 'Выход', 'light': light})
        self.assertEqual((out['land'], out['light']), (['выход.ao'], {k: v for k, v in light.items() if k != 'why'}))
        lamp = F.lamp_of(out['light'], lambda t: np.array([1.0, 2.0, -25.0]), 3.0, 3.085)
        self.assertEqual([lamp.at(t) is None for t in (2.99, 3.0, 3.02, 3.09)], [True, True, False, True])
        np.testing.assert_allclose(lamp.at(3.02)[1], [35.0, 47.0, 240.0])
        for bad in ({k: v for k, v in light.items() if k != 'line'}, dict(light, bone='кость'), dict(light, until='x')):
            self.assertRaises(KeyError, F.shot_of, g, {'event': 'x', 'misc': 'Выход', 'light': bad})
        self.assertRaises(KeyError, F.shot_of, g, {'event': 'contact', 'skill': 'Шар', 'light': light})

    def test_lamps_of_the_fight_in_the_rule(self):
        """effects.lamps: в каком состоянии горит источник, который включает сценарий босса."""
        one = {'bone': 'core', 'state': 'on', 'why': 'сценарий'}
        _files, said = self.told([{}, {'lamps': [one]}, {'lamps': [dict(one, state='off')]}, {'lamps': [dict(one, why='…')]}])
        self.assertNotIn('lamps', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (3, said[3]))
        self.assertEqual([F.states_of({}), F.states_of({'lamps': [one]})], [{}, {'core': 'on'}])
        for bad in ({'bone': 'core', 'state': 'on'}, dict(one, bone=''), dict(one, rgb=[1, 0, 0])):
            self.assertRaises(KeyError, F.states_of, {'lamps': [bad]})

    def test_halo_of_the_rule(self):
        """effects.halo: отсвет добавки к телу; ошибка — отказ, другое число — другая петля, другие слова — нет."""
        one = {'pack': 'a.mat', 'group': 'gem', 'by': [0, -85, 85], 'rgb': [40, 1.4, 0.6], 'radius': 60, 'line': [[0, 0], [0.5, 1], [2, 0]], 'why': 'запись боя'}
        files, said = self.told([{}, {'halo': [one]}, {'halo': [dict(one, radius=70)]}, {'halo': [dict(one, why='…')]}])
        self.assertNotIn('halo', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (3, said[3]))
        self.assertEqual([F.halo_of(files, {}), F.halo_of(files, {'halo': [one]})], [[], [{k: v for k, v in one.items() if k != 'why'}]])
        for bad in ({k: v for k, v in one.items() if k != 'why'}, dict(one, pack='нет.mat'), dict(one, by=[0, 1]), dict(one, rgb=[1, 0]), dict(one, radius=0), dict(one, line=[[0, 1]]),
                    dict(one, line=[[0, 0], [0, 1]]), dict(one, line=[[1, 0], [0, 1]]), dict(one, line=[[0, 0], [1, 1.5]]), dict(one, up=3)):
            self.assertRaises(KeyError, F.halo_of, files, {'halo': [bad]})

    def test_carried_of_the_rule(self):
        """effects.carried: ношеное боссом стоит на записи не там, где по файлу, или светит вокруг; ошибка — отказ, другое число — другая петля,
        другие слова — нет."""
        glow = {'bone': 'root', 'rgb': [2, 1, 1], 'radius': 300, 'line': [[0, 0], [1, 1]], 'why': 'запись боя'}
        one = {'object': 'a.mat', 'by': [0, -66], 'why': 'запись боя'}
        both = dict(one, light=glow)
        files, said = self.told([{}, {'carried': [one]}, {'carried': [dict(one, by=[0, -60])]}, {'carried': [both]}, {'carried': [dict(one, why='…')]},
                                 {'carried': [dict(one, light=dict(glow, why='…'))]}])
        self.assertNotIn('carried', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1], said[3]), (4, said[4], said[5]))
        lit = {k: v for k, v in glow.items() if k != 'why'}
        self.assertEqual([F.carried_of(files, own) for own in ({}, {'carried': [one]}, {'carried': [both]}, {'carried': [{k: v for k, v in both.items() if k != 'by'}]})],
                         [{}, {'a.mat': {'by': [0.0, -66.0]}}, {'a.mat': {'by': [0.0, -66.0], 'light': lit}}, {'a.mat': {'light': lit}}])
        for bad in ([{'object': 'a.mat', 'by': [0, -66]}], [{'object': 'a.mat', 'why': '…'}], [dict(one, object='нет.ao')], [dict(one, by=[0, 0])], [dict(one, by=[1, 2, 3])],
                    [dict(one, up=3)], [dict(one, light=dict(glow, rgb=[1]))], [dict(one, light={k: v for k, v in glow.items() if k != 'bone'})], [one, one]):
            self.assertRaises(KeyError, F.carried_of, files, {'carried': bad})

    def test_veil_of_the_rule(self):
        """effects.veil: дымка на чёрном слое; ошибка — отказ, другой цвет — другая петля, другие слова — нет."""
        one = {'material': 'a.mat', 'rgb': [0.008, 0.018, 0.018], 'why': 'запись боя'}
        files, said = self.told([{}, {'veil': [one]}, {'veil': [dict(one, rgb=[0.01, 0.02, 0.02])]}, {'veil': [dict(one, why='…')]}])
        self.assertNotIn('veil', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (3, said[3]))
        self.assertEqual([F.veil_of(files, {}), F.veil_of(files, {'veil': [one]})], [{}, {'a.mat': (0.008, 0.018, 0.018)}])
        for bad in ({'material': 'a.mat', 'rgb': [0.01, 0.02, 0.02]}, dict(one, part=1), dict(one, rgb=[0, 0, 0]), dict(one, rgb=[0.01, 0.02]),
                    dict(one, rgb=[0.2, 0.2, 0.2]), dict(one, rgb=[-0.01, 0.02, 0.02]), dict(one, material='нет.mat')):
            self.assertRaises(KeyError, F.veil_of, files, {'veil': [bad]})

    def test_arena_place_of_the_rule(self):
        """effects.away: сколько от начала карты до арены — у названного материала; ошибка — отказ, другое число — другая петля, другие слова — нет."""
        one = {'material': 'a.mat', 'units': 8000, 'why': 'запись боя'}
        files, said = self.told([{}, {'away': [one]}, {'away': [dict(one, units=5000)]}, {'away': [dict(one, why='…')]}])
        self.assertNotIn('away', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (3, said[3]))
        self.assertEqual([F.away_of(files, {}), F.away_of(files, {'away': [one]})], [{}, {'a.mat': 8000.0}])
        for bad in ({'material': 'a.mat', 'units': 8000}, dict(one, part=1), dict(one, units=50), dict(one, units=60000), dict(one, material='нет.mat')):
            self.assertRaises(KeyError, F.away_of, files, {'away': [bad]})

    def test_shine_of_the_floor_of_the_rule(self):
        """effects.floor: во сколько раз ярче своё сияние лежащего на полу; нет записи — общая мера."""
        one = {'times': 1, 'why': 'запись боя'}
        _files, said = self.told([{}, {'floor': one}, {'floor': dict(one, times=2)}, {'floor': dict(one, why='…')}])
        self.assertNotIn('floor', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (3, said[3]))
        self.assertEqual([F.floor_of({}), F.floor_of({'floor': one})], [None, 1.0])
        for bad in ({'times': 1}, dict(one, part=1), dict(one, times=0), dict(one, times=11)):
            self.assertRaises(KeyError, F.floor_of, {'floor': bad})

    def spots(self):
        """Таблицы, где есть объект игры, снаряд с именем и три места."""
        g = tables()
        t = {'MiscObjects': [Row(Id='Метка', EffectVirtualPath='fx/метка')], 'Projectiles': [Row(Id='Луч', AOFiles=['луч.ao'], ProjectileSpeed=1000)]}
        return types.SimpleNamespace(table=lambda k: t.get(k) or g.table(k), ge=g.ge, files=types.SimpleNamespace(text=lambda p: 'x { animated_object = "fx/метка_1.ao" }'))

    PLACES = {'мишени': {'at': [[10, -20], [30, -40, 0.5], [50, -60]], 'why': 'запись боя'}}

    def test_record_with_places(self):
        """Запись с местами: объект игры, объект эффекта или снаряд; take — какие места; ошибка в полях — отказ."""
        g, one = self.spots(), {'event': 'x', 'object': 'Метка', 'places': 'мишени', 'why': '…'}
        got = F.shot_of(g, one, self.PLACES)
        self.assertEqual((got['path'], got['turns'], got['places']), ('fx/метка_1.ao', False, [[10.0, -20.0, 0.0], [30.0, -40.0, 0.5], [50.0, -60.0, 0.0]]))
        self.assertEqual(F.shot_of(g, dict(one, take=[2]), self.PLACES)['places'], [[50.0, -60.0, 0.0]])
        self.assertTrue(F.shot_of(g, dict(one, take='turn'), self.PLACES)['turns'])
        ray = {'event': 'x', 'projectile': 'Луч', 'places': 'мишени', 'ring': 9, 'turn': 20}
        self.assertEqual([F.shot_of(g, ray, self.PLACES)[k] for k in ('speed', 'ring', 'turn')], [1000.0, 9, 20])
        light = {'bone': 'хвост', 'rgb': [1, 0, 0], 'radius': 700, 'why': 'запись боя'}
        self.assertEqual(F.shot_of(g, dict(one, light=light), self.PLACES)['light'], {'bone': 'хвост', 'rgb': [1, 0, 0], 'radius': 700})
        self.assertEqual(F.shot_of(g, dict(one, size=0.35, appear=0.2), self.PLACES)['size'], 0.35)
        self.assertEqual(F.shot_of(g, dict(one, until='y', after=0.2), self.PLACES)['after'], 0.2)
        for bad in (dict(one, after=0.2), dict(ray, after=0.2), dict(one, places='нет'), dict(one, object='Нет'), dict(one, misc='Выход'), dict(one, sizes=2), dict(ray, size=2), dict(ray, projectile='Нет'), dict(one, ring=9),
                    dict(one, light=dict(light, rgbb=1)), {'event': 'x', 'projectile': 'Луч', 'places': 'мишени', 'turn': 20}):
            self.assertRaises(KeyError, F.shot_of, g, bad, self.PLACES)
        for bad in ({'at': []}, {'at': [[1, 2]]}, {'at': [[1]], 'why': '…'}, {'at': [[1, 2]], 'why': '…', 'r': 1}):
            self.assertRaises(KeyError, F.places_of, {'places': {'x': bad}})

    def played(self, what, hits, events=(), size=1.0):
        """Что settle просит поставить и куда запустить: [(файл, место, начало, отрезки или скорость, размер)]."""
        out, thing = [], types.SimpleNamespace(spans=lambda clips=None, until=None, end=None: (tuple(clips or ()), until, end), moment=lambda name, spans: 0.2)
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing),
                                     stay=lambda path, at, t, spans, turn=None, light=None, appear=None, size=1.0: out.append((path, at.tolist(), round(t, 3), spans, size)),
                                     fly=lambda row, flight, falls=True: out.append((row['AOFiles'][0], np.round(flight.p1 - flight.p0, 1).tolist(), round(flight.t0, 3), round(flight.T, 4), falls)))
        F.settle(show, what, hits, list(events), np.zeros(3), 0.0, size)
        return out

    def test_places_get_their_hits(self):
        """Каждое место — со своим опозданием; until — событие босса, after — через сколько после него; take: turn — каждому срабатыванию
        своё место."""
        g, one = self.spots(), {'event': 'x', 'object': 'Метка', 'places': 'мишени', 'until': 'y', 'end': 'fadeout'}
        got = self.played(F.shot_of(g, one, self.PLACES), [{'time': 1.0}], [{'name': 'y', 'time': 3.0}])
        self.assertEqual([r[1:4] for r in got], [([10.0, -20.0, 0.0], 1.0, ((), 2.0, 'fadeout')), ([30.0, -40.0, 0.0], 1.5, ((), 2.0, 'fadeout')), ([50.0, -60.0, 0.0], 1.0, ((), 2.0, 'fadeout'))])
        late = self.played(F.shot_of(g, dict(one, after=0.25), self.PLACES), [{'time': 1.0}], [{'name': 'y', 'time': 3.0}])
        self.assertEqual([r[3] for r in late], [((), 2.25, 'fadeout')] * 3)
        turn = F.shot_of(g, {'event': 'x', 'object': 'Метка', 'places': 'мишени', 'take': 'turn', 'then': 'взрыв.ao', 'size': 2.0}, self.PLACES)
        got = self.played(turn, [{'time': 1.0}, {'time': 2.0}])
        self.assertEqual([(r[0], r[1], r[2], r[4]) for r in got], [('fx/метка_1.ao', [10.0, -20.0, 0.0], 1.0, 2.0), ('взрыв.ao', [10.0, -20.0, 0.0], 1.2, 2.0),
                                                                    ('fx/метка_1.ao', [30.0, -40.0, 0.0], 2.5, 2.0), ('взрыв.ao', [30.0, -40.0, 0.0], 2.7, 2.0)])
        self.assertRaises(KeyError, self.played, turn, [{'time': 1.0}] * 4)
        self.assertRaises(KeyError, self.played, F.shot_of(g, one, self.PLACES), [{'time': 1.0}])

    def test_rays_and_a_bolt(self):
        """Кольцо лучей — через равные углы, на высоте события, мимо пола; без кольца снаряд летит из руки в своё место."""
        g, hand = self.spots(), {'time': 1.0, 'position': [0.0, -50.0, -100.0]}
        ray = F.shot_of(g, {'event': 'x', 'projectile': 'Луч', 'places': 'мишени', 'take': [0], 'ring': 4, 'turn': 0}, self.PLACES)
        got = self.played(ray, [hand])
        self.assertEqual([r[1] for r in got], [[0.0, -F.AWAY, 0.0], [F.AWAY, 0.0, 0.0], [0.0, F.AWAY, 0.0], [-F.AWAY, 0.0, 0.0]])
        self.assertEqual({r[4] for r in got}, {False})
        bolt = F.shot_of(g, {'event': 'x', 'projectile': 'Луч', 'places': 'мишени', 'take': [0]}, self.PLACES)
        (_file, way, t0, long, falls), = self.played(bolt, [hand], size=2.0)
        self.assertEqual((way, t0, falls), ([10.0, 80.0, 200.0], 1.0, True))
        self.assertAlmostEqual(long, math.hypot(10, 80, 200) / 1000.0, places=3)

    def shells(self):
        """Таблицы, где снаряд умения записан не в MonsterProjectileAttack: номер 11 есть в каждой, и в каждой он свой."""
        g = tables()
        t = {'ActiveSkills': [Row(Id='monster_mortar'), Row(Id='monster_projectile_spell'), Row(Id='fireball')],
             'MonsterMortar': [Row(Id=11, Projectile=1, ImpactAnimation=0), Row(Id=12, Projectile=1)], 'MonsterProjectileSpell': [Row(Id=11, Projectile=2)],
             'Projectiles': [Row(AOFiles=['шар.ao'], ProjectileSpeed=1500), Row(AOFiles=['мина.ao'], ProjectileSpeed=1000), Row(AOFiles=['искра.ao'], ProjectileSpeed=500)]}
        own = {'Бросок': (11, 2), 'Мортира': (11, 0), 'Немая': (12, 0), 'Чары': (11, 1)}
        ge = dict(g.ge, **{n: {'StatSet': 0, 'SkillID': i, 'ActiveSkill': kind} for n, (i, kind) in own.items()})
        return types.SimpleNamespace(table=lambda k: t.get(k) or g.table(k), ge=ge)

    def test_table_named_by_the_kind_of_skill(self):
        """Снаряд мортиры — в MonsterMortar, чар — в MonsterProjectileSpell, остальных, и тех, чей вид не назван, — в MonsterProjectileAttack."""
        g = self.shells()
        self.assertEqual([F.projectile_of(g, n)['AOFiles'][0] for n in ('Мортира', 'Чары', 'Бросок', 'Шар')], ['мина.ao', 'искра.ao', 'шар.ao', 'шар.ao'])

    def test_shell_into_its_place(self):
        """Снаряд умения летит в место с записи боя и оставляет там своё (ImpactAnimation) и удары по земле из land — в миг падения. Вылетает он из
        точки события в росте босса."""
        g, one = self.shells(), {'event': 'x', 'skill': 'Мортира', 'places': 'мишени', 'take': 'turn', 'land': ['Удар'], 'why': '…'}
        shot = F.shot_of(g, one, self.PLACES)
        self.assertEqual([shot[k] for k in ('speed', 'land', 'turns', 'skill')], [1000.0, ['выход.ao', 'всплеск.ao'], True, None])
        self.assertEqual(F.shot_of(g, dict(one, skill='Немая'), self.PLACES)['land'], ['всплеск.ao'])
        self.assertEqual(F.shot_of(g, {k: v for k, v in one.items() if k != 'land'}, self.PLACES)['land'], ['выход.ao'])
        fly, own, blast = self.played(shot, [{'time': 1.0, 'position': [0.0, -50.0, -100.0]}], size=3.0)
        long = math.hypot(10, 130, 300) / 1000.0
        self.assertEqual(fly, ('мина.ao', [10.0, 130.0, 300.0], 1.0, round(long, 4), True))
        self.assertEqual([r[:3] for r in (own, blast)], [('выход.ao', [10.0, -20.0, 0.0], round(1 + long, 3)), ('всплеск.ao', [10.0, -20.0, 0.0], round(1 + long, 3))])
        ring = {'event': 'x', 'skill': 'Мортира', 'places': 'мишени', 'take': [0], 'ring': 4}
        self.assertEqual(F.shot_of(g, ring, self.PLACES)['land'], [])                                     # кольцо летит мимо: на месте ничего не остаётся
        for bad in (dict(ring, land=['Удар']), dict(one, aim=100), dict(one, size=2.0), dict(one, turn=5), dict(one, projectile='Луч')):
            self.assertRaises(KeyError, F.shot_of, g, bad, self.PLACES)
        for bad in ({'event': 'x', 'projectile': 'Луч', 'places': 'мишени', 'land': ['Удар']}, {'event': 'x', 'object': 'Метка', 'places': 'мишени', 'land': ['Удар']}):
            self.assertRaises(KeyError, F.shot_of, self.spots(), bad, self.PLACES)

    def test_ring_from_one_point(self):
        """aim: все снаряды кольца вылетают из точки события, а целят в круг такого радиуса вокруг места — поэтому спереди они реже, чем сзади."""
        what = {'event': 'x', 'skill': 'Чары', 'places': 'ноги', 'ring': 4, 'turn': 0, 'aim': 100}
        got = self.played(F.shot_of(self.shells(), what, {'ноги': {'at': [[0, 0]], 'why': '…'}}), [{'time': 1.0, 'position': [0.0, -25.0, -100.0]}], size=2.0)
        side = [F.AWAY * v / math.hypot(100, 50) for v in (100, 50)]
        np.testing.assert_allclose([r[1] for r in got], [[0, -F.AWAY, 0], [side[0], side[1], 0], [0, F.AWAY, 0], [-side[0], side[1], 0]], atol=0.06)
        self.assertEqual({r[4] for r in got}, {False})

    def test_object_the_boss_carries(self):
        """Объект при боссе идёт до конца движения; Stretch растягивает его анимацию ровно на это время."""
        got = []
        thing = types.SimpleNamespace(spans=lambda clips=None, until=None: [(clips[0], 0.0, 1.0 if until is None else until)])
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing), play=lambda path, place, t, spans, size, pace, ember=None: got.append((path, place(0)[0].tolist(), t, spans, size, round(pace, 3), *[ember] * bool(ember))))
        e = {'filename': 'лавка.ao', 'animation': 'onact', 'time': 0.5, 'end_time': 4.5, 'offset': {'translation': [0.0, -50.0, 0.0]}}
        F.carry(show, e, lambda t: np.array([1.0, 0.0, 0.0]), 0.5, 4.5, 2.0)
        F.carry(show, dict(e, speed_type='Stretch'), lambda t: np.zeros(3), 0.5, 4.5, 1.0)
        self.assertEqual(got[0], ('лавка.ao', [1.0, -100.0, 0.0], 0.5, [('onact', 0.0, 1.0)], 2.0, 1.0))
        self.assertEqual(got[1][5], 0.25)
        F.carry(show, e, lambda t: np.array([1.0, 0.0, 0.0]), 0.5, 4.5, 2.0, by=[3.0, -10.0], light={'rgb': 'свет'})
        self.assertEqual(got[2][1], [7.0, -120.0, 0.0])
        self.assertEqual((len(got[0]), got[2][6]), (6, {'rgb': 'свет'}))
        self.assertRaises(ValueError, F.carry, show, dict(e, **{'from': {'parent_bone': 'hand'}}), lambda t: np.zeros(3), 0.5, 4.5, 1.0)

    def test_object_dropped_from_a_bone(self):
        """Объект без конца на кости — пыль из-под ладони — остаётся там, где кость была в этот миг: босс уходит, а пыль стоит. Смещение —
        в осях кости, масштаб — свой."""
        got = []
        thing = types.SimpleNamespace(spans=lambda clips=None, until=None: [(clips and clips[0], 0.0, 1.0)])
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing), play=lambda path, place, t, spans, size, pace, ember=None: got.append((np.round(place(9.0)[0], 6).tolist(), t, spans, size, pace)))
        W = np.eye(4)
        W[:3, :3], W[3, :3] = [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]], [100.0, 0.0, -30.0]      # ось x кости смотрит вдоль y
        e = {'filename': 'шаг.ao', 'time': 0.5, 'from': {'parent_bone': 'ладонь'}, 'offset': {'translation': [50.0, 0.0, 0.0], 'scale': [1.5, 1.5, 1.5]}}
        F.carry(show, e, lambda t: np.array([0.0, -10.0 * t, 0.0]), 0.5, 4.5, 2.0, lambda bone, t: W)
        self.assertEqual(got, [([200.0, 95.0, -60.0], 0.5, [(None, 0.0, 1.0)], 3.0, 1.0)])
        for bad in (dict(e, offset={'scale': [1.0, 2.0, 1.0]}), dict(e, offset={'rotation': [0, 0, 0, 1]}), dict(e, end_time=2.0)):
            self.assertRaises(ValueError, F.carry, show, bad, lambda t: np.zeros(3), 0.5, 4.5, 1.0, lambda bone, t: W)

    WAYS = {'путь': [[[0.0, 10.0, -100.0, 0.0], [1.0, 10.0, -300.0, 40.0]], [[0.5, -10.0, -100.0, 0.0], [1.5, -10.0, -300.0, 0.0]]], 'в точку': [[[0.0, 5.0, 5.0, 0.0], [2.0, 5.0, 5.0, 0.0]]]}
    BEAMS = {'MiscBeams': [Row(Id='Луч', MiscAnimated=0)], 'MiscAnimated': [Row(Id='Луч', AOFile='луч.ao'), Row(Id='Искры', AOFile='искры.ao')]}

    def beams(self):
        have = {'искры.ao', 'сам.ao'}
        return types.SimpleNamespace(table=lambda k: self.BEAMS[k], files=types.SimpleNamespace(text=lambda p: {x: '…' for x in have}[p]))

    def test_record_of_a_beam(self):
        """Луч тянется от места, пути или кости к другому; одна цель годится всем; предмет едет своим путём. Лишнее поле, неизвестное имя,
        файл, которого нет, — отказ."""
        g, groups = self.beams(), {'пасть 1', 'пасть 2'}
        spots = {'стена': {'at': [[0, -900], [50, -900, 0.24]], 'high': 120, 'why': '…'}}
        read = lambda what: F.shot_of(g, what, spots, self.WAYS, groups)
        got = read({'event': 'x', 'beam': 'Луч', 'from': 'стена', 'to': 'пасть 1', 'clips': ['start'], 'until': 'blast', 'after': 0.24, 'end': 'end', 'why': '…'})
        self.assertEqual((got['path'], got['until'], got['after'], got['end']), ('луч.ao', 'blast', 0.24, 'end'))
        self.assertEqual(got['rays'], [[['место', 0.0, -900.0, 0.0, 120.0], ['кость', 'пасть 1']], [['место', 50.0, -900.0, 0.24, 120.0], ['кость', 'пасть 1']]])
        pair = read({'at': 1.6, 'beam': 'Луч', 'from': ['пасть 1', 'пасть 2'], 'to': 'путь', 'long': 0.9})
        self.assertEqual([r[0][1] for r in pair['rays']], ['пасть 1', 'пасть 2'])
        self.assertEqual([r[1][1] for r in pair['rays']], self.WAYS['путь'])
        self.assertEqual((pair['at'], pair['long'], pair['event']), (1.6, 0.9, None))
        self.assertEqual(read({'event': 'x', 'misc': 'Искры', 'way': 'путь'})['ways'], self.WAYS['путь'])
        self.assertEqual(read({'event': 'x', 'ao': 'сам.ao', 'way': 'путь', 'size': 0.5})['path'], 'сам.ao')
        self.assertEqual(read({'event': 'x', 'ao': 'сам.ao', 'places': 'стена'})['path'], 'сам.ao')
        beam = {'event': 'x', 'beam': 'Луч', 'from': 'пасть 1', 'to': 'стена'}
        for bad in (beam, dict(beam, to='в точку', beam='Нет'), dict(beam, to='нет'), dict(beam, to='в точку', size=2), dict(beam, to='в точку', after=1), dict(beam, to='в точку', until='y', long=1),
                    dict(beam, to='в точку', way='путь'), {'event': 'x', 'beam': 'Луч', 'to': 'путь'}, {'event': 'x', 'way': 'путь'}, {'event': 'x', 'ao': 'нет.ao', 'way': 'путь'},
                    {'event': 'x', 'ao': 'сам.ao', 'misc': 'Искры', 'way': 'путь'}):
            self.assertRaises(KeyError, read, bad)
        self.assertEqual(F.ways_of({'ways': {'w': {'at': [[[0, 1, 2, 3], [1, 1, 2, 3]]], 'why': '…'}}}), {'w': [[[0.0, 1.0, 2.0, 3.0], [1.0, 1.0, 2.0, 3.0]]]})
        for bad in ({'at': []}, {'at': [[[0, 1, 2, 3]]], 'why': '…'}, {'at': [[[1, 0, 0, 0], [0, 0, 0, 0]]], 'why': '…'}, {'at': [[[0, 0, 0], [1, 0, 0]]], 'why': '…'}, {'at': [[[0, 1, 2, 3], [1, 1, 2, 3]]], 'why': ''}):
            self.assertRaises(KeyError, F.ways_of, {'ways': {'w': bad}})

    def pulled(self, what, hits, events=(), blade=None):
        """Что stretch просит нарисовать: [(файл, начало, отрезки, концы луча или место предмета в мгновения t, t + 0.5)]."""
        out, self.lit, thing = [], [], types.SimpleNamespace(spans=lambda clips=None, until=None, end=None: (tuple(clips or ()), None if until is None else round(until, 3), end))
        at = lambda f, t: [np.round(f(x), 3).tolist() for x in (t, t + 0.5)]
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing), ray=lambda path, a, b, t, spans, light: (self.lit.append(light), out.append((path, round(t, 3), spans, at(a, t), at(b, t)))),
                                     play=lambda path, place, t, spans, size, ember: (self.lit.append(ember), out.append((path, round(t, 3), spans, at(lambda x: place(x)[0], t), size))))
        F.stretch(show, what, hits, list(events), np.array([1.0, 0.0, 0.0]), 10.0, blade)
        return out

    def test_beams_follow_their_ends(self):
        """Концы луча идут сами: кость — за боссом, путь — по своим часам от события, место — на своей высоте. Длится, сколько назвало правило,
        до события или пока не кончится путь; опоздание места сдвигает начало, но не конец."""
        g, spots = self.beams(), {'стена': {'at': [[0, -900, 0.25]], 'high': 120, 'why': '…'}}
        read = lambda what: F.shot_of(g, what, spots, self.WAYS, {'пасть 1'})
        blade = lambda group, t: np.array([[0.0, 0.0, 0.0], [t, 0.0, -5.0]])                # луч выходит из последней кости группы
        (path, t, spans, a, b), second = self.pulled(read({'event': 'x', 'beam': 'Луч', 'from': 'пасть 1', 'to': 'путь'} | {'from': ['пасть 1', 'пасть 1']}), [{'time': 2.0}], blade=blade)
        self.assertEqual((path, t, spans), ('луч.ao', 12.0, ((), 1.0, None)))
        self.assertEqual((a, b), ([[12.0, 0.0, -5.0], [12.5, 0.0, -5.0]], [[11.0, -100.0, 0.0], [11.0, -200.0, -20.0]]))
        self.assertEqual((second[1], second[2]), (12.5, ((), 1.0, None)))                                             # второй путь начинается на полсекунды позже
        (_p, t, spans, a, _b), = self.pulled(read({'event': 'x', 'beam': 'Луч', 'from': 'стена', 'to': 'пасть 1', 'clips': ['start'], 'until': 'blast', 'after': 0.1, 'end': 'end'}),
                                             [{'time': 1.0}], [{'name': 'blast', 'time': 2.0}], blade)
        self.assertEqual((t, spans, a[0]), (11.25, (('start',), 0.85, 'end'), [1.0, -900.0, -120.0]))
        (path, t, spans, at, size), _other = self.pulled(read({'event': 'x', 'misc': 'Искры', 'way': 'путь', 'long': 3.0, 'size': 0.5}), [{'time': 0.0}])
        self.assertEqual((path, t, spans, at, size), ('искры.ao', 10.0, ((), 3.0, None), [[11.0, -100.0, 0.0], [11.0, -200.0, -20.0]], 0.5))
        self.assertRaises(KeyError, self.pulled, read({'event': 'x', 'beam': 'Луч', 'from': 'пасть 1', 'to': 'в точку', 'until': 'нет'}), [{'time': 1.0}], [], blade)

    def test_a_beam_is_stretched_whole(self):
        """Игра растягивает луч целиком, с костями и сеткой: и короткий, и длинный кончается ровно у цели и не заходит за своё начало. Длина
        в файле — до дальней кости или точки сетки; у кого её не видно — отказ."""
        at = lambda y: np.array([[1.0, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [3.0, y, 5.0, 1]])
        th, mesh = F.Thing.__new__(F.Thing), {'pos': np.array([[2.0, 0.0, 1.0], [2.0, -290.0, 1.0], [2.0, -310.0, 1.0], [2.0, -600.0, 1.0]])}
        th.path, th.far, th.bones, th.kit = 'луч.ao', None, {'начало': at(0.0), 'кольцо': at(-35.0), 'конец': at(-600.0)}, types.SimpleNamespace(dress=lambda p: [])
        self.assertEqual(th.long, 600.0)
        for reach in (111.0, 600.0, 1200.0):
            pose = th._pulled(th.bones, reach)
            self.assertEqual([round(float(W[3, 1]), 6) for W in pose.values()], [0.0, round(-35 * reach / 600, 6), -reach])
            self.assertEqual({(float(W[3, 0]), float(W[3, 2])) for W in pose.values()}, {(3.0, 5.0)})      # поперёк не меняется
            who, half = np.array([[0], [0], [2], [2]]), np.ones((4, 1))
            y = F.boss_model.skin(mesh['pos'], who, half, list(th.bones.values()), list(pose.values()))[:, 1]
            np.testing.assert_allclose(y, mesh['pos'][:, 1] * reach / 600, atol=1e-6)
        th.far, th.kit = None, types.SimpleNamespace(dress=lambda p: [({'pos': mesh['pos'] * 1.5}, 'м')])
        self.assertEqual(th.long, 900.0)
        show = F.Show(types.SimpleNamespace(thing=lambda p: types.SimpleNamespace(long=35.0)))
        self.assertRaises(ValueError, show.ray, 'луч.ao', lambda t: np.zeros(3), lambda t: np.ones(3), 0.0, [('idle', 0.0, 1.0)])

    def test_light_of_a_beam(self):
        """Поле light: луч светит по всей длине, предмет — от своей кости, up — выше неё; line — ломаная силы. Чего поле не знает — отказ."""
        g = self.beams()
        read = lambda what: F.shot_of(g, dict({'event': 'x'}, **what), {}, self.WAYS, {'пасть 1'})
        light = {'rgb': [4, 8, 40], 'radius': 200, 'why': 'запись боя'}
        beam, sparks = {'beam': 'Луч', 'from': 'пасть 1', 'to': 'в точку', 'light': light}, {'misc': 'Искры', 'way': 'путь', 'light': dict(light, bone='искра', up=60, line=[[0, 0], [1, 1]])}
        blade = lambda group, t: np.array([[0.0, 0.0, -100.0]])
        self.pulled(read(beam), [{'time': 0.0}], blade=blade)
        self.assertEqual(self.lit, [{'rgb': [4, 8, 40], 'radius': 200}])
        self.pulled(read(sparks), [{'time': 0.0}])
        self.assertEqual(self.lit, [{'bone': 'искра', 'rgb': [4, 8, 40], 'radius': 200, 'up': 60, 'line': [[0, 0], [1, 1]]}] * 2)
        for bad in (dict(light, bone='искра'), dict(light, up=5), dict(light, radius=0), dict(light, rgb=[1, 2]), dict(light, line=[[0, 1]]), dict(light, line=[[1, 0], [0, 1]]), {'rgb': [1, 1, 1], 'radius': 5}):
            self.assertRaises(KeyError, read, dict(beam, light=bad))
        self.assertRaises(KeyError, read, dict(sparks, light=light))                                                 # предмету нужна кость

    def test_light_of_the_rule(self):
        """effects.shade: доля света съёмки для материала; ошибка в записи — отказ, другое число — другая петля."""
        one = {'material': 'a.mat', 'part': 0.3, 'why': 'запись боя'}
        files, said = self.told([{}, {'shade': [one]}, {'shade': [dict(one, part=0.4)]}, {'shade': [dict(one, why='…')]}])
        self.assertNotIn('shade', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (3, said[3]))
        self.assertEqual([F.shade_of(files, {}), F.shade_of(files, {'shade': [one]})], [{}, {'a.mat': 0.3}])
        for bad in (dict(one, graph=''), dict(one, part=1.0), dict(one, part=0), dict(one, material='нет.mat'), dict(one, gloss=1.0), dict(one, gloss=-0.1)):
            self.assertRaises(KeyError, F.shade_of, files, {'shade': [bad]})

    def test_shine_of_the_rule(self):
        """gloss записи effects.shade: доля блика; без неё отпечаток прежний, другое число — другая петля."""
        one = {'material': 'a.mat', 'part': 0.3, 'why': 'запись боя'}
        files, said = self.told([{'shade': [one]}, {'shade': [dict(one, gloss=0.2)]}, {'shade': [dict(one, gloss=0)]}])
        self.assertNotIn('matt', json.loads(said[0]))
        self.assertEqual(len(set(said)), 3)
        self.assertEqual([F.matt_of({}), F.matt_of({'shade': [one]}), F.matt_of({'shade': [dict(one, gloss=0.2)]})], [{}, {}, {'a.mat': 0.2}])
        self.assertEqual(F.shade_of(files, {'shade': [dict(one, gloss=0.2)]}), {'a.mat': 0.3})

    def test_groups_written_in_the_mesh(self):
        """Группы костей, которых в .ao нет, — из сетки, но только с recipe 3: снятые раньше связки остаются как есть. Группа из .ao важнее."""
        body, real = types.SimpleNamespace(groups={'grp_head': ['своя']}), {'grp_head': ['head'], 'grp_l_palm': ['L_wrist']}
        with mock.patch.object(bc, 'skin_groups', lambda files, ao: dict(real)):
            got = [F.groups_in(None, body, own, {'AOFiles': ['босс.ao']}) for own in ({}, {'recipe': 2}, {'recipe': 3})]
        self.assertEqual(got, [body.groups, body.groups, {'grp_head': ['своя'], 'grp_l_palm': ['L_wrist']}])

    def test_bones_of_a_missing_group(self):
        """effects.groups: кости группы, которую событие называет, а в файлах босса её нет. Есть в файлах, нет такой кости, пусто, лишнее
        поле — отказ; нет записи — петля прежняя, другие слова кадров не меняют."""
        one = {'group': 'grp_arm', 'bones': ['elbow', 'wrist'], 'why': 'запись боя'}
        _files, said = self.told([{}, {'groups': [one]}, {'groups': [dict(one, bones=['elbow'])]}, {'groups': [dict(one, why='…')]}])
        self.assertNotIn('groups', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (3, said[3]))
        known, bones = {'grp_head': ['head']}, ['head', 'elbow', 'wrist']
        self.assertEqual([F.groups_of({}, known, bones), F.groups_of({'groups': [one]}, known, bones)], [{}, {'grp_arm': ['elbow', 'wrist']}])
        for bad in (dict(one, group='grp_head'), dict(one, bones=['elbow', 'нет']), dict(one, bones=[]), dict(one, part=1), {'group': 'grp_arm', 'bones': ['elbow']}):
            self.assertRaises(KeyError, F.groups_of, {'groups': [bad]}, known, bones)

    def test_dust_of_the_rule(self):
        """effects.dust: во сколько раз пыль ярче обычной; нет записи — петля прежняя, ошибка — отказ, другие слова кадров не меняют."""
        one = {'times': 4, 'why': 'запись боя'}
        _files, said = self.told([{}, {'dust': one}, {'dust': dict(one, times=5)}, {'dust': dict(one, why='…')}])
        self.assertNotIn('dust', json.loads(said[0]))
        self.assertEqual((len(set(said)), said[1]), (3, said[3]))
        self.assertEqual([F.dust_times({}), F.dust_times({'dust': one})], [1.0, 4.0])
        for bad in ({'times': 4}, dict(one, part=1), dict(one, times=0), dict(one, times=11)):
            self.assertRaises(KeyError, F.dust_times, {'dust': bad})

    def test_dark_lamps_of_the_rule(self):
        """effects.dark: запись без пояснения или с лишним полем — отказ; погашенный источник — другая петля, другие слова — нет."""
        one = {'bone': 'head', 'why': 'запись боя'}
        self.assertEqual([F.dark_of({}), F.dark_of({'dark': [one]})], [set(), {'head'}])
        for bad in ({'bone': 'head'}, dict(one, part=0), dict(one, bone='')):
            self.assertRaises(KeyError, F.dark_of, {'dark': [bad]})
        plan, loop, body = {'variety': {'_index': 5}}, {'seq': [('bite', 1)]}, types.SimpleNamespace(groups={}, span=lambda c: (c, 0, 1))
        hits = {'hits': {'bite': [{'event': 'vomit', 'skill': 'Шар'}]}}
        said = [bc.canon(F.facts(tables(), plan, loop, body, {'effects': dict(hits, **more)})) for more in ({}, {'dark': [one]}, {'dark': [dict(one, why='…')]})]
        self.assertNotIn('dark', json.loads(said[0]))
        self.assertNotEqual(said[0], said[1])
        self.assertEqual(said[1], said[2])

    def test_lines_of_the_animation(self):
        """Величина анимации по времени: у Custom свои наклоны слева и справа, дальше последней точки она держится."""
        line = F.line_of('3 0 0 Linear 1 2 Linear 2 2 Linear')
        self.assertEqual([line(x) for x in (-1.0, 0.5, 1.0, 9.0)], [0.0, 1.0, 2.0, 2.0])
        soft = F.line_of('2 0 0 Custom 0 1 1 1 Custom 1 0')
        self.assertAlmostEqual(soft(0.25), 0.25)
        self.assertLess(F.line_of('2 0 0 Smooth 1 1 Smooth')(0.1), 0.05)

    def test_body_must_be_the_one_in_the_frames(self):
        """Свечение берёт точки тела до костей; если части тела не те, что в снимке, — отказ, а не свет мимо глаз."""
        part = {'texture': 't.dds', 'from': 'x.sm', 'raw': np.arange(15.0).reshape(5, 3), 'faces': np.array([[0, 1, 3]])}
        reader = types.SimpleNamespace(parts_of=lambda *a, **k: [part], sm_info=lambda sm: (None, [('тело.mat', 1)], None), colour_texture=lambda mat: 't.dds')
        kit, body = types.SimpleNamespace(reader=reader, lib=types.SimpleNamespace(recipe=1)), types.SimpleNamespace(groups={}, span=lambda c: (c, 0, 1))
        plan = {'variety': {'AOFiles': ['x.ao']}, 'skin': None}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(bc, 'extras', lambda plan, loop: []):
            def got(points):
                np.savez(Path(d) / 'anim.npz', frames=np.zeros((2, points, 3)), faces=np.array([[0, 1, 2]]), mats=np.array([0]), uv=np.zeros((points, 2)))
                return F.skins_on(kit, plan, body, {'seq': [('bite', 1)]}, types.SimpleNamespace(folder=Path(d)))
            (who, mesh, mat), = got(3)
            self.assertEqual((who.tolist(), mat), ([0, 1, 2], 'тело.mat'))
            np.testing.assert_array_equal(mesh['raw'], part['raw'][[0, 1, 3]])
            self.assertRaises(ValueError, got, 4)

    def test_packs(self):
        """Добавка к материалу тела — из RenderPasses; метку «нельзя заблокировать» рисует сама съёмка."""
        text = 'version 1\nRenderPasses {\n"passes": [{"type": "Append", "filename": "свет.mat"}, {"type": "Replace", "filename": "x.mat"}]\n}\n'
        files = types.SimpleNamespace(text=lambda p: text)
        self.assertEqual(F.packs_of(files, 'fx/glow.epk'), [('свет.mat', False)])
        self.assertEqual(F.packs_of(files, 'fx/Unblockable.epk'), [])
        for main, over in ((True, False), (False, True)):          # отдельный проход — тело ещё раз поверх себя
            text = 'RenderPasses {\n"passes": [{"type": "Append", "is_main": %s, "filename": "волна.mat"}]\n}\n' % str(main).lower()
            self.assertEqual(F.packs_of(files, 'fx/pulse.epk'), [('волна.mat', over)])
        text = 'RenderPasses {\n"passes": [{"type": "StandAlone", "filename": "тень.mat"}]\n}\n'
        self.assertEqual(F.packs_of(files, 'fx/тень.epk'), [('тень.mat', D.ALONE)])          # тоже поверх, но одним своим материалом


    SCENE = """actions {
    on_spawned_alive = { AddEffectPack( 'fx/плащ.epk', 1 ); }
    create_state_appear_1 = { if( x ) { AddEffectPack( 'fx/голова.epk', 0 ); } Call( Надеть ); }
    Надеть = { AddEffectPack( 'fx/тело.epk', 0 ); }
    create_state_die_1 = { AddEffectPack( 'fx/смерть.epk', 0 ); }
}"""

    def test_what_he_wears_all_fight(self):
        """effects.worn: true — что сценарий включает живому, имя — что в состоянии с этим именем, и в функции, которую оно зовёт; ничего — отказ."""
        texts = {'монстр.ot': self.SCENE, 'fx/плащ.epk': 'AttachedObject "root" "ao/плащ.ao"\n', 'fx/голова.epk': '\tAttachedObject "head" "ao/голова.ao"\n',
                 'fx/тело.epk': 'ParticleEffect "*grp_*" "pet/тело.pet"\n'}
        files, kind = types.SimpleNamespace(text=texts.__getitem__), {'BaseMonsterTypeIndex': 'монстр'}
        self.assertEqual(F.base_packs(files, kind, True), ['fx/плащ.epk'])
        self.assertEqual(F.base_packs(files, kind, 'appear'), ['fx/голова.epk', 'fx/тело.epk'])
        self.assertEqual((F.worn_of(files, kind), F.worn_of(files, kind, 'appear')), ([('root', 'ao/плащ.ao')], [('head', 'ao/голова.ao')]))
        self.assertRaises(KeyError, F.base_packs, files, kind, 'спит')

    def test_strewn_over_the_body(self):
        """Частицы добавки — у каждой группы костей, чьё имя подходит; с limit — у стольких наугад, и при повторе у тех же. Вспышку метки рисует съёмка."""
        text = 'version 1\nParticleEffect "*grp_*" "искры.pet"\nTrailEffect "grp_a, grp_b" "след.trl"\nParticleEffect "grp_*" "молния.pet" "limit" 1 2\n'
        files, groups = types.SimpleNamespace(text=lambda p: text), {k: [] for k in ('grp_a', 'grp_b', 'up_grp_c', 'лезвие')}
        got = F.strewn_of(files, 'fx/тело.epk', groups, 5)
        self.assertEqual([g for f, g in got if f == 'искры.pet'], ['grp_a', 'grp_b', 'up_grp_c'])
        self.assertEqual([g for f, g in got if f == 'след.trl'], ['grp_a', 'grp_b'])
        counts = {len([1 for f, _g in F.strewn_of(files, 'fx/тело.epk', groups, seed) if f == 'молния.pet']) for seed in range(20)}
        self.assertLessEqual(counts, {1, 2})
        self.assertEqual(got, F.strewn_of(files, 'fx/тело.epk', groups, 5))
        self.assertEqual(F.strewn_of(files, 'fx/Unblockable.epk', groups), [])

    def test_trails_of_held_things(self):
        """Постоянный след вещи (continuous_effect) идёт за точками её сетки; нет таких точек — он назван среди пропущенного."""
        kit = types.SimpleNamespace(files=types.SimpleNamespace(get=lambda p: p), reader=types.SimpleNamespace(ao_info=lambda ao: {'fixed': 'коса.fmt'}), lib=types.SimpleNamespace(skipped={}))
        text = 'TrailsEffects\n{\n\tcontinuous_effect = "blade след.trl"\n\tcontinuous_effect = "hilt дым.trl"\n}\n'
        with mock.patch.object(bc, 'ao_chain', lambda files, ao: [text]), mock.patch.object(F.boss_model, 'fmt_groups', lambda data, path: {'blade': np.eye(3)}):
            (bone, points, file), = F.trailing_of(kit, [('R_hand', 'коса.ao')])
        self.assertEqual((bone, points.tolist(), file), ('R_hand', np.eye(3).tolist(), 'след.trl'))
        self.assertEqual(len(kit.lib.skipped), 1)

    def test_round_of_the_loop(self):
        """Петля идёт по кругу: до её начала — конец прошлого круга, после конца — начало следующего, и путь за круг у них свой."""
        roots = np.array([[0.0, -10.0 * k, 0.0] for k in range(30)])
        scene = types.SimpleNamespace(fps=30, cut=False)
        sk = {'bones': [{'name': 'root'}]}
        with mock.patch.object(F.boss_model, 'world', lambda sk, t: [np.diag([1.0, 1.0, 1.0, 1.0 + t])]):
            at = F.round_of(scene, roots, [(0.0, 'бег')], lambda s0, clip, t: (sk, (sk, t)), 1.0)
            order, W, spot = at(0.5)
            self.assertEqual((order, round(float(W[0][3, 3]), 6)), ({'root': 0}, 1.5))
            np.testing.assert_allclose(spot, [0.0, -150.0, 0.0], atol=1e-9)
            np.testing.assert_allclose(at(-0.5)[2], [0.0, 150.0, 0.0], atol=1e-9)
            np.testing.assert_allclose(at(1.5)[2], [0.0, -450.0, 0.0], atol=1e-9)
            self.assertAlmostEqual(float(at(-0.25)[1][0][3, 3]), 1.75)

    def test_material_of_a_thing_in_hand(self):
        """Неподвижная вещь (коса) светит своим материалом; у связок, снятых раньше, её в свечении тела не было."""
        part = {'texture': 'к.dds', 'from': 'коса.fmt', 'mat': 'коса.mat', 'raw': np.arange(9.0).reshape(3, 3), 'faces': np.array([[0, 1, 2]])}
        reader = types.SimpleNamespace(parts_of=lambda *a, **k: [part], sm_info=lambda sm: (None, [], None), colour_texture=lambda mat: 'к.dds')
        body, plan = types.SimpleNamespace(groups={}, span=lambda c: (c, 0, 1)), {'variety': {'AOFiles': ['x.ao']}, 'skin': None}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(bc, 'extras', lambda plan, loop: []):
            np.savez(Path(d) / 'anim.npz', frames=np.zeros((2, 3, 3)), faces=np.array([[0, 1, 2]]), mats=np.array([0]), uv=np.zeros((3, 2)))
            for recipe, want in ((2, []), (3, ['коса.mat'])):
                kit = types.SimpleNamespace(reader=reader, lib=types.SimpleNamespace(recipe=recipe))
                self.assertEqual([mat for _who, _mesh, mat in F.skins_on(kit, plan, body, {'seq': [('bite', 1)]}, types.SimpleNamespace(folder=Path(d)))], want)


class Dots:
    """Испускатель для проверки снимков: на каждом кадре — его время, с пятого шага пусто."""

    def __init__(self, start=0.0):
        self.start, self.now, self.done = start, 0.0, False

    def advance(self, t):
        self.now = t
        self.done = t > 0.3

    def snapshot(self):
        return {'time': self.now} if self.now < 0.15 else None


class PaintTest(unittest.TestCase):
    def test_snapshots_on_disk(self):
        """Снимки частиц в файлах — те же, что в памяти: считают одни процессы, рисуют другие. Счёт знает камеру петли."""
        e = Dots()
        show = types.SimpleNamespace(sources=lambda fps: [(e, 2)], worn=set())
        scene = types.SimpleNamespace(fps=30.0, count=20, camera=lambda i: 'камера кадра %d' % i)
        plain = F.Shots(show, scene)
        self.assertEqual(e.camera, 'камера кадра 0')
        want = [plain.get(e, k) for k in range(8)]
        self.assertEqual(want[0], {'time': 2 / 30.0})
        self.assertIsNone(want[5])
        with tempfile.TemporaryDirectory() as d:
            disk = F.Shots(show, scene, Path(d) / 'sim')
            disk.write(0)
            self.assertEqual([disk.get(e, k) for k in range(8)], want)

    def test_born_but_not_shown_yet(self):
        """Частицы видны со второго кадра игры после рождения (по записи боя): на кадре петли в самый миг удара их ещё нет."""
        scene, got = types.SimpleNamespace(fps=30.0, count=20, camera=lambda i: None), {}
        for start, first in ((0.0, 0), (0.01, 1), (0.04, 2), (0.05, 2)):
            e = Dots(start)
            shots = F.Shots(types.SimpleNamespace(sources=lambda fps, e=e, first=first: [(e, first)], worn=set()), scene)
            got[start] = [shots.get(e, k) is not None for k in range(2)]
        self.assertEqual(got, {0.0: [False, True], 0.01: [False, True], 0.04: [True, True], 0.05: [False, True]})

    def test_splash_starts_at_the_nearest_frame(self):
        """Всплеск считается от своего нуля и ложится на кадры целиком: recipe 1 начинает его со следующего кадра, 2 — с ближайшего."""
        lib = types.SimpleNamespace(recipe=1)
        show = F.Show(types.SimpleNamespace(lib=lib))
        starts = [16.02 / 30, 21.3 / 30, 25.05 / 30, 25.5 / 30, 1.0]
        self.assertEqual([show.frame(t, 30.0) for t in starts], [17, 22, 26, 26, 30])
        lib.recipe = 2
        self.assertEqual([show.frame(t, 30.0) for t in starts], [16, 21, 25, 26, 30])
        show.items = [('всплеск', 16.02 / 30, (types.SimpleNamespace(ems=['искры']), None))]
        scene, asked = types.SimpleNamespace(count=30, fps=30.0), []
        shots = types.SimpleNamespace(get=lambda e, k: asked.append(k))
        for i in (15, 16, 17):
            F.todo(show, scene, i, shots)
        self.assertEqual(asked, [0, 1])

    def test_leftovers_fade(self):
        """То, что осталось от удара, видно в начале следующего круга и гаснет."""
        show = types.SimpleNamespace(worn=set(), items=[('сетка', 0.5, (['лужа'], lambda t: {'fade': 1.0, 't': t}))])
        scene = types.SimpleNamespace(count=30, fps=30.0)
        fades = [[x[3] for x in F.todo(show, scene, i, None)] for i in range(30)]
        self.assertEqual(fades[0], [1.0])                                       # прошлый круг
        self.assertEqual(fades[14], [mock.ANY])
        self.assertLess(fades[14][0], 0.15)
        self.assertEqual(fades[15], [1.0])                                      # этот круг
        self.assertEqual(fades[29], [1.0])
        self.assertTrue(all(a >= b for a, b in zip([f[0] for f in fades[:15]], [f[0] for f in fades[1:15]])))

    def test_ready_frames_are_kept(self):
        """Готовые кадры прежнего запуска не рисуются снова, пока те же разбор петли, кадры тела и код."""
        calls = []

        def step(task):
            calls.append(task)
            what, _key, _n = task
            return ((1, 2, ['сказано']) if what == 'size' else None), {'граф: узел': 1}, {'a.pet': 'отпечаток'}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(F, '_step', step), \
                mock.patch.object(bc, 'frames_stamp', lambda folder, cam: 'кадры'):
            job = types.SimpleNamespace(work=d, files=object())
            (Path(d) / 'петля').mkdir()
            got = F.paint(job, ['петля'], log=lambda s: None, plans={'петля': 'разбор'})
            self.assertEqual([t[0] for t in calls], ['size', 'count', 'draw', 'draw'])
            self.assertEqual((got['петля']['said'], got['петля']['skipped'], got['петля']['files']), (['сказано'], {'граф: узел': 1}, {'a.pet': 'отпечаток'}))
            calls.clear()
            self.assertEqual(F.paint(job, ['петля'], log=lambda s: None, plans={'петля': 'разбор'}), got)
            self.assertEqual(calls, [])
            F.paint(job, ['петля'], log=lambda s: None, plans={'петля': 'другой разбор'})
            self.assertEqual(len(calls), 4)
            calls.clear()
            with mock.patch.object(bc, 'frames_stamp', lambda folder, cam: 'другие кадры'):
                F.paint(job, ['петля'], log=lambda s: None, plans={'петля': 'другой разбор'})
            self.assertEqual(len(calls), 4)

    def test_comments_do_not_redraw(self):
        """Правка комментария или пояснения готовых кадров не касается, правка самого кода — касается."""
        one = '"""Файл."""\nimport math\n\n\ndef f(x):\n    """Пояснение."""\n    return x + 1\n'
        other = '# шапка\n"""Другое."""\nimport math\n\n\ndef f(x):\n    return x + 1      # прибавка\n'
        self.assertEqual(F.meaning(one), F.meaning(other))
        self.assertNotEqual(F.meaning(one), F.meaning(one.replace('+ 1', '+ 2')))
        for n in F.CODE:
            self.assertGreater(len(F.meaning((Path(F.__file__).parent / n).read_text(encoding='utf-8'))), 10000, n)


class SignTest(unittest.TestCase):
    """Что монстр ставит на землю по событиям анимаций (.ot) и чем кончается подкоп."""

    def test_plays(self):
        text = {'M/a.ot': 'extends "M/base"\n{ on_event_contact_for_emerge_01 = { PlayEffect(\'x.ao\', 1); PlayEffect( \'y.ao\' ) } }',
                'M/base.ot': 'extends "nothing"\non_event_pulse = {PlayEffect(\'z.ao\')}'}
        def read(p):
            return text[p]
        got = bc.plays_of(types.SimpleNamespace(text=read), {'BaseMonsterTypeIndex': 'M/a'})
        self.assertEqual(got, {('pulse', None): ['z.ao'], ('contact', 'emerge_01'): ['x.ao', 'y.ao']})
        self.assertEqual(bc.plays_of(types.SimpleNamespace(text=read), {}), {})

    def test_dive_ends_at_the_sign(self):
        """Знак на земле стоит там, где тело выйдет: к нему оно уже доехало. Знак в самом начале пути — не выход."""
        self.assertEqual(bc.arrive([(1.0, 3.0)], [1.1, 1.5, 2.0]), [(1.0, 1.5)])
        self.assertEqual(bc.arrive([(1.0, 3.0)], [0.5, 3.5]), [(1.0, 3.0)])

    def test_signs(self):
        body = types.SimpleNamespace(events=lambda clip: [{'name': 'pulse', 'time': 0.3}, {'name': 'contact', 'time': 0.9}], span=lambda clip: ('submerge_01', 0, 1))
        self.assertEqual(bc.signs_of({'signs': {'submerge_01': ['pulse']}}, [(2.0, 'submerge_01'), (4.0, bc.UNDER)], body), [2.3])


class JobTest(unittest.TestCase):
    def test_helper_has_its_own_body_and_rule(self):
        """Помощник босса: разбор, тело и правило — его, хотя разбирают всю связку по её правилу."""
        rules = {'effects': {'recipe': 1}, 'share': 90, 'helpers': {'tail': {'monster': 'M/Tail', 'effects': {'recipe': 3}}}}
        plans, seen = {'who': 'boss', 'helpers': {'tail': {'who': 'tail'}}}, []
        with mock.patch.multiple(bc, Game=lambda *a: types.SimpleNamespace(files=a[0]), body_of=lambda files, plan: plan['who'],
                                 plan_bundle=lambda game, name, pages, r: seen.append(r) or plans):
            for who, body, recipe in ((None, 'boss', 1), ('tail', 'tail', 3)):
                job = F.Job('worm', ['worm'], rules, 'work', 'dat', 'calc', files='files', who=who).open()
                self.assertEqual((job.plan['who'], job.body, job.rules['effects']['recipe']), (body, body, recipe))
        self.assertEqual(seen, [rules, rules])


class PrintTest(unittest.TestCase):
    """Пересборка: файлы эффектов в отпечатке петли."""

    class Files:
        oodle = None

        def __init__(self, **files):
            self.files = files

        def get(self, path, high_first=False):
            return self.files[path]

    def test_effects_only_where_they_are(self):
        """Поле effects появляется в разборе только у петель с эффектами: остальные связки не переснимаются."""
        loop = {'key': 'k', 'stance': 'main', 'act': 'common', 'seq': [('a', 1)], 'attach': []}
        plan = {'act_text': '', 'skin': None, 'weapons': [], 'charge': 1.0}
        plain, more = bc.loop_plan(plan, loop, 1.0), bc.loop_plan(plan, loop, 1.0, None, {'recipe': 1})
        self.assertNotIn('effects', plain)
        self.assertEqual({k: v for k, v in more.items() if k != 'effects'}, plain)

    def test_effect_files_count(self):
        """Петля та же, только если те же и файлы её эффектов; у петли без эффектов этого поля нет."""
        with tempfile.TemporaryDirectory() as tmp:
            folder, old = Path(tmp), {'plan': 'p', 'inputs': {}, 'ground': bc.GROUND, 'fx': {'a.pet': '1', 'b.mat': '2'}}
            for codec, pat in bc.FILES.items():
                (folder / pat.format(file='k')).write_bytes(codec.encode())
                old[codec] = bc.sha(codec.encode())
            base = {'loops': {'k': old}}
            same = {'plan': 'p', 'inputs': {}, 'fx': {'a.pet': '1', 'b.mat': '2'}}
            self.assertTrue(bc.same_loop(base, 'k', same, folder))
            self.assertFalse(bc.same_loop(base, 'k', dict(same, fx={'a.pet': '1', 'b.mat': None}), folder))
            self.assertEqual(bc.changed_inputs(base, 'k', dict(same, fx={'a.pet': '1', 'b.mat': None})), ['b.mat'])

    def test_prints_now(self):
        """Те же файлы — те же отпечатки; другой или пропавший файл виден. Текстура читается полной или малой из заголовка."""
        files = self.Files(**{'a.pet': b'1', 'b.dds': b'DDS big', 'c.dds': b'*x', 'c.dds.header': b'head DDS small'})
        rec = bc.Recorder(files)
        self.assertEqual((rec.get('a.pet'), rec.dds('b.dds'), rec.dds('c.dds')), (b'1', b'DDS big', b'DDS small'))
        self.assertEqual(sorted(rec.read), ['a.pet', 'b.dds', 'c.dds', 'c.dds.header'])
        self.assertEqual(bc.prints_now(files, rec.read), rec.read)
        files.files['a.pet'] = b'2'
        del files.files['b.dds']
        now = bc.prints_now(files, rec.read)
        self.assertNotEqual(now['a.pet'], rec.read['a.pet'])
        self.assertIsNone(now['b.dds'])
        self.assertEqual(now['c.dds.header'], rec.read['c.dds.header'])

    def test_zone_settings_leave_only_the_dust(self):
        """Свет, туман или звуки зоны поправили — петля та же; другой цвет пыли — другая."""
        zone = lambda dust, sun: ('version\n' + json.dumps({'directional_light': {'multiplier': sun}, 'area': {'dust_color': dust}})).encode('utf-16')
        files = self.Files(**{'a.env': zone([0.3, 0.3, 0.2], 0.0), 'a.pet': b'1'})
        rec = bc.Recorder(files)
        self.assertEqual((F.dust_of(rec, 'a.env'), F.dust_of(rec, 'нет.env')), ((0.3, 0.3, 0.2), None))
        was = dict(rec.read)
        files.files['a.env'] = zone([0.3, 0.3, 0.2], 1.5)
        self.assertEqual(bc.prints_now(files, was), was)
        files.files['a.env'] = zone([0.3, 0.3, 0.3], 0.0)
        self.assertNotEqual(bc.prints_now(files, was), was)
        files.files['a.env'] = json.dumps({'area': {}}).encode()         # цвета пыли больше нет — тоже другая
        self.assertNotEqual(bc.prints_now(files, was), was)


class GorianEffectsTest(unittest.TestCase):
    """Удары Гориана из установленной игры: что вылетает и чем он бьёт."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.files = game_files.Files()
            game = bc.Game(cls.files, boss_pics.dat_dir(), boss_pics.calc_path())
        except (OSError, KeyError, RuntimeError, SystemExit, StopIteration) as e:
            raise unittest.SkipTest('нет игры или её таблиц: %s' % e)
        cls.rules = bc.load_rules('bloodwoodhead')
        cls.game, cls.plan = game, bc.plan_bundle(game, 'bloodwoodhead', ['gorian'], cls.rules)
        cls.body = bc.body_of(cls.files, cls.plan)

    def test_what_each_hit_throws(self):
        name = lambda p: p.rsplit('/', 1)[-1]
        got = {}
        for lp in self.plan['loops']:
            for hits in F.facts(self.game, self.plan, lp, self.body, self.rules)['hits'].values():
                for w in hits:
                    got.setdefault(w['skill'] or w['event'] or '%.2f с' % w['at'], (name(w['thing']['AOFiles'][0]) if w['thing'] else None, [name(a) for a in w['land']]))
        self.assertEqual(got, {
            'MPAMudBurrowerBloodProj': ('mortar.ao', ['mortar_impact.ao']),
            'MPAMudBurrowerSprayProj': ('spitMortar.ao', ['spitImpact.ao']),
            'MPAMudBurrowerGoopSmallBall': ('goop_secondary_mortar.ao', ['goop_secondary_impact.ao']),
            'MPAMudBurrowerGoopBigBall': ('goop.ao', ['goopImpact.ao']),
            'MPAMudBurrowerVomitProj': ('spitMortar.ao', ['spitImpact.ao']),
            'GAMudBurrowerHeadSlam': (None, ['bite_vomit.ao']),
            'MudBurrowerEpicBurrowTriggerGA': (None, ['emerge_epic.ao']),
            '0.00 с': (None, ['emerge.ao'])})

    def test_ring_follows_its_object(self):
        """Круг-предупреждение: три слоя трещин сразу, а красные пятна растянуты на всю анимацию объекта — 1,5 с вместо своих 1,2."""
        path = 'Metadata/Effects/Spells/monsters_effects/Act1_FOUR/MudBurrower/preshockwave.ao'
        kit = F.Kit(self.files, lambda s: None)
        kit.lib.zone((0.5, 0.4, 0.3))
        show = F.Show(kit)
        show.thing(path, (0.0, 0.0), 2.0)
        parts = {}
        for kind, start, what in show.items:
            if kind == 'сетка':
                parts.setdefault(what[0][0].path.rsplit('/', 1)[-1], []).append((start - 2.0, what[0][0], what[1]))
        cracks, patches = parts['P_CRK_clr.mat'], parts['suck01_8x8.mat']
        self.assertEqual(len(cracks), 3)
        np.testing.assert_allclose([t for t, _s, _f in patches], [0.218, 0.436, 0.653, 0.871, 1.089, 1.306], atol=0.006)
        for t, _skin, state in patches:
            self.assertIsNotNone(state(2.0 + t + 0.79))
            self.assertIsNone(state(2.0 + t + 1.21))
        order = [s.order for _t, s, _f in cracks + patches]
        self.assertEqual(order, sorted(set(order)))
        self.assertEqual({k for k in kit.lib.skipped if k[1] == 'scale_duration_to_parent'}, set())
        show.old(kit.thing(path).effects(None)[0][0], lambda t: X.Place(bones=[[0.0, 0.0, 0.0]]), 0.0)
        self.assertEqual(sum(v for k, v in kit.lib.skipped.items() if k[1] == 'scale_duration_to_parent'), 1)

    def test_rule_names_real_animations(self):
        known = {self.body.span(c)[0] for lp in self.plan['loops'] for c, _r in lp['seq'] if c != bc.UNDER}
        self.assertEqual(set(self.rules['effects']['hits']) - known, set())
        self.assertEqual(set(self.rules['effects']['packs']) - known, set())

    def test_splash_is_alive(self):
        """Всплеск слизи: ленты — все шестнадцать, частицы рождаются и летят вверх."""
        kit = F.Kit(self.files, lambda s: None)
        thing = kit.thing('Metadata/Effects/Spells/monsters_effects/Act1_FOUR/MudBurrower/goopImpact.ao')
        pets = [f for f, *_r in thing.effects() if f.endswith('.pet')]
        self.assertTrue(pets)
        place = X.Place(bones=[[0.0, 0.0, 0.0]])
        ems = kit.emitters(pets[0], lambda t: place, 0.0, 7, only=[0])
        self.assertEqual((ems[0].count, ems[0].group), (128, 8))
        ems[0].advance(0.15)
        snap = ems[0].snapshot()
        self.assertIsNotNone(snap)
        self.assertLess(float(snap['data']['pos'][:, 2].min()), -20.0)

    def test_shattered_ground_falls_apart(self):
        """Плита, разбитая на куски: каждый — на своём месте и вокруг своей середины, а не вокруг общей."""
        kit = F.Kit(self.files, lambda s: self.fail(s))
        kit.lib.zone((0.5, 0.4, 0.3))
        whole = kit.mesh('Art/particles/druid_bearslam/mb/groundShatter.fmt')
        self.assertEqual((len(whole['cuts']), whole['groups'][0].shape), (64, (64, 3)))
        place = X.Place(bones=[[0.0, 0.0, 0.0]])
        path = 'Metadata/Effects/Spells/monsters_effects/Act1_FOUR/MudBurrower/fx/bite_vomit/upline.pet'
        e = kit.emitters(path, lambda t: place, 0.0, 7, only=[10])[0]
        for k in range(1, 31):
            e.advance(k / 60)
        got, snap = {}, e.snapshot()

        def cover(run, env, full, tri, owner, hidden, *_rest):
            got.update(pos=full('VertexPosition', 3).astype(float), owner=owner, hidden=hidden)
        p = e.passes[0]
        with mock.patch.object(p, '_cover', cover):
            p.shade(e, snap, D.Camera([0.0, 0.0, 0.0], 1500.0), 64, None, 1.0, kit.textures)
        self.assertGreater(int((~got['hidden']).sum()), 0)
        for i, at in enumerate(snap['data']['pos'][:, :3]):    # по высоте материал ещё прижимает куски к земле
            n = snap['index'][i] % 64
            own, v = whole['pos'][whole['cuts'][n][0]] - whole['groups'][0][n], got['pos'][got['owner'] == i]
            fit, *_ = np.linalg.lstsq(np.concatenate([own, np.ones((len(own), 1))], 1), v, rcond=None)
            np.testing.assert_allclose(fit[3, :2], at[:2], atol=0.05)
            np.testing.assert_allclose(own @ fit[:3] + fit[3], v, atol=0.05)
        self.assertEqual({why for (_g, why) in kit.lib.skipped}, set())

    def shot(self, kit, path, number, age, half=300.0, side=120):
        """Один испускатель в возрасте age над чёрным полом: кадр side × side."""
        place = X.Place(bones=[[0.0, 0.0, 0.0]])
        e = kit.emitters(path, lambda t: place, 0.0, 7, only=[number])[0]
        for k in range(1, int(age * 60) + 1):
            e.advance(k / 60)
        cam = D.Camera([0.0, 0.0, 0.0], half / D.HALF)
        fr = D.Frame(np.zeros((side * side, 3)), cam.floor_depth(side).ravel().copy(), cam, side, bc.LIGHT, kit.textures)
        fr.add(e.passes, e, e.snapshot())
        return fr.finish().reshape(side, side, 3), e

    def test_slime_on_the_floor_is_dim(self):
        """Капли, легшие на пол, гаснут до его яркости; пока они летят — светятся в полную силу."""
        kit = F.Kit(self.files, lambda s: None)
        kit.lib.zone((0.5, 0.4, 0.3))
        path = 'Metadata/Particles/monster_effects/Act1_FOUR/MudBurrower/spit_impact/PTEmit.pet'
        was = D.LYING
        try:
            for age, low, high in ((0.4, 0.9, 1.0), (1.6, 0.0, 0.5)):
                sums = []
                for D.LYING in (was, 1.0):
                    picture, e = self.shot(kit, path, 0, age)
                    sums.append(picture.sum())
                self.assertIn('goop_drops_grd_R.mat', [p.path.rsplit('/', 1)[-1] for p in e.passes])
                self.assertGreater(sums[0], sums[1] * low)
                self.assertLessEqual(sums[0], sums[1] * high + 1e-9)
        finally:
            D.LYING = was


class MillerEffectsTest(unittest.TestCase):
    """Удары Раздувшегося мельника из установленной игры: у них эффекты прежнего формата и объекты, чьи кости движутся."""

    PLACE = 'Metadata/Effects/Spells/monsters_effects/Gallows/Act1/SwollenMiller/'

    @classmethod
    def setUpClass(cls):
        try:
            cls.files = game_files.Files()
            game = bc.Game(cls.files, boss_pics.dat_dir(), boss_pics.calc_path())
        except (OSError, KeyError, RuntimeError, SystemExit, StopIteration) as e:
            raise unittest.SkipTest('нет игры или её таблиц: %s' % e)
        cls.rules = bc.load_rules('swollenmiller')
        cls.game, cls.plan = game, bc.plan_bundle(game, 'swollenmiller', ['bloated-miller'], cls.rules)
        cls.body = bc.body_of(cls.files, cls.plan)
        cls.kit = F.Kit(cls.files, lambda s: None)
        cls.kit.lib.zone((0.5, 0.4, 0.3))

    def facts(self, key):
        lp = next(x for x in self.plan['loops'] if x['key'] == key)
        return F.facts(self.game, self.plan, lp, self.body, self.rules)

    def test_rule_names_real_animations(self):
        known = {self.body.span(c)[0] for lp in self.plan['loops'] for c, _r in lp['seq'] if c != bc.UNDER}
        self.assertEqual((set(self.rules['effects']['hits']) | set(self.rules['zones'])) - known, set())
        self.assertEqual([z.shape for z in bc.zones_of(self.plan, self.body)], [(48, 3)] * 2)

    def test_what_belongs_to_a_hit(self):
        """Удар по земле ставит волну впереди босса; у своего действия — объект эффекта; следы рисуют эффекты, а не съёмка."""
        slam = self.facts('main-slam_01')
        self.assertEqual([a.rsplit('/', 1)[-1] for w in slam['hits']['slam_01'] for a in w['land']], ['slamCascade.ao'])
        self.assertEqual(slam['acts'], {'slam_01': [(self.PLACE + 'on_act_slam.ao', 'animate')]})
        self.assertTrue(slam['ribbons'])
        self.assertEqual(sorted(self.facts('main-charge_start_01')['acts']), ['charge_01', 'charge_end_01'])
        self.assertEqual(self.facts('main-attack_02')['acts'], {})

    def test_objects_whose_bones_move(self):
        """Волна удара бежит вперёд по полу; пыль разбега стоит при ногах, её несёт сам босс."""
        wave = self.kit.thing('Metadata/Effects/Spells/monsters_effects/Act1_FOUR/SwollenMiller/ao/slamCascade.ao')
        self.assertTrue(wave.moves())
        a, b = (wave.at(None, 'grp_line_cascade', t).mean(0) for t in (0.0, 0.6))
        self.assertGreater(np.linalg.norm(b - a), 100.0)
        self.assertLess(max(abs(a[2]), abs(b[2])), D.LOW)
        self.assertAlmostEqual(wave.length(), 0.667, places=2)
        self.assertFalse(self.kit.thing(self.PLACE + 'on_act_charge.ao').moves('animate'))

    def test_dust_of_the_slam(self):
        """Объект действия: пыль прежнего формата — одна стая на слой, рождается в миг удара и гаснет; следы пилы — между её костями.
        Петля из середины движения того, что вылетело до неё, не показывает."""
        path, kinds = self.PLACE + 'on_act_slam.ao', lambda show: {type(what[0]).__name__ if kind == 'след' else type(what[0][0]).__name__ for kind, _t, what in show.items if kind in ('след', 'сетка')}
        show = F.Show(self.kit)
        show.actor(path, lambda t: np.zeros(3), 1.0, 'animate')
        self.assertLessEqual({'Swarm', 'Ribbon'}, kinds(show))
        self.assertGreaterEqual(min(t for kind, t, what in show.items if kind == 'сетка'), 2.74)
        alive = lambda t: sum(len(snap['pos']) for kind, _t, what in show.items if kind == 'сетка' for snap in [what[1](t)] if snap)
        self.assertEqual((alive(2.7), alive(12.0)), (0, 0))
        self.assertGreater(alive(2.85), 10)
        late = F.Show(self.kit)                                  # из середины движения
        late.actor(path, lambda t: np.zeros(3), 1.0, 'animate', since=2.9)
        self.assertNotIn('Swarm', kinds(late))

    def test_mud_under_the_foot_is_not_drawn(self):
        """Грязь шага пускает и само действие разбега, а не только событие тела: названная правилом, она не рисуется ни там, ни там."""
        step, count = self.rules['effects']['unseen'][0]['file'], []
        for unseen in (set(), {step}):
            show = F.Show(self.kit)
            show.unseen = unseen
            show.actor(self.PLACE + 'on_act_charge.ao', lambda t: np.zeros(3), 1.0, 'animate')
            show.pet(step, lambda t: np.zeros(3), 1.0)
            count.append(len(show.items))
        self.assertGreater(count[0], count[1])
        self.assertGreater(count[1], 0)


class PitEffectsTest(unittest.TestCase):
    """Удары Повелителя Ямы из установленной игры: бьют объекты на полу арены, где им стоять — говорит правило."""

    PLACE = 'Metadata/Effects/Spells/monsters_effects/Act2_FOUR/MastadonBoss/ao/'

    @classmethod
    def setUpClass(cls):
        try:
            cls.files = game_files.Files()
            game = bc.Game(cls.files, boss_pics.dat_dir(), boss_pics.calc_path())
        except (OSError, KeyError, RuntimeError, SystemExit, StopIteration) as e:
            raise unittest.SkipTest('нет игры или её таблиц: %s' % e)
        name = 'bonecultists-necromancerboss'
        cls.rules = bc.load_rules(name)
        cls.game, cls.plan = game, bc.plan_bundle(game, name, ['lord-of-the-pit'], cls.rules)
        cls.body = bc.body_of(cls.files, cls.plan)
        cls.kit = F.Kit(cls.files, lambda s: None)
        cls.kit.lib.zone((0.5, 0.5, 0.5))

    def facts(self, start):
        lp = next(x for x in self.plan['loops'] if x['key'].startswith('main-' + start))
        return F.facts(self.game, self.plan, lp, self.body, self.rules)

    def test_rule_names_real_animations(self):
        known = {self.body.span(c)[0] for lp in self.plan['loops'] for c, _r in lp['seq']}
        self.assertEqual(set(self.rules['effects']['hits']) - known, set())
        self.assertEqual(len(bc.zones_of(self.plan, self.body)), 16 + 5 + 3 + 1 + 5)      # каждая метка — целиком в кадре

    def test_what_belongs_to_a_hit(self):
        """Метка и то, что на неё падает, — на одних и тех же местах; у шара — волны снарядов; над всеми — дымка под босса."""
        file = lambda w: (w['path'] if 'path' in w else w['thing']['AOFiles'][0]).rsplit('/', 1)[-1]
        for start, clip, want in (
                ('spell_aoe_storm', 'spell_aoe_storm_calls_01', ['necromancer_stormcall_idle.ao', 'necromancer_stormcall_impact.ao']),
                ('spell_aoe_bonestorm', 'spell_aoe_bonestorm_01', ['bone_storm.ao']),
                ('spell_aoe_meteor', 'spell_aoe_meteor_01', ['necromancer_meteor_marker.ao'] * 3 + ['necromancer_meteor_drop_01.ao'] * 3),
                ('spell_aoe_bullet', 'spell_aoe_bullet_hell_01', ['necromancer_ball_explode.ao'] + ['necromancer_ball_proj.ao'] * 2 + ['necromancer_ball_explode.ao'] * 2),
                ('spell_cast', 'spell_cast_right_float_01', ['necromancer_kineticBlast.ao', 'necromancer_kineticBlast_small1.ao'])):
            got = self.facts(start)
            self.assertEqual([file(w) for w in got['hits'][clip]], want)
            self.assertEqual(got['worn'], [('root_jntBnd', self.PLACE + 'NecromancerBoss_hover.ao')])
        marks = self.facts('spell_aoe_storm')['hits']['spell_aoe_storm_calls_01']
        self.assertEqual(marks[0]['places'], marks[1]['places'])
        fall = self.facts('spell_aoe_meteor')['hits']['spell_aoe_meteor_01']
        self.assertEqual([w['places'] for w in fall[:3]], [w['places'] for w in fall[3:]])

    def test_when_they_land(self):
        """after правила — то же число, что в файлах объектов: буря бьёт по своему contact, комета касается земли по своему."""
        for key, name in (('storm', 'bone_storm.ao'), ('mastodon-necro-meteor', 'necromancer_meteor_drop_01.ao')):
            thing = self.kit.thing(self.PLACE + name)
            self.assertAlmostEqual(thing.moment('contact', thing.spans()), self.rules['hits'][key]['after'], places=2, msg=name)

    def test_clock_of_a_mark(self):
        """Метка молнии появляется за секунду, ждёт и за секунду гаснет; шар рождается 2,5 секунды и пульсирует до взрыва."""
        thing = self.kit.thing(self.PLACE + 'necromancer_stormcall_idle.ao')
        self.assertEqual([(c, round(a, 2), round(b, 2)) for c, a, b in thing.spans(until=2.854, end='fadeout')], [('start', 0, 1), ('idle', 1, 2.85), ('fadeout', 2.85, 3.85)])
        ball = self.kit.thing(self.PLACE + 'necromancer_ball_explode.ao').spans(['emerge_01', 'idle_01'], 7.962, 'death_01')
        self.assertEqual([(c, round(a, 2)) for c, a, _b in ball], [('emerge_01', 0), ('idle_01', 2.5), ('death_01', 7.96)])

    def test_ball_lights_the_floor_while_it_lives(self):
        """Свет шара висит в его середине, на высоте, где его держит сам объект, и гаснет, когда начинается взрыв."""
        what = self.facts('spell_aoe_bullet')['hits']['spell_aoe_bullet_hell_01'][0]
        ball, show = self.kit.thing(what['path']), F.Show(self.kit)
        spans = ball.spans(what['clips'], 7.962, what['end'])
        show.stay(what['path'], np.zeros(3), 1.0, spans, ember=what['light'])
        ember, = [x for x in show.lamps if isinstance(x, L.Ember)]
        self.assertIsNone(ember.at(0.9))
        np.testing.assert_allclose(ember.at(5.0)[0], [0.0, 0.0, ball.lift], atol=25.0)       # вверх — минус z
        self.assertLess(ball.lift, -150)
        self.assertEqual([round(x, 2) for x in (ember.start, ember.end)], [1.0, 8.96])
        self.assertIsNone(ember.at(9.1))

    def test_bolts_come_from_the_forearms(self):
        """Длинные молнии каста шара файл сажает на группы костей, которых в объекте босса нет: их называет правило. Идут они весь каст."""
        self.assertEqual(self.facts('spell_aoe_bullet')['groups'], {'grp_%s_forearm' % a.lower(): ['%s_elbow_jntBnd' % a, '%s_wrist_jntBnd' % a] for a in 'LR'})
        self.assertEqual({'grp_l_forearm', 'grp_r_forearm'} & set(self.body.groups), set())
        bones = [b['name'] for b in self.kit.reader.skeleton('Art/Models/MONSTERS/BoneCultists/BoneCultists_Necromancer/rig.ast'.lower())['bones']]
        self.assertEqual(len(F.groups_of(self.rules['effects'], self.body.groups, bones)), 2)
        on = [e for e in self.body.events('spell_aoe_bullet_hell_01') if str(e.get('filename')).endswith('/arm_lightning.pet')]
        self.assertEqual(len(on), 2)
        for e in on:
            long = float(e['end_time']) - float(e['time'])
            self.assertGreater(long, 7.0)
            for em in self.kit.emitters(e['filename'], lambda t: X.Place(bones=np.zeros((2, 3))), 0.0, 5, whole=long):
                self.assertAlmostEqual(em.duration, long, places=3)

    def test_stones_around_him_have_veins(self):
        """Камни, что висят вокруг, пока он зовёт кометы: прожилки по рельефу считаются чаще точек кадра, а свет и блик съёмки убавлены."""
        stone = 'Art/particles/monster_particles/Act2_FOUR/MastadonBoss/textures/rock_lavac.mat'
        self.assertEqual({path for _mesh, path in self.kit.dress(self.PLACE + 'onact_necromancer_triple_01_aoe.ao')}, {stone})
        self.assertTrue(D.Swarm(self.kit.lib, D.CARD, stone).veined)
        self.assertIn([stone, 0.05], self.facts('spell_aoe_meteor')['matt'])
        self.assertNotIn('matt', F.facts(self.game, self.plan, next(x for x in self.plan['loops'] if 'meteor' in x['key']), self.body, dict(self.rules, effects=dict(self.rules['effects'], shade=[]))))

    def test_haze_lies_on_the_shell_of_the_ball(self):
        """effects.veil называет чёрную скорлупу из файлов самого шара — вышедшего и ждущего."""
        own = self.PLACE.replace('/ao/', '/pet/')
        used = {m for name in ('necromancer_ball_ptEmit.pet', 'necromancer_ball_idle_ptEmit.pet') for m in re.findall(r'"([^"]+\.mat)"', self.files.text(own + name))}
        self.assertEqual({v['material'] for v in self.rules['effects']['veil']} - used, set())
        self.assertEqual(len(self.rules['effects']['veil']), 2)

    def test_every_material_is_read(self):
        """Буря, метка и взрыв кометы собираются целиком: ни одного неизвестного узла и ни одной потерянной сетки."""
        show = F.Show(self.kit)
        for name in ('bone_storm.ao', 'necromancer_stormcall_idle.ao', 'necromancer_meteor_explosion.ao'):
            count, path = len(show.items), self.PLACE + name
            show.stay(path, np.zeros(3), 0.0, self.kit.thing(path).spans())
            self.assertGreater(len(show.items), count, name)
        self.assertEqual({k for k in self.kit.lib.skipped if k[1] == 'mesh'}, set())


def graphs_of(kit, paths):
    """Графы материалов всего, что названо в файлах paths, и в том, что названо там: {путь: граф}."""
    graphs, seen, todo = {}, set(), list(paths)
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        try:
            text = kit.files.text(path)
        except KeyError:
            continue
        if path.endswith('.mat'):
            for inst in kit.lib.material(path):
                graphs[inst.graph.path] = inst.graph
        todo += re.findall(r'["\']([^"\'\n]+\.(?:mat|pet|trl|epk|ao))["\']', text)
    return graphs


def strange_in(graphs, idle):
    """Узлы, которых код не знает, среди тех, от кого зависит картинка: {граф: {узлы}}. idle — те, до кого дело не доходит: за выключателем."""
    known = lambda t: any(x in where for x in (t, G.split_kind(t)[0]) for where in (G.OPS, G.SOURCES, G.LAZY, D.DrawEnv.nodes))
    lost = {}
    for path, g in graphs.items():
        todo, far = [src for outs in g.writes.values() for k in outs for links in g.links[k].values() for _w, src, *_r in links], set()
        while todo:
            k = todo.pop()
            if k not in far:
                far.add(k)
                todo += [src for links in g.links.get(k, {}).values() for _w, src, *_r in links]
        strange = {k[0] for k in far if not k[0].startswith(('Input', '<Group>', 'FieldGroup')) and not known(k[0])} - idle
        if strange:
            lost[path] = strange
    return lost


class ReaperEffectsTest(unittest.TestCase):
    """Удары Тариэля, Наваждения теней, из установленной игры: свет и следы держатся на нём весь бой, лучи расходятся веером."""

    PLACE = 'Metadata/Effects/Spells/monsters_effects/Act4_FOUR/Verona/'

    @classmethod
    def setUpClass(cls):
        try:
            cls.files = game_files.Files()
            game = bc.Game(cls.files, boss_pics.dat_dir(), boss_pics.calc_path())
        except (OSError, KeyError, RuntimeError, SystemExit, StopIteration) as e:
            raise unittest.SkipTest('нет игры или её таблиц: %s' % e)
        name = 'ezomytereaperboss'
        cls.rules = bc.load_rules(name)
        cls.game, cls.plan = game, bc.plan_bundle(game, name, ['thariel'], cls.rules)
        cls.body = bc.body_of(cls.files, cls.plan)
        cls.kit = F.Kit(cls.files, lambda s: None)

    def loop(self, start):
        return next(x for x in self.plan['loops'] if x['key'].startswith('main-' + start))

    def staged(self, start):
        """Петля, расставленная как при съёмке, но без кадров тела: (Show, [(файл, когда, где, поворот)] объектов на полу)."""
        lp, seen, stay = self.loop(start), [], F.Show.stay
        skeleton = self.kit.reader.ao_info(self.plan['variety']['AOFiles'][0])['skeleton']
        n = len(bc.frame_list(bc.lengths_of(self.kit.reader, skeleton, lp['seq'], self.body), lp['seq']))
        scene = types.SimpleNamespace(fps=30, cut=False, root=np.zeros((n, 3)), frames=np.zeros((n, 1, 3)), count=n)

        def spy(show, path, pos, t, spans, rot=(0.0, 0.0, 0.0, 1.0), *a, **k):
            seen.append((path.rsplit('/', 1)[-1], round(t, 2), pos, rot))
            return stay(show, path, pos, t, spans, rot, *a, **k)
        with mock.patch.object(F, 'skins_on', lambda *a: []), mock.patch.object(F.Show, 'stay', spy):
            return F.stage(self.kit, self.game, self.plan, self.body, lp, scene, self.rules), seen

    def test_rule_names_real_animations(self):
        known = {self.body.span(c)[0] for lp in self.plan['loops'] for c, _r in lp['seq']}
        self.assertEqual((set(self.rules['effects']['hits']) | set(self.rules['zones'])) - known, set())
        self.assertEqual(len(bc.zones_of(self.plan, self.body)), 1 + 4)      # серп каждого взмаха — целиком в кадре

    def test_rays_go_in_a_fan(self):
        """«Двойной удар»: пять лучей из-под кос, каждый смотрит от босса на свою точку — веер вперёд с шагом 45°."""
        _show, seen = self.staged('vorana_dualstrike')
        rays = [(t, pos, rot) for name, t, pos, rot in seen if name == 'Dualstrike_lightning_fwd.ao']
        self.assertEqual([t for t, _p, _r in rays], [0.75] * 5)
        way = [G.quat_rows(np.array([rot]))[0].reshape(3, 3)[1] * -1 for _t, _p, rot in rays]      # куда смотрит его −y
        for (_t, pos, _rot), w in zip(rays, way):
            np.testing.assert_allclose(w[:2], np.asarray(pos)[:2] / np.linalg.norm(np.asarray(pos)[:2]), atol=1e-6)
        self.assertEqual(sorted(round(math.degrees(math.atan2(w[0], -w[1]))) for w in way), [-90, -45, 0, 45, 90])

    def test_what_he_wears_all_fight(self):
        """Молнии и дым по телу, огни у головы и след за обеими косами — в каждой петле, а не только в ударах."""
        held = F.trailing_of(self.kit, self.kit.reader.ao_info(self.plan['variety']['AOFiles'][0])['attach'])
        self.assertEqual([(len(points) > 1, file) for _bone, points, file in held], [(True, self.PLACE + 'trl/ambient/weapon_trl.trl')] * 2)
        self.assertEqual(len({bone for bone, *_r in held}), 2)
        for start in ('attack_01', 'dash_01'):
            show, _seen = self.staged(start)
            always = [s for s in show.said if s.startswith('всё время')]
            self.assertEqual((sum('weapon_trl.trl' in s for s in always), sum('ambient_FXs.epk × 20' in s for s in always), sum('head_FX.ao' in s for s in always)), (2, 1, 1), start)

    def test_every_node_is_known(self):
        """Граф с незнакомым узлом пропускается целиком — и слой пропадает молча: у эффектов Тариэля таких нет."""
        names = ('ao/Dualstrike_lightning_fwd.ao', 'ao/beam.ao', 'ao/onact_melee_swipes.ao', 'ao/head_FX.ao', 'trl/ambient/weapon_trl.trl', 'epk/ambient_FXs.epk',
                 'epk/onact_lightning_cyclone.epk', 'epk/onact_lightning_weapon.epk', 'epk/onact_chaos.epk', 'epk/onact_shadow_skin.epk')
        for file in names:
            self.assertIn(self.PLACE + file, self.files_named(self.PLACE + file))
        graphs = graphs_of(self.kit, [self.PLACE + file for file in names])
        self.assertGreater(len(graphs), 40)
        self.assertEqual(strange_in(graphs, {'AttachedObjectTransform'}), {})      # он — за выключенным SelectFloat4x4

    def files_named(self, path):
        """Файл с этим путём в игре есть — вернуть его имя; нет — ничего: опечатка в списке проверки не пройдёт молча."""
        try:
            self.files.text(path)
        except KeyError:
            return []
        return [path]


class BlightEffectsTest(unittest.TestCase):
    """Удары Разоряющего сквернодемона и Раздутого омерзения из установленной игры: оба втрое крупнее своей модели."""

    PLACE = 'Metadata/Effects/Spells/monsters_effects/Act5_FOUR/PrimordialBlightBoss/'

    @classmethod
    def setUpClass(cls):
        name = 'primordialblightboss'
        try:
            cls.files = game_files.Files()
            game = bc.Game(cls.files, boss_pics.dat_dir(), boss_pics.calc_path())
            cls.rules = bc.load_rules(name)
            cls.plan = bc.plan_bundle(game, name, ['blighted-revulsion', 'ravaging-blightfiend'], cls.rules)
        except (OSError, KeyError, RuntimeError, SystemExit, StopIteration) as e:
            raise unittest.SkipTest('нет игры или её таблиц: %s' % e)
        cls.game, cls.body, cls.kit = game, bc.body_of(cls.files, cls.plan), F.Kit(cls.files, lambda s: None)

    def staged(self, start):
        """Петля, расставленная как при съёмке, но без кадров тела: (её длина, [(файл, когда, где)] на полу, [(файл, полёт)])."""
        lp, stood, flown = next(x for x in self.plan['loops'] if x['key'].startswith('main-' + start)), [], []
        skeleton = self.kit.reader.ao_info(self.plan['variety']['AOFiles'][0])['skeleton']
        n = len(bc.frame_list(bc.lengths_of(self.kit.reader, skeleton, lp['seq'], self.body), lp['seq']))
        scene = types.SimpleNamespace(fps=30, cut=False, root=np.zeros((n, 3)), frames=np.zeros((n, 1, 3)), count=n)
        name = lambda path: path.rsplit('/', 1)[-1]
        with mock.patch.object(F, 'skins_on', lambda *a: []), \
                mock.patch.object(F.Show, 'stay', lambda show, path, pos, t, *a, **k: stood.append((name(path), float(t), np.asarray(pos)))), \
                mock.patch.object(F.Show, 'fly', lambda show, row, flight, falls=True: flown.append((name(row['AOFiles'][0]), flight))):
            F.stage(self.kit, self.game, self.plan, self.body, lp, scene, self.rules)
        return n / 30.0, stood, flown

    def test_rule_names_real_animations(self):
        known = {self.body.span(c)[0] for lp in self.plan['loops'] for c, _r in lp['seq']}
        self.assertEqual(set(self.rules['effects']['hits']) - known, set())
        self.assertEqual((self.plan['size'], len(bc.zones_of(self.plan, self.body))), (3.0, 4))      # и четыре ближних круга — целиком в кадре

    def test_paws_and_head_are_found(self):
        """Кости лап и головы записаны не в .ao, а в сетке: без них пропали бы следы когтей и всё, что стягивается к голове."""
        got = F.groups_in(self.files, self.body, self.rules['effects'], self.plan['variety'])
        self.assertEqual({'grp_l_palm', 'grp_r_palm', 'grp_head'} - set(got), set())
        self.assertEqual({'grp_l_palm', 'grp_r_palm', 'grp_head'} & set(self.body.groups), set())
        for start in ('attack_01', 'attack_02', 'discharge_01', 'release_fireflies_01'):
            self.staged(start)
        self.assertEqual([k for k in self.kit.lib.skipped if 'нет группы костей' in str(k)], [])

    def test_shells_fall_into_their_circles(self):
        """Мортира: пятнадцать снарядов, где упал каждый — встаёт круг; ближние взрываются до конца петли."""
        long, stood, flown = self.staged('release_fireflies_01')
        self.assertEqual({name for name, _f in flown}, {'mortar_barrage_proj.ao'})
        circles = [(t, pos.tolist()) for name, t, pos in stood if name == 'mortar_aoe.ao']
        self.assertEqual(circles, [(float(f.t1), f.p1.tolist()) for _name, f in flown])
        self.assertEqual(len(circles), 15)
        self.assertAlmostEqual(float(flown[0][1].p0[2]), -191.0, delta=1.0)               # вылетает из пасти — втрое выше, чем у модели
        blast = next(t for file, _bone, t, _end in self.kit.thing(self.PLACE + 'mortar_aoe.ao').events() if file.endswith('impact.pet'))
        self.assertAlmostEqual(blast, 1.1, places=2)
        near = [t for t, pos in circles if math.hypot(*pos[:2]) < 400]
        self.assertEqual((len(near), max(near) + blast + 0.5 < long), (4, True))

    def test_nova_is_thinner_in_front(self):
        """Залп: 36 снарядов из одной точки перед брюхом, на одной высоте; целят в круг вокруг босса, поэтому спереди они реже, чем за спиной."""
        _long, stood, flown = self.staged('discharge_01')
        self.assertEqual([name for name, _t, _pos in stood], ['proj_nova_01.ao'])
        self.assertEqual((len(flown), {tuple(np.round(f.p0).tolist()) for _n, f in flown}), (36, {(0.0, -150.0, -150.0)}))
        way = np.array([f.p1 - f.p0 for _n, f in flown])
        self.assertEqual(np.abs(way[:, 2]).max(), 0.0)
        gaps = np.diff(np.sort(np.degrees(np.arctan2(way[:, 0], -way[:, 1]))))            # 0 — вперёд
        self.assertTrue(13.0 < gaps[len(gaps) // 2] < 15.5 and 7.0 < gaps[0] < 8.5, gaps.round(1).tolist())

    def test_every_node_is_known(self):
        names = ('proj_nova_01.ao', 'proj_01.ao', 'mortar_aoe.ao', 'mortar_barrage_proj.ao', 'mortar_impact.ao', 'epk/onAct/discharge_01/dc_glow.epk', 'epk/onAct/release_fireflies_01/RF_glow.epk')
        for file in names:
            self.assertTrue(self.files.text(self.PLACE + file))
        graphs = graphs_of(self.kit, [self.PLACE + file for file in names])
        self.assertGreater(len(graphs), 20)
        self.assertEqual(strange_in(graphs, {'AttachedObjectTransform', 'TransformToWorld'}), {})      # оба — за выключателями с постоянным ответом


if __name__ == '__main__':
    unittest.main()
