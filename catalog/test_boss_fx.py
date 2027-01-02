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
    return types.SimpleNamespace(recipe=1, gain={}, shade={}, matt={}, soft={}, lamp={}, bright={}, veil={}, dim={}, away={}, over=None, above=0.0, said=said, skipped={}, skip=lambda inst, why: said.append(why),
                                 material=lambda path, start=100: [G.Inst(g, None, start + k) for k, g in enumerate(materials[path])])


SHINE = {'overriden_blend_mode': 'Additive', 'lighting_disabled': True}


class ClimbTest(unittest.TestCase):
    """Камера кадра поднята на столько, на сколько её подняла съёмка (climb в anim.npz); свет предметов остаётся на своих местах."""

    def test_camera(self):
        with tempfile.TemporaryDirectory() as d:
            said = dict(frames=np.zeros((2, 3, 3)), faces=np.array([[0, 1, 2]]), root=np.array([[0.0, 0.0, 0.0], [0.0, -40.0, 0.0]]), fps=30.0)
            lamp = [(np.array([5.0, 6.0, -7.0]), (1.0, 1.0, 1.0), 100.0)]
            for climb in (None, [0.0, 120.0]):
                np.savez(Path(d, 'anim.npz'), **said, **({} if climb is None else {'climb': np.array(climb, np.float32)}))
                scene = F.Scene(d, {'look': [0.0, 0.0, 100.0], 'dist': 1000.0}, None, 1.0)
                plain, cam = D.Camera([0.0, 0.0, 100.0], 1000.0, [0.0, -40.0, 0.0]), scene.camera(1, lamps=lamp)
                np.testing.assert_allclose(cam.pos - plain.pos, [0.0, 0.0, -(climb or [0, 0])[1]], atol=1e-6)      # вверх в осях игры — минус z
                np.testing.assert_allclose(scene.camera(0).pos, D.Camera([0.0, 0.0, 100.0], 1000.0).pos)
                np.testing.assert_allclose(cam.spot, plain.spot)
                self.assertEqual(cam.lamps[0][0].tolist(), [5.0, 6.0, -7.0])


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
        kit = types.SimpleNamespace(files=types.SimpleNamespace(text=lambda p: text), pets={}, olds={}, lib=types.SimpleNamespace(recipe=1))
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

    def test_held_until_broken(self):
        """Обратное условие (inverse_lock_condition): кусок идёт за своей костью, пока знак не поднят, — так рог костяной стены встаёт из-под
        пола. Связки, снятые раньше, поля не знают: у них такой кусок стоит, где родился."""
        g = graph([('ParticleApplyLockMode', 0, '', {}), ('ConstantFloat3', 0, '', {'parameters': [{'value': [0.0, 0.0, 100.0]}]}), ('ConstantFloat', 0, '', {'parameters': [{'value': 0.0}]}), ('ConstantFloat', 1, '', {'parameters': [{'value': 1.0}]})],
                  [(('ConstantFloat3', 0, 'output'), ('ParticleApplyLockMode', 0, 'position', '')), (('ConstantFloat', 0, 'output'), ('ParticleApplyLockMode', 0, 'custom_flag_0', '')),
                   (('ConstantFloat', 1, 'output'), ('ParticleApplyLockMode', 0, 'custom_flag_1', ''))])
        def height(recipe, **more):
            env = X.Env()
            env.count, env.locks = 1, X.locks_of(dict({'lock_translation': True, 'lock_translation_to_bone': True}, **more))
            env.was, env.place = (X.Place(np.zeros(3), bones=np.array([[0.0, 0.0, z]] * 2)) for z in (100.0, 30.0))      # кость поднялась на 70
            lib = types.SimpleNamespace(skip=lambda *a: None, recipe=recipe)
            return round(float(answer(g, ('ParticleApplyLockMode', 0, ''), None, env, lib)['position'].a[0, 2]), 3)
        for recipe, more, want in ((5, {'lock_condition': 0, 'inverse_lock_condition': True}, 30.0), (4, {'lock_condition': 0, 'inverse_lock_condition': True}, 100.0),
                                   (5, {'lock_condition': 1, 'inverse_lock_condition': True}, 100.0), (5, {'lock_condition': 1, 'inverse_lock_condition': False}, 30.0),
                                   (5, {'lock_condition': 0}, 100.0), (5, {}, 30.0)):
            self.assertEqual(height(recipe, **more), want, (recipe, more))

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

    def test_action_of_the_hit(self):
        """Одно движение у двух действий, эффект только у одного: удар называет своё, а без имени петля не рисуется (recipe 5)."""
        text = 'Fire = "raise_01" effect "a/flash.ao" "animate";\nRevive = "raise_01";\nMelee = "claw_01, claw_02" effect "a/claw.ao";'
        flash, claw = [('a/flash.ao', 'animate')], [('a/claw.ao', None)]
        by = lambda acts, *clips, recipe=5: F.acts_by(text, {'acts': acts, 'recipe': recipe}, clips)
        self.assertEqual(by({'raise_01': 'Revive'}, 'raise_01', 'claw_01'), {'claw_01': claw, 'claw_02': claw})
        self.assertEqual(by({'raise_01': 'Fire'}, 'raise_01')['raise_01'], flash)
        self.assertEqual(by(True, 'claw_01')['claw_01'], claw)
        self.assertEqual(by(True, 'raise_01', recipe=4)['raise_01'], flash)
        self.assertEqual(by(None, 'raise_01'), {})
        for wrong in (True, {'raise_01': 'Melee'}):
            with self.assertRaises(KeyError):
                by(wrong, 'raise_01')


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
        th = F.Thing(types.SimpleNamespace(files=types.SimpleNamespace(text=lambda path: text), lib=types.SimpleNamespace(recipe=1)), 'снаряд.ao')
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

    def test_animation_marked_once(self):
        """Помеченное once играется один раз: дальше объект стоит в последней позе и заново ничего не включает. Кусок ледяного кольца Бейры живёт
        полторы секунды, а отрезок его — полсекунды: снег с него слетает один раз, а не четыре."""
        th = self.thing(laps={'start': False, 'idle': False})
        spans = th.spans(until=2.2)
        got = [(e['filename'], round(t0, 3), round(t1, 3), named) for e, t0, t1, named in th.shows(spans, ('ParticleEffectEventType',))]
        self.assertEqual(got, [('a.pet', 0.0, 1.0, False), ('b.pet', 1.0, 2.2, False), ('c.pet', 1.1, 1.3, True)])
        self.assertEqual([th.round(t, spans) for t in (0.0, 1.0)], [None, None])
        self.assertEqual([th._spot(t, spans) for t in (0.9, 1.3, 2.1)], [('start', 0.9), ('idle', 0.30000000000000004), ('idle', 0.5)])
        self.assertAlmostEqual(self.thing()._spot(2.1, spans)[1], 0.1)                  # без пометки — по кругу
        light = {'place': np.zeros((1, 4)), 'colour': np.array([[0.0, 0, 0, 0], [15, 1.0, 0, 0]]), 'radius': np.array([[0.0, 100]]), 'fps': 30, 'length': 0.5}
        show = self.show(th)
        th.fires = lambda: {'idle': [light]}
        show.play('метка.ao', lambda t: (np.zeros(3), (0.0, 0.0, 0.0, 1.0)), 0.0, spans)
        lamp, (_kind, _start, (_skins, state)) = show.lamps[0], show.items[0]
        self.assertEqual([round(float(lamp.at(t)[1][0]), 3) for t in (1.25, 1.75, 2.1)], [0.5, 1.0, 1.0])
        self.assertEqual([round(state(t)['lines'][G.SHARE], 3) for t in (1.25, 1.75)], [0.5, 1.0])

    def test_what_goes_round(self):
        """По кругу ли идёт движение, говорит игра: разметка скелета (.amd) и view_looping у отрезка .ao; нет разметки — нет и ответа."""
        flat = 'AnimationController\n{\n\tmetadata = "Art/fxRIG.amd"\n\tview_of = "pre"\n\t\tview_name = "loop"\n\t\tview_looping = true\n\tview_of = "pre"\n\t\tview_name = "once"\n\t\tview_end = 500\n}\n'
        files = types.SimpleNamespace(text={'Art/fxRIG.amd': 'version 5\r\n3\r\n"pre"\r\n\tonce\r\n\t1000\r\n\t0\r\n\r\n"idle_01"\r\n\tloop\r\n\t2000\r\n\r\n"hold_01"\r\n\tloopnoint\r\n\t90\r\n\r\nBoneGroups 0\r\n'}.__getitem__)
        self.assertEqual(F.laps_of(files, flat), {'pre': False, 'idle_01': True, 'hold_01': True, 'loop': True, 'once': False})
        self.assertEqual(F.laps_of(files, flat.replace('fxRIG', 'нет')), {'loop': True, 'once': False})

    def show(self, th):
        mesh = dict(D.CARD, place=np.arange(len(D.CARD['pos'])))
        th.posed, th.fires = (lambda m, x, spans, reach=None: m['pos']), (lambda: {})
        kit = types.SimpleNamespace(thing=lambda p: th, dress=lambda p: [(mesh, 'м')], pet=lambda p: [], old=lambda p: [], lib=shop(м=[paint_of(SHINE)]), riders=lambda p: [])
        return F.Show(kit)

    def test_carried_thing_plays_along(self):
        """Предмет, который объект несёт в своём начале, появляется и исчезает вместе с ним, стоит там же и растёт с ним."""
        ball, flash = self.thing(size=2.0, lift=-30.0), self.thing(size=1.5)
        show = self.show(ball)
        self.show(flash)                                       # ей — те же заглушки сетки
        show.kit.thing = lambda p: flash if p == 'вспышка.ao' else ball
        show.kit.riders = lambda p: ['вспышка.ao'] if p == 'шар.ao' else []
        show.play('шар.ao', lambda t: ([10.0 * t, 0.0, 0.0], (0.0, 0.0, 0.0, 1.0)), 2.0, [('start', 0.0, 0.8)], 3.0, pace=2.0)
        (own, carried) = (state for _kind, _start, (_skins, state) in show.items)
        self.assertEqual((carried(1.99), carried(2.41)), (None, None))
        self.assertEqual((own(2.2)['scale'], carried(2.2)['scale']), (6.0, 9.0))
        self.assertEqual(carried(2.2)['origin'].tolist(), own(2.2)['origin'].tolist())

    def test_sides_of_their_own(self):
        """Файл предмета задаёт размер и по одной стороне (x_scale): стая летучих мышей Бахлака вдвое уже. Сужены и сетка, и место костей; связки
        до recipe 5 рисовались без этого."""
        for recipe, want in ((4, 6.0), (5, 3.0)):
            th = self.thing(size=2.0, sides=(0.5, 1.0, 1.0), _clip=lambda clip: None, track=lambda clip: (None, 30.0, 30.0), values=lambda spans: None)
            show = self.show(th)
            show.kit.lib.recipe = recipe
            show.stay('стая.ao', np.array([50.0, 0.0, 0.0]), 1.0, th.spans(), size=3.0)
            (_kind, _start, (_skins, state)), = show.items
            got, plain = state(2.0), D.CARD['pos']
            self.assertEqual((got['scale'], got['grow']), (6.0, None if recipe < 5 else (0.5, 1.0, 1.0)))
            np.testing.assert_allclose(got['local'], plain * [want / 6.0, 1.0, 1.0])
        with mock.patch.object(bc, 'ao_chain', lambda files, ao: ['version 3\nclient\n{\n\tAnimatedRender\n\t{\n\t\tx_scale = 0.500000\n\t\tz_scale = 2\n\t}\n}\n']):
            th = F.Thing(types.SimpleNamespace(files=None, reader=None, lib=types.SimpleNamespace(recipe=1)), 'стая.ao')
        self.assertEqual((th.size, th.sides), (1.0, (0.5, 1.0, 2.0)))
        th = self.thing(size=1.0, _clip=lambda clip: None, track=lambda clip: (None, 30.0, 30.0), values=lambda spans: None)      # разный размер по осям называет и событие
        show = self.show(th)
        show.kit.lib.recipe = 5
        show.play('дуга.ao', lambda t: (np.zeros(3), (0.0, 0.0, 0.0, 1.0)), 1.0, th.spans(), 2.0, axes=(0.5, 1.0, 0.5))
        (_kind, _start, (_skins, state)), = show.items
        np.testing.assert_allclose(state(1.5)['local'], D.CARD['pos'] * [0.5, 1.0, 0.5])

    def test_object_turns_its_own_picture(self):
        """Предмет сам поворачивает и сдвигает свою картинку (AnimatedRender). Огненная стена Дрейвена: полоса огня в файле тянется от начала назад,
        а в бою лежит поперёк хода, серединой на предмете; едет она вбок и смотрит вбок. До recipe 5 эти числа не читались."""
        text = 'version 3\nclient\n{\n\tAnimatedRender\n\t{\n\t\tz_rotation = -1.5707963\n\t\tx_translation = 100.000000\n\t\tz_translation = -20\n\t}\n}\n'
        with mock.patch.object(bc, 'ao_chain', lambda files, ao: [text]):
            wall = F.Thing(types.SimpleNamespace(files=None, reader=None, lib=types.SimpleNamespace(recipe=1)), 'стена.ao')
        self.assertEqual((wall.spin, wall.shift, wall.lift), ((0.0, 0.0, -1.5707963), (100.0, 0.0, 0.0), -20.0))

        def row(turn):
            at, q = wall.seat((5.0, -300.0, 0.0), F.stand(turn))
            return (np.array([[0.0, 0.0, 0.0], [0.0, -200.0, 0.0]]) @ G.quat_rows(q[None]).reshape(3, 3) + at).round(3).tolist()
        self.assertEqual(row(0), [[105.0, -300.0, 0.0], [-95.0, -300.0, 0.0]])          # смотрит вперёд: полоса поперёк, середина на предмете
        self.assertEqual(row(90), [[5.0, -200.0, 0.0], [5.0, -400.0, 0.0]])             # смотрит вбок: полоса вдоль удара
        for recipe, want in ((4, [50.0, 0.0, 0.0]), (5, [150.0, 0.0, 0.0])):
            th = self.thing(size=2.0, spin=wall.spin, shift=wall.shift, _clip=lambda clip: None, track=lambda clip: (None, 30.0, 30.0), values=lambda spans: None)
            show = self.show(th)
            show.kit.lib.recipe = recipe
            show.stay('стена.ao', np.array([50.0, 0.0, 0.0]), 1.0, th.spans())
            (_kind, _start, (_skins, state)), = show.items
            got, plain = state(2.0), D.CARD['pos']
            np.testing.assert_allclose(got['origin'], want, atol=1e-4)
            np.testing.assert_allclose(got['local'], plain if recipe < 5 else np.stack([plain[:, 1], -plain[:, 0], plain[:, 2]], 1), atol=1e-4)
            self.assertEqual(show.kit.lib.skipped, {})
        th.spin = (0.1, 0.0, 1.0)                                                       # вокруг двух осей: порядок не проверен — петля говорит
        self.assertTrue(show._seated(th))
        self.assertEqual(list(show.kit.lib.skipped), [(th.path, 'повёрнут вокруг нескольких осей')])

    def test_ground_grows_with_the_wave(self):
        """Земля после удара растёт от середины, пока идёт волна, и накрывает свою долю круга; частиц в ней сразу на весь размер. Лежит свой
        срок и гаснет своей анимацией; если петля кончается раньше, лежит до её конца."""
        th, seen = self.thing(size=1.0, _clip=lambda clip: None), []
        th.views, th.clips = {'fadein': 1, 'loop': 1}, {}
        th.spans = lambda clips=None, until=None, end=None: seen.append((clips, round(until, 3), end)) or [('loop', 0.0, until)]
        th.track, th.values = lambda clip: (None, 0.0, 0.5), lambda spans: None
        show = self.show(th)
        show.kit.lib.recipe = 5
        left = {'path': 'иней.ao', 'end': 'fadeout', 'size': 4.0, 'grow': (0.5, 2.5), 'shape': (0.75, 1.0, 0.0), 'long': 3.0}
        show.lie(left, np.array([50.0, 0.0, 0.0]), 1.0, (0.0, 0.0, 0.0, 1.0), 9.0)
        show.lie(left, np.array([50.0, 0.0, 0.0]), 7.0, (0.0, 0.0, 0.0, 1.0), 9.0)
        self.assertEqual(seen, [(['fadein', 'loop'], 3.0, 'fadeout'), (['fadein', 'loop'], 2.0, None)])
        state = show.items[0][2][1]
        self.assertEqual([round(state(t)['scale'], 3) for t in (1.0, 1.5, 2.5, 3.5, 3.9)], [0.004, 0.004, 2.0, 4.0, 4.0])
        self.assertEqual(state(2.0)['shape'], (0.75, 1.0, 0.0))
        place = X.Place(scale=(2.0, 2.0, 2.0), full=(4.0, 4.0, 4.0), shape=(0.75, 1.0, 0.0))
        self.assertEqual((X.count_by('10*Scale', None, place), X.count_by('10*Scale', None, X.Place(scale=(2.0, 2.0, 2.0)))), (40, 20))
        env = X.Env()
        ask = lambda: answer(graph([('GroundEffectShape', 0, '', {})]), ('GroundEffectShape', 0, ''), None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=5))['output'].a.ravel().tolist()
        self.assertEqual(ask(), [1.0, 1.0, 0.0])
        env.place = place
        self.assertEqual(ask(), [0.75, 1.0, 0.0])
        env.shape = (0.5, 1.0, 0.0)                            # у сетки места испускателя нет — своё называет она сама
        self.assertEqual(ask(), [0.5, 1.0, 0.0])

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
        kit = types.SimpleNamespace(files=types.SimpleNamespace(text=lambda p: texts[p.lower()]), lib=types.SimpleNamespace(recipe=3))
        lamps = lambda *dark: F.lamps_on(kit, 'босс.ao', [], ['head', 'jaw'], lambda t: np.zeros(3), 2.0, dark)
        self.assertEqual([len(lamps()), len(lamps('head')), len(lamps('jaw')), len(lamps('head', 'jaw'))], [2, 1, 1, 0])
        self.assertRaises(KeyError, lamps, 'tail')

    def test_lamp_switched_on_by_the_scenario(self):
        """effects.lamps: источник, который в бою включает сценарий, горит в названном состоянии весь круг; один объект, прикреплённый
        дважды, включается один раз; место — точка на кости. Нет такого источника или состояния — отказ."""
        block = 'Lights { light = "point" bone_name = "камень" state = "off" colour = "0.003 0 0" radius = 150 state = "on" colour = "3 0 0" radius = 150 } '
        kit = types.SimpleNamespace(files=types.SimpleNamespace(text=lambda p: 'client { ' + block * 2 + '}'), lib=types.SimpleNamespace(recipe=3))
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

    def test_layer_on_the_floor_keeps_all_its_points(self):
        cam, fine = D.Camera([0, 0, 100], 1700.0, [0.0, 0.0, 0.0]), 96
        rough = np.arange((fine // 2) ** 2)
        floor = cam.floor_at(rough, fine // 2)
        self.assertTrue(np.allclose(floor, cam.floor_depth(fine // 2).ravel()))
        y, x = rough // (fine // 2) * 2, rough % (fine // 2) * 2
        pix = np.concatenate([(y + b) * fine + x + a for b in (0, 1) for a in (0, 1)])
        z, deep = np.tile(floor, 4), cam.floor_depth(fine).ravel()[pix]
        self.assertGreater((z >= deep + 0.35).mean(), 0.4)                   # нижние точки квадратов ушли бы под пол
        self.assertTrue((D.sloped(z, z, pix, cam, fine) < deep + 0.35).all())
        self.assertTrue(np.array_equal(D.sloped(z - 50, z - 50, pix, cam, fine), z - 50))      # дым над полом — как был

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

    def test_hot_spark_has_no_halo(self):
        """Раскалённая искра тоньше двух точек экрана игры — белая, но не ярче: ореола вокруг неё на записях боёв нет. Искра толще, длинная нить,
        сетка и прежние номера рисования — как были."""
        side, (cam, floor), n = 200, self.flat(), 60
        at = np.random.default_rng(5).uniform(-150, 150, (n, 2))
        def hottest(recipe, wide, long, mode='AlphaBlend', mesh=D.CARD):
            store = shop(искра=[paint_of({'overriden_blend_mode': mode, 'lighting_disabled': True}, AlbedoColor=(0, 0, 0, 1), EmissiveColor=(20, 40, 300, 1))])
            store.recipe, store.hall, store.hue = recipe, 1.0, None
            snap = {'pos': np.concatenate([at, np.full((n, 1), -5.0)], 1), 'size': np.array([[long, wide]] * n), 'angle': np.linspace(0, 3, n), 'chance': np.zeros(n), 'colour': np.ones((n, 4)), 't': 0.0, 'start': 0.0}
            fr = D.Frame(np.zeros((side * side, 3), np.float32), floor.copy(), cam, side, 1.0, None)
            fr.add([D.Swarm(store, mesh, 'искра')], None, snap)
            fr.finish()
            return np.round((fr.colour + fr.extra).max(0), 3).tolist()
        for mode in ('AlphaBlend', 'Additive', 'PremultipliedAlphaBlend'):
            self.assertEqual(hottest(5, 0.87, 6.75, mode), [1.0, 1.0, 1.0], mode)
            for case in ((4, 0.87, 6.75), (5, 3.0, 6.75), (5, 0.87, 60.0)):      # прежний номер, толще, длинная нить
                self.assertGreater(hottest(*case, mode)[2], 50.0, (mode, case))
        self.assertGreater(hottest(5, 0.87, 6.75, mesh=dict(D.CARD))[2], 50.0)      # не карточка, а чья-то сетка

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

    def test_trail_hurries_after_the_hit(self):
        """Снаряд упал (t1) — время его ленты идёт в update_speed_multiplier_on_death раз быстрее: остаток гаснет, а не висит весь свой срок. До
        падения лента та же; у прежних связок (recipe < 4) поле не читается."""
        side, (cam, floor) = 200, self.flat()
        path = lambda x: np.array([300.0 * x - 150, 0.0, -1.0])
        bones = lambda x: np.array([[300.0 * x - 150, y, -1.0] for y in (-20.0, 20.0)])
        for recipe, left in ((5, 30.0), (4, 30.0), (3, 120.0)):
            for kind, way in ((D.Trail, path), (D.Ribbon, bones)):
                lib = shop(лента=[paint_of(SHINE, EmissiveColor=(1, 1, 1, 1))])
                lib.recipe, lib.hall, lib.tint, lib.hue = recipe, 0.2, {}, None
                layer = {'material': 'лента', 'segment_duration': '0.5', 'update_speed_multiplier_on_death': '4', 'scale': (np.array([0.0, 1.0]), np.array([20.0, 20.0]) if kind is D.Trail else np.ones(2))}
                long = lambda t: (lambda f: 0.0 if f is None else (np.ptp(f['pix'] % side) + 1) * 2)(kind(lib, layer, 3).shade(None, {'t': t, 't0': 0.0, 't1': 1.0, 'path': way}, cam, side, floor, 1.0, None))
                with self.subTest(recipe=recipe, kind=kind.__name__):
                    self.assertAlmostEqual(long(1.0), 150.0, delta=6)
                    self.assertAlmostEqual(long(1.1), left, delta=6)          # 0,1 с после падения: ушло 0,4 с её срока вместо 0,1
                    self.assertEqual(long(1.13), 0.0 if recipe > 3 else long(1.13))

    def test_ribbon_knows_its_ends(self):
        """Граф узнаёт у ленты, какую долю её точка отстоит от свежего конца и сколько лента прошла от своего начала: маска, прозрачная у конца, гасит конец, а не всю ленту."""
        side, (cam, floor) = 200, self.flat()
        asks = lambda what: graph([(what, 0, 'Texturing', {}), ('ConstantFloat', 0, '', {'parameters': [{'value': 0.01}]}), ('Multiply', 0, '', {}), ('EmissiveColor', 0, 'Texturing', {})],
                                  [((what, 0, 'output', 'Texturing'), ('Multiply', 0, 'a', '')), (('ConstantFloat', 0, 'output'), ('Multiply', 0, 'b', '')), (('Multiply', 0, 'output'), ('EmissiveColor', 0, 'input', 'Texturing'))])

        def ends(recipe, what, kind, path, **more):
            """Свечение ×100 у старого конца и у свежего; лента длиной 200 идёт слева направо в осях игры, а кадр зеркальный."""
            lib = shop(лента=[asks(what)])
            lib.recipe, lib.hall, lib.tint, lib.hue = recipe, 0.2, {}, None
            f = kind(lib, {'material': 'лента', 'segment_duration': '5', **more}, 3).shade(None, {'t': 1.0, 't0': 0.0, 't1': 1.0, 'path': path}, cam, side, floor, 1.0, None)
            x, red = f['pix'] % side, f['glow'][:, 0]
            return [round(float(red[near].mean()) * 100) for near in (x == x.max(), x == x.min())]
        wide = {'scale': (np.array([0.0, 1.0]), np.array([30.0, 30.0]))}
        for kind, path, more in ((D.Ribbon, lambda x: np.array([[200 * x - 100, y, -1.0] for y in (-30.0, 30.0)]), {}),
                                 (D.Trail, lambda x: np.array([200 * x - 100, 0.0, -1.0]), wide)):
            told = {what: [ends(recipe, what, kind, path, **more) for recipe in (3, 4, 5)] for what in ('InputTrailGradient', 'InputTrailStartDistance')}
            for what, (old, fresh) in (('InputTrailGradient', (1, 0)), ('InputTrailStartDistance', (0, 200))):
                self.assertEqual(told[what][0], [0, 0])
                for got in told[what][1:]:
                    np.testing.assert_allclose(got, (old, fresh), atol=3)
        self.assertEqual([D.behind_tip(np.array(x)).tolist() for x in ([0.0, 5.0, 20.0], [0.0, 0.0])], [[0.0, 0.25, 1.0], [1.0, 1.0]])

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
        lib = types.SimpleNamespace(recipe=1, engine=lambda *names: [], material=lambda path: [], gain={}, shade={}, soft={}, lamp={}, bright={}, veil={}, away={}, over=None, above=0.0)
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
            p.mode, p.mesh, p.path, p.lib = mode, mesh, 'камень.mat', types.SimpleNamespace(shade=shade, bright={}, veil={}, away={}, over=None, above=0.0, recipe=3)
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
        def spot(burnt, tilt=0.0, over=1.0, floor=(0.03, 0.04, 0.05), mode='AlphaBlend', recipe=None, shine=0.04):
            put = lambda i, *v: ('ConstantFloat4', i, '', {'parameters': [{'value': list(v)}]})
            g = graph([('SampleTileGroundTexture', 0, '', {}), put(0, burnt, burnt, burnt, 1.0), put(1, tilt, 0.0, 1.0, 0.0), put(2, shine, shine, shine, 0.0), ('Multiply4', 0, '', {}),
                       ('AlbedoColor', 0, 'Texturing', {}), ('TbnNormal', 0, 'Texturing', {}), ('SpecularColor', 0, 'Texturing', {})],
                      [(('SampleTileGroundTexture', 0, 'rgba'), ('Multiply4', 0, 'a', '')), (('ConstantFloat4', 0, 'output'), ('Multiply4', 0, 'b', '')),
                       (('Multiply4', 0, 'output'), ('AlbedoColor', 0, 'input', 'Texturing')), (('ConstantFloat4', 1, 'output'), ('TbnNormal', 0, 'input', 'Texturing')),
                       (('ConstantFloat4', 2, 'output'), ('SpecularColor', 0, 'input', 'Texturing'))])
            pos, side = np.array([[-90.0, -90, 0], [90, -90, 0], [90, 90, 0], [-90, 90, 0]]), 64
            lib = shop(след=[g])
            lib.over, lib.ground, lib.recipe = over, (0.0125, 0.0135, 0.0165), recipe or lib.recipe
            fr = D.Frame(np.tile(np.array([floor]), (side * side, 1)), np.full(side * side, 1e9), self.cam, side, 1.0, None)
            fr.add([D.Skin(lib, {'pos': pos, 'uv': np.zeros((4, 2)), 'nrm': np.tile([0.0, 0.0, -1.0], (4, 1)), 'tan': np.tile([1.0, 0, 0, 1], (4, 1)), 'tri': np.array([[0, 1, 2], [0, 2, 3]]), 'cuts': None},
                           'след', mode=mode)], None, {'local': pos, 'origin': [0.0, 0.0, 0.0], 't': 0.0, 'start': 0.0})
            x, y = self.cam.screen(np.array([[10.0, 0.0, 0.0]]), side)[0, :2]
            return fr.finish()[int(y) * side + int(x)]
        np.testing.assert_allclose(spot(1.0), [0.03, 0.04, 0.05], rtol=1e-3)
        np.testing.assert_allclose(spot(1.0, tilt=0.7), [0.03, 0.04, 0.05], rtol=1e-3)
        self.assertLess(spot(0.3)[1], 0.03)
        self.assertGreater(abs(spot(0.3, tilt=0.7)[1] / spot(0.3)[1] - 1), 0.03)          # где земля зачернена, рельеф виден
        self.assertLess(spot(1.0, over=None)[1], 0.03)
        # камень цвета земли — вещь, а не рисунок на ней: его грань светлее или темнее пола (recipe 5), прежде он лежал ровным пятном
        flat, stone = (spot(1.0, tilt=0.7, mode='Opaque', recipe=r)[1] for r in (4, 5))
        self.assertAlmostEqual(float(flat), 0.04, places=4)
        self.assertGreater(abs(stone / 0.04 - 1), 0.1)
        np.testing.assert_allclose(spot(1.0, mode='Opaque', recipe=5, shine=0.0), [0.03, 0.04, 0.05], rtol=1e-3)      # верх камня без блика — как пол рядом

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
        for bad in (0, 6, '2', None):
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
        fog = {'at': 0.0, 'ao': 'туман.ao', 'places': 'мишени', 'clips': ['стоит', 'стоит'], 'seam': 0.4, 'why': '…'}
        self.assertEqual(F.shot_of(g, fog, self.PLACES)['seam'], 0.4)
        for bad in (dict(fog, seam=0), dict(fog, seam=0.9), dict(fog, at=0.2), dict(fog, until='y'), dict(fog, appear=0.2), dict(one, seam=0.4)):
            self.assertRaises(KeyError, F.shot_of, g, bad, self.PLACES)
        for bad in (dict(one, after=0.2), dict(ray, after=0.2), dict(one, places='нет'), dict(one, object='Нет'), dict(one, misc='Выход'), dict(one, sizes=2), dict(ray, size=2), dict(ray, projectile='Нет'), dict(one, ring=9, then='взрыв.ao'),
                    dict(one, light=dict(light, rgbb=1)), {'event': 'x', 'projectile': 'Луч', 'places': 'мишени', 'turn': 20}):
            self.assertRaises(KeyError, F.shot_of, g, bad, self.PLACES)
        for bad in ({'at': []}, {'at': [[1, 2]]}, {'at': [[1]], 'why': '…'}, {'at': [[1, 2]], 'why': '…', 'r': 1}):
            self.assertRaises(KeyError, F.places_of, {'places': {'x': bad}})

    def played(self, what, hits, events=(), size=1.0):
        """Что settle просит поставить и куда запустить: [(файл, место, начало, отрезки или скорость, размер)]."""
        out, thing = [], types.SimpleNamespace(spans=lambda clips=None, until=None, end=None: (tuple(clips or ()), until, end), moment=lambda name, spans: 0.2)
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing),
                                     stay=lambda path, at, t, spans, turn=None, light=None, appear=None, size=1.0, packs=(): out.append((path, at.tolist(), round(t, 3), spans, size)),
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
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing, lib=types.SimpleNamespace(recipe=3)), play=lambda path, place, t, spans, size, pace, ember=None: got.append((path, place(0)[0].tolist(), t, spans, size, round(pace, 3), *[ember] * bool(ember))))
        e = {'filename': 'лавка.ao', 'animation': 'onact', 'time': 0.5, 'end_time': 4.5, 'offset': {'translation': [0.0, -50.0, 0.0]}}
        F.carry(show, e, lambda t: np.array([1.0, 0.0, 0.0]), 0.5, 4.5, 2.0)
        F.carry(show, dict(e, speed_type='Stretch'), lambda t: np.zeros(3), 0.5, 4.5, 1.0)
        self.assertEqual(got[0], ('лавка.ao', [1.0, -100.0, 0.0], 0.5, [('onact', 0.0, 1.0)], 2.0, 1.0))
        self.assertEqual(got[1][5], 0.25)
        F.carry(show, e, lambda t: np.array([1.0, 0.0, 0.0]), 0.5, 4.5, 2.0, by=[3.0, -10.0], light={'rgb': 'свет'})
        self.assertEqual(got[2][1], [7.0, -120.0, 0.0])
        self.assertEqual((len(got[0]), got[2][6]), (6, {'rgb': 'свет'}))
        self.assertRaises(ValueError, F.carry, show, dict(e, **{'from': {'parent_bone': 'hand'}}), lambda t: np.zeros(3), 0.5, 4.5, 1.0)

    def test_leaned_object(self):
        """Дуга удара Дрейвена сверху: по файлу — вокруг него по полу, от правого плеча сзади (135°) через перёд к левому сзади; с поворотом события
        начинается сзади на уровне корня, проходит над головой и приходит в пол перед ним. Оси игры: вперёд −y, вверх −z. Связкам, снятым раньше,
        повёрнутое — отказ, и на кости тоже."""
        got = []
        def show(recipe):
            thing = types.SimpleNamespace(spans=lambda clips=None, until=None: [(clips[0], 0.0, 1.5)])
            return types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing, lib=types.SimpleNamespace(recipe=recipe)), play=lambda path, place, *rest, **more: got.append((place(0.0)[1], rest)))
        e = {'filename': 'дуга.ao', 'animation': 'attack_270', 'time': 2.551, 'end_time': 2.677, 'speed_type': 'Stretch', 'from': {'parent_bone': '<root>'},
             'offset': {'rotation': [-1.5709999799728394, 0.0, -0.7853999733924866], 'scale': [2.0, 2.0, 2.0]}}
        F.carry(show(5), e, lambda t: np.zeros(3), 2.551, 2.677, 1.0)
        (turn, (_start, _spans, size, pace)), = got
        self.assertEqual((size, round(pace, 2)), (2.0, 11.9))
        k = math.sqrt(0.5)
        for deg, want in ((135, (0, 1, 0)), (180, (0, k, -k)), (225, (0, 0, -1)), (270, (0, -k, -k)), (315, (0, -1, 0)), (405, (0, 0, 1))):
            spot = [[math.cos(math.radians(deg)), math.sin(math.radians(deg)), 0.0]]
            np.testing.assert_allclose(G.quat_rotate(np.array(spot), np.array([turn]))[0], want, atol=2e-3, err_msg=str(deg))
        self.assertRaises(ValueError, F.carry, show(4), e, lambda t: np.zeros(3), 2.551, 2.677, 1.0)
        self.assertRaises(ValueError, F.carry, show(4), dict(e, **{'from': {'parent_bone': 'ладонь'}}), lambda t: np.zeros(3), 2.551, 2.677, 1.0)
        np.testing.assert_allclose(F.leaned((0.0, 0.0, 0.0)), (0.0, 0.0, 0.0, 1.0))
        np.testing.assert_allclose(G.quat_rotate(np.array([[0.0, -1.0, 0.0]]), np.array([F.leaned((0.0, 0.0, math.pi / 2))]))[0], (1.0, 0.0, 0.0), atol=1e-9)      # orientation: +90° — влево от босса

    def test_placed_object_by_its_event(self):
        """Событие AnimatedObject говорит о предмете размер (по осям), поворот, сдвиг и темп; вместо числа бывает промежуток — тогда число своё у
        каждого зерна, а доля размера одна на все оси. Незнакомое поле и зеркальный предмет — отказ."""
        e = {'type': 'AnimatedObjectEventType', 'time': 0.1, 'ao_type': 'пыль.ao', 'id': 7, 'inherit_speed': True}
        plain = F.put_by('рывок', e, 7)
        self.assertEqual((plain['offset'].tolist(), plain['scale'].tolist(), plain['orientation'], plain['speed']), ([0.0, 0.0], [1.0, 1.0, 1.0], 0.0, 1.0))
        loose = dict(e, min_offset=[-5.0, 10.0], max_offset=[5.0, 20.0], min_scale=[0.5, 0.5, 1.0], max_scale=[1.0, 1.0, 2.0], min_orientation=-3.0, max_orientation=3.0, min_speed=1.0, max_speed=1.2)
        a, b, c = (F.put_by('рывок', loose, 7, k) for k in (100, 100, 200))
        self.assertEqual({k: np.asarray(v).tolist() for k, v in a.items()}, {k: np.asarray(v).tolist() for k, v in b.items()})
        self.assertNotEqual(a['orientation'], c['orientation'])
        for got in (a, c):
            self.assertTrue((np.abs(got['offset'] - [0.0, 15.0]) <= 5.0).all() and 1.0 <= got['speed'] <= 1.2 and abs(got['orientation']) <= 3.0)
            np.testing.assert_allclose(got['scale'], got['scale'][0] * np.array([1.0, 1.0, 2.0]))
        self.assertEqual((F.grown([2.0, 2.0, 2.0]), F.grown([1.0, 2.0, 1.0])), ((2.0, None), (2.0, (0.5, 1.0, 0.5))))
        with self.assertRaisesRegex(ValueError, 'рывок ставит пыль.ao, а у события angle_offset'):
            F.put_by('рывок', dict(e, angle_offset=1.0), 7)
        self.assertRaises(ValueError, F.put_by, 'рывок', dict(e, scale=[-1.0, 1.0, 1.0]), 7)
        self.assertEqual([[F.played({k: 1.0}, r, 1.0) for r in (4, 5)] for k in ('speed', 'min_scale', 'min_orientation', 'min_offset')], [[False, True]] * 4)

    def test_object_dropped_from_a_bone(self):
        """Объект без конца на кости — пыль из-под ладони — остаётся там, где кость была в этот миг: босс уходит, а пыль стоит. Смещение —
        в осях кости, масштаб — свой."""
        got = []
        thing = types.SimpleNamespace(spans=lambda clips=None, until=None: [(clips and clips[0], 0.0, 1.0)])
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing, lib=types.SimpleNamespace(recipe=3)), play=lambda path, place, t, spans, size, pace, ember=None: got.append((np.round(place(9.0)[0], 6).tolist(), t, spans, size, pace)))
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
                                     play=lambda path, place, t, spans, size, ember, packs=(): (self.lit.append(ember), out.append((path, round(t, 3), spans, at(lambda x: place(x)[0], t), size))))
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
        faces = []                                                                      # предмет в пути смотрит, куда сказано: turn; без него — вперёд
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: types.SimpleNamespace(spans=lambda *a: ())), play=lambda path, place, *a, **k: faces.append(np.round(place(10.0)[1], 6).tolist()))
        for more in ({}, {'turn': 90}, {'turn': -90}):
            F.stretch(show, read({'event': 'x', 'misc': 'Искры', 'way': 'путь', **more}), [{'time': 0.0}], [], np.zeros(3), 0.0, None)
        side = round(math.sqrt(0.5), 6)
        self.assertEqual(faces[::2], [[0.0, 0.0, 0.0, 1.0], [0.0, 0.0, side, side], [0.0, 0.0, -side, side]])
        self.assertRaises(KeyError, read, {'event': 'x', 'beam': 'Луч', 'from': 'пасть 1', 'to': 'в точку', 'turn': 90})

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

    def test_softer_picture_of_the_rule(self):
        """soft записи effects.shade: на сколько уровней мягче рисунок; без него отпечаток прежний, лишнее число — отказ."""
        one = {'material': 'a.mat', 'part': 0.3, 'why': 'запись боя'}
        files, said = self.told([{'shade': [one]}, {'shade': [dict(one, soft=2)]}, {'shade': [dict(one, soft=3)]}])
        self.assertNotIn('soft', json.loads(said[0]))
        self.assertEqual((len(set(said)), json.loads(said[1])['soft']), (3, [['a.mat', 2.0]]))
        self.assertEqual([F.soft_of({}), F.soft_of({'shade': [one]}), F.soft_of({'shade': [dict(one, soft=1.5)]})], [{}, {}, {'a.mat': 1.5}])
        for bad in (0, -1, 5):
            self.assertRaises(KeyError, F.shade_of, files, {'shade': [dict(one, soft=bad)]})

    def test_lamps_past_a_layer(self):
        """lamps записи effects.shade: доля света ламп; ноль — лампа слоя не касается, без записи — весь свет и прежний отпечаток."""
        one = {'material': 'a.mat', 'part': 0.3, 'why': 'запись боя'}
        files, said = self.told([{'shade': [one]}, {'shade': [dict(one, lamps=0)]}, {'shade': [dict(one, lamps=0.5)]}])
        self.assertNotIn('lamps', json.loads(said[0]))
        self.assertEqual((len(set(said)), F.lamps_of({'shade': [dict(one, lamps=0)]}), F.lamps_of({'shade': [one]})), (3, {'a.mat': 0.0}, {}))
        for bad in (1, -0.1):
            self.assertRaises(KeyError, F.shade_of, files, {'shade': [dict(one, lamps=bad)]})
        look, n = np.float32([[0.0, 0.0, 500.0]]), np.float32([[0.0, 0.0, 1.0]])
        camera = types.SimpleNamespace(sun=np.float32([0.0, 0.0, 1.0]), pos=np.float32([0.0, 0.0, 500.0]), lamps=[(np.zeros(3) + [0, 0, 100.0], np.array([1.0, 0.5, 0.2]), 300.0)])
        get = lambda key, k: {'WorldNormal': n}.get(key, np.zeros((1, k), np.float32))
        full, half, none = (D.Pass._light(get, {}, np.ones((1, 3), np.float32), look, camera, 0.1, lamp=x) for x in (None, 0.5, 0.0))
        dark = D.Pass._light(get, {}, np.ones((1, 3), np.float32), look, types.SimpleNamespace(sun=camera.sun, pos=camera.pos, lamps=()), 0.1)
        np.testing.assert_allclose(none, dark, rtol=1e-5)
        np.testing.assert_allclose(half - dark, (full - dark) / 2, rtol=1e-4)

    def test_groups_written_in_the_mesh(self):
        """Группы костей, которых в .ao нет, — из сетки, но только с recipe 3: снятые раньше связки остаются как есть. Группа из .ao важнее."""
        body, real = types.SimpleNamespace(groups={'grp_head': ['своя']}), {'grp_head': ['head'], 'grp_l_palm': ['L_wrist']}
        rig = {'grp_head': ['из разметки'], 'grp_segment_1': ['segment_1']}          # .amd — только с recipe 4 и только недостающие
        with mock.patch.object(bc, 'skin_groups', lambda files, ao: dict(real)), mock.patch.object(bc, 'rig_groups', lambda files, ao: dict(rig)):
            got = [F.groups_in(None, body, own, {'AOFiles': ['босс.ao']}) for own in ({}, {'recipe': 2}, {'recipe': 3}, {'recipe': 4})]
        mesh = {'grp_head': ['своя'], 'grp_l_palm': ['L_wrist']}
        self.assertEqual(got, [body.groups, body.groups, mesh, {**mesh, 'grp_segment_1': ['segment_1']}])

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
        only = types.SimpleNamespace(text={**texts, 'fx/плащ.epk': texts['fx/тело.epk']}.__getitem__)      # в паках одни частицы: у новых боссов это не отказ
        self.assertEqual(F.worn_of(only, kind, True, True), [])
        self.assertRaises(KeyError, F.worn_of, only, kind)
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

    def test_a_frame_is_counted_again_when_a_graph_falls_out(self):
        """Граф с незнакомым узлом выбывает посреди кадра: этот кадр считается заново, без него, — как все следующие. У связок, принятых
        раньше (recipe до 5), всё как было."""
        for recipe, counts in ((5, 2), (4, 1)):
            lib, turns = types.SimpleNamespace(fell=0, recipe=recipe), []

            def drawn(*_a):
                turns.append(1)
                lib.fell += len(turns) == 1
                return len(turns)
            with mock.patch.object(F, 'drawn', drawn):
                self.assertEqual(F.draw(None, 0, [], types.SimpleNamespace(kit=types.SimpleNamespace(lib=lib))), counts)

    def test_surroundings_cross_the_seam(self):
        """Туман вокруг героя стоит всю петлю: на стыке прежний гаснет, пока проступает новый, и вместе они не реже одного."""
        what = (['туман'], lambda t: {'fade': 1.0, 't': t})
        show = types.SimpleNamespace(worn=set(), seams={id(what): 0.4}, items=[('сетка', 0.0, what)])
        scene = types.SimpleNamespace(count=30, fps=30.0)
        rows = [[(x[2]['t'], x[3]) for x in F.todo(show, scene, i, None)] for i in range(30)]
        whole = [1.0 - np.prod([1.0 - a for _t, a in row]) for row in rows]
        self.assertGreater(min(whole), 0.93)                                    # плотность на стыке почти не проседает
        self.assertEqual([round(t, 3) for t, _a in rows[0]], [1.0])             # первый кадр продолжает последний, а не начинает заново
        self.assertEqual([len(r) for r in rows[1:12]], [2] * 11)
        self.assertEqual([r for r in rows[12:] if len(r) != 1 or r[0][1] != 1.0], [])
        old = [a for row in rows[:12] for t, a in row if t >= 1.0]
        self.assertTrue(all(a >= b for a, b in zip(old, old[1:])))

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


class ChimeraNodesTest(unittest.TestCase):
    """Горящая и ядовитая земля Грессор-Кула: узлы, разобранные на нём (effect_graph.SINCE с номером 5), и цепочки в формуле."""

    def test_unknown_to_older_bundles(self):
        for name in ('ReadParticleEmitterInverseTransform', 'SampleInputTextureGradUv', 'SampleFlowMaterial3'):
            self.assertEqual(G.SINCE[name], 5)
            with self.assertRaises(G.NoNode):
                answer(graph([(name, 0, '', {})]), (name, 0, ''), None, None, types.SimpleNamespace(skip=lambda *a: None, recipe=4))

    def test_point_in_the_axes_of_the_emitter(self):
        """Обратное место испускателя: точка мира снова становится точкой в его осях."""
        env = X.Env()
        env.place = env.was = X.Place([10.0, 0.0, -5.0], [0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)], (2.0, 2.0, 4.0))
        names = ('translation', 'rotation', 'scale')
        for local in ([3.0, 0.0, 0.0], [1.0, -2.0, 0.5]):
            world = G.quat_rotate(np.array([local]) * env.place.scale, env.place.rot[None]) + env.place.pos
            g = graph([('ConstantFloat3', 0, '', {'parameters': [{'value': world[0].tolist()}]}), ('ReadParticleEmitterInverseTransform', 0, '', {}), ('TransformFromDecomposedInverse', 0, '', {})],
                      [(('ConstantFloat3', 0, 'output'), ('TransformFromDecomposedInverse', 0, 'input', ''))] +
                      [(('ReadParticleEmitterInverseTransform', 0, n), ('TransformFromDecomposedInverse', 0, n, '')) for n in names])
            np.testing.assert_allclose(answer(g, ('TransformFromDecomposedInverse', 0, ''), None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=5)).a, [local], atol=1e-5)

    def test_picture_with_a_borrowed_grain(self):
        """Мелкость рисунка — по grad_uv, а место в нём — по uv: полярная развёртка на своём шве рвётся."""
        env, seen = X.Env(), []
        env.sample = lambda run, tex, uv, d, lod, edges=(False, False), by=None: seen.append((uv.tolist(), by.tolist(), lod)) or np.ones((1, 4), np.float32)
        g = graph([('InputTexture', 0, '', {'parameters': [{'path': 'a.dds'}]}), ('ConstantFloat2', 0, '', {'parameters': [{'value': [0.25, 0.5]}]}), ('ConstantFloat2', 1, '', {'parameters': [{'value': [4.0, 8.0]}]}),
                   ('SampleInputTextureGradUv', 0, '', {})],
                  [(('InputTexture', 0, 'out_texture'), ('SampleInputTextureGradUv', 0, 'in_texture', '')), (('ConstantFloat2', 0, 'output'), ('SampleInputTextureGradUv', 0, 'uv', '')),
                   (('ConstantFloat2', 1, 'output'), ('SampleInputTextureGradUv', 0, 'grad_uv', ''))])
        with mock.patch.object(G, '_picture', lambda run, p: ('рисунок',)):
            answer(g, ('SampleInputTextureGradUv', 0, ''), None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=5))
        self.assertEqual(seen, [([[0.25, 0.5]], [[4.0, 8.0]], None)])

    def test_scraps_cover_the_plane(self):
        """Лоскуты внахлёст: доли трёх ближних середин — всегда целое, сама точка — их же смесь, дальше стороны треугольника середин нет."""
        p = np.random.default_rng(3).uniform(-7, 7, (4000, 2))
        got = G.scraps_at(p)
        parts = np.concatenate([part for _middle, part in got], 1)
        self.assertGreaterEqual(parts.min(), 0.0)
        np.testing.assert_allclose(parts.sum(1), 1.0, atol=1e-12)
        np.testing.assert_allclose(sum(middle * part for middle, part in got), p, atol=1e-9)
        self.assertLessEqual(max(np.sqrt(((middle - p) ** 2).sum(1)).max() for middle, _part in got), 1 / math.sqrt(3) + 1e-9)

    def test_poured_liquid(self):
        """Жидкость течёт: рисунок лоскута повёрнут вдоль течения и за phase сдвинут на его быстроту, наклон возвращается в оси листа; ровный
        рисунок остаётся собой, а без карты потока ничего не течёт."""
        tilt = np.array([[0.8, 0.5, 0.3, 0.7]])                        # наклон вправо, затенение 0,3, глянец 0,7
        def poured(flow, phase=0.0, art=tilt, recipe=5):
            asked = []
            def sample(run, tex, at, d, lod, edges=(False, False), by=None):
                asked.append((tex[0], np.asarray(at, float).copy(), lod))
                mean = np.concatenate([[[0.5, 0.5]], art[:, 2:]], 1)              # в среднем рельеф ровный
                return np.repeat({'поток': np.array([[flow[0], flow[1], 0.0, 1.0]]), 'рельеф': mean if lod == 10.0 else art}[tex[0]], len(at), 0)
            env = X.Env()
            env.sample = sample
            g = graph([('InputTexture', 0, '', {'parameters': [{'path': 'поток'}]}), ('InputTexture', 1, '', {'parameters': [{'path': 'рельеф'}]}),
                       ('ConstantFloat2', 0, '', {'parameters': [{'value': [1.0, 1 / math.sqrt(3)]}]}), ('ConstantFloat', 0, '', {'parameters': [{'value': phase}]}),      # середина лоскута
                       ('ConstantFloat', 1, '', {'parameters': [{'value': 1.0}]}), ('SampleFlowMaterial3', 0, '', {})],
                      [(('InputTexture', 0, 'out_texture'), ('SampleFlowMaterial3', 0, 'flow_tex', '')), (('InputTexture', 1, 'out_texture'), ('SampleFlowMaterial3', 0, 'nm_ao_gloss_tex', '')),
                       (('ConstantFloat2', 0, 'output'), ('SampleFlowMaterial3', 0, 'uv', '')), (('ConstantFloat', 0, 'output'), ('SampleFlowMaterial3', 0, 'phase', ''))] +
                      [(('ConstantFloat', 1, 'output'), ('SampleFlowMaterial3', 0, n, '')) for n in ('grid_freq', 'flow_uv_mult', 'flow_speed_mult')])
            with mock.patch.object(G, '_picture', lambda run, p: (p['path'],)):
                got = answer(g, ('SampleFlowMaterial3', 0, ''), None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=recipe))
            return {k: np.asarray(v.a, float) for k, v in got.items()}, [at for name, at, lod in asked if name == 'рельеф' and lod is None]
        got, at = poured((1.0, 0.5))                                   # течёт вправо: рисунок не повёрнут
        np.testing.assert_allclose(got['tbn_normal'][0], [0.6, 0.0, 0.8], atol=1e-6)
        self.assertEqual([round(float(got[k][0, 0]), 6) for k in ('ao', 'glossiness')], [0.3, 0.7])
        self.assertEqual(len(at), 3)
        for a, b in zip(at, poured((1.0, 0.5), phase=0.25)[1]):         # быстрота (1 − 0,5) · 2 · 1 = 1: за четверть — на четверть рисунка
            np.testing.assert_allclose(b - a, [[0.25, 0.0]], atol=1e-6)
        down = poured((0.5, 1.0))[0]['tbn_normal'][0]                  # течёт вдоль второй оси: тот же бугор рисунка повёрнут вместе с лоскутом
        np.testing.assert_allclose(np.abs(down), [0.0, 0.6, 0.8], atol=1e-6)
        flat = poured((0.9, 0.2), art=np.array([[0.5, 0.5, 1.0, 1.0]]))[0]
        np.testing.assert_allclose(flat['tbn_normal'][0], [0.0, 0.0, 1.0], atol=1e-6)

    def test_chains_in_the_formula(self):
        """«AreaCircle(1)*Scale» при цепочках по 4 — три цепочки, двенадцать частиц; связкам, снятым раньше, — как было."""
        def made(recipe):
            lib = types.SimpleNamespace(recipe=recipe, engine=lambda *names: [], material=lambda path: [], skip=lambda *a: None)
            with mock.patch.object(G, 'Run', lambda *a: None):
                e = X.Emitter(lib, dict(ApartTest.EM, count_type='Expression', particles_count_expr='AreaCircle(1)*Scale', group_size=4, update_material='у.mat'), lambda t: X.Place(), 0.0, 1)
            return e.count, e.group
        self.assertEqual([made(r) for r in (4, 5)], [(3, 1), (12, 4)])


class MeltingNodesTest(unittest.TestCase):
    """Тело волка Жеонора, тающее в кровь, и руны Дориани, вырезанные в полу: порог, поле из числа и дрожь двумя ходами картинки."""
    five = staticmethod(lambda recipe=5: types.SimpleNamespace(skip=lambda *a: None, recipe=recipe))

    def ask(self, name, picture=None, env=None, recipe=5, own=(), **given):
        """Ответ узла name, которому на входы поданы числа given; picture — вход, где у него картинка."""
        g = graph([('ConstantFloat%s' % ('' if len(v) == 1 else len(v)), i, '', {'parameters': [{'value': v[0] if len(v) == 1 else v}]}) for i, v in enumerate(given.values())] +
                  [('InputTexture', 0, '', {'parameters': [{'path': 'a.dds'}]}), (name, 0, '', {'parameters': list(own)})],
                  [(('ConstantFloat%s' % ('' if len(v) == 1 else len(v)), i, 'output'), (name, 0, k, '')) for i, (k, v) in enumerate(given.items())] +
                  ([(('InputTexture', 0, 'out_texture'), (name, 0, picture, ''))] if picture else []))
        return answer(g, (name, 0, ''), None, env, self.five(recipe))

    def test_unknown_to_older_bundles(self):
        for name in ('Step', 'FieldConstNormFromInput', 'FieldRampNorm', 'MuddleTex2', 'SampleSpline5Area', 'SampleFlowTextureEx2', 'ParallaxUvSpace', 'CoordsToFloat2'):
            self.assertEqual(G.SINCE[name], 5)
            with self.assertRaises(G.NoNode):
                answer(graph([(name, 0, '', {})]), (name, 0, ''), None, None, self.five(4))

    def test_threshold(self):
        """Единица там, где порог дошёл до числа: растущее число съедает рисунок, начиная с самых тёмных мест."""
        for val, threshold, want in ((0.2, 0.1, 0.0), (0.2, 0.2, 1.0), (0.2, 0.7, 1.0)):
            self.assertEqual(self.ask('Step', val=[val], threshold=[threshold])['res'].a.tolist(), [[want]])

    def test_field_of_a_number(self):
        np.testing.assert_allclose(self.ask('FieldConstNormFromInput', const_val=[0.3])['field'].a, [[0.3, 0.0, 0.0]], rtol=1e-6)

    def test_ramp_of_a_field(self):
        """Число — как у ramp_norm, наклон — её производная: сверено с разностью соседних чисел."""
        for v, c in ((0.3, 0.2), (0.7, 0.2), (0.3, 0.8), (0.6, 0.5)):
            got = self.ask('FieldRampNorm', value=[v, 2.0, -1.0], center=[c, 0.0, 0.0])['res_field'].a[0]
            slope = float((G.ramp_norm(np.array([[v + 1e-3]]), np.array([[c]])) - G.ramp_norm(np.array([[v - 1e-3]]), np.array([[c]])))[0, 0] / 2e-3)
            np.testing.assert_allclose(got, [float(G.ramp_norm(np.array([[v]]), np.array([[c]]))[0, 0]), 2 * slope, -slope], rtol=1e-3)

    def test_area_under_a_curve(self):
        """Ряд частиц вдоль черты: где он в миг t — площадь под кривой его скорости до t, со своим разбросом у каждой."""
        line = G.Curve({'points': [{'time': 0.0, 'value': 0.0}, {'time': 1.0, 'value': 2.0}], 'variance': 0.5})
        np.testing.assert_allclose(line.area(np.array([[0.0], [0.5], [1.0]])), [[0.0], [0.25], [1.0]], atol=1e-6)
        track = {'A': {'points': [{'time': 0.0, 'value': 1.0, 'type': 'Linear'}, {'time': 1.0, 'value': 1.0, 'type': 'Linear'}], 'variance': 0.5}}
        for seed, want in ((0.5, 0.4), (1.0, 0.4 + 0.5 * 0.4), (0.0, 0.4 - 0.5 * 0.4)):
            g = graph([('Spline5', 0, '', {'parameters': [track]}), ('ConstantFloat', 0, '', {'parameters': [{'value': 0.4}]}), ('ConstantFloat', 1, '', {'parameters': [{'value': seed}]}), ('SampleSpline5Area', 0, '', {})],
                      [(('Spline5', 0, 'output'), ('SampleSpline5Area', 0, 'track', '')), (('ConstantFloat', 0, 'output'), ('SampleSpline5Area', 0, 'time', '')), (('ConstantFloat', 1, 'output'), ('SampleSpline5Area', 0, 'random_seed', ''))])
            np.testing.assert_allclose(answer(g, ('SampleSpline5Area', 0, ''), None, None, self.five()).a, [[want]], rtol=1e-5)

    def test_two_passes_of_one_picture(self):
        """Сдвиг — сумма двух: частота, бег за секунду и сила у каждого свои; ход без силы картинку не читает."""
        env, seen = X.Env(), []
        env.time, env.texture = 0.5, lambda path, srgb=False: (path, srgb)
        env.sample = lambda run, tex, uv, d, lod, *a, **k: seen.append(np.round(uv, 4).tolist()) or np.array([[0.75, 0.25, 0.0, 1.0]], np.float32)
        own = lambda second: [{'path': 'b.dds'}, {}, {'value': [2.0, 1.0, 0.0, 0.4]}, {'value': [1.0, 0.0, -1.0, second]}]
        np.testing.assert_allclose(self.ask('MuddleTex2', None, env, own=own(0.2), in_uv=[0.25, 0.5])['out_uv'].a, [[0.25 + 0.25 * 0.6, 0.5 - 0.25 * 0.6]], rtol=1e-5)
        self.assertEqual(seen, [[[1.0, 1.0]], [[0.25, 0.0]]]); del seen[:]
        self.ask('MuddleTex2', None, env, own=own(0.0), in_uv=[0.25, 0.5])
        self.assertEqual(len(seen), 1)

    def test_drifting_picture(self):
        """Два хода со сдвигом в полпериода, каждый гаснет к возврату; смесь бледнее рисунка, и разброс ей возвращён."""
        env, seen = X.Env(), []
        env.texture = lambda path, srgb=False: (path, srgb)
        env.sample = lambda run, tex, uv, d, lod, *a, **k: seen.append((np.round(uv, 4).tolist(), lod)) or np.full((1, 4), 0.2 if lod else 0.6, np.float32)
        ask = lambda phase: self.ask('SampleFlowTextureEx2', 'tex', env, uv=[0.25, 0.5], flow_vec=[0.1, 0.0], phase=[phase], phase_offset=[0.0], uv_randomization=[0.0], seed=[0.3])['color'].a
        np.testing.assert_allclose(ask(0.5), np.full((1, 4), 0.2 + 0.4 / math.sqrt(0.5)), rtol=1e-5)
        self.assertEqual(seen, [([[0.2, 0.5]], None), ([[0.3, 0.5]], None), ([[0.5, 0.5]], 10.0)])
        np.testing.assert_allclose(ask(0.0), np.full((1, 4), 0.6), rtol=1e-5)          # один ход целиком: рисунок как есть

    def test_relief_under_a_surface(self):
        """Ровный рельеф на полпути вглубь: взгляд, идущий наискось, встречает его на половине глубины — и рисунок сдвинут на столько же."""
        env = X.Env()
        env.texture = lambda path, srgb=False: (path, srgb)
        env.sample = lambda run, tex, uv, d, lod, *a, **k: np.full((len(uv), 4), 0.5, np.float32)
        got = answer(graph([('InputTexture', 0, '', {'parameters': [{'path': 'a.dds'}]}), ('ConstantFloat2', 0, '', {'parameters': [{'value': [0.25, 0.5]}]}), ('ConstantFloat3', 0, '', {'parameters': [{'value': [0.6, 0.0, 0.8]}]}),
                            ('ConstantFloat', 0, '', {'parameters': [{'value': 10.0}]}), ('ConstantFloat', 1, '', {'parameters': [{'value': 4.0}]}), ('GetGroundTBN', 0, '', {}), ('ParallaxUvSpace', 0, '', {})],
                           [(('InputTexture', 0, 'out_texture'), ('ParallaxUvSpace', 0, 'height_tex', '')), (('ConstantFloat2', 0, 'output'), ('ParallaxUvSpace', 0, 'in_uv', '')), (('ConstantFloat3', 0, 'output'), ('ParallaxUvSpace', 0, 'in_world_dir', '')),
                            (('ConstantFloat', 0, 'output'), ('ParallaxUvSpace', 0, 'depth', '')), (('ConstantFloat', 1, 'output'), ('ParallaxUvSpace', 0, 'lin_steps_count', '')), (('GetGroundTBN', 0, 'tbn_basis'), ('ParallaxUvSpace', 0, 'uv_to_world', ''))]),
                     ('ParallaxUvSpace', 0, ''), None, env, self.five())
        np.testing.assert_allclose(got['out_uv'].a, [[0.25 + 0.5 * 10.0 * 0.6 / 0.8, 0.5]], rtol=1e-4)

    def test_pair_of_numbers(self):
        self.assertEqual(self.ask('CoordsToFloat2', x=[1.0], y=[2.0]).a.tolist(), [[1.0, 2.0]])


class TwinNodesTest(unittest.TestCase):
    """Узлы, разобранные на Фиксе и Файе (effect_graph.SINCE с номером 4)."""

    def known(self, nodes, links, key, env=None, recipe=4):
        return answer(graph(nodes, links), key, None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=recipe))

    def test_new_for_the_twins_only(self):
        """Связкам, принятым раньше, новые узлы неизвестны, как и были: их петли рисуются прежними."""
        for name in ('NodeID', 'DynamicFloat3', 'AttachedObjectTransform', 'GroundEffectShape', 'EffectValues'):
            self.assertEqual(G.SINCE[name], 4)
            with self.assertRaises(G.NoNode):
                self.known([(name, 0, '', {'hash': 0.5})], [], (name, 0, ''), recipe=3)

    def test_new_for_the_owl_only(self):
        """Четыре узла Бахлака: связкам, принятым раньше, они неизвестны, как и были."""
        for name in ('RotateUVMaya', 'SampleFlipbook', 'SampleFlipbookLooping2', 'GetEmitterTransform'):
            self.assertEqual(G.SINCE[name], 4)
            self.assertFalse(name in G.STEADY)
            with self.assertRaises(G.NoNode):
                self.known([(name, 0, '', {})], [], (name, 0, ''), recipe=3)

    def test_picture_turned_around_its_own_point(self):
        """RotateUVMaya: точка поворота записана в осях Maya — у рисунка она на другом краю по второй оси."""
        spot = lambda u, v, a: self.known([('ConstantFloat', 0, '', {'parameters': [{'value': a}]}), ('ConstantFloat2', 0, '', {'parameters': [{'value': [u, v]}]}),
                                           ('RotateUVMaya', 0, '', {'parameters': [{'value': [0.25, 0.75]}]})],
                                          [(('ConstantFloat', 0, 'output'), ('RotateUVMaya', 0, 'angle', '')), (('ConstantFloat2', 0, 'output'), ('RotateUVMaya', 0, 'in_uv', ''))],
                                          ('RotateUVMaya', 0, ''))['out_uv'].a[0].tolist()
        np.testing.assert_allclose(spot(0.25, 0.25, 1.0), [0.25, 0.25], atol=1e-6)             # сама точка — на месте
        np.testing.assert_allclose(spot(0.5, 0.25, math.pi / 2), [0.25, 0.0], atol=1e-6)       # четверть оборота: вдоль первой оси — против второй

    def test_one_picture_of_the_sheet(self):
        """SampleFlipbook показывает один кадр листа целиком; SampleFlipbookLooping2 перетекает в следующий, а из последнего — в первый."""
        sheet = np.repeat(np.repeat(np.arange(4.0, dtype=np.float32).reshape(2, 2), 8, 0), 8, 1)[:, :, None] * np.ones((1, 1, 4), np.float32)      # кадры 0 1 / 2 3
        env = X.Env()
        env.texture, env.sample = lambda path, srgb: [sheet], lambda run, tex, uv, d, lod, edges=(False, False): D.at_level(tex, uv, 0.0, edges)
        given = lambda t: [('ConstantFloat', 0, '', {'parameters': [{'value': t}]}), ('ConstantFloat2', 0, '', {'parameters': [{'value': [0.5, 0.5]}]})]
        wires = lambda n: [(('ConstantFloat', 0, 'output'), (n, 0, 'frame', '')), (('ConstantFloat2', 0, 'output'), (n, 0, 'uv', ''))]
        step = lambda t: float(self.known(given(t) + [('SampleFlipbook', 0, '', {'parameters': [{'path': 'a.dds'}, {}, {'value': [2.0, 2.0]}]})], wires('SampleFlipbook'), ('SampleFlipbook', 0, ''), env)['r'].a[0, 0])
        self.assertEqual([step(t) for t in (0.0, 0.2, 0.26, 0.6, 0.99, 1.0, 1.3)], [0.0, 0.0, 1.0, 2.0, 3.0, 0.0, 1.0])
        more = [('InputTexture', 0, '', {'parameters': [{'path': 'a.dds'}]}), ('ConstantFloat2', 1, '', {'parameters': [{'value': [2.0, 2.0]}]}), ('SampleFlipbookLooping2', 0, '', {})]
        tied = [(('InputTexture', 0, 'out_texture'), ('SampleFlipbookLooping2', 0, 'tex', '')), (('ConstantFloat2', 1, 'output'), ('SampleFlipbookLooping2', 0, 'size', ''))]
        turn = lambda t: float(self.known(given(t) + more, wires('SampleFlipbookLooping2') + tied, ('SampleFlipbookLooping2', 0, ''), env)['r'].a[0, 0])
        np.testing.assert_allclose([turn(t) for t in (0.125, 0.25, 0.375, 0.875, 1.0, 1.0625)], [0.0, 0.5, 1.0, 3.0, 1.5, 0.75], atol=1e-3)      # чистый кадр — посреди своей доли

    def test_place_of_the_trail(self):
        env = X.Env()
        env.origin, env.scale, env.rows = (5.0, 6.0, -7.0), 2.0, [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]
        self.assertEqual(self.known([('GetEmitterTransform', 0, '', {})], [], ('GetEmitterTransform', 0, ''), env)['transform'].a.reshape(4, 4).tolist(),
                         [[0, 2, 0, 0], [-2, 0, 0, 0], [0, 0, 2, 0], [5, 6, -7, 1]])

    def test_nothing_past_the_edge(self):
        """SamplerLinearBorder: за краем рисунка пусто, и спад к пустоте — в одну точку рисунка. Прежним связкам он повторяется."""
        img, bare = np.ones((4, 8, 4), np.float32), (G.BARE, G.BARE)
        at = lambda u, v, edges=bare: float(D.bilinear(img, np.array([[u, v]]), edges)[0, 0])
        self.assertEqual([at(0.5, 0.5), at(-0.2, 0.5), at(1.2, 0.5), at(0.5, 1.3), at(0.5, -0.3)], [1.0, 0.0, 0.0, 0.0, 0.0])
        np.testing.assert_allclose([at(0.0, 0.5), at(1.0, 0.5), at(0.5, 0.0), at(0.0, 0.0)], [0.5, 0.5, 0.5, 0.25], atol=1e-6)
        self.assertEqual([at(-0.2, 0.5, (G.BARE, True)), at(0.5, 1.3, (G.BARE, True)), at(1.2, 0.5, (False, False))], [0.0, 1.0, 1.0])
        named = G.Inst(graph([('SampleInputTexture', 0, '', {'parameters': [{'value': 'SamplerLinearBorder'}]})]), None, 1)
        run = lambda recipe: types.SimpleNamespace(lib=types.SimpleNamespace(recipe=recipe))
        self.assertEqual([G._edges(run(r), named, ('SampleInputTexture', 0, '')) for r in (1, 2, 3, 4)], [None, None, None, bare])

    def test_seed_of_the_thing_it_hangs_on(self):
        """Число вещи, на которой висит частица, — второе из пары SyncedRandomSeed, у всех частиц одно."""
        env = X.Env()
        env.synced = (0.25, 0.75)
        np.testing.assert_allclose(self.known([('AttachedObjectSeed', 0, '', {})], [], ('AttachedObjectSeed', 0, ''), env).a, [[0.75]])
        with self.assertRaises(G.NoNode):
            self.known([('AttachedObjectSeed', 0, '', {})], [], ('AttachedObjectSeed', 0, ''), env, recipe=3)

    def test_matrix_of_its_parts(self):
        """Место, поворот и размер складываются в матрицу, из которой раскладываются обратно; Float4x4ToRows — её строки."""
        turn = [0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)]
        nodes = [('ConstantFloat3', 0, '', {'parameters': [{'value': [5.0, 6.0, -7.0]}]}), ('ConstantFloat4', 0, '', {'parameters': [{'value': turn}]}),
                 ('ConstantFloat3', 1, '', {'parameters': [{'value': [2.0, 3.0, 4.0]}]}), ('Compose4x4', 0, '', {}), ('Decompose4x4', 0, '', {}), ('Float4x4ToRows', 0, '', {})]
        links = [(('ConstantFloat3', 0, 'output'), ('Compose4x4', 0, 'position', '')), (('ConstantFloat4', 0, 'output'), ('Compose4x4', 0, 'rotation_quat', '')),
                 (('ConstantFloat3', 1, 'output'), ('Compose4x4', 0, 'scale', '')), (('Compose4x4', 0, 'output'), ('Decompose4x4', 0, 'input', '')), (('Compose4x4', 0, 'output'), ('Float4x4ToRows', 0, 'mat', ''))]
        got, rows = self.known(nodes, links, ('Decompose4x4', 0, '')), self.known(nodes, links, ('Float4x4ToRows', 0, ''))
        np.testing.assert_allclose(got['position'].a, [[5.0, 6.0, -7.0]])
        np.testing.assert_allclose(got['scale'].a, [[2.0, 3.0, 4.0]], atol=1e-6)
        np.testing.assert_allclose(np.abs(got['rotation_quat'].a), np.abs([turn]), atol=1e-6)
        np.testing.assert_allclose(rows['row3'].a, [[5.0, 6.0, -7.0, 1.0]])
        np.testing.assert_allclose(np.linalg.norm(rows['row1'].a), 3.0, atol=1e-6)

    def test_look_into_the_ice(self):
        """Взгляд за поверхностью льда круче, чем до неё; показателя меньше единицы не бывает; глубже — рисунок сдвинут сильнее; свет в толще: что
        она не съела, то и видно насквозь, а чем толще, тем больше своего цвета."""
        up, ray = np.array([[0.0, 0.0, 1.0]]), np.array([[0.6, 0.0, -0.8]])
        inside = G.refracted(ray, up, np.array([[1.5]]))
        np.testing.assert_allclose(inside, [[0.4, 0.0, -math.sqrt(1 - 0.16)]], atol=1e-9)
        np.testing.assert_allclose(G.refracted(ray, up, np.array([[0.5]])), ray, atol=1e-9)
        got = G.under_uv(np.array([[1.0, 0, 0, 0, 1, 0, 0, 0, 1]]), np.array([[0.1, 0.2]]), ray, np.array([[4.0]]))
        np.testing.assert_allclose(got['out_uv'], [[3.1, 0.2]])
        np.testing.assert_allclose(got['ray_scale'], [[5.0]])
        thin, thick = (G.scattered(np.array([[d]]), np.array([[2.0]]), np.array([[0.2, 0.4, 0.8]]), np.array([[0.5, 0.5, 0.5]])) for d in (0.0, 50.0))
        np.testing.assert_allclose([thin['intrinsic_color'][0], thin['absorb_mult'][0]], [[0.0] * 3, [1.0] * 3])
        np.testing.assert_allclose(thick['intrinsic_color'], [[0.1, 0.2, 0.4]], atol=1e-6)
        self.assertLess(thick['absorb_mult'].max(), 1e-6)

    def test_picture_from_three_sides(self):
        """SampleInputTriplanar: каждая сторона берёт рисунок по двум своим осям и весит столько, насколько поверхность к ней повёрнута."""
        env, key = X.Env(), ('SampleInputTriplanar', 0, '')
        env.texture = lambda path, srgb: path
        env.sample = lambda run, tex, uv, d, lod=None: np.concatenate([uv[:, :1], uv[:, 1:2], uv[:, :1], uv[:, :1]], 1)
        nodes = [('InputTexture', 0, '', {'parameters': [{'path': 'a.dds'}]}), key + ({},)] + \
                [('ConstantFloat3', i, '', {'parameters': [{'value': v}]}) for i, v in enumerate(([1.0, 2.0, 3.0], [0.0, 1.0, 1.0]))]
        links = [(('InputTexture', 0, 'out_texture'), (*key[:2], 'in_texture', ''))] + [(('ConstantFloat3', i, 'output'), (*key[:2], k, '')) for i, k in enumerate(('uv', 'world_normal'))]
        np.testing.assert_allclose(self.known(nodes, links, key, env)['rgba'].a, [[1.0, 2.5, 1.0, 1.0]], atol=1e-6)      # сбоку — x и z, сверху — x и y

    def test_whole_group_knows(self):
        """BroadcastParticleGroupBoolAny: верно у одной частицы — верно у всей её группы, но не у соседней."""
        env = X.Env()
        env.count, env.group = 6, 3
        run = types.SimpleNamespace(env=env)
        out = G._group_any(run, None, np.array([[0.0], [1.0], [0.0], [0.0], [0.0], [0.0]]))
        self.assertEqual(np.ravel(out['output']).tolist(), [True] * 3 + [False] * 3)

    def test_place_of_a_vertex(self):
        """TransformToWorld: вершины частиц стоят в мире и так; тело и предметы — нет, и на них узла ещё не было: отказ, а не догадка."""
        nodes = [('ConstantFloat4', 0, '', {'parameters': [{'value': [1.0, 2.0, 3.0, 1.0]}]}), ('TransformToWorld', 0, '', {})]
        links = [(('ConstantFloat4', 0, 'output'), ('TransformToWorld', 0, 'input', ''))]
        np.testing.assert_allclose(self.known(nodes, links, ('TransformToWorld', 0, '')).a, [[1.0, 2.0, 3.0, 1.0]])
        env = X.Env()
        env.grow = 1.0
        self.assertRaises(ValueError, self.known, nodes, links, ('TransformToWorld', 0, ''), env)

    def test_melts_over_the_floor(self):
        """MaskedContactFade: чем ближе пол под точкой, тем прозрачнее; под полом её нет вовсе."""
        key, seen = ('MaskedContactFade', 0, ''), []
        for gap in (-1.0, 0.0, 5.0, 1000.0):
            env = D.DrawEnv(None, None)
            g = graph([('ConstantFloat4', 0, '', {'parameters': [{'value': [1.0, 1.0, 1.0, 1.0]}]}), key + ({'parameters': [{'value': 10.0}]},)], [])
            inst = G.Inst(g, None, 1)
            run = G.Run(types.SimpleNamespace(skip=lambda *a: None, recipe=4), [inst], {}, env)
            at = G.V(G.PIX, np.zeros((2, 3)))
            env.depth_point = lambda run, p, gap=gap: np.asarray(p) + [0.0, 0.0, gap]
            with mock.patch.object(run, 'arg', lambda i, k, name, wide: {'in_albedo': G.V(G.PIX, np.ones((2, 4))), 'world_pos': at, 'world_normal': G.V(G.PIX, np.array([[0.0, 1.0, 0.0]] * 2))}[name]):
                seen.append(float(D._near_floor(run, inst, key)['out_albedo'].a[0, 3]))
        self.assertEqual((seen[0], seen[1], seen[3]), (0.0, 0.0, 1.0))


class PieceTest(unittest.TestCase):
    """Обломки: частица рисует свой кусок сетки, а не всю её (recipe 4)."""

    MESH = dict(D.CARD, cuts=[0, 1, 2], groups=(np.array([[5.0, 0.0, 0.0], [0.0, 5.0, 0.0]]), np.array([[2.0] * 3, [3.0] * 3])))

    def names(self, em, pas=None, recipe=4):
        """Какие графы движка берёт проход и рисует ли он кусками."""
        asked = []
        lib = types.SimpleNamespace(recipe=recipe, gain={}, skipped={}, engine=lambda *names: asked.extend(names) or [], material=lambda path: [G.Inst(paint_of(SHINE), None, 1)])
        return D.Pass(lib, em, dict({'render_material': 'м'}, **(pas or {})), self.MESH).parts, asked[0], [n for n in asked if 'group_' in n]

    def test_pieces_named_by_the_emitter(self):
        """О кусках говорит проход, а у близнецов — и один только испускатель, и набор сеток; связки, снятые раньше, видят лишь проход."""
        own = {'vertex_groups': True}
        self.assertEqual([self.names({}, own, r)[:2] for r in (1, 3, 4)], [(True, 'render_vertex_group')] * 3)
        for em in (own, {'mesh_set': True}):
            self.assertEqual([self.names(em, None, r)[:2] for r in (1, 3, 4)], [(False, 'render_mesh')] * 2 + [(True, 'render_vertex_group')])

    def test_piece_is_tall_along_its_own_y(self):
        """Размер куска записан в его осях: Y — высота (ось z файла). Целая сетка, набор сеток и прежние связки растут по осям файла."""
        nodes = [('ConstantFloat4', 0, '', {'parameters': [{'value': [0.0, 0.0, 0.0, 1.0]}]}), ('ConstantFloat3', 0, '', {'parameters': [{'value': [2.0, 3.0, 5.0]}]}), ('Compose3x3', 0, '', {})]
        links = [(('ConstantFloat4', 0, 'output'), ('Compose3x3', 0, 'rotation_quat', '')), (('ConstantFloat3', 0, 'output'), ('Compose3x3', 0, 'scale', ''))]
        g, sizes = graph(nodes, links), []
        for path, pieces in (('x/render_transform.fxgraph', True), ('x/render_transform.fxgraph', False), ('x/face_z.fxgraph', True)):
            g.path, env = path, D.DrawEnv(None, None)
            env.pieces = pieces
            sizes.append(answer(g, ('Compose3x3', 0, ''), env=env).a.reshape(3, 3).diagonal().tolist())
        self.assertEqual(sizes, [[2.0, 5.0, 3.0], [2.0, 3.0, 5.0], [2.0, 3.0, 5.0]])
        lib = lambda r: types.SimpleNamespace(recipe=r, gain={}, skipped={}, engine=lambda *names: [], material=lambda path: [G.Inst(paint_of(SHINE), None, 1)])
        own = lambda em, r, mesh=self.MESH: bool(D.Pass(lib(r), em, {'render_material': 'м'}, mesh).tall)
        self.assertEqual([own({'vertex_groups': True}, 4), own({'vertex_groups': True}, 5), own({'mesh_set': True}, 5), own({}, 5)], [False, True, False, False])

    def test_any_size_of_a_group(self):
        """Групп графы движка знают размером в степень двойки: берётся ближайшая сверху — и у счёта, и у рисования."""
        self.assertEqual([self.names({'group_size': n})[2] for n in (1, 8, 51, 64, 65)], [[], ['render_group_8'], ['render_group_64'], ['render_group_64'], ['render_group_128']])
        asked = []
        lib = types.SimpleNamespace(recipe=4, engine=lambda *names: asked.extend(names) or [], material=lambda path: [], skip=lambda *a: None)
        em = {'emitter_duration_min': 1, 'emitter_duration_max': 1, 'particle_duration_min': 1, 'particle_duration_max': 1, 'particles_count': 1, 'group_size': 51, 'update_material': 'ход'}
        e = X.Emitter(lib, em, lambda t: X.Place(bones=[[0.0, 0.0, 0.0]]), 0.0, 5)
        self.assertEqual((e.count, e.group, [n for n in asked if 'group_' in n]), (51, 51, ['update_group_64']))

    def test_set_of_meshes(self):
        """mesh_set: частица рисует одну сетку набора, и каждая стоит в своих осях — собирать её от середины и размера куска не от чего."""
        look, got = {'render_material': 'м.mat'}, []
        for more in ({'vertex_groups': True}, {'mesh_set': True}):
            em = dict({'particle_mesh': 'сетка', 'update_material': 'a/б.mat', 'render_passes': [look]}, **more)
            for recipe in (3, 4):
                kit = types.SimpleNamespace(pet=lambda p, em=em: [em], mesh=lambda m: self.MESH, lib=types.SimpleNamespace(recipe=recipe), textures=types.SimpleNamespace(get=None))
                with mock.patch.object(X, 'Emitter', lambda lib, em, place, start, seed, end, groups, *rest: got.append(groups) or types.SimpleNamespace()), mock.patch.object(D, 'Pass', lambda *a: None):
                    F.Kit.emitters(kit, 'x/y.pet', None, 0.0, 1)
        self.assertEqual([g is self.MESH['groups'] for g in got], [True, True, False, False])
        self.assertIsNone(got[2])
        self.assertEqual([np.unique(x).tolist() for x in got[3]], [[0.0], [1.0]])

    def test_count_in_the_words_of_the_game(self):
        """Формулы из файлов игры: умножение без знака, степень, площадь круга, зажим, случайное число испускателя, выбор."""
        got = lambda text: X.count_by(text, None, X.Place(scale=(2.0, 3.0, 2.0)), 0.5)
        self.assertEqual([got(t) for t in ('30Scale', 'Scale*8', '120(Scale^2)', 'mul(256, Scale)', 'max(4,(32*Scale))', '20/Scale', '8ScaleY', '6*(Scale*.7+.5)')], [60, 16, 480, 512, 64, 10, 24, 11])
        self.assertEqual([got(t) for t in ('AreaCircle(2)*Scale', 'AreaCircle(2*Scale)', '4*AreaCircle(Scale)')], [25, 50, 50])
        self.assertEqual([got(t) for t in ('clamp(8, 8*ScaleY, 20)', 'clamp(28, 28*max(Scale^0.125, 1.0)*Scale, 128)', 'mul(lerp(5, 7, Seed), Scale)', 'Scale - 2 ? 7 : 9')], [20, 61, 12, 9])
        for bad in ("8*DynamicParam('Chaos', 'x', 'float')", "90TimelineParam('Progress')", 'NumBones*2', '(2', 'Scale.real', '2/0'):
            self.assertRaises(ValueError, got, bad)

    def test_count_written_as_a_product(self):
        """«32*ScaleY» — столько раз по 32, во сколько объект и луч вытянуты, «VertexGroup*0.5» — половина кусков сетки; меньше одной не бывает.
        Чего в формуле ещё не было — отказ."""
        long, flat = X.Place(scale=(1.0, 2.0, 1.0), pull=1.5), X.Place()
        self.assertEqual([X.count_by('32*ScaleY', None, p) for p in (long, flat)], [96, 32])
        self.assertEqual([X.count_by(t, self.MESH['groups'], flat) for t in ('VertexGroup', 'VertexGroup * 0.5', 'VertexGroup*0.1', '7')], [2, 1, 1, 7])
        for bad in ('x', '', None):
            self.assertRaises(ValueError, X.count_by, bad, None, flat)
        self.assertRaises(ValueError, X.count_by, 'VertexGroup', None, flat)                  # кусков нет — считать нечего

    def test_second_pass_for_the_shadow(self):
        """Проход, который только бросает тень, игра на экране не рисует; связки, снятые раньше, сняты с ним."""
        for recipe, want in ((3, False), (4, True)):
            lib = types.SimpleNamespace(recipe=recipe, gain={}, shade={}, soft={}, lamp={}, bright={}, above=0.0, hall=1.0, skipped={}, engine=lambda *names: [], material=lambda path: [G.Inst(paint_of({'overriden_blend_mode': 'OpaqueShadowOnly'}), None, 1)])
            p = D.Pass(lib, {}, {'render_material': 'м'}, None)
            p.mesh = None                                       # до сетки доходит только тот, кого рисуют
            em = types.SimpleNamespace(group=1, seed=0.0, synced=None, duration=1.0, life=(1, 1), burst=0.0, reverse=False, groups=None, alone=False)
            snap = {'place': X.Place(), 't0': 0.0, 't1': 0.1, 'time': 0.0, 'data': {}, 'index': np.arange(1), 'total': 1, 'emitting': True}
            if want:
                self.assertIsNone(p.shade(em, snap, None, 8, None, 1.0, None))
            else:
                self.assertRaises(TypeError, p.shade, em, snap, None, 8, None, 1.0, None)

    def test_layers_in_one_plane(self):
        """Два прохода одной сетки на земле лежат в одной плоскости: сверху тот, что рисуется позже, а не тот, чья глубина округлилась меньше."""
        side, both = 4, {}
        n = side * side
        speck = np.where(np.arange(n) % 2, 1e-5, -1e-5)
        for recipe in (3, 4):
            def layer(rgb, z, recipe=recipe):
                f = {'pix': np.arange(n), 'z': z.astype(np.float32), 'front': np.full(n, 10.0, np.float32), 'rgb': np.tile(np.array(rgb, np.float32), (n, 1)), 'glow': np.zeros((n, 3), np.float32), 'a': np.ones(n, np.float32)}
                return types.SimpleNamespace(lib=types.SimpleNamespace(recipe=recipe), smears=False, bends=False, lit=False, cut=None, solid=lambda: False, mode='AlphaBlend', order=D.ORDER, path='м', slack=0.35, shade=lambda *a, **k: f)
            fr = D.Frame(np.zeros((n, 3)), np.full(n, 1e9), types.SimpleNamespace(), side, 1.0, None)
            fr.add([layer([1.0, 0.0, 0.0], 10.0 + speck), layer([0.0, 1.0, 0.0], np.full(n, 10.0))], None, None)
            both[recipe] = [s['z'] for s in fr.soft]
        self.assertTrue((both[4][1] < both[4][0]).all())
        self.assertFalse((both[3][1] < both[3][0]).all())
        self.assertLess(float(np.abs(both[4][1] - both[4][0]).max()), 0.01)


class EmptyPointTest(unittest.TestCase):
    """Точку, чья непрозрачность ниже порога, игра не рисует (recipe 5): молния, у которой цвет дан и пустому, без этого стоит в ленте."""

    def floor(self, recipe, alpha, cut=None, **meta):
        """Пол яркости 0,2 под слоем своего цвета 0,1 с непрозрачностью alpha; cut — порог узла AlphaTest в его графе."""
        parts = [paint_of(dict({'lighting_disabled': True}, **meta), AlbedoColor=(0.1, 0.1, 0.1, alpha))]
        if cut is not None:
            parts.append(graph([('ConstantFloat', k, '', {'parameters': [{'value': v}]}) for k, v in enumerate((alpha, cut))] + [('AlphaTest', 0, '', {}), ('ConnectionPixel', 0, 'PixelOutput', {})],
                               [(('ConstantFloat', 0, 'output'), ('AlphaTest', 0, 'alpha', '')), (('ConstantFloat', 1, 'output'), ('AlphaTest', 0, 'threshold', '')),
                                (('AlphaTest', 0, 'connection'), ('ConnectionPixel', 0, 'input', 'PixelOutput'))]))
        lib, side = shop(слой=parts), 64
        lib.recipe, lib.hall, lib.hue = recipe, 1.0, None
        pos = np.array([[-90.0, -90, 0], [90, -90, 0], [90, 90, 0], [-90, 90, 0]])
        mesh = {'pos': pos, 'uv': np.zeros((4, 2)), 'nrm': np.tile([0.0, 0, -1], (4, 1)), 'tan': np.tile([1.0, 0, 0, 1], (4, 1)), 'tri': np.array([[0, 1, 2], [0, 2, 3]]), 'cuts': None}
        cam = D.Camera((0.0, 0.0, 0.0), 1500.0)
        fr = D.Frame(np.full((side * side, 3), 0.2), np.full(side * side, 1e9), cam, side, 1.0, None)
        fr.add([D.Skin(lib, mesh, 'слой')], None, {'local': pos, 'origin': [0.0, 0.0, -D.LOW * 2], 't': 0.0, 'start': 0.0})
        self.assertEqual(lib.said, [])
        return round(float(fr.finish()[side * side // 2 + side // 2].mean()), 4)

    def test_threshold_of_the_way(self):
        """У способов, где цвет уже умножен на непрозрачность, порог один на всех — один из 255; материал может его снять."""
        for way in D.OWN:
            for alpha, want in ((0.0, 0.2), (0.002, 0.2), (-0.2, 0.2), (0.01, 0.298)):
                self.assertAlmostEqual(self.floor(5, alpha, overriden_blend_mode=way), want, places=3, msg=(way, alpha))
            self.assertAlmostEqual(self.floor(5, 0.0, overriden_blend_mode=way, alphatest_threshold=0), 0.3, places=3, msg=way)
        self.assertAlmostEqual(self.floor(4, 0.0, overriden_blend_mode='Addablend'), 0.3, places=3)       # снятое раньше остаётся как было

    def test_threshold_of_the_graph(self):
        """Узел AlphaTest отбрасывает точку при любом способе; сплошной слой с ним — вырезанный рисунок: сквозь пустое видно пол."""
        for way, whole in (({}, 0.1), ({'overriden_blend_mode': 'AlphaTest', 'alphatest_threshold': 1}, 0.1), ({'overriden_blend_mode': 'AlphaBlend'}, 0.18), ({'overriden_blend_mode': 'Additive'}, 0.22),
                           ({'overriden_blend_mode': 'Addablend'}, 0.26)):
            for cut, want in ((0.1, whole), (0.3, 0.2)):
                self.assertAlmostEqual(self.floor(5, 0.2, cut, **way), want, places=3, msg=(way, cut))
            self.assertAlmostEqual(self.floor(4, 0.2, 0.3, **way), whole, places=3, msg=way)


class ValueTest(unittest.TestCase):
    """Величины, которые объект или движение сами меняют по времени: ими частицы узнают, что им пора собраться или погаснуть (recipe 4)."""

    def thing(self, rows, views=None, recipe=4):
        th = ClockTest.thing(self, views=views or {})
        th.every = {clip: [dict({'type': 'TimelineParameterEventType'}, **e) for e in evs] for clip, evs in rows.items()}
        th.kit = types.SimpleNamespace(lib=types.SimpleNamespace(recipe=recipe))
        return th

    def test_values_of_a_thing(self):
        """Время в кривой — от начала анимации. После названного конца величина снова обычная, а с auto_reset: false остаётся последней."""
        up, stays = {'name': 'сбор', 'time': 0.4, 'end_time': 0.8, 'curve': '2 0.4 0 Linear 0.8 1 Linear'}, {'name': 'ход', 'time': 0.0, 'end_time': 0.1, 'auto_reset': False, 'curve': '2 0 0 Linear 0.1 5 Linear'}
        got = self.thing({'start': [up, stays]}).values([('start', 0.0, 1.0)])
        self.assertEqual({k: round(v, 6) for k, v in got(0.05).items()}, {'ход': 2.5})
        self.assertEqual({k: round(v, 6) for k, v in got(0.6).items()}, {'сбор': 0.5, 'ход': 5.0})
        self.assertEqual(got(0.9), {'ход': 5.0})
        self.assertIsNone(self.thing({'start': []}).values([('start', 0.0, 1.0)]))

    def test_value_waits_in_the_last_pose(self):
        """recipe 5: событие кончилось вместе с анимацией, а предмет замер в её последней позе — величина держится до конца отрезка (пучки инея Жеонора
        ждут взрыва). Событие кончилось раньше, анимация ходит по кругу или связка снята раньше — величина снова обычная."""
        def at(end, laps, recipe=5):
            th = self.thing({'start': [{'name': 'иней', 'time': 0.0, 'end_time': end, 'curve': '2 0 0 Linear 1 0.25 Linear'}]}, recipe=recipe)
            th.laps, th.track = {'start': laps}, lambda clip: (clip, 0.0, 1.0)
            return th.held(end, [('start', 0.0, 3.0)])
        self.assertEqual([at(1.0, False), at(1.0, True), at(0.5, False), at(1.0, False, 4)], [3.0, 1.0, 0.5, 1.0])

    def test_values_in_a_part(self):
        """Отрезок из середины анимации читает её же кривую с того же места: событие идёт по часам всей анимации."""
        row = {'name': 'ход', 'time': 0.5, 'end_time': 1.0, 'curve': '2 0.5 10 Linear 1.0 20 Linear'}
        th = self.thing({'start': [row]}, views={'часть': ('start', 500.0, 1000.0, ())})
        got = th.values([('часть', 0.0, 0.5)])
        self.assertAlmostEqual(got(0.25)['ход'], 15.0)

    def test_particles_know_them(self):
        """Частицы объекта видят его величины по его же часам — и в счёте, и в рисовании; у снятых раньше связок, как и было, их нет."""
        row = {'name': 'сбор', 'time': 0.0, 'end_time': 1.0, 'curve': '2 0 0 Linear 1 1 Linear'}
        for recipe in (3, 4):
            th = self.thing({'start': [row, {'type': 'ParticleEffectEventType', 'filename': 'a.pet', 'time': 0.0}]}, recipe=recipe)
            show = ClockTest.show(self, th)
            show.kit.lib.recipe = recipe
            show.kit.pet = lambda p: [{}]
            made = []
            show.kit.emitters = lambda *a, **k: made.append(types.SimpleNamespace(line_at=None)) or made[-1:]
            here = lambda t: ([0.0, 0.0, 0.0], (0.0, 0.0, 0.0, 1.0))
            show.play('метка.ao', here, 2.0, [('start', 0.0, 1.0)])
            show.play('метка.ao', here, 2.0, [('start', 0.0, 1.0)], pace=2.0, same=('прямо', 1))
            own, copy = made
            if recipe == 3:
                self.assertEqual((own.line_at, copy.line_at), (None, None))
            else:
                self.assertAlmostEqual(own.line_at(2.25)['сбор'], 0.25)
                self.assertAlmostEqual(copy.line_at(0.25)['сбор'], 0.5)                       # у общих частиц часы от начала объекта, а он идёт вдвое быстрее

    def test_step_takes_them(self):
        """Каждый шаг счёта берёт величины своего мига, и снимок передаёт их рисованию; у кого их нет — в снимке ничего нового."""
        alive = graph([('ConstantFloat', 0, '', {'parameters': [{'value': 0.5}]}), ('WriteParticleData', 0, '', {})], [(('ConstantFloat', 0, 'output'), ('WriteParticleData', 0, 'phase', ''))])
        lib = types.SimpleNamespace(recipe=4, engine=lambda *names: [], material=lambda path: [G.Inst(alive, None, 1)], skip=lambda *a: None)
        em = {'emitter_duration_min': 1, 'emitter_duration_max': 1, 'particle_duration_min': 1, 'particle_duration_max': 1, 'particles_count': 1, 'update_material': 'ход'}
        for told in (None, lambda t: {'сбор': t}):
            e = X.Emitter(lib, em, lambda t: X.Place(bones=[[0.0, 0.0, 0.0]]), 0.0, 5)
            e.line_at = told
            e.advance(0.5)
            snap = e.snapshot()
            self.assertEqual('lines' in snap, told is not None)
            if told:
                self.assertAlmostEqual(snap['lines']['сбор'], 0.5, delta=0.05)


class StraightTest(unittest.TestCase):
    """Снаряды, которые летят прямо: опускаются до своей высоты и дальше идут ровно над полом (skim)."""

    def test_flight_over_the_floor(self):
        f = F.Skim([0.0, 0.0, -140.0], [0.0, -300.0, -40.0], 1000.0, 1.0, 500.0)
        np.testing.assert_allclose(f.at(1.0), [0, 0, -140])
        np.testing.assert_allclose(f.at(1.0 + f.bend), [0, -300, -40], atol=1e-9)
        np.testing.assert_allclose(f.at(1.0 + f.bend + 0.4), [0, -500, -40], atol=1e-9)
        np.testing.assert_allclose(f.at(99.0), [0, -1000, -40], atol=1e-9)
        self.assertAlmostEqual(f.bend, math.hypot(300, 100) / 500)
        self.assertAlmostEqual(np.linalg.norm(f.way(1.0)), 500.0)
        np.testing.assert_allclose(f.way(1.0 + f.bend + 0.1), [0, -500, 0], atol=1e-9)
        self.assertNotEqual(f.shape(), F.Skim([0.0, 0.0, -140.0], [0.0, -310.0, -40.0], 1000.0, 1.0, 500.0).shape())

    def test_fan(self):
        """Веер — поровну вокруг «вперёд»; spread — каждый целит в своё место круга; у снарядов, что держат направление, вылет сбоку не сходится к середине."""
        what = {'fan': [3, 10.0], 'reach': 500.0, 'skim': 40.0, 'speed': 800.0, 'spread': 0.0, 'uneven': 0.0, 'beside': False}
        rnd = lambda: np.random.default_rng(3)
        got = [f.knee for f in F.skims(what, np.array([20.0, -50.0, -140.0]), np.zeros(3), 0.0, rnd())]
        np.testing.assert_allclose(got, [[500 * math.sin(math.radians(a)), -500 * math.cos(math.radians(a)), -40.0] for a in (-10, 0, 10)], atol=1e-9)
        side, = F.skims(dict(what, fan=[1, 0.0], beside=True), np.array([20.0, -50.0, -140.0]), np.zeros(3), 0.0, rnd())
        np.testing.assert_allclose(side.knee, [20.0, -500.0, -40.0], atol=1e-9)
        many = [next(iter(F.skims(dict(what, fan=[1, 0.0], spread=80.0, uneven=0.5), np.array([0.0, 0.0, -140.0]), np.zeros(3), 0.0, r))) for r in [np.random.default_rng(1)] for _ in range(200)]
        far = [np.linalg.norm(f.knee[:2] - [0.0, -500.0]) for f in many]
        pace = [np.linalg.norm(f.v0) for f in many]
        self.assertTrue(max(far) <= 80.0 and max(far) > 60.0 and min(pace) >= 400.0 and max(pace) <= 1200.0 and max(pace) > 1000.0)

    def test_record(self):
        """skim — высота над полом, reach обязателен; место, удар по земле и лужа такому снаряду не нужны; веер бывает только у него."""
        g = tables()
        got = F.shot_of(g, {'event': 'x', 'skill': 'Шар', 'skim': 40, 'reach': 575, 'fan': [3, 7]})
        self.assertEqual([got[k] for k in ('skim', 'reach', 'fan', 'spread', 'uneven', 'beside')], [40.0, 575.0, [3, 7.0], 70.0, 0.0, False])
        self.assertEqual(F.shot_of(g, {'event': 'x', 'skill': 'Шар', 'skim': 40, 'reach': 575, 'spread': 0})['spread'], 0.0)
        for bad in ({'skim': 40}, {'skim': 40, 'reach': 575, 'land': ['Удар']}, {'skim': 40, 'reach': 575, 'mark': True}, {'fan': [3, 7], 'reach': 575}, {'spread': 5, 'reach': 575}):
            self.assertRaises(KeyError, F.shot_of, g, dict({'event': 'x', 'skill': 'Шар'}, **bad))


class TwinRecordTest(unittest.TestCase):
    """Записи правила, которые понадобились Фиксу и Файе."""

    PLACES = {'мишени': {'at': [[10, -20], [30, -40, 0.5]], 'why': 'запись боя'}, 'ноги': {'at': [[0, 0]], 'why': '…'}}
    spots, shells, played, beams, pulled, BEAMS = RuleTest.spots, RuleTest.shells, RuleTest.played, RuleTest.beams, RuleTest.pulled, RuleTest.BEAMS

    def test_ring_of_things(self):
        """ring у объекта — столько таких же, повёрнутых поровну по кругу: пять лучей звезды."""
        got = []
        what = F.shot_of(self.spots(), {'event': 'x', 'object': 'Метка', 'places': 'ноги', 'ring': 5, 'turn': 10}, self.PLACES)
        thing = types.SimpleNamespace(spans=lambda clips=None, until=None, end=None: ())
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing), stay=lambda path, at, t, spans, turn=None, light=None, appear=None, size=1.0, packs=(): got.append(turn))
        F.settle(show, what, [{'time': 1.0}], [], np.zeros(3), 0.0, 1.0)
        ways = [G.quat_rotate(np.array([[0.0, -1.0, 0.0]]), np.asarray(q, float)[None])[0] for q in got]
        angles = sorted(round(math.degrees(math.atan2(w[0], -w[1])) % 360, 3) for w in ways)
        self.assertEqual(len(angles), 5)
        np.testing.assert_allclose(np.diff(angles), [72.0] * 4, atol=1e-3)
        for bad in ({'then': 'взрыв.ao'}, {'aim': 5}, {'start': 5}):
            self.assertRaises(KeyError, F.shot_of, self.spots(), dict({'event': 'x', 'object': 'Метка', 'places': 'ноги', 'ring': 5}, **bad), self.PLACES)

    def test_ring_already_wide(self):
        """start — кольцо появляется уже на этом расстоянии от места, speed — летит со скоростью с записи, а не из таблицы."""
        ray = {'event': 'x', 'projectile': 'Луч', 'places': 'ноги', 'ring': 4, 'turn': 0, 'start': 250, 'speed': 200}
        what, got = F.shot_of(self.spots(), ray, self.PLACES), []
        self.assertEqual((what['speed'], what['start']), (200.0, 250))
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: None), fly=lambda row, flight, falls=True: got.append((flight.p0.round(6).tolist(), round(flight.T, 6))))
        F.settle(show, what, [{'time': 1.0, 'position': [0.0, 0.0, -50.0]}], [], np.zeros(3), 0.0, 1.0)
        self.assertEqual(sorted(p for p, _t in got), [[-250.0, 0.0, -50.0], [0.0, -250.0, -50.0], [0.0, 250.0, -50.0], [250.0, 0.0, -50.0]])
        self.assertEqual({t for _p, t in got}, {F.AWAY / 200.0})
        for bad in (dict(ray, aim=10), {k: v for k, v in ray.items() if k != 'ring'}, {'event': 'x', 'object': 'Метка', 'places': 'ноги', 'speed': 5}):
            self.assertRaises(KeyError, F.shot_of, self.spots(), bad, self.PLACES)

    def test_thrown_at_an_angle(self):
        """Мортира с углом из таблицы вылетает под ним и падает в своё место: взлёт и падение — по её же тяжести."""
        g = self.shells()
        g.table('Stats').extend([Row(Id='projectile_ballistic_angle_override')])
        g.table('GrantedEffectStatSets')[0].update(ConstantStats=[0, 4, 3], ConstantStatsValues=[7, 75, 2500])
        what, got = F.shot_of(g, {'event': 'x', 'skill': 'Немая', 'places': 'мишени', 'take': [0], 'land': ['Удар']}, self.PLACES), []
        self.assertEqual(what['arc'], [75.0, 2500.0])
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: types.SimpleNamespace(spans=lambda *a: ())), stay=lambda *a, **k: None, fly=lambda row, flight, falls=True: got.append(flight))
        F.settle(show, what, [{'time': 1.0, 'position': [0.0, 0.0, -100.0]}], [], np.zeros(3), 0.0, 1.0)
        f, = got
        np.testing.assert_allclose(f.at(f.t1), [10.0, -20.0, 0.0], atol=1e-6)
        rise = (f.at(f.t0) - f.at(f.t0 + 1e-5)) / 1e-5
        self.assertAlmostEqual(math.degrees(math.atan2(rise[2], np.linalg.norm(rise[:2]))), 75.0, places=1)

    def test_what_the_blast_leaves(self):
        """leaves — то, что остаётся там, где взорвался первый удар из land: с его события contact или со своей секунды, лежит long секунд."""
        g = self.shells()
        g.files = types.SimpleNamespace(text=lambda p: '…')
        one = {'event': 'x', 'skill': 'Немая', 'places': 'мишени', 'take': [0], 'land': ['Удар'], 'leaves': {'ao': 'лёд.ao', 'long': 4.0, 'end': 'fadeout', 'size': 2.3, 'why': 'запись боя'}}
        shot = F.shot_of(g, one, self.PLACES)
        self.assertEqual(shot['leaves'], {'long': 4.0, 'end': 'fadeout', 'size': 2.3, 'path': 'лёд.ao', 'by': 'всплеск.ao'})
        fly, blast, ice = self.played(shot, [{'time': 1.0, 'position': [0.0, 0.0, -100.0]}])
        self.assertEqual((ice[0], ice[1], ice[3], ice[4]), ('лёд.ao', blast[1], ((), 4.0, 'fadeout'), 2.3))
        self.assertAlmostEqual(ice[2] - blast[2], 0.2, places=3)                                # contact у взрыва этой пробы — через 0,2 с
        late = self.played(F.shot_of(g, dict(one, leaves=dict(one['leaves'], at=1.1)), self.PLACES), [{'time': 1.0, 'position': [0.0, 0.0, -100.0]}])[2]
        self.assertAlmostEqual(late[2] - blast[2], 1.1, places=3)
        for bad in (dict(one, leaves=dict(one['leaves'], half=1)), dict(one, leaves={'ao': 'лёд.ao', 'why': '…'}), {k: v for k, v in one.items() if k != 'land'}):
            self.assertRaises(KeyError, F.shot_of, g, bad, self.PLACES)

    WAYS = {'круги': [[[0.0, 0.0, -100.0, 40.0], [1.0, 100.0, 0.0, 40.0]], [[0.0, 0.0, -200.0, 40.0], [1.0, -200.0, 0.0, 40.0]]]}

    def test_turns_of_the_ways(self):
        """take: turn у пути — каждое срабатывание события берёт свой путь, по порядку; срабатываний больше, чем путей, — отказ."""
        read = lambda what: F.shot_of(self.beams(), what, {}, self.WAYS, {})
        what = read({'event': 'x', 'misc': 'Искры', 'way': 'круги', 'take': 'turn'})
        got = self.pulled(what, [{'time': 1.0}, {'time': 2.0}])
        self.assertEqual([(t, at[0]) for _p, t, _s, at, _z in got], [(11.0, [1.0, -100.0, -40.0]), (12.0, [1.0, -200.0, -40.0])])
        self.assertRaises(KeyError, self.pulled, what, [{'time': 1.0}] * 3)
        for bad in ({'event': 'x', 'misc': 'Искры', 'way': 'круги', 'take': 'all'}, {'event': 'x', 'beam': 'Луч', 'from': 'пасть', 'to': 'круги', 'take': 'turn'}):
            self.assertRaises(KeyError, F.shot_of, self.beams(), bad, {}, self.WAYS, {'пасть': ['a', 'b']})

    def test_beam_along_the_hands(self):
        """far — луч идёт туда, куда смотрят кости группы, на столько дальше последней; им бывает и объект; on — предмет держится там же и смотрит туда же."""
        groups = {'руки': ['a', 'b'], 'глаз': ['a']}
        read = lambda what: F.shot_of(self.beams(), what, {}, self.WAYS, groups)
        blade = lambda group, t: np.array([[0.0, 0.0, -100.0], [0.0, -50.0 - t, -100.0]])
        (path, t, _spans, a, b), = self.pulled(read({'event': 'x', 'misc': 'Искры', 'from': 'руки', 'far': 1000, 'long': 1.0}), [{'time': 2.0}], blade=blade)
        self.assertEqual((path, t, a[0], b[0]), ('искры.ao', 12.0, [0.0, -62.0, -100.0], [0.0, -1062.0, -100.0]))
        (path, t, _spans, at, size), = self.pulled(read({'event': 'x', 'ao': 'сам.ao', 'on': 'руки', 'long': 1.0, 'size': 2.0}), [{'time': 2.0}], blade=blade)
        self.assertEqual((path, t, at[0], size), ('сам.ao', 12.0, [0.0, -62.0, -100.0], 2.0))
        for bad in ({'misc': 'Искры', 'from': 'глаз', 'far': 1000}, {'misc': 'Искры', 'from': 'руки', 'far': 1000, 'to': 'круги'}, {'misc': 'Искры', 'from': 'руки'}, {'misc': 'Искры', 'beam': 'Луч', 'from': 'руки', 'far': 5},
                    {'misc': 'Искры', 'on': 'глаз'}, {'misc': 'Искры', 'on': 'нет'}, {'misc': 'Искры', 'on': 'руки', 'way': 'круги'}, {'on': 'руки'}, {'misc': 'Искры', 'on': 'руки', 'far': 5}):
            self.assertRaises(KeyError, read, dict({'event': 'x', 'long': 1.0}, **bad))

    def test_part_speaks_before_its_motion(self):
        """Записи, сделанные для куска анимации, важнее записей самой анимации; нет своих — берутся общие."""
        g, own = tables(), {'hits': {'удар': [{'event': 'x', 'misc': 'Выход'}], 'кусок': [{'event': 'x', 'misc': 'Всплеск'}]}}
        got = lambda *clips: [r['land'] for r in F.shots_of(g, own, {}, *clips)]
        self.assertEqual([got('кусок', 'удар'), got('другой', 'удар'), got('удар', 'удар')], [[['всплеск.ao']], [['выход.ao']], [['выход.ao']]])

    def test_always_on_the_body(self):
        """Проходы, которые файл модели держит на теле всегда: append — поверх, standalone — вместо; главный проход и остальное — не они."""
        text = 'version 3\nAnimatedRender\n{\n\tRenderPasses = \'{"passes": [{"filename": "свет.mat", "type": "Append", "is_main": false}, {"filename": "сам.mat", "type": "Standalone"}, {"filename": "тень.mat", "type": "Other"}]}\'\n}\n'
        with mock.patch.object(bc, 'ao_chain', lambda files, ao: [text]):
            self.assertEqual(F.always_of(None, 'машина.ao'), [('свет.mat', True), ('сам.mat', D.ALONE)])
        with mock.patch.object(bc, 'ao_chain', lambda files, ao: ['AnimatedRender\n{\n\tscale = 2\n}\n']):
            self.assertEqual(F.always_of(None, 'босс.ao'), [])

    def test_point_that_hangs_on_a_bone(self):
        """Точка крепления стоит там, где её кость, со своим сдвигом в осях кости; сама кость — без сдвига."""
        W = np.stack([np.eye(4), np.eye(4)])
        W[1, :3, :3], W[1, 3, :3] = [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]], [100.0, 0.0, -30.0]
        got = F.on_bone(W, ['root', 'рука'], {'точка': ('рука', [5.0, 0.0, 0.0])}, 'точка')
        self.assertEqual(got[3, :3].tolist(), [100.0, 5.0, -30.0])
        self.assertEqual(F.on_bone(W, ['root', 'рука'], {}, 'рука')[3, :3].tolist(), [100.0, 0.0, -30.0])

    def test_point_that_does_not_turn_with_its_bone(self):
        """Лампа Дрейвена: грудь согнулась вперёд на 90°, а точка крепления осталась над ней — в осях самого босса; с полем ignore_parent_axis
        место по названной оси у точки своё, от его начала. Старые связки (recipe до 5) читают только сдвиг."""
        text = 'socket = "лампа"\n\tparent = "грудь"\n\ttranslation = "0 -1 -90"\n\tignore_parent_rotation = "yawpitchroll"\nsocket = "у пола"\n\tparent = "грудь"\n\t' \
               'scale = "0.5 0.5 0.5"\n\ttranslation = "0 -30 -2"\n\tignore_parent_axis = "z"\n\tignore_parent_rotation = "yawpitchroll"\nsocket = "рог"\n\tparent = "голова"\n\ttranslation = "1 2 3"\n}'
        W = np.stack([np.eye(4), np.eye(4)])
        W[1, :3, :3], W[1, 3, :3] = [[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]], [5.0, -20.0, -140.0]      # верх (−z) лёг вперёд (−y)
        names, new, was = ['root', 'грудь'], F.sockets_of(text, True), F.sockets_of(text)
        self.assertEqual({k: (bone, list(shift)) for k, (bone, shift) in new.items()}, {'лампа': ('грудь', [0.0, -1.0, -90.0]), 'у пола': ('грудь', [0.0, -30.0, -2.0]), 'рог': ('голова', [1.0, 2.0, 3.0])})
        self.assertEqual(F.on_bone(W, names, new, 'лампа')[3, :3].tolist(), [5.0, -21.0, -230.0])
        self.assertEqual(F.on_bone(W, names, was, 'лампа')[3, :3].tolist(), [5.0, 70.0, -141.0])
        self.assertEqual(F.on_bone(W, names, new, 'у пола')[3, :3].tolist(), [5.0, -50.0, -2.0])
        self.assertEqual(was['у пола'], ('грудь', [0.0, 0.0, 0.0]))                                                # строка scale обрывала чтение
        self.assertTrue(np.allclose(F.on_bone(W, names, new, 'лампа')[:3, :3], np.eye(3)))

    def test_a_socket_with_its_own_turn(self):
        """Клешня машины Дориани: ось x кости — вперёд (−y), точка повёрнута на 90° вокруг z — предмет на ней смотрит вперёд, а сдвиг точки
        остаётся в осях кости. До recipe 5 поворот не читался."""
        text = 'socket = "луч"\n\tparent = "клешня"\n\ttranslation = "10 0 0"\n\trotation = "-0 0 1.5708"\n}'
        claw = np.eye(4)
        claw[:3, :3], claw[3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]], [100, -50, -20]
        got = F.on_bone(np.stack([np.eye(4), claw]), ['root', 'клешня'], F.sockets_of(text, True), 'луч')
        self.assertTrue(np.allclose(got[3, :3], [100, -60, -20]))
        self.assertTrue(np.allclose(np.array([0.0, -1.0, 0.0]) @ got[:3, :3], [0, -1, 0], atol=1e-5))
        was = F.on_bone(np.stack([np.eye(4), claw]), ['root', 'клешня'], F.sockets_of(text), 'луч')
        self.assertTrue(np.allclose(was[:3, :3], claw[:3, :3]))

    def test_part_of_the_turn_is_dropped(self):
        """yawpitch — без поворотов вокруг y и x: лампа над головой держится отвесно, а за поворотом головы вокруг z идёт. Размер кости остаётся."""
        z, x = F.G.quat_rows(np.array([F.leaned((0.0, 0.0, 0.7))])).reshape(3, 3), F.G.quat_rows(np.array([F.leaned((0.0, 0.4, 0.0))])).reshape(3, 3)
        y = F.G.quat_rows(np.array([F.leaned((-0.3, 0.0, 0.0))])).reshape(3, 3)
        R = z @ x @ y
        self.assertTrue(np.allclose(F.G.quat_rows(np.array([F.leaned((-0.3, 0.4, 0.7))])).reshape(3, 3), R))
        for loose, want in (('yawpitch', z), ('pitch', z @ y), ('yaw', z @ x), ('yawroll', x), ('yawpitchroll', np.eye(3))):
            self.assertTrue(np.allclose(F.unturned(R * 1.3, loose), want * 1.3), loose)
        with self.assertRaises(ValueError):
            F.unturned(R, 'yaw tilt')

    def test_object_rides_its_bone(self):
        """Объект на кости с названным концом у близнецов едет вместе с ней, а без конца — стоит там, где кость была."""
        got, at = [], lambda bone, t: np.array([[1.0, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [10.0 * t, 0.0, -5.0, 1]])
        thing = types.SimpleNamespace(spans=lambda clips=None, until=None: [(clips and clips[0], 0.0, 1.0 if until is None else until)])
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing, lib=types.SimpleNamespace(recipe=4)),
                                     play=lambda path, place, t, spans, size, pace, ember=None: got.append(([place(x)[0].tolist() for x in (1.0, 2.0)], spans)))
        e = {'filename': 'огонь.ao', 'animation': 'fly', 'time': 1.0, 'from': {'parent_bone': 'рука'}, 'offset': {'translation': [1.0, 0.0, 0.0]}}
        F.carry(show, dict(e, end_time=1.5), lambda t: np.zeros(3), 1.0, 1.5, 2.0, at)
        F.carry(show, e, lambda t: np.zeros(3), 1.0, 4.0, 2.0, at)
        self.assertEqual(got[0][0], [[22.0, 0.0, -10.0], [42.0, 0.0, -10.0]])
        self.assertEqual(got[1][0], [[22.0, 0.0, -10.0]] * 2)
        self.assertAlmostEqual(got[0][1][-1][2], 0.5)

    def test_turned_boss_turns_his_things(self):
        """Повёрнут сам босс (swing или «анимация@градусы») — повёрнуто и то, что он ставит и носит: и место, и взгляд. Не повёрнут — числа прежние."""
        self.assertEqual([v.tolist() if hasattr(v, 'tolist') else v for v in F.spun((1.0, 2.0, 3.0), (0.0, 0.0, 0.0, 1.0), 0.0)], [[1.0, 2.0, 3.0], (0.0, 0.0, 0.0, 1.0)])
        at, way = F.spun((0.0, -100.0, -5.0), (0.0, 0.0, 0.0, 1.0), 90.0)
        np.testing.assert_allclose(at, [100.0, 0.0, -5.0], atol=1e-9)                         # «вперёд» стало +x
        np.testing.assert_allclose(way, (0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)), atol=1e-9)
        got, thing = [], types.SimpleNamespace(spans=lambda clips=None, until=None: [('idle', 0.0, 9.0 if until is None else until)], long=300.0, size=1.0)
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing, lib=types.SimpleNamespace(recipe=5)), play=lambda path, place, *a, **k: got.append(place(2.0)))
        e, post = {'filename': 'дуга.ao', 'offset': {'translation': [0.0, -50.0, 0.0]}}, np.eye(4)
        post[3, :3] = [0.0, 0.0, -30.0]
        F.carry(show, e, lambda t: np.array([7.0, 0.0, 0.0]), 1.0, 3.0, 2.0, veer=lambda t: 180.0 if t > 1.5 else 0.0)
        F.carry(show, dict(e, **{'from': {'parent_bone': 'рука'}}), lambda t: np.array([7.0, 0.0, 0.0]), 1.0, 3.0, 2.0, lambda name, t: post, veer=lambda t: 90.0)
        np.testing.assert_allclose(got[0][0], [7.0, 100.0, 0.0], atol=1e-9)
        np.testing.assert_allclose(got[1][0], [7.0, -100.0, -60.0], atol=1e-9)                # кость уже повёрнута: место — по ней, взгляд — босса
        np.testing.assert_allclose(got[1][1], (0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)), atol=1e-9)

    def test_later_link_takes_it_away(self):
        """Предмет, поставленный одним движением, убирает и следующее: события всех звеньев петли после этого — со временем от его начала."""
        rows = {'раньше': [{'name': 'шаг', 'time': 0.0}], 'в волка': [{'name': 'меч', 'time': 0.5}], 'обратно': [{'name': 'отзыв', 'time': 0.25}, {'name': 'рука'}]}
        got = F.onward(types.SimpleNamespace(events=rows.__getitem__), [(0.0, 'раньше'), (1.0, 'в волка'), (3.0, 'обратно')], 1.0, 'в волка')
        self.assertEqual([(e['name'], e['time']) for e in got], [('меч', 0.5), ('отзыв', 2.25), ('рука', 2.0)])

    def test_bare_mesh_on_a_bone(self):
        """Предмет, который объект несёт на кости, бывает и голой сеткой .fmt: меч летит Жеонору в руку."""
        files = types.SimpleNamespace(text=lambda path: self.fail('сетку читают не как .ao'), get=lambda path: b'')
        info = F.boss_model.Reader(files).ao_info('Art/Меч.fmt')
        self.assertEqual((info['fixed'], info['skins'], info['attach']), ('Art/Меч.fmt', [], []))

    def test_breath_turns_with_the_mouth(self):
        """Струя из пасти (recipe 5) повёрнута вместе с пастью и наклонена на rotation[1] вокруг её x; играет, пока не кончится её событие, а
        неравный размер вытягивает её вдоль. Поворот вокруг z — ледяной меч Жеонора в руке. Зеркальная кость — отказ."""
        got, bone = [], np.array([[1.0, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [10.0, 0.0, -50.0, 1]])     # «вперёд» пасти смотрит вверх: −z
        thing = types.SimpleNamespace(spans=lambda clips=None, until=None: [('idle', 0.0, until)], long=300.0, size=1.0)
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: thing, lib=types.SimpleNamespace(recipe=5)),
                                     play=lambda path, place, t, spans, size, pace, ember=None, reach=None: got.append((place(2.0), spans, size, reach and reach(2.0))))
        e = {'filename': 'струя.ao', 'time': 1.0, 'end_time': 3.0, 'from': {'parent_bone': 'пасть'}, 'offset': {'rotation': [0.0, math.pi / 2, 0.0], 'scale': [1.0, 7.0, 1.0]}}
        root = lambda t: np.array([100.0 * t, 0.0, 0.0])
        F.carry(show, e, root, 1.0, 3.0, 2.0, lambda name, t: bone)
        (at, turn), spans, size, reach = got[0]
        self.assertEqual((at.tolist(), spans, size, reach), ([220.0, 0.0, -100.0], [('idle', 0.0, 2.0)], 2.0, 4200.0))
        ahead = np.array([[0.0, -1.0, 0.0]]) @ F.G.quat_rows(turn[None]).reshape(3, 3)
        self.assertEqual(np.round(ahead[0], 6).tolist(), [0.0, 1.0, 0.0])                     # без наклона смотрела бы вверх, с ним — назад
        F.carry(show, dict(e, offset={}), root, 1.0, 3.0, 2.0, lambda name, t: bone)
        self.assertEqual((np.round((np.array([[0.0, -1.0, 0.0]]) @ F.G.quat_rows(got[1][0][1][None]).reshape(3, 3))[0], 6).tolist(), got[1][3]), ([0.0, 0.0, -1.0], None))
        F.carry(show, dict(e, offset={'rotation': [0.0, 0.0, math.pi / 2]}), root, 1.0, 3.0, 2.0, lambda name, t: bone)
        self.assertEqual(np.round((np.eye(3) @ F.G.quat_rows(got[2][0][1][None]).reshape(3, 3)), 6).tolist(), [[0.0, 0.0, 1.0], [-1.0, 0.0, 0.0], [0.0, -1.0, 0.0]])
        for more, hand in (({'offset': {'scale': [1.0, 1.0, 2.0]}}, bone), ({}, np.diag([-1.0, 1, 1, 1]))):
            with self.assertRaisesRegex(ValueError, 'такого ещё не было'):
                F.carry(show, dict(e, **more), root, 1.0, 3.0, 2.0, lambda name, t, hand=hand: hand)
        self.assertEqual([F.rides(e, r) for r in (4, 5)] + [F.rides({'from': {'parent_bone': 'пасть'}}, 5), F.rides({'end_time': 1.0}, 5)], [False, True, False, False])


class AutoPackTest(unittest.TestCase):
    def test_pack_that_the_game_places_itself(self):
        """«Auto» — проход поверх тела вместе с материалом тела; без него — когда материал прохода приносит в основу хоть что-то своё или
        берёт рисунок тела сам. Только для новых связок: снятые раньше рисовали без таких проходов."""
        graph = lambda *nodes, stage='Texturing': json.dumps({'nodes': [{'type': n} for n in nodes], 'links': [{'src': {'type': nodes[0]}, 'dst': {'type': 'AlbedoColor', 'stage': stage}}]})
        mat = lambda *parents: json.dumps({'version': 4, 'graphinstances': [{'parent': n} for n in parents]})
        text = {'fx/лапы.epk': 'RenderPasses {\n"passes": [{"type": "Auto", "is_main": false, "filename": "жар.mat"}, {"type": "Append", "is_main": false, "filename": "свет.mat"}, {"type": "Replace", "filename": "x.mat"}]\n}\n',
                'fx/камни.epk': 'RenderPasses {\n"passes": [{"type": "Auto", "is_main": false, "filename": "камень.mat"}, {"type": "Auto", "is_main": true, "filename": "жар.mat"}, {"type": "Auto", "filename": "кожа.mat"}, {"type": "Auto", "filename": "чешуя.mat"}]\n}\n',
                'жар.mat': mat('маска.fxgraph', 'цвет.fxgraph'), 'камень.mat': mat('основа.fxgraph', 'цвет.fxgraph'), 'кожа.mat': mat('маска.fxgraph', 'рисунок.fxgraph'), 'чешуя.mat': mat('рельеф.fxgraph', 'цвет.fxgraph'),
                'маска.fxgraph': json.dumps({'nodes': []}), 'цвет.fxgraph': graph('Add3'), 'основа.fxgraph': graph('SampleTexture', stage='Texturing_Init'), 'рисунок.fxgraph': graph('SampleAlbedoTexture'),
                'рельеф.fxgraph': json.dumps({'nodes': [], 'links': [{'src': {'type': 'SelectFloat'}, 'dst': {'type': 'IndirectColor', 'stage': 'Texturing_Init'}}]})}
        files = types.SimpleNamespace(text=lambda p: text[p])
        self.assertEqual(F.packs_of(files, 'fx/лапы.epk'), [('свет.mat', True)])
        self.assertEqual(F.packs_of(files, 'fx/лапы.epk', True), [('жар.mat', True), ('свет.mat', True)])
        self.assertEqual(F.packs_of(files, 'fx/камни.epk', True), [('камень.mat', D.ALONE), ('жар.mat', False), ('кожа.mat', D.ALONE), ('чешуя.mat', D.ALONE)])
        self.assertEqual(F.packs_of(files, 'fx/unblockable.epk', True), [])

    def test_folds_are_open_unless_told(self):
        """Затенение складок, которого материал не записал, — единица, как начинает игра; у принятых связок — прежний ноль."""
        read = lambda recipe, name: G.Run(types.SimpleNamespace(recipe=recipe), [], {}, D.DrawEnv(None, None)).read(name).a.tolist()
        self.assertEqual(read(4, 'IndirectColor'), [[0.0, 0.0, 0.0, 1.0]])
        self.assertEqual(read(3, 'IndirectColor'), [[0.0]])
        self.assertEqual(read(4, 'EmissiveColor'), [[0.0]])


class CentipedeRecordTest(unittest.TestCase):
    """Записи правила и игры, которые понадобились Отделителю и Извлекателю Предтеч."""

    shells, BEAMS = RuleTest.shells, RuleTest.BEAMS

    def balls(self, fixed=True):
        """Умение вида geometry_projectiles_spell: снаряд — в GeometryProjectiles; с признаком полёта на одной высоте или без него."""
        g = self.shells()
        own = {'ActiveSkills': [Row(Id='geometry_projectiles_spell')], 'GeometryProjectiles': [Row(Id=11, Projectile=2)],
               'Stats': g.table('Stats') + [Row(Id='projectiles_travel_at_fixed_height')], 'GrantedEffectStatSets': [Row(ConstantStats=[], ConstantStatsValues=[], ImplicitStats=[4] * fixed)]}
        return types.SimpleNamespace(table=lambda k: own.get(k) or g.table(k), ge=dict(g.ge, Шары={'StatSet': 0, 'SkillID': 11, 'ActiveSkill': 0}))

    def test_ball_of_a_spell_from_the_hand(self):
        """Снаряд чар такого вида записан в своей таблице; летит ли он, не снижаясь, сказано в самом умении; связки, снятые раньше, этого не знают."""
        one = {'event': 'contact', 'skill': 'Шары', 'reach': 800}
        self.assertEqual(F.projectile_of(self.balls(), 'Шары')['AOFiles'][0], 'искра.ao')
        self.assertEqual((F.shot_of(self.balls(), one).get('level'), F.shot_of(self.balls(False), one).get('level')), (True, None))
        for recipe, want in ((4, [True]), (3, [None]), (1, [None])):
            got = F.shots_of(self.balls(), {'recipe': recipe, 'hits': {'удар': [one]}}, {}, 'удар')
            self.assertEqual([w.get('level') for w in got], want)

    def test_beam_to_the_point_of_the_event(self):
        """to: «event» — разряд бьёт в точку, которую записало само событие: у каждого срабатывания своя, от ног босса и в его росте; без события — отказ."""
        g, read = RuleTest.beams(self), lambda what: F.shot_of(g, what, {}, {}, {'голова'})
        what, got = read({'event': 'proj', 'beam': 'Луч', 'from': 'голова', 'to': 'event', 'clips': ['hit']}), []
        self.assertEqual(what['rays'], [[['кость', 'голова'], ['событие']]])
        show = types.SimpleNamespace(kit=types.SimpleNamespace(thing=lambda p: types.SimpleNamespace(spans=lambda *a: ())), ray=lambda path, a, b, t, spans, light: got.append((t, a(t).tolist(), b(t).tolist())))
        hits = [{'time': 1.0, 'position': [10.0, -20.0, 0.0]}, {'time': 1.5, 'position': [-5.0, 0.0, -30.0]}]
        root = lambda t: np.array([0.0, -100.0 * (t - 10.0), 0.0])                          # отрезок петли начался в 10 с, босс едет вперёд
        F.stretch(show, what, hits, hits, root(10.0), 10.0, lambda group, t: np.array([[0.0, 0.0, -t]]), lambda e: root(10.0 + e['time']) + np.array(e['position']) * 3)
        self.assertEqual(got, [(11.0, [0.0, 0.0, -11.0], [30.0, -160.0, 0.0]), (11.5, [0.0, 0.0, -11.5], [-15.0, -150.0, -90.0])])
        for bad in ({'at': 1.0, 'beam': 'Луч', 'from': 'голова', 'to': 'event', 'long': 1.0}, {'event': 'x', 'beam': 'Луч', 'from': 'event', 'to': 'голова'}):
            self.assertRaises(KeyError, read, bad)
        self.assertRaises(KeyError, F.shot_of, g, {'event': 'x', 'beam': 'Луч', 'from': 'голова', 'to': 'event'}, {'event': {'at': [[0, 0]], 'why': '…'}}, {}, {'голова'})

    def test_always_on_particles_of_a_thing(self):
        """Постоянные частицы предмета (ParticleEffects { continuous_effect }) работают с его появления до конца и от кругов анимации
        заново не начинаются — шар бурь Извлекателя; связки, снятые раньше, их не знают."""
        text = 'ParticleEffects\n{\n\tcontinuous_effect = "FX_line шар.pet"\n}\nTrailsEffects\n{\n\tcontinuous_effect = "hilt дым.trl 1"\n}\n'
        self.assertEqual(F.Thing(types.SimpleNamespace(files=types.SimpleNamespace(text=lambda path: text), lib=types.SimpleNamespace(recipe=1)), 'шар.ao').steady, [('FX_line', 'шар.pet'), ('hilt', 'дым.trl')])
        th = ClockTest.thing(self); th.steady = [('FX_line', 'шар.pet')]
        for recipe, want in ((4, [('шар.pet', 10.0, 12.2, None, None)]), (3, [])):
            show, got = ClockTest.show(self, th), []
            show.kit.pet, show.kit.lib.recipe = (lambda p: [{}, {}]), recipe
            show.pet = lambda file, place, t0, t1, only, whole, lines=None: got.append((file, round(t0, 2), round(t1, 2), only, whole))
            show.play('шар.ao', lambda t: (np.zeros(3), (0.0, 0.0, 0.0, 1.0)), 10.0, th.spans(until=2.2))
            self.assertEqual([r for r in got if r[0] == 'шар.pet'], want)
            self.assertTrue(any(r[0] == 'b.pet' for r in got))

    def test_one_slope_of_a_smooth_point(self):
        """У точки CustomSmooth в строковой кривой одно своё число — наклон на обе стороны; кривая вихря Отделителя кончается ею."""
        line = F.line_of('4 0 1 Flat 1 1 Flat 2 0.5 CustomSmooth -0.75 3 0 Custom 0 0', True)
        self.assertEqual([round(line(t), 6) for t in (0.5, 1.0, 2.0, 3.0, 9.0)], [1.0, 1.0, 0.5, 0.0, 0.0])
        self.assertAlmostEqual((line(2.001) - line(1.999)) / 0.002, -0.75, places=3)
        rows = ['3', '0', '0', 'Flat', '1', '0.5', 'CustomSmooth', '2.0', '2', '1', 'Flat']
        (x, y), = D.trail_curve(rows, True)
        self.assertAlmostEqual(float(np.interp(0.5, x, y)), 0.5, places=6)
        self.assertAlmostEqual(float(np.interp(0.52, x, y) - np.interp(0.48, x, y)) / 0.08, 2.0, delta=0.15)
        self.assertIsNone(D.trail_curve(rows, False))                                      # снятые петли читают ленты по-прежнему

    def test_thrown_flight(self):
        """Яд химеры: капля вылетает туда, куда смотрят две точки события, со своей скоростью и падает по дуге; брошенная вверх летит дольше."""
        p0, here = np.array([5.0, 200.0, -300.0]), np.array([5.0, 100.0, -300.0])
        f = F.thrown_flight(p0, here, here + [0.0, 30.0, -40.0], 2.0, 1500.0, 2000.0)      # вниз и вперёд: 3 к 4
        np.testing.assert_allclose(f.v0, [0.0, -900.0, 1200.0], atol=1e-6)
        self.assertAlmostEqual(f.at(f.t1)[2], 0.0)
        self.assertAlmostEqual(f.T, (math.sqrt(1200.0 ** 2 + 2 * 2000 * 300) - 1200) / 2000)
        self.assertGreater(F.thrown_flight(p0, here, here + [0.0, 30.0, 40.0], 2.0, 1500.0, 2000.0).T, 1.2)

    def test_level_flight(self):
        """Не снижается, летит оттуда, откуда босс целит, через точку вылета и прочь из кадра с одной скоростью."""
        f = F.level_flight(np.array([30.0, -100.0, -60.0]), np.array([30.0, -40.0, -60.0]), np.array([0.0, 0.0, -90.0]), 2.0, 500.0)
        self.assertAlmostEqual(f.T, F.AWAY / 500.0)
        np.testing.assert_allclose(f.at(2.0 + 0.1) - f.at(2.0), [30.0, -40.0, 0.0], atol=1e-6)             # 50 за десятую: 3–4–5
        self.assertAlmostEqual(float(f.at(f.t0 + f.T)[2]), -60.0)

    def test_pass_without_light_shines_by_its_colour(self):
        """Проход поверх тела, которому файл отключил освещение, светит своим цветом и закрывает тело в меру своей непрозрачности; складываемый
        только добавляет. Так загораются клешни Отделителя; связки, снятые раньше, видели от такого прохода одно свечение."""
        def seen(way, recipe, **more):
            own = paint_of({}, EmissiveColor=(0.0, 0.2, 0.0, 0.0))
            heat = paint_of({'overriden_blend_mode': way, 'lighting_disabled': True}, AlbedoColor=(0.0, 0.5, 0.0, 0.25), **more)
            skin, snap = DrawTest.skin(self, [(0.0, 1.0, 'жар', True)], тело=[own], жар=[heat])
            skin.lib.recipe = recipe
            fr = DrawTest.body_frame(self, 64, skin, snap)
            fr.glow([(skin, snap)])
            return round(float(fr.colour[64 * 28 + 32, 1]), 4)
        self.assertEqual(seen('AlphaBlend', 4), 0.475)                          # (0,2 + 0,2) · 0,75 + (0,5 + 0,2) · 0,25: материал тела рисуется в проходе ещё раз, вместе со своим светом
        self.assertEqual(seen('AlphaBlend', 4, EmissiveColor=(0.0, 0.1, 0.0, 0.0)), 0.45)
        self.assertEqual(seen('Additive', 4), 0.575)                            # 0,2 + 0,2 + 0,7 · 0,25
        self.assertEqual(seen('Additive', 3), 0.425)                            # раньше его цвет не считали светом: 0,2 · 0,875 + 0,2 + 0,2 · 0,25
        skin, _snap = DrawTest.skin(self, [(0.0, 1.0, 'жар', True)], тело=[paint_of({}, AlbedoColor=(1, 1, 1, 1))], жар=[paint_of({'overriden_blend_mode': 'AlphaBlend', 'lighting_disabled': True}, AlbedoColor=(0.0, 0.5, 0.0, 0.25))])
        for recipe, want in ((4, True), (3, False)):
            skin.lib.recipe = recipe
            self.assertEqual(skin.ever(), want)

    def test_hollow_part_keeps_its_relief(self):
        """Полая деталь записана дважды: лицо и изнанка — в одних и тех же точках. Нормали по треугольникам там гасят друг друга, записанные
        в файле — нет; в позе они поворачиваются вместе с сеткой. Так снова горит глаз в маске Фикса."""
        half = np.array([[-10.0, 10, 0], [10, 10, 0], [10, -10, 0], [-10, -10, 0]])
        pos, uv = np.tile(half, (2, 1)), np.tile([[0.0, 0], [1, 0], [1, 1], [0, 1]], (2, 1))
        tri = np.array([[0, 1, 2], [0, 2, 3], [4, 6, 5], [4, 7, 6]])
        flat = np.linalg.norm(D.axes_of(pos, uv, tri, D.spots_of(pos))[0], axis=1)
        self.assertLess(float(flat.max()), 1e-6)
        way = D.axes_of(pos[:4], uv[:4], tri[:2], np.arange(4))[0][0]
        lean = lambda s: G.unit(np.array([way * s + [0.3, 0.0, 0.0]]))[0]                                     # в файле нормаль сглажена, а не ровно по треугольнику
        nrm = np.stack([lean(1.0)] * 4 + [lean(-1.0)] * 4)
        tan = np.concatenate([G.unit(np.cross(nrm, [0.0, 1.0, 0.0])), np.ones((8, 1))], 1)
        place = D.spots_of(pos, nrm)
        self.assertEqual(len(set(place.tolist())), 8)
        mesh = {'uv': uv, 'tri': tri, 'place': place, 'nrm': nrm, 'tan': tan, 'laid': D.axes_of(pos, uv, tri, place)}
        turn = np.array([[0.0, 0.6, 0.8], [-1.0, 0.0, 0.0], [0.0, -0.8, 0.6]])                               # строки: куда ушли оси x, y, z
        self.assertAlmostEqual(float(np.linalg.det(turn)), 1.0)
        for pose in (np.eye(3), turn):
            n, t = D.axes_in(pos @ pose + [5.0, 6.0, 7.0], mesh)
            np.testing.assert_allclose(n, nrm @ pose, atol=1e-6)
            np.testing.assert_allclose(t[:, :3], tan[:, :3] @ pose, atol=1e-6)
            np.testing.assert_array_equal(t[:, 3], tan[:, 3])
        old = {k: v for k, v in mesh.items() if k != 'laid'}
        old['place'] = D.spots_of(pos)
        self.assertLess(float(np.abs(D.axes_in(pos, old)[0]).max()), 1e-6)                                    # без нормалей файла — по-прежнему

    def test_ground_hit_looks_where_the_table_says(self):
        """Направление удара по земле — два байта сырой строки geometryattack: к чему и от чего. (3, 2) — от босса через точку события, (4, 2) — в цель,
        то есть прямо перед ним; у прежних связок всё по-старому, а сдвинутая патчем строка — отказ, а не случайный поворот."""
        def game(*rows):
            raw = struct.pack('<I', len(rows))
            for i, to, since in rows:
                line = bytearray(342)
                struct.pack_into('<i', line, 0, i)
                line[57], line[61] = to, since
                raw += bytes(line)
            files = types.SimpleNamespace(get=lambda path: {'data/balance/geometryattack.datc64': raw + bytes([0xbb]) * 8}[path])
            tables = {'GeometryAttack': [{'Id': i, 'Animation': [0]} for i, *_r in rows], 'MiscAnimated': [{'Id': 'Взрыв', 'AOFile': 'взрыв.ao'}]}
            return types.SimpleNamespace(files=files, table=tables.__getitem__, ge={'Волна': {'SkillID': 7}, 'Полоса': {'SkillID': 9}, 'Круг': {'SkillID': 11}})
        own = lambda recipe: {'recipe': recipe, 'hits': {'удар': [{'event': 'e', 'skill': k, 'mark': True, 'why': '-'} for k in ('Волна', 'Полоса', 'Круг')]}}
        g = game((7, 3, 2), (9, 4, 2), (11, 13, 13))
        with mock.patch.object(F, 'stats_of', lambda *_a: {}):
            self.assertEqual([bool(w.get('straight')) for w in F.shots_of(g, own(4), {}, 'удар')], [False, True, False])
            self.assertEqual([w.get('straight') for w in F.shots_of(g, own(3), {}, 'удар')], [None] * 3)
            self.assertEqual((F.aim_of(g, 'Волна'), F.aim_of(g, 'Круг')), ((3, 2), (13, 13)))
            with self.assertRaises(KeyError):
                F.shots_of(game((7, 200, 2), (9, 4, 2)), own(4), {}, 'удар')
            foot = game((7, 3, 10), (9, 10, 3), (11, 13, 13))                              # от второй точки события через первую — и обратно
            self.assertEqual([w.get('aimed') for w in F.shots_of(foot, own(4), {}, 'удар')], [1.0, -1.0, None])
            self.assertEqual([w.get('aimed') for w in F.shots_of(foot, own(3), {}, 'удар')], [None] * 3)

    def test_raw_picture_with_an_old_header(self):
        """Несжатая картинка со старым заголовком: формат — номером D3D, без DX10. Так записана таблица рассеивания, по которой красится лёд."""
        def old(code, rows, kind, w, h):
            head = bytearray(128); head[:4] = b'DDS '
            struct.pack_into('<IIIIIII', head, 4, 124, 0x1007, h, w, 0, 0, 1)
            struct.pack_into('<II', head, 76, 32, 4); struct.pack_into('<I', head, 84, code)
            return bytes(head) + np.asarray(rows, kind).tobytes()
        (full,), (half,), (two,) = (D.pictures(old(*r)) for r in ((116, [[116.7, 1.0, 0.0, 1.0], [0.03, 9.5, 0.0, 1.0]], '<f4', 2, 1), (113, [[2.0, 0.5, 0.0, 0.25]], '<f2', 1, 1), (112, [[3.0, 0.5]], '<f2', 1, 1)))
        np.testing.assert_allclose(full, [[[116.7, 1.0, 0.0, 1.0], [0.03, 9.5, 0.0, 1.0]]], rtol=1e-6)
        np.testing.assert_allclose((half[0, 0], two[0, 0]), ([2.0, 0.5, 0.0, 0.25], [3.0, 0.5, 0.0, 1.0]))

    def test_normals_of_the_body_come_from_its_files(self):
        """Нормали тела — по частям подряд, как их точки в снимке: у сетки с костями из её файла, у надетой вещи — из её собственного."""
        told = {'тело': (np.arange(12.0).reshape(4, 3), np.arange(16.0).reshape(4, 4)), 'маска': (-np.ones((3, 3)), -np.ones((3, 4)))}
        kit = types.SimpleNamespace(reader=types.SimpleNamespace(sm_info=lambda p: ('тело.smd', [])), files=types.SimpleNamespace(get=lambda p: b''),
                                    mesh=lambda p: dict(zip(('nrm', 'tan'), told['маска'])))
        parts = [{'from': 'тело.sm', 'raw': np.zeros((4, 3)), 'faces': np.array([[3, 1, 0]])}, {'from': 'маска.fmt', 'raw': np.zeros((3, 3)), 'faces': np.array([[0, 1, 2]])}]
        with mock.patch.object(D.boss_model, 'smd', lambda data, path: {'pos': np.zeros((4, 3)), 'end': 0}), mock.patch.object(D, 'axes_told', lambda data, n, end: told['тело']):
            nrm, tan = F.told_axes(kit, parts)
            np.testing.assert_array_equal(nrm, np.concatenate([told['тело'][0][[0, 1, 3]], told['маска'][0]]))
            np.testing.assert_array_equal(tan, np.concatenate([told['тело'][1][[0, 1, 3]], told['маска'][1]]))
            self.assertRaises(ValueError, F.told_axes, kit, [dict(parts[0], raw=np.zeros((5, 3)))])

    SCENE = """actions {
    on_or_create_state_damage_1 = { AddEffectPack( 'fx/трещины.epk', 0 ); SetDynamicFloat( 'heat', 0.25 ); }
    on_or_create_state_damage_10 = { AddEffectPack( 'fx/чужое.epk', 0 ); }
}"""

    def test_worn_in_a_state_with_a_number(self):
        """worn — {state, values, why}: эффект-паки состояния с этим числом; вещей в них может и не быть; величины, которых в сценарии нет, — отказ."""
        files = types.SimpleNamespace(text={'монстр.ot': self.SCENE, 'fx/трещины.epk': 'RenderPasses {}\n'}.__getitem__)
        kind, worn = {'BaseMonsterTypeIndex': 'монстр'}, {'state': 'damage_1', 'values': {'heat': 0.5}, 'why': 'середина боя'}
        self.assertEqual((F.base_packs(files, kind, worn), F.worn_of(files, kind, worn)), (['fx/трещины.epk'], []))
        for bad in (dict(worn, values={'жар': 1}), {k: v for k, v in worn.items() if k != 'why'}, dict(worn, half=1), dict(worn, state='damage_2')):
            self.assertRaises(KeyError, F.base_packs, files, kind, bad)


class WifeRecordTest(unittest.TestCase):
    """То, что понадобилось Азинии и Сафире (recipe 5): размер удара — на его объекте, тающее тело, целые группы костяных игл."""

    def test_turn_by_two_axes(self):
        """GetQuatFromBasis ставит x вдоль первой оси, а z — против второй, поперёк первой; вторая вдоль первой боком не поворачивает."""
        way, up = np.array([[1.0, 0, 0], [0, 2.0, 0], [0, 0, 1.0], [0.6, 0.0, 0.8]]), np.array([[0, 0, 1.0], [0, 0, 1.0], [1.0, 0, 0], [0, 3.0, 0]])
        rows = G.quat_rows(G.quat_basis(way, up)).reshape(-1, 3, 3)
        np.testing.assert_allclose(rows[:, 0], way / np.linalg.norm(way, axis=1)[:, None], atol=1e-6)
        np.testing.assert_allclose(rows[:, 2], -up / np.linalg.norm(up, axis=1)[:, None], atol=1e-6)
        same = G.quat_rows(G.quat_basis(way[:1], way[:1])).reshape(3, 3)
        np.testing.assert_allclose(same[0], [1.0, 0, 0], atol=1e-6)
        np.testing.assert_allclose(same @ same.T, np.eye(3), atol=1e-6)

    def test_how_far_above_a_plane(self):
        """Высота точки над плоскостью — со знаком: по ней гаснет ореол, вставший над полом."""
        g = graph([('ConstantFloat4', 0, '', {'parameters': [{'value': [0.0, 0.0, -1.0, 5.0]}]}), ('ConstantFloat3', 0, '', {'parameters': [{'value': [7.0, 8.0, -9.0]}]}), ('PlaneSignedDistance', 0, '', {})],
                  [(('ConstantFloat4', 0, 'output'), ('PlaneSignedDistance', 0, 'plane', '')), (('ConstantFloat3', 0, 'output'), ('PlaneSignedDistance', 0, 'pos', ''))])
        self.assertAlmostEqual(float(answer(g, ('PlaneSignedDistance', 0, ''))['distance'].a[0, 0]), 14.0)

    def test_nobody_to_fly_to(self):
        """Место того, к кому тянет ленты души, в петле не задано: оно так далеко, что тяга к нему — ноль."""
        g = graph([('SpecificObjectPosition', 0, '', {})])
        self.assertGreater(float(np.abs(answer(g, ('SpecificObjectPosition', 0, ''))['output'].a).max()), 1e5)

    def test_lasting_effect_with_a_mark(self):
        """«@orphan» в continuous_effect — не имя файла: частицы переживают предмет, а у нас они и так доживают своё."""
        text = 'ParticleEffects\n{\n\tcontinuous_effect = "FX_main @orphan шип.pet"\n\tcontinuous_effect = "FX_line шар.pet"\n}\n'
        self.assertEqual(F.Thing(types.SimpleNamespace(files=types.SimpleNamespace(text=lambda path: text), lib=types.SimpleNamespace(recipe=1)), 'шип.ao').steady, [('FX_main', 'шип.pet'), ('FX_line', 'шар.pet')])

    def test_two_slashes_in_a_name(self):
        """Файлы игры пишут и «epk//имя»: это тот же файл."""
        self.assertEqual(game_files.path_hash('Metadata/epk//Glow.epk'), game_files.path_hash('metadata\\epk\\glow.epk'))

    def test_light_of_the_floor_is_stretched(self):
        """Босс бьёт далеко вперёд, и пятно света под ним — овал (spot камеры): лежащее гаснет по его же краю и едет вместе с ним. У связок,
        снятых раньше, — прежний круг между боссом и целью."""
        wide, half = 0.85 * D.HALF * 1000.0, math.pi / 2
        with tempfile.TemporaryDirectory() as d:
            np.savez(Path(d, 'anim.npz'), frames=np.zeros((2, 3, 3)), faces=np.array([[0, 1, 2]]), root=np.array([[0.0, 0.0, 0.0], [30.0, 40.0, 0.0]]), fps=30.0)
            scene = F.Scene(d, {'look': [0.0, 500.0, 0.0], 'dist': 1000.0, 'spot': {'at': [0.0, 400.0], 'long': 700.0, 'turn': half}}, None, 1.0)
            for recipe, middle, long in ((4, 250.0, wide), (5, 400.0, 700.0)):
                scene.recipe = recipe
                for i, (x, y) in enumerate(((0.0, 0.0), (30.0, 40.0))):
                    rim = np.array([[x, -y - middle, 0.0], [x, -y - middle - long, 0.0], [x, -y - middle + long, 0.0], [x + wide, -y - middle, 0.0], [x - wide / 2, -y - middle, 0.0]])
                    np.testing.assert_allclose(scene.camera(i).off(rim), [0.0, 1.0, 1.0, 1.0, 0.5], atol=1e-6)
                    np.testing.assert_allclose(scene.camera(i).moved(np.array([7.0, 9.0, 0.0])).off(rim + [7.0, 9.0, 0.0]), [0.0, 1.0, 1.0, 1.0, 0.5], atol=1e-6)

    def test_burst_between_two_frames(self):
        """Капля света под копьём живёт доли кадра: с recipe 5 всплеск начинается с точностью до четверти кадра, а не ровно на нём."""
        for recipe, want in ((4, (1.0, 1.0)), (5, (1.0, 1.0 + 0.25 / 30))):
            show = F.Show(types.SimpleNamespace(lib=types.SimpleNamespace(recipe=recipe)))
            np.testing.assert_allclose(show._zero(1.0 + 0.3 / 30), want, atol=1e-9)
        np.testing.assert_allclose(show._zero(1.0 + 0.95 / 30), (1.0 + 1 / 30,) * 2, atol=1e-9)
        np.testing.assert_allclose(show._zero(-0.25 / 30), (-1 / 30, -0.25 / 30), atol=1e-9)

    def test_layer_of_an_emitter_is_whole(self):
        """Частицы одного испускателя игра кладёт одним слоем: чёрный туман вокруг места взрыва не закрывает дымку, которая в файле после него,
        хотя половина его частиц ближе к камере. Дальний испускатель — под ближним; до recipe 5 всё решали сами точки."""
        n = 4
        camera = types.SimpleNamespace(screen=lambda p, side: np.stack([p[:, 0], p[:, 1], 100.0 + p[:, 1]], 1))

        def layer(recipe, z, *rgb, mode='AlphaBlend'):
            f = {'pix': np.arange(n), 'z': np.float32(z), 'front': np.full(n, 10.0, np.float32), 'rgb': np.tile(np.array(rgb, np.float32), (n, 1)), 'glow': np.zeros((n, 3), np.float32), 'a': np.ones(n, np.float32)}
            return types.SimpleNamespace(lib=types.SimpleNamespace(recipe=recipe), smears=False, bends=False, lit=False, cut=None, solid=lambda: False, mode=mode, order=D.ORDER, path='м', shade=lambda *a, **k: f)

        def seen(recipe, *layers):
            fr = D.Frame(np.zeros((n, 3)), np.full(n, 1e9), camera, 2, 1.0, None)
            for y, z, rgb, how in layers:
                fr.add([layer(recipe, z, *rgb, mode=how)], types.SimpleNamespace(), {'place': X.Place(pos=(0.0, y, 0.0))})
            return fr.finish()
        mist, haze = (0.0, [85, 115, 90, 110], (0, 0, 0), 'AlphaBlend'), (0.0, [100] * 4, (0, 1, 0), 'AlphaBlend')
        np.testing.assert_allclose(seen(5, mist, haze)[:, 1], [1, 1, 1, 1])
        np.testing.assert_allclose(seen(4, mist, haze)[:, 1], [0, 1, 0, 1])
        behind = (50.0, [100] * 4, (0, 1, 0), 'AlphaBlend')                      # стоит дальше — закрыт, хотя в файле позже
        np.testing.assert_allclose(seen(5, mist, behind)[:, 1], [0, 0, 0, 0])
        star = (50.0, [100] * 4, (0, 0, 1), 'Additive')                          # добавочный свет — поверх, где бы ни стоял
        np.testing.assert_allclose(seen(5, star, mist)[:, 2], [1, 1, 1, 1])

    def test_depth_that_grows_with_age(self):
        """Пыль конуса: свою глубину граф сдвигает к камере по возрасту частицы — у пола старый клуб обрезан ниже молодого. До recipe 5 граф
        назывался в пропусках и ничего не сдвигал."""
        side, cam, low, was = 240, D.Camera([0.0, 0.0, 0.0], 1000.0), {}, D.DrawEnv.default
        points = [{'time': 0.0, 'value': 0.0, 'type': 'Linear'}, {'time': 1.0, 'value': 1.0, 'type': 'Linear'}]
        age, seen, curve = 'InputParticlesRender::ParticlePhase', 'SampleSpline5NoVariance', {'custom_parameter': 'ZBias Over Lifetime', 'parameters': [{'points': points, 'variance': 0.0}]}
        closer = graph([('Spline5', 0, '', curve), (age, 0, 'PixelInit', {}), (seen, 0, '', {}), ('MultiplyConst', 0, '', {'parameters': [{'value': 100.0}]}), ('OutCustomDepth', 0, '', {})],
                       [(('Spline5', 0, 'output'), (seen, 0, 'track', '')), ((age, 0, 'output', 'PixelInit'), (seen, 0, 'time', '')), ((seen, 0, 'output'), ('MultiplyConst', 0, 'a', ''))])
        snap = {'pos': np.array([[-150.0, 0.0, 0.0], [150.0, 0.0, 0.0]]), 'size': np.full((2, 2), 200.0), 'angle': np.zeros(2), 'chance': np.zeros(2), 'colour': np.ones((2, 4)), 't': 0.0, 'start': 0.0}
        phase = lambda env, run, name: G.V(G.PART, np.array([[0.2], [0.4]])) if name.endswith('::ParticlePhase') else was(env, run, name)
        for recipe in (4, 5):
            lib = shop(дым=[paint_of(SHINE, EmissiveColor=(1, 1, 1, 1)), closer])
            lib.skipped, lib.recipe, lib.hall, lib.hue = {}, recipe, 1.0, None
            with mock.patch.object(D.DrawEnv, 'default', phase):
                f = D.Swarm(lib, D.CARD, 'дым').shade(None, snap, cam, side, cam.floor_depth(side).ravel(), 1.0, None)
            shift, left = (f['z'] - f['front']) * cam.ray_length(f['pix'], side) * cam.lean, f['pix'] % side >= side // 2       # рабочий кадр зеркальный
            low[recipe] = [float(shift[left].mean()), float(shift[~left].mean())]
            self.assertEqual(sum(why == 'OutCustomDepth' for _path, why in lib.skipped), recipe < 5)
        np.testing.assert_allclose([low[4], low[5]], [[0.0, 0.0], [20.0, 40.0]], atol=0.05)

    def test_place_of_an_emitter(self):
        """Середина его костей: свои оси, размер и поворот; у прежнего формата место спрашивают у самого испускателя."""
        half = math.sqrt(0.5)
        p = X.Place((10.0, 0.0, 0.0), (0.0, 0.0, half, half), (2.0, 2.0, 2.0), [[0.0, 0.0, 0.0], [2.0, 0.0, 4.0]])
        want = np.array([10.0, 0.0, 0.0]) + (np.array([1.0, 0.0, 2.0]) * 2.0) @ G.quat_rows(np.array([[0.0, 0.0, half, half]])).reshape(3, 3)
        np.testing.assert_allclose(D.heart(types.SimpleNamespace(), {'place': p}), want)
        old = types.SimpleNamespace(place=lambda t: X.Place(bones=[[t, 0.0, 0.0], [t + 2.0, 0.0, 0.0]]))
        np.testing.assert_allclose(D.heart(old, {'t': 3.0}), [4.0, 0.0, 0.0])
        self.assertIsNone(D.heart(None, {'t': 3.0}))

    def test_thing_that_sets_another(self):
        """Копьё на своей дорожке ставит взрыв: он встаёт на пол там, где копьё в этот миг, и дальше стоит сам. Прежние связки такого события
        не видят; что предмет носит с собой, и поле, которого ещё не было, не теряются молча."""
        turn, stood = (0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4)), []

        def bear(recipe, kind='AnimatedObjectEventType', **more):
            """Что поставило копьё, которое в 2,5 с петли (0,5 с своих часов) над точкой (25, 0) на высоте 50."""
            event = dict({'type': kind, 'time': 0.5, 'filename' if kind.startswith('Attached') else 'ao_type': 'fx/взрыв.ao'}, **more)
            thing = types.SimpleNamespace(path='fx/копьё.ao', shows=lambda spans, kinds: [(event, 0.5, 0.5, False)] if kind in kinds else [], spans=lambda clips=None: clips)
            show = F.Show(types.SimpleNamespace(thing=lambda path: thing, lib=types.SimpleNamespace(recipe=recipe, skipped={})))
            show.stay = lambda path, at, start, spans, turn, size, axes: stood.append((path, np.round(at, 6).tolist(), start, spans, turn, size) + ((axes,) if axes else ()))
            del stood[:]
            show._bear(thing, None, lambda t: (np.array([10.0 * t, 0.0, -50.0]), turn), lambda x: 2.0 + x, 3.0)
            return stood, show
        self.assertEqual(bear(4)[0], [])
        self.assertEqual(bear(5)[0], [('fx/взрыв.ao', [25.0, 0.0, 0.0], 2.5, None, (0.0, 0.0, 0.0, 1.0), 1.0)])
        whole = dict(animation='boom', scale=2.0, height=4.0, offset=[5.0, 0.0], inherit_orientation=True, inherit_height=True, inherit_scale=True)
        aside = np.array([25.0, 0.0, 0.0]) + np.array([15.0, 0.0, 0.0]) @ G.quat_rows(np.array([turn])).reshape(3, 3)      # сдвиг растёт с тем, кто ставит, а свой размер его не двигает
        (path, at, start, spans, way, size), = bear(5, **whole)[0]
        self.assertEqual((path, at, start, spans, size), ('fx/взрыв.ao', [*np.round(aside[:2], 6).tolist(), -50.0 - 12.0], 2.5, ['boom'], 6.0))
        np.testing.assert_allclose(way, turn, atol=1e-9)
        (*_rest, way, _size), = bear(5, orientation=math.pi / 2, inherit_orientation=True, scale=[2.0, 2.0, 2.0])[0]
        np.testing.assert_allclose(way, (0.0, 0.0, 1.0, 0.0), atol=1e-9)
        self.assertEqual(bear(5, scale=[1.0, 2.0, 0.5], inherit_scale=True)[0][0][5:], (6.0, (0.5, 1.0, 0.25)))              # пыль под изгибом лозы: свой размер по каждой оси
        self.assertRaises(ValueError, bear, 5, speed=2.0)
        show, went = F.Show(types.SimpleNamespace()), []
        show.play = lambda *a, **more: went.append(more['axes'])
        show.stay('fx/пыль.ao', (0.0, 0.0, 0.0), 1.0, None, axes=(0.5, 1.0, 0.25))
        self.assertEqual(went, [(0.5, 1.0, 0.25)])
        got, show = bear(5, 'AttachedAnimatedObjectEventType', speed_curve='1 0 0 Linear')
        self.assertEqual((got, list(show.kit.lib.skipped)), ([], [('fx/копьё.ao', 'носит с собой взрыв.ao')]))
        with self.assertRaisesRegex(ValueError, 'max_speed'):
            bear(5, max_speed=3.0)

    def test_thing_that_takes_another_along(self):
        """Каскад льда у шипа Бейры: висит на кости того, кто его взял, поворачивается вместе с ней и едет за ней, а кончается с его движением."""
        half, got = math.sqrt(0.5), []
        post = np.eye(4); post[:3, :3] = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]; post[3, :3] = [0.0, 0.0, -30.0]          # кость лежит: её y смотрит вниз
        thing = types.SimpleNamespace(path='fx/шип.ao', sides=None, bones={'кость': post}, post=lambda bone, t, spans: np.vstack([post[:3], post[3] + [10.0 * t, 0.0, 0.0, 0.0]]))
        child = types.SimpleNamespace(spans=lambda clips=None, until=None: [((clips or ['сама'])[0], 0.0, 0.5 if until is None else until)])
        show = F.Show(types.SimpleNamespace(thing=lambda path: child, lib=types.SimpleNamespace(recipe=5, skipped={})))
        show.play = lambda path, place, start, spans, size, pace: got.append((path, place, start, spans, size, pace))
        turn, when, event = (0.0, 0.0, half, half), lambda x: 2.0 + x / 2.0, {'type': 'AttachedAnimatedObjectEventType', 'time': 0.4, 'filename': 'fx/лёд.ao', 'animation': 'каскад', 'speed': 1.0}
        carry = lambda **more: show._carry(thing, dict(event, **more), None, lambda t: (np.array([100.0, 0.0, 0.0]), turn), 0.4, 2.0, when, 3.0)
        carry(**{'from': {'parent_bone': 'кость'}, 'offset': {'translation': [0.0, 30.0, 0.0], 'rotation': [0.0, -math.pi / 2, 0.0]}})
        (path, place, start, spans, size, pace), = got
        self.assertEqual((path, start, spans, size, pace), ('fx/лёд.ao', 2.2, [('каскад', 0.0, 0.5)], 3.0, 1.0))
        for t, x in ((2.0, 0.0), (2.5, 10.0)):                                        # через полсекунды петли на часах шипа прошла секунда
            at, way = place(t)
            np.testing.assert_allclose(at, np.array([100.0, 0, 0]) + np.array([3 * x, 0.0, 0.0]) @ G.quat_rows(np.array([turn])).reshape(3, 3), atol=1e-6)
            np.testing.assert_allclose(way, turn, atol=1e-6)                          # поправка файла ставит его прямо
        moved, child.track, child.default = child.spans, (lambda clip: (clip, 0.0, 0.0)), 'лежит'      # сетка без движений (камень кометы) видна, пока её несут
        child.spans = lambda clips=None, until=None: [('лежит', 0.0, until)]
        carry(animation=None, end_time=1.4, speed_type='Stretch')
        (clip, start, until), = got[-1][3]
        self.assertEqual((clip, start, round(until, 9), got.pop()[4:]), ('лежит', 0.0, 0.8, (3.0, 1.0)))
        child.spans = moved
        carry(end_time=1.4, speed_type='Stretch', offset={'scale': [2.0, 2.0, 2.0]})
        path, place, start, spans, size, pace = got[-1]
        self.assertEqual((spans, size, round(pace, 9)), ([('каскад', 0.0, 0.4)], 6.0, 0.5))
        np.testing.assert_allclose(place(2.0)[0], [100.0, 0.0, 0.0], atol=1e-9)
        for odd in ({'speed_curve': ''}, {'offset': {'scale': [1.0, 2.0, 1.0]}}, {'from': {'parent_bone': 'нет такой'}}):
            carry(**odd)
        self.assertEqual((len(got), list(show.kit.lib.skipped)), (2, [('fx/шип.ao', 'носит с собой лёд.ao')]))

    def test_hidden_piece_hides_its_group(self):
        """Спрятан один кусок — не видно всей группы; порознь — у испускателя, который так велел, и у связок, снятых раньше."""
        one = np.zeros((10, 1), bool); one[2] = one[9] = True
        env = types.SimpleNamespace(group=4, alone=False)
        self.assertEqual(X.hidden(env, one)[:, 0].tolist(), [True] * 4 + [False] * 4 + [True] * 2)
        for own in ({'group': 1}, {'alone': True}):
            self.assertEqual(X.hidden(types.SimpleNamespace(**dict({'group': 4, 'alone': False}, **own)), one).tolist(), one.tolist())
        key, inputs = ('ComputeParticleLifetimeStateBroadcast', 0, ''), 'lifetime_ratio particle_duration frame_frac is_alive is_respawned is_culled'.split()
        nodes = [('ConstantFloat', i, '', {'parameters': [{'value': float(name in ('is_alive', 'is_culled'))}]}) for i, name in enumerate(inputs)]
        g = graph(nodes + [key + ({},)], [(('ConstantFloat', i, 'output'), key[:2] + (name, '')) for i, name in enumerate(inputs)])
        for recipe, want in ((4, False), (5, True)):
            env = X.Env(); env.count, env.group = 4, 2
            out = answer(g, key, None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=recipe))
            self.assertEqual(np.unique(out['out_culled'].a).tolist(), [want], 'recipe %d' % recipe)

    @staticmethod
    def sized(hits, drawn, more=None):
        """Игра из одних размеров: hits — {умение: (номер, шагов, тянет ли, [объекты])}, drawn — размеры рисунка."""
        def raw(rows, wide):
            return struct.pack('<I', len(rows)) + b''.join(bytes(r) for r in rows) + bytes([0xbb]) * 8 if all(len(r) == wide for r in rows) else None
        geo, misc = [], []
        for number, steps, pull, _own in hits.values():
            line = bytearray(342); struct.pack_into('<i', line, 0, number); struct.pack_into('<i', line, 48, steps); line[57] = line[61] = 13; line[111] = pull
            geo.append(line)
        for size in drawn:
            line = bytearray(44); struct.pack_into('<i', line, 36, size); misc.append(line)
        files = {'data/balance/geometryattack.datc64': raw(geo, 342), 'data/balance/miscanimated.datc64': raw(misc, 44)}
        tables = {'GeometryAttack': [{'Id': n, 'Animation': own} for n, _s, _p, own in hits.values()], 'MiscAnimated': [{'Id': 'вещь %d' % i, 'AOFile': 'вещь %d.ao' % i} for i in range(len(drawn))],
                  'Stats': [{'Id': 'active_skill_area_of_effect_radius_+%_final'}],
                  'GrantedEffectStatSets': [{'ConstantStats': [0], 'ConstantStatsValues': [(more or {}).get(k, 0)]} for k in hits]}
        return types.SimpleNamespace(files=types.SimpleNamespace(get=files.__getitem__), table=tables.__getitem__, ge={k: {'SkillID': v[0], 'StatSet': i} for i, (k, v) in enumerate(hits.items())})

    def test_thing_is_pulled_to_the_size_of_its_hit(self):
        """Игра тянет объект удара по земле до радиуса удара: волна, нарисованная на 1000, у удара в 435 — в 0,435 раза меньше; прибавка умения
        к радиусу тянет и её. Не тянет, где в таблице нет признака или у рисунка не записан размер."""
        g = self.sized({'Волна': (7, 40, 1, [0]), 'Конус': (8, 55, 1, [1, 2]), 'Копьё': (9, 9, 0, [1])}, [1000, 625, 0], {'Конус': 50})
        self.assertEqual([[round(x, 3) for x in F.pulled_of(g, k)] for k in ('Волна', 'Конус', 'Копьё')], [[0.435], [1.435, 1.0], [1.0]])
        own = lambda recipe: {'recipe': recipe, 'hits': {'удар': [{'event': 'e', 'skill': 'Конус', 'mark': True, 'why': '-'}, {'event': 'e', 'misc': 'вещь 0', 'why': '-'}]}}
        self.assertEqual([[round(x, 3) for x in w['pull']] for w in F.shots_of(g, own(5), {}, 'удар')], [[1.435, 1.0], [0.435]])
        self.assertEqual([w.get('pull') for w in F.shots_of(g, own(4), {}, 'удар')], [None, None])
        g.files.get = lambda path: b'\x01\0\0\0' + bytes(340) + bytes([0xbb]) * 8          # патч сдвинул столбцы
        del g._sizes
        self.assertRaises(KeyError, F.pulled_of, g, 'Волна')

    def test_whose_thing_it_is(self):
        """Объект назван своим именем, а ставят его два умения разного размера — правило говорит, чей он (by); ничей — как нарисован."""
        g = self.sized({'Малый': (7, 24, 1, [0]), 'Большой': (8, 35, 1, [0, 1])}, [280, 280, 100])
        put = lambda **more: round(F.spot_of(g, dict({'event': 'e', 'misc': 'вещь 0', 'places': 'тут', 'why': '-'}, **more), {'тут': {'at': [[0, 0]]}}, 5)['size'], 3)
        self.assertEqual([put(by='Малый'), put(by='Большой'), put(misc='вещь 1'), put(misc='вещь 2'), put(size=2.0)], [0.932, 1.359, 1.359, 1.0, 2.0])
        for bad in ({}, {'by': 'Малый', 'misc': 'вещь 1'}):
            self.assertRaises(KeyError, put, **bad)
        self.assertRaises(KeyError, F.spot_of, g, {'event': 'e', 'misc': 'вещь 0', 'by': 'Малый', 'places': 'тут', 'why': '-'}, {'тут': {'at': [[0, 0]]}}, 4)

    def test_one_value_led_twice(self):
        """Исчезла и появилась в одной анимации: величину ведут два события — каждое со своего начала, до первого — с чего начнёт оно."""
        marks = [{'name': 'вид', 'time': 1.0, 'curve': '2 1.0 1 Linear 1.5 0 Linear'}, {'name': 'вид', 'time': 0.25, 'curve': '2 0.25 0 Linear 0.75 1 Linear'}, {'name': 'свет', 'time': 0.0, 'curve': '2 0 0 Linear 1 1 Linear'}]
        got = F.turns_of(marks, 10.0)
        self.assertEqual(list(got), ['вид'])                    # одно событие ведёт свою величину как прежде
        self.assertEqual([round(got['вид'](10.0 + t), 6) for t in (0.0, 0.25, 0.5, 0.75, 0.99, 1.0, 1.25, 1.5, 3.0)], [0.0, 0.0, 0.5, 1.0, 1.0, 1.0, 0.5, 0.0, 0.0])

    def melted(self, recipe=5, over=False, shift=0.0, there=1.0, least=128, seen=0.5):
        """Кадр с квадратом тела, который добавка тянет вверх экрана на shift и вырезает: видно там, где непрозрачность there не ниже порога."""
        fade = paint_of({'overriden_blend_mode': 'AlphaTestWithShadow', 'alphatest_threshold': least}, AlbedoColor=(1, 1, 1, there), EmissiveColor=(0.0, 0.3, 0.0, 0.0))
        lift = graph([('InputVertexPosition', 0, 'VertexInit', {}), ('AddConst4', 0, '', {'parameters': [{'value': [0.0, -shift, 0.0, 0.0]}]}), ('VertexPosition', 0, 'VertexInit', {})],
                     [(('InputVertexPosition', 0, 'output', 'VertexInit'), ('AddConst4', 0, 'a', '')), (('AddConst4', 0, 'output'), ('VertexPosition', 0, 'input', 'VertexInit'))])
        skin, snap = DrawTest.skin(self, [(0.0, 1.0, 'чары', over)], тело=[paint_of({}, AlbedoColor=(1, 1, 1, 1))], чары=[fade, lift])
        skin.lib.recipe = recipe
        snap = dict(snap, t=seen)
        return skin, snap, DrawTest.body_frame(self, 64, skin, snap)

    def test_when_the_body_melts(self):
        """Тело растворяет только добавка к его же материалу, вырезающая рисунок, и только пока она идёт; связки, снятые раньше, — при целом теле."""
        for more, want in (({}, 128 / 255), ({'least': 51}, 0.2), ({'recipe': 4}, None), ({'over': True}, None), ({'seen': 1.5}, None)):
            skin, snap, _fr = self.melted(**more)
            self.assertEqual(skin.melting(snap), want, more)
            self.assertTrue(skin.ever())

    def test_body_that_melts(self):
        """Точка растянутого тела берёт цвет оттуда, где стояла; где оно вырезано — пол, и по глубине тоже; своё свечение идёт за ним."""
        n = 64
        floor, far = np.full((n * n, 3), 0.05, np.float32), None
        def seen(**more):
            skin, snap, fr = self.melted(**more)
            far = fr.camera.floor_depth(n).ravel()
            body = fr.depth < far - 1e-6
            fr.colour = np.where(body[:, None], np.float32([0.4, 0.2, 0.1]), floor)
            fr.melt([(skin, snap)], floor.copy(), far)
            fr.glow([])
            now = fr.depth < far - 1e-6
            return body.reshape(n, n), now.reshape(n, n), fr.colour.reshape(n, n, 3)
        was, now, colour = seen()
        self.assertGreater(was.sum(), 200)
        self.assertLess(np.abs(was ^ now).sum(), 0.12 * was.sum())       # ничего не сдвинуто: то же место, кроме точек края
        y, x = np.argwhere(was).mean(0).astype(int)
        np.testing.assert_allclose(colour[y, x], [0.4, 0.5, 0.1], atol=0.01)      # свой цвет и своё свечение
        _was, now, colour = seen(there=0.2)
        self.assertEqual(int(now.sum()), 0)
        np.testing.assert_allclose(colour, 0.05, atol=1e-6)
        _was, now, colour = seen(shift=60.0)
        middle = lambda on: np.argwhere(on).mean(0)
        self.assertGreater(float(np.abs(middle(now) - middle(was)).max()), 4.0)
        y, x = middle(now).astype(int)
        np.testing.assert_allclose(colour[y, x], [0.4, 0.5, 0.1], atol=0.01)

    def test_shadow_goes_with_the_body(self):
        """Тень на полу остаётся на столько, сколько осталось от тела; под ним самим она продолжена, и света ламп в том, что было бы снято, нет."""
        n = 64
        def seen(there):
            skin, snap, fr = self.melted(there=there)
            far = fr.camera.floor_depth(n).ravel()
            body, floor = fr.depth < far - 1e-6, np.full((n * n, 3), 0.05, np.float32)
            shade = np.where(np.arange(n * n)[:, None] % n > n // 2, 0.6, 1.0).astype(np.float32)      # справа — тень
            lamp = np.full((n * n, 3), np.float32([0.0, 0.02, 0.0]))
            fr.colour, fr.lamp = np.where(body[:, None], np.float32([0.4, 0.2, 0.1]), floor * shade) + lamp, lamp.copy()
            fr.melt([(skin, snap)], floor + lamp, far, lamp.copy())
            return body.reshape(n, n), fr.colour.reshape(n, n, 3), fr.calm.reshape(n, n, 3), fr.lamp.reshape(n, n, 3)
        body, whole, calm, lamp = seen(1.0)
        y, x = np.argwhere(body).mean(0).astype(int)
        np.testing.assert_allclose(whole[2, 60], [0.03, 0.05, 0.03], atol=2e-3)      # тело целое — тень, как снята
        np.testing.assert_allclose(whole[2, 2], [0.05, 0.07, 0.05], atol=2e-3)
        np.testing.assert_allclose(calm[2, 60], 0.03, atol=2e-3)
        np.testing.assert_allclose(calm[y, x], [0.4, 0.2, 0.1], atol=0.01)
        np.testing.assert_allclose(whole - calm, lamp, atol=1e-6)
        _body, gone, calm, _lamp = seen(0.2)
        np.testing.assert_allclose(gone, np.broadcast_to([0.05, 0.07, 0.05], gone.shape), atol=1e-6)      # тела нет — нет и тени
        np.testing.assert_allclose(calm, 0.05, atol=1e-6)

    def test_picture_goes_on_under_the_body(self):
        """Под закрытым местом — то, что вокруг него, а край, где закрытое уже подмешано, в счёт не идёт."""
        n = 32
        what = np.tile(np.linspace(0.0, 1.0, n, dtype=np.float32)[None, :, None], (n, 1, 1))
        hole = np.zeros((n, n), bool)
        hole[10:20, 10:20] = True
        dirty = what.copy()
        dirty[8:22, 8:22] = 9.0                                 # тело и две точки подмешанного края
        got = D.under(dirty.reshape(-1, 1), hole.ravel(), n, 2).reshape(n, n)
        np.testing.assert_allclose(got[~hole & (dirty[..., 0] < 5)], what[..., 0][~hole & (dirty[..., 0] < 5)], atol=1e-6)
        self.assertLess(float(np.abs(got - what[..., 0]).max()), 0.2)
        np.testing.assert_allclose(D.under(dirty.reshape(-1, 1), np.ones(n * n, bool), n), 0.0)      # не видно ничего — и продолжать нечего

    def test_floor_without_the_body(self):
        """Пол под исчезнувшим телом — такой же, как у съёмки: точки взяты с кадров Blender, снятых в один вид и с пятном-овалом, и с боссом в земле,
        и с боссом, который прошёл вперёд. До этого он пропадал весь: под телом был пустой фон рамки."""
        shots = (({'look': [49.3397448944144, 568.7372399062484, 70.50415546684636], 'dist': 1603.3451873522577, 'size': 1300.0122114893518, 'spot': {'at': [33.15064730259646, 382.12616802805223], 'long': 677.9356104711978, 'turn': 1.4842598409776167}}, False, 0.0,
                  {(150, 240): (52, 55, 61), (210, 300): (74, 76, 80), (262, 268): (68, 70, 76), (330, 200): (48, 52, 57), (300, 130): (44, 48, 52), (235, 265): (76, 78, 83)}),
                 ({'look': [-23.097046977407462, 117.81168565040734, 230.53631224216565], 'dist': 1512.4964855511944, 'size': 898.1016505432128}, True, 611.0,
                  {(354, 178): (52, 55, 60), (385, 133): (37, 39, 43), (392, 159): (39, 42, 46), (338, 390): (37, 40, 43), (337, 366): (43, 46, 50), (349, 153): (49, 52, 56)}),
                 ({'look': [-10.916777167862318, 50.51141035025681, 151.8407585609033], 'dist': 944.3634669426659, 'size': 618.736505342262}, False, 418.1,
                  {(371, 331): (49, 51, 56), (361, 253): (63, 65, 70), (354, 178): (58, 60, 65), (385, 133): (43, 45, 49), (240, 154): (40, 44, 50), (392, 159): (46, 48, 52)}))
        with tempfile.TemporaryDirectory() as d:
            for camera, cut, ahead, points in shots:
                np.savez(Path(d) / 'anim.npz', frames=np.zeros((1, 3, 3), np.float32), faces=np.zeros((0, 3), np.int64), root=np.array([[0.0, ahead, 0.0]]), fps=30.0, cut=np.array(cut))
                scene = F.Scene(d, camera, bc.background(), bc.LIGHT)
                floor = scene.ground(0)
                for (row, column), rgb in points.items():
                    self.assertLessEqual(float(np.abs(floor[row, column] - rgb).max()), 1.6, (camera['dist'], row, column))
                np.testing.assert_allclose(floor[0], np.round(bc.background())[0])          # за пятном — фон рамки
                self.assertIs(scene.ground(0), floor)
                scene.recipe = 5
                lamp = [(np.array([0.0, -ahead, -100.0]), np.array([0.0, 2.0, 0.0]), 900.0)]
                (dark, deep, none), (lit, _deep, own) = scene.bare(0), scene.bare(0, lamp)
                self.assertIsNone(none)
                np.testing.assert_allclose(lit - own, dark, atol=1e-5)
                self.assertGreater(float(own[:, 1].max()), 0.01)
                np.testing.assert_allclose(D.to_srgb(dark.reshape(960, 960, 3)[::2, ::2]) * 255.0, floor, atol=0.02)

    def test_zone_colour_after_the_body_is_gone(self):
        """Таблица цвета места меняет только то, что прибавили эффекты. Пол там, где стояло растаявшее тело, эффектом не считается: раньше на нём
        оставался тёмный силуэт косы."""
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            np.savez(Path(d) / 'anim.npz', frames=np.zeros((1, 3, 3), np.float32), faces=np.zeros((0, 3), np.int64), root=np.zeros((1, 3)), fps=30.0)
            scene = F.Scene(d, {'look': [0, 0, 100], 'dist': 1500}, np.zeros((48, 48, 3)), 2.0, 48)
            even = ((np.arange(F.CUBE) + 0.5) / F.CUBE) ** 4.4                                   # место, где тёмное чернеет, а светлое почти нет
            scene.recipe, scene.cube = 5, np.stack(np.meshgrid(even, even, even, indexing='ij')[::-1], -1).astype(np.float32)
            floor, img = np.full((96 * 96, 3), 0.05, np.float32), np.full((48, 48, 3), 230.0)    # снято целое тело во весь кадр, а сейчас его нет
            out = {}
            for calm in (None, floor.copy()):
                fr = D.Frame(floor.copy(), np.full(96 * 96, D.BIG), scene.camera(0), 96, 2.0, None)
                fr.calm = calm
                scene.save(fr, img, Path(d) / 'к.png')
                out[calm is None] = np.asarray(Image.open(Path(d) / 'к.png'), float)
        np.testing.assert_allclose(out[False], np.round(D.to_srgb(np.float32(0.05)) * 255.0), atol=1.0)
        self.assertLess(float(out[True].max()), 45.0)

    def test_colour_between_points_of_the_body(self):
        """Цвет берётся между соседними точками тела, а пол рядом с краем в него не примешан; чего на кадре нет — средний."""
        colour, own = np.tile(np.float32([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]), (2, 1)), np.array([True, False, True, True])
        got = D.picked(colour, own, np.array([[0.5, 0.5], [1.0, 0.5], [1.0, 1.5], [9.0, 9.0]]), 2)
        np.testing.assert_allclose(got[:3], [[1, 0, 0], [1, 0, 0], [0.5, 0.5, 0]], atol=1e-6)
        np.testing.assert_allclose(got[3], got[:3].mean(0), atol=1e-6)

    def test_each_part_has_its_own_material(self):
        """Картинка цвета у частей одна, а материал .ao назвал каждой свой: призрак светится по своему, а не по материалу сетки. Снятое раньше —
        с материалом, который первым нашёлся по картинке."""
        part = lambda mat, at: {'texture': 't.dds', 'from': 'x.sm', 'mat': mat, 'raw': np.arange(9.0).reshape(3, 3) + at, 'faces': np.array([[0, 1, 2]])}
        parts = [part('призрак.mat', 0), part('общий.mat', 50), part('Призрак.mat', 90)]
        reader = types.SimpleNamespace(parts_of=lambda *a, **k: parts, sm_info=lambda sm: (None, [('общий.mat', 3)], None), colour_texture=lambda mat: 't.dds')
        body, plan = types.SimpleNamespace(groups={}, span=lambda c: (c, 0, 1)), {'variety': {'AOFiles': ['x.ao']}, 'skin': None}
        got = {}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(bc, 'extras', lambda plan, loop: []), mock.patch.object(F, 'told_axes', lambda kit, parts: (np.zeros((9, 3)), np.zeros((9, 4)))):
            np.savez(Path(d) / 'anim.npz', frames=np.zeros((2, 9, 3)), faces=np.arange(9).reshape(3, 3), mats=np.zeros(3, int), uv=np.zeros((9, 2)))
            for recipe in (4, 5):
                kit = types.SimpleNamespace(reader=reader, lib=types.SimpleNamespace(recipe=recipe))
                got[recipe] = [(who.tolist(), mat) for who, _mesh, mat in F.skins_on(kit, plan, body, {'seq': [('bite', 1)]}, types.SimpleNamespace(folder=Path(d)))]
            self.assertEqual(got, {4: [(list(range(9)), 'общий.mat')], 5: [([0, 1, 2, 6, 7, 8], 'призрак.mat'), ([3, 4, 5], 'общий.mat')]})
            parts.append(part('общий.mat', 99))                 # частей больше, чем в снимке
            self.assertRaises(ValueError, F.skins_on, kit, plan, body, {'seq': [('bite', 1)]}, types.SimpleNamespace(folder=Path(d)))

    def test_body_of_a_ghost(self):
        """Тело, чей материал смешивается по непрозрачности: сквозь него виден пол, своего цвета на нём столько, сколько света у вещей удара,
        а светит оно само. Снятое раньше оставалось сплошным."""
        paint = paint_of({'overriden_blend_mode': 'AlphaBlend'}, AlbedoColor=(1, 1, 1, 0.25), EmissiveColor=(0.0, 0.4, 0.0, 0.0))
        base = DrawTest.skin(self, тело=[paint])[0].mesh
        pos, n = base['raw'], 64
        for recipe, want in ((4, None), (5, True)):
            lib = shop(тело=[paint])
            lib.recipe, lib.hall, lib.tint, lib.hue = recipe, 0.2, {}, None
            skin, snap = D.Glow(lib, base, 'тело'), {'local': pos, 'origin': [0.0, 0, 0], 't': 0.0, 'start': 0.0, 'lines': {}}
            self.assertEqual(skin.ghost is not None, bool(want))
            self.assertTrue(skin.ever())
        floor, fr = np.full((n * n, 3), 0.06, np.float32), DrawTest.body_frame(self, n, skin, snap)
        far = fr.camera.floor_depth(n).ravel()
        body = fr.depth < far - 1e-6
        fr.colour = np.where(body[:, None], np.float32([0.8, 0.4, 0.2]), floor)
        fr.haunt([(skin, snap)], floor.copy(), far)
        np.testing.assert_allclose(fr.colour, floor)           # само тело — прозрачный слой, а кадр под ним — без тела
        np.testing.assert_allclose(fr.depth, far)
        fr.finish()
        middle = np.argwhere(body.reshape(n, n)).mean(0).astype(int)
        light = np.float32([0.8, 0.4, 0.2]) * D.HAZE * 0.2 + [0.0, 0.4, 0.0]
        np.testing.assert_allclose(fr.colour.reshape(n, n, 3)[middle[0], middle[1]], 0.06 * 0.75 + light * 0.25, atol=2e-3)
        self.assertAlmostEqual(float(fr.colour[0, 0]), 0.06, 5)
        lib.shade, lib.tint = {'тело': 0.5}, {'тело': (1.0, 0.5, 0.0)}          # своя доля и свой оттенок материала
        np.testing.assert_allclose(skin.dusk(), [0.5, 0.25, 0.0])

    def test_ribbon_names_what_it_does_not_know(self):
        """Чего лента о себе не говорит, то граф считает нулём — и это названо среди пропущенного, а не гасит ленту молча."""
        side, (cam, floor) = 200, DrawTest.flat(self)
        asks = lambda what: graph([(what, 0, 'Texturing', {}), ('EmissiveColor', 0, 'Texturing', {})], [((what, 0, 'output', 'Texturing'), ('EmissiveColor', 0, 'input', 'Texturing'))])

        def silent(recipe, what):
            lib = shop(лента=[asks(what)])
            lib.recipe, lib.hall, lib.tint, lib.hue = recipe, 0.2, {}, None
            t = D.Ribbon(lib, {'material': 'лента', 'segment_duration': '5'}, 3)
            t.shade(None, {'t': 1.0, 't0': 0.0, 't1': 1.0, 'path': lambda x: np.array([[200 * x - 100, y, -1.0] for y in (-30.0, 30.0)])}, cam, side, floor, 1.0, None)
            return list(lib.skipped)
        self.assertEqual([silent(4, 'InputTrailRowMask'), silent(5, 'InputTrailRowMask')], [[], [('лента', 'вход TrailRowMask')]])
        self.assertEqual([silent(5, 'InputTrail' + x) for x in ('StartDistance', 'Gradient')], [[], []])

    def test_lamp_flies_with_its_bone(self):
        """Лампа предмета висит на его кости и летит с ней; у снятого раньше она стояла в начале предмета."""
        light = {'bone': 'ядро', 'usual': '', 'states': {'': {'colour': (1.0, 2.0, 0.5), 'position': (0.0, 0.0, -3.0), 'radius': 100.0}}}
        def post(bone, t, spans):
            W = np.eye(4)
            W[3, :3] = [10.0 * t, 0.0, -5.0]
            return W
        thing = types.SimpleNamespace(lamps=[light], shows=lambda spans, kinds: [], post=post, sides=(1.0, 1.0, 1.0))
        for recipe, want in ((4, [100.0, 0.0, -56.0]), (5, [140.0, 0.0, -66.0])):
            show = F.Show(types.SimpleNamespace(lib=types.SimpleNamespace(recipe=recipe, skipped={})))
            show._lit(thing, [('полёт', 0.0, 4.0)], lambda t: (np.array([100.0, 0.0, -50.0]), np.eye(3)), lambda x: 1.0 + x, 2.0, 1.0)
            at, rgb, radius = show.lamps[0].at(3.0)
            np.testing.assert_allclose(at, want)
            self.assertEqual((rgb.tolist(), radius), ([1.0, 2.0, 0.5], 100.0))
            self.assertIsNone(show.lamps[0].at(5.5))

    def test_lamp_of_a_thing_put_out(self):
        """effects.dark гасит и лампу предмета (object): ни дорожки света, ни блока Lights; раньше recipe 5 — отказ, предмета нет — отказ."""
        path, one = 'Metadata/волна.ao', {'object': 'Metadata/волна.ao', 'why': 'запись боя'}
        files = types.SimpleNamespace(text=lambda p: 'version 3' if p == path else '')
        self.assertEqual([F.unlit_of(files, x) for x in ({}, {'recipe': 5, 'dark': [one, {'bone': 'head', 'why': '…'}]})], [set(), {path}])
        self.assertEqual(F.dark_of({'recipe': 5, 'dark': [one, {'bone': 'head', 'why': '…'}]}), {'head'})
        for recipe, bad in ((4, one), (5, dict(one, bone='head')), (5, dict(one, why='')), (5, dict(one, object='Metadata/нет.ao'))):
            self.assertRaises(KeyError, F.unlit_of, files, {'recipe': recipe, 'dark': [bad]})
        light = {'bone': None, 'usual': '', 'states': {'': {'colour': (1.0, 2.0, 0.5), 'position': (0.0, 0.0, -3.0), 'radius': 100.0}}}
        key = lambda *v: np.array([[0.0, *v], [60.0, *v]])
        burn = {'place': key(0.0, 0.0, -9.0), 'colour': key(1.0, 1.0, 1.0), 'radius': key(50.0), 'fps': 30.0, 'length': 2.0}
        thing = types.SimpleNamespace(path=path, lamps=[light], laps={}, lift=0.0, size=1.0, sides=None, shows=lambda spans, kinds: [], track=lambda clip: ('ход', 0.0, 2.0), fires=lambda: {'ход': [burn]},
                                      spans=lambda *a: [('ход', 0.0, 2.0)], post=lambda *a: np.eye(4))
        for unlit, lamps, own in ((frozenset(), 2, 1), (frozenset({path}), 0, 0)):
            show = F.Show(types.SimpleNamespace(lib=types.SimpleNamespace(recipe=5, skipped={})))
            show.unlit = unlit
            show._shine(thing, [('ход', 0.0, 2.0)], lambda t: (np.zeros(3), np.eye(3)), lambda x: x, 1.0, 1.0)
            self.assertEqual(len(show.lamps), lamps)
            show.lamps = []
            show._own_lamps(thing, None, lambda t: np.zeros(3), 0.0)
            self.assertEqual(len(show.lamps), own)

    def test_light_through_a_thin_layer(self):
        """Лампа светит сквозь слой по его же числам: чего не просвечивает — с изнанки темно, что просвечивает целиком — светло и оттуда."""
        lamp, p, n = [(np.array([0.0, 0.0, -100.0]), np.array([0.5, 0.5, 0.5]), 300.0)], np.zeros((3, 3), np.float32), np.float32([[0, 0, 1.0], [0, 0, 1.0], [0, 0, -1.0]])
        got = L.shine(lamp, p, n, np.float32([[0.0], [1.0], [0.0]]), np.float32([[1.0]]))[:, 0]
        self.assertEqual(got[0], 0.0)
        self.assertGreater(got[2], 0.0)
        self.assertEqual(L.shine(lamp, p[1:2], n[1:2], np.float32([[1.0]]))[0, 0], got[1])
        self.assertAlmostEqual(float(L.shine(lamp, p[2:], n[2:], np.float32([[1.0]]))[0, 0]), float(got[2]), 6)
        three = L.shine(lamp, p[:1], np.float32([[1.0, 0, 0]]), np.float32([[0.0, 0.5, 1.0]]))[0]
        self.assertEqual(three[0], 0.0)
        self.assertLess(three[1], three[2])

    def test_layer_that_names_no_colour(self):
        """Материал не назвал цвета слоя — у игры он чисто зелёный (дым за шарами Дравена), а у снятого раньше был белым."""
        got = {}
        for recipe in (4, 5):
            lib = shop(дым=[paint_of(dict(SHINE, overriden_blend_mode='AlphaBlend'), EmissiveColor=(0.0, 0.0, 0.0, 0.0))])
            lib.recipe, lib.hall, lib.tint, lib.hue = recipe, 0.2, {}, None
            side, (cam, floor) = 64, DrawTest.flat(self)
            pos = np.array([[-90.0, -90, -1], [90, -90, -1], [90, 90, -1], [-90, 90, -1]])
            skin = D.Skin(lib, {'pos': pos, 'uv': np.zeros((4, 2)), 'nrm': np.tile([0.0, 0.0, -1.0], (4, 1)), 'tan': np.tile([1.0, 0, 0, 1], (4, 1)), 'tri': np.array([[0, 1, 2], [0, 2, 3]]), 'cuts': None}, 'дым')
            f = skin.shade(None, {'local': pos, 'origin': [0.0, 0.0, 0.0], 't': 0.0, 'start': 0.0}, cam, side, np.full(side * side, 1e9), 1.0, None)
            got[recipe] = (f['rgb'] + f['glow']).mean(0)
        self.assertGreater(got[4][1], 0.5)
        np.testing.assert_allclose(got[4], got[4][1], rtol=1e-6)
        np.testing.assert_allclose(got[5], [0.0, got[4][1], 0.0], rtol=0.05)

    def soft(self, recipe=5, front=None, mode='DownScaledAddablend', size=20):
        """Кадр с квадратом size × size ровного слоя посередине; front — глубина тела в левой половине кадра."""
        side = 64
        depth = np.full((side, side), 1e9)
        if front is not None:
            depth[:, :side // 2] = front
        fr = D.Frame(np.zeros((side * side, 3)), depth.ravel(), D.Camera([0.0, 0.0, 0.0], 100.0), side, 1.0, None)
        y, x = (v.ravel() for v in np.mgrid[22:22 + size, 22:22 + size])
        f = {'pix': y * side + x, 'z': np.full(size * size, 100.0, np.float32), 'front': np.full(size * size, 100.0, np.float32), 'rgb': np.full((size * size, 3), 0.2, np.float32), 'a': np.full(size * size, 0.1, np.float32), 'order': 5}
        return side, fr, fr._softly(f, 0.35), f

    def test_outline_painted_in_a_smaller_frame(self):
        """Слой DownScaledAddablend игра рисует в уменьшенный кадр: край его мягкий, света столько же, а на тело перед собой он не заходит."""
        side, fr, got, was = self.soft()
        k = D.SMALL * side / (2 * D.HALF * 100.0)
        self.assertGreater(k, 2.0)
        image = np.zeros(side * side)
        image[got['pix']] = got['rgb'][:, 0]
        image = image.reshape(side, side)
        self.assertAlmostEqual(image.sum(), 0.2 * 400, delta=0.5)
        self.assertAlmostEqual(image[32, 32], 0.2, 5)
        row = image[32, 14:32]
        self.assertTrue((np.diff(row) >= -1e-7).all())
        self.assertGreaterEqual(int(((row > 0.01) & (row < 0.19)).sum()), 3)
        self.assertAlmostEqual(float(got['a'].sum()), 0.1 * 400, delta=0.5)
        _side, _fr, got, _was = self.soft(front=50.0)
        self.assertTrue((got['pix'] % side >= side // 2).all())
        _side, fr, _got, was = self.soft()
        fr.camera, was['z'] = None, was['z'] * 100             # так далеко, что точка уменьшенного кадра мельче нашей
        self.assertIs(fr._softly(was, 0.35), was)

    def test_lamp_that_burns_a_part_of_the_loop(self):
        """effects.lamps с line: лампу включает посреди петли событие её сценария, к концу петли она гаснет. Петлям, снятым раньше, такое поле — отказ."""
        one = {'bone': 'light', 'state': '', 'line': [[1.0, 0], [2.0, 1], [3.0, 1], [4.0, 0]], 'why': '-'}
        self.assertEqual(F.states_of({'recipe': 5, 'lamps': [one]}), {'light': {'state': '', 'line': [[1.0, 0.0], [2.0, 1.0], [3.0, 1.0], [4.0, 0.0]]}})
        for bad in (dict(recipe=4, lamps=[one]), dict(recipe=5, lamps=[dict(one, line=[[1, 1]])]), dict(recipe=5, lamps=[dict(one, line=[[1, 0], [1, 1]])]), dict(recipe=5, lamps=[dict(one, line=[[1, 0], [2, 1.5]])])):
            self.assertRaises(KeyError, F.states_of, bad)
        block = 'Lights { light = "point_light" bone_name = "light" state = "" colour = "0.3 1.2 0.6" radius = 500 state = "on_death" colour = "0 0 0" radius = 0 } '
        kit = types.SimpleNamespace(files=types.SimpleNamespace(text=lambda p: 'client { ' + block + '}'), lib=types.SimpleNamespace(recipe=5))
        spans = [(0.0, 5.0, 'анимация', lambda t: [np.eye(4)], 0.0)]
        fight, sockets = F.states_of({'recipe': 5, 'lamps': [one]}), {'light': ('root', [0.0, -60.0, -270.0])}
        lamp, = F.lamps_on(kit, 'босс.ao', spans, ['root'], lambda t: np.zeros(3), 5.0, (), 1.0, fight, sockets)
        self.assertEqual([None if x is None else round(float(x[1][1]), 6) for x in (lamp.at(t) for t in (0.5, 1.5, 2.5, 3.75, 4.5))], [None, 0.6, 1.2, 0.3, None])
        np.testing.assert_allclose(lamp.at(2.5)[0], [0.0, -60.0, -270.0])
        self.assertEqual(lamp.at(1.5)[2], 500.0)


class FrostTest(unittest.TestCase):
    """Иней на полу под взрывом Файи: предмет, который объект несёт на своей кости, его величины и слой, лежащий на земле (recipe 4)."""

    def kit(self, recipe=4, **own):
        """Набор, где взрыв.ao несёт на первой своей кости пол.ao: неподвижную сетку из двух частей."""
        own = dict({'skins': [], 'attach': [], 'fixed': 'пол.fmt', 'shape_mats': {'круг': 'иней.mat'}, 'hide': {}}, **own)
        kit = F.Kit.__new__(F.Kit)
        kit.lib, kit.files = types.SimpleNamespace(recipe=recipe), types.SimpleNamespace(get=lambda path: b'')
        kit.reader = types.SimpleNamespace(ao_info=lambda path: own if path == 'пол.ao' else {'skins': [], 'hide': {}, 'shape_mats': {}, 'attach': [('<root>', 'пол.ao')]},
                                           plain=lambda path: {'bones': [{'name': 'низ'}, {'name': 'верх'}]})
        low, high = np.eye(4), np.eye(4)
        low[3, :3], high[3, :3] = [0.0, 0.0, -5.0], [0.0, 0.0, -90.0]
        kit.thing = lambda path: types.SimpleNamespace(skeleton='взрыв.ast', bones={'низ': low, 'верх': high})
        flat = np.array([[10.0, 0, 0], [0, 10, 0], [0, 0, 0]])
        six = {'pos': np.concatenate([flat, flat * 2]), 'uv': np.arange(12.0).reshape(6, 2), 'nrm': np.tile([0.0, 0, -1], (6, 1)), 'tan': np.tile([1.0, 0, 0, 1], (6, 1)), 'tri': np.array([[0, 1, 2], [3, 4, 5]]),
               'cuts': [(np.array([0, 1, 2]), np.array([[0, 1, 2]])), (np.array([3, 4, 5]), np.array([[0, 1, 2]]))]}
        kit.mesh = lambda path: six
        return kit

    def test_thing_carried_by_a_thing(self):
        """Сетка несомого предмета стоит на кости того, кто несёт, со своими материалами; связкам, принятым раньше, он не виден, как и был."""
        with mock.patch.object(F.boss_model, 'fmt_mesh', lambda data, path: {'names': ['круг', 'кромка'], 'mats': ['а.mat', 'б.mat']}):
            (one, first), (two, second) = self.kit().dress('взрыв.ao')
            self.assertEqual((first, second, one['name'], two['name']), ('иней.mat', 'б.mat', 'круг', 'кромка'))
            np.testing.assert_allclose(one['pos'], [[10.0, 0, -5], [0, 10, -5], [0, 0, -5]])
            np.testing.assert_allclose(two['raw'], [[20.0, 0, 0], [0, 20, 0], [0, 0, 0]])
            np.testing.assert_allclose(two['uv'], [[6.0, 7], [8, 9], [10, 11]])
            self.assertEqual((one['bones'].tolist(), one['weights'].tolist()), ([[0] * 4] * 3, [[1.0, 0, 0, 0]] * 3))
            self.assertEqual(self.kit(recipe=3).dress('взрыв.ao'), [])
            for bad in ({'skins': ['тело.sm']}, {'attach': [('<root>', 'ещё.ao')]}):
                with self.assertRaises(ValueError):
                    self.kit(**bad).dress('взрыв.ao')

    def test_carried_thing_stands_as_the_file_says(self):
        """Сдвиг и поворот несомого — в осях кости и только с recipe 5; у прежних связок он стоит, как стоял."""
        own = F.boss_model.moved((0.0, 7.0, 0.0), (0.0, -math.pi / 2, 0.0))
        with mock.patch.object(F.boss_model, 'fmt_mesh', lambda data, path: {'names': ['круг', 'кромка'], 'mats': ['а.mat', 'б.mat']}):
            for recipe, want in ((4, [[10.0, 0, -5], [0, 10, -5], [0, 0, -5]]), (5, [[10.0, 7, -5], [0, 7, -15], [0, 7, -5]])):
                kit = self.kit(recipe)
                was = kit.reader.ao_info
                kit.reader.ao_info = lambda path, was=was: dict(was(path), moved=[own]) if path == 'взрыв.ao' else was(path)
                (one, _mat), _two = kit.dress('взрыв.ao')
                np.testing.assert_allclose(one['pos'], want, atol=1e-9)
                self.assertEqual('laid' in one, recipe > 4)
        kit = self.kit(5, fixed=None)
        was = kit.reader.ao_info
        kit.reader.ao_info = lambda path: dict(was(path), moved=[own]) if path == 'взрыв.ao' else was(path)
        self.assertRaises(ValueError, kit.riders, 'взрыв.ao')

    def test_carried_thing_with_its_own_life(self):
        """Несомый предмет без неподвижной сетки сеткой не становится: его играют целиком (Show.play), если он висит в начале объекта."""
        kit = self.kit(fixed=None)
        self.assertEqual((kit.dress('взрыв.ao'), kit.riders('взрыв.ao'), kit.riders('пол.ao')), ([], ['пол.ao'], []))
        self.assertEqual((self.kit().riders('взрыв.ao'), self.kit(recipe=3, fixed=None).riders('взрыв.ao')), ([], []))
        kit.reader.ao_info = lambda path: {'skins': [], 'attach': [('верх', 'пол.ao')] if path == 'взрыв.ao' else [], 'fixed': None, 'shape_mats': {}, 'hide': {}}
        self.assertRaises(ValueError, kit.riders, 'взрыв.ao')

    def test_parts_whose_material_is_in_the_object(self):
        """.sm называет материал не всякой части («"" 2»): его даёт .ao предмета. Такая часть рисуется — у смерча Яманры это весь столб, — а без материала и там её не видно."""
        text = 'version 6\nSkinnedMeshData "столб.smd"\nMaterials 3\n\t"пол.mat" 1\n\t"" 2\n\t"край.mat" 1\nBoundingBox 0 0 0 1 1 1\n'
        reader = D.boss_model.Reader(types.SimpleNamespace(text=lambda p: text))
        self.assertEqual((reader.sm_mats('столб.sm'), reader.sm_info('столб.sm')[1]), ([('пол.mat', 1), ('', 2), ('край.mat', 1)], [('пол.mat', 1), ('край.mat', 1)]))
        kit, tri = self.kit(), np.array([[0, 1, 2]])
        part = lambda name: {'name': name, 'pos': np.eye(3), 'nrm': np.eye(3), 'uv': np.eye(3)[:, :2], 'tri': tri}
        kit.skins = {'столб.sm': [(part('низ'), 'пол.mat'), (part('столб'), ''), (part('невидимка'), '')]}
        kit.reader.ao_info = lambda path: {'skins': ['столб.sm'], 'attach': [], 'fixed': None, 'hide': {}, 'shape_mats': {'столб': 'песок.mat'}}
        self.assertEqual([(m['name'], mat) for m, mat in kit.dress('смерч.ao')], [('низ', 'пол.mat'), ('столб', 'песок.mat')])

    def test_meshes_know_the_values(self):
        """Иней проступает по величине своего объекта: сетка видит её так же, как частицы."""
        row = {'name': 'проступает', 'time': 0.0, 'end_time': 1.0, 'curve': '2 0 0 Linear 1 1 Linear'}
        for recipe, want in ((3, None), (4, 0.25)):
            th = ValueTest.thing(self, {'start': [row]}, recipe=recipe)
            show = ClockTest.show(self, th)
            show.kit.lib.recipe, th.tint = recipe, lambda *a: {}
            show.play('метка.ao', lambda t: ([0.0, 0.0, 0.0], (0.0, 0.0, 0.0, 1.0)), 2.0, [('start', 0.0, 1.0)])
            (_kind, _start, (_skins, state)), = show.items
            self.assertEqual(state(2.25)['lines'].get('проступает'), want)

    def test_two_reliefs_on_the_ground(self):
        """Рельефы земли складываются уклонами: ровный с ровным — ровный, наклонный с ровным — он же, два одинаковых — вдвое круче."""
        run, one = types.SimpleNamespace(dtype=np.float64), np.array([[1.0]])
        flat, steep = np.array([[0.0, 0.0, -1.0]]), np.array([[0.6, 0.0, -0.8]])
        for a, b, want in ((flat, flat, flat), (steep, flat, steep), (steep, steep, np.array([[1.5, 0.0, -1.0]]) / math.sqrt(3.25))):
            np.testing.assert_allclose(G._ground_normals(run, None, a, b, one, one)['res_world_normal'], want, atol=1e-6)

    def on_the_ground(self, own, tilt=0.0, recipe=4, floor=(0.03, 0.04, 0.05), part=None):
        """Середина квадрата на полу, окрашенного в own земли слоем, который умеет брать её цвет."""
        put = lambda i, *v: ('ConstantFloat4', i, '', {'parameters': [{'value': list(v)}]})
        g = graph([('SampleTileGroundTexture', 0, '', {}), put(0, *[own * G.SOIL] * 3, 1.0), put(1, tilt, 0.0, 1.0, 0.0), ('AlbedoColor', 0, 'Texturing', {}), ('TbnNormal', 0, 'Texturing', {})],
                  [(('ConstantFloat4', 0, 'output'), ('AlbedoColor', 0, 'input', 'Texturing')), (('ConstantFloat4', 1, 'output'), ('TbnNormal', 0, 'input', 'Texturing'))])
        pos, side, cam = np.array([[-90.0, -90, 0], [90, -90, 0], [90, 90, 0], [-90, 90, 0]]), 64, D.Camera(LOOK, 1500.0)
        lib = shop(иней=[g])
        lib.over, lib.recipe = 1.0, recipe
        lib.hall, lib.tint, lib.shade = 1.0, dict(getattr(lib, 'tint', None) or {}), {} if part is None else {'иней': part}
        fr = D.Frame(np.tile(np.array([floor]), (side * side, 1)), np.full(side * side, 1e9), cam, side, 1.0, None)
        fr.add([D.Skin(lib, {'pos': pos, 'uv': np.zeros((4, 2)), 'nrm': np.tile([0.0, 0.0, -1.0], (4, 1)), 'tan': np.tile([1.0, 0, 0, 1], (4, 1)), 'tri': np.array([[0, 1, 2], [0, 2, 3]]), 'cuts': None},
                       'иней', mode='NoZWriteAlphaBlend')], None, {'local': pos, 'origin': [0.0, 0.0, 0.0], 't': 0.0, 'start': 0.0})
        x, y = cam.screen(np.array([[10.0, 0.0, 0.0]]), side)[0, :2]
        return fr.finish()[int(y) * side + int(x)]

    def test_frost_is_lit_like_the_floor(self):
        """Иней светлее пола во столько раз, во сколько его цвет светлее земли, — а не во столько, во сколько свет съёмки ярче света арены."""
        for own in (0.5, 1.0, 3.0):
            np.testing.assert_allclose(self.on_the_ground(own), np.array([0.03, 0.04, 0.05]) * own, rtol=1e-3)
        self.assertGreater(self.on_the_ground(3.0, recipe=3)[1], 0.3)
        np.testing.assert_allclose(self.on_the_ground(1.0, tilt=0.7), [0.03, 0.04, 0.05], rtol=1e-3)      # где он не отличается от земли, нет и его рельефа
        self.assertGreater(abs(self.on_the_ground(3.0, tilt=0.7)[1] / 0.12 - 1), 0.03)

    def test_light_of_the_frost_by_the_rule(self):
        """Правило назвало долю света (shade) — лежащий иней освещён ею; связки до recipe 5 — как пол, и запись им не указ."""
        less, more = (self.on_the_ground(3.0, recipe=5, part=p)[1] for p in (0.25, 0.5))
        self.assertGreater(more, 0.12 * 3)
        self.assertAlmostEqual(more / less, 2.0, delta=0.05)
        np.testing.assert_allclose(self.on_the_ground(3.0, recipe=5), np.array([0.03, 0.04, 0.05]) * 3, rtol=1e-3)
        np.testing.assert_allclose(self.on_the_ground(3.0, recipe=4, part=0.5), np.array([0.03, 0.04, 0.05]) * 3, rtol=1e-3)


class PlaceLightTest(unittest.TestCase):
    """Свет места: таблица цвета арены — только на том, что прибавили эффекты; источники поставленных предметов и самого босса."""

    @staticmethod
    def cube(change=lambda c: c):
        """Таблица 16 × 16 × 16, где клетка хранит change(своего цвета), линейно: [синий, зелёный, красный]."""
        at = np.clip((np.arange(16) + 0.5) / 16, 0, 1) ** 2.2
        b, g, r = np.meshgrid(at, at, at, indexing='ij')
        return change(np.stack([r, g, b], -1)).astype(np.float32)

    def test_table_like_in_the_game(self):
        """Клетка ищется по цвету, а то, что ярче белого, сохраняет яркость: таблица, которая меняет красный с синим, так и делает."""
        some = np.array([[0.2, 0.1, 0.6], [0.05, 0.05, 0.05], [0.8, 0.3, 0.9]])
        np.testing.assert_allclose(F.graded(some, self.cube()), some, rtol=0.05)
        np.testing.assert_allclose(F.graded(some, self.cube(lambda c: c[..., ::-1])), some[:, ::-1], rtol=0.05)
        bright = np.array([[0.4, 0.1, 1.0]])
        np.testing.assert_allclose(F.graded(bright * 3, self.cube()), F.graded(bright, self.cube()) * 3, rtol=1e-6)

    def test_only_what_the_effects_added(self):
        """Своё тело и пол остаются, какими сняты; прибавленный свет меняет цвет; из-под сплошного дыма тело не просвечивает."""
        red = self.cube(lambda c: c * [1.0, 0.5, 0.5])
        base = np.full((2, 2, 3), 0.4)
        light = base.copy()
        light[0, 0] = [0.4, 0.4, 0.9]
        light[1, 1] = 0.0
        out = F.tinted(light, base, red)
        np.testing.assert_array_equal(out[0, 1], base[0, 1])
        np.testing.assert_array_equal(out[1, 0], base[1, 0])
        self.assertGreater(out[0, 0, 2], 0.4)
        self.assertLess(out[0, 0, 2], 0.7)                     # прибавка 0,5 синего прошла через таблицу вполовину
        np.testing.assert_allclose(out[1, 1], F.graded(np.zeros((1, 3)), red)[0], atol=1e-6)

    def test_saved_frame(self):
        """Точки, которых эффекты не коснулись, в готовом кадре — ровно прежние, с таблицей и без неё."""
        from PIL import Image
        side, k = 4, F.SCALE
        img = np.arange(side * side * 3).reshape(side, side, 3) * 5.0
        plain = D.to_linear(np.repeat(np.repeat(img, k, 0), k, 1).reshape(-1, 3) / 255.0)
        scene = object.__new__(F.Scene)
        scene.side, scene.dist, scene.recipe = side, 1000.0, 4
        with tempfile.TemporaryDirectory() as tmp:
            for cube in (None, self.cube(lambda c: c * 0.5)):
                scene.cube, colour = cube, plain.copy()
                colour[:k] += [0.0, 0.0, 0.2]                  # первые точки верхнего ряда — свет эффекта
                frame = types.SimpleNamespace(colour=colour, extra=np.zeros_like(colour), move=lambda: None, fine=1, calm=None)
                scene.save(frame, img, Path(tmp) / 'к.png')
                got = np.asarray(Image.open(Path(tmp) / 'к.png').convert('RGB'))
                np.testing.assert_array_equal(got.reshape(-1, 3)[1:], img.reshape(-1, 3)[1:].astype(np.uint8))
                self.assertGreater(got[0, 0, 2], img[0, 0, 2] + 20)

    def test_table_is_named_by_the_zone(self):
        """Файл таблицы называют настройки места; без записи — None."""
        files = types.SimpleNamespace(text=lambda p: {'есть.env': 'version 4\n{"post_transform": {"texture": "а.dds"}}', 'нет.env': '{"area": {}}'}[p])
        self.assertEqual((F.table_of(files, 'есть.env'), F.table_of(files, 'нет.env')), ('а.dds', None))

    LAMP = ('Lights\n{\n light = "point_light"\n bone_name = "грудь"\n state = "горит"\n colour = "4 2 1"\n position = "0 0 -10"\n radius = 300\n state = "погас"\n default_state = true\n position = "0 0 -10"\n radius = 300\n'
            " animations = '[{\"name\": \"рывок\", \"events\": [{\"type\": \"LightStateEventType\", \"time\": 0.5, \"end_time\": 1.0, \"state_name\": \"горит\"}, {\"type\": \"LightStateEventType\", \"time\": 1.0, \"state_name\": \"погас\"}]}]'\n}\n")

    def test_lamp_of_the_body(self):
        """Источник босса, записанный вместе со своими анимациями, загорается по ним; связки, принятые раньше, его не видят."""
        import boss_clips as bc
        W = np.eye(4)
        W[3, :3] = [1.0, 2.0, -100.0]
        spans = [(0.0, 2.0, 'рывок', lambda t: [W], 0.0)]
        for recipe, want in ((3, 0), (4, 1)):
            kit = types.SimpleNamespace(files=None, lib=types.SimpleNamespace(recipe=recipe))
            with mock.patch.object(bc, 'ao_chain', lambda files, ao: [self.LAMP]):
                lamps = F.lamps_on(kit, 'босс.ao', spans, ['грудь'], lambda t: np.array([10.0, 0.0, 0.0]), 2.0)
            self.assertEqual(len(lamps), want)
        self.assertIsNone(lamps[0].at(0.2))
        at, rgb, radius = lamps[0].at(0.75)
        np.testing.assert_allclose((*at, *rgb, radius), (11.0, 2.0, -110.0, 2.0, 1.0, 0.5, 300.0))
        self.assertIsNone(lamps[0].at(1.5))

    def test_lamp_of_a_placed_thing(self):
        """Источник предмета, который анимация просто поставила на пол, горит там, где тот стоит, и гаснет с ним."""
        light = {'kind': 'point_light', 'bone': 'root', 'usual': 'горит', 'states': {'горит': {'colour': (1.0, 2.0, 3.0), 'position': (0.0, 0.0, -50.0), 'radius': 200.0}}}
        thing = types.SimpleNamespace(lamps=[light], lift=0.0, size=2.0, spans=lambda clips, until: [('раз', 0.0, 3.0 if until is None else until)], shows=lambda spans, kinds: [])
        for recipe, end, seen in ((3, None, []), (4, None, [False, True, True, False]), (4, 2.0, [False, True, False, False])):
            show = object.__new__(F.Show)
            show.kit, show.lamps = types.SimpleNamespace(lib=types.SimpleNamespace(recipe=recipe)), []
            show._own_lamps(thing, None, lambda t: np.array([7.0, 8.0, 0.0]), 1.0, end)
            self.assertEqual([x is not None for l in show.lamps for x in map(l.at, (0.5, 1.5, 3.5, 4.5))], seen)
        np.testing.assert_allclose(show.lamps[0].at(1.5)[0], [7.0, 8.0, -100.0])


class ShellTableTest(unittest.TestCase):
    """Номер SkillID в каждой таблице свой: строку снаряда называет вид умения."""

    def test_table_of_every_kind(self):
        kinds = ['monster_projectile_weapon', 'monster_projectile_spell', 'monster_mortar', 'monster_mortar_attack', 'geometry_projectiles_spell', 'geometry_projectiles_attack', 'geometry_projectiles_attack_channelled']
        names = ['MonsterProjectileAttack', 'MonsterProjectileSpell', 'MonsterMortar', 'MonsterMortar'] + ['GeometryProjectiles'] * 3
        tables = {n: [{'Id': 7, 'Projectile': n}] for n in names}
        tables['ActiveSkills'] = [{'Id': k} for k in kinds]
        game = types.SimpleNamespace(table=tables.__getitem__, ge={str(i): {'ActiveSkill': i, 'SkillID': 7} for i in range(len(kinds))})
        self.assertEqual(names, [F.shell_of(game, str(i))['Projectile'] for i in range(len(kinds))])


class LateRecordTest(unittest.TestCase):
    """Запись с местом или путём срабатывает и после своей анимации — до конца петли."""

    def test_until_the_loop_ends(self):
        way, hit = {'at': 6.8, 'ways': [1]}, {'at': 6.8, 'skill': 'удар'}
        self.assertEqual([7.8, 3.9, 3.9], [F.lasts_of(way, 5, 0.0, 3.9, 7.8), F.lasts_of(way, 4, 0.0, 3.9, 7.8), F.lasts_of(hit, 5, 0.0, 3.9, 7.8)])
        self.assertAlmostEqual(2.0, F.lasts_of({'at': 1.0, 'places': [1]}, 5, 5.8, 6.0, 7.8))
        between, held = {'at': 5.0, 'rays': [[['путь', [1]], ['место', 1]]]}, {'at': 5.0, 'rays': [[['путь', [1]], ['кость', 'рука']]]}      # разряд между шарами и разряд от руки к шару
        self.assertEqual([7.8, 3.9, 3.9], [F.lasts_of(between, 5, 0.0, 3.9, 7.8), F.lasts_of(between, 4, 0.0, 3.9, 7.8), F.lasts_of(held, 5, 0.0, 3.9, 7.8)])
        self.assertEqual([{'time': 6.8}], F.moments_of(way, [], 'бросок', 7.8))
        with self.assertRaises(KeyError):
            F.moments_of(way, [], 'бросок', 3.9)


class NightTest(unittest.TestCase):
    """effects.night: приём гасит свет арены — темнеют пол, тело и освещённые слои."""

    def test_rule(self):
        rule = {'at': {'night_01': [[0.5, 1], [1.0, 0.1]], 'rest': [[1.5, 0.1], [2.0, 1]]}, 'why': 'с записи'}
        self.assertEqual({}, F.night_of({}))
        self.assertEqual({'night_01': [[0.5, 1.0], [1.0, 0.1]], 'rest': [[1.5, 0.1], [2.0, 1.0]]}, F.night_of({'night': rule}))
        for bad in (dict(rule, why=''), dict(rule, at={}), dict(rule, at={'a': []}), dict(rule, at={'a': [[0.5, 0]]}), dict(rule, at={'a': [[0.5, 1.2]]}),
                    dict(rule, at={'a': [[1.0, 1], [0.5, 0.1]]}), dict(rule, part=1)):
            with self.assertRaises(KeyError):
                F.night_of({'night': bad})

    def test_by_frames(self):
        at = {'night_01': [[0.5, 1.0], [1.0, 0.1]], 'rest': [[0.5, 0.1], [1.0, 1.0]]}
        got = F.night_in(at, [(0.0, 'night_01'), (2.0, 'rest')], 90, 30)
        self.assertEqual(90, len(got))
        for frame, want in ((0, 1.0), (15, 1.0), (22, 1 - 0.9 * 7 / 15), (30, 0.1), (60, 0.1), (75, 0.1), (89, 0.1 + 0.9 * 14 / 15)):
            self.assertAlmostEqual(want, got[frame], 6)
        self.assertIsNone(F.night_in(at, [(0.0, 'attack_01')], 30, 30))

    def test_dust_of_the_night(self):
        """Приём включает арене свой файл настроек: пыль и оттенок света места переходят к ночным вместе со светом."""
        files = types.SimpleNamespace(text=lambda path: {'ночь.env': '{"area": {"dust_color": [0.5, 0.5, 0.5]}}', 'пусто.env': '{"area": {}}'}[path])
        own = lambda **more: {'recipe': 5, 'night': dict({'at': {'night_01': [[0.0, 1], [1.0, 0.2]]}, 'why': 'с записи'}, **more)}
        self.assertIsNone(F.dusk_of(files, {}))
        self.assertIsNone(F.dusk_of(files, own()))
        self.assertEqual(((0.5, 0.5, 0.5), None, 1.0), F.dusk_of(files, own(zone='ночь.env')))
        self.assertEqual(((0.5, 0.5, 0.5), (0.9, 1.0, 1.1), 1.5), F.dusk_of(files, own(zone='ночь.env', hue=[0.9, 1.0, 1.1], times=1.5)))
        self.assertTrue(F.night_of(own(zone='ночь.env', hue=[0.9, 1.0, 1.1], times=1.5)))
        for bad in (own(hue=[0.9, 1.0, 1.1]), own(times=2), own(zone='ночь.env', times=0), own(zone='пусто.env'), own(zone='нет.env')):
            with self.assertRaises(KeyError):
                F.dusk_of(files, bad)
        lib = G.Library(None)
        show = types.SimpleNamespace(kit=types.SimpleNamespace(lib=lib), dusk=(((0.3, 0.2, 0.1), 3.0, (1.0, 1.0, 0.8)), ((0.5, 0.5, 0.5), None, 1.0)))
        scene = types.SimpleNamespace(night=np.array([1.0, 0.6, 0.2]))
        for frame, times, fair, hue in ((0, 3.0, (0.3, 0.2, 0.1), (1.0, 1.0, 0.8)), (1, 2.0, (0.4, 0.35, 0.3), (1.0, 1.0, 0.9)), (2, 1.0, (0.5, 0.5, 0.5), (1.0, 1.0, 1.0))):
            F.nightfall(show, scene, frame)
            np.testing.assert_allclose(lib.fair, fair, atol=1e-9)
            np.testing.assert_allclose(lib.hue, hue, atol=1e-9)
            self.assertAlmostEqual(times * G.DUST, sum(lib.dust) / 3, 9)

    def test_scene(self):
        import tempfile
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'frames').mkdir()
            Image.new('RGBA', (48, 48), (120, 110, 100, 255)).save(d / 'frames' / 'f0000.png')
            np.savez(d / 'anim.npz', frames=np.zeros((1, 3, 3), np.float32), faces=np.zeros((0, 3), np.int64), root=np.zeros((1, 3)), fps=30.0)
            scene = F.Scene(d, {'look': [0, 0, 100], 'dist': 1500}, np.zeros((48, 48, 3)), 2.0, 48)
            day, plain = scene.frame(0, None)
            scene.night = np.array([0.25])
            dusk, dim = scene.frame(0, None)
        self.assertAlmostEqual(0.5, dusk.light)
        self.assertAlmostEqual(2.0, day.light)
        np.testing.assert_allclose(dusk.colour, day.colour * 0.25, atol=1e-6)
        np.testing.assert_allclose(F.D.to_linear(dim / 255.0), F.D.to_linear(plain / 255.0) * 0.25, atol=1e-6)


class LeftGroundTest(unittest.TestCase):
    """Какую землю оставляет удар: угол, рост, вид и срок — из таблиц игры (area_of, ground_of), место — от события или из правила."""

    def game(self, rows, grounds, stats, flags=()):
        def raw(lines, wide):
            out = []
            for line in lines:
                r = bytearray(wide)
                for at, kind, v in line:
                    struct.pack_into('<' + kind, r, at, v)
                out.append(bytes(r))
            return struct.pack('<I', len(out)) + b''.join(out) + bytes([0xbb]) * 8
        files = {'data/balance/geometryattack.datc64': raw([[(0, 'i', i), (36, 'i', full), (40, 'i', form), (48, 'i', 40), (113, 'i', angle), (122, 'i', first), (290, 'Q', kind)] for i, form, angle, first, full, kind in rows], 342),
                 'data/balance/miscanimated.datc64': raw([[]], 44),
                 'data/balance/groundeffects.datc64': raw([[(0, 'i', kind), (16, 'i', look), (20, 'i', whole), (40, 'f', drawn)] for kind, look, whole, drawn in grounds], 237)}
        tables = {'GroundEffects': [{'AOFile': ['земля %d.ao' % i], 'EndEffect': 'fadeout'} for i in range(len(grounds))],
                  'Stats': [{'Id': 'ground_fire_art_variation'}, {'Id': 'ground_ice_art_variation'}, {'Id': 'ground_caustic_art_variation'}],
                  'GroundEffectTypes': [{'_index': i, 'Stat': s} for i, s in enumerate((0, 1, 2, 2, None))]}
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(F, 'stats_of', lambda game, skill: stats).start()
        mock.patch.object(F, 'flags_of', lambda game, skill: set(flags)).start()
        mock.patch.object(F, 'aim_of', lambda game, skill: (3, 10)).start()
        return types.SimpleNamespace(files=types.SimpleNamespace(get=files.__getitem__), table=tables.__getitem__, ge={'Мороз': {'SkillID': 7}, 'Взрыв': {'SkillID': 8}, 'Полоса': {'SkillID': 9}, 'CGEЛужа': {'SkillID': 0}})

    ROWS = [(7, 2, 300, 35, 2600, 1), (8, 1, 0, 950, 950, F.NO_ROW), (9, 3, 0, 0, 0, 1)]
    GROUNDS = [(1, 0, 2, 185.0), (1, 1006, 1, 185.0), (1, 1006, 2, 185.0), (3, 1015, 2, 220.0), (2, 1015, 1, 90.0)]

    def test_numbers_of_the_tables(self):
        stats = {'ground_ice_art_variation': 1006, 'base_skill_effect_duration': 10000}
        game = self.game(self.ROWS, self.GROUNDS, stats)
        self.assertEqual({k: v for k, v in F.area_of(game, 'Мороз').items() if k != 'radius'}, {'form': 2, 'angle': 300, 'wave': (0.035, 2.6), 'ground': [1]})
        got = F.ground_of(game, 'Мороз')
        self.assertAlmostEqual(got.pop('size'), 40 * F.STEP / 185.0)
        self.assertEqual(got, {'path': 'земля 2.ao', 'end': 'fadeout', 'grow': (0.035, 2.6), 'shape': (300 / 360.0, 1.0, 0.0), 'wait': 0.0, 'long': 10.0})
        self.assertIsNone(F.ground_of(self.game(self.ROWS, self.GROUNDS, stats, ['infinite_skill_effect_duration']), 'Мороз')['long'])
        for skill, own in (('Взрыв', stats), ('Полоса', stats), ('Мороз', {'ground_ice_art_variation': 5}), ('CGEЛужа', {}), ('CGEЛужа', {'ground_fire_art_variation': 3})):
            with self.assertRaises(KeyError):                  # земли не оставляет; кладёт полосой; рисунка такого нет; вид не назван; у вида нет пятен
                F.ground_of(self.game(self.ROWS, self.GROUNDS, own), skill)

    def test_skill_that_only_lays_ground(self):
        """Умение CGE кладёт одну землю: вид — по имени рисунка (одно имя бывает у нескольких видов, пятно есть у одного), радиус — 30 шагов и прибавка."""
        got = F.ground_of(self.game(self.ROWS, self.GROUNDS, {'ground_caustic_art_variation': 1015, 'active_skill_area_of_effect_radius_+%_final': -70}), 'CGEЛужа')
        self.assertAlmostEqual(got['size'], 9 * F.STEP / 220.0)
        self.assertEqual((got['path'], got['grow'], got['shape'], got['long']), ('земля 3.ao', None, None, None))

    def test_record_of_the_rule(self):
        game = self.game(self.ROWS, self.GROUNDS, {'ground_ice_art_variation': 1006})
        what = {'event': 'contact', 'ground': 'Мороз', 'why': '-'}
        got = F.shot_of(game, what, {}, {}, {}, 5)
        self.assertEqual((got['skill'], got['aimed'], got['turns'], got['land'], got['lies']['path']), ('Мороз', 1.0, False, [], 'земля 2.ao'))
        self.assertEqual(F.shot_of(game, {'at': 1.0, 'ground': 'Мороз', 'places': 'след', 'why': '-'}, {'след': {'at': [[1, 2], [3, 4, 0.5]]}}, {}, {}, 5)['spots'], [[1.0, 2.0, 0.0], [3.0, 4.0, 0.5]])
        for bad, recipe in ((what, 4), (dict(what, size=2), 5), (dict(what, take='turn'), 5), ({'at': 1.0, 'ground': 'Мороз', 'why': '-'}, 5)):
            with self.assertRaises(KeyError):
                F.shot_of(game, bad, {}, {}, {}, recipe)

    def test_where_it_lies(self):
        """Под ударом — лицом от второй точки события через первую; с местами — на каждом, со своим опозданием."""
        put, left = [], {'wait': 0.25}
        show = types.SimpleNamespace(lie=lambda left, at, t, turn, until: put.append((np.round(at, 1).tolist(), round(t, 2), np.round(G.quat_rotate(np.array([[0.0, -1.0, 0.0]]), np.asarray(turn, float)[None])[0], 3).tolist(), until)))
        root = lambda t: np.array([100.0 * t, 0.0, 0.0])
        hits = [{'time': 1.0, 'position': [10.0, 0.0, -50.0], 'contact_ref': [0.0, 0.0, 0.0]}]
        F.sow(show, {'lies': left, 'turns': False, 'aimed': 1.0}, hits, root, 2.0, 9.0, 1.2)
        self.assertEqual(put, [([312.0, 0.0, 0.0], 3.25, [1.0, 0.0, 0.0], 9.0)])
        put.clear()
        F.sow(show, {'lies': left, 'turns': False, 'spots': [[5.0, 6.0, 0.0], [7.0, 8.0, 0.5]]}, hits, root, 2.0, 9.0, 1.2)
        self.assertEqual([p[:2] for p in put], [([205.0, 6.0, 0.0], 3.25), ([207.0, 8.0, 0.0], 3.75)])
        with self.assertRaises(KeyError):
            F.sow(show, {'lies': left, 'turns': True, 'event': 'удар', 'spots': [[5.0, 6.0, 0.0]]}, hits * 2, root, 2.0, 9.0, 1.2)


class PulledHitTest(unittest.TestCase):
    """Объект удара по земле растянут до радиуса своего удара (recipe 5): pulled_of, pull_of."""

    @staticmethod
    def sized(hits, drawn, more=None):
        """Игра из одних размеров: hits — {умение: (номер, шагов, тянет ли, [объекты])}, drawn — размеры рисунка."""
        def raw(rows, wide):
            return struct.pack('<I', len(rows)) + b''.join(bytes(r) for r in rows) + bytes([0xbb]) * 8 if all(len(r) == wide for r in rows) else None
        geo, misc = [], []
        for number, steps, pull, _own in hits.values():
            line = bytearray(342); struct.pack_into('<i', line, 0, number); struct.pack_into('<i', line, 48, steps); line[57] = line[61] = 13; line[111] = pull
            geo.append(line)
        for size in drawn:
            line = bytearray(44); struct.pack_into('<i', line, 36, size); misc.append(line)
        files = {'data/balance/geometryattack.datc64': raw(geo, 342), 'data/balance/miscanimated.datc64': raw(misc, 44)}
        tables = {'GeometryAttack': [{'Id': n, 'Animation': own} for n, _s, _p, own in hits.values()], 'MiscAnimated': [{'Id': 'вещь %d' % i, 'AOFile': 'вещь %d.ao' % i} for i in range(len(drawn))],
                  'Stats': [{'Id': 'active_skill_area_of_effect_radius_+%_final'}],
                  'GrantedEffectStatSets': [{'ConstantStats': [0], 'ConstantStatsValues': [(more or {}).get(k, 0)]} for k in hits]}
        return types.SimpleNamespace(files=types.SimpleNamespace(get=files.__getitem__), table=tables.__getitem__, ge={k: {'SkillID': v[0], 'StatSet': i} for i, (k, v) in enumerate(hits.items())})

    def test_thing_is_pulled_to_the_size_of_its_hit(self):
        """Игра тянет объект удара по земле до радиуса удара: волна, нарисованная на 1000, у удара в 435 — в 0,435 раза меньше; прибавка умения
        к радиусу тянет и её. Не тянет, где в таблице нет признака или у рисунка не записан размер."""
        g = self.sized({'Волна': (7, 40, 1, [0]), 'Конус': (8, 55, 1, [1, 2]), 'Копьё': (9, 9, 0, [1])}, [1000, 625, 0], {'Конус': 50})
        self.assertEqual([[round(x, 3) for x in F.pulled_of(g, k)] for k in ('Волна', 'Конус', 'Копьё')], [[0.435], [1.435, 1.0], [1.0]])
        own = lambda recipe: {'recipe': recipe, 'hits': {'удар': [{'event': 'e', 'skill': 'Конус', 'mark': True, 'why': '-'}, {'event': 'e', 'misc': 'вещь 0', 'why': '-'}]}}
        self.assertEqual([[round(x, 3) for x in w['pull']] for w in F.shots_of(g, own(5), {}, 'удар')], [[1.435, 1.0], [0.435]])
        self.assertEqual([w.get('pull') for w in F.shots_of(g, own(4), {}, 'удар')], [None, None])
        g.files.get = lambda path: b'\x01\0\0\0' + bytes(340) + bytes([0xbb]) * 8          # патч сдвинул столбцы
        del g._sizes
        self.assertRaises(KeyError, F.pulled_of, g, 'Волна')

    def test_whose_thing_it_is(self):
        """Объект назван своим именем, а ставят его два умения разного размера — правило говорит, чей он (by); ничей — как нарисован."""
        g = self.sized({'Малый': (7, 24, 1, [0]), 'Большой': (8, 35, 1, [0, 1])}, [280, 280, 100])
        put = lambda **more: round(F.spot_of(g, dict({'event': 'e', 'misc': 'вещь 0', 'places': 'тут', 'why': '-'}, **more), {'тут': {'at': [[0, 0]]}}, 5)['size'], 3)
        self.assertEqual([put(by='Малый'), put(by='Большой'), put(misc='вещь 1'), put(misc='вещь 2'), put(size=2.0)], [0.932, 1.359, 1.359, 1.0, 2.0])
        for bad in ({}, {'by': 'Малый', 'misc': 'вещь 1'}):
            self.assertRaises(KeyError, put, **bad)
        self.assertRaises(KeyError, F.spot_of, g, {'event': 'e', 'misc': 'вещь 0', 'by': 'Малый', 'places': 'тут', 'why': '-'}, {'тут': {'at': [[0, 0]]}}, 4)

    def test_one_value_led_twice(self):
        """Исчезла и появилась в одной анимации: величину ведут два события — каждое со своего начала, до первого — с чего начнёт оно."""
        marks = [{'name': 'вид', 'time': 1.0, 'curve': '2 1.0 1 Linear 1.5 0 Linear'}, {'name': 'вид', 'time': 0.25, 'curve': '2 0.25 0 Linear 0.75 1 Linear'}, {'name': 'свет', 'time': 0.0, 'curve': '2 0 0 Linear 1 1 Linear'}]
        got = F.turns_of(marks, 10.0)
        self.assertEqual(list(got), ['вид'])                    # одно событие ведёт свою величину как прежде
        self.assertEqual([round(got['вид'](10.0 + t), 6) for t in (0.0, 0.25, 0.5, 0.75, 0.99, 1.0, 1.25, 1.5, 3.0)], [0.0, 0.0, 0.5, 1.0, 1.0, 1.0, 0.5, 0.0, 0.0])


class ApartTest(unittest.TestCase):
    """Частицы, которые выходят по одной через равные промежутки (particles_distribution): вспышки у подножия луча."""

    EM = {'particle_duration_min': 0.1, 'particle_duration_max': 0.3, 'emitter_duration_min': 1.0, 'emitter_duration_max': 1.0}

    def test_words_of_the_file(self):
        """Время раздачи: число, длительность испускателя или выбор «без конца ли он»."""
        apart = lambda text, **more: X.apart_of(dict(self.EM, particles_distribution=text, **more), 2.0)
        self.assertIsNone(X.apart_of(self.EM, 2.0))
        self.assertEqual([apart('3.5'), apart('.5'), apart('EmitterDuration')], [3.5, 0.5, 2.0])
        both = 'IsInfinite ? MaxParticleDuration : min(MaxParticleDuration, EmitterDuration)'
        self.assertEqual([apart(both), apart(both, is_continuous=True), apart('EmitterDuration * 0.5 + MinParticleDuration')], [0.3, 0.3, 1.1])
        for bad in ('ScaleY', '__import__("os")', 'EmitterDuration.real'):
            with self.assertRaisesRegex(ValueError, 'такого ещё не было'):
                apart(bad)

    def births(self, group=1, endless=False, until=1.2, step=0.05):
        """Когда родилось каждое место: [(начало шага, номера мест)]."""
        n = 4 * group
        e = types.SimpleNamespace(count=n, group=group, apart=1.0, duration=1.0, endless=endless, emitting=True, new=False, life=(0.1, 0.1))
        ratio, alive, out = np.full((n, 1), -1.0), np.zeros((n, 1), bool), []
        for k in range(round(until / step)):
            e.t0, e.t1, e.dt = k * step, (k + 1) * step, step
            args = {'lifetime_ratio': ratio, 'particle_seed': np.zeros((n, 1)), 'particle_duration': np.full((n, 1), 0.1), 'is_alive': alive}
            with mock.patch.object(X, '_args', lambda run, inst, key, names: [args[x] for x in names.split()]):
                got = X._apart_begin(types.SimpleNamespace(env=e), None, None)
            born = np.flatnonzero(got['out_respawned'].a)
            out += [(round(k * step, 3), born.tolist())] if len(born) else []
            ratio, alive = np.full((n, 1), -1.0), np.zeros((n, 1), bool)              # каждая успевает отжить до следующей
        return out

    def test_one_after_another(self):
        """Четыре частицы на секунду — по одной каждые четверть секунды, по порядку мест; у групп рождается первая из группы."""
        self.assertEqual(self.births(), [(0.0, [0]), (0.25, [1]), (0.5, [2]), (0.75, [3])])
        self.assertEqual(self.births(group=3), [(0.0, [0]), (0.25, [3]), (0.5, [6]), (0.75, [9])])

    def test_endless_goes_round(self):
        """Испускатель без конца после последней частицы начинает снова с первой."""
        self.assertEqual([x for _t, x in self.births(endless=True, until=1.8)], [[0], [1], [2], [3], [0], [1], [2], [3]])

    def test_only_the_new_painting(self):
        """Правило раздачи берут только связки нового рисования: принятые раньше сняты без него."""
        for recipe, name in ((3, 'lifetime_default'), (4, 'lifetime_distributed')):
            asked = []
            lib = types.SimpleNamespace(recipe=recipe, engine=lambda *names: asked.extend(names) or [], material=lambda path: [])
            em = dict(self.EM, count_type='Fixed', particles_count=4, particles_distribution='1', update_material='у.mat')
            with mock.patch.object(G, 'Run', lambda *a: None):
                X.Emitter(lib, em, lambda t: X.Place([0.0, 0.0, 0.0]), 0.0, 1)
            self.assertIn(name, asked)


class HallTest(unittest.TestCase):
    """Свет места: у новых боссов (recipe 4) он один на пыль и на всё, что своего цвета, а лампа светит на настоящий цвет."""

    def test_light_of_the_place(self):
        """Пыль берёт цвет из файла, а темнее её делает свет места: вместе выходит та же пыль, что и раньше."""
        lib = G.Library(None)
        self.assertAlmostEqual(lib.hall, G.DUST / 0.5, 6)
        lib.zone((0.4995, 0.482, 0.424), 2.0)
        self.assertEqual(lib.fair, (0.4995, 0.482, 0.424))
        np.testing.assert_allclose(np.asarray(lib.fair) * lib.hall, lib.dust, rtol=1e-9)

    def test_dust_of_the_file(self):
        """Настоящий цвет пыли графы видят только у новых боссов."""
        for recipe, colour in ((3, (0.078, 0.078, 0.078)), (4, (0.5, 0.5, 0.5))):
            lib = G.Library(None)
            lib.recipe = recipe
            got = G.SOURCES['DustColor'](types.SimpleNamespace(lib=lib, uniform=lambda v: v), None)['color']
            np.testing.assert_allclose(got, colour + (1.0,), rtol=1e-9)

    def layer(self, recipe=4, mode='AlphaBlend', earth=False, body=False, mesh=None, shade={}, matt={}, hue=None, tint={}):
        p = D.Pass.__new__(D.Pass)
        p.path, p.mode, p.earth, p.body, p.mesh = 'слой.mat', mode, earth, body, mesh
        p.lib = types.SimpleNamespace(recipe=recipe, hall=0.2, shade=shade, matt=matt, hue=hue, tint=tint)
        return (p.air(), p.wet()) if hue is None else (p.air(), p.wet(), p.tone())

    def test_who_stands_in_it(self):
        """Дым, хвост снаряда и камень со своей картинкой — в свете места; земля, тело босса и названное правилом — по-своему."""
        self.assertEqual(self.layer(recipe=3), (D.HAZE, 0.5))
        self.assertEqual(self.layer(recipe=3, mode='Opaque'), (1.0, 1.0))
        np.testing.assert_allclose(self.layer(), (D.HAZE * 0.2, 0.1))
        np.testing.assert_allclose(self.layer(mode='Opaque'), (D.HAZE * 0.2, 0.1))
        np.testing.assert_allclose(self.layer(mode='Additive'), (D.HAZE * 0.2 * D.ADDED, 0.1))
        self.assertEqual(self.layer(mode='Opaque', earth=True), (1.0, 1.0))
        self.assertEqual(self.layer(body=True), (D.HAZE, 0.5))
        self.assertEqual(self.layer(mode='Opaque', shade={'слой.mat': 0.12}, matt={'слой.mat': 0.3}), (0.12, 0.3))

    def test_six_sides_add_up(self):
        """Доли шести сторон в сумме дают единицу, а свет сверху достаётся верхней картинке."""
        way = np.float32([[0.0, -1.0, 0.0], [0.0, 1.0, 0.0], [0.6, 0.0, 0.8], [0.3, -0.5, -0.81]])
        part = D._six_sides(way)
        np.testing.assert_allclose(part.sum(1), 1.0, atol=1e-3)
        self.assertEqual(part[:2].argmax(1).tolist(), [4, 5])

    def smoke(self, recipe, lamps):
        """Клуб, у которого светится только картинка верхней стороны (y вверх в осях спрайта — минус)."""
        cam = types.SimpleNamespace(sun=np.float32([0.0, 1.0, 0.0]), lamps=lamps)
        run = types.SimpleNamespace(env=types.SimpleNamespace(camera=cam, lit=1.0, light=1.0), lib=types.SimpleNamespace(recipe=recipe), dtype=np.float32)
        args = {'fixed_tbn_basis': np.eye(3, dtype=np.float32).reshape(1, 9), 'weights_row0': np.zeros((1, 3), np.float32), 'weights_row1': np.float32([[0.0, 1.0, 0.0]]),
                'world_pos': np.zeros((1, 3), np.float32)}
        run.arg = lambda inst, key, name, k: args[name]
        run.same = lambda *a: (D.PIX, a)
        return D._six_light(run, None, None)['irradiance'].a[0]

    def test_lamp_in_the_smoke(self):
        """Лампа со стороны картинки светит, с обратной — нет; связки прежнего рисования ламп в таком дыме не видят."""
        hue = (1.0, 0.5, 0.25)
        above, below = [((0.0, -60.0, 0.0), hue, 200.0)], [((0.0, 60.0, 0.0), hue, 200.0)]
        dark = self.smoke(4, [])
        np.testing.assert_allclose(self.smoke(4, below), dark, atol=1e-6)
        np.testing.assert_allclose(self.smoke(4, above) - dark, D.L.reach(np.float32([60.0]), hue, 200.0)[0] * np.float32(hue), rtol=1e-3)
        np.testing.assert_array_equal(self.smoke(3, above), self.smoke(3, []))


class HueTest(HallTest):
    """Оттенок света места (hue записи effects.dust): дым и ледяная пыль под голубой картой света арены бирюзовые."""

    test_light_of_the_place = test_dust_of_the_file = test_who_stands_in_it = test_six_sides_add_up = test_lamp_in_the_smoke = None
    HUE = 0.7, 1.0, 1.2

    def test_what_it_paints(self):
        """Красит всё, что своего цвета, — и рассеянный свет, и блик; землю, тело босса и прежних боссов не трогает. Доля правила остаётся."""
        air, wet, tone = self.layer(hue=self.HUE)
        np.testing.assert_allclose([air, *tone], [D.HAZE * 0.2, *self.HUE], rtol=1e-6)
        np.testing.assert_allclose(wet, np.multiply(self.HUE, 0.1), rtol=1e-6)
        air, wet, tone = self.layer(mode='Opaque', shade={'слой.mat': 0.12}, matt={'слой.mat': 0.3}, hue=self.HUE)
        np.testing.assert_allclose([air, *wet, *tone], [0.12, *np.multiply(self.HUE, 0.3), *self.HUE], rtol=1e-6)
        for same in (dict(recipe=3), dict(mode='Opaque', earth=True), dict(body=True)):
            self.assertEqual(self.layer(hue=self.HUE, **same)[2], 1.0)
        own = {'слой.mat': (0.9, 1.0, 0.8)}                                       # свой оттенок слоя — вместо оттенка места
        np.testing.assert_allclose(self.layer(shade={'слой.mat': 0.12}, hue=self.HUE, tint=own)[2], own['слой.mat'], rtol=1e-6)

    def test_record(self):
        """Три числа, зелёный — единица; без hue и отпечаток петли прежний, а прежним боссам оттенок не задать."""
        one = {'times': 1, 'hue': list(self.HUE), 'why': 'запись боя'}
        self.assertEqual([F.hue_of({}), F.hue_of({'dust': {'times': 1, 'why': '…'}}), F.hue_of({'recipe': 4, 'dust': one})], [None, None, self.HUE])
        self.assertEqual(F.dust_times({'dust': one}), 1.0)
        for bad in ([0.7, 1.0], [0.7, 1.1, 1.2], [0.1, 1.0, 1.2], [0.7, 1.0, 6.0]):
            self.assertRaises(KeyError, F.hue_of, {'recipe': 4, 'dust': dict(one, hue=bad)})
        self.assertRaises(KeyError, F.hue_of, {'recipe': 3, 'dust': one})
        dust = {'material': 'a.mat', 'part': 0.2, 'hue': [0.9, 1.0, 0.8], 'why': 'запись боя'}
        self.assertEqual([F.tint_of({}), F.tint_of({'recipe': 5, 'shade': [dust, dict(one, material='b.mat', part=0.1, hue=[1, 1, 1])]}), F.tint_of({'shade': [{'material': 'a.mat', 'part': 0.2, 'why': '…'}]})],
                         [{}, {'a.mat': (0.9, 1.0, 0.8), 'b.mat': (1.0, 1.0, 1.0)}, {}])
        self.assertRaises(KeyError, F.tint_of, {'recipe': 4, 'shade': [dust]})


class FacingTrailTest(unittest.TestCase):
    """Лента с camera_facing 1 — полоса к камере своего размера, сколько бы костей ни было в её группе."""

    def items(self, recipe, count=2):
        from test_boss_fx import shop, paint_of, SHINE
        lib = shop(м=[paint_of(SHINE)])
        lib.recipe = recipe
        kit = types.SimpleNamespace(lib=lib, trail=lambda path: [{'material': 'м', 'camera_facing': k} for k in '01'])
        show = F.Show.__new__(F.Show)
        show.kit, show.items, show._seed = kit, [], lambda: 1
        show.ribbon('a/след.trl', lambda t: np.array([[0.0, 0.0, -100.0], [0.0, 0.0, -20.0]][:count]) + [t, 0.0, 0.0], 0.0, 1.0, lambda t: np.zeros(3))
        return [it[2] for it in show.items]

    def test_middle_of_its_bones(self):
        """Широкая размытая полоса кружащего шара стояла между костями в 105 друг от друга и стирала половину многогранника."""
        (_side, between), (facing, point) = self.items(4)
        self.assertEqual([len(between.at(0.5)), isinstance(facing, D.Ribbon), isinstance(facing, D.Trail)], [2, False, True])
        np.testing.assert_allclose(point.at(0.5), [0.5, 0.0, -60.0], atol=1e-9)

    def test_old_painting(self):
        self.assertEqual([isinstance(t, D.Ribbon) for t, _way in self.items(3)], [True, True])
        np.testing.assert_allclose(self.items(3, 1)[1][1].at(0.5), [0.5, 0.0, -100.0], atol=1e-9)


class LampFloorTest(unittest.TestCase):
    """Лампа освещает пол и за краем пятна света съёмки: в игре пол есть везде."""

    def test_beyond_the_spot(self):
        side, far = 32, {}
        for recipe in (3, 4):
            scene = F.Scene.__new__(F.Scene)
            scene.big, scene.light, scene.recipe = side, 1.0, recipe
            cam = D.Camera([0.0, 0.0, 0.0], 200 / D.HALF)
            cam.lamps = [(np.array([0.0, 0.0, -30.0]), np.array([5.0, 0.0, 0.0]), 300.0)]
            dark = np.zeros((side * side, 3))
            got = scene.lit(dark, cam.floor_depth(side).ravel(), np.full(side * side, np.inf), dark, cam, (0.1, 0.1, 0.1))[:, 0].reshape(side, side)
            far[recipe] = got[0, 0], got[side // 2, side // 2]
        self.assertLess(far[3][0], 1e-9)
        self.assertGreater(far[4][0], 1e-4)
        self.assertGreater(far[4][1], 10 * far[4][0])
        self.assertAlmostEqual(far[3][1], far[4][1], 6)


class BendTest(unittest.TestCase):
    """Кривые у новых боссов (recipe 4): у точки Linear своего наклона нет."""

    def line(self, *points):
        return {'points': [{'time': t, 'value': v, 'type': k} for t, v, k in points]}

    def test_parabola_beside_a_slope(self):
        """Прямой кусок — только между двумя Linear; рядом с точкой, у которой наклон есть, он — парабола с этим наклоном."""
        x = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
        at = lambda *points: G.Curve(self.line(*points), True).at(x)
        np.testing.assert_allclose(at((0, 0, 'Linear'), (1, 1, 'Linear')), x)
        np.testing.assert_allclose(at((0, 0, 'Linear'), (1, 1, 'Flat')), 2 * x - x * x)
        np.testing.assert_allclose(at((0, 0, 'Smooth'), (1, 1, 'Linear')), x * x)
        for ends in (('Flat', 'Smooth'), ('Smooth', 'Smooth')):
            line = self.line((0, 0, ends[0]), (1, 1, ends[1]))
            np.testing.assert_allclose(G.Curve(line, True).at(x), G.Curve(line).at(x))
        mid = G.Curve(self.line((0, 0, 'Linear'), (0.5, 0.8, 'Smooth'), (1, 1, 'Linear')), True)
        near = mid.at(np.array([0.499, 0.5, 0.501]))
        self.assertAlmostEqual(float(near[1]), 0.8)
        np.testing.assert_allclose(np.diff(near) / 0.001, 1.0, atol=0.01)                      # через среднюю точку — без излома

    def test_ring_of_the_recording(self):
        """Кольцо слизи Пожирателя: на записи боя через 0,146 с после удара — 240 единиц, а росло бы оно от точки Linear прямо — 183."""
        line, unit = self.line((0, 0.2269, 'Linear'), (1, 2.5, 'Smooth')), 177.0               # unit — радиус видимого края при размере 1
        new, old = (float(G.Curve(line, b).at(np.array([0.146 / 0.5]))[0]) * unit for b in (True, False))
        self.assertAlmostEqual(new, 240.0, delta=8.0)
        self.assertLess(old, 190.0)

    def test_who_reads_them_so(self):
        """Материалы, графы движка, ленты, частота рождений и величины анимаций; связки, снятые раньше, читают их по-старому."""
        law = json.dumps({'graphinstances': [{'parent': 'a.fxgraph'}]})
        for recipe in (1, 2, 3, 4):
            lib = G.Library(types.SimpleNamespace(text=lambda p: law))
            lib.recipe, lib.graph = recipe, lambda p: types.SimpleNamespace(path=p)
            self.assertEqual([x.bend for x in lib.material('м.mat') + lib.engine('spawn')], [recipe > 3] * 2)
        rows = '2 0 0 Linear 1 1 Flat'
        text = '1\n{\n\tmaterial "Art/лента.mat"\n\tsegment_duration 0.4\n\topacity %s\n}\n' % rows
        for bend, middle in ((False, 0.625), (True, 0.75)):
            t, v = D.trail_layers(text, bend)[0]['opacity']
            self.assertAlmostEqual(float(np.interp(0.5, t, v)), middle, places=3)
            self.assertAlmostEqual(F.line_of(rows, bend)(0.5), middle, places=6)

    def test_thing_of_the_animation(self):
        """Объект, который ставит анимация с inherit_scale, растёт вместе с боссом; прежние связки остаются как сняты."""
        self.assertEqual([F.played({'inherit_scale': True}, r, 1.2) for r in (1, 2, 3, 4)], [False, False, False, True])
        self.assertEqual([F.played(e, 4, s) for e, s in (({'inherit_scale': True}, 1.0), ({}, 1.2), ({'height': 5.0}, 1.0))], [False, False, True])
        self.assertEqual([F.played({'animation': 'blast'}, r, 1.0) for r in (2, 3)], [False, True])
        self.assertEqual([[F.played(e, r, 1.0) for r in (4, 5)] for e in ({'orientation': 1.57}, {'scale': 2.0})], [[False, True]] * 2)


class AtopTest(unittest.TestCase):
    """Добавочный свет у новых боссов (recipe 4) ложится после прозрачных слоёв: дым перед звездой её не гасит."""

    def pile(self, recipe, *layers):
        lib = types.SimpleNamespace(recipe=recipe)

        def layer(mode, z, rgb, a, order):
            f = {'pix': np.array([0]), 'z': np.float32([z]), 'front': np.float32([z]), 'rgb': np.float32([rgb]), 'glow': np.zeros((1, 3), np.float32), 'a': np.float32([a])}
            return types.SimpleNamespace(smears=False, bends=False, lit=False, cut=None, mode=mode, order=order, lib=lib, solid=lambda: False, shade=lambda *x: dict(f))
        fr = D.Frame(np.zeros((1, 3), np.float32), np.full(1, 1e9), types.SimpleNamespace(), 1, 1.0, None)
        for one in layers:
            fr.add([layer(*one)], None, None)
        return fr.finish()[0]

    def frame(self, recipe, orders=(5, 5)):
        return self.pile(recipe, ('Additive', 10.0, (0.0, 0.0, 0.8), 1.0, orders[0]), ('AlphaBlend', 5.0, (0.2, 0.2, 0.2), 0.75, orders[1]))

    def test_star_through_the_smoke(self):
        """Звезда воронки: на записи она горит в полную силу за облаком песка."""
        smoke = 0.2 * 0.75
        for recipe, blue in ((3, 0.25 * 0.8), (4, 0.8)):
            np.testing.assert_allclose(self.frame(recipe), [smoke, smoke, smoke + blue], atol=1e-6)

    def test_order_of_the_layer_is_stronger(self):
        """Слой effect_order важнее: свет, лежащий на земле, дым закрывает и у новых боссов."""
        np.testing.assert_allclose(self.frame(4, (0, 5)), [0.15, 0.15, 0.15 + 0.2], atol=1e-6)

    def test_small_frame_lies_at_once(self):
        """Уменьшенный кадр (DownScaled…) ложится разом — поверх меток на земле и под всем остальным, каков бы ни был его номер: светящаяся
        трещина Дрейвена (3) видна в полную силу за чёрной подкладкой огня (5), а кольцо метки (1) дым закрывает (recipe 5)."""
        crack = lambda order: ('NoZWriteAlphaBlend', 10.0, (0.0, 0.4, 0.4), 0.5, order)
        black = ('DownScaledAlphaBlend', 5.0, (0.0, 0.0, 0.0), 0.8, 5)
        for recipe, order, part in ((4, 3, 0.2), (5, 3, 1.0), (5, 1, 0.2), (5, 0, 0.2)):
            for layers in ((crack(order), black), (black, crack(order))):
                np.testing.assert_allclose(self.pile(recipe, *layers), [0.0, 0.2 * part, 0.2 * part], atol=1e-6)
        grey, dark = (('DownScaledAlphaBlend', z, (c,) * 3, 1.0, order) for z, c, order in ((10.0, 0.3, 5), (5.0, 0.1, 3)))
        np.testing.assert_allclose(self.pile(5, grey, dark), [0.3] * 3, atol=1e-6)         # а друг с другом — по своим номерам

    def test_ice_shows_the_mark_under_it(self):
        """Лёд преломляет и то, что лежит на земле: знак под шипом Бейры светит сквозь его основание (recipe 5)."""
        for recipe, seen in ((4, 0.0), (5, 0.8)):
            lib = types.SimpleNamespace(recipe=recipe)
            point = lambda z, rgb, a: {'pix': np.array([0]), 'z': np.float32([z]), 'front': np.float32([z]), 'rgb': np.float32(rgb).reshape(1, 3), 'glow': np.zeros((1, 3), np.float32), 'a': np.float32([a])}
            one = lambda **k: types.SimpleNamespace(**dict(dict(smears=False, bends=False, lit=False, cut=None, lib=lib, icy=False), **k))
            mark = one(mode='NoZWriteAlphaBlend', order=1, solid=lambda: False, shade=lambda *x: point(10.0, (0.0, 0.8, 0.8), 1.0))
            ice = one(mode='Opaque', order=5, icy=True, solid=lambda: True, shade=lambda em, snap, camera, *x: point(5.0, camera.picture[0], 1.0))
            fr = D.Frame(np.zeros((1, 3), np.float32), np.full(1, 1e9), types.SimpleNamespace(), 1, 1.0, None)
            fr.add([mark], None, None)
            fr.add([ice], None, None)
            np.testing.assert_allclose(fr.finish()[0], [0.0, seen, seen], atol=1e-6)

    def test_queue_of_the_frame(self):
        """Сплошные вещи — раньше прозрачных, лёд — после меток на земле; у прежних рецептов — по порядку вещей."""
        def named(name, mode, order=5, icy=False):
            p = D.Pass.__new__(D.Pass)
            p.name, p.mode, p.order, p.icy, p.lib = name, mode, order, icy, None
            return p
        rows = [([named('дым', 'DownScaledAlphaBlend', 1), named('искры', 'Additive')],), ([named('знак', 'NoZWriteAlphaBlend', 1)],), ([named('лёд', 'Opaque', icy=True), named('камень', 'Opaque'), named('кость', 'AlphaTest')],)]
        for recipe, want in ((4, ['дым искры', 'знак', 'лёд камень кость']), (5, ['камень кость', 'знак', 'лёд', 'дым искры'])):
            got = []
            fr = types.SimpleNamespace(add=lambda passes, *x: got.append(' '.join(p.name for p in passes)), glow=lambda own: None, finish=lambda: None)
            scene = types.SimpleNamespace(fps=30, frame=lambda *x: (fr, None))
            show = types.SimpleNamespace(lamps=[], dusk=None, kit=types.SimpleNamespace(textures=None, lib=types.SimpleNamespace(soil=None, recipe=recipe, fell=0)))
            body = types.SimpleNamespace(body=True, ghost=None, melting=lambda snap: None)
            F.draw(scene, 0, [(r[0], None, {}, 1.0, False, None) for r in rows] + [([body], None, {}, 1.0, False, None)], show)
            self.assertEqual(got, want)

    def test_cut_out_mesh_is_a_thing(self):
        """Кость, вырезанная порогом, плотная: пыль перед ней её закрывает, а что за ней — не видно, каков бы ни был номер слоя (recipe 5)."""
        bone, dust = ('AlphaTestWithShadow', 10.0, (0.3, 0.3, 0.3), 1.0, 5), ('DownScaledAlphaBlend', 5.0, (0.0, 0.0, 0.0), 0.5, 5)
        np.testing.assert_allclose(self.pile(5, dust, bone), [0.15] * 3, atol=1e-6)
        far = ('AlphaBlend', 20.0, (1.0, 0.0, 0.0), 1.0, 6)
        np.testing.assert_allclose(self.pile(5, bone, far), [0.3] * 3, atol=1e-6)
        np.testing.assert_allclose(self.pile(4, bone, far), [1.0, 0.0, 0.0], atol=1e-6)
        near = ('NoZWriteAlphaBlend', 5.0, (0.0, 0.5, 0.0), 1.0, 1)                         # пятно на земле перед костью
        np.testing.assert_allclose(self.pile(5, near, bone), [0.0, 0.5, 0.0], atol=1e-6)

    def test_storeys(self):
        """Две кости делят точку на этажи: дальний, сама кость, между ними, вторая, ближний; точки кадра друг о друге не знают."""
        f = lambda pix, *z, wall=False: {'pix': np.array([pix] * len(z)), 'front': np.array(z), **({'wall': True} if wall else {})}
        got = D.storeys([f(7, 30.0, 15.0, 5.0), f(7, 20.0, 10.0, wall=True), f(9, 30.0, 5.0)])
        self.assertEqual([list(g['level']) for g in got], [[0, 2, 4], [1, 3], [0, 0]])
        self.assertNotIn('level', D.storeys([f(7, 1.0)])[0])


class FarFloorTest(unittest.TestCase):
    """Слой, который накрывает весь пол (выжженная земля вокруг круга), у новых боссов гаснет вдаль, а не кончается дугой."""

    def left(self, recipe=4, flat=True, lit=True):
        """Непрозрачность слоя у босса, на 2,3 пятна света дальше него и у самого края сетки."""
        cam, side = D.Camera([0, 0, 264], 1750), 480
        x, y, z = cam.screen(np.array([[0, 100, 0], [0, 1231, 0], [0, 2000, 0]], float), side).T
        f = {'pix': y.astype(int) * side + x.astype(int), 'z': np.float32(z), 'front': np.float32(z), 'rgb': np.full((3, 3), 0.02, np.float32), 'glow': np.zeros((3, 3), np.float32), 'a': np.full(3, 0.5, np.float32)}
        layer = types.SimpleNamespace(smears=False, bends=False, lit=lit, flat=flat, cut=None, mode='AlphaBlend', order=5, lib=types.SimpleNamespace(recipe=recipe), solid=lambda: False, shade=lambda *a: dict(f))
        fr = D.Frame(np.zeros((side * side, 3), np.float32), np.full(side * side, 1e9), cam, side, 1.0, None)
        fr.add([layer], None, None)
        return fr.soft[-1]['a']

    def test_ground_dissolves(self):
        np.testing.assert_allclose(self.left(), [0.5, 0.25, 0.0], atol=0.01)

    def test_nothing_else_changes(self):
        """Летящее, светящееся само и всё у боссов прежних рецептов — как было."""
        for case in ({'recipe': 3}, {'flat': False}, {'lit': False}):
            np.testing.assert_allclose(self.left(**case), [0.5] * 3)


class PiercedTest(unittest.TestCase):
    """Сердцевина большого луча Фикса: вырезанный рисунок замерших частиц. На записи она сплошная с тонкими просветами, а копий луча в ней две."""

    def test_threshold(self):
        """Порог, которого материал не назвал: у новых боссов — по записи, у принятых — прежний; названный стоит у всех."""
        def seen(recipe, cut=None):
            f = {'pix': np.arange(4), 'z': np.full(4, 5.0, np.float32), 'front': np.full(4, 5.0, np.float32), 'rgb': np.ones((4, 3), np.float32), 'glow': np.zeros((4, 3), np.float32),
                 'a': np.float32([0.3, 0.4, 0.49, 0.6])}
            layer = types.SimpleNamespace(smears=False, bends=False, lit=False, cut=cut, mode='AlphaTest', order=0, lib=types.SimpleNamespace(recipe=recipe), solid=lambda: False, shade=lambda *x: dict(f))
            fr = D.Frame(np.zeros((4, 3), np.float32), np.full(4, 1e9), types.SimpleNamespace(), 2, 1.0, None)
            fr.add([layer], None, None)
            return (fr.finish()[:, 0] > 0.5).tolist()
        self.assertEqual(seen(3), [False, False, False, True])
        self.assertEqual(seen(4), [False, True, True, True])
        self.assertEqual([seen(3, 64), seen(4, 128)], [[True] * 4, [False, False, False, True]])

    def test_places_of_the_held(self):
        """Четыре в секунду по 0,3 с — два места: замершая частица своего не отдаёт. Без этого закона и у принятых боссов счёт прежний."""
        steady = {'points': [{'time': 0.0, 'value': 4.0, 'type': 'Linear'}, {'time': 1.0, 'value': 4.0, 'type': 'Linear'}], 'variance': 0.0}
        em = dict(ApartTest.EM, count_type='PPS', particles_per_second=steady, is_continuous=True, update_material='у.mat')
        held = types.SimpleNamespace(graph=types.SimpleNamespace(path='Metadata/Effects/Graphs/GpuParticles/Update/InfiniteParticles.fxgraph'))

        def places(recipe, *laws, **more):
            lib = types.SimpleNamespace(recipe=recipe, engine=lambda *names: [], material=lambda path: list(laws))
            with mock.patch.object(G, 'Run', lambda *a: None):
                return X.Emitter(lib, dict(em, **more), lambda t: X.Place([0.0, 0.0, 0.0]), 0.0, 1).count
        self.assertEqual([places(4, held), places(3, held), places(4)], [2, 5, 5])
        self.assertEqual(places(4, held, group_size=3), 6)


class BrightGlowTest(unittest.TestCase):
    """Сияние новых боссов — по записям трёх игроков; у принятых раньше оно прежнее."""

    def test_only_stronger(self):
        """Рисунок сияния у recipe 4 тот же, что у recipe 3, а света втрое больше."""
        side = 120
        calm = np.zeros((side, side, 3))
        lit = calm.copy()
        lit[60, 60] = [5.0, 5.0, 20.0]
        old, new = (F.glare(lit, calm, 540.0, n) for n in (3, 4))
        self.assertGreater(float(old.max()), 0.0)
        np.testing.assert_allclose(new, 3 * old, rtol=1e-6, atol=1e-12)
        self.assertEqual([F.GLOW[n][1] for n in (1, 2, 3)], [0.10, 0.10, 0.06])


class DiceTest(unittest.TestCase):
    """Случайный рисунок луча в петле один на все круги: редкий заменяется другим по номеру (dice)."""

    def test_only_this_record(self):
        """Другой случай — только у этой записи: счёт предметов общий, и соседи остаются прежними."""
        got = []
        thing = types.SimpleNamespace(spans=lambda clips=None, until=None, end=None: ())
        show = F.Show(types.SimpleNamespace(thing=lambda p: thing, lib=types.SimpleNamespace(recipe=4)))
        show.ray = lambda *a: got.append(show._seed())
        row = [[['место', 0.0, 0.0, 0.0, 0.0], ['место', 0.0, -100.0, 0.0, 0.0]]]
        for dice in ({}, {'dice': 3}, {}):
            F.stretch(show, {'path': 'луч.ao', 'long': 1.0, 'rays': row, **dice}, [{'time': 1.0}], [], np.zeros(3), 0.0, None)
        self.assertEqual(got, [7001, 3007002, 7003])

    def test_place_of_an_effect(self):
        """И у записи с местами: другой рисунок — только у неё, соседи прежние."""
        got, thing = [], types.SimpleNamespace(spans=lambda clips=None, until=None, end=None: ())
        show = F.Show(types.SimpleNamespace(thing=lambda p: thing, lib=types.SimpleNamespace(recipe=5)))
        show.stay = lambda *a, **k: got.append(show._seed())
        for dice in ({}, {'dice': 3}, {}):
            F.settle(show, {'path': 'удар.ao', 'thing': None, 'turns': False, 'places': [[0.0, 0.0, 0.0]], **dice}, [{'time': 1.0}], [], np.zeros(3), 0.0, 1.0)
        self.assertEqual(got, [7001, 3007002, 7003])

    def test_record(self):
        """Номер — целый, от 1 до 999, и с объяснением."""
        one = {'event': 'x', 'beam': 'Луч', 'from': 'мишени', 'to': 'ноги', 'dice': 5, 'why': 'выпавший рисунок — один из двадцати'}
        g, places = TwinRecordTest.beams(TwinRecordTest()), TwinRecordTest.PLACES
        self.assertEqual(F.ray_of(g, one, places, {}, {})['dice'], 5)
        for bad in (dict(one, dice=0), dict(one, dice=1000), dict(one, dice='5'), dict(one, dice=True), dict(one, why='')):
            self.assertRaises(KeyError, F.ray_of, g, bad, places, {}, {})


class EndedTest(unittest.TestCase):
    """Погасший испускатель, который больше ничего не родит, дальше не считается: снимков от этого не меньше."""

    def lived(self, alive, frames=60, end=None, recipe=4, **em):
        """Испускатель на секунду, чьи частицы живы, пока alive(часы) — правда: на каком шаге он закончен (None — ни на каком) и сколько шагов посчитано."""
        steady = {'points': [{'time': 0.0, 'value': 4.0, 'type': 'Linear'}, {'time': 1.0, 'value': 4.0, 'type': 'Linear'}], 'variance': 0.0}
        lib = types.SimpleNamespace(recipe=recipe, engine=lambda *names: [], material=lambda path: [], skip=lambda *a: None)
        e = X.Emitter(lib, {'emitter_duration_min': 1.0, 'emitter_duration_max': 1.0, 'particle_duration_min': 0.2, 'particle_duration_max': 0.2, 'count_type': 'PPS',
                            'particles_per_second': steady, 'update_material': 'ход', **em}, lambda t: X.Place(bones=[[0.0, 0.0, 0.0]]), 0.0, 5, end=end)
        key = ('WriteParticleData', 0, '')
        e.run.insts = [types.SimpleNamespace(dead=False, graph=types.SimpleNamespace(free=[key], links={key: {'phase': ['связь']}}, reads={}, writes={}))]
        steps = []
        e.run.gather = lambda inst, links, k: steps.append(e.t1) or G.V(G.PART, np.full((e.count, 1), 0.5 if alive(e.t1) else -1.0))
        for k in range(1, frames + 1):
            e.advance(k / 30)
            if e.done:
                return k, len(steps)
        return None, len(steps)

    def test_ends_with_its_event(self):
        """Событие кончилось на 0,1 с, последняя частица погасла на 0,3-й: дальше считать нечего."""
        self.assertEqual(self.lived(lambda t: t <= 0.3, end=0.1), (10, 20))
        self.assertEqual(self.lived(lambda t: t <= 0.3, end=0.1, is_continuous=True), (10, 20))
        self.assertEqual(self.lived(lambda t: False, end=0.1)[0], 4)                        # пока событие идёт, родиться ещё может

    def test_ends_with_its_time(self):
        """Срок — секунда: без живых частиц после него испускатель закончен, а бесконечный начнёт новый круг."""
        self.assertEqual(self.lived(lambda t: t <= 1.2)[0], 37)
        self.assertEqual(self.lived(lambda t: t <= 0.4)[0], 30)
        self.assertIsNone(self.lived(lambda t: t <= 0.4, is_continuous=True)[0])
        self.assertIsNone(self.lived(lambda t: True, end=0.1)[0])                           # живые досматриваются до конца

    def test_pause_is_not_the_end(self):
        """В паузе частиц нет и не рождается, но работа вернётся."""
        gap = {'interval': {'min_active': 0.1, 'max_active': 0.1, 'min_pause': 0.6, 'max_pause': 0.6}}
        self.assertIsNone(self.lived(lambda t: t % 0.7 < 0.2, is_continuous=True, **gap)[0])


class PastCameraTest(unittest.TestCase):
    """Большой луч Фикса уходит под камеру и за неё: сетка его сердцевины — четыре вершины, и целиком она пропадала."""

    def setUp(self):
        self.cam = D.Camera([0, 0, 264], 1750)

    def test_pieces(self):
        """Кусок перед плоскостью: угол, четырёхугольник без угла, целый; доли вершин лежат на плоскости разреза, поворот прежний."""
        own, mix = D.before(np.array([[3.0, -1.0, -1.0], [1.0, 3.0, -1.0], [2.0, 2.0, 2.0], [-1.0, -2.0, -3.0]]), 1.0)
        self.assertEqual(own.tolist(), [0, 1, 2])
        np.testing.assert_allclose(mix[0], [[1, 0, 0], [0.5, 0.5, 0], [0.5, 0, 0.5]])
        own, mix = D.before(np.array([[-1.0, 3.0, 5.0]]), 1.0)
        self.assertEqual(own.tolist(), [0, 0])
        deep = (mix * np.array([-1.0, 3.0, 5.0])).sum(2)
        np.testing.assert_allclose(np.sort(deep.ravel()), [1, 1, 1, 3, 5, 5])
        flat = lambda v: np.cross(v[1] - v[0], v[2] - v[0])[2]
        corners = np.array([[0.0, 0.0, 0.0], [4.0, 0.0, 0.0], [0.0, 4.0, 0.0]])
        self.assertTrue(all(flat(m @ corners) > 0 for m in mix))
        self.assertAlmostEqual(sum(flat(m @ corners) for m in mix) / 16.0, 1.0 - (2 / 4) * (2 / 6))
        one, two = (D.before(np.array([x]), 1.0)[1].reshape(-1, 3).tolist() for x in ([-1.3, 2.9, 5.0], [2.9, -1.3, 7.0]))
        edge = [v for v in one if v[0] and v[1] and not v[2]]
        self.assertTrue(edge and all([v[1], v[0], 0.0] in two for v in edge))                # общий край у соседа разрезан там же, до знака

    def strip(self, recipe, far):
        """Полоса вдоль взгляда на высоте 200, шириной 200, длиной far к камере и за неё: два треугольника."""
        way = -self.cam.forward * [1, 1, 0]
        way, side = way / np.linalg.norm(way), self.cam.right * 100
        root = np.array([0.0, 0.0, -200.0])
        pos = np.array([root - side, root + side, root + side + way * far, root - side + way * far])
        uv = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, far / 100], [0.0, far / 100]])
        got = {}

        class Run:
            state, memo, held = {}, {}, {}
        p = D.Pass.__new__(D.Pass)
        p.mode, p.cut, p.lib, p.cloud, p.fines, p.cull, p.toward, p.slack, p.parts, p.body, p.bends = 'AlphaBlend', None, types.SimpleNamespace(recipe=recipe), False, False, False, 0.0, 0.0, False, False, False

        def pixels(run, env, camera, size, scene, light, pos, tri, T, P, W, z, who, full):
            world = (pos[tri[T]] * W[..., None]).sum(1)
            got.update(P=P, world=world, uv=(uv[tri[T]] * W[..., None]).sum(1), z=z, T=T, slope=p._sloping(camera, pos, uv, tri, T, P, z, size), who=who)
            return {'pix': P}
        p._pixels = pixels
        env = types.SimpleNamespace()
        p._cover(Run(), env, lambda name, k: pos, np.array([[0, 1, 2], [0, 2, 3]]), np.zeros(4, int), np.zeros(4, bool), self.cam, 480, np.full(480 * 480, 1e9), 1.0)
        return got

    def test_beam_past_the_camera(self):
        """Короткая полоса рисуется у всех; уходящая за камеру — только у новых боссов, и точки её стоят там же, где у короткой."""
        self.assertTrue(len(self.strip(3, 900.0)['P']))
        self.assertEqual(self.strip(3, 3480.0), {})
        long, short = self.strip(4, 3480.0), self.strip(4, 900.0)
        self.assertEqual(len(long['P']), len(set(long['P'].tolist())))                       # каждая точка — один раз
        self.assertTrue((np.diff(long['T'] * 480 * 480 + long['P']) > 0).all())              # по порядку: на нём стоит поиск соседей
        _, i, j = np.intersect1d(long['P'], short['P'], return_indices=True)
        self.assertGreater(len(i), 0.99 * len(short['P']))
        np.testing.assert_allclose(long['world'][i], short['world'][j], atol=0.05)
        np.testing.assert_allclose(long['uv'][i], short['uv'][j], atol=1e-3)
        np.testing.assert_allclose(long['z'][i], short['z'][j], rtol=1e-4)
        self.assertGreater(long['P'].max() // 480, 470)                                      # доходит до нижнего края кадра

    def test_slope(self):
        """Наклон рисунка в точке — разность с соседней точкой кадра."""
        got = self.strip(4, 3480.0)
        at = {p: i for i, p in enumerate(got['P'].tolist())}
        for step, k in ((1, 0), (480, 1)):
            pairs = [(i, at[p + step]) for p, i in at.items() if p + step in at and (step > 1 or p % 480 < 479)][::50]
            i, j = np.array(pairs).T
            np.testing.assert_allclose(got['uv'][j] - got['uv'][i], (got['slope'][i, k] + got['slope'][j, k]) / 2, atol=2e-4)


class GrownBeamTest(unittest.TestCase):
    """Луч тянется до цели вместе со своими частицами: золотые штрихи большого луча Фикса на записи прямые, а сердцевина не вытянута."""

    def places(self, recipe, size=1.0):
        """Где стоит испускатель луча, протянутого до цели в 600 единицах: своя длина — 300, кость — посередине."""
        clock = ClockTest('test_spans')
        th = clock.thing(far=300.0)
        th.where = lambda group, t, spans, reach=None: np.array([[0.0, 0.0, 0.0], [0.0, -150.0 * (1.0 if reach is None else reach / 300.0), 0.0]])
        show, got = clock.show(th), []
        show.kit.pet, show.kit.lib.recipe = (lambda p: [{}]), recipe
        show.pet = lambda file, place, *a: got.append(place(0.0))
        show.play('луч.ao', lambda t: ([5.0, 0.0, 0.0], (0.0, 0.0, 0.0, 1.0)), 0.0, th.spans(['idle']), size, reach=lambda t: 600.0)
        return got[0]

    def test_particles_are_stretched_too(self):
        """Кости стоят на тех же местах, а размер вдоль луча у частиц новых боссов — во сколько раз он вытянут; число частиц у всех по длине."""
        for recipe, scale in ((3, [1.0, 1.0, 1.0]), (4, [1.0, 2.0, 1.0])):
            at = self.places(recipe)
            self.assertEqual((at.scale.tolist(), (at.bones * at.scale)[1].tolist(), at.pos.tolist()), (scale, [0.0, -300.0, 0.0], [5.0, 0.0, 0.0]))
            self.assertEqual(X.count_by('128*ScaleY', None, at), 256)
        at = self.places(4, size=2.0)                                                        # крупнее — толще, а до цели столько же
        self.assertEqual((at.scale.tolist(), (at.bones * at.scale)[1].tolist()), ([2.0, 2.0, 2.0], [0.0, -300.0, 0.0]))

    def test_graphs_know_the_emitter(self):
        """ModelTransformDecompose у частиц — их испускатель (так в шейдере игры): по его росту BeamUvFix повторяет рисунок чаще."""
        key, turn = ('ModelTransformDecompose', 0, ''), G.quat_between(np.array([[0.0, -1.0, 0.0]]), np.array([[1.0, 0.0, 0.0]]))[0]
        env = X.Env()
        env.holder = X.Place([1.0, 2.0, 3.0], turn, (1.0, 4.0, 1.0))
        read = lambda recipe: answer(graph([key + ({},)]), key, None, env, types.SimpleNamespace(skip=lambda *a: None, recipe=recipe))
        new, old = read(4), read(3)
        self.assertEqual((new['scale'].a.tolist(), old['scale'].a.tolist()), ([[1.0, 4.0, 1.0]], [[1.0, 1.0, 1.0]]))
        np.testing.assert_allclose(-new['rotation'].a.reshape(3, 3)[1], [1.0, 0.0, 0.0], atol=1e-6)
        self.assertEqual(old['rotation'].a.reshape(3, 3).tolist(), np.eye(3).tolist())

    def test_drawing_repeats_along_the_beam(self):
        """Узел BeamUvFix: первая координата рисунка — во столько раз больше, во сколько луч вытянут; вторая — как была."""
        key = ('BeamUvFix', 0, '')
        env = X.Env()
        env.holder = X.Place([0.0, 0.0, 0.0], np.array([0.0, 0.0, 0.0, 1.0]), (2.0, 4.0, 2.0))
        for recipe, want in ((4, [[0.5, 0.25]]), (5, [[2.0, 0.25]])):
            g = graph([('ConstantFloat2', 0, '', {'parameters': [{'value': [0.5, 0.25]}]}), key + ({},)], [(('ConstantFloat2', 0, 'output'), ('BeamUvFix', 0, 'in_uv', ''))])
            got = answer(g, key, None, env, types.SimpleNamespace(skip=lambda *a: self.fail(a), recipe=recipe))
            self.assertEqual(got['out_uv'].a.tolist(), want)


class AiryTest(unittest.TestCase):
    """Пыль, которую ветер подхватывает сразу (effects.airy правила), и сетки с номером куска у каждой вершины."""

    LAW = {'graphinstances': [{'parent': 'x/ObjectPreset.fxgraph', 'custom_parameters': [{'name': 'Material', 'parameters': [{'value': 13}]}]}, {'parent': 'x/Air.fxgraph'}]}

    def files(self):
        return types.SimpleNamespace(text=lambda p: {'пыль.mat': json.dumps(self.LAW), 'камни.mat': json.dumps(self.LAW), 'свет.mat': '{"graphinstances": []}'}[p])

    def test_only_the_named_law(self):
        lib = G.Library(self.files())
        lib.graph, lib.airy = lambda p: types.SimpleNamespace(path=p), frozenset(['пыль.mat'])
        self.assertEqual([lib.material(m)[0].values['Material'][0]['value'] for m in ('пыль.mat', 'камни.mat')], [G.AIR, 13])

    def test_record(self):
        """Запись — закон и почему; закон должен быть таким, где вещество и воздух вообще есть."""
        one = {'law': 'пыль.mat', 'why': 'запись боя'}
        self.assertEqual([F.airy_of(self.files(), own) for own in ({}, {'airy': [one]})], [frozenset(), frozenset(['пыль.mat'])])
        for bad in ([dict(one, why='')], [{'law': 'пыль.mat'}], [dict(one, part=1)], [dict(one, law='свет.mat')], [dict(one, law='нет.mat')], [one, one]):
            self.assertRaises(KeyError, F.airy_of, self.files(), {'airy': bad})

    def test_number_at_every_vertex(self):
        """Сетку рисуют целиком, а куски в ней пронумерованы: номер узнают графы материала, но только у новых боссов."""
        for recipe, want in ((3, 0), (4, 1)):
            asked = []
            lib = types.SimpleNamespace(recipe=recipe, gain={}, skipped={}, engine=lambda *names: [], material=lambda path: [G.Inst(paint_of(SHINE), None, 1)],
                                        graph=lambda p: asked.append(p) or paint_of({}))
            D.Pass(lib, {}, {'render_material': 'м'}, dict(PieceTest.MESH, pieces=np.array([0, 0, 1, 1])))
            self.assertEqual(len(asked), want)


class CentipedesEffectsTest(unittest.TestCase):
    """Удары Отделителя и Извлекателя Предтеч из установленной игры: одна модель, свои эффекты; оба втрое крупнее неё."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.files = game_files.Files()
            cls.game = bc.Game(cls.files, boss_pics.dat_dir(), boss_pics.calc_path())
            cls.both = {}
            for name, page in (('precursorcentipede1', 'precursor-separator'), ('precursorcentipede2', 'precursor-extractor')):
                rules = bc.load_rules(name)
                if 'effects' not in rules:
                    raise unittest.SkipTest('правила %s в этой копии нет' % name)
                plan = bc.plan_bundle(cls.game, name, [page], rules)
                cls.both[page] = rules, plan, bc.body_of(cls.files, plan)
        except (OSError, KeyError, RuntimeError, SystemExit, StopIteration) as e:
            raise unittest.SkipTest('нет игры или её таблиц: %s' % e)

    def staged(self, page, start):
        """Петля, расставленная как при съёмке, но без кадров тела: [(файл, когда, где)] объектов и [(когда, откуда, куда)] лучей."""
        rules, plan, body = self.both[page]
        kit, lp = F.Kit(self.files, lambda s: None), next(x for x in plan['loops'] if x['key'].startswith('main-' + start))
        kit.lib.recipe, seen, rays, play, ray, self.looks = 4, [], [], F.Show.play, F.Show.ray, []
        skeleton = kit.reader.ao_info(plan['variety']['AOFiles'][0])['skeleton']
        n = len(bc.frame_list(bc.lengths_of(kit.reader, skeleton, lp['seq'], body), lp['seq']))
        scene = types.SimpleNamespace(fps=30, cut=False, root=np.zeros((n, 3)), frames=np.zeros((n, 1, 3)), count=n, cube=None)

        def spy(show, path, place, t, spans, *a, **k):
            at, turn = place(t)[:2]
            seen.append((path.rsplit('/', 1)[-1], round(float(t), 2), [round(float(x)) for x in at]))
            self.looks.append((path.rsplit('/', 1)[-1], round(2 * math.degrees(math.atan2(turn[2], turn[3])), 1)))
            return play(show, path, place, t, spans, *a, **k)

        def shine(show, path, a, b, t, *more, **k):
            rays.append((round(float(t), 2), np.asarray(a(t)), np.asarray(b(t))))
            return ray(show, path, a, b, t, *more, **k)
        with mock.patch.object(F, 'skins_on', lambda *a: []), mock.patch.object(F.Show, 'play', spy), mock.patch.object(F.Show, 'ray', shine):
            F.stage(kit, self.game, plan, body, lp, scene, rules)
        return seen, rays

    def test_rule_names_real_animations(self):
        for page, (rules, plan, body) in self.both.items():
            known = {n for lp in plan['loops'] for c, _r in lp['seq'] for n in (c, body.span(c)[0])}
            self.assertEqual(set(rules['effects']['hits']) - known, set(), page)
            self.assertEqual((plan['size'], rules['effects']['recipe'], rules['stride']), (3.0, 4, True), page)

    def test_separator_leaves_fire_behind(self):
        """Клубок катится, и там, где он был, горит земля: десять мест, каждое — на своей доле пути."""
        seen, _rays = self.staged('precursor-separator', 'boss_run_start_01')
        fire = [(t, at) for path, t, at in seen if path == 'burning_ground.ao']
        self.assertEqual([at[1] for _t, at in fire], [-110, -219, -328, -438, -548, -657, -766, -876, -986, -1095])
        self.assertTrue(all(0.1 < b[0] - a[0] < 0.15 for a, b in zip(fire, fire[1:])))

    def test_waves_go_through_their_point_and_lightning_ahead(self):
        """Огненные волны Отделителя летят от него через точку события (запись Wh8cbHzpX3Q, 43,6 и 44,4 с: от первой до второй
        247°, из них 194° — точки, остальное — поворот самого босса, по силуэту около 50°), а полоса молнии Извлекателя — прямо вперёд, хотя её точка сбоку: направление стоит в таблице ударов."""
        for start, want in (('idle_relaxed_02', [129.6, -47.0]), ('idle_relaxed_03', [-130.9, 63.0])):
            self.staged('precursor-separator', start)
            self.assertEqual([turn for path, turn in self.looks if path == 'wave_blast.ao'], want, start)
            seen, _rays = self.staged('precursor-extractor', start)
            self.assertEqual([turn for path, turn in self.looks if path == 'cascade_slam.ao'], [0.0], start)
            self.assertGreater(next(at[0] for path, _t, at in seen if path == 'cascade_slam.ao'), 80, start)

    def test_balls_one_three_and_five(self):
        """Огненных шаров у Отделителя один, три или пять, молний у Извлекателя одна или три: сколько точек записала анимация. Число добавочных
        снарядов в таблице умения (2 и 4) — те же самые шары, а не сверх них."""
        for page, want in (('precursor-separator', [1, 3, 5]), ('precursor-extractor', [1, 3])):
            _rules, plan, body = self.both[page]
            clips = sorted(c for lp in plan['loops'] for c, _r in lp['seq'] if c.startswith('storm_ball'))
            self.assertEqual([sum(e.get('name') == 'contact' for e in body.events(c)) for c in clips], want, page)

    def test_separator_blast_comes_later(self):
        """Вихрь кончается взрывом на том же месте: заряд ложится на 1,5 с, взрывается через 2,4 с."""
        seen, _rays = self.staged('precursor-separator', 'idle_relaxed_01')
        self.assertIn(('delayed_blast.ao', 1.5, [0, 0, 0]), seen)

    def test_extractor_bolts_strike_the_recorded_points(self):
        """Вихрь Извлекателя: 38 разрядов через 0,05 с, каждый — от пасти в свою точку пола; шар бурь встаёт на место босса и, когда
        вырос, сам бьёт раз в секунду — из сердцевины в того, кто внутри круга."""
        seen, rays = self.staged('precursor-extractor', 'idle_relaxed_01')
        own = [x for x in rays if np.hypot(*x[1][:2]) < 1]                                                                      # из шара: он стоит ровно на месте босса
        rays = [x for x in rays if x not in own]
        self.assertEqual([t for t, _a, _b in own], [3.04, 4.04])
        self.assertTrue(all(a[2] == -150 and b[2] == -100 and 200 < np.hypot(*b[:2]) < 580 for _t, a, b in own))
        self.assertEqual((len(rays), rays[0][0], rays[-1][0]), (38, 1.6, 3.45))
        far = [float(np.hypot(*b[:2])) for _t, _a, b in rays]
        self.assertTrue(440 < min(far) and max(far) < 720 and all(abs(b[2]) < 1 for _t, _a, b in rays))
        self.assertTrue(all(np.hypot(*a[:2]) < 300 and a[2] < -30 for _t, a, _b in rays))                                       # пасть — у самого босса и над полом
        self.assertEqual([x for x in seen if 'orb' in x[0]], [('storm_orb.ao', 1.8, [0, 0, 0]), ('orb_aoe_marker.ao', 1.8, [0, 0, 0])])


class TwinsEffectsTest(unittest.TestCase):
    """Удары Фикса и Файи из установленной игры: одна модель, но свои эффекты; оба на пятую часть крупнее своей модели."""

    PLACE = 'Metadata/Effects/Spells/monsters_effects/Endgame_FOUR/Genetic_Scientist_Reactor_%d/'

    @classmethod
    def setUpClass(cls):
        try:
            cls.files = game_files.Files()
            cls.game = bc.Game(cls.files, boss_pics.dat_dir(), boss_pics.calc_path())
            cls.both = {}
            for name, page in (('geneticsscientistmale', 'phyx'), ('geneticsscientistfemale', 'phya')):
                rules = bc.load_rules(name)
                if 'effects' not in rules:
                    raise unittest.SkipTest('правила %s в этой копии нет' % name)
                plan = bc.plan_bundle(cls.game, name, [page], rules)
                cls.both[page] = rules, plan, bc.body_of(cls.files, plan)
        except (OSError, KeyError, RuntimeError, SystemExit, StopIteration) as e:
            raise unittest.SkipTest('нет игры или её таблиц: %s' % e)

    def staged(self, page, start, **own):
        """Петля, расставленная как при съёмке, но без кадров тела: (Show, [(файл, когда, размер)] объектов, сыгранных целиком)."""
        rules, plan, body = self.both[page]
        rules = dict(rules, effects=dict(rules['effects'], **own))
        kit, lp, seen, play = F.Kit(self.files, lambda s: None), next(x for x in plan['loops'] if x['key'].startswith('main-' + start)), [], F.Show.play
        skeleton = kit.reader.ao_info(plan['variety']['AOFiles'][0])['skeleton']
        n = len(bc.frame_list(bc.lengths_of(kit.reader, skeleton, lp['seq'], body), lp['seq']))
        scene = types.SimpleNamespace(fps=30, cut=False, root=np.zeros((n, 3)), frames=np.zeros((n, 1, 3)), count=n, cube=None)

        def spy(show, path, place, t, spans, size=1.0, *a, **k):
            seen.append((path.rsplit('/', 1)[-1], round(float(t), 2), size))
            return play(show, path, place, t, spans, size, *a, **k)
        with mock.patch.object(F, 'skins_on', lambda *a: []), mock.patch.object(F.Show, 'play', spy):
            show = F.stage(kit, self.game, plan, body, lp, scene, rules)
        return show, scene, seen

    def test_rule_names_real_animations(self):
        for page, (rules, plan, body) in self.both.items():
            known = {body.span(c)[0] for lp in plan['loops'] for c, _r in lp['seq']}
            self.assertEqual(set(rules['effects']['hits']) - known - set(rules.get('parts') or {}), set(), page)
            self.assertEqual((plan['size'], rules['effects']['recipe']), (1.2, 4), page)

    def test_crater_grows_with_him(self):
        """Воронка под лучом дождя: босс крупнее модели в 1,2 раза, и она тоже — так на записи боя у обоих."""
        for page in self.both:
            _show, scene, seen = self.staged(page, 'criss_cross_01')
            self.assertIn(('RainingProj_Range.ao', 1.65, 1.2), seen, page)
            self.assertIsNotNone(scene.cube, page)                                              # цвета арены — только в новом рисовании

    def test_balls_fly_over_the_floor(self):
        """Кружащие шары обоих летят в 150 над полом: ниже их след на записи боя не ложится под ними."""
        for page, names in (('phyx', {'round'}), ('phya', {'rings', 'throw'})):
            rules = self.both[page][0]
            ways = {n: w for own in [rules['effects']] + [h.get('effects') or {} for h in rules['helpers'].values()] for n, w in (own.get('ways') or {}).items() if n in names}
            self.assertEqual(set(ways), names)
            self.assertEqual({row[3] for w in ways.values() for path in w['at'] for row in path}, {150}, page)

    def test_quads_know_their_piece(self):
        """Комок песка — сетка из 32 четырёхугольников: номер стоит у каждой вершины, и половина их каждый раз не видна."""
        path = next(e['particle_mesh'] for e in F.Kit(self.files, lambda s: None).pet(self.PLACE % 1 + 'fx/RainingProj_fire/midup.pet') if 'multiQuad' in str(e.get('particle_mesh')))
        pieces = D.mesh_of(self.files.get(path), path)['pieces']
        self.assertEqual((len(set(pieces.tolist())), set(np.bincount(pieces).tolist())), (32, {4}))

    def test_every_node_is_known(self):
        kit = F.Kit(self.files, lambda s: None)
        kit.lib.recipe = 4
        names = [self.PLACE % n + file for n in (1, 2) for file in ('RainingProj_Range.ao', 'Eliptical_Orbit_Ball_01.ao', 'Arena_orb_projectile_01.ao', 'enrage_dash_01.ao', 'chaos_delayed_blast.ao')]
        graphs = graphs_of(kit, names)
        self.assertGreater(len(graphs), 40)
        self.assertEqual(strange_in(graphs, set()), {})


class CoupleEffectsTest(unittest.TestCase):
    """Азиния и Дрейвен из установленной игры: что встаёт на пол и летит в их ударах. У каждого есть призрак второго со своим ударом."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.files = game_files.Files()
            cls.game = bc.Game(cls.files, boss_pics.dat_dir(), boss_pics.calc_path())
            cls.all = {}
            for name, page in (('wifemonster', 'asinia'), ('husbandmonster', 'draven')):
                rules = bc.load_rules(name)
                if 'effects' not in rules:
                    raise unittest.SkipTest('правила %s в этой копии нет' % name)
                plan = bc.plan_bundle(cls.game, name, [page], rules)
                cls.all[name] = rules, plan, bc.body_of(cls.files, plan)
                for who, his in plan['helpers'].items():
                    cls.all[name, who] = bc.helper_rules(rules, who), his, bc.body_of(cls.files, his)
        except (OSError, KeyError, RuntimeError, SystemExit, StopIteration) as e:
            raise unittest.SkipTest('нет игры или её таблиц: %s' % e)

    def staged(self, whose, start):
        """Петля, расставленная как при съёмке, но без кадров тела: ([(файл, когда, место)] объектов, [(когда, откуда, куда)] снарядов)."""
        rules, plan, body = self.all[whose]
        kit, lp = F.Kit(self.files, lambda s: None), next(x for x in plan['loops'] if x['key'].split('-', 1)[1].startswith(start))
        skeleton = kit.reader.ao_info(plan['variety']['AOFiles'][0])['skeleton']
        n = len(bc.frame_list(bc.lengths_of(kit.reader, skeleton, lp['seq'], body), lp['seq']))
        scene = types.SimpleNamespace(fps=30, cut=False, root=np.zeros((n, 3)), frames=np.zeros((n, 1, 3)), count=n, cube=None)
        seen, flown, play = [], [], F.Show.play

        def spy(show, path, place, t, *a, **k):
            seen.append((path.rsplit('/', 1)[-1], round(float(t), 2), place))
            return play(show, path, place, t, *a, **k)
        with mock.patch.object(F, 'skins_on', lambda *a: []), mock.patch.object(F.Show, 'play', spy), \
                mock.patch.object(F.Show, 'shot', lambda show, row, flight, *a: flown.append((flight.t0, np.asarray(flight.p0), np.asarray(flight.p1)))):
            F.stage(kit, self.game, plan, body, lp, scene, rules)
        return seen, flown

    @staticmethod
    def spot(place, t):
        at = place(t)
        return np.asarray(at[0] if isinstance(at, tuple) else at, float)

    def test_rule_names_real_animations(self):
        for whose, (rules, plan, body) in self.all.items():
            known = {body.span(c)[0] for lp in plan['loops'] for c, _r in lp['seq']}
            self.assertEqual(set(rules['effects']['hits']) - known - set(rules.get('parts') or {}), set(), whose)
            self.assertEqual((rules['effects']['recipe'], rules['cloth']), (5, 2), whose)

    def test_circles_come_one_after_another(self):
        """Взрывы под героем: три круга по очереди и большой после них — одни и те же у Азинии и у её призрака в бою с Дрейвеном."""
        for whose, start in (('wifemonster', 'delayed_blast_01'), (('husbandmonster', 'wife'), 'summoned_delayed_blast_01')):
            seen, _flown = self.staged(whose, start)
            small = [(t, self.spot(p, t)) for name, t, p in seen if name == 'delayed_blast_01.ao']
            large = [(t, self.spot(p, t)) for name, t, p in seen if name == 'delayed_blast_01_large.ao']
            self.assertEqual((len(small), len(large)), (3, 1), whose)
            self.assertEqual(sorted(t for t, _p in small), [t for t, _p in small], whose)
            self.assertGreater(large[0][0], small[-1][0], whose)
            self.assertTrue(all(p[1] < -200 for _t, p in small + large), whose)                 # перед ней, а не под ней

    def test_wall_stands_and_runs(self):
        """«Пылающее копьё»: пять кусков огня встают вдоль удара, со вторым ударом каждый разъезжается надвое — на 543 в обе стороны."""
        seen, _flown = self.staged('husbandmonster', 'overhead_01')
        walls = [(t, p) for name, t, p in seen if name == 'ghostflame_wall.ao']
        stand, run = [x for x in walls if x[0] < 2], [x for x in walls if x[0] > 2]
        self.assertEqual((len(stand), len(run)), (10, 10))
        self.assertEqual(sorted({round(-self.spot(p, t)[1]) for t, p in stand}), [198, 398, 598, 798, 998])
        ends = sorted((round(self.spot(p, t + 0.55)[0]), round(-self.spot(p, t + 0.55)[1])) for t, p in run)
        self.assertEqual(ends, sorted((side, far) for side in (-543, 543) for far in (198, 398, 598, 798, 998)))
        arc = next((t, p) for name, t, p in seen if name == 'overheadCleave.ao')
        _at, turn = arc[1](arc[0])[:2]
        normal = G.quat_rows(np.array([turn]))[0].reshape(3, 3)[2]                                # ось круга, по которому идёт дуга
        self.assertLess(abs(normal[2]), 0.05)                                                      # лежит на боку: дуга идёт через голову
        self.assertGreater(abs(normal[0]), 0.95)                                                   # и вдоль удара, а не поперёк

    def test_balls_fly_from_him(self):
        """Шары взмаха: по одному на каждое событие proj, ровно по полу и прочь от него — и у призрака Дрейвена в бою с Азинией."""
        for whose, start in (('husbandmonster', 'cleave_01'), (('wifemonster', 'husband'), 'summoned_cleave_01')):
            _seen, flown = self.staged(whose, start)
            self.assertEqual(len(flown), 12, whose)
            for _t, p0, p1 in flown:
                way = (p1 - p0)[:2]
                self.assertGreater(np.dot(way, p0[:2]) / np.linalg.norm(way) / np.linalg.norm(p0[:2]), 0.999, whose)
                self.assertAlmostEqual(p1[2], p0[2], 3)

    def test_ghost_lamp_burns_a_part_of_the_loop(self):
        """Лампу над призраком сценарий включает событием light_on и гасит событием light_off — правило держит те же мгновения."""
        rules, _plan, body = self.all['husbandmonster', 'wife']
        when = {e.get('name'): float(e['time']) for e in body.events('summoned_delayed_blast_01')}
        line = rules['effects']['lamps'][0]['line']
        self.assertEqual(([part for _t, part in line]), [0, 1, 1, 0])
        self.assertAlmostEqual(line[0][0], when['light_on'], 2)
        self.assertAlmostEqual(line[2][0], when['light_off'], 2)


class NothingToDivideByTest(unittest.TestCase):
    """На ноль игра не делит, а отвечает нулём (recipe 5): маска камня меряет только высоту."""

    def ask(self, kind, recipe, **inputs):
        nodes, links = [(kind, 0, '', {})], []
        for i, (name, value) in enumerate(inputs.items()):
            node = 'ConstantFloat%s' % (len(value) if len(value) > 1 else '')
            nodes.append((node, i, '', {'parameters': [{'value': value if len(value) > 1 else value[0]}]}))
            links.append(((node, i, 'output'), (kind, 0, name, '')))
        got = answer(graph(nodes, links), (kind, 0, ''), lib=types.SimpleNamespace(skip=lambda *a: None, recipe=recipe))
        return (got['output'] if isinstance(got, dict) else got).a.ravel().tolist()

    def test_sides_without_size(self):
        got = self.ask('Divide3', 5, a=[30.0, -40.0, 120.0], b=[0.0, 0.0, 100.0])
        self.assertEqual([round(x, 3) for x in got], [0.0, 0.0, 1.2])
        self.assertGreater(self.ask('Divide3', 4, a=[30.0, -40.0, 120.0], b=[0.0, 0.0, 100.0])[0], 1e20)      # принятые петли сняты с огромным числом
        self.assertEqual(self.ask('Divide', 5, a=[3.0], b=[0.0]), [0.0])
        self.assertAlmostEqual(self.ask('Divide', 5, a=[3.0], b=[-2.0])[0], -1.5)

    def test_line_the_other_way_round(self):
        there, back = dict(point0=[0.0, 0.0], point1=[2.0, 1.0]), dict(point0=[2.0, 1.0], point1=[0.0, 0.0])
        self.assertAlmostEqual(self.ask('MakeLine2', 5, value=[1.0], **there)[0], 0.5)
        self.assertAlmostEqual(self.ask('MakeLine2', 4, value=[1.0], **back)[0], 0.5)
        self.assertGreater(self.ask('MakeLine2', 5, value=[1.0], **back)[0], 1e4)       # вторая точка левее первой: отвес


class OneOfTwoTest(unittest.TestCase):
    """Рисунок удара ставят и движение, и умение — виден один; порог пустых точек у AlphaTestNoGI свой."""

    def test_the_skill_draws_it(self):
        slam = {'type': 'AnimatedObjectEventType', 'time': 2.151, 'ao_type': 'Metadata/A/ground_impact.ao'}
        mine = [slam, dict(slam, time=1.2), dict(slam, ao_type='Metadata/A/dust.ao'), {'type': 'ParticleEffectEventType', 'time': 2.16, 'filename': 'x.pet'}]
        events = [{'name': 'contact', 'time': 2.161}, {'name': 'other', 'time': 1.2}]
        hit = {'event': 'contact', 'skill': 'GASlam', 'thing': None, 'land': ['metadata/a/ground_impact.ao']}
        self.assertEqual(F.doubles_of([hit], mine, events, 'slam_01', 4.0), {0})
        self.assertEqual(F.doubles_of([dict(hit, thing={'AOFiles': ['y.ao']})], mine, events, 'slam_01', 4.0), set())      # это снаряд: рисунок останется там, где он упадёт
        self.assertEqual(F.doubles_of([{'event': 'contact', 'rays': [1]}], mine, events, 'slam_01', 4.0), set())

    def test_threshold_of_nogi(self):
        lib = lambda n: types.SimpleNamespace(recipe=n)
        self.assertEqual([D.holes_of(lib(n), 'AlphaTestNoGI') for n in (1, 3, 4, 5)], [128, 128, 90, 128])
        self.assertEqual([D.holes_of(lib(n), 'AlphaTest') for n in (1, 3, 4, 5)], [128, 128, 90, 90])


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


class ThingInShellTest(unittest.TestCase):
    """Маяки Яманры: сценарий вешает на вещь в пути эффект-паки, сама она в полёте поворачивается, а свет вокруг неё гаснет у камеры игры."""

    ROOT = 'Metadata/Effects/Spells/monsters_effects/Act2_FOUR/PerennialKing/'
    shells, BEAMS, beams = RuleTest.shells, RuleTest.BEAMS, RuleTest.beams

    @classmethod
    def setUpClass(cls):
        try:
            cls.files = game_files.Files()
        except (OSError, KeyError, RuntimeError, SystemExit, StopIteration) as e:
            raise unittest.SkipTest('нет игры: %s' % e)

    def show(self):
        kit = F.Kit(self.files, lambda s: None)
        kit.lib.recipe = 5
        kit.lib.zone((0.5, 0.4, 0.3))
        return F.Show(kit)

    def test_eye_of_the_game(self):
        """CameraFade гасит слой по расстоянию до камеры: считается от камеры игры — той же прямой, 2075 единиц, — а не от камеры петли."""
        cam = D.Camera(LOOK, 1140.0)
        eye = G.eye_of_game(cam)
        self.assertAlmostEqual(float(np.linalg.norm(eye - cam.look)), 2075.0, places=3)
        np.testing.assert_allclose(G.unit((eye - cam.look)[None]), G.unit((cam.pos - cam.look)[None]), atol=1e-9)
        g = graph([('CameraPos', 0, '', {})])
        env = lambda: D.DrawEnv(None, cam)
        for path, recipe, want in (('Metadata/Effects/Graphs/General/CameraFade_Noise.fxgraph', 5, eye), ('Metadata/Effects/Graphs/General/CameraFade_Noise.fxgraph', 4, cam.pos), ('Metadata/Effects/Graphs/General/CameraDepthBias.fxgraph', 5, cam.pos)):
            g.path = path
            got = answer(g, ('CameraPos', 0, ''), env=env(), lib=types.SimpleNamespace(skip=lambda *a: None, recipe=recipe))
            np.testing.assert_allclose(next(iter(got.values())).a[0], want, rtol=1e-6)

    def test_what_a_pack_does_to_a_mesh(self):
        """Главный проход рисуется вместо сетки вещи, прочие — поверх; вид прохода, которого код не знает, — отказ."""
        text = {'a.epk': 'RenderPasses {\n"passes": [{"type": "Append", "is_main": true, "filename": "проступает.mat"}, {"type": "Standalone", "is_main": false, "filename": "жар.mat"}]\n}', 'b.epk': 'RenderPasses {\n"passes": [{"type": "Иной", "filename": "x.mat"}]\n}', 'c.epk': 'Particles {}'}
        files = types.SimpleNamespace(text=lambda p: text[p])
        self.assertEqual(F.clad_of(files, 'a.epk'), [('проступает.mat', True, True), ('жар.mat', False, False)])
        self.assertEqual(F.clad_of(files, 'c.epk'), [])
        self.assertRaises(KeyError, F.clad_of, files, 'b.epk')

    def test_packs_of_a_record(self):
        """packs: [[файл, с, по | null], …] — секунды от появления вещи."""
        self.assertEqual(F.packs_on([['x.epk', 0, 0.75], ['y.EPK', 1.5, None]]), [(0.0, 0.75, 'x.epk'), (1.5, None, 'y.EPK')])
        for bad in ([], [['x.epk', 0]], [['x.pet', 0, 1]], [['x.epk', 2, 1]], [['x.epk', -1, None]]):
            self.assertRaises(KeyError, F.packs_on, bad)
        g, ways = self.beams(), {'дорога': [[[0.0, 0.0, 0.0, 0.0], [1.0, 0.0, -100.0, 0.0]]]}
        self.assertEqual(F.shot_of(g, {'at': 0.0, 'misc': 'Искры', 'way': 'дорога', 'packs': [['x.epk', 0, None]]}, {}, ways, {})['packs'], [(0.0, None, 'x.epk')])
        self.assertRaises(KeyError, F.shot_of, g, {'at': 0.0, 'beam': 'Луч', 'from': 'a', 'to': 'b', 'long': 1.0, 'packs': [['x.epk', 0, None]]}, {}, ways, {'a': ['a'], 'b': ['b']})

    def test_leaning_way(self):
        """Узел пути из шести чисел называет поворот и наклон; между узлами они меняются ровно."""
        own = lambda *nodes: {'ways': {'путь': {'at': [list(nodes)], 'why': '…'}}}
        way = F.ways_of(own([0.0, 0.0, 0.0, 40.0, 0.0, 0.0], [1.0, 0.0, -100.0, 40.0, 90.0, 30.0]))['путь'][0]
        at = F.leant(way, 10.0)
        for t, turn, tilt in ((10.0, 0.0, 0.0), (10.5, 45.0, 15.0), (12.0, 90.0, 30.0)):
            np.testing.assert_allclose(at(t), F.stand(turn, tilt), atol=1e-9)
        np.testing.assert_allclose(F.leant(np.array([[0.0, 0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]]), 0.0, 30.0)(0.5), F.stand(30.0), atol=1e-9)
        for bad in (own([0.0, 0.0, 0.0, 40.0, 0.0], [1.0, 0.0, 0.0, 40.0, 0.0]), own([0.0, 0.0, 0.0, 40.0], [1.0, 0.0, 0.0, 40.0, 0.0, 0.0])):
            self.assertRaises(KeyError, F.ways_of, bad)

    def test_beacon_comes_out_of_nothing(self):
        """Маяк проступает: пока идёт пак появления, сетку рисует его материал, потом — свой; искры пака сыплются с костей маяка."""
        show, path = self.show(), 'Metadata/Monsters/PerennialKingStage2/PerennialKingBeacon.ao'
        th = show.kit.thing(path)
        still = lambda t: (np.zeros(3), (0.0, 0.0, 0.0, 1.0))
        show.play(path, still, 2.0, th.spans(until=3.0), packs=[(0.0, 0.75, self.ROOT + 'epk/beacon_base_fadein.epk')])
        bare = [w for k, _t, w in show.items if k == 'сетка' and 'поверх' not in getattr(w[0][0], 'name', '')]
        over = [w for k, _t, w in show.items if k == 'сетка' and 'поверх' in getattr(w[0][0], 'name', '')]
        self.assertTrue(bare and over)
        main = [m for _f, _j, m in F.clad_of(self.files, self.ROOT + 'epk/beacon_base_fadein.epk')]
        self.assertEqual([bare[0][1](t) is None for t in (2.3, 3.5)], [any(main), False])
        self.assertEqual([over[0][1](t) is None for t in (2.3, 3.5)], [False, True])


@unittest.skipUnless(D.Fast.get(), 'нет компилятора .NET 4 — считает numpy')
class FastTest(unittest.TestCase):
    """Машинный код считает то же, что numpy, до последнего бита: иначе у готовых петель сменились бы точки."""

    def setUp(self):
        self.dice = np.random.default_rng(7)

    def both(self, ask):
        fast = ask()
        with mock.patch.object(D.Fast, 'said', False):
            slow = ask()
        fast, slow = (x if isinstance(x, tuple) else (x,) for x in (fast, slow))
        self.assertEqual([x.dtype for x in fast], [x.dtype for x in slow])
        self.assertTrue(all(np.array_equal(a, b, equal_nan=True) for a, b in zip(fast, slow)))
        return fast

    def test_pictures(self):
        for shape in ((64, 128), (37, 50), (1, 8)):
            mips = [self.dice.random(shape + (4,)).astype(np.float32), self.dice.random((max(shape[0] // 2, 1), shape[1] // 2, 4)).astype(np.float32),
                    self.dice.random((1, 1, 4)).astype(np.float32)]
            for kind in (np.float32, np.float64):
                uv = (self.dice.random((600, 2)) * 7 - 3).astype(kind)
                uv[:6] = [[np.nan, 0], [np.inf, 1], [0, 0], [1, 1], [-1e-9, 1e7], [3e10, -5]]
                for edges in ((False, False), (True, False), (G.BARE, True), (False, G.BARE)):
                    for level in (0.0, 0.37, 99.0, self.dice.random(600) * 3, np.full(600, 0.01)):
                        with self.subTest(shape=shape, kind=kind.__name__, edges=edges, level=np.ndim(level) or level):
                            self.both(lambda: D.at_level(mips, uv, level, edges))

    def test_a_point_too_far_goes_to_numpy(self):
        mips = [np.ones((4, 4, 4), np.float32)]
        self.assertIsNone(D.Fast.get().sample(mips, np.array([[1e30, 0.5]]), 0.0, (False, False)))

    def test_triangles(self):
        for n in (1, 40, 300):
            xy = self.dice.random((n * 3, 2)) * 300 - 20
            got = self.both(lambda: D.raster(xy, np.arange(n * 3).reshape(-1, 3), 240))
            self.assertGreater(len(got[0]), 0)

    def test_many_points_by_parts(self):
        """Клеток больше, чем входит в одну часть памяти, — ответ тот же и в том же порядке."""
        xy, fill = self.dice.random((90, 2)) * 200, D.Fast.fill
        with mock.patch.object(D.Fast, 'fill', lambda self, *a: fill(self, *a, room=500)):
            self.both(lambda: D.raster(xy, np.arange(90).reshape(-1, 3), 200))

    def test_corners_and_steps(self):
        env, n = D.DrawEnv(None, None), 500
        env.corners = [self.dice.integers(0, 90, n) for _ in range(3)]
        env.weights = self.dice.random((n, 3)).astype(np.float32)
        for a in (self.dice.random((90, 4)), self.dice.random((90, 1)).astype(np.float32)):
            self.both(lambda: env.interpolate(a))
        i, j = np.arange(n - 1), np.arange(1, n)
        env.near, env.keen = ((i, j), (i, j)), 0.0
        for kind in (np.float32, np.float64):
            uv = self.dice.random((n, 2)).astype(kind)
            uv[3] = np.nan
            self.both(lambda: D.Fast.get().step(uv, i, j, np.array([64, 32], np.float32)) if D.Fast.said else
                      np.maximum(np.maximum(np.abs(uv[j, 0] - uv[i, 0]) * np.float32(64), np.abs(uv[j, 1] - uv[i, 1]) * np.float32(32)), 1e-3))


if __name__ == '__main__':
    unittest.main()
