# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Слот класса, род базы которого план не называет, — все роды баз этого класса; у посоха и жезла род — стихия.

Правило игры: что бывает на вещи, решают метки её базы и веса появления свойств. У посохов и жезлов есть метки
стихии (no_fire_spell_mods, no_chaos_spell_mods…): на огненном посохе (Ashen Staff) уровней камней чар хаоса не
бывает, на «Раздирающем посохе» (Rending Staff) — бывают, до +5. У скипетра базы различает физическое умение, у
самострела — пушка.

Программа: gamedata.kind_tags — метки, которыми базы класса различаются в весах появления свойств (кроме рода брони и
вида самоцвета); gamedata.tag_sets — по набору меток на каждое их сочетание. Раньше слот «Посох» брал метки первого
посоха данных (огненного): уровней камней чар хаоса, истощения и разложения на нём будто не бывало, лучшим уровнем
камней было «+4 к уровню всех камней умений чар». Их слова 2026-12-19: «поправь как программа видит посох на слоте».
Запуск: python -m unittest planner.test_kindtags"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gamedata  # noqa: E402
import herostats  # noqa: E402
import slotstats  # noqa: E402

ROOT = Path(HERE).parent
REAL = ROOT / 'catalog' / 'data'
OLD = '0.5.5.10'
WEAPONS = ('Staff', 'Wand', 'Sceptre', 'Crossbow')
OWN = [{'id': 'own_gem_level', 'name': 'Уровень камней', 'lines': ['chaos_spell_skill_gem_level_+', 'spell_skill_gem_level_+']},
       {'id': 'own_wither', 'name': 'Истощение', 'lines': ['withered_magnitude_+%']},
       {'id': 'own_decay', 'name': 'Разложение', 'lines': ['decay_inflicted_+%']}]


def load_version(version):
    """Каталог версии version из catalog/data (а не той, что названа в current.txt)."""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / 'current.txt').write_text(str((REAL / version).resolve()), encoding='utf-8')
        return gamedata.load(tmp)


def dropping(cat, cls):
    """Базы класса, на которых свойства бывают: падают обычным предметом или особым путём (у каталога без признака — все)."""
    return [b for b in cat['bases'].values() if b['class'] == cls and b.get('drop', 'n') in ('n', 'r')]


@unittest.skipUnless((REAL / 'current.txt').is_file(), 'каталог данных игры не собран')
class KindTagsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(str(REAL))
        cls.old = load_version(OLD) if (REAL / OLD / 'meta.json').is_file() else None

    def worlds(self):
        return [c for c in (self.cat, self.old) if c is not None]

    def test_slot_misses_nothing_a_real_base_can_roll(self):
        """Что бывает хоть на одной базе класса, бывает и на слоте этого класса без рода: по каждому семейству свойств
        ступеней на слоте не меньше, чем на любой падающей базе. На обеих версиях игры."""
        for cat in self.worlds():
            fams = list(cat['mods'].values())
            for cls in WEAPONS + ('Gloves', 'Helmet', 'Focus'):
                sets = gamedata.tag_sets(cat, cls)
                slot = [max(len(gamedata.tiers(fam, ts)) for ts in sets) for fam in fams] if sets else None
                for b in dropping(cat, cls):
                    for i, fam in enumerate(fams):
                        n = len(gamedata.tiers(fam, b['tags']))
                        if n:
                            self.assertGreaterEqual(slot[i], n, (cat['version'], cls, b['name'], fam.get('mods', [{}])[0].get('id')))

    def test_kinds_are_what_bases_differ_by(self):
        """Род посоха и жезла — метки стихии; у шлема, перчаток, фокуса и самоцветов своих меток рода нет: их род —
        метки брони и вида самоцвета, как было."""
        for cat in self.worlds():
            for cls in ('Staff', 'Wand'):
                kinds = gamedata.kind_tags(cat, cls)
                self.assertTrue({'no_chaos_spell_mods', 'no_fire_spell_mods'} <= kinds, (cat['version'], cls, kinds))
                self.assertGreater(len(gamedata.tag_sets(cat, cls)), 1, (cat['version'], cls))
            for cls in ('Helmet', 'Gloves', 'Focus', 'Jewel'):
                self.assertEqual(gamedata.kind_tags(cat, cls), frozenset(), (cat['version'], cls))

    def test_their_staff_slot(self):
        """Их случай (1.0): слот «Посох» несёт уровни камней чар хаоса до +5 (на «Раздирающем посохе»), истощение и
        разложение; редактор показывает эти строки игры как бывающие на посохе."""
        cat, _ = gamedata.with_stats(self.cat, OWN, [s['id'] for s in OWN])
        car = slotstats.carriers(cat, [('weapon', None, 'Staff')])
        best = {a['type']: a['steps'][-1][1:] for a in car['own_gem_level']['weapon']['affix']}
        chaos = [v for t, v in best.items() if 'Chaos' in t]
        self.assertTrue(chaos and max(v[-1] for v in chaos) >= 5, best)
        self.assertIn('weapon', car['own_wither'])
        self.assertIn('weapon', car['own_decay'])
        lines = herostats.spec_lines(self.cat, 'Staff')
        for key in ('chaos_spell_skill_gem_level_+', 'withered_magnitude_+%', 'decay_inflicted_+%'):
            self.assertIn(key, lines)


if __name__ == '__main__':
    unittest.main()
