# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Ткань петель в движении (catalog/boss_sway.py): полоса и цепь из точек, без файлов игры.

Запуск: python -X utf8 -m unittest catalog.test_boss_sway"""
import math
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boss_model  # noqa: E402
import boss_sway as S  # noqa: E402

FPS = 30


def strip(links=6, step=10.0, way=(1.0, 0.0, 0.0), high=-200.0):
    """Полоса в две нитки: links звеньев по step, закреплена началом на высоте high (вверх — меньше нуля)."""
    way = np.asarray(way, float)
    side = np.array([0.0, 6.0, 0.0])
    pos = np.concatenate([[k * step * way, k * step * way + side] for k in range(links + 1)]) + [0.0, 0.0, high]
    tri = np.array([t for k in range(links) for t in ([2 * k, 2 * k + 1, 2 * k + 2], [2 * k + 1, 2 * k + 3, 2 * k + 2])])
    return {'pos': pos, 'tri': tri, 'pins': [0, 1]}


def still(cloth, frames=45):
    return np.array([cloth['pos']] * frames)


def spin(cloth, frames=30, turns=1):
    """Полосу крутят вокруг отвесной оси: turns оборотов за круг."""
    out = []
    for k in range(frames):
        a = 2 * math.pi * turns * k / frames
        out.append(cloth['pos'] @ np.array([[math.cos(a), math.sin(a), 0], [-math.sin(a), math.cos(a), 0], [0, 0, 1.0]]))
    return np.array(out)


class WeaveTest(unittest.TestCase):
    def test_paths_from_the_pins(self):
        w = S.Weave(strip(3))
        self.assertEqual(w.free.tolist(), [False, False] + [True] * 6)
        self.assertEqual(np.round(w.path[[2, 4, 6]]).tolist(), [10, 20, 30])
        self.assertEqual(w.root[6], 0)
        self.assertTrue(len(w.far))                    # пары через общую сторону есть: полоса не складывается вдвое

    def test_what_no_pin_holds_stays_with_the_animation(self):
        cloth = strip(3)
        cloth['pins'] = []
        self.assertFalse(S.Weave(cloth).free.any())
        goals = still(cloth, 12)
        np.testing.assert_array_equal(S.sway(cloth, goals, np.zeros(3), [], {}, FPS), goals)


class SwayTest(unittest.TestCase):
    def test_strip_hangs_from_its_pin(self):
        """Полоса, которую поза держит вбок, повисает: конец под креплением, длина прежняя."""
        cloth = strip()
        x = S.sway(cloth, still(cloth), np.zeros(3), [], {'normal_viscosity_multiplier': 0.3}, FPS)
        end = x[-1][12] - x[-1][0]
        self.assertGreater(end[2], 55)                 # вниз — плюс
        self.assertLess(np.linalg.norm(end[:2]), 12)
        self.assertLess(np.linalg.norm(end), 63)

    def test_room_around_the_animated_place(self):
        """enclosure_radius — единицы, enclosure_angle — поворот вокруг крепления: дальше точка от своего места не уходит."""
        cloth = strip()
        for told, most in (({'enclosure_radius': 5.0, 'enclosure_angle': 0.0}, lambda path: 5.0),
                           ({'enclosure_angle': 0.8}, lambda path: 2 * math.sin(0.4) * path),
                           ({'enclosure_radius': 5.0, 'enclosure_angle': 0.8}, lambda path: 5.0 + 2 * math.sin(0.4) * path)):
            x = S.sway(cloth, still(cloth), np.zeros(3), [], told, FPS)
            w = S.Weave(cloth)
            off = np.linalg.norm(x - cloth['pos'], axis=2)
            for k in np.flatnonzero(w.free):
                self.assertLessEqual(off[:, k].max(), most(w.path[k]) + 0.01, (told, k))
            self.assertGreater(off[:, 12].max(), 0.9 * most(w.path[12]))       # и до края своего простора доходит

    def test_links_keep_their_length(self):
        """Нить не растягивается и в развороте: полоса на вращении длиннее себя не бывает."""
        cloth = strip()
        w = S.Weave(cloth)
        x = S.sway(cloth, spin(cloth, turns=2), np.zeros(3), [], {'normal_viscosity_multiplier': 0.05}, FPS)
        long = np.linalg.norm(x[:, w.sides[:, 0]] - x[:, w.sides[:, 1]], axis=2) / w.size
        self.assertLess(long.max(), 1.15)

    def test_spin_lifts_the_strip(self):
        """В развороте полосу относит наружу и назад, а не держит доской: чем быстрее, тем выше конец."""
        cloth = strip()
        low = [S.sway(cloth, spin(cloth, turns=t), np.zeros(3), [], {'normal_viscosity_multiplier': 0.05}, FPS)[:, 12, 2].mean() + 200 for t in (1, 3)]
        self.assertLess(low[1], low[0] - 5)

    def test_body_and_floor_stop_it(self):
        """Под креплением — тело: повисшая полоса лежит на нём снаружи, а вещь без столкновений проходит насквозь; пол держит обе."""
        cloth = strip(high=-40.0)
        ball = (np.array([-4.0, -40.0, -15.0]), 12.0, np.array([-4.0, 40.0, -15.0]), 12.0)
        w = S.Weave(cloth)
        for told, inside in (({}, False), ({'enable_collisions': 0.0}, True)):
            x = S.sway(cloth, still(cloth), np.zeros(3), [[ball]] * 45, told, FPS)[:, w.free]
            self.assertLessEqual(x[..., 2].max(), -S.SKIN + 1e-6)              # пол — ноль, вверх — минус
            self.assertEqual(np.hypot(x[..., 0] + 4.0, x[..., 2] + 15.0).min() < 11.0, inside)

    def test_stiff_cloth_does_not_fold(self):
        """Закон 2: полоса, которой жёсткость на изгиб дана, провисает меньше, чем без неё, а в пределах bend_allowed_angle жёсткость
        не держит ничего; закон 1 её не знает — принятые петли прежние."""
        cloth = dict(strip(3), pins=[0, 1, 2, 3])                              # первая клетка держится целиком: дальше — балка
        told = lambda stiff, slack=0.0: {'normal_viscosity_multiplier': 0.3, 'bend_stiffness': stiff, 'bend_allowed_angle': slack}
        low = lambda *a, law=2: S.sway(cloth, still(cloth), np.zeros(3), [], told(*a), FPS, law=law)[20, -1, 2]
        soft = low(0.0)
        self.assertLess(low(5000.0), soft - 10.0)                             # вверх — меньше
        self.assertAlmostEqual(low(5000.0, math.pi), soft, 6)
        self.assertEqual(low(5000.0, law=1), low(0.0, law=1))

    def test_folds_to_the_animated_shape(self):
        """bend_to_animation: полоса распрямляется к той форме, которую ей даёт анимация, а не к позе сборки: щупальца Яманры, собранные прямыми, стоят над ней
        кольцом. Без него жёсткая полоса тянет назад, к прямой."""
        cloth = strip()
        way, turn = cloth['pos'][12] - cloth['pos'][0], cloth['pos'][:, 0] / cloth['pos'][12, 0] * 1.6                       # дуга в 1,6 радиана той же длины
        bow = cloth['pos'][0] + np.outer(np.sin(turn) / 1.6, way) - np.outer((1 - np.cos(turn)) / 1.6 * 60.0, [0.0, 0.0, 1.0]) + cloth['pos'] * [0.0, 1.0, 0.0]
        goals = np.repeat(bow[None], 60, axis=0)
        told = {'animation_force_factor': 20.0, 'animation_velocity_factor': 5.0, 'bend_stiffness': 4000.0, 'gravity': 0.001}
        off = [np.linalg.norm(S.sway(cloth, goals, np.zeros(3), [], dict(told, **own), FPS, law=2)[-1] - bow, axis=1).max() for own in ({}, {'bend_to_animation': True})]
        self.assertLess(off[1], 0.05 * off[0])

    def test_straighten_has_no_push_of_its_own(self):
        """Распрямляется к углу позы сборки, а не к ровному; общий толчок — ноль: ткань себя не тащит."""
        cloth = {'pos': np.array([[0, 0, 0], [10, 0, 0], [5, 8, 3], [5, -6, 0]], float), 'tri': np.array([[0, 1, 2], [1, 0, 3]]), 'pins': [0]}
        w = S.Weave(cloth)
        np.testing.assert_allclose(S.straighten(cloth['pos'], w, 0.0), 0.0, atol=1e-9)
        x = cloth['pos'].copy()
        x[2, 2] -= 5.0
        d = S.straighten(x, w, 0.0)
        np.testing.assert_allclose(d.sum(0), 0.0, atol=1e-9)
        bent = lambda y: abs(S.angle(y, w.hinge)[0][0] - w.fold[0])
        self.assertLess(bent(x + d * 0.2), 0.7 * bent(x))

    def test_cloth_goes_below_the_floor_with_the_body(self):
        """Босс уходит под пол: по закону 2 ткань уходит за ним, по закону 1 остаётся на полу."""
        cloth = strip(high=-30.0)
        goals = still(cloth, 40)
        goals[15:35, :, 2] += 200.0
        told = {'enclosure_radius': 20.0}
        for law, sinks in ((1, False), (2, True)):
            x = S.sway(cloth, goals, np.zeros(3), [], told, FPS, law=law)
            self.assertEqual(x[30, 4:, 2].min() > 100.0, sinks)
            self.assertLessEqual(x[8, :, 2].max(), -S.SKIN + 1e-6)

    def test_loop_has_no_seam(self):
        """Последний кадр переходит в первый так же плавно, как любой в следующий, — и когда босс за круг ушёл вперёд."""
        cloth = strip()
        travel = np.array([0.0, -300.0, 0.0])
        goals = spin(cloth, 30) + np.arange(30)[:, None, None] / 30 * travel
        x = S.sway(cloth, goals, travel, [], {'normal_viscosity_multiplier': 0.1}, FPS)
        step = np.linalg.norm(np.diff(np.concatenate([x, x[:1] + travel]), axis=0), axis=2).max(1)
        self.assertLess(step[-1], 1.3 * step[:-1].max())

    def test_quiet_animation_leaves_it_quiet(self):
        """Поза стоит — ткань, повиснув, не дрожит."""
        cloth = strip()
        told = {'normal_viscosity_multiplier': 0.3, 'tangent_viscosity_multiplier': 0.1, 'enclosure_angle': 0.8}
        x = S.sway(cloth, still(cloth, 60), np.zeros(3), [], told, FPS)
        self.assertLess(np.abs(np.diff(x[-15:-S.SEAM], axis=0)).max(), 0.5)


class DrapeTest(unittest.TestCase):
    def record(self, cloth):
        """Запись вещи, у которой каждая точка ткани и вершина сидит на своей кости."""
        n = len(cloth['pos'])
        cloth = dict(cloth, bones=np.zeros((n, 4), int), weights=np.tile([1.0, 0, 0, 0], (n, 1)))
        bind = [np.eye(4)]
        mesh = {'pos': cloth['pos'], 'bones': cloth['bones'], 'weights': cloth['weights']}
        sk = {'parents': [-1], 'bones': [{'name': 'arm'}]}
        return {'key': ('a.ao', 'a.sm'), 'cloth': cloth, 'sk': sk, 'mesh': mesh, 'bind': bind, 'pose': [np.eye(4)], 'up': None, 'balls': [], 'told': {}}

    def test_vertices_without_cloth_bones_stay(self):
        """Двигаются только вершины на физических костях (phys_…): остальные там, где их ставит поза."""
        r = self.record(strip(2))
        out = S.drape([r] * 12, np.zeros((12, 3)), np.zeros(3), FPS)
        self.assertEqual(len(out), 12)
        np.testing.assert_allclose(out[5], r['mesh']['pos'], atol=1e-9)

    def test_law_comes_with_the_thing(self):
        """Закон ткани едет в записи вещи (Reader.law); без него — первый."""
        seen = []
        with mock.patch.object(S, 'sway', lambda cloth, goals, *a, law=1, **k: seen.append(law) or goals):
            for r in (self.record(strip(2)), dict(self.record(strip(2)), law=2)):
                S.drape([r] * 3, np.zeros((3, 3)), np.zeros(3), FPS)
        self.assertEqual(seen, [1, 2])

    def test_same_things_in_every_frame(self):
        a, b = {'key': 1}, {'key': 2}
        self.assertTrue(S.same([[a, b], [a, b]]))
        self.assertFalse(S.same([[a, b], [a]]))
        self.assertFalse(S.same([[], []]))
        self.assertFalse(S.same([]))


class BetweenTest(unittest.TestCase):
    def test_smooth_and_beyond_the_lap(self):
        rows = np.arange(6)[:, None, None] * np.ones((1, 2, 3))
        lap = np.array([6.0, 6.0, 6.0])
        for at in (0.0, 2.5, 5.5, 7.25):
            np.testing.assert_allclose(S.between(rows, lap, at), np.full((2, 3), at), atol=1e-9)

    def test_model_is_shared(self):
        self.assertIs(S.boss_model, boss_model)


if __name__ == '__main__':
    unittest.main()
