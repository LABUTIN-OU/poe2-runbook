# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Где берут вставки, что не падают просто так: идолы, руны мегалитов, ядра душ и прочие. Герою, которому такая вставка дала бы больше всех, что
падают вокруг, окно F2 и «Крафт» говорят, что искать и где (invest.Measure.inserts): шагом она не бывает, пока её нет на руках (слова автора
31.12.2026: «главное чтобы этот совет не заблокировал действия дальше… но я должен понимать что мне искать»).

Источник — poe2wiki, столбец «Additional drop restrictions» страниц Idol, Rune и Soul core (31.12.2026). Свойство монстра, с которого падает обычный
идол, — словами игры на каждом языке клиента (Mods, SpiritOfThe…Possessed: данные 1.0.1.2.2): его игрок видит под именем монстра. Так же и термины
TERMS (KeywordPopups). Прочие места — английскими именами игры: на язык страницы их переводит craftplan.Game. О вставке, чьего места здесь нет,
программа молчит: «ищи неизвестно где» — не совет."""
import i18n
from i18n import tr

# обычный идол -> свойство монстра, в которого вселился его дух
SPIRITS = {
    'Owl Idol': {'en': 'Hunted by the Winter Owl', 'ru': 'Преследуем Зимней совой', 'de': 'Gejagt von der Wintereule', 'fr': "Chassé par le Hibou de l'hiver", 'es': 'Cazado por el Búho del invierno', 'pt': 'Caçado pela Coruja das Estepes', 'ja': '冬のフクロウに狩られし者', 'ko': '겨울 올빼미에게 사냥당하는', 'th': 'นกฮูกเหมันต์ไล่ล่า', 'zh-Hant': '受冬鴞獵殺', 'tr': 'Kış Baykuşu Tarafından Avlanan'},
    'Snake Idol': {'en': 'Hunted by the Ancient Serpent', 'ru': 'Преследуем Древним змеем', 'de': 'Gejagt von der Uralten Schlange', 'fr': 'Chassé par le Serpent antique', 'es': 'Cazado por la Serpiente antigua', 'pt': 'Caçado pela Serpente Antiga', 'ja': '古代の蛇に狩られし者', 'ko': '고대 독사에게 사냥당하는', 'th': 'งูใหญ่โบราณไล่ล่า', 'zh-Hant': '受遠古蝮蛇獵殺', 'tr': 'Kadim Yılan Tarafından Avlanan'},
    'Primate Idol': {'en': 'Hunted by the Howling Ape', 'ru': 'Преследуем Ревущей обезьяной', 'de': 'Gejagt vom Brüllenden Affen', 'fr': 'Chassé par le Singe hurleur', 'es': 'Cazado por el Primate aullador', 'pt': 'Caçado pelo Símio Uivante', 'ja': '吠える猿に狩られし者', 'ko': '울부짖는 유인원에게 사냥당하는', 'th': 'วานรหอนเห่าไล่ล่า', 'zh-Hant': '受咆嗥狂猿獵殺', 'tr': 'Uluyan Maymun Tarafından Avlanan'},
    'Bear Idol': {'en': 'Hunted by the Great Bear', 'ru': 'Преследуем Великим медведем', 'de': 'Gejagt vom Großbären', 'fr': "Chassé par l'Ours majestueux", 'es': 'Cazado por el Gran oso', 'pt': 'Caçado pelo Grande Urso', 'ja': '大熊に狩られし者', 'ko': '큰곰에게 사냥당하는', 'th': 'หมีใหญ่ไล่ล่า', 'zh-Hant': '受巨熊獵殺', 'tr': 'Büyük Ayı Tarafından Avlanan'},
    'Boar Idol': {'en': 'Hunted by the Frenzied Boar', 'ru': 'Преследуем Бешеным кабаном', 'de': 'Gejagt vom Rasenden Eber', 'fr': 'Chassé par le Sanglier frénétique', 'es': 'Cazado por el Jabalí frenético', 'pt': 'Caçado pelo Javali Frenético', 'ja': '狂える猪に狩られし者', 'ko': '격분한 멧돼지에게 사냥당하는', 'th': 'หมูป่าคลั่งไล่ล่า', 'zh-Hant': '受狂暴野豬獵殺', 'tr': 'Coşkulu Domuz Tarafından Avlanan'},
    'Ox Idol': {'en': 'Hunted by the Raging Ox', 'ru': 'Преследуем Свирепым быком', 'de': 'Gejagt vom Wütenden Ochsen', 'fr': 'Chassé par le Bœuf enragé', 'es': 'Cazado por el Buey rabioso', 'pt': 'Caçado pelo Boi Furioso', 'ja': '怒れる牛に狩られし者', 'ko': '격노하는 소에게 사냥당하는', 'th': 'วัวดุไล่ล่า', 'zh-Hant': '受怒牛獵殺', 'tr': 'Hiddetli Öküz Tarafından Avlanan'},
    'Wolf Idol': {'en': 'Hunted by the Noble Wolf', 'ru': 'Преследуем Благородным волком', 'de': 'Gejagt vom Edlen Wolf', 'fr': 'Chassé par le Loup noble', 'es': 'Cazado por el Lobo noble', 'pt': 'Caçado pelo Lobo Nobre', 'ja': '高貴なる狼に狩られし者', 'ko': '고귀한 늑대에게 사냥당하는', 'th': 'หมาป่าแสนสง่าไล่ล่า', 'zh-Hant': '受高貴之狼獵殺', 'tr': 'Soylu Kurt Tarafından Avlanan'},
    'Stag Idol': {'en': 'Hunted by the Fabled Stag', 'ru': 'Преследуем Сказочным оленем', 'de': 'Gejagt vom Sagenumwobenen Hirsch', 'fr': 'Chassé par le Cerf légendaire', 'es': 'Cazado por el Ciervo legendario', 'pt': 'Caçado pelo Cervo Lendário', 'ja': '伝説の牡鹿に狩られし者', 'ko': '전설적인 수사슴에게 사냥당하는', 'th': 'กวางในตำนานไล่ล่า', 'zh-Hant': '受傳說公鹿獵殺', 'tr': 'Efsanevi Geyik Tarafından Avlanan'},
    'Cat Idol': {'en': 'Hunted by the Wild Cat', 'ru': 'Преследуем Дикой кошкой', 'de': 'Gejagt von der Wildkatze', 'fr': 'Chassé par le Chat sauvage', 'es': 'Cazado por el Gato salvaje', 'pt': 'Caçado pelo Felino Selvagem', 'ja': '野生の猫に狩られし者', 'ko': '야생 고양이에게 사냥당하는', 'th': 'แมวป่าไล่ล่า', 'zh-Hant': '受野貓獵殺', 'tr': 'Vahşi Kedi Tarafından Avlanan'},
    'Rabbit Idol': {'en': 'Hunted by the Spring Hare', 'ru': 'Преследуем Весенним зайцем', 'de': 'Gejagt vom Frühlingshasen', 'fr': 'Chassé par le Lièvre bondissant', 'es': 'Cazado por la Liebre de la primavera', 'pt': 'Caçado pela Lebre da Primavera', 'ja': '春の兎に狩られし者', 'ko': '봄 산토끼에게 사냥당하는', 'th': 'กระต่ายป่าฤดูใบไม้ผลิไล่ล่า', 'zh-Hant': '受春兔獵殺', 'tr': 'Bahar Tavşanı Tarafından Avlanan'},
    'Fox Idol': {'en': 'Hunted by the Cunning Fox', 'ru': 'Преследуем Хитрой лисой', 'de': 'Gejagt vom Schlauen Fuchs', 'fr': 'Chassé par le Renard rusé', 'es': 'Cazado por el Zorro astuto', 'pt': 'Caçado pela Raposa Astuta', 'ja': '狡猾な狐に狩られし者', 'ko': '교활한 여우에게 사냥당하는', 'th': 'จิ้งจอกเจ้าเล่ห์ไล่ล่า', 'zh-Hant': '受狡狐獵殺', 'tr': 'Kurnaz Tilki Tarafından Avlanan'},
}
TERMS = {
    'spirit': {'en': 'Azmeri Spirit', 'ru': 'Дух азмири', 'de': 'Azmeri-Geist', 'fr': 'Esprit azmérien', 'es': 'Espíritu azmeri', 'pt': 'Espírito Azmeri', 'ja': 'アズメリの精霊', 'ko': '아즈메리 혼백', 'th': 'วิญญาณแอสเมรี', 'zh-Hant': '阿茲莫里魂靈', 'tr': 'Azmeri Ruhu'},
    'remnant': {'en': 'Verisium Remnant', 'ru': 'Веризиевый реликт', 'de': 'Verisium-Relikt', 'fr': 'Vestige de Vérisium', 'es': 'Remanente de verisium', 'pt': 'Vestígio de Verísio', 'ja': 'ヴェリシウムレムナント', 'ko': '베리시움 잔류물', 'th': 'ซากอารยธรรมเวรีเซียม', 'zh-Hant': '維里西姆遺物', 'tr': 'Verisyum Kalıntısı'},
}
MEGALITHS, CHAOS, BODACH, ABERRATION, RITES = 'The Ezomyte Megaliths', 'The Trial of Chaos', 'The Bodach', 'The Aberration', 'Mysterious Rites'
PLACES = {
    MEGALITHS: ('Greater Rune of Alacrity', 'Greater Rune of Leadership', 'Greater Rune of Nobility', 'Greater Rune of Tithing'),
    BODACH: ('Carved Cunning', 'Carved Majesty', 'Carved Mischief', 'Carved Tenacity'),
    ABERRATION: ('Emergent Instinct', 'Emergent Possibility', 'Emergent Protection', 'Emergent Vigour'),
    RITES: ('Idol of the Martyr', 'Idol of the Pharisee', 'Idol of the Sycophant'),
}
AT = {name: place for place, names in PLACES.items() for name in names}
# руны, что дают рунотворческие комбинации веризиевого реликта (экспедиция)
REMNANT = {'%s%s Rune' % (step, kind) for step in ('', 'Lesser ', 'Greater ') for kind in ('Ward', 'Charging')} | {
    'Rune of ' + x for x in ('Accumulation', 'Confrontation', 'Consistency', 'Culmination', 'Foundations', 'Liberation', 'Reach', 'Renown', 'the Blossom', 'the Hunt',
                             'the Prism', 'Vital Flame', 'Vitality')} | {
    x + ' of Aldur' for x in ('Betrayal', 'Breath', 'Passion', 'Ire')} | {
    'Masterwork Rune', "Astrid's Creativity", "Serle's Triumph", "Vorana's Carnage", "Cadigan's Epiphany", "Katla's Gloom", "Thrud's Might", "Kolr's Hunt",
    "Aldur's Legacy", "Medved's Tending", "Uhtred's Sidereus"}
REMNANT_OF = ('Warding Rune of ', 'Ancient Rune of ')


def _type(cat, name):
    """Вид вставки по данным гнёзд каталога: Rune, SoulCore, Idol…"""
    got = cat.get('_insert_types')
    if got is None:
        got = cat['_insert_types'] = {a.get('name'): a.get('type') for a in (cat.get('augments') or {}).values()}
    return got.get(name)


def where(game, name):
    """Где берут вставку name (английское название) — именами игры на языке страницы (game — craftplan.Game); None — места программа не знает."""
    said = lambda words: i18n.Raw(words.get(game.lang) or words['en'])        # noqa: E731
    if name in SPIRITS:
        return i18n.join(' · ', [said(TERMS['spirit']), i18n.quoted([said(SPIRITS[name])])])
    if name in AT:
        return game.name(AT[name])
    if name in REMNANT or name.startswith(REMNANT_OF):
        return said(TERMS['remnant'])
    kind = _type(game.cat, name)
    if kind == 'SoulCore':
        return game.name(CHAOS)
    if kind == 'Idol':          # прочие идолы — с монстров, в которых вселился дух азмири, в зонах 65-го уровня и выше
        return i18n.join(' · ', [said(TERMS['spirit']), tr('Карты')])
    # руны эндгейма («Руна воли Великого волка»): падают в любой зоне от 65-го уровня, но вставить можно одну — в шаги «Крафта» такие не
    # идут (Desk.insert_falls), а искать их стоит: хватит ли предела, смотрит invest.Measure._inserts (sockets.spent)
    part = (game.cat.get('craft') or {}).get('sockets') or {}
    if name in (part.get('zone') or ()) and name in (part.get('limit') or ()):
        return tr('Карты')
    return None
