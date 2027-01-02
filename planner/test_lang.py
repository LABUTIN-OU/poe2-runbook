# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка слоя языка (planner/i18n.py, planner/lang/*.json).

Что проверяется:
  * у каждого текста программы есть перевод на каждом языке — и лишних переводов нет: ключи файла языка
    совпадают с ключами, которыми пользуется код (tr('…') в Python, T('…') на страницах);
  * ни один текст не остался в стороне: каждый литерал с кириллицей в коде либо обёрнут вызовом перевода,
    либо назван в planner/lang/raw.json — «это не текст программы» (разбор лога и текста предмета по языку
    клиента, служебные скрипты);
  * перевод подставляется так же, как русский текст: те же %s, %d и {0}, столько форм числа, сколько у языка;
  * название из игры на каждом языке: по-русски «Гремящий скипетр (Rattling Sceptre)», по-английски —
    «Rattling Sceptre»;
  * русский язык — язык кода: для него данные страницы не меняются вовсе.

Запуск: python -X utf8 -m unittest planner.test_lang"""
import copy
import io
import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import i18n  # noqa: E402
import langscan  # noqa: E402
from i18n import tr  # noqa: E402

PAGES = ('index.html', 'admin.html')
# общие части страниц (их ставит в страницу сервер, server.page_body): тексты в их коде — такие же тексты страниц
CODE = PAGES + ('pick.html',)
# модули без текстов программы: сам слой языка и его проверка; проверочные инструменты (враждебные планы, язык страниц, копии
# предметов — их данные и отчёт; в программу они не входят)
SKIP = ('i18n.py', 'langscan.py', 'hostile.py', 'hostile_pages.py', 'lang_pages.py', 'edit_pages.py', 'itemtext.py',
        'insertwhere.py', 'catalyst.py')         # имена монстров и мест — словами клиента на каждом языке


def modules():
    return sorted(p for p in HERE.glob('*.py') if not p.name.startswith('test_') and p.name not in SKIP)


def read(path):
    with io.open(path, encoding='utf-8-sig', newline='') as f:
        return f.read()


def code_keys():
    """Ключи перевода, которыми пользуется код: {ключ: где встречен}."""
    keys = {}
    for path in modules():
        for lit in langscan.py_literals(read(path)):
            if lit['call'] and not lit['doc']:
                keys.setdefault(lit['text'], path.name)
    for name in CODE:
        html = read(HERE / 'static' / name)
        a, b = langscan.script_span(html)
        for key in langscan.js_keys(html, a, b):
            if langscan.CYR.search(key):
                keys.setdefault(key, name)
        for m in langscan.markup_texts(html):
            keys.setdefault(m['text'], name)
    return keys


def raw_list():
    return json.loads(read(i18n.LANG_DIR / 'raw.json'))


class KeysTest(unittest.TestCase):
    def test_languages_listed(self):
        """Языки берутся из файлов перевода: английский — по умолчанию и первым, русский — язык кода."""
        langs = i18n.languages()
        self.assertEqual([x['code'] for x in langs][:2], ['en', 'ru'])
        self.assertEqual({x['code']: x['name'] for x in langs}['ru'], 'Русский')
        self.assertEqual((i18n.DEFAULT, i18n.SOURCE), ('en', 'ru'))
        self.assertEqual(i18n.pick('en'), 'en')
        self.assertEqual(i18n.pick('ru'), 'ru')
        self.assertEqual(i18n.pick('xx'), 'en')            # незнакомый язык — язык по умолчанию
        self.assertEqual(i18n.pick('../ru'), 'en')         # имя файла из запроса не собирается

    def test_every_key_has_every_language(self):
        """У каждого текста программы есть перевод на каждом языке, и лишних переводов нет."""
        keys = code_keys()
        self.assertGreater(len(keys), 1000)
        for lang in i18n.languages():
            if lang['code'] == i18n.SOURCE:
                continue
            texts = i18n.table(lang['code'])['texts']
            missing = sorted(k for k in keys if k not in texts)
            extra = sorted(k for k in texts if k not in keys)
            self.assertEqual(missing, [], '%s: нет перевода (первый — из %s)' % (lang['code'], keys.get(missing[0]) if missing else ''))
            self.assertEqual(extra, [], '%s: перевод есть, а в коде такого текста нет' % lang['code'])
            self.assertFalse([k for k, v in texts.items() if not isinstance(v, str) or not v.strip()], 'пустой перевод')

    def test_a_phrase_without_a_russian_letter_is_a_text_too(self):
        """Вид «{0}: {1}» собирает причину ответа F2 из двух текстов. Перевода у него не было, русских букв в нём нет, и проверка его не видела: на всех
        языках, кроме русского, причина «ПОЗЖЕ» выходила по-русски (01.01.2027, перед публикацией)."""
        self.assertIn('{0}: {1}', code_keys())
        said = tr('{0}: {1}').format(tr('надеть пока нельзя'), tr('лучше надетого'))
        for lang in i18n.languages():
            if lang['code'] != i18n.SOURCE:
                self.assertNotRegex(str(i18n.to(said, lang['code'])), '[А-Яа-яЁё]', lang['code'])

    def test_source_language_has_no_table(self):
        """Русский — язык кода: его текст и есть ключ, своего словаря у него нет."""
        ru = i18n.table('ru')
        self.assertEqual((ru['texts'], ru['plan']), ({}, {}))
        self.assertEqual(i18n.page('ru')['texts'], {})

    def test_plan_words_same_in_every_language(self):
        """Слова из файлов плана («любой», название слота) переведены на каждом языке одним и тем же набором."""
        sets = {x['code']: set(i18n.table(x['code'])['plan']) for x in i18n.languages() if x['code'] != i18n.SOURCE}
        self.assertTrue(sets['en'])
        for code, words in sets.items():
            self.assertEqual(words, sets['en'], code)

    def test_nothing_left_unwrapped(self):
        """Каждый литерал с кириллицей в коде — текст программы (обёрнут) или назван в raw.json."""
        raw = raw_list()
        for path in modules():
            allowed = set(raw.get(path.name) or ())
            left = [(lit['line'], lit['text']) for lit in langscan.py_literals(read(path))
                    if not lit['doc'] and not lit['call'] and lit['text'] not in allowed]
            self.assertEqual(left, [], '%s: текст не обёрнут tr() и не назван в raw.json' % path.name)
        for name in CODE:
            html = read(HERE / 'static' / name)
            a, b = langscan.script_span(html)
            allowed = set(raw.get(name) or ())
            left = [(html.count('\n', 0, p['start']) + 1, p['text']) for p in langscan.js_pieces(html, a, b)
                    if not p['call'] and not p['key'] and p['text'] not in allowed]
            self.assertEqual(left, [], '%s: текст не обёрнут T() и не назван в raw.json' % name)

    def test_raw_list_has_no_stale_entries(self):
        """В raw.json нет записей о тексте, которого в файле уже нет."""
        for name, texts in raw_list().items():
            path = HERE / name if name.endswith('.py') else HERE / 'static' / name
            src = read(path)
            if name.endswith('.py'):
                have = {lit['text'] for lit in langscan.py_literals(src)}
            else:
                a, b = langscan.script_span(src)
                have = {p['text'] for p in langscan.js_pieces(src, a, b)}
            self.assertEqual([t for t in texts if t not in have], [], name)

    def test_static_markup_is_translated_at_start(self):
        """Текст в неизменной разметке страницы помечен data-t: его переводит запуск страницы."""
        for name in CODE:
            html = read(HERE / 'static' / name)
            for m in langscan.markup_texts(html):
                tag = html[html.rfind('<', 0, m['start']):m['start']]
                self.assertIn('data-t', tag, '%s: «%s»' % (name, m['text']))


class ShapeTest(unittest.TestCase):
    def test_translation_takes_the_same_values(self):
        """Перевод подставляет то же, что русский текст: %s и %d — в том же порядке, {0} — тот же набор."""
        for lang in i18n.languages():
            if lang['code'] == i18n.SOURCE:
                continue
            for key, text in i18n.table(lang['code'])['texts'].items():
                if '|' in i18n.bare(key) and '%' not in key and '{' not in key:
                    continue
                want, got = i18n.shape(i18n.bare(key)), i18n.shape(text)
                if not want[0] and '%%' not in key:
                    # у текста нет подстановок вида %s: знак процента в переводе — просто текст («12% des …»)
                    got = ([], got[1])
                self.assertEqual(got, want, '%s: %r -> %r' % (lang['code'], key, text))

    def test_plural_forms(self):
        """Ключ с формами числа: в коде три русские формы, в переводе — столько, сколько у правила языка."""
        keys = [k for k in code_keys() if '|' in i18n.bare(k)]
        self.assertTrue(keys)
        for key in keys:
            self.assertEqual(len(i18n.bare(key).split('|')), 3, key)
        for lang in i18n.languages():
            tab = i18n.table(lang['code'])
            self.assertIn(tab.get('plural'), i18n.PLURALS, lang['code'])
            if lang['code'] == i18n.SOURCE:
                continue
            for key in keys:
                self.assertEqual(len(tab['texts'][key].split('|')), i18n.PLURALS[tab['plural']][0], '%s: %r' % (lang['code'], key))

    def test_plural_rules(self):
        ru = lambda n: str(i18n.plural(n, 'шаг|шага|шагов'))      # noqa: E731
        self.assertEqual([ru(n) for n in (1, 2, 5, 11, 21, 22, 25, 111)],
                         ['шаг', 'шага', 'шагов', 'шагов', 'шаг', 'шага', 'шагов', 'шагов'])
        en = lambda n: i18n.to(i18n.plural(n, 'шаг|шага|шагов'), 'en')      # noqa: E731
        self.assertEqual([en(n) for n in (0, 1, 2, 11, 21)], ['steps', 'step', 'steps', 'steps', 'steps'])

    def test_pages_know_the_same_plural_rules(self):
        """Правила числа в коде страниц — те же, что у программы."""
        for name in PAGES:
            html = read(HERE / 'static' / name)
            block = html[html.index('const PLURALS = {'):html.index('// Форма слова для числа')]
            self.assertEqual(set(re.findall(r'^  (\w+):', block, re.M)), set(i18n.PLURALS), name)

    def test_translations_are_safe_in_markup(self):
        """Перевод вставляется в разметку и в подсказки (title="…"): знаков разметки в нём нет."""
        for lang in i18n.languages():
            tab = i18n.table(lang['code'])
            for key, text in list(tab['texts'].items()) + list(tab['plan'].items()):
                self.assertFalse(set('<>"') & set(text) - set(i18n.bare(key)), '%s: %r -> %r' % (lang['code'], key, text))

    def test_patterns_compile(self):
        for lang in i18n.languages():
            tab = i18n.table(lang['code'])
            for rx, tmpl in tab.get('patterns') or []:
                groups = re.compile(rx).groups
                self.assertEqual(sorted(set(i18n._FIELD.findall(tmpl))), [str(n) for n in range(groups)], '%s: %s' % (lang['code'], rx))


class QuotesTest(unittest.TestCase):
    """Название в кавычках внутри переведённого текста («… sur l'emplacement « Амулет »…») страница редактора находит сама
    (showName) и показывает на своём языке: программа прислала его таким, как оно записано в плане."""

    @staticmethod
    def tables():
        return [(x['code'], i18n.table(x['code'])) for x in i18n.languages() if x['code'] != i18n.SOURCE]

    def reader(self):
        """Чем showName находит название в кавычках — выражение из кода страницы."""
        found = re.findall(r'\.replace\(/(.+)/g, \(all, a, inner, b\) =>', read(HERE / 'static' / 'admin.html'))
        self.assertEqual(len(found), 1, 'admin.html: место, где ищется название в кавычках, не найдено')
        return re.compile(found[0])

    def test_page_finds_a_name_between_any_quotes(self):
        """Кавычки любого языка, пробел между кавычкой и названием — любой или никакого: название найдено без пробелов, а
        кавычки с пробелами остаются как были."""
        rx = self.reader()
        for code, tab in self.tables():
            a, b = tab['quotes']
            for gap in ('', ' ', '\u00a0', '\u202f'):
                text = 'x ' + a + gap + 'Вторая рука' + gap + b + ' y'
                self.assertEqual([m.groups() for m in rx.finditer(text)], [(a + gap, 'Вторая рука', gap + b)], repr(text))
            for name in ('Щ', 'Вторая\u00a0рука'):        # одна буква; пробел внутри названия — его собственный
                self.assertEqual([m.group(2) for m in rx.finditer(a + name + b)], [name], code)
            # между кавычками одни пробелы — названия нет: искать его внутри ряда пробелов — долгий перебор
            self.assertEqual([m.group() for m in rx.finditer(a + ' ' * 40 + b)], [], code)

    def test_page_finds_a_name_in_every_text(self):
        """Каждый текст каждого языка, у которого внутри кавычек стоит подставленное название: страница его находит.
        22.12.2026: во французском файле у 42 текстов пробел у кавычек был обычным, страница ждала неразрывный, и название
        оставалось русским — «ce qui existe sur l'emplacement « Амулет »…»."""
        rx, name = self.reader(), 'Амулет'
        for code, tab in self.tables():
            a, b = tab['quotes']
            place = re.compile(re.escape(a) + r'\s*(?:%s|\{\d\})\s*' + re.escape(b))
            seen, lost = 0, []
            for key, text in tab['texts'].items():
                for m in place.finditer(text):
                    seen += 1
                    shown = re.sub(r'%s|\{\d\}', name, m.group())
                    if [x.group(2) for x in rx.finditer(shown)] != [name]:
                        lost.append(key)
            self.assertGreater(seen, 100, code)
            self.assertEqual(lost, [], '%s: название в кавычках останется русским' % code)

    def test_space_at_the_quotes_is_one_in_a_language(self):
        """Между кавычкой и словом у языка всегда одно и то же: по-французски — неразрывный пробел, у остальных — ничего.
        Обычный пробел в этом месте оставляет кавычку одну в конце строки."""
        for code, tab in self.tables():
            a, b = tab['quotes']
            gaps = {}
            for key, text in list(tab['texts'].items()) + list(tab['plan'].items()):
                for m in re.finditer('%s(\\s*)|(\\s*)%s' % (re.escape(a), re.escape(b)), text):
                    gaps.setdefault(m.group(1) if m.group(2) is None else m.group(2), []).append(key)
            rule = max(gaps, key=lambda g: len(gaps[g]))
            self.assertEqual(i18n.page(code)['quoteGap'], rule, code)      # его же страница ставит в строках, которые собирает из частей (Q)
            self.assertNotIn(' ', rule, code)
            self.assertEqual({g: keys for g, keys in gaps.items() if g != rule}, {}, '%s: у кавычек другой пробел' % code)


    def test_pages_put_the_space_at_the_quotes(self):
        """Строка, собранная из частей («' + название + '»): внутри кавычек встаёт пробел языка, а где он уже стоит — второго нет.
        Выражения взяты из кода обеих страниц."""
        gap = i18n.page('fr')['quoteGap']
        self.assertEqual(gap, '\u00a0')
        for name in PAGES:
            found = re.findall(r"I18N\.quoteGap \? String\(s\)\.replace\(/(.+?)/g, '«' \+ I18N\.quoteGap\)\.replace\(/(.+?)/g, I18N\.quoteGap \+ '»'\)",
                               read(HERE / 'static' / name))
            self.assertEqual(len(found), 1, name)
            put = lambda s: re.sub(found[0][1], gap + '»', re.sub(found[0][0], '«' + gap, s))       # noqa: E731
            want = 'Niveau de «%sPeau%s» · «%sCuir%s»' % ((gap,) * 4)
            for s in ('Niveau de «Peau» · «Cuir»', 'Niveau de «%sPeau» · «Cuir%s»' % (gap, gap), want):
                self.assertEqual(put(s), want, name)
            self.assertEqual(put(put(want)), want, name)


class RewardOptionTest(unittest.TestCase):
    """Вариант награды с выбором назван в справочнике строкой свойства игры по-русски; на языке страницы его присылает
    программа (landmarks.describe, here), а страница показывает его в любой строке, где он стоит (showName)."""

    def test_page_takes_the_text_the_program_sent(self):
        html = read(HERE / 'static' / 'admin.html')
        words = html[html.index('window.zoneWords = () => {'):html.index('window.gameNames = ')]
        self.assertRegex(words, r'for \(const r of D\.landmarks \|\| \[\]\) for \(const o of \[r\]\.concat\(r\.options \|\| \[\]\)\) '
                                r'if \(o\.here && !zoneMap\.has\(o\.title\)\) zoneMap\.set\(o\.title, o\.here\);')


class LordWordTest(unittest.TestCase):
    """Свойства владык Бездны названы одним словом — словом самого клиента — и в программе, и на сайте. Клиент зовёт их хозяев
    «Abyssal Lord» («Знак повелителя Бездны (Mark of the Abyssal Lord)», словарь игры KeywordPopups). До 25.12.2026 программа писала
    «Lich modifiers», а сайт — «lord modifier»."""
    # слова клиента в каждом языке: корни, которые есть и в самом термине
    WORD = {'en': ('abyssal', 'lord'), 'de': ('abgründigen', 'fürsten'), 'tr': ('uçurum', 'efendisi'), 'es': ('señor', 'abisal'),
            'fr': ('seigneur', 'abyss'), 'pt': ('lorde', 'abissa'), 'ja': ('アビサルロード',), 'ko': ('심연의 군주',), 'th': ('อะบิสลอร์ด',)}
    KEYS = ('Свойства владык', '{0} для героя — только свойства владык', 'один из трёх — свойство владыки')

    def test_one_word_of_the_client_everywhere(self):
        import gzip
        root = HERE.parent
        cat = root / 'catalog' / 'data' / 'current.txt'
        terms = root / 'catalog' / 'sources' / cat.read_text(encoding='utf-8').strip() / 'dat' / 'KeywordPopups.json.gz' if cat.is_file() else cat
        if not terms.is_file() or terms == cat:
            self.skipTest('нет исходных таблиц игры (catalog/sources)')
        cols = json.loads(gzip.decompress(terms.read_bytes()).decode('utf-8'))['columns']
        at = cols['Id'].index('MarkofAbyssalLord')
        self.assertEqual(set(self.WORD), {x['code'] for x in i18n.languages()} - {i18n.SOURCE})
        for lang, word in self.WORD.items():
            here = lambda text: [w for w in word if w not in text.replace('Ğ', 'ğ').lower()]          # noqa: E731, B023
            self.assertEqual(here(cols['Term'][lang][at]), [], lang)
            for key in self.KEYS:
                self.assertEqual(here(i18n.table(lang)['texts'][key]), [], (lang, key))
            site = root / 'work' / 'site' / 'src' / 'mods' / ('words.%s.json' % lang)          # в выпуске программы сайта рядом нет
            for key in ('class_description', 'f_des_lord') if site.is_file() else ():
                self.assertEqual(here(json.loads(site.read_text(encoding='utf-8'))['words'][key]), [], (lang, key))


class TextTest(unittest.TestCase):
    def test_text_is_a_russian_string(self):
        """Текст программы в расчётах — обычная русская строка: сравнения, ключи, JSON не меняются."""
        t = tr('с шага «%s»') % 'Клирфелл'
        self.assertEqual(t, 'с шага «Клирфелл»')
        self.assertEqual({t: 1}['с шага «Клирфелл»'], 1)
        self.assertEqual(json.dumps({'a': t}, ensure_ascii=False), '{"a": "с шага «Клирфелл»"}')
        self.assertEqual(tr('цель##время'), 'цель')                  # пометка в текст не входит
        self.assertIsInstance(t, str)

    def test_render_keeps_source_language_untouched(self):
        """Для русского состояние страницы отдаётся как есть — тот же объект, без единой перемены."""
        data = {'a': [tr('позже'), {'b': tr('Акт %s') % 2}], 'c': 'Гремящий скипетр (Rattling Sceptre)'}
        self.assertIs(i18n.render(data, 'ru'), data)

    def test_text_in_another_language(self):
        self.assertEqual(i18n.to(tr('с шага «%s»') % 'X', 'en'), 'from step “X”')
        self.assertEqual(i18n.to(tr('позже') + ' · ' + tr('с %d уровня') % 14, 'en'), 'later · from level 14')
        self.assertEqual(i18n.to(tr('Шаг «%s»: фильтра «%s» нет в игре') % ('a', 'b'), 'en'), 'Step “a”: the filter “b” is not in the game')
        self.assertEqual(i18n.to(i18n.join(', ', [tr('город'), tr('зона %d') % 3]), 'en'), 'town, zone 3')
        self.assertEqual(i18n.to(tr('цель##время'), 'en'), 'target')
        self.assertEqual(i18n.to(tr('цель'), 'en'), 'goal')
        # текст без перевода остаётся русским, а не теряется
        self.assertEqual(i18n.to(tr('такого ключа в переводе нет'), 'en'), 'такого ключа в переводе нет')
        self.assertEqual(i18n.to('обычная строка', 'en'), 'обычная строка')

    def test_missing_translation_falls_back_to_english(self):
        """Текст добавили в код, а на какой-то язык ещё не перевели: на этом языке он выходит по-английски (понятнее
        русского) — и в тексте программы, и в словаре страницы."""
        import shutil
        import tempfile
        keep = i18n.LANG_DIR
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(keep / 'en.json', d)
            (Path(d) / 'xx.json').write_text(json.dumps({'lang': 'xx', 'name': 'X', 'plural': 'none', 'quotes': '',
                                                         'locale': 'xx', 'texts': {'позже': 'later-x'}}), encoding='utf-8')
            i18n.LANG_DIR = Path(d)
            try:
                self.assertEqual(i18n.to(tr('позже'), 'xx'), 'later-x')                       # свой перевод
                self.assertEqual(i18n.to(tr('с %d уровня') % 14, 'xx'), 'from level 14')       # нет своего — английский
                self.assertEqual(i18n.to(i18n.plural(3, 'шаг|шага|шагов'), 'xx'), 'steps')     # и число по-английски
                words = i18n.page('xx')['texts']
                self.assertEqual((words['позже'], words['с %d уровня']), ('later-x', 'from level %d'))
                self.assertEqual(i18n.Names('xx').of('любой'), 'any')                         # слово из файла плана
            finally:
                i18n.LANG_DIR = keep
                i18n._tables.pop('xx', None)

    def test_filter_names_are_not_translated(self):
        """Название фильтра дал его автор на сайте: совпади оно со словом программы («Карты»), оно не переводится —
        ни в тексте программы, ни на странице, где переводятся названия из плана."""
        names = i18n.Names('en')
        self.assertEqual(names.of('Карты'), 'Maps')                          # слово программы переводится…
        self.assertEqual(i18n.to(tr('Фильтр: %s') % i18n.Raw('Карты'), 'en', names), 'Filter: Карты')   # …а название фильтра — нет
        out = i18n.render({'filter': {'name': i18n.Raw('Карты'), 'other': 'Карты'}}, 'en', names, plain=True)
        self.assertEqual(out, {'filter': {'name': 'Карты', 'other': 'Maps'}})
        self.assertIs(type(out['filter']['name']), str)

    def test_node_name_goes_out_by_its_id(self):
        """Название узла дерева, сложенное на языке кода (NodeName), выходит на страницу по id узла: на её языке — из таблиц
        игры этого языка, нет там — английским; по-русски — как сложено. Под любым ключом (и под «node», который для id),
        в тексте программы, в ответе редактору; в расчёте это обычная русская строка, копия и pickle помнят id."""
        import copy
        import pickle
        node = i18n.NodeName('Бария Келари', 'AscKelari', 'Barya of Kelari')
        self.assertEqual(node, 'Бария Келари')
        self.assertEqual({node: 1}['Бария Келари'], 1)
        de = i18n.Names('de', pack={'nodes': {'AscKelari': 'Barya von Kelari'}})
        data = {'nodeName': node, 'node': node, 'fact': tr('даёт узел восхождения «%s»') % node}
        self.assertEqual(i18n.render(data, 'de', de, plain=True),
                         {'nodeName': 'Barya von Kelari', 'node': 'Barya von Kelari', 'fact': 'gewährt vom Aszendenzknoten „Barya von Kelari“'})
        self.assertEqual(i18n.render(data, 'de', de)['node'], 'Barya von Kelari')                   # ответ редактору тоже
        self.assertEqual(i18n.render(data, 'en', i18n.Names('en'), plain=True)['fact'], 'given by the ascendancy node “Barya of Kelari”')
        self.assertEqual(i18n.to(node, 'th', i18n.Names('th', pack={'nodes': {}})), 'Barya of Kelari')   # своего нет — английское
        self.assertEqual(i18n.to(node, 'en'), 'Barya of Kelari')                       # язык без названий — английское
        self.assertIs(i18n.render(data, 'ru'), data)                                   # по-русски — как сложено
        for twin in (copy.deepcopy(node), pickle.loads(pickle.dumps(node))):
            self.assertEqual((twin, twin.nid, twin.en), ('Бария Келари', 'AscKelari', 'Barya of Kelari'))

    def test_node_line_goes_out_in_the_page_language(self):
        """Строка узла (что он даёт), которую расчёт узнал по-английски (NodeLine): в расчёте и по-русски — строка игры языка
        кода, на странице — строка игры её языка (treestats.<язык>.json) на том же месте; нет файла, строки или строк у узла
        не столько же, сколько по-английски (английская разбита надвое) — английская. Копия и pickle помнят, чья она."""
        import copy
        import pickle
        import shutil
        import tempfile
        keep, d = i18n.STATIC_DIR, Path(tempfile.mkdtemp())
        put = lambda name, data: (d / name).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')   # noqa: E731
        put('treestats.json', {'n': ['A line', 'B line'], 'm': ['M one', 'M two']})
        put('treestats.ru.json', {'n': ['Строка А', 'Строка Б'], 'm': ['М целиком']})
        put('treestats.de.json', {'n': ['Zeile A', 'Zeile B'], 'm': ['M ganz']})
        i18n.STATIC_DIR = d
        i18n._node_lines.clear()
        try:
            b = i18n.NodeLine('B line', 'n', 1, 2)
            self.assertEqual((b, b.en), ('Строка Б', 'B line'))
            note = tr('узел дерева не учтён: %s') % b
            self.assertEqual(i18n.render({'detail': b, 'note': note}, 'de', i18n.Names('de'), plain=True)['detail'], 'Zeile B')
            self.assertIn('Zeile B', i18n.to(note, 'de', i18n.Names('de')))
            self.assertEqual(i18n.to(b, 'en'), 'B line')
            self.assertEqual(i18n.to(b, 'fr', i18n.Names('fr')), 'B line')                 # файла языка нет — английская
            self.assertIs(i18n.render({'detail': b}, 'ru')['detail'], b)
            m = i18n.NodeLine('M two', 'm', 1, 2)
            self.assertEqual((m, i18n.to(m, 'de')), ('M two', 'M two'))                    # строк не столько же — английская
            for twin in (copy.deepcopy(b), pickle.loads(pickle.dumps(b))):
                self.assertEqual((twin, twin.nid, twin.at, twin.count, twin.en), ('Строка Б', 'n', 1, 2, 'B line'))
        finally:
            i18n.STATIC_DIR = keep
            i18n._node_lines.clear()
            shutil.rmtree(d, ignore_errors=True)

    def test_render_for_the_editor_keeps_plan_records(self):
        """Редактору плана тексты программы отдаются на его языке, а записи плана — как в файлах."""
        names = i18n.Names('en')
        data = {'findings': [{'text': tr('Этап «%s» записан дважды') % 'start'}],
                'goals': [{'title': 'Гремящий скипетр (Rattling Sceptre)', 'note': 'любой'}]}
        out = i18n.render(data, 'en', names)
        self.assertEqual(out['findings'][0]['text'], 'Stage “start” is written twice')
        self.assertEqual(out['goals'], data['goals'])


class NamesTest(unittest.TestCase):
    CAT = {'lang': {'ru': {'bases': {'Rattling Sceptre': 'Гремящий скипетр'}, 'gems': {'Frost Bomb': 'Морозная бомба'},
                           'heroClasses': {'Sorceress': 'Чародейка'}, 'classes': {'Сапоги': 'Boots'},
                           'statNames': {'spirit': ['Дух', 'Дух']}},
                    'en': {'bases': {'Rattling Sceptre': 'Rattling Sceptre'}, 'statNames': {'spirit': ['Spirit', 'Spirit']}}},
           'areas': {'G1_2': {'name': 'Clearfell'}}}

    def test_game_name_format(self):
        """Название из игры: по-русски — с английским в скобках, по-английски — только английское."""
        self.assertEqual(i18n.game_name('Гремящий скипетр', 'Rattling Sceptre', 'ru'), 'Гремящий скипетр (Rattling Sceptre)')
        self.assertEqual(i18n.game_name('Гремящий скипетр', 'Rattling Sceptre', 'en'), 'Rattling Sceptre')
        self.assertEqual(i18n.game_name(None, 'Kelari', 'ru'), 'Kelari')            # русского названия в данных нет
        self.assertEqual(i18n.game_name('Rattling Sceptre', 'Rattling Sceptre', 'ru'), 'Rattling Sceptre')

    def test_plan_names_in_english(self):
        n = i18n.Names('en', self.CAT, {'G1_2': 'Клирфелл'})
        for ru, en in (
                ('Гремящий скипетр (Rattling Sceptre)', 'Rattling Sceptre'),
                ('Ростовой щит (Tower Shield): жёлтый', 'Tower Shield: жёлтый'),                 # своё уточнение автора остаётся
                ('Призрак: Заряженный подвижник (Spectre: Powered Zealot)', 'Spectre: Powered Zealot'),
                ('Дрейвен, претор Вечных (Draven, the Eternal Praetor)', 'Draven, the Eternal Praetor'),
                ('Акулий плавник (Shark Fin) → Каймана (Kaimana)', 'Shark Fin → Kaimana'),
                ('Балбала Изменница (Balbala, the Traitor): Бария Балбалы (Balbala\'s Barya)', 'Balbala, the Traitor: Balbala\'s Barya'),
                ('уровень камня: 3 → Инфекция (Contagion)', 'gem level: 3 → Contagion'),
                ('Неогранённый камень умения 11–12 (Uncut Skill Gem)', 'Неогранённый камень умения 11–12 (Uncut Skill Gem)'),
                ('Бейра из Гнилой стаи (Beira of the Rotten Pack): +10% к сопротивлению холоду', 'Beira of the Rotten Pack: +10% Cold Resistance'),
                ('любой', 'any'), ('Оружие', 'Weapon'), ('вторая рука', 'off hand'), ('кольцо 1', 'ring 1'),
                ('от 120', 'from 120'), ('от +2', 'from +2'), ('от 75%', 'from 75%'), ('7 уровень героя', 'Hero level 7'),
                ('Клирфелл', 'Clearfell'), ('Клирфелл · зона 2', 'Clearfell · zone 2'), ('Чародейка', 'Sorceress'),
                ('Гремящий скипетр', 'Rattling Sceptre'), ('Сапоги', 'Boots'), ('Дух', 'Spirit'), ('Оружие, Шлем', 'Weapon, Helmet'),
                ('Забрать второй камень умения', 'Забрать второй камень умения'),                 # текст автора — как записан
                ('Rattling Sceptre', 'Rattling Sceptre')):
            self.assertEqual(n.of(ru), en)

    def test_plan_names_in_another_game_language(self):
        """На другом языке игры название из плана — названием игры на этом языке: пара — «Местное (English)»,
        русское без пары — местным без пары; чего игра на этом языке не знает — английским."""
        cat = {'lang': dict(self.CAT['lang'], de={
            'bases': {'Rattling Sceptre': 'Rasselndes Zepter'}, 'gems': {'Frost Bomb': 'Frostbombe'},
            'heroClasses': {'Sorceress': 'Zauberin'}, 'classes': {'Zepter': 'Sceptre'},
            'statNames': {'spirit': ['Wille', 'Wille']}, 'areas': {'G1_2': 'Lichtfall'}}),
            'areas': self.CAT['areas']}
        cat['lang']['ru'] = dict(cat['lang']['ru'], classes={'Скипетры': 'Sceptre'})
        pack = {'names': {'Draven, the Eternal Praetor': 'Draven, der Ewige Prätor', 'Spectre': 'Gespenst',
                          'Powered Zealot': 'Angetriebener Zelot'}, 'nodes': {}}
        n = i18n.Names('de', cat, {'G1_2': 'Клирфелл'}, pack)
        for ru, de in (
                ('Гремящий скипетр (Rattling Sceptre)', 'Rasselndes Zepter (Rattling Sceptre)'),
                ('Дрейвен, претор Вечных (Draven, the Eternal Praetor)', 'Draven, der Ewige Prätor (Draven, the Eternal Praetor)'),
                ('Призрак: Заряженный подвижник (Spectre: Powered Zealot)', 'Gespenst: Angetriebener Zelot (Spectre: Powered Zealot)'),
                ('Кира (Kira)', 'Kira'),                                          # игра на этом языке его не знает
                ('Гремящий скипетр', 'Rasselndes Zepter'), ('Чародейка', 'Zauberin'), ('Скипетры', 'Zepter'),
                ('Клирфелл', 'Lichtfall'), ('Дух', 'Wille'),
                ('Забрать второй камень умения', 'Забрать второй камень умения')):
            self.assertEqual(n.of(ru), de)
        # редактор показывает пары сам: ему — названия на языке страницы тех пар, что есть в его данных
        view = {'goals': [{'title': 'Морозная бомба (Frost Bomb)'}, {'title': 'Кира (Kira)'}], 'x': 'Дух'}
        self.assertEqual(n.game_names(view), {'Frost Bomb': 'Frostbombe'})
        self.assertEqual(i18n.Names('en', cat, None, pack).game_names(view), {})

    def test_short_name_of_an_item_remembers_its_english_one(self):
        """Короткое имя предмета (ItemName) — русская половина пары. По-русски оно и стоит, а на другом языке выходит имя самого предмета, даже
        если его русское слово носит база («Длинный пояс») или служебная запись игры («Железная хватка»); нет местного имени —
        английское. Слово автора плана, совпавшее с именем предмета («Бездна» — и шлем Abyssus), остаётся как записано."""
        ru = dict(self.CAT['lang']['ru'], bases={'Rattling Sceptre': 'Гремящий скипетр', 'Long Belt': 'Длинный пояс'},
                  gems={'[DNT-UNUSED] Iron Grip': 'Железная хватка'}, uniques={'Бездна': 'Abyssus', 'Рука Чёрного Плача': 'Hand of Weeping Black'})
        de = {'bases': {'Rattling Sceptre': 'Rasselndes Zepter', 'Long Belt': 'Langer Gürtel'}, 'uniques': {
            'Hand der Triefenden Schwärze': 'Hand of Weeping Black', 'Kopfjäger': 'Headhunter', 'Eisengriff': 'Irongrasp',
            'Kelch': ['First Cup', 'Second Cup'], 'Abgrundhelm': 'Abyssus'}}
        cat = {'lang': dict(self.CAT['lang'], ru=ru, de=de), 'areas': self.CAT['areas'], 'uniques': dict.fromkeys(
            ('Hand of Weeping Black', 'Headhunter', 'Irongrasp', 'First Cup', 'Second Cup', 'Abyssus', "Seske's Spoon"), {})}
        there, english = i18n.Names('de', cat), i18n.Names('en', cat)
        for title, local, en in (
                ('Рука Чёрного Плача (Hand of Weeping Black)', 'Hand der Triefenden Schwärze', 'Hand of Weeping Black'),
                ('Длинный пояс (Headhunter)', 'Kopfjäger', 'Headhunter'), ('Железная хватка (Irongrasp)', 'Eisengriff', 'Irongrasp'),
                ('Чаша (Second Cup)', 'Kelch', 'Second Cup'), ('Бездна (Abyssus)', 'Abgrundhelm', 'Abyssus'),
                ("Ложка Сеске (Seske's Spoon)", "Seske's Spoon", "Seske's Spoon"), ('Abyssus', 'Abgrundhelm', 'Abyssus'),
                ('Гремящий скипетр (Rattling Sceptre)', 'Rasselndes Zepter', 'Rattling Sceptre')):
            name = copy.deepcopy(i18n.ItemName.short(title))
            self.assertEqual((name, i18n.to(name, 'ru')), (title.split(' (')[0],) * 2)
            self.assertEqual((i18n.to(name, 'de', there), i18n.to(name, 'en', english), i18n.to(name, 'de')), (local, en, en), title)
            self.assertEqual(i18n.render({'x': [name]}, 'de', there), {'x': [local]})
        line = tr('даёт предмет: %s') % (i18n.join(', ', [i18n.ItemName.short(t) for t in (
            'Гремящий скипетр (Rattling Sceptre)', 'Рука Чёрного Плача (Hand of Weeping Black)')]) + tr(' и ещё %d') % 1)
        self.assertEqual((line, i18n.to(line, 'en', english)), ('даёт предмет: Гремящий скипетр, Рука Чёрного Плача и ещё 1',
                                                                'given by: Rattling Sceptre, Hand of Weeping Black and 1 more'))
        self.assertEqual((there.of('Бездна'), english.of('Бездна')), ('Бездна', 'Бездна'))

    def uniques(self):
        """Настоящий каталог и каждый язык страницы, кроме языка кода: (каталог, [(язык, Names, {English: имя уникального на этом языке, а
        нет его — английское})])."""
        import gamedata
        cat, out = gamedata.load(HERE.parent / 'catalog' / 'data'), []
        if not cat:
            self.skipTest('нет каталога данных игры')
        self.assertGreater(len(cat['uniques']), 400)
        for code in [x['code'] for x in i18n.languages() if x['code'] != i18n.SOURCE]:
            want = {en: en for en in cat['uniques']}
            for name, ens in ((cat['lang'].get(code) or {}).get('uniques') or {}).items():
                want.update({en: name for en in ([ens] if isinstance(ens, str) else ens)})
            out.append((code, i18n.Names(code, cat, {}, gamedata.names_pack(cat, code)), want))
        self.assertGreater(len(out), 8)
        return cat, out

    def test_every_unique_item_on_every_page(self):
        """Короткое имя каждого уникального предмета каталога — местное или английское: ни русской буквы, ни служебной записи игры."""
        import gamedata
        cat, pages = self.uniques()
        for code, names, want in pages:
            for en, name in want.items():
                shown = i18n.to(i18n.ItemName.short(gamedata.unique_title(cat, en)), code, names)
                self.assertEqual(shown, name, (code, en))
                self.assertFalse(i18n.CYR.search(shown) or '[' in shown, (code, en, shown))

    def test_item_that_gives_a_skill_is_named_in_the_page_language(self):
        """Обе строки, где предмет, который даёт умение, назван без пары, — какими их складывает программа: цель на «Игре» («даёт предмет: …») и
        проверка плана («даёт, если это: …», «даёт: …»). План — все умения, которые дают только предметы: ни на одном языке нет русских
        букв, а уникальный назван своим именем (24.12.2026: он оставался русским у 124 умений из 140, на всех девяти языках)."""
        import buildcheck
        import buildplan
        import core
        import gamedata
        cat, pages = self.uniques()
        steps = [{'id': 'a', 'zone': 'G1_1', 'name': 'Берег реки'}, {'id': 'b', 'zone': 'G1_2', 'name': 'Клирфелл'}]
        every = sorted({b['class'] for b in cat['bases'].values() if b.get('class')})
        skills = [en for en, f in buildplan.gem_facts(cat).items() if f['level'] < 1 and (f.get('bases') or f.get('uniques'))]
        plan, problems = core.norm_plan(gamedata.with_facts(cat, {
            'title': 'проба', 'steps': steps, 'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': every}]}],
            'goals': [{'id': 'any', 'slot': 'weapon', 'title': 'любой', 'any': True, 'need': 'a'}] + [
                {'id': 's%d' % n, 'kind': 'skill', 'title': gamedata.skill_title(cat, en), 'need': 'a'} for n, en in enumerate(skills)]}), cat)
        self.assertEqual(problems, [])
        run = core.Run('r', 100)
        run.events = [{'type': 'zone', 'ts': 100 + n, 'code': s['zone'], 'level': 1, 'name': s['zone'], 'seed': 1} for n, s in enumerate(steps)]
        goals = {g['id']: g for g in plan['goals'] if g.get('fromItem') and g.get('grantTitles')}
        facts = {g['id']: g['fact'] for c in core.derive(plan, run, 1000)['cards'] for g in c['goals'] if g['id'] in goals and g.get('fact')}
        checks = {f['goal']: f['detail'] for f in buildcheck.item_skill_findings(cat, plan)}
        self.assertEqual((set(facts), set(checks)), (set(goals), set(goals)))
        for lines, word in ((facts, 'даёт предмет: '), (checks, 'даёт, если это: '), (checks, 'даёт: ')):
            self.assertGreater(sum(word in x for x in lines.values()), 20, word)
        for lines in (facts, checks):
            for gid, line in lines.items():
                first = goals[gid]['grantTitles'][:2]
                self.assertIn(', '.join(t.split(' (')[0] for t in first), line)
                for code, names, want in pages:
                    shown = i18n.to(line, code, names)
                    self.assertFalse(i18n.CYR.search(shown), (code, goals[gid]['title'], shown))
                    for unique in [u for u in (gamedata.unique_named(cat, t) for t in first) if u]:
                        self.assertIn(want[unique[0]], shown, (code, goals[gid]['title']))

    def test_zone_named_by_a_client_of_another_language(self):
        """Лог нерусского клиента называет зону по-своему, а план — словами игры по-русски: шаг плана «Клирфелл» всё равно
        показывается на языке страницы. Раньше название из лога вытесняло русское — и шаг оставался русским."""
        cat = {'lang': {'ru': {'areas': {'G1_2': 'Клирфелл'}}, 'en': {}, 'de': {'areas': {'G1_2': 'Lichtfall'}}},
               'areas': {'G1_2': {'name': 'Clearfell'}}}
        for client in ({'G1_2': 'Clearfell'}, {'G1_2': 'Lichtfall'}, {'G1_2': 'Клирфелл'}, None):
            self.assertEqual(i18n.Names('en', cat, client).of('Клирфелл'), 'Clearfell', client)
            self.assertEqual(i18n.Names('de', cat, client).of('Клирфелл'), 'Lichtfall', client)
            self.assertEqual(i18n.Names('de', cat, client).of('Клирфелл · дерево'), 'Lichtfall · Baum', client)

    def test_label_with_a_threshold_is_translated_whole(self):
        """Подпись из слов плана с порогом переводится целиком, с какого бы слова ни начиналась. 23.12.2026: «урон союзников
        в присутствии: от 75%» узнавал своей шаблон программы «урон %s», и переводилось одно слово — «damage союзников в
        присутствии: from 75%», хотя перевод у подписи есть. Здесь каждая подпись — с порогом, перед стрелкой и в кавычках,
        на каждом языке."""
        labels = [k for k in i18n.table(i18n.DEFAULT)['plan'] if len(k) < 70 and not re.search(r': | → | · | — |; |[«»#%]', k)]
        self.assertTrue({'урон союзников в присутствии', 'до рычага'} <= set(labels))
        for x in i18n.languages():
            code = x['code']
            if code == i18n.SOURCE:
                continue
            n, tab = i18n.Names(code), i18n.table(code)
            for word in labels:
                shown = n.of(word)
                self.assertFalse(i18n.CYR.search(shown), (code, word, shown))
                self.assertEqual(n.of(word + ': от 75%'), '%s: %s' % (shown, n.of('от 75%')), (code, word))
                self.assertEqual(n.of(word + ' → Шлем'), '%s → %s' % (shown, n.of('Шлем')), (code, word))
                self.assertIn('%s: %s' % (shown, n.of('от 75%')), n.of('слот «%s: от 75%%»' % word), (code, word))
                if ', ' not in word and ' или ' not in word:       # перечень и «X или Y» программа читает порознь
                    # в кавычках внутри чужого текста: он остаётся как записан, подпись — на языке страницы
                    self.assertTrue(n.of('моё «%s: от 75%%»' % word).startswith('моё «%s: ' % shown), (code, word))

    def test_program_text_is_still_read_by_its_template(self):
        """Текст программы, который дошёл обычной строкой, читается по своему шаблону и с чужим словом внутри: по частям
        русского осталось бы больше."""
        n = i18n.Names('en')
        for ru, en in (('урон +5–7%', 'damage +5–7%'), ('с шага «Моя стоянка»', 'from step “Моя стоянка”'),
                       ('Награда: Мой меч', 'Reward: Мой меч'), ('Клирфелл · зона 2', 'Клирфелл · zone 2')):
            self.assertEqual(n.of(ru), en)
        # из двух прочтений — где меньше русского; поровну — строка целиком; не узнана целиком — по частям
        less = i18n.Names._less_russian
        self.assertEqual((less('damage союзников', 'damage of allies'), less('от Мой', 'Мой от'), less(None, 'Мой'), less('', 'Мой')),
                         ('damage of allies', 'от Мой', 'Мой', ''))

    def test_author_note_whole_or_as_written(self):
        """Заметка автора переводится только целиком — если её перевод есть среди слов плана в файле языка; нет перевода —
        как записана, и названия внутри неё по одному не переводятся (заметка чужого плана — на языке своего автора)."""
        names = i18n.Names('en')
        word = next(k for k in i18n.table('en')['plan'] if ' ' in k)
        view = {'goal': {'note': word, 'other': {'note': 'Сфера превращения (Orb of Transmutation) на белую базу'}}}
        out = i18n.render(view, 'en', names, plain=True)
        self.assertEqual(out['goal']['note'], i18n.table('en')['plan'][word])
        self.assertEqual(out['goal']['other']['note'], 'Сфера превращения (Orb of Transmutation) на белую базу')

    def test_game_stat_line_in_page_language(self):
        """Текст свойства игры (вариант награды, строка аффикса в заметке) — словами игры на языке страницы: по описанию
        свойства из файлов игры; знак, разброс «61–73» и порядок мест шаблона сохраняются."""
        ru = {'charm_duration_+%': ['{0}% увеличение длительности эффекта оберега', '{0}% уменьшение длительности эффекта оберега'],
              'local_energy_shield': ['{0:+d} к максимуму энергетического щита'],
              'two': ['{0}% урона и {1} к силе']}
        de = {'charm_duration_+%': ['{0}% verlängerte Phiolen-Wirkdauer', '{0}% verkürzte Phiolen-Wirkdauer'],
              'local_energy_shield': ['{0:+d} zu maximalem Energieschild'],
              'two': ['{1} zu Stärke und {0}% Schaden']}
        n = i18n.Names('de', stats=(ru, de))
        self.assertEqual(n.stat('30% увеличение длительности эффекта оберега'), '30% verlängerte Phiolen-Wirkdauer')
        self.assertEqual(n.stat('30% уменьшение длительности эффекта оберега'), '30% verkürzte Phiolen-Wirkdauer')
        self.assertEqual(n.stat('+61–73 к максимуму энергетического щита'), '+61–73 zu maximalem Energieschild')
        self.assertEqual(n.stat('15% урона и 7 к силе'), '7 zu Stärke und 15% Schaden')
        self.assertIsNone(n.stat('урон без числа'))
        self.assertEqual(n.of('Медальон: 30% увеличение длительности эффекта оберега'), 'Медальон: 30% verlängerte Phiolen-Wirkdauer')

    def test_skill_name_made_by_a_game_template(self):
        """Название умения, которое игра собирает по шаблону («Spectre: {0}»), — шаблоном языка страницы и названием
        монстра на этом языке."""
        cat = {'lang': {'ru': {}, 'de': {'gems': {'Spectre: {0}': 'Schemen: {0}'}}}, 'areas': {}}
        pack = {'names': {'Powered Zealot': 'Angetriebener Eiferer'}, 'nodes': {}}
        n = i18n.Names('de', cat, None, pack)
        self.assertEqual(n.of('Призрак: Заряженный подвижник (Spectre: Powered Zealot)'),
                         'Schemen: Angetriebener Eiferer (Spectre: Powered Zealot)')

    def test_composite_name_in_quotes(self):
        """Составное название в кавычках («вместо «Карты · Атлас»») — по частям, как вне кавычек."""
        self.assertEqual(i18n.Names('en').of('вместо «Карты · Атлас»'), 'вместо «Maps · Atlas»')

    def test_names_inside_program_text(self):
        """Название, подставленное в текст программы, показывается по тому же правилу."""
        n = i18n.Names('en', self.CAT, {'G1_2': 'Клирфелл'})
        self.assertEqual(i18n.to(tr('с шага «%s»') % 'Клирфелл', 'en', n), 'from step “Clearfell”')
        self.assertEqual(i18n.to(tr('Награда: %s') % 'Гремящий скипетр (Rattling Sceptre)', 'en', n), 'Reward: Rattling Sceptre')
        self.assertEqual(i18n.to(tr('слот «%s»') % 'Вторая рука', 'en', n), 'slot “Off hand”')

    def test_run_page_state_in_english(self):
        """Состояние страницы забега: тексты программы и названия — по-английски, тексты автора и коды — как были."""
        n = i18n.Names('en', self.CAT, {'G1_2': 'Клирфелл'})
        view = {'step': {'id': 'clearfell', 'name': 'Клирфелл', 'act': tr('Акт %s') % '1',
                         'goals': [{'id': 'g', 'title': 'Морозная бомба (Frost Bomb)', 'kind': tr('умение'), 'note': 'взять сразу',
                                    'since': tr('с %d уровня') % 10, 'attr': 'инт',
                                    'fact': i18n.join(' · ', [tr('награду выдают в городе: %s') % 'Клирфелл',
                                                              tr('сначала: %s') % i18n.join(', ', ['Морозная бомба (Frost Bomb)'])])}]},
                'history': [{'text': '%s · %s' % ('Клирфелл', tr('зона %d') % 2)}]}
        out = i18n.render(view, 'en', n, plain=True)
        self.assertEqual(out['step']['name'], 'Clearfell')
        self.assertEqual(out['step']['act'], 'Act 1')
        self.assertEqual(out['step']['goals'][0], {'id': 'g', 'title': 'Frost Bomb', 'kind': 'skill', 'note': 'взять сразу',
                                                   'since': 'from level 10', 'attr': 'инт',
                                                   'fact': 'reward given in town: Clearfell · first: Frost Bomb'})
        # текст программы, вставленный в обычную строку, узнаётся по своему шаблону
        self.assertEqual(out['history'][0]['text'], 'Clearfell · zone 2')
        self.assertEqual(view['step']['name'], 'Клирфелл')          # сами данные расчёта не тронуты

    def test_words_of_a_plan_from_the_catalogue(self):
        """Слова плана из каталога («HC SSF · DoV · Chaos»: автор пишет по-русски) — на языке страницы, как слова плана,
        который идёт с программой: слой plan переводит по точному совпадению, откуда бы план ни пришёл. Этап «Общий» и
        свои статы; внутри строки («уровень камней: от +3») — со строчной по правилу языка."""
        for x in i18n.languages():
            code = x['code']
            if code == i18n.SOURCE:
                continue
            n, plan = i18n.Names(code), i18n.table(code)['plan']
            for word in ('Общий', 'Уровень камней', 'Урон хаосом и чарами'):
                shown = n.of(word)
                self.assertEqual(shown, plan[word], code)
                self.assertFalse(i18n.CYR.search(shown), (code, shown))
                self.assertEqual(n.of(word[0].lower() + word[1:]), i18n.low(shown, code), (code, word))
            self.assertEqual(n.of('уровень камней: от +3'), '%s: %s' % (i18n.low(plan['Уровень камней'], code), n.of('от +3')), code)
            self.assertFalse(i18n.CYR.search(n.of('от +3')), code)

    def test_own_stat_names_are_the_games_words(self):
        """Свои статы плана из каталога названы словами игры языка страницы (строки свойств, слой stats каталога), а не
        своим переводом: «Уровень камней» — строка «# к уровню всех камней умений» без числа; «Урон хаосом и чарами» —
        урон хаосом и урон от чар из строк игры через «и» этого языка."""
        cur = HERE.parent / 'catalog' / 'data' / 'current.txt'
        if not cur.is_file():
            self.skipTest('нет каталога данных игры')
        ver = cur.read_text(encoding='utf-8').strip()
        conj = {'en': ' and ', 'de': ' und ', 'es': ' y ', 'fr': ' et ', 'ja': 'と', 'ko': '와 ', 'pt': ' e ', 'th': 'และ', 'tr': ' ve '}
        flat = lambda s: re.sub(r'\s+', '', s).casefold()      # noqa: E731 — тайский клиент ставит пробелы между словами строки
        for x in i18n.languages():
            code = x['code']
            path = HERE.parent / 'catalog' / 'data' / ver / ('lang-%s.json' % code)
            if code == i18n.SOURCE or not path.is_file():
                continue
            self.assertIn(code, conj, 'союз «и» языка %s' % code)
            stats, plan = json.loads(path.read_text(encoding='utf-8'))['stats'], i18n.table(code)['plan']
            self.assertIn(flat(plan['Уровень камней']), flat(stats['all_skill_gem_level_+'][0]), code)
            chaos, spell = plan['Урон хаосом и чарами'].split(conj[code])
            self.assertIn(flat(chaos), flat(stats['chaos_damage_+%'][0]), code)
            self.assertIn(flat(spell), flat(stats['spell_damage_+%'][0]), code)


class LangPagesTest(unittest.TestCase):
    """Проверка языка страниц (lang_pages.py): подпись узла на карте сверяется с названием этого же узла по его id в
    таблицах игры языка страницы, а не с любым названием игры с тем же английским текстом."""

    @classmethod
    def setUpClass(cls):
        import gamedata
        import lang_pages
        cls.lp = lang_pages
        cls.cat = gamedata.load(HERE.parent / 'catalog' / 'data')
        if not cls.cat:
            raise unittest.SkipTest('нет каталога данных игры')
        cls.geos = [json.loads((HERE / 'static' / f).read_text(encoding='utf-8'))
                    for f in ('tree.json', 'atlas.json', 'ascendancy.json')]

    def found(self, lang, **res):
        names, nodes = self.lp.game_names(self.cat, lang, self.geos), self.lp.node_names(self.cat, lang, self.geos)
        return [(f['where'], f['word'], f['want']) for f in self.lp.wrong_words(res, lang, names, (), nodes) if f['kind'] == 'name']

    def test_node_named_in_english_by_the_game_itself(self):
        """«Decay» у узла на французской карте — название из французской таблицы игры (узлы decay*), а не карта MapDecay
        («Déclin»); «Movement Speed while Stealthed» — так та же таблица называет shadow_stealth16 и узел Восхождения
        AscendancyShadow1Small9 (по-французски назван только criticals19). Подпись узла с таким названием — не находка;
        подпись, у которой таблица языка знает только своё название, — находка с названием этого узла."""
        nodes = self.lp.node_names(self.cat, 'fr', self.geos)
        names = self.lp.game_names(self.cat, 'fr', self.geos)
        same = sorted(en for en, there in nodes.items() if en in there and en in names and self.lp.RE_PHRASE.fullmatch(en))
        self.assertTrue(same)        # английское название узла, которое у игры на этом языке есть и у другой вещи
        for en in same:
            self.assertEqual(self.found('fr', nodes=[en]), [], en)
        for en in ('Decay', 'Movement Speed while Stealthed'):
            if en in nodes and en in nodes[en]:
                self.assertEqual(self.found('fr', nodes=[en]), [], en)
        own = next(en for en, there in sorted(nodes.items()) if en not in there and len(there) == 1
                   and self.lp.RE_PHRASE.fullmatch(en))
        self.assertEqual(self.found('fr', nodes=[own]), [('nodes', own, next(iter(nodes[own])))])

    def test_node_label_on_the_russian_page(self):
        """Русская страница: английская подпись узла, у которого в таблице игры есть русское название, — находка (так
        ловилось «Spell Critical Damage»), русское название этого узла — нет. Английская страница названий не сверяет."""
        nodes = self.lp.node_names(self.cat, 'ru', self.geos)
        own = next(en for en, there in sorted(nodes.items()) if en not in there and len(there) == 1
                   and self.lp.RE_PHRASE.fullmatch(en))
        self.assertEqual(self.found('ru', nodes=[own]), [('nodes', own, next(iter(nodes[own])))])
        self.assertEqual(self.found('ru', nodes=[next(iter(nodes[own]))]), [])
        self.assertEqual(self.lp.node_names(self.cat, 'en', self.geos), {})

    def test_node_line_is_the_games_own_text(self):
        """Строка узла (что он даёт) — текст самой игры на языке страницы (treestats.<язык>.json, atlasstats.<язык>.json):
        английское слово внутри неё написала игра. Тайский клиент у Conduit пишет «เมื่อคุณได้รับ Charge …», а «Charge» в
        таблицах игры — ещё и название с тайским переводом: такая строка — не находка. Та же фраза в строке, которой у
        игры нет, — находка, как была."""
        names = self.lp.game_names(self.cat, 'th', self.geos)
        game = self.lp.node_lines(HERE, 'th')
        lines = sorted(x for x in game if any(m.group() in names for m in self.lp.RE_PHRASE.finditer(x)))
        if not lines:
            self.skipTest('в тайских строках узлов нет английских названий')
        for line in lines:
            self.assertEqual(self.lp.wrong_words({'svg': [line]}, 'th', names, (), {}, game), [], line)
        # строка, которой у игры нет. «Greater|…/…» не годится: для проверки это путь, и названий в нём она не ищет
        words = lambda x, *known: [f['word'] for f in self.lp.wrong_words({'svg': [x]}, 'th', names, (), {}, *known)]    # noqa: E731
        line = next(x for x in lines if words(x))
        self.assertIn(words(line)[0], words(line + ' ·', game))
        conduit = (json.loads((HERE / 'static' / 'treestats.th.json').read_text(encoding='utf-8')).get('passive_keystone_conduit')
                   or [''])[0]
        if 'Charge' in conduit and 'Charge' in names:
            self.assertEqual(self.lp.wrong_words({'svg': [conduit]}, 'th', names, (), {}, game), [])
        self.assertEqual(self.lp.node_lines(HERE, 'en'), frozenset())


class PercentTest(unittest.TestCase):
    """Знак процента у числа — по правилу языка (поле percent файла языка): турецкий клиент пишет его перед числом
    («%# hareket hızı artışı», «Ateş Direncine %+30»), остальные — за числом."""

    def test_every_language_names_its_percent_rule(self):
        rules = {x['code']: i18n.percent_rule(x['code']) for x in i18n.languages()}
        self.assertEqual({c for c, r in rules.items() if r == 'before'}, {'tr'})
        self.assertEqual({r for c, r in rules.items() if c != 'tr'}, {'after'})
        for code, rule in rules.items():
            self.assertEqual(i18n.page(code)['percent'], rule, code)

    def test_number_with_the_sign_first(self):
        for text, want in (('15%', '%15'), ('от 15%', 'от %15'), ('+25%', '%+25'), ('35–44%', '%35–44'), ('−5%', '%−5'),
                           ('1\xa0234,5%', '%1\xa0234,5'), ('%15', '%15'), ('нет', 'нет'), (None, None)):
            self.assertEqual(i18n.pct_first(text), want, text)

    def test_value_in_a_game_line_with_the_sign_first(self):
        """Строка игры турецкого клиента с местом «%#»: значение встаёт на место вместе со знаком — знак перед числом, один
        раз; у строки «#%» (как было) — знак за числом."""
        for name, value, plus, want in (
                ('%# Büyü Hasarı artışı', 'en az 15%', None, 'en az %15 Büyü Hasarı artışı'),
                ('Ateş Direncine %#', 'en az 30%', True, 'Ateş Direncine en az %+30'),
                ('%# hareket hızı artışı', '10 → 30', None, '%10 → 30 hareket hızı artışı'),
                ('Maksimum cana #', 'en az 100', True, 'Maksimum cana en az +100'),
                ('#% increased Spell Damage', 'at least 15%', None, 'at least 15% increased Spell Damage'),
                ('de # % plus', 'au moins 12%', None, 'de au moins 12% plus')):
            self.assertEqual(i18n.fill(name, value, plus, 'tr'), want, name)

    def test_pattern_value_on_the_turkish_page(self):
        """«от 15%» плана на турецкой странице — образцом файла языка, знак процента перед числом."""
        got = i18n.Names('tr').of('от 15%')
        self.assertIn('%15', got)
        self.assertNotIn('15%', got)
        self.assertEqual(i18n.Names('en').of('от 15%'), 'from 15%')

    def test_values_the_code_puts_into_texts(self):
        """Число со знаком процента, которое код ставит в текст программы («от %s» + «6%», название + «+10%», шанс шага
        «19%» данными страницы), — по правилу языка; название или строка игры — как есть; записи плана для редактора
        (plain=False) не трогаются: он сохраняет их обратно в файл."""
        self.assertEqual(i18n.to(tr('от %s') % '6%', 'en'), 'from 6%')
        self.assertIn('%6', i18n.to(tr('от %s') % '6%', 'tr'))
        self.assertEqual([i18n.pct_arg(x, 'tr') for x in ('6%', '+25%', '35–44%', 'Can', '+6% к огню')],
                         ['%6', '%+25', '%35–44', 'Can', '+6% к огню'])
        self.assertEqual(i18n.pct_arg('6%', 'de'), '6%')
        self.assertTrue(i18n.to(i18n.beside('Can', '+10%'), 'tr').endswith('%+10'))
        names = i18n.Names('tr')
        self.assertEqual(i18n.render({'odds': '19%', 'id': '19%'}, 'tr', names, plain=True), {'odds': '%19', 'id': '19%'})
        self.assertEqual(i18n.render({'odds': '19%'}, 'tr', names), {'odds': '19%'})
        self.assertEqual(i18n.render({'odds': '19%'}, 'en', i18n.Names('en'), plain=True), {'odds': '19%'})

    def test_search_without_letter_case_in_turkish(self):
        """Поиск без регистра — одной функцией общей части страниц (searchLow): у турецкого строчная I — ı, İ — i; точку
        над i и ı поиск не различает. Слово вердикта строчными — по языку страницы (toLocaleLowerCase)."""
        pick = read(HERE / 'static' / 'pick.html')
        self.assertIn('const searchLow', pick)
        self.assertIn('const fold = s => searchLow(s)', pick)
        for name in ('index.html', 'admin.html'):
            page = read(HERE / 'static' / name)
            self.assertNotIn('pk.q.toLowerCase()', page, name)
            self.assertNotIn('pmQuery.trim().toLowerCase()', page, name)
        self.assertIn('VERDICT[row.verdict].toLocaleLowerCase(I18N.locale || undefined)', read(HERE / 'static' / 'index.html'))

    def test_pages_write_the_percent_by_the_rule(self):
        """Страницы ставят число со знаком процента одной функцией (pctText из общей части pick.html), подстановка значения
        в строку игры знает место «%#» (statFill), процентную строку узнаёт pctShape."""
        pick = read(HERE / 'static' / 'pick.html')
        for name in ('const pctText', 'const pctFirst', 'const pctShape', 'STAT_PLACE_BEFORE'):
            self.assertIn(name, pick)
        index = read(HERE / 'static' / 'index.html')
        self.assertIn('pctText(Number(n))', index)
        self.assertNotIn("${p ? p + '%' : ''}", index)
        admin = read(HERE / 'static' / 'admin.html')
        self.assertNotIn(".includes('#%')", admin)
        for name, page in (('index.html', index), ('admin.html', admin)):         # знак, приписанный к числу руками, — только у размеров и мест на странице
            self.assertEqual([x.strip() for x in page.splitlines() if "+ '%'" in x and not re.search(r'\.style\.|\.animate\(|^const bzMvAt ', x)], [], name)

    def test_phrase_with_the_sign_takes_a_bare_number(self):
        """Во фразу, где у места стоит знак процента («герою — {1}% бонусов»), страница ставит число без знака: по-турецки знак — перед
        местом, и из «100% → 125» выходило «%100% → 125». Прежнее и новое число — фразой с двумя местами."""
        for name in CODE:
            for line in read(HERE / 'static' / name).splitlines():
                for m in re.finditer(r"T\('[^']*\{\d\}%[^']*'", line):
                    put = line[m.end():].split("T('")[0]
                    self.assertNotRegex(put, "'[^']*%[^']*'", '%s: %s' % (name, line.strip()))
        for key, said in json.loads(read(i18n.LANG_DIR / 'tr.json'))['texts'].items():
            for place in re.findall(r'(\{\d\})%', key):
                self.assertRegex(said, r'%[−+]?(\{\d\},)?' + re.escape(place), key)


class CaseTest(unittest.TestCase):
    """Название внутри строки со строчной буквы — одним правилом языка (поле case его файла): у программы (i18n.low) и у
    страниц (lowName). Было: по-английски «energy Shield», «level of Minion Skills» (строчной становилась только первая
    буква названия из игры), по-немецки «energieschild», «nebenhand» (существительное — со строчной)."""

    def test_every_language_names_its_rule(self):
        """Файл каждого языка называет своё правило: по-немецки существительное пишут с прописной, в японском, корейском и
        тайском заглавных букв нет — keep; турецкий клиент пишет название игры внутри строки с прописной («Ateş Direncine»,
        «Büyü Hasarı»), а строчные I и İ у турецкого свои (ı, i) — keep; остальные пишут название внутри строки строчными —
        lower. Странице правило приходит вместе со словарём (page)."""
        rules = {x['code']: i18n.table(x['code']).get('case') for x in i18n.languages()}
        self.assertEqual(rules, {'en': 'lower', 'ru': 'lower', 'fr': 'lower', 'es': 'lower', 'pt': 'lower',
                                 'de': 'keep', 'ja': 'keep', 'ko': 'keep', 'th': 'keep', 'tr': 'keep'})
        for code, rule in rules.items():
            self.assertEqual((i18n.case_rule(code), i18n.page(code)['case']), (rule, rule), code)

    def test_low(self):
        """lower — строчными целиком; сокращение, слово с цифрой и одна заглавная буква внутри (номер) — как есть; keep —
        как есть."""
        for text, lang, want in (
                ('Energy Shield', 'en', 'energy shield'), ('Level of Minion Skills', 'en', 'level of minion skills'),
                ('Ring 1', 'en', 'ring 1'), ('ES', 'en', 'ES'), ('T13 Map', 'en', 'T13 map'), ('Sceptre II', 'en', 'sceptre II'),
                ('Sceptre I', 'en', 'sceptre I'), ('A unique item', 'en', 'a unique item'),
                ('Nível das Habilidades de Lacaios', 'pt', 'nível das habilidades de lacaios'),
                ("Bouclier d'énergie", 'fr', "bouclier d'énergie"), ('Энергетический щит', 'ru', 'энергетический щит'),
                ('Energieschild', 'de', 'Energieschild'), ('Stufe der Kreaturen-Fertigkeiten', 'de', 'Stufe der Kreaturen-Fertigkeiten'),
                ('Strength', 'th', 'Strength'), ('ES', 'ja', 'ES'), ('', 'en', ''), (None, 'en', None),
                ('Işık Yarıçapı', 'tr', 'Işık Yarıçapı'), ('İşlenmemiş Yetenek Taşı', 'tr', 'İşlenmemiş Yetenek Taşı')):
            self.assertEqual(i18n.low(text, lang), want, (text, lang))

    def test_word_found_by_its_capital(self):
        """Слово со строчной, найденное по прописной («вторая рука» по слову плана «Вторая рука», «энергетический щит» по
        названию стата из каталога, «кольцо 1» по образцу «Кольцо 1»), — по правилу языка страницы; с прописной по слову
        со строчной («Любой») — с прописной на любом языке."""
        cat = {'lang': {'ru': {'statNames': {'es': ['Энергетический щит', 'Энергощит']}},
                        'en': {'statNames': {'es': ['Energy Shield', 'Energy Shield']}},
                        'de': {'statNames': {'es': ['Energieschild', 'Energieschild']}},
                        'pt': {'statNames': {'es': ['Escudo de Energia', 'Esc. de Energia']}},
                        'ja': {'statNames': {'es': ['エナジーシールド', 'ES']}}}, 'areas': {}}
        for lang, want in (('en', ['off hand', 'energy shield', 'ring 1', 'Any']),
                           ('de', ['Nebenhand', 'Energieschild', 'Ring 1', 'Beliebig']),
                           ('pt', ['mão secundária', 'escudo de energia', 'anel 1', 'Qualquer']),
                           ('ja', ['オフハンド', 'エナジーシールド', '指輪1', '任意'])):
            n = i18n.Names(lang, cat)
            self.assertEqual([n.of(x) for x in ('вторая рука', 'энергетический щит', 'кольцо 1', 'Любой')], want, lang)
        # подпись цели по стату («энергетический щит: от 200») и слот во фразе («сейчас: вторая рука»)
        de, en = i18n.Names('de', cat), i18n.Names('en', cat)
        self.assertEqual((de.of('энергетический щит: от 200'), en.of('энергетический щит: от 200')),
                         ('Energieschild: ab 200', 'energy shield: from 200'))
        self.assertEqual(i18n.to(tr('слот «%s»') % 'вторая рука', 'de', de), i18n.to(tr('слот «%s»') % 'Вторая рука', 'de', de))

    def test_plan_words_keep_the_case_of_the_source(self):
        """Слово плана, записанное по-русски строчными («энергощит шлема», «уровень умений приспешников», «плавник»), на языке,
        где название внутри строки пишут строчными, — тоже строчными: «helmet energy shield», а не «helmet Energy Shield»
        (так переводчик списал название из игры). Слово с именем собственным («Болото Азак») — как переведено; строка
        свойства игры с числом («5% increased Experience gain») — текстом игры."""
        for x in i18n.languages():
            code = x['code']
            if code == i18n.SOURCE or i18n.case_rule(code) != 'lower':
                continue
            for key, text in i18n.table(code)['plan'].items():
                if key == key.lower() and not re.search(r'\d', key):
                    self.assertEqual(i18n.low(text, code), text, '%s: %r -> %r' % (code, key, text))

    def test_craft_takes_the_same_rule(self):
        """«Крафт» пишет имя стата внутри фразы тем же правилом (craftplan.Game.low)."""
        import craftplan
        for lang, text, want in (('en', 'Level of Minion Skills', 'level of minion skills'), ('de', 'Energieschild', 'Energieschild'),
                                 ('th', 'Strength', 'Strength'), ('ru', 'Уровень умений приспешников', 'уровень умений приспешников')):
            self.assertEqual(craftplan.Game({}, lang).low(text), want, lang)

    def test_attribute_words_are_the_games(self):
        """Атрибут коротко (кнопки «+5 сила», «У героя: сила 25 · ловк 30 · инт 40») и полностью («атрибуты без предметов:
        сила 25 · ловкость 30 · интеллект 40») — разные ключи: по-русски короткое «сила» — то же слово, что полное, а игра на
        других языках пишет короче («Str», «For», «Fue»). Было: по-английски «str 25 · Dexterity 30 · Intelligence 40», по-
        французски кнопка «+5 Force» рядом с «+5 Dex». Короткое слово — короткое слово игры (таблица строк игры:
        SupportGemCountShort*, слой языка каталога words), полное — название стата из каталога (statNames)."""
        admin = read(HERE / 'static' / 'admin.html')
        keys = {name: set(re.findall(r"T\('([^']+)'\)", re.search(r'const %s = \{[^\n]*\};' % name, admin).group()))
                for name in ('ATTR_WORD', 'ATTR_FULL')}
        self.assertEqual(keys['ATTR_WORD'] & keys['ATTR_FULL'], set())
        cur = HERE.parent / 'catalog' / 'data' / 'current.txt'
        if not cur.is_file():
            self.skipTest('нет каталога данных игры')
        ver = cur.read_text(encoding='utf-8').strip()
        for x in i18n.languages():
            path = HERE.parent / 'catalog' / 'data' / ver / ('lang-%s.json' % x['code'])
            if x['code'] == i18n.SOURCE or not path.is_file():
                continue
            cat, texts = json.loads(path.read_text(encoding='utf-8')), i18n.table(x['code'])['texts']
            for aid, short, full in (('str', 'сила', 'сила##полное'), ('dex', 'ловк', 'ловкость'), ('int', 'инт', 'интеллект')):
                self.assertEqual(texts[short].casefold(), cat['words'][aid][-1].casefold(), (x['code'], short))
                self.assertEqual(texts[full].casefold(), cat['statNames'][aid][0].casefold(), (x['code'], full))

    def test_pages_take_the_rule_from_the_language(self):
        """Страницы пишут название со строчной одним правилом — lowName по правилу из словаря языка (I18N.case), как
        программа; своего правила под язык («I18N.lang === 'de'») у них нет."""
        for name in PAGES:
            html = read(HERE / 'static' / name)
            self.assertIn('const lowName = s =>', html, name)
            self.assertIn("I18N.case === 'keep'", html, name)
            self.assertNotIn("I18N.lang === 'de'", html, name)


if __name__ == '__main__':
    unittest.main()
