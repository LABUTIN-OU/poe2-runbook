# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Раздел «Боссы»: удары напарников босса.

Напарник — второй боец того же боя со своим телом и своими приёмами: Эсси (Essie) у Паулиуса (Paulius). Расчёт брал умения самого
босса, и до 25.12.2026 её ударов не было ни на сайте, ни в программе. Кто чей напарник, какие удары его и на каких записях боёв они
видны, названо в ручном слое (manual.json, partners). Проверяется: чьей силой и с чьей красной вспышкой он бьёт, что прежние удары
босса от него не меняются, что его удар везде подписан его именем и что запись, которой таблицы игры не верны, удара не даёт и
названа. Все карточки — в KNOWN: появилась, пропала или изменилась одна — тест называет её.
Правила — work/site/tools/bosses/RULES.md, «Напарники босса».

Запуск: python -X utf8 -m unittest catalog.test_boss_partners"""
import html as htmllib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_bosses  # noqa: E402
import test_boss_helpers as base  # noqa: E402  (игра для проверки: Game, attack, launch, attacks)
import test_boss_pieces as pieces  # noqa: E402  (pages.py и check.py раздела)
import test_boss_strength as power  # noqa: E402  (чары: spell)

ROOT, SRC, VERSION, calc, there = base.ROOT, base.SRC, base.VERSION, base.calc, base.there
attack, launch, attacks, spell, BOSS = base.attack, base.launch, base.attacks, power.spell, base.BOSS
MATE = 'Metadata/Monsters/Test/Mate'
LANGS = [{'code': 'ru', 'dir': 'ru/'}, {'code': 'en', 'dir': ''}]
# Все карточки напарников на 1.0.1.2.2: страница, удар, перезарядка, вид удара и ответы «уклонение, блок, кувырок» (+ спасает, − нет,
# ? не найдено), урон на нижнем уровне страницы — верх каждого типа; после «+» — что стоит рядом в той же карточке. Сверено с записями
# боёв 25.12.2026
KNOWN = '''
acheron | veil-demon-beam | 0 | beam ++− | lightning 296 physical 168
acheron | veil-demon-nova | 0 | strike +++ | lightning 80 physical 160
nero | veil-demon-beam | 0 | beam ++− | lightning 245 physical 139
nero | veil-demon-nova | 0 | strike +++ | lightning 66 physical 133
paulius | essie-basic-proj | 7 | strike +++ | lightning 128
paulius | essie-delayed-blast | 22 | area ??− | lightning 1139
paulius | essie-projectile-impact | 0 | unknown ??? | lightning 166 physical 61
paulius | essie-shield-throw | 18 | area −−− | lightning 574 + physical 526
paulius | essie-tantrum-rectangle-slam | 0 | area −−− | lightning 574
paulius | essie-tantrum-slam | 0 | area −−− | lightning 1275
paulius | essie-tantrum-statue-pulse | 0 | area ??− | chaos 697
yama-the-white | doubles-projectile | 0 | roll ??+ | chaos 233
yama-the-white | doubles-totem-slam | 0 | area ??− | chaos 511 physical 340
yama-the-white-map | doubles-projectile | 0 | roll ??+ | chaos 421
yama-the-white-map | doubles-totem-slam | 0 | area ??− | chaos 930 physical 620
'''


def partners(*hits, who=MATE, ids=(BOSS,), key='mate', **more):
    """Ручной слой с одним напарником: hits — (ключ и имя удара, умения) или готовая запись удара."""
    rows = [h if isinstance(h, dict) else {'key': h[0].lower(), 'name': h[0], 'pieces': h[1]} for h in hits]
    return {'partners': [dict({'ids': list(ids), 'who': who, 'key': key, 'short': 'mate.short', 'hits': rows, 'why': '…', 'seen': '…'},
                              **more)]}


class Bodies(base.Game):
    """Та же игра, но красная вспышка — на теле того, чьё это умение: flash — {монстр: умения}."""

    flash = {}

    def mark(self, mid, sid):
        return sid in self.flash.get(mid, ())

    def shown(self, mid, sid):
        return not self.mark(mid, sid)

    def no_red(self, mid):
        return not self.flash.get(mid)

    def red_clips(self, mid, sid=None):
        return {s for s in self.flash.get(mid, ()) if sid in (None, s)}


@there
class HitTest(unittest.TestCase):
    """Удар напарника — своя карточка на странице босса."""

    OWN = [attack('GAGolemSlam', cd=4), launch('EASGolemCall', 'empty_action_spell')]

    def test_the_strength_is_its_own(self):
        """Атака — множителем самого напарника (50 %), а не босса (200 %), на каждом уровне боя; чары — 0,67. Карточка — его: монстр он,
        ключ начинается ключом записи, перезарядка своя."""
        got, count = attacks(self.OWN, {}, {MATE: [attack('GAMateWhip', cd=3), spell('GSMateBurst', high=150)]},
                             partners(('Whip', ['GAMateWhip']), ('Burst', ['GSMateBurst'])))
        self.assertEqual(list(got), ['slam', 'mate-whip', 'mate-burst'])
        whip = got['mate-whip']
        self.assertEqual({lv: e['types'] for lv, e in whip['levels'].items()},
                         {'10': {'physical': [500, 500]}, '20': {'physical': [1000, 1000]}})
        self.assertEqual(got['mate-burst']['levels']['10']['types']['physical'][1], round(150 * 3.885209 * 0.67, 2))
        self.assertEqual((whip['monster'], whip['mate'], whip['cd'], whip['name']), (MATE, MATE, 3, 'Whip'))
        self.assertEqual((count['placed'], count['silent'], count['unplaced'], count['lost']), (3, 1, [], []))

    def test_the_other_hits_do_not_change(self):
        """Прежние удары босса — те же до последнего поля и стоят первыми, хотя у напарника умение с теми же словами, а то и то же самое."""
        kit = {MATE: [attack('GSGolemSlam', percent=300), attack('GAGolemSlam')]}
        plain = attacks(self.OWN, {}, {})[0]
        got, _count = attacks(self.OWN, {}, kit, partners(('Slam', ['GSGolemSlam', 'GAGolemSlam'])))
        self.assertEqual({k: a for k, a in got.items() if not a.get('mate')}, plain)
        self.assertEqual(list(got), ['slam', 'mate-slam'])
        self.assertEqual(got['mate-slam']['levels']['10']['types'], {'physical': [1500, 1500]})

    def test_whose_red_flash(self):
        """Красная вспышка — на теле того, кто бьёт: у босса она напарнику блока не запрещает, и наоборот."""
        def answers(**flash):
            T = Bodies({BOSS: (200, 0, self.OWN), MATE: (50, 0, [attack('GAMateWhip')])}, {})
            T.flash = {{'boss': BOSS, 'mate': MATE}[k]: {v} for k, v in flash.items()}
            got = calc.attacks_of(T, {'ids': [BOSS], 'levels': {'list': [10]}}, partners(('Whip', ['GAMateWhip'])))[0]
            return [a['def'] for a in got]
        self.assertEqual(answers(), [[1, 1, 0], [1, 1, 0]])
        self.assertEqual(answers(boss='GAGolemSlam'), [[0, 0, 0], [1, 1, 0]])
        self.assertEqual(answers(mate='GAMateWhip'), [[1, 1, 0], [0, 0, 0]])

    def test_a_beam_a_word_and_a_note(self):
        """Поля записи удара — те же, что у ручных ударов: чем бьёт (луч), что слышно, пояснение."""
        hit = {'key': 'ray', 'name': 'Beam', 'pieces': ['GAMateRay'], 'how': 'beam', 'hear': 'mate.hear', 'note': 'mate.note'}
        ray = attacks(self.OWN, {}, {MATE: [attack('GAMateRay')]}, partners(hit))[0]['mate-ray']
        self.assertEqual((ray['avoid'], ray['levels']['10']['how'], ray['hear'], ray['note']), ('beam', 'beam', 'mate.hear', 'mate.note'))

    def test_a_doubt_of_the_partner(self):
        """Стат урона из файла тела напарника, которого формулы не знают: число под сомнением — удар в «Других приёмах», и чей он, там
        видно. Увеличение урона из файла тела — у того, чьё это тело."""
        def run(**body):
            T = base.Game({BOSS: (200, 0, self.OWN), MATE: (50, 0, [attack('GAMateWhip')])}, {}, bodies=body)
            row = {'ids': [BOSS], 'levels': {'list': [10, 20]}}
            shown, _hand, held, _count = calc.attacks_of(T, row, partners(('Whip', ['GAMateWhip'])))
            return shown, [calc.held(a, row) for a in held]
        shown, held = run(**{MATE: {'monster_rarity_damage_+%_final': -70}})
        self.assertEqual(([a['key'] for a in shown], [a['key'] for a in held]), (['slam'], ['mate-whip']))
        self.assertEqual((held[0]['held'], held[0]['doubt'], held[0]['mate']), (True, ['monster_rarity_damage_+%_final'], MATE))
        for body, want in (({BOSS: {calc.INCREASED: 35}}, [2700, 500]), ({MATE: {calc.INCREASED: 40}}, [2000, 700])):
            self.assertEqual([a['levels']['10']['types']['physical'][0] for a in run(**body)[0]], want)

    def test_the_key_is_taken(self):
        """Ключ карточки уже есть на странице — стоп с именем: карточка молча не сливается с чужой."""
        own = self.OWN + [attack('GAGolemMateWhip')]
        with self.assertRaisesRegex(SystemExit, 'partners.*mate-whip.*Golem'):
            attacks(own, {}, {MATE: [attack('GAMateWhip')]}, partners(('Whip', ['GAMateWhip'])))

    def test_a_silent_skill_is_an_error(self):
        """Умение напарника с признаком урона, о котором запись молчит, — как кусок босса без места, и умение его невидимого помощника
        тоже; названное в not — нет."""
        kit = {MATE: [attack('GAMateWhip'), attack('GAMateRoot'), launch('MDMateFan'), launch('EASMate', 'empty_action_spell')],
               'Head': [attack('GAHeadRay')]}
        say = lambda **more: attacks(self.OWN, {'MDMateFan': 'Head'}, kit, partners(('Whip', ['GAMateWhip']), **more))[1]['unplaced']
        self.assertEqual(sorted(say()), ['GAHeadRay', 'GAMateRoot'])
        self.assertEqual(say(**{'not': {'GAMateRoot': 'в бою нет', 'GAHeadRay': 'в бою нет'}}), [])

    def test_the_game_has_changed(self):
        """Напарника или его умения в таблицах нет — этого удара на странице нет, хотя бы другой кусок и остался, а чего не хватает,
        названо; другие его удары стоят."""
        kit = {MATE: [attack('GAMateWhip'), attack('GAMateStomp')]}
        got, count = attacks(self.OWN, {}, kit, partners(('Whip', ['GAMateWhip']), ('Root', ['GAMateStomp', 'GAMateRoot'])))
        self.assertEqual((list(got), count['lost']), (['slam', 'mate-whip'], [(MATE, ['GAMateRoot'])]))
        got, count = attacks(self.OWN, {}, kit, partners(('Whip', ['GAMateWhip']), who='Metadata/Monsters/Test/Gone'))
        self.assertEqual((list(got), count['lost']), (['slam'], [('Metadata/Monsters/Test/Gone', ['GAMateWhip'])]))
        # запись о другом боссе — не про этого
        got, count = attacks(self.OWN, {}, kit, partners(('Whip', ['GAMateWhip']), ids=['Other']))
        self.assertEqual((list(got), count['lost'], count['unplaced']), (['slam'], [], []))

    def test_forms_of_one_boss(self):
        """Босс из двух форм, и обе названы в записи: карточка напарника одна."""
        other = 'Metadata/Monsters/Test/Imp'
        T = base.Game({BOSS: (200, 0, [attack('GAGolemSlam')]), other: (100, 0, [attack('GAImpBite')]),
                       MATE: (50, 0, [attack('GAMateWhip')])}, {})
        row = {'ids': [BOSS, other], 'levels': {'list': [10]}, 'forms': True}
        got = calc.attacks_of(T, row, partners(('Whip', ['GAMateWhip']), ids=[BOSS, other]))[0]
        self.assertEqual([a['key'] for a in got], ['slam', 'bite', 'mate-whip'])


@there
class PageCheckTest(unittest.TestCase):
    """check.py: удар напарника — на странице каждого босса записи и под его именем."""

    def said(self, *cards):
        """Что скажет проверка о боссе BOSS с этими карточками, если запись говорит об ударе «Whip» его напарника."""
        out, sec = [], SimpleNamespace(bosses={'golem': {'ids': [BOSS], 'attacks': list(cards), 'others': []}})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'work' / 'site' / 'src' / 'bosses'
            folder.mkdir(parents=True)
            (folder / 'manual.json').write_text(json.dumps(partners(('Whip', ['GAMateWhip']))), encoding='utf-8')
            pieces.check.check_scene(Path(tmp), sec, lambda kind, text: out.append(text))
        return out

    def test_a_lost_hit_is_an_error(self):
        whip = {'name': 'Whip', 'pieces': ['GAMateWhip'], 'mate': MATE}
        self.assertEqual(self.said(whip), [])
        for cards in ((), (dict(whip, name='Slam'),), (dict(whip, pieces=['GAMateRoot']),), (dict(whip, mate='Other'),),
                      ({'name': 'Whip', 'pieces': ['GAMateWhip']},)):
            self.assertRegex(' '.join(self.said(*cards)), r'golem: the hit Whip of .*Mate \(manual.json, partners\)')


@there
class SavedTest(unittest.TestCase):
    """Записи ручного слоя, сохранённый расчёт, страницы сайта и файл ударов программы."""

    @classmethod
    def setUpClass(cls):
        cls.manual = base.read(SRC / 'manual.json')
        cls.sec = pieces.pages.Section(ROOT, LANGS)
        cls.bosses = cls.sec.bosses
        cls.mated = {slug: b for slug, b in cls.bosses.items() if b.get('mates')}
        cls.words = {p.name.split('.')[1]: base.read(p) for p in SRC.glob('words.*.json')}

    def test_every_record_is_proven(self):
        """У каждого напарника названо, чем доказано, что он из этого боя, и на каких записях игры 1.0 его удары видны; его удары — на
        каждой странице каждого босса записи, а у прочих боссов напарников нет."""
        self.assertTrue(self.manual['partners'])
        want = {}
        for x in self.manual['partners']:
            self.assertTrue(x['why'].strip() and x['hits'], x['who'])
            self.assertRegex(x['seen'], r'версии 1\.0.*YouTube: [\w-]{11}[ )]')
            self.assertTrue(all(x.get('not', {'': '.'}).values()), x['who'])
            for slug, b in self.bosses.items():
                if set(b['ids']) & set(x['ids']):
                    want.setdefault(slug, []).append(x['who'])
                    cards = {a['key']: a for a in base.cards(b) if a.get('mate') == x['who']}
                    self.assertEqual({k: (a['name'], a['pieces']) for k, a in cards.items()},
                                     {'%s-%s' % (x['key'], h['key']): (h['name'], h['pieces']) for h in x['hits']}, slug)
        self.assertEqual({s: [m['id'] for m in b['mates']] for s, b in self.mated.items()}, want)
        self.assertEqual({s for s, b in self.bosses.items() if any(a.get('mate') for a in base.cards(b))}, set(want))

    def test_the_name_on_every_language(self):
        """Имя напарника есть на каждом языке сайта и босса не повторяет: иначе по подписи не понять, за кем смотреть."""
        for slug, b in self.mated.items():
            for m in b['mates']:
                for code in self.sec.head['langs']:
                    name, short = (n[code] if isinstance(n, dict) else self.words[code]['manual'][n] for n in (m['name'], m['short']))
                    self.assertTrue(name.strip() and short.strip() and not name.startswith(('N/A', '[')), (slug, code))
                    self.assertNotIn(name, [p[code] for p in b['name']['parts']], (slug, code))

    def test_the_page_names_who_hits(self):
        """На странице удары босса — под его именем, удары напарника — под его, у каждого своя сетка; у прочих страниц подписей нет
        (кроме пар боссов). Проверка раздела называет карточку, которая стоит не под тем именем."""
        row = re.compile(r'<h3 class="hc-who">(.*?)</h3>|<article class="hc" id="atk-([^"]+)">')
        for lang in LANGS:
            for slug, b in self.mated.items():
                page = self.sec.boss_page(lang, slug, b)['body']
                under, now = {}, None
                for name, key in row.findall(page):
                    now = htmllib.unescape(name) or now
                    if key:
                        under.setdefault(now, []).append(key)
                (boss, own), (mate, his) = under.items()
                code = lang['code']
                self.assertEqual((boss, sorted(own)), (self.sec.boss_name(code, b), sorted(a['key'] for a in b['attacks'] if not a.get('mate'))))
                self.assertEqual((mate, sorted(his)), (self.sec.who_name(code, b, b['mates'][0]['id']),
                                                       sorted(a['key'] for a in b['attacks'] if a.get('mate'))))
                shell = '<meta http-equiv="Content-Security-Policy" content="">'

                def wrong(html):
                    out = []
                    pieces.check.check_page(self.sec, code, slug, shell + html, lambda kind, text: out.append(text))
                    return [t for t in out if 'stands under the name' in t]
                self.assertEqual(wrong(page), [])
                head = '<h3 class="hc-who">%s</h3>' % htmllib.escape(mate)
                self.assertEqual(page.count(head), 1)
                self.assertEqual(len(wrong(page.replace(head, ''))), len(his))
        for slug, b in self.bosses.items():
            if b['page'] and slug not in self.mated and len(b['name']['parts']) == 1:
                self.assertEqual(self.sec.whos(b), list(range(len(b['phases']))) if b.get('phases') else [None], slug)

    def test_a_hit_without_a_number(self):
        """Приём напарника без числа стоит в «Других приёмах» тоже под его именем, приёмы босса — первыми и без подписи. Без числа он
        бывает двояко: числа в расчёте нет или оно держится на правиле, которого ничто не подтвердило (rules)."""
        slug, b = max(self.mated.items(), key=lambda x: sum(bool(a.get('mate')) for a in x[1]['attacks']))
        mate = b['mates'][0]['id']
        lost, ruled = [a for a in b['attacks'] if a.get('mate')][:2]
        kept = dict(ruled, levels={lv: dict(e, rules=['…']) for lv, e in ruled['levels'].items()})
        out = dict(b, attacks=[kept if a is ruled else a for a in b['attacks'] if a is not lost],
                   others=[{'key': 'roar', 'name': lost['name'], 'pieces': [], 'cd': 0},
                           dict({k: v for k, v in lost.items() if k != 'levels'}, held=True, unknown=True)])
        page = self.sec.boss_page(LANGS[0], slug, out)['body'].split('id="others"')[1]
        self.assertEqual(re.findall(r'<h3 class="hc-who">(.*?)</h3>|<article class="hc" id="([^"]+)">', page),
                         [('', 'move-roar'), (htmllib.escape(self.sec.who_name('ru', b, mate)), ''), ('', 'atk-' + ruled['key']),
                          ('', 'atk-' + lost['key'])])

    def test_the_program_names_who_hits(self):
        """В программе у удара одна строка: имя напарника стоит перед названием удара, на каждом языке; удары босса — без подписи."""
        body, _count = build_bosses.build(ROOT, VERSION)
        for slug, b in self.mated.items():
            names = {x['key']: dict(zip(body['langs'], body['names'][x['n']])) for x in body['bosses'][slug]['attacks']}
            for a in b['attacks']:
                for code, name in names[a['key']].items():
                    said = [self.words[code]['manual'][m['short']] for m in b['mates'] if m['id'] == a.get('mate')]
                    self.assertEqual(re.match(r'(.+?)\s?[:：]', name).group(1) if said else name, said[0] if said else name.split(':')[0],
                                     (slug, a['key'], code))

    def test_what_is_heard_is_said_in_the_game(self):
        """Реплика перед ударом — словами клиента на каждом языке; имя Эсси коротко и имя «Владыки Завесы» — тоже из него."""
        dat = ROOT / 'catalog' / 'sources' / VERSION / 'dat'
        if not (dat / 'NPCTextAudio.json.gz').is_file():
            self.skipTest('нет реплик клиента (catalog/sources/%s/dat)' % VERSION)
        audio, npcs = (base.read(dat / (n + '.json.gz'))['columns'] for n in ('NPCTextAudio', 'NPCs'))
        # в реплике клиента опечатка — на странице слово написано верно
        fixed = {'Rejoinez-nous': 'Rejoignez-nous'}
        for code, words in self.words.items():
            said = set()
            for text in audio['Text'][code]:
                for part in re.findall(r'\{([^{}]*)\}', text or '') or [text or '']:       # «<if:MS>{Ты недостоин!}<elif:FS>{…}»
                    said.add(re.sub(r'\s+', '', part.replace('’', "'")))
            for bad, good in fixed.items():
                said |= {t.replace(bad, good) for t in said if bad in t}
            for key in {h['hear'] for x in self.manual['partners'] for h in x['hits'] if h.get('hear')}:
                text = re.sub(r'\s+', ' ', words['manual'][key])
                quotes = re.findall(r'«\s?(.+?)\s?»|“(.+?)”|„(.+?)“|「(.+?)」|‘(.+?)’', text)
                self.assertTrue(quotes, (code, key))
                for q in map(''.join, quotes):
                    rest = re.sub(r'\s+', '', q.replace('’', "'"))
                    while rest:                                   # в одних кавычках бывает и несколько реплик подряд: «ПОЧЕМУ! НЕ ПОСМЕЕШЬ! ТЫ!»
                        one = max((t for t in said if t and rest.startswith(t)), key=len, default='')
                        self.assertTrue(one, (code, key, q))
                        rest = rest[len(one):]
            essie = npcs['Id'].index('Metadata/Monsters/EssiePaulius/EssiePaulius_Essie')
            self.assertEqual(words['manual']['essie.short'], npcs['ShortName'][code][essie], code)
            self.assertIn(words['manual']['veil.name'], audio['Text'][code][audio['Id'].index('Nero_P2_SpawnDemon_Random')], code)

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_the_light_of_the_frame(self):
        """Рамка карточки в списке — цвета стихии самого босса: молния и хаос Эсси Паулиуса не красят. А среди типов урона боя они есть."""
        order, _top, _kinds, el = self.sec.blows('paulius', self.bosses['paulius'])
        self.assertEqual((el, order), ('physical', ['physical', 'lightning', 'chaos']))

    @unittest.skipUnless(VERSION == '1.0.1.2.2', 'числа — для 1.0.1.2.2')
    def test_every_card(self):
        """Все карточки напарников — ровно те, что в KNOWN."""
        def side(e):
            return ' '.join('%s %d' % (t, round(hi)) for t, (_lo, hi) in sorted(e['types'].items()))
        got = []
        for slug, b in self.mated.items():
            for a in base.cards(b):
                if a.get('mate'):
                    e = a['levels'][str(b['levels']['list'][0])]
                    got.append(' | '.join((slug, a['key'], '%g' % a['cd'], '%s %s' % (a['avoid'], ''.join({1: '+', 0: '−', None: '?'}[x] for x in a['def'])),
                                           ' + '.join(map(side, [e] + e.get('more', []))))))
        self.assertEqual(sorted(got), sorted(KNOWN.strip().splitlines()))


@there
class TablesTest(unittest.TestCase):
    """Сохранённый расчёт — против таблиц игры той же версии (они есть только у автора)."""

    @classmethod
    def setUpClass(cls):
        if not (ROOT / 'work' / 'bestiary' / 'gamedata' / VERSION).is_dir():
            raise unittest.SkipTest('нет таблиц игры %s (work/bestiary/gamedata)' % VERSION)
        cls.T = calc.Tables(VERSION, ROOT)
        cls.manual = base.read(SRC / 'manual.json')
        cls.bosses = base.read(SRC / ('calc-%s.json' % VERSION))['bosses']

    def test_the_former_hits_are_the_same(self):
        """Главное: напарники прибавили карточки пяти боссам и не изменили ни одной прежней ни у кого — ни числа, ни имени, ни ответа
        «Что спасает», ни порядка; у каждого умения напарника есть место или причина."""
        bare = {k: v for k, v in self.manual.items() if k != 'partners'}
        added = 0
        for slug, b in self.bosses.items():
            row = dict(b, forms=not any(a.get('who') is not None for a in base.cards(b)))
            if not calc.partners_of(row, self.manual):
                self.assertFalse(any(a.get('mate') for a in base.cards(b)), slug)
                continue
            was, _hand, held, _count = calc.attacks_of(self.T, row, bare)
            now, _hand, now_held, count = calc.attacks_of(self.T, row, self.manual)
            self.assertEqual([a for a in now if not a.get('mate')], was, slug)
            self.assertEqual([a for a in now_held if not a.get('mate')], held, slug)
            self.assertEqual((count['lost'], count['unplaced']), ([], []), slug)
            self.assertEqual([a['key'] for a in now], [a['key'] for a in b['attacks']], slug)
            added += len(now) - len(was)
        self.assertEqual(added, sum(bool(a.get('mate')) for b in self.bosses.values() for a in b['attacks']))
        self.assertGreater(added, 0)

    def test_the_number_is_of_the_partner(self):
        """Число удара на каждом уровне — умения самого напарника: его множитель, его строки уровней; у босса такого умения нет. Удар с
        sum — сумма кусков: осколок двойника Ямы и взрыв, который есть и у самого Ямы."""
        index, seen = self.T.effect_by_id(), 0
        for slug, b in self.bosses.items():
            for a in b['attacks']:
                if not a.get('mate'):
                    continue
                own = {x['id'] for mid in b['ids'] if self.T.variety(mid) for x in calc.Monster(self.T, mid).effects}
                self.assertEqual(bool(set(a['pieces']) & own), bool(a.get('sum')), (slug, a['key']))
                self.assertEqual(sorted(a['levels'], key=int), [str(lv) for lv in b['levels']['list']], slug)
                mate = calc.Monster(self.T, a['mate'])
                for lv, e in a['levels'].items():
                    each = [calc.total(p['types']) * p.get('centre', 1) for p in
                            (mate.piece(self.T.effect(index[i]), int(lv)) for i in a['pieces']) if p]
                    want = sum(each) if a.get('sum') else max(each)
                    self.assertAlmostEqual(calc.total(e['types']) / want, 1, delta=0.01, msg='%s %s %s' % (slug, a['key'], lv))
                    seen += 1
        self.assertGreater(seen, 0)

    def test_the_marks_know_the_partners(self):
        """Тело каждого напарника — в таблице красных меток: без неё удар с красной вспышкой обещал бы блок."""
        for x in self.manual['partners']:
            self.T.no_red(x['who'])         # нет в таблице — стоп с командой marks.py


if __name__ == '__main__':
    unittest.main()
