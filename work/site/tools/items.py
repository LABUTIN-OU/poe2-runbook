# -*- coding: utf-8 -*-
"""Item texts for the trial heroes in the game's own copy format (Ctrl+Alt+C) — in any language of the game client.

Every word and every number in them is the game's: the program's own writer of item copies (planner/itemtext.py) takes the
labels, classes, base names, properties and their tiers from the catalogue of game data. The items themselves are made up:
which base, which properties, how strong — HEROES below; a rare item's own name is made up too (in the game it is two
random words). Nothing of a real player's item is here.

    python -X utf8 items.py <project> <language code> [hero]        print the texts"""
import sys
from pathlib import Path

# The names of the rare items the pictures show, as the client of each language would call them: two words of the game's own
# table of rare names (Words: «Storm» + «Pendant», «Dusk» + «Talisman»), joined the way that language joins them — the Thai
# client has them in English. An item without a name here is called by its key and its name stands in no picture.
NAMES = {
    'amulet_new': {'en': 'Storm Pendant', 'ru': 'Бушующий кулон', 'de': 'Sturm-Anhänger', 'es': 'Colgante de tormenta', 'fr': 'Pendentif orageux',
                   'ja': '嵐のペンダント', 'ko': '태풍 펜던트', 'pt': 'Pingente do Temporal', 'th': 'Storm Pendant', 'tr': 'Fırtına Pandantif'},
    'amulet_worn': {'en': 'Dusk Talisman', 'ru': 'Сумрачный талисман', 'de': 'Dämmer-Talisman', 'es': 'Talismán de anochecer',
                    'fr': 'Talisman du crépuscule', 'ja': '夕暮れの護符', 'ko': '황혼 부적', 'pt': 'Talismã do Anoitecer', 'th': 'Dusk Talisman',
                    'tr': 'Alacakaranlık Talisman'},
}
# An item: base, rarity, item level (ilvl); quality — percent, sockets — how many, runes — what stands in them; rows — its
# properties: (kind of property in the game's table, the highest item level its tier may need, where in the tier's range the
# number stands: 0 — the lowest, 1 — the highest; and, when the property was not rolled, how it came: desecrated, crafted,
# fractured); anoint — the node of the passive tree an amulet is anointed with (its name in the anointment table).
HEROES = {
    # act 1, level 10: the step «Hunting Grounds», every place filled with what the first act gives
    'act1': {
        'wand': {'base': 'Withered Wand', 'rarity': 'normal', 'ilvl': 4},
        'sceptre': {'base': 'Rattling Sceptre', 'rarity': 'normal', 'ilvl': 6, 'spirit': 100},
        'helmet': {'base': 'Twig Circlet', 'rarity': 'normal', 'ilvl': 3},
        'body': {'base': 'Tattered Robe', 'rarity': 'normal', 'ilvl': 4},
        'gloves': {'base': 'Torn Gloves', 'rarity': 'normal', 'ilvl': 5},
        'boots': {'base': 'Straw Sandals', 'rarity': 'rare', 'ilvl': 7,
                  'rows': [('MovementVelocity', 7, 0), ('IncreasedMana', 7, 0.5), ('ColdResistance', 7, 0.3)]},
        'belt': {'base': 'Rawhide Belt', 'rarity': 'normal', 'ilvl': 6},
        'ring1': {'base': 'Lazuli Ring', 'rarity': 'rare', 'ilvl': 9,
                  'rows': [('IncreasedMana', 9, 0.3), ('ColdResistance', 9, 0.8), ('Intelligence', 9, 0.4)]},
        'ring2': {'base': 'Lazuli Ring', 'rarity': 'normal', 'ilvl': 8},
        'amulet': {'base': 'Azure Amulet', 'rarity': 'normal', 'ilvl': 7},
    },
    # maps, level 75: an energy shield caster — the find is better in damage and in survivability (the picture «answer»)
    'maps': {
        'staff': {'base': 'Rending Staff', 'rarity': 'rare', 'ilvl': 72,
                  'rows': [('GlobalIncreaseChaosSpellSkillGemLevelWeapon', 60, 0), ('StaffMoreSpellDamage', 46, 0.5), ('IncreasedCastSpeed', 45, 0.4),
                           ('Intelligence', 55, 0.5)]},
        'helmet': {'base': 'Magus Tiara', 'rarity': 'rare', 'ilvl': 72, 'quality': 20,
                   'rows': [('LocalEnergyShield', 54, 0.5), ('LocalEnergyShieldPercent', 54, 0.4), ('FireResistance', 60, 0.5), ('ColdResistance', 48, 0.5)]},
        'body': {'base': 'Vile Robe', 'rarity': 'rare', 'ilvl': 73, 'quality': 20,
                 'rows': [('LocalEnergyShield', 60, 0.3), ('LocalEnergyShieldPercent', 60, 0.5), ('LightningResistance', 60, 0.5), ('ChaosResistance', 56, 0.5)]},
        'gloves': {'base': 'Grim Gloves', 'rarity': 'rare', 'ilvl': 70, 'quality': 10,
                   'rows': [('LocalEnergyShield', 54, 0.2), ('LocalEnergyShieldPercent', 54, 0.4), ('ColdResistance', 60, 0.5), ('FireResistance', 36, 0.5)]},
        'boots': {'base': 'Bound Sandals', 'rarity': 'rare', 'ilvl': 71, 'quality': 20,
                  'rows': [('MovementVelocity', 70, 0), ('LocalEnergyShield', 54, 0.6), ('FireResistance', 60, 0.3), ('LightningResistance', 48, 0.5)]},
        'belt': {'base': 'Heavy Belt', 'rarity': 'rare', 'ilvl': 70,
                 'rows': [('IncreasedLife', 60, 0.4), ('ColdResistance', 48, 0.5), ('FireResistance', 36, 0.5)]},
        'ring1': {'base': 'Amethyst Ring', 'rarity': 'rare', 'ilvl': 70,
                  'rows': [('IncreasedChaosDamage', 55, 0.5), ('IncreasedMana', 46, 0.5), ('FireResistance', 48, 0.5), ('Intelligence', 44, 0.5)]},
        'ring2': {'base': 'Sapphire Ring', 'rarity': 'rare', 'ilvl': 68,
                  'rows': [('IncreasedLife', 46, 0.5), ('IncreasedChaosDamage', 36, 0.5), ('LightningResistance', 36, 0.5)]},
        'amulet_worn': {'base': 'Bloodstone Amulet', 'rarity': 'rare', 'ilvl': 66, 'rows': [('SpellDamage', 30, 0.5), ('EnergyShield', 33, 0.5)]},
        'amulet_new': {'base': 'Lunar Amulet', 'rarity': 'rare', 'ilvl': 75,
                       'rows': [('GlobalEnergyShieldPercent', 46, 0.5), ('GlobalIncreaseSpellSkillGemLevel', 40, 0), ('LightningResistance', 48, 0.5),
                                ('ChaosResistance', 44, 0.5)]},
    },
    # the same hero with good items that each lack one thing: an empty socket or a free prefix (the picture «craft»)
    'craft': {
        'staff': {'base': 'Rending Staff', 'rarity': 'rare', 'ilvl': 72, 'sockets': 2,
                  'rows': [('GlobalIncreaseChaosSpellSkillGemLevelWeapon', 60, 0), ('StaffMoreSpellDamage', 46, 0.5), ('IncreasedMana', 45, 0.5),
                           ('IncreasedCastSpeed', 45, 0.4), ('Intelligence', 55, 0.5), ('WitheredEffect', 50, 0.4)]},
        'helmet': {'base': 'Magus Tiara', 'rarity': 'rare', 'ilvl': 72, 'quality': 20, 'sockets': 1,
                   'rows': [('LocalEnergyShield', 54, 0.5), ('LocalEnergyShieldPercent', 54, 0.4), ('LocalIncreasedEnergyShieldAndLife', 60, 0.5),
                            ('FireResistance', 60, 0.5), ('ColdResistance', 48, 0.5), ('ChaosResistance', 44, 0.5)]},
        'body': {'base': 'Vile Robe', 'rarity': 'rare', 'ilvl': 73, 'quality': 20, 'sockets': 2, 'runes': ['Greater Iron Rune', 'Greater Iron Rune'],
                 'rows': [('LocalEnergyShieldPercent', 46, 0.5), ('BaseSpirit', 60, 0.9), ('LightningResistance', 60, 0.5), ('ChaosResistance', 56, 0.5),
                          ('Intelligence', 48, 0.5)]},
        'gloves': {'base': 'Grim Gloves', 'rarity': 'rare', 'ilvl': 70, 'quality': 20, 'sockets': 1, 'runes': ['Greater Iron Rune'],
                   'rows': [('LocalEnergyShield', 54, 0.2), ('LocalEnergyShieldPercent', 46, 0.5), ('IncreasedLife', 46, 0.5), ('ColdResistance', 48, 0.5),
                            ('ChaosResistance', 44, 0.5), ('Intelligence', 44, 0.5)]},
        'boots': {'base': 'Bound Sandals', 'rarity': 'rare', 'ilvl': 71, 'quality': 20, 'sockets': 1, 'runes': ['Greater Storm Rune'],
                  'rows': [('MovementVelocity', 70, 0), ('LocalEnergyShield', 54, 0.6), ('FireResistance', 60, 0.3), ('LightningResistance', 48, 0.5),
                           ('ColdResistance', 48, 0.5)]},
        'belt': {'base': 'Heavy Belt', 'rarity': 'rare', 'ilvl': 70,
                 'rows': [('IncreasedLife', 60, 0.4), ('IncreasedMana', 45, 0.5), ('PhysicalDamageReductionRating', 45, 0.5), ('ColdResistance', 48, 0.5),
                          ('Strength', 44, 0.5), ('LightningResistance', 36, 0.5)]},
        'ring1': {'base': 'Amethyst Ring', 'rarity': 'rare', 'ilvl': 70,
                  'rows': [('IncreasedChaosDamage', 55, 0.5), ('IncreasedMana', 46, 0.5), ('IncreasedLife', 46, 0.5), ('FireResistance', 48, 0.5),
                           ('Intelligence', 44, 0.5), ('ColdResistance', 24, 0.5)]},
        'ring2': {'base': 'Sapphire Ring', 'rarity': 'rare', 'ilvl': 68,
                  'rows': [('IncreasedLife', 46, 0.5), ('IncreasedChaosDamage', 36, 0.5), ('IncreasedMana', 46, 0.5), ('LightningResistance', 12, 0.5),
                           ('Intelligence', 44, 0.5), ('FireResistance', 36, 0.5)]},
        'amulet': {'base': 'Solar Amulet', 'rarity': 'rare', 'ilvl': 75, 'anoint': '2226',
                   'rows': [('GlobalEnergyShieldPercent', 46, 0.5), ('EnergyShield', 46, 0.5), ('SpellDamage', 46, 0.5),
                            ('GlobalIncreaseSpellSkillGemLevel', 41, 0), ('ChaosResistance', 56, 0.5), ('FireResistance', 36, 0.5)]},
    },
}


def texts(project, lang, hero='act1'):
    """{item key: the text the game would put into the clipboard} in the language of the game client."""
    sys.path.insert(0, str(Path(project) / 'planner'))
    import basepick
    import gamedata
    import itemstats
    import itemtext
    cat = gamedata.load(Path(project) / 'catalog' / 'data')

    class Maker(itemtext.Client):
        share = 0.0

        def line(self, key, *vals):
            """The game's line of a property with the number that stands at «share» of the tier's range."""
            def show(_n, lo, hi):
                if lo == hi:
                    return '%g' % lo
                v = lo + (hi - lo) * self.share
                return '%g(%g-%g)' % (round(v) if float(lo).is_integer() and float(hi).is_integer() else round(v, 2), lo, hi)
            return itemstats.write_line(self.cat, key, list(vals), self.lang, own=True, say=show)[0].split('\n')

        def rolled(self, base, kind, level, share, how=None):
            """A property of the given kind: the best tier an item of this level can have -> its copy lines and its numbers."""
            for fam in self.cat['mods'].values():
                tiers = [t for t in gamedata.tiers(fam, base['tags']) if t['level'] <= level] if fam['type'] == kind else ()
                if tiers:
                    best, self.share = tiers[-1], share
                    side = self.say[fam['gen']].replace('{0}', best['name'])
                    head = '{ %s %s }' % (self.say[how].replace('{0}', side) if how else side, self.say['tier'].replace('{0}', '%d' % best['tier']))
                    rows = [head] + self.lines(fam, best['vals'])
                    self.share = 0.0
                    return rows, {s: lo + (hi - lo) * share for s, (lo, hi) in zip(fam['stats'], best['vals'])}
            raise SystemExit('no property %s of item level %d on %s' % (kind, level, base['name']))

        def made(self, key, item):
            base = basepick.named(self.cat, item['base'])
            rows, sums = [], {}
            for kind, level, share, *how in item.get('rows') or ():
                more, got = self.rolled(base, kind, level, share, *how)
                rows += more
                for stat, v in got.items():
                    sums[stat] = sums.get(stat, 0) + round(v)
            runes, quality = [], item.get('quality') or 0
            for en in item.get('runes') or ():
                rec = next(a['on'] for a in self.cat['augments'].values() if a['name'] == en)['Armour']
                runes += [x + ' (rune)' for x in self.lines(rec, rec['vals'])]
                for stat, v in zip(rec['stats'], rec['vals']):
                    sums[stat] = sums.get(stat, 0) + v
            props = ['%s: +%d%% (augmented)' % (self.props['quality'], quality)] if quality else []
            shield = (base.get('props') or {}).get('energy_shield')
            if shield:
                pct = sum(v for s, v in sums.items() if s in ('local_energy_shield_+%', 'local_armour_and_evasion_and_energy_shield_+%'))
                whole = (shield + sums.get('local_energy_shield', 0)) * (1 + quality / 100) * (1 + pct / 100)
                props.append('%s: %d%s' % (self.props['energy_shield'], round(whole), ' (augmented)' if round(whole) != shield else ''))
            if item.get('spirit'):
                props.append('%s: %d' % (self.props['spirit'], item['spirit']))
            name = NAMES.get(key, {}).get(self.lang, key)
            local, need = basepick.own_name(self.cat, self.lang, base), (base.get('req') or {}).get('level') or 1
            parts = [self.head(base['class'], item['rarity']) + ([name] if item['rarity'] == 'rare' else []) + [local], props, self.needs(base, need, 0),
                     ['%s: %s' % (self.words['sockets'], ' '.join('S' * item['sockets']))] if item.get('sockets') else [],
                     ['%s: %d' % (self.say['ilvl'], item['ilvl'])], self.anoint(item['anoint']) if item.get('anoint') else [], runes, self.own(base), rows]
            return itemtext.SEP.join('\n'.join(p) for p in parts if p) + '\n'

    maker = Maker(cat, lang)
    return {key: maker.made(key, item) for key, item in HEROES[hero].items()}


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    for what, text in texts(sys.argv[1], sys.argv[2], *sys.argv[3:4]).items():
        print('=== %s\n%s' % (what, text))
