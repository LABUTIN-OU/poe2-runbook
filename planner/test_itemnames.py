# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Название предмета читает одно место программы (gamedata.item_named, named_bases), а редактор спрашивает у него (item_reading,
POST /api/named). Пока страница разбирала названия сама, у вписанного руками «Boots» было 66 баз в редакторе и 12 — в программе,
у «Короткий меч (Shortsword): с огнём» — пять и одна.

Запуск: python -m unittest planner.test_itemnames"""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import basepick  # noqa: E402
import buildcheck  # noqa: E402
import buildplan  # noqa: E402
import gamedata  # noqa: E402
import granted  # noqa: E402
import places  # noqa: E402
import slotwear  # noqa: E402
import test_buildplan as tb  # noqa: E402

NOTES = ('%s: с огнём', '%s: с огнём (+20%%)', '%s (с огнём)', ' %s ')          # приписки автора к названию
STRANGE = ('любой', 'любое', 'жёлтый щит', 'мой меч', '', ' ', '(', ')', '()', ' (', ':', ': с огнём', '(с огнём)', None, 7, ['x'], {'x': 1})
FACTS = ('icon', 'twins', 'baseNames', 'spec', 'unique', 'uniqueNames', 'gone', 'family', 'forgeFrom', 'opens')


def load():
    cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
    if not cat or not cat.get('bases') or not cat.get('lang') or not cat.get('uniques') or not cat.get('hands'):
        raise unittest.SkipTest('каталог данных игры не собран')
    return cat


def names(recs):
    return {b['name'] for b in recs}


class NameTest(unittest.TestCase):
    """Чем названа цель-предмет: базой, группой игры, уникальным предметом, общим словом."""

    @classmethod
    def setUpClass(cls):
        cls.cat = load()
        cls.ru = cls.cat['lang']['ru']['bases']
        cls.takes = {pid: places.takes(cls.cat, pid) for pid in (*places.IDS, *places.OPTIONAL)}
        cls.groups = [(c, r) for c, rs in gamedata.base_groups(cls.cat)['rows'].items() for r in rs]

    def same(self, title, plain, cls, about=None):
        """Приписка и способ записи ничего не меняют: базы те же, что у названия без них."""
        got, want = (gamedata.named_bases(self.cat, t, [cls]) for t in (title, plain))
        self.assertEqual((got[0], names(got[1])), (want[0], names(want[1])), about or (title, plain))

    def test_a_base_is_a_base_however_it_is_written(self):
        """Каждая база игры: парой, одним английским, с припиской, строчными буквами — это она одна."""
        seen = {}
        for b in self.cat['bases'].values():
            if b.get('name') and 'demigods' not in b['tags']:
                seen.setdefault(b['name'], b['class'])
        self.assertGreater(len(seen), 1500)
        for n, (en, cls) in enumerate(seen.items()):
            pair = gamedata.pair(self.ru.get(en), en)
            written = [pair, pair.lower(), en, en.lower()] + [w % t for t in (en, pair) for w in NOTES]
            for title in written:
                self.assertEqual(gamedata.item_base(self.cat, title), en, title)
            if n % 40 == 0:
                for title in written:
                    exact, recs = gamedata.named_bases(self.cat, title, [cls])
                    self.assertEqual((exact, names(recs)), (True, {en}), title)

    def test_a_class_word_is_the_whole_class(self):
        """Слово класса на любом языке клиента — все базы класса: «Сапоги», «Boots», «Stiefel» — то же, что «Сапоги (Boots)». И код
        класса в скобке: так группу писала прежняя программа — «Гербовые щиты (CrestShield)»."""
        whole, seen = {c: r['name'] for c, r in self.groups if r['spec'] == c}, 0
        for lang, pack in self.cat['lang'].items():
            for word, cls in pack['classes'].items():
                if cls not in whole:
                    continue
                for title in [word, word.lower(), 'x (%s)' % cls] + [w % word for w in NOTES]:
                    self.assertEqual(gamedata.group_spec(self.cat, title), cls, (lang, title))
                self.same(word, whole[cls], cls, (lang, word))
                seen += 1
        self.assertGreater(seen, 200)
        # группа рода защиты — обеими половинами своего названия
        for cls, r in self.groups:
            for half in gamedata.title_names(r['name']):
                for title in [half] + [w % half for w in NOTES] + [r['name'] + ': жёлтый']:
                    self.assertEqual(gamedata.group_spec(self.cat, title), r['spec'], title)

    def test_a_general_word_is_every_base_with_it(self):
        """Слова из названий нескольких баз — любая из них: так план и называет «какой-нибудь короткий меч»."""
        for title, cls in (('Короткий меч', 'One Hand Sword'), ('Ростовой щит', 'TowerShield'), ('скипетр', 'Sceptre')):
            word = title.lower()
            exact, recs = gamedata.named_bases(self.cat, title, [cls])
            want = {b['name'] for b in self.cat['bases'].values() if b['class'] == cls and word in (self.ru.get(b['name']) or '').lower()}
            self.assertFalse(exact)
            self.assertGreater(len(recs), 1)
            self.assertLessEqual(names(recs), want, title)
            for w in NOTES[:3]:
                self.same(w % title, title, cls)
        for title in STRANGE:
            self.assertEqual(gamedata.named_bases(self.cat, title, ['Boots']), (False, []), title)
            self.assertEqual((gamedata.item_named(self.cat, title), gamedata.item_reading(self.cat, title, ['Boots'])), ((None, None), {}), title)
            self.assertEqual((gamedata.item_named(None, title), gamedata.item_reading(None, title)), ((None, None), {}), title)

    def test_a_unique_is_itself(self):
        """Уникальный предмет: имя на любом языке клиента и пара, с припиской и без неё."""
        seen, common = 0, set()
        every = '\n'.join(x.lower() for pack in self.cat['lang'].values() for x in pack['bases'].values())
        for pack in self.cat['lang'].values():
            for local, en in (pack.get('uniques') or {}).items():       # русский, английский и тайский клиенты зовут их по-английски
                own = gamedata.unique_named(self.cat, local)
                if own is None or own[0] not in ([en] if isinstance(en, str) else en):
                    continue        # чего нет в карточках уникальных, и одно имя двух предметов в двух языках
                for title in ['%s (%s)' % (local, own[0]), '%s (%s): x' % (local.lower(), own[0])] + [w % local for w in NOTES]:
                    self.assertEqual((gamedata.unique_named(self.cat, title) or [None])[0], own[0], title)
                seen += 1
                if local.lower() not in every and seen % 40:
                    continue
                low = gamedata.unique_named(self.cat, local.lower())
                if low is None:
                    common.add(local)
                    self.assertTrue(gamedata.family(self.cat, local.lower()), local)
                else:
                    self.assertEqual(low[0], own[0], local)
        self.assertGreater(seen, 3000)
        # имя, которое есть и в названиях баз, строчными — слово этих баз: «защитник» — «Почтенный защитник», а не щит «Защитник»
        self.assertIn('Защитник', common)
        self.assertLess(len(common), 40)
        self.assertEqual([names(gamedata.named_bases(self.cat, t, ['Targe'])[1]) for t in ('защитник', 'защитник: синий', 'Защитник')],
                         [{'Venerable Defender'}, {'Venerable Defender'}, set()])

    def test_the_editor_reads_its_rows_the_same_way(self):
        """Выбранной строке списка страница верит сама (admin.html, listSaid): база — эта база, группа — столько баз, сколько в ней
        сказано, уникальный — он. Программа понимает каждую строку так же, в каждом месте."""
        rows, groups = buildplan.class_bases(self.cat), gamedata.base_groups(self.cat)['rows']
        uniques, seen = {r['name'] for rs in buildplan.class_uniques(self.cat).values() for r in rs}, 0
        for pid, take in self.takes.items():
            read = lambda t: gamedata.item_reading(self.cat, t, take)                                          # noqa: E731
            for cls in take:
                for r in rows.get(cls) or ():
                    self.assertEqual(read(r['name']), {'base': gamedata.english(r['name']) or r['name']}, (pid, r['name']))
                    seen += 1
                for r in groups.get(cls) or ():
                    got = read(r['name'])
                    self.assertEqual((got.get('n'), got.get('group')), (r['n'], True), (pid, r['name']))
            for t in uniques if pid in ('weapon', 'boots') else ():
                self.assertEqual(read(t), {'unique': gamedata.english(t) or t}, (pid, t))
        self.assertGreater(seen, 2000)

    def test_what_the_editor_is_told(self):
        """Число баз — сколько их разных у программы; класс и род названы, когда они у всех этих баз одни."""
        for title, pid in (('Короткий меч', 'weapon'), ('Короткий меч: с огнём', 'weapon'), ('Boots', 'boots'), ('шлемы', 'helmet'),
                           ('Шлемы · Энергощит', 'helmet'), ('меч', 'weapon'), ('щит', 'offhand'), ('перчатки', 'gloves')):
            take = self.takes[pid]
            exact, recs = gamedata.named_bases(self.cat, title, take)
            got, kinds = gamedata.item_reading(self.cat, title, take), {places._kind(b) for b in recs}
            classes = {b['class'] for b in recs}
            self.assertFalse(exact)
            self.assertEqual(got, dict({'n': len(names(recs))}, **({'group': True} if gamedata.group_spec(self.cat, title) else {}),
                                       **({'cls': classes.pop()} if len(classes) == 1 else {}),
                                       **({'kind': kinds.pop()} if 'cls' in got and len(kinds) == 1 and None not in kinds else {})), title)
            self.assertGreater(got['n'], 1)
        # вещь другого места — не из этого слота
        self.assertEqual(gamedata.item_reading(self.cat, 'Короткий меч (Shortsword)', self.takes['helmet']), {})

    def test_defence_of_every_base_has_a_name(self):
        """Карточка предмета говорит защиту базы словами: у рода есть название, а у «str_dex_int_armour», которого в выборе этапа нет, — защиты
        самой базы (guard). Кода игры («str_dex_int_armour») на странице не бывает: ни у строки списка, ни у вписанного названия."""
        named = {c['id']: {k['id'] for k in c['kinds']} for c in buildplan.item_classes(self.cat)}
        rows, bare = [r for rs in buildplan.class_bases(self.cat).values() for r in rs], {}
        for r in rows:
            cls, kind = gamedata.spec_parts(r['gear'])
            self.assertEqual('guard' in r, kind is not None and kind not in named[cls], r)
            if 'guard' in r:
                bare[gamedata.english(r['name'])] = r['guard']
        self.assertEqual({k: bare[k] for k in ('Grand Visage', 'Grasping Mail', 'Garment', "Runefather's Grasping Mail")},
                         {'Grand Visage': ['armour', 'evasion', 'es'], 'Grasping Mail': ['armour', 'evasion', 'es'], 'Garment': [],
                          "Runefather's Grasping Mail": []})
        # названо одним русским словом: базы те же — и защита та же
        for title, pid, want in (('Великолепный лик', 'helmet', ['armour', 'evasion', 'es']), ("Цепкая кольчуга Рунного отца", 'body', []),
                                 ('Полные латы', 'body', None), ('Шлемы · Энергощит', 'helmet', None)):
            got = gamedata.item_reading(self.cat, title, self.takes[pid])
            self.assertIn('kind', got, title)
            self.assertEqual(got.get('guard'), want, title)

    def test_the_facts_of_the_game_do_not_hang_on_a_note(self):
        """Всё, что программа знает о предмете плана, от приписки не зависит: уровень зоны, рисунок, требования, умение предмета, из
        чего куют и слова проверки плана."""
        sceptre = next(b['name'] for b in self.cat['bases'].values() if b['class'] == 'Sceptre' and b.get('grants') and b['name'] in self.ru
                       and (b.get('level') or 1) > 1 and basepick.rank(b) == 0)
        high = next(b['name'] for b in self.cat['bases'].values() if b['class'] == 'Boots' and (b.get('level') or 1) > 40 and b['name'] in self.ru
                    and (b.get('req') or {}).get('str') and basepick.rank(b) == 0 and not basepick.made(b))
        forged = next(b['name'] for b in self.cat['bases'].values() if b['class'] == 'Boots' and basepick.made(b) and basepick.real(b) and b['name'] in self.ru
                      and (basepick.plain(self.cat, b).get('level') or 1) > 20)
        steps = [{'id': 'a', 'zone': 'G1_1', 'name': 'Берег'}, {'id': 'b', 'zone': 'G1_4', 'name': 'Дальше'}]
        giver = granted._skills_by_key(gamedata.fact_index(self.cat))
        for en, cls in ((sceptre, 'Sceptre'), (high, 'Boots'), (forged, 'Boots'), ('Boots', 'Boots')):
            plain = gamedata.pair(self.ru.get(en), en) if en != 'Boots' else 'Сапоги (Boots)'
            slot, seen = {'id': 's', 'name': 'Место', 'classes': [cls]}, []
            for title in (plain, plain + ': жёлтый', en, en + ' (жёлтый)', en.lower()):
                raw = gamedata.with_facts(self.cat, {'steps': steps, 'slots': [slot], 'goals': [{'id': 'g', 'slot': 's', 'title': title, 'need': 'b'}]})
                g = raw['goals'][0]
                said = [str(f['text']) for f in buildcheck.game_findings(self.cat, raw)]
                gives = granted._sure(self.cat, giver, g, slot, {})
                seen.append(({k: g.get(k) for k in FACTS}, attrneed.base_need(self.cat, title, [cls]), said, gives))
            for k, x in enumerate(seen[1:], 1):
                self.assertEqual(x, seen[0], (plain, k))
            self.assertEqual('opens' in g, en != 'Boots')
            self.assertEqual(bool(seen[0][3]), en == sceptre, en)


class ServerTest(unittest.TestCase):
    """Редактор спрашивает программу о названиях, пока их печатают (POST /api/named)."""

    def setUp(self):
        import server
        import test_treeplan
        load()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        build = json.loads(tb.GOALS_BUILD)
        build['goals'] += [{'id': 'w-hand', 'slot': 'weapon', 'title': 'Короткий меч (Shortsword): с огнём', 'need': 'maps'},
                           {'id': 'w-any', 'slot': 'weapon', 'title': 'мой меч', 'need': 'maps'}]
        (root / 'Client.txt').write_text(test_treeplan.LOG, encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps({'version': 2, 'route': 'route.json', 'build': 'build.json'}), encoding='utf-8')
        (root / 'route.json').write_text(json.dumps(tb.GOALS_ROUTE, ensure_ascii=False), encoding='utf-8')
        (root / 'build.json').write_text(json.dumps(build, ensure_ascii=False), encoding='utf-8')
        self.files = root / 'Client.txt', root / 'plan.json', root / 'runs'
        self.app = app = server.App(*self.files, backup_dir=root / 'backup')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), BaseHTTPRequestHandler)
        self.port = httpd.server_port
        httpd.RequestHandlerClass = server.make_handler(app, self.port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

    def ask(self, body, raw=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        try:
            c.request('POST', '/api/named', body=raw if raw is not None else json.dumps(body),
                      headers={'Host': '127.0.0.1:%d' % self.port, 'Content-Type': 'application/json'})
            r = c.getresponse()
            return r.status, json.loads(r.read().decode('utf-8'))
        finally:
            c.close()

    def test_the_program_answers_what_it_understands(self):
        cat, asked = self.app.base_catalog, [['weapon', 'Короткий меч (Shortsword): с огнём'], ['weapon', 'Короткий меч'], ['boots', 'Boots'],
                                             ['boots', 'сапоги'], ['boots', 'Короткий меч'], ['helmet', 'мой шлем'], ['boots', '']]
        code, got = self.ask({'ask': asked})
        self.assertEqual((code, got['named']), (200, [gamedata.item_reading(cat, t, places.takes(cat, s)) for s, t in asked]))
        self.assertEqual((got['named'][0], got['named'][2], got['named'][4:]), ({'base': 'Shortsword'}, got['named'][3], [{}, {}, {}]))
        # о предметах плана страница узнаёт вместе с планом — то же самое
        with self.app.cond:
            said = {(s, t): r for s, t, r in self.app.build_view()['named']}
        self.assertEqual((said['weapon', asked[0][1]], said['weapon', 'мой меч']), ({'base': 'Shortsword'}, {}))
        self.assertEqual({k: self.ask({'ask': [list(k)]})[1]['named'][0] for k in said}, said)

    def test_the_off_hand_with_giants_blood(self):
        """Узел взят на странице, а план ещё не записан: страница называет исключения рук (on), и двуручный меч во второй руке —
        предмет игры; без них — как прежде."""
        ask = [['offhand', 'Двуручные мечи (Two Hand Sword)'], ['boots', 'Boots']]
        said = [self.ask(dict({'ask': ask}, **more))[1]['named'] for more in ({}, {'on': []}, {'on': ['giants-blood']}, {'on': ['нет такого']})]
        self.assertEqual(said[0][0], {})
        self.assertEqual((said[1], said[3]), (said[0], said[0]))
        self.assertTrue(said[2][0].get('group'))
        self.assertEqual(said[2][1], said[0][1])
        for on in ('giants-blood', [7], {}, 1):
            self.assertEqual(self.ask({'ask': ask, 'on': on}), (400, {'ok': False}), on)

    def test_the_answer_does_not_wait_for_the_check(self):
        """Проверка плана держит общий замок сотни миллисекунд — дольше, чем печатают слово: ответ о названии его не ждёт."""
        got = []
        with self.app.cond:
            t = threading.Thread(target=lambda: got.append(self.ask({'ask': [['boots', 'Boots: жёлтые']]})), daemon=True)
            t.start()
            t.join(15)
            self.assertEqual([(code, x['named'][0].get('group')) for code, x in got], [(200, True)])

    def test_everything_is_ready_before_the_first_question(self):
        """Каталог в это время копирует другой поток (itemstats.with_stats): ответ не добавляет ему разделов — нужное собрано при
        запуске программы."""
        import server
        app = server.App(*self.files, backup_dir=self.files[0].parent / 'backup')          # план не прочитан: он и сам каталог наполняет
        cat = app.base_catalog
        shape = lambda: (set(cat), {lang: set(pack) for lang, pack in cat['lang'].items()})                    # noqa: E731
        was = shape()
        got = app.item_readings([[pid, t] for pid in ('weapon', 'boots', 'charms') for t in (
            'Stiefel: x', 'короткий меч', 'защитник', 'Пепел (Ashrend)', 'мой меч')])
        self.assertEqual((len(got), shape()), (15, was))

    def test_a_strange_question(self):
        """Чего страница не спрашивает: отказ — без ошибки программы, а места, которого нет в игре, — пустой ответ."""
        for body in ({}, {'ask': None}, {'ask': 'boots'}, {'ask': ['boots', 'x']}, {'ask': [['boots']]}, {'ask': [['boots', 7]]}, {'ask': [['boots', 'x', 'y']]},
                     {'ask': [{'slot': 'boots', 'title': 'x'}]}, {'ask': [[['boots'], 'x']]}, {'ask': [None]}):
            self.assertEqual(self.ask(body), (400, {'ok': False}), body)
        self.assertEqual(self.ask(None, raw='[1]')[0], 400)
        self.assertEqual(self.ask({'ask': []}), (200, {'named': []}))
        long = 'щ' * 20000
        self.assertEqual(self.ask({'ask': [['nowhere', 'Boots'], ['', 'Boots'], ['boots', long], ['boots', '<b>Boots</b>'], ['boots', '\x00']]}),
                         (200, {'named': [{}] * 5}))


class WornTest(unittest.TestCase):
    """Предмет в руках отвечает вписанному руками названию — тем же базам, что насчитал редактор."""

    def test_the_items_that_answer(self):
        cat = load()
        for title, cls in (('Boots', 'Boots'), ('Сапоги: жёлтые', 'Boots'), ('Stiefel', 'Boots'), ('Shortsword: с огнём', 'One Hand Sword'),
                           ('Короткий меч: с огнём', 'One Hand Sword')):
            goal = gamedata.with_facts(cat, {'slots': [{'id': 's', 'classes': [cls]}], 'goals': [{'id': 'g', 'slot': 's', 'title': title}]})['goals'][0]
            n = gamedata.item_reading(cat, title, [cls]).get('n', 1)
            for lang in ('ru', 'en', 'de'):
                pack = cat['lang'].get(lang, {}).get('bases') or {}
                fit = {b['name'] for b in cat['bases'].values() if b['class'] == cls and basepick.real(b) and not basepick.made(b)
                       and slotwear.fits(goal, {'base': pack.get(b['name'], b['name']), 'base_en': b['name'], 'cls_id': cls, 'tags': b['tags'], 'lang': lang})}
                self.assertEqual(len(fit), n, (title, lang))


if __name__ == '__main__':
    unittest.main()
