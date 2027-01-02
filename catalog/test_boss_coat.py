# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Материалы тела (boss_coat) и поворот камеры связки (boss_clips.yaw_of): без игры и без Blender."""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss_clips as bc  # noqa: E402
import boss_coat as C  # noqa: E402


def graph(name, **pars):
    return {'parent': 'Metadata/Materials/%s.fxgraph' % name,
            'custom_parameters': [{'name': k, 'parameters': [{'path': v} if isinstance(v, str) else {'value': v}]} for k, v in pars.items()]}


def flat(rgba, side=4):
    return Image.fromarray(np.tile(np.array(rgba, np.uint8), (side, side, 1)))


class Law(unittest.TestCase):
    def test_metal(self):
        """Металл — из SpecularMask_TEX или Metal_TEX; альфа нормалей — шероховатость, а с UsesGloss — блеск."""
        a = C.law_of({'graphinstances': [graph('MetalRoughBN', Metal_TEX='m.dds', NormalGlossAO_TEX='n.dds')]})
        self.assertEqual((a['kind'], a['metal'], a['normal'], a['flip'], a['edge']), ('metal', 'm.dds', 'n.dds', False, C.FLAT))
        b = C.law_of({'graphinstances': [graph('MetalRough', SpecularMask_TEX='s.dds', NormalGlossAO_TEX='n.dds', UsesGloss=True)]})
        self.assertEqual((b['metal'], b['flip']), ('s.dds', True))
        np.testing.assert_allclose([C.rough_of(np.array(0.25), a), C.rough_of(np.array(0.25), b)], [0.25, 0.75])

    def test_metal_in_the_colour(self):
        """SpecGlossSpecMask: металл — альфа самой цветной картинки (золото Яманры выходило жёлтой краской), альфа нормалей — блеск, с UsesRoughness —
        шероховатость."""
        a, b = (C.law_of({'graphinstances': [graph(name, AlbedoSpecMask_TEX='c.dds', NormalGlossAO_TEX='n.dds', **own)]})
                for name, own in (('SpecGlossSpecMaskOpaqueBN', {}), ('SpecGlossSpecMaskOpaque', {'UsesRoughness': True})))
        self.assertEqual((a['kind'], a['metal'], a['channel'], a['normal'], a['flip'], b['flip']), ('metal', 'c.dds', 3, 'n.dds', True, False))

    def test_plain_gloss_tint_edge(self):
        """Обычная поверхность: альфа — блеск, с UseRoughness — шероховатость; множители и свой порог берутся из следующих графов."""
        own = [graph('DielectricSpecGlossBN', NormalGlossAO_TEX='n.dds', UseRoughness=True), graph('Utility/TWEAK_Gloss', Gloss_MULT1=0.5),
               graph('Utility/TWEAK_Albedo', Albedo_MULT1=0.5, Albedo_MULT3=[1.0, 0.5, 2.0]), graph('AlphaTestOperation', Threshold=0.05)]
        a = C.law_of({'graphinstances': own})
        self.assertEqual((a['kind'], a['flip'], a['gloss'], a['tint'], a['edge']), ('plain', False, 0.5, [0.5, 0.25, 1.0], 0.05))
        np.testing.assert_allclose(C.rough_of(np.array(0.4), a), 0.7)
        self.assertTrue(C.law_of({'graphinstances': [graph('DielectricSpecGloss', NormalGlossAO_TEX='n.dds')]})['flip'])

    def test_hair(self):
        """Волосы: свой цвет блика и две шероховатости — вдоль и поперёк пряди."""
        a = C.law_of({'graphinstances': [graph('AnisotropicSpecGloss', NormalAOGloss_TEX='n.dds', SpecularColour_TEX='s.dds', RoughnessTangent_MULT1=0.8)]})
        self.assertEqual((a['kind'], a['spec'], a['rough']), ('hair', 's.dds', [0.8, 0.25, 1.0, 1.0]))
        np.testing.assert_allclose(C.rough_of(np.array(1.0), a), (0.8 * 0.25) ** 0.5)


class Dress(unittest.TestCase):
    def dress(self, mats, pics, cutout, im=None, coat=1):
        rd = types.SimpleNamespace(_mat=lambda m: mats)
        rec = types.SimpleNamespace(image=lambda p: pics[p])
        folder = Path(tempfile.mkdtemp())
        got, own = C.dress(rd, rec, 'x.mat', im or flat([128, 128, 128, 40]), cutout, folder, 3, coat)
        return got, own, folder

    def test_maps(self):
        """Файлы карт: красный — шероховатость, зелёный — металл; рельеф — со знаком y, как у Blender; у вырезанной части — порог."""
        pics = {'m.dds': flat([255, 0, 0, 255], 2), 'n.dds': flat([255, 128, 90, 51])}
        got, own, folder = self.dress({'graphinstances': [graph('MetalRough', Metal_TEX='m.dds', NormalGlossAO_TEX='n.dds')]}, pics, True)
        self.assertEqual(own, {'edge': round(C.FLAT, 4), 'kind': 'metal', 'normal': 'tex3-n.png', 'rm': 'tex3-rm.png'})
        self.assertEqual(np.asarray(Image.open(folder / 'tex3-rm.png'))[0, 0].tolist(), [51, 255, 0])
        self.assertEqual(np.asarray(Image.open(folder / 'tex3-n.png')).shape, (4, 4, 3))
        self.assertEqual(np.asarray(got)[0, 0].tolist(), [128, 128, 128, 40])

    def test_folds_are_dark(self):
        """shade: синий канал карты нормалей гасит цвет складок в стольких долях; непрозрачность та же. Правило записано или уже разобрано — одно и то же, а
        чужой материал поправку цвета не получает."""
        pics = {'c.dds': flat([0, 0, 0, 64]), 'n.dds': flat([128, 128, 51, 0])}
        mats = {'graphinstances': [graph('SpecGlossSpecMaskOpaque', AlbedoSpecMask_TEX='c.dds', NormalGlossAO_TEX='n.dds')]}
        for coat, want in ((1, 100), ({'shade': 1.0}, 20), ({'shade': {'times': 0.5, 'why': 'запись'}}, 60), ({'tint': [{'material': 'y.mat', 'times': [2, 2, 2], 'why': 'не он'}]}, 100)):
            got, _own, folder = self.dress(mats, pics, False, flat([100, 100, 100, 77]), coat)
            self.assertEqual(np.asarray(got)[0, 0].tolist(), [want] * 3 + [77], coat)
        self.assertEqual(np.asarray(Image.open(folder / 'tex3-rm.png'))[0, 0].tolist(), [255, 64, 0])      # металл — из альфы цвета
        self.assertEqual([C.told(x) for x in (1, {'m.mat': [1, 2, 3], 'shade': 0.5}, {'tint': [{'material': 'm.mat', 'times': [1, 2, 3], 'why': 'w'}]})],
                         [({}, 0.0), ({'m.mat': [1, 2, 3]}, 0.5), ({'m.mat': [1, 2, 3]}, 0.0)])

    def test_unknown(self):
        """Материал, чьих узлов мы не знаем: ни карт, ни порога у сплошной части — вид прежний; картинки нет в игре — тоже не отказ."""
        self.assertEqual(self.dress({'graphinstances': [graph('Whatever')]}, {}, False)[1], {})
        own = self.dress({'graphinstances': [graph('DielectricSpecGloss', NormalGlossAO_TEX='gone.dds')]}, {}, False)[1]
        self.assertEqual(own, {'kind': 'plain', 'rm': 'tex3-rm.png'})

    def test_tint(self):
        """TWEAK_Albedo умножает цвет в линейном свете, непрозрачность не трогает."""
        got = self.dress({'graphinstances': [graph('TWEAK_Albedo', Albedo_MULT1=0.25)]}, {}, False, flat([255, 255, 255, 77]))[0]
        self.assertEqual(np.asarray(got)[0, 0].tolist(), [137, 137, 137, 77])


class Yaw(unittest.TestCase):
    def test_cell_is_kept(self):
        """Клетка пола по правилу — та же, хотя удары ушли в другой план; помощнику её даёт босс, а свою камеру form называет числами."""
        self.assertEqual(bc.cell_of({'cell': {'size': 584, 'why': 'с ней сняты остальные'}}), 584.0)
        for bad in ({'size': 0, 'why': '…'}, {'size': 5}, {'size': 5, 'why': '…', 'x': 1}):
            with self.assertRaises(bc.Refused): bc.cell_of({'cell': bad})
        body = np.random.default_rng(3).uniform(-80, 80, (600, 3)) + [0, 0, 90]
        with mock.patch.object(bc, 'ref_poses', lambda *a, **k: [body, body]), mock.patch.object(bc, 'zones_of', lambda *a: []):
            free, held = (bc.camera_for({'share': 100, **more}, None, ['поза']) for more in ({}, {'cell': 584.0}))
            self.assertEqual((held['size'], held['dist'], held['look']), (584.0, free['dist'], free['look'])); self.assertNotEqual(free['size'], 584.0)
            other = bc.camera_for({'share': 100, 'look': [1.0, 2.0, 3.0], 'away': 900.0}, None, ['поза'], held)
        self.assertEqual((other['size'], other['dist'], other['look']), (584.0, 900.0, [1.0, 2.0, 3.0]))
        own = {'monster': 'Metadata/A', 'form': True, 'hits': {'x': {}}, 'look': [1, 2, 3, 900]}
        self.assertEqual(bc.helper_rules({'helpers': {'far': own}}, 'far')['look'], [1, 2, 3, 900])
        with self.assertRaises(bc.Refused): bc.helper_rules({'helpers': {'far': {k: v for k, v in own.items() if k != 'form'}}}, 'far')

    def test_rule(self):
        self.assertEqual(bc.yaw_of({'yaw': {'turn': 250, 'why': 'зверь длинный'}}), 250.0)
        for bad in ({'turn': 250}, {'turn': 400, 'why': 'x'}, {'turn': 250, 'why': ''}, {'turn': 250, 'why': 'x', 'more': 1}):
            with self.assertRaises(bc.Refused): bc.yaw_of({'yaw': bad})

    def test_camera(self):
        """Камера с поворотом: тело длиной вдоль взгляда занимает в кадре больше места, чем с морды; пятно и подъём считают по нему же."""
        body = np.random.default_rng(1).uniform([-60, -230, 0], [60, 230, 200], (4000, 3))
        wide = {}
        for turn in (200.0, 250.0):
            cam = dict(bc.fit_camera([body, body], yaw=turn, share=100, near=3000.0), yaw=turn)
            back, fwd, right, _up = bc.camera_axes(bc.PITCH, turn)
            d = body - np.array(cam['look']) - back * cam['dist']
            x = (d @ right) / (d @ fwd) / bc.HALF
            wide[turn] = x.max() - x.min()
            self.assertIsNone(bc.climb_of(np.stack([body, body]), np.zeros((2, 3)), False, cam))
        self.assertGreater(wide[250.0], 1.5 * wide[200.0])


class Lag(unittest.TestCase):
    """Камера, которая догоняет босса (boss_clips.lag_of, lagged)."""

    def test_rule(self):
        got = bc.lag_of({'lag': {'seconds': 1, 'at': {'dash_01': 0.6}, 'why': 'прыжок не читался'}})
        self.assertEqual(got, {'': 1.0, 'dash_01': 0.6})
        plan = {'lag': got}
        self.assertEqual([bc.lag_in(plan, {'seq': [[c, []]]}) for c in ('leap_01', 'dash_01')], [1.0, 0.6])
        self.assertIsNone(bc.lag_in({}, {'seq': [['leap_01', []]]}))
        for bad in ({'seconds': 1}, {'seconds': 9, 'why': 'x'}, {'seconds': 1, 'why': 'x', 'more': 2}, {'seconds': 1, 'at': {'a': 0}, 'why': 'x'}):
            with self.assertRaises(bc.Refused): bc.lag_of({'lag': bad})

    def test_path(self):
        """Стоит — камера на месте; прыжок — тело сперва отстаёт от середины кадра, потом уходит вперёд; круг за кругом камера едет без скачка."""
        root = np.zeros((36, 3)); self.assertEqual(np.abs(bc.lagged(root, 1.0)).max(), 0.0)
        root[:, 1] = np.clip(np.arange(36) - 14, 0, 10) * 40.0
        eye = bc.lagged(root, 1.0); off = (root - eye)[:, 1]
        self.assertLess(off.min(), -40); self.assertGreater(off.max(), 40); self.assertLess(off.argmin(), off.argmax())
        step = np.diff(np.concatenate([eye[:, 1], [eye[0, 1] + 400.0]]))
        self.assertGreaterEqual(step.min(), -1e-6); self.assertLess(np.abs(np.diff(step)).max(), 6.0)


class TwoShots(unittest.TestCase):
    def test_same_body(self):
        """Одно тело двумя планами: можно, если оба — второе тело босса и удары у них разные; иначе отказ, как прежде."""
        form = lambda *keys: {'monster': 'M', 'form': True, 'hits': {k: {'clips': ['c'], 'why': 'x'} for k in keys}}
        def cast(a, b):
            game = types.SimpleNamespace(calc={'p': {'attacks': [], 'others': []}})
            keep = bc.helper_rules; bc.helper_rules = lambda rules, who: rules['helpers'][who]
            try: return bc.cast_of(game, ['p'], {'helpers': {'near': a, 'far': b}, 'hits': {}})
            finally: bc.helper_rules = keep
        cast(form('leap'), form('slam'))
        for a, b in ((form('leap'), form('leap')), (form('leap'), dict(form('slam'), form=False))):
            with self.assertRaises(bc.Refused): cast(a, b)


if __name__ == '__main__':
    unittest.main()
