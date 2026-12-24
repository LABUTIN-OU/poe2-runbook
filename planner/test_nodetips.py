# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Подсказка узла на картах «Игры» — строки игры на языке страницы. До 23.12.2026 у каждого узла атласа вместо них стояло
«[object Object]»: запись узла атласа — {text: строки, opts: варианты}, а страница ждала сами строки, как у узла дерева. И
английская страница брала строки атласа из общего файла, а он русский.

Страница и программа настоящие, Chrome без окна (test_page_ready.Pages); подсказки сверяются с файлами данных игры.

Запуск: python -m unittest planner.test_nodetips
"""
import json
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hostile  # noqa: E402
import i18n  # noqa: E402
import test_page_ready as pages  # noqa: E402

# карта атласа целиком — кнопками самой страницы: «весь план», потом «−» до самого мелкого масштаба
WHOLE = """(async () => {
  const press = async k => { document.querySelector('.tmap[data-kind="atlas"] [data-map="' + k + '"]').click(); await __calm(0); };
  await press('fit');
  for (let i = 0; i < 12; i++) await press('out');
})"""
TIPS = """(() => {
  const tips = kind => Array.from(document.querySelectorAll('.tmap[data-kind="' + kind + '"] .mn > title'), t => t.textContent);
  return {text: document.body.innerText, atlas: tips('atlas'), tree: tips('tree')};
})()"""


def static(name):
    """Файл данных игры — тот, что программа отдаёт странице."""
    return json.loads((pages.hp.HERE / 'static' / name).read_text(encoding='utf-8'))


class NodeTipsTest(pages.Pages):
    @classmethod
    def setUpClass(cls):
        plan = hostile.base()
        choice = next(nid for nid, x in static('atlasstats.ru.json').items() if x.get('opts'))
        plan[1]['atlas']['phases'][0]['nodes'] = [{'id': choice, 'name': 'Узел с выбором', 'opt': 2}]
        with mock.patch.object(hostile, 'base', lambda: plan):
            super().setUpClass()
        # герой дошёл до карт: раньше карты атласа на «Игре» нет
        now = time.strftime('%Y/%m/%d %H:%M:%S')
        with open(cls.out / 'logs' / 'Client.txt', 'a', encoding='utf-8') as log:
            log.write(now + ' 1 a [DEBUG Client 1] Generating level 65 area "G_Endgame_Town" with seed 1\n'
                      + now + ' 1 a [INFO Client 1] [SCENE] Set Source [Убежище]\n')
        with cls.app.cond:
            cls.app.poll_log()

    def tips(self, lang):
        """Подсказки карт «Игры» на языке lang: {atlas: у каждого узла атласа, tree: у видных узлов дерева героя}."""
        script = self.tab.call('Page.addScriptToEvaluateOnNewDocument',
                               source="try { localStorage.setItem('lang', '%s'); } catch (e) {}" % lang)
        try:
            self.door.close()
            res, late = self.look(pages.hp, 'play', '/', 'play', wait=300, actions=WHOLE, collect=TIPS)     # занятая машина рисует дольше
        finally:
            self.tab.call('Page.removeScriptToEvaluateOnNewDocument', identifier=script['identifier'])
        self.assertFalse(late)
        return res

    def test_node_tells_the_lines_of_the_game(self):
        """Под названием узла — его строки, а у узла с выбором ещё «на выбор:» и каждый вариант под своим номером: им же план
        называет вариант («вариант 2»). У английского — свой файл строк, как у всех языков."""
        nodes = static('atlas.json')['nodes']
        for lang in ('ru', 'en'):
            with self.subTest(lang):
                tips, said = self.tips(lang), static('atlasstats.%s.json' % lang)
                choice = i18n.page(lang)['texts'].get('на выбор:', 'на выбор:')
                self.assertEqual(len(tips['atlas']), len(nodes))        # нарисован весь атлас, узлы — в порядке файла
                wrong = {}
                for (nid, *_), tip in zip(nodes, tips['atlas']):
                    rec = said.get(nid) or {'text': []}                 # у корня дерева атласа строк нет
                    opts = rec.get('opts') or []
                    want = rec['text'] + [choice] * bool(opts) + ['%d) %s' % x for x in enumerate(opts, 1)]
                    got = tip.split('\n')
                    if got[len(got) - len(want):] != want or '[object' in tip:
                        wrong[nid] = tip
                self.assertEqual(wrong, {}, len(wrong))
                # у узла дерева героя запись — сами строки
                lines = {'\n'.join(x) for x in static('treestats.json' if lang == 'en' else 'treestats.%s.json' % lang).values()}
                told = [tip for tip in tips['tree'] if tip.partition('\n')[2] in lines]
                self.assertGreater(len(told), len(tips['tree']) // 2)


if __name__ == '__main__':
    unittest.main()
