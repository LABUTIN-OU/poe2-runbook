# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Из чего сделано тело босса: металл, блеск, рельеф и порог прозрачности его материалов (поле coat правила связки).

Без этого поля тело красится одной цветной картинкой, как у связок, принятых до 31.12.2026: сталь и золото выходят светлой
тканью, а редкий мех — редким. Что берётся из материала .mat (узлы графов игры 1.0.1.2.2):
- MetalRough…            — металл из SpecularMask_TEX / Metal_TEX, шероховатость — альфа карты нормалей (UsesGloss — наоборот);
- SpecGlossSpecMask…     — металл в альфе самой цветной картинки (AlbedoSpecMask_TEX): там цвет уходит в блик; альфа карты
                           нормалей — блеск, а с UsesRoughness — шероховатость;
- DielectricSpecGloss…   — не металл; альфа карты нормалей — блеск, а с UseRoughness — шероховатость;
- AnisotropicSpecGloss   — волосы: ещё и блик своего цвета (SpecularColour_TEX), вытянутый вдоль пряди;
- NormalGlossAO_TEX, NormalAOGloss_TEX — рельеф: x и y — красный и зелёный; синий у первой — затенение складок (coat.shade);
- TWEAK_Albedo, TWEAK_Gloss — множители цвета и блеска;
- AlphaTestOperation     — порог, от которого точка сплошная (у шерсти порочного волка 0,03…0,05); без него — FLAT."""
import re

import numpy as np

FLAT = 90 / 255                    # порог вырезанных материалов без своего (правка 99: так же у эффектов)
PLAIN_ROUGH = 0.8                  # шероховатость материала, чьих карт мы не знаем, — как у тел без coat


def graphs_of(j):
    """Графы материала: [(имя без папки и расширения, строчными, {имя поля: значение})]."""
    out = []
    for g in j.get('graphinstances', []):
        name = re.sub(r'\.fxgraph$', '', g.get('parent', '').rsplit('/', 1)[-1].lower())
        pars = {}
        for p in g.get('custom_parameters') or ():
            v = (p.get('parameters') or [{}])[0]
            pars[p.get('name', '')] = v if not isinstance(v, dict) else v.get('path', v.get('value', v))
        out.append((name, pars))
    return out


def law_of(j):
    """Материал j -> {kind: metal | plain | hair, normal, metal, spec — картинки игры, flip — альфа нормалей есть блеск, gloss, tint —
    множители, rough — у волос [вдоль, поперёк], edge — порог прозрачности}."""
    law = {'kind': None, 'gloss': 1.0, 'tint': [1.0, 1.0, 1.0], 'edge': FLAT}
    for name, p in graphs_of(j):
        if name.startswith('metalrough'):
            law.update(kind='metal', metal=p.get('SpecularMask_TEX') or p.get('Metal_TEX'), normal=p.get('NormalGlossAO_TEX'), flip=bool(p.get('UsesGloss')))
        elif name.startswith('specglossspecmask'):
            law.update(kind='metal', metal=p.get('AlbedoSpecMask_TEX'), channel=3, normal=p.get('NormalGlossAO_TEX'), flip=not p.get('UsesRoughness'))
        elif name.startswith('dielectricspecgloss'):
            law.update(kind='plain', normal=p.get('NormalGlossAO_TEX'), flip=not p.get('UseRoughness'))
        elif name.startswith('anisotropicspecgloss'):
            along, across = float(p.get('RoughnessTangent_MULT1', 0.75)), float(p.get('RoughnessFibre_MULT1', 0.25))
            law.update(kind='hair', normal=p.get('NormalAOGloss_TEX'), spec=p.get('SpecularColour_TEX'), flip=False,
                       rough=[along, across, float(p.get('UseConstant_RoughTangent', 1.0)), float(p.get('UseConstant_RoughFibre', 1.0))])
        elif name == 'tweak_albedo':
            k = float(p.get('Albedo_MULT1', 1.0))
            law['tint'] = [t * k * float(c) for t, c in zip(law['tint'], p.get('Albedo_MULT3') or (1.0, 1.0, 1.0))]
        elif name == 'tweak_gloss':
            law['gloss'] *= float(p.get('Gloss_MULT1', 1.0))
        elif name == 'alphatestoperation':
            law['edge'] = float(p.get('Threshold', FLAT))
    return law


def rough_of(alpha, law):
    """Шероховатость 0…1 по альфе карты нормалей: блеск умножается на TWEAK_Gloss, у волос — среднее двух направлений."""
    if law['kind'] == 'hair':
        along, across, a, b = law['rough']
        return np.clip(np.sqrt(np.clip(1 + a * (alpha - 1), 0, 1) * along * np.clip(1 + b * (alpha - 1), 0, 1) * across), 0.05, 1.0)
    gloss = alpha if law['flip'] else 1.0 - alpha
    return np.clip(1.0 - gloss * law['gloss'], 0.05, 1.0)


def told(coat):
    """coat правила — как записан ({tint: [{material, times, why}], shade: {times, why}}) или уже разобран (boss_clips.coat_of: {material: times, shade: доля}) ->
    ({конец имени материала: множители цвета}, доля затенения складок)."""
    if not isinstance(coat, dict):
        return {}, 0.0
    shade = coat.get('shade') or 0.0
    return ({**{r['material']: r['times'] for r in coat.get('tint') or ()}, **{k: v for k, v in coat.items() if k not in ('tint', 'shade')}},
            float(shade['times'] if isinstance(shade, dict) else shade))


def dress(rd, rec, mat, im, cutout, folder, i, coat=1):
    """Материал mat части i -> (её цветная картинка с множителями, что читает boss_clips_blend.py): файлы tex<i>-rm.png (шероховатость,
    металл), tex<i>-n.png (рельеф), tex<i>-s.png (цвет блика), порог edge, kind. Картинки в нет — поля нет, вид прежний."""
    from PIL import Image
    j = rd._mat(mat) if mat else None
    law, own = law_of(j) if j else {'kind': None, 'tint': [1.0] * 3, 'edge': FLAT}, {}
    tints, shade = told(coat)                   # поправка правила по записи боя (boss_clips.coat_of)
    for name, times in tints.items():
        if (mat or '').lower().endswith(name.lower()):
            law['tint'] = [a * b for a, b in zip(law['tint'], times)]
    if cutout:
        own['edge'] = round(law['edge'], 4)
    if any(abs(t - 1.0) > 1e-3 for t in law['tint']):
        a = np.asarray(im.convert('RGBA'), dtype=np.float32) / 255
        c = np.where(a[..., :3] <= 0.04045, a[..., :3] / 12.92, ((a[..., :3] + 0.055) / 1.055) ** 2.4) * np.array(law['tint'], np.float32)
        c = np.clip(np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055), 0, 1)
        im = Image.fromarray((np.concatenate([c, a[..., 3:]], 2) * 255 + 0.5).astype(np.uint8))
    if law['kind'] is None:
        return im, own

    def pic(path):
        try:
            return np.asarray(rec.image(path).convert('RGBA'), dtype=np.float32) / 255 if path else None
        except (KeyError, NotImplementedError, OSError, ValueError):
            return None
    own['kind'], n = law['kind'], pic(law.get('normal'))
    if n is not None:
        x, y = n[..., 0] * 2 - 1, n[..., 1] * 2 - 1
        z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
        Image.fromarray((np.stack([x, -y, z], 2) * 127.5 + 128).clip(0, 255).astype(np.uint8)).save(folder / ('tex%d-n.png' % i))
        own['normal'] = 'tex%d-n.png' % i
        if shade and law['kind'] == 'metal':    # складки темнее: игра гасит в них рассеянный свет, а съёмка светит всюду одинаково
            dark = np.asarray(Image.fromarray((n[..., 2] * 255 + 0.5).astype(np.uint8)).resize(im.size, Image.BILINEAR), np.float32) / 255
            a = np.asarray(im.convert('RGBA'), dtype=np.float32)
            im = Image.fromarray((np.concatenate([a[..., :3] * (1.0 - shade * (1.0 - dark))[..., None], a[..., 3:]], 2) + 0.5).clip(0, 255).astype(np.uint8))
        rough = rough_of(n[..., 3], law)
    else:
        rough = np.full(im.size[::-1], PLAIN_ROUGH, np.float32)
    m = pic(law.get('metal'))
    m = np.zeros_like(rough) if m is None else m[..., law.get('channel', 0)]
    if m.shape != rough.shape:
        m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize(rough.shape[::-1], Image.BILINEAR), np.float32) / 255
    Image.fromarray((np.stack([rough, m, np.zeros_like(m)], 2) * 255 + 0.5).astype(np.uint8)).save(folder / ('tex%d-rm.png' % i))
    own['rm'] = 'tex%d-rm.png' % i
    s = pic(law.get('spec'))
    if s is not None:
        Image.fromarray((s[..., :3] * 255 + 0.5).astype(np.uint8)).save(folder / ('tex%d-s.png' % i))
        own['spec'] = 'tex%d-s.png' % i
    return im, own
