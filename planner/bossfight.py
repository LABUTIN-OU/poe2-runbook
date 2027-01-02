# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Бой героя с боссом: чьим счётом его меряют. Счёт тот же, что у вещей героя (App._meter): Path of Building (Counted) или прежний
(Old). attacks(монстр, уровень) — сколько секунд идёт бой каждой атакой порознь, строками herodamage.attack_times; у Counted есть и строка
WHOLE — всем уроном героя сразу: приспешники дерутся рядом с ним, а связка сильнее одной атаки. Бой — без остановок; фазы и лечение
босса не в счёте. wishes — о чём счёт ещё не ответил (Keeper.fights), ahead — тот же герой через два уровня, what — что к тому
времени добавит план."""
from herodamage import WHOLE, attack_times, boss_pool, boss_resist

SOON = 'soon'           # вместо ответа: счёт ещё не сказал


class Old:
    """Прежний счёт (herodamage): чары, приказы и приспешники, которых игрок не выбирает, — по применениям. Атак оружием в нём нет."""

    def __init__(self, data, prep):
        self.data, self.prep, self.count, self.sign, self.wishes, self.what = data, prep, None, prep['hk'], {}, prep.get('what') or ()
        self.ahead = Old(data, prep['ahead']) if prep.get('ahead') else None

    def attacks(self, mid, level):
        return attack_times(self.data, self.prep['low'], self.prep['high'], mid, level, *self.prep['pre'])

    def gems(self, attack):
        """Камни, на которых держится время attack."""
        return {attack.get('gem'), attack.get('summonGem')} - {None}


class Counted:
    """Path of Building (pobcount.Count): урон в секунду против брони, уклонения и сопротивлений самого босса, бой — его запас, делённый на
    этот урон. Ответа ещё нет — SOON, а вопрос — в wishes."""

    def __init__(self, data, count, prep, late=None, wishes=None):
        self.data, self.prep, self.count, self.late, self.wishes = data, prep, count, late, {} if wishes is None else wishes
        self.sign = '%s.%s.%s' % (prep['hk'], count.sign, late or '')
        self.what, self.skills = prep.get('what') or (), prep['hin']['skills']
        self.each = [self._row(s) for s in count.attacks()]
        # урон героя — одна атака: строка у неё одна, со всем, что к ней прибавляет бой (засада)
        aims = [a[0] for a in count.model.aims]
        self.sole = next((n for n, r in enumerate(self.each) if [r['skill']] == aims), None)
        then = prep.get('ahead') if late is None else None
        self.ahead = Counted(data, count, prep, self._later(prep['hin'], then['hin']), self.wishes) if then else None

    def _row(self, skill):
        """Умение счёта строкой атаки: его камень и название — у героя программы, а нет его там — имя у счёта."""
        n = self.count.skill_no(skill)
        mine = self.skills[n] if n is not None and n < len(self.skills) else {}
        return {'skill': skill['aim'], 'gem': mine.get('gem'), 'title': mine.get('title'), 'name': skill['name']}

    def _later(self, now, then):
        """Герой позже словами счёта (Count.meet): на сколько уровней, какие узлы взял, какие камни выросли."""
        return (then['heroLevel'] - now['heroLevel'], tuple(w['id'] for w in self.what if w['kind'] == 'node'),
                tuple((n, s['levels']['own']) for n, (s, was) in enumerate(zip(then['skills'], now['skills']))
                      if s['how'] == 'gem' and s['levels'].get('own') != was['levels'].get('own')))

    def attacks(self, mid, level):
        pool = boss_pool(self.data, mid, level)
        ask = self.count.rules.foe(level, pool['armour'], pool['evasion'], boss_resist(self.data, mid)), self.late
        if ask not in self.count.fights:
            self.wishes[ask] = None
            return SOON
        whole, each = self.count.fights[ask] or (0.0, [])
        got = list(zip(self.each, each))
        if self.sole is None:
            got.append(({'skill': WHOLE, 'gem': None, 'name': None}, whole))
        elif got:
            got[self.sole] = (self.each[self.sole], whole)
        life = pool['life'] + pool['es']
        rows = [dict(row, fast={'seconds': life / dps}, slow={'seconds': life / dps}) for row, dps in got if dps > 0 and life > 0]
        return sorted(rows, key=lambda a: a['fast']['seconds'])

    def gems(self, attack):
        if attack['skill'] != WHOLE:
            return {attack.get('gem')} - {None}
        return {self.skills[n]['gem'] for n in self.count.mine() if n < len(self.skills)}
