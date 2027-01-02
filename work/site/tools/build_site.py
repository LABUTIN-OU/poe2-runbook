# -*- coding: utf-8 -*-
"""The site's pages are built here: site/[<language>/][<page>/]index.html — four pages for every language of the
program that has its texts — and site/assets/site.css, from work/site/src.

    python -X utf8 build_site.py <project>                  write the pages
    python -X utf8 build_site.py <project> --take           first take the live sample (work/site/mock) as the version the
                                                            site stands on, naming what changed in its text; then write
    python -X utf8 build_site.py <project> --check          change nothing; say what in site/ differs from the sources
    python -X utf8 build_site.py <project> --trial <dir>    ALL the program's languages, into <dir> and not into site/:
                                                            what a language still lacks is borrowed from English.
                                                            For looking at addresses and the header's list before a
                                                            language's texts exist (serve.py lays <dir> over site/)
    python -X utf8 build_site.py <project> --trial <dir> --boss-pics <folder>
                                                            the same with the boss pictures of <folder> (pics.py --out)
                                                            instead of src/bosses/pics — a set that may not go into site/
                                                            (the probe's); only with --trial
    python -X utf8 build_site.py <project> --trial <dir> --clips-address <url>
                                                            the hit loops of the boss pages from <url> instead of the
                                                            address in src/bosses/clips/address.txt (a local server for
                                                            looking at them); only with --trial
    python -X utf8 build_site.py <project> --units          print the pieces of the sample's text a translator of the
                                                            main page has to translate

LANGUAGES. Which languages there are, their own names and number formats is read from the program
(planner/lang/*.json), in the program's order. English stands at the site's root — the general address; every other
language in its folder (/ru/, /de/, /pt/ …). A language is on the site when it has everything: the shell's words and
page titles (src/words.<code>.json), the three inner pages (src/<page>.<code>.html), the main page, the pictures. A language
that lacks something is named in the output with what it lacks, and is not on the site at all: no address, no line in
the header's list.

THE MAIN PAGE IS THE SAMPLE. Its words are kept nowhere else. The Russian main page is the <main> of
src/sample/index.html (the version of work/site/mock/ the site stands on) with the live parts put in:
  links to the installer -> the install page (site.js sends them straight to the file once a build is published);
  the line under the first button and the release block -> templates that site.js fills from update/latest.json;
  the sample's pictures -> the site's own shots of the same things (PICS); its «#» links -> real addresses (LINKS);
  the section «Готовые планы» (src/plans.html, hidden until the catalogue has a plan) before the authors' band.
site/404.html is built as well (src/404.html): it links the first page of every language that is on the site.
A picture or a link the sample has and this file does not know stops the build: it has to be given a shot or an address.
Title, description and the link picture's description of the main page are the sample's too (<title>, the sentence
under the headline, the first picture's description).
Any other language is the same page with every piece of text replaced through its table src/overview.<code>.json
{"Russian text": "translation"}: a sentence that changed in the sample has no translation any more, and the build
names it. Until a language has its table, a fragment kept from an earlier sample (src/overview.<code>.html) stands in;
the output says so.

The stylesheet is built too: site/assets/site.css = the sample's mock.css as it is + src/extra.css.

Marks in fragments and in the shell:
  {{root}}                                   path to the site's root from the page ('' | '../' | '../../')
  {{overview}} {{safety}} {{install}} {{about}}   path to that page in the same language
  {{img file.webp}}                          src, width and height of a picture from site/assets (its real size)
  {{pic list}}                               the same for a shot of the program in the page's language (list-<code>.webp)
  {{w key}}                                  a word of the shell in the page's language (words.<code>.json)
  {{ui Слово программы}}                     how the program itself names the thing in the page's language (its lang file)
  {{program_langs}}                          the program's languages by their own names, in its order
A space before a dash is made non-breaking in every page, so that no line begins with a dash.
Every page must come out without a mark left, without inline styles or scripts (the pages' Content-Security-Policy
forbids them), and every local link and anchor in it must lead somewhere: the build stops otherwise.

FOUR SECTIONS are built with the pages, each by its own module, in every language of the site: «Боссы»
(work/site/tools/bosses/pages.py), «Жидкие эмоции» (work/site/tools/emotions/pages.py), «Уникальные предметы»
(work/site/tools/uniques/pages.py) and «Свойства» (work/site/tools/mods/pages.py). A section gives its pages (body
with marks, title, description, the files of assets/ it needs) and those files themselves — text or, for the pictures of
«Жидкие эмоции» (assets/emo/), «Уникальные предметы» (assets/uniq/), «Свойства» (assets/mods/) and the boss pictures of
«Боссы» (assets/boss/, from src/bosses/pics — work/site/tools/bosses/pics.py), bytes. All four stand in the header of
every page. A file a section no longer builds (its retired list — the boss section's clips page, taken away by the
author's word of 2026-12-20) is removed from site/ by the build; --check counts it as a difference, and a link to it
stops the build."""
import html as htmllib
import json
import posixpath
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'bosses'))
import pages as bosses_pages  # noqa: E402  the section «Боссы»: work/site/tools/bosses/pages.py
# the section «Жидкие эмоции»: work/site/tools/emotions/pages.py (a file of the same name: it is loaded by its path)
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location('emotions_pages', Path(__file__).resolve().parent / 'emotions' / 'pages.py')
emotions_pages = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(emotions_pages)
# the section «Уникальные предметы»: work/site/tools/uniques/pages.py (loaded by its path as well)
_spec = importlib.util.spec_from_file_location('uniques_pages', Path(__file__).resolve().parent / 'uniques' / 'pages.py')
uniques_pages = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(uniques_pages)
# the section «Свойства»: work/site/tools/mods/pages.py (loaded by its path as well)
_spec = importlib.util.spec_from_file_location('mods_pages', Path(__file__).resolve().parent / 'mods' / 'pages.py')
mods_pages = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mods_pages)

project = Path(sys.argv[1]).resolve()
ARGS = sys.argv[2:]
check = '--check' in ARGS
trial = Path(ARGS[ARGS.index('--trial') + 1]).resolve() if '--trial' in ARGS else None
# the boss pictures of another folder (the form pics.py writes): a trial build only — such a set never goes into site/
boss_pics = Path(ARGS[ARGS.index('--boss-pics') + 1]).resolve() if '--boss-pics' in ARGS else None
if boss_pics and not trial:
    raise SystemExit('--boss-pics goes only with --trial <dir>: site/ takes the pictures of src/bosses/pics alone')
# the hit loops' address of another server (a local one): a trial build only — site/ takes src/bosses/clips/address.txt
clips_address = ARGS[ARGS.index('--clips-address') + 1] if '--clips-address' in ARGS else None
if clips_address and not trial:
    raise SystemExit('--clips-address goes only with --trial <dir>: site/ takes src/bosses/clips/address.txt alone')
SRC, SITE = project / 'work' / 'site' / 'src', project / 'site'
OUT = trial or SITE
SAMPLE = SRC / 'sample'
CSS_HEAD = ('/* PoE2 Runbook — сайт программы. Этот файл собран (work/site/tools/build_site.py): первая часть — стили образца\n'
            '   главной слово в слово (work/site/src/sample/mock.css), вторая — своё (work/site/src/extra.css). Правится там, не здесь.\n'
            '   Тема одна — тёмная. Ни одного файла с других сайтов. */\n')
ORIGIN = 'https://poe2.labutin.gg/'
GENERAL = 'en'                                        # the language of the general address (the site's root)
SOURCE = 'ru'                                         # the language the sample is written in
TAGS = {'pt': 'pt-BR'}                                # the program's Portuguese is the Brazilian one: its name and number format say so
# the sample's picture -> the site's shot of the same thing (make_shots.py takes them, pack_shots.py packs them)
PICS = {'shot-list-ru.webp': 'list', 'window-ru.png': 'window', 'late-ru.png': 'late', 'shot-answer-ru.webp': 'answer',
        'craft-ru.webp': 'craft', 'boss-ru.webp': 'boss',
        'tiles-ru.png': 'tiles', 'f-time-ru.webp': 'time', 'f-plan-ru.webp': 'plan'}
PICTURES = ('list', 'window', 'late', 'answer', 'craft', 'boss', 'tiles', 'time', 'plan')
# a «#» link of the sample (by its text) -> where it leads on the site: (the link's attributes, what stands after it)
LINKS = {'Как добавить план в каталог': ('href="{{about}}#catalogue"', ''),
         'Как установить': ('href="{{install}}"', ''),
         'Все боссы и их удары': ('href="{{bosses}}"', ''),            # the section «Боссы» in the page's language
         'Как сверить файл перед запуском': ('href="{{install}}#verify"', ''),
         # The address is a setting (assets/config.js): site.js puts it into the link and shows it; the words stay.
         # Beside it — a link to the repository's issues, shown only when that address is set too (the repository is open).
         'Написать автору': ('href="{{about}}#contact" data-contact data-contact-keep data-contact-row hidden',
                             '<span data-issues-row hidden> · <a data-issues href="{{about}}#contact" rel="noopener noreferrer">{{w issues}}</a></span>')}

conf = json.loads((SRC / 'pages.json').read_text(encoding='utf-8'))
layout = (SRC / 'layout.html').read_text(encoding='utf-8')
PAGES = conf['pages']
# a language's words: src/words.<code>.json = {"words": the shell's words, "titles": {page: title, og_title, description}}
conf['words'] = {}
for _file in sorted(SRC.glob('words.*.json')):
    _code, _own = _file.name.split('.')[1], json.loads(_file.read_text(encoding='utf-8'))
    conf['words'][_code] = _own.get('words') or {}
    for _page in PAGES:
        if _page['id'] in (_own.get('titles') or {}):
            _page[_code] = _own['titles'][_page['id']]
notes = []
TAG = re.compile(r'(<[^>]+>)')
ALT = re.compile(r'(\salt=")([^"]+)(")')


def stop(text):
    raise SystemExit(text)


def squeeze(text):
    return ' '.join(text.split())


def units(fragment):
    """Every piece of text of a fragment, in page order: the text between tags and the pictures' descriptions."""
    out = []
    for part in TAG.split(fragment):
        if part.startswith('<'):
            out += [m.group(2) for m in ALT.finditer(part)]
        elif part.strip():
            out.append(squeeze(part))
    return out


if '--take' in ARGS:
    # the live sample (work/site/mock) becomes the version the site stands on; what changed in its text is named
    LIVE = project / 'work' / 'site' / 'mock'
    was = units((SAMPLE / 'index.html').read_text(encoding='utf-8')) if (SAMPLE / 'index.html').is_file() else []
    now = units((LIVE / 'index.html').read_text(encoding='utf-8'))
    for name in ('index.html', 'mock.css'):
        shutil.copyfile(LIVE / name, SAMPLE / name)
    if (SAMPLE / 'img').is_dir():
        shutil.rmtree(SAMPLE / 'img')
    shutil.copytree(LIVE / 'img', SAMPLE / 'img')
    print('the sample is taken from work/site/mock: %d piece(s) of text gone, %d new' % (
        len([u for u in was if u not in now]), len([u for u in now if u not in was])))
    for u in was:
        if u not in now:
            print('  - ' + u)
    for u in now:
        if u not in was:
            print('  + ' + u)


def program_languages():
    """The program's interface languages in its own order (planner/i18n.languages): English, Russian, then by code."""
    found = {}
    for path in sorted((project / 'planner' / 'lang').glob('*.json')):
        if path.stem == 'raw' or not re.fullmatch(r'[a-z]{2,3}(-[A-Za-z]{2,4})?', path.stem):
            continue
        d = json.loads(path.read_text(encoding='utf-8'))
        code = path.stem
        found[code] = {'code': code, 'name': d.get('name') or code, 'locale': d.get('locale') or code,
                       'texts': d.get('texts') or {}, 'tag': TAGS.get(code, code),
                       'dir': '' if code == GENERAL else code + '/'}
    order = {GENERAL: 0, SOURCE: 1}
    return [found[c] for c in sorted(found, key=lambda c: (order.get(c, 2), c))]


def rel(here, there):
    """Path from the page folder «here» to the folder «there» (both from the site's root, '' or 'a/b/')."""
    path = posixpath.relpath('/' + there, '/' + here)
    return './' if path == '.' else path + '/'


def asset(name):
    """A file of site/assets (in a trial build — of the trial folder first)."""
    for folder in ((OUT, SITE) if trial else (SITE,)):
        if (folder / 'assets' / name).is_file():
            return folder / 'assets' / name
    return None


def picture(name):
    from PIL import Image
    path = asset(name)
    if not path:
        stop('no picture site/assets/%s (pack_shots.py makes them)' % name)
    with Image.open(path) as im:
        return im.size


def fill(text, values, where):
    def put(m):
        key = m.group(1).strip()
        if key.startswith('img '):
            name = key[4:].strip()
            return 'src="%sassets/%s" width="%d" height="%d"' % ((values['root'], name) + picture(name))
        if key.startswith('pic '):
            name = '%s-%s.webp' % (key[4:].strip(), values['pictures'])
            return 'src="%sassets/%s" width="%d" height="%d"' % ((values['root'], name) + picture(name))
        if key.startswith('w '):
            if key[2:].strip() not in values['w']:
                stop('%s: no word «%s» in words.%s.json' % (where, key[2:].strip(), values['code']))
            return values['w'][key[2:].strip()]
        if key.startswith('ui '):
            return ui(key[3:].strip(), values['language'], where)
        if key not in values:
            stop('%s: unknown mark {{%s}}' % (where, key))
        return values[key]
    return re.sub(r'\{\{([^{}]+)\}\}', put, text)


def ui(word, lang, where):
    """How the program names its own thing in a language: the program's language file knows (Russian is its source)."""
    if lang['code'] == SOURCE:
        return word
    if word not in lang['texts']:
        stop('%s: the program has no word «%s» in %s (planner/lang/%s.json)' % (where, word, lang['name'], lang['code']))
    return lang['texts'][word]


def words(lang):
    """The shell's words of a language; a {{ui …}} mark inside a word is the program's own name of a thing."""
    table = conf['words'].get(lang['code'])
    if table is None:
        return None
    return {k: re.sub(r'\{\{ui ([^{}]+)\}\}', lambda m: ui(m.group(1).strip(), lang, 'words.%s.json' % lang['code']), v) for k, v in table.items()}


# --- the main page out of the sample --------------------------------------------------------------------------------
def sample():
    page = (SAMPLE / 'index.html').read_text(encoding='utf-8')
    main = re.search(r'<main id="top">\n(.*?)\n</main>', page, re.S)
    title = re.search(r'<title>([^<]+)</title>', page)
    if not main or not title:
        stop('src/sample/index.html: no <main id="top"> or no <title>')
    return squeeze(title.group(1)), main.group(1).strip('\n')


def hooked(main):
    """The sample's <main> with addresses and the site's own pictures instead of the sample's stand-ins."""
    main, n = re.subn(r'href="https://github\.com/[^"]+\.exe"', 'href="{{install}}#download" data-dl-link', main)
    if n != 2:
        stop('the sample: %d links to the installer inside <main>, 2 expected (first screen, release block)' % n)

    def link(m):
        if m.group(1) not in LINKS:
            stop('the sample has a link «%s» that leads nowhere yet: name its address in LINKS (build_site.py)' % m.group(1))
        return '<a %s>%s</a>%s' % (LINKS[m.group(1)][0], m.group(1), LINKS[m.group(1)][1])
    main = re.sub(r'<a href="#">([^<]+)</a>', link, main)
    if 'href="#"' in main:
        stop('the sample: a link with href="#" of a shape the build does not know')
    seen = []

    def pic(m):
        if m.group(1) not in PICS:
            stop('the sample shows a picture %s the site has no shot for: name it in PICS (build_site.py)' % m.group(1))
        lazy = ' loading="lazy" decoding="async"' if seen else ''      # the first one is on the first screen
        seen.append(PICS[m.group(1)])
        return '<img {{pic %s}}%s alt="%s">' % (seen[-1], lazy, m.group(2))
    main = re.sub(r'<img src="img/([^"]+)" width="\d+" height="\d+" alt="([^"]*)">', pic, main)
    if '<img src=' in main:
        stop('the sample: a picture written in a way the build does not know')
    return main


def own(unit):
    """A piece with no word of the sample's language in it (a name, a version) reads the same in every language."""
    return not re.search('[А-Яа-яЁё]', unit)


def translated(fragment, table):
    def word(unit):
        return unit if own(unit) and unit not in table else table[unit]
    out = []
    for part in TAG.split(fragment):
        if part.startswith('<'):
            out.append(ALT.sub(lambda m: m.group(1) + word(m.group(2)) + m.group(3), part))
        elif part.strip():
            body = part.strip()
            out.append(part[:part.index(body[0])] + word(squeeze(part)) + part[len(part.rstrip()):])
        else:
            out.append(part)
    return ''.join(out)


def live(main, w):
    """The two places that name the current build become templates: site.js fills them from update/latest.json.
    Without a published build (and without JavaScript) the page says only what is true in every state."""
    def one(pattern, what):
        found = re.findall(pattern, main)
        if len(found) != 1:
            stop('the sample: %s — %d found, 1 expected' % (what, len(found)))
        return re.search(pattern, main)

    def numbered(text, pattern, mark, what):
        out, n = re.subn(pattern, mark, text, count=1)
        if not n:
            stop('the sample: no %s in «%s»' % (what, text))
        return out
    fine = one(r'<p class="fine">([^<]+)</p>', 'the line under the first button')
    line = numbered(numbered(fine.group(1), r'\d+\.\d+\.\d+\.\d+', '{version}', 'program version'), r'\d+(\.\d+){1,2}', '{game}', 'game version')
    main = main.replace(fine.group(0), '<p class="fine" id="get" data-t-line="%s"><span id="dl-line">&nbsp;</span>'
                        '<span id="dl-none" hidden>%s</span></p>' % (line, w['none']))
    name = one(r'<p class="release-name">([^<]+)</p>', 'the release block: name')
    meta = one(r'<p class="release-meta">([^<]+)</p>', 'the release block: facts')
    head = one(r'<section class="release" id="download">', 'the release block')
    name_t = numbered(name.group(1), r'\d+(\.\d+){2,3}', '{version}', 'program version')
    parts = meta.group(1).split(' · ')
    if len(parts) != 4 or 'Windows' not in parts[2]:
        stop('the sample: the release line is no longer «date · game · Windows · size»: «%s»' % meta.group(1))
    game_t = numbered(parts[1], r'\d+(\.\d+){1,3}', '{game}', 'game version')
    size_t = numbered(parts[3], r'\d+([.,]\d+)?', '{n}', 'size')
    main = main.replace(head.group(0), '<section class="release" id="download" data-t-name="%s" data-t-before="{date} · %s · " '
                        'data-t-after=" · {size}" data-t-mb="%s">' % (name_t, game_t, size_t))
    main = main.replace(name.group(0), '<p class="release-name" id="rel-name">%s</p>' % squeeze(name_t.replace('{version}', '')))
    return main.replace(meta.group(0), '<p class="release-meta"><span id="rel-before" hidden></span><span id="rel-none" hidden>%s · </span>'
                        '%s<span id="rel-after" hidden></span></p>' % (w['none'], parts[2]))


def with_plans(main):
    """«Готовые планы» stand before the band for authors: first what there is to take, then how to add one's own."""
    block = (SRC / 'plans.html').read_text(encoding='utf-8').rstrip('\n')
    for anchor in ('  <section class="authors"', '  <section class="release"'):
        if main.count(anchor) == 1:
            return main.replace(anchor, block + '\n\n' + anchor)
    stop('the sample: neither the authors band nor the release block — nowhere to put «Готовые планы»')


SAMPLE_TITLE, SAMPLE_MAIN = sample()
SAMPLE_HOOKED = hooked(SAMPLE_MAIN)
if '--units' in ARGS:
    # what a translator of the main page gets: every piece of the sample's text that needs a translation, in page order
    print(json.dumps([SAMPLE_TITLE] + [u for u in units(SAMPLE_HOOKED) if not own(u)], ensure_ascii=False, indent=1))
    raise SystemExit(0)


def missing_words(code):
    """Pieces of the sample's text a language's table has no translation for (None — the language has no table)."""
    path = SRC / ('overview.%s.json' % code)
    if not path.is_file():
        return None
    table = json.loads(path.read_text(encoding='utf-8'))
    return [u for u in [SAMPLE_TITLE] + units(SAMPLE_HOOKED) if u not in table and not own(u)]


def main_page(lang, w):
    """The main page of a language: (body with marks, title, description, the link picture's description, note)."""
    code = lang['code']
    if code == SOURCE or missing_words(code) == []:
        main, title = SAMPLE_HOOKED, SAMPLE_TITLE
        if code != SOURCE:
            table = json.loads((SRC / ('overview.%s.json' % code)).read_text(encoding='utf-8'))
            main, title = translated(main, table), table.get(title, title)
        main = with_plans(live(main, w))
        lead = re.search(r'<p class="lead">(.*?)</p>', main, re.S)
        first = re.search(r'<div class="product"><img [^>]*alt="([^"]*)"', main)
        if not lead or not first:
            stop('the sample: no sentence under the headline or no first picture')
        return main, title, squeeze(re.sub(r'<[^>]+>', ' ', lead.group(1))), first.group(1), None
    kept = SRC / ('overview.%s.html' % code)
    if not kept.is_file():
        return None
    p = PAGES[0].get(code)
    if not p or 'og_alt' not in p:
        stop('pages.json: the kept main page of %s needs its title, description and og_alt' % code)
    lack = missing_words(code)
    note = ('%s: the main page is a fragment kept from an earlier sample (src/overview.%s.html) — %s'
            % (code, code, 'no word table yet' if lack is None else '%d piece(s) of the sample have no translation' % len(lack)))
    return kept.read_text(encoding='utf-8').rstrip('\n'), p['title'], p['description'], p['og_alt'], note


def lacks(lang):
    """What a language still has to get before it can be on the site: {what kind: [the things]}."""
    code, miss = lang['code'], {}
    if code not in conf['words']:
        miss.setdefault('words', []).append('words.%s.json' % code)
    for page in PAGES[1:]:
        if code not in page:
            miss.setdefault('words', []).append('titles of «%s» in words.%s.json' % (page['id'], code))
        if not (SRC / ('%s.%s.html' % (page['id'], code))).is_file():
            miss.setdefault('words', []).append('%s.%s.html' % (page['id'], code))
    if code != SOURCE and missing_words(code) != [] and not (SRC / ('overview.%s.html' % code)).is_file():
        miss.setdefault('words', []).append('the main page: overview.%s.json' % code)
    for name in ['%s-%s.webp' % (n, code) for n in PICTURES] + ['og-%s.png' % code]:
        if not (SITE / 'assets' / name).is_file():
            miss.setdefault('pictures', []).append(name)
    return miss


def said(miss):
    """The same in a line: texts are named one by one, pictures — in site/assets — by their number unless they are few."""
    parts = list(miss.get('words', []))
    pics = miss.get('pictures', [])
    if pics:
        parts.append('%d picture(s) in site/assets' % len(pics) if len(pics) > 2 else ', '.join(pics))
    return '; '.join(parts)


# --- pages ----------------------------------------------------------------------------------------------------------
def esc(text):
    return htmllib.escape(text, quote=True)


def widen_csp(page, extra):
    """A section page may need one more source in the pages' Content-Security-Policy (the boss pages: the hit loops and
    their stills from the clips address): {directive: source} — added to that directive, a missing directive is added."""
    if not extra:
        return page
    m = re.search(r'(<meta http-equiv="Content-Security-Policy" content=")([^"]*)(")', page)
    rules = [r.strip() for r in m.group(2).split(';') if r.strip()]
    for name, source in sorted(extra.items()):
        at = next((i for i, r in enumerate(rules) if r.split()[0] == name), None)
        if at is None:
            rules.insert(1, '%s %s' % (name, source))
        elif source not in rules[at].split():
            rules[at] += ' ' + source
    return page[:m.start(2)] + '; '.join(rules) + page[m.end(2):]


def shell(lang, langs, here, page_id, alt, w, pictures, og):
    """What every page of a language has in common (the header, the head's addresses): the values for layout.html.
    «alt» — the page's address after the language's folder: the same page in other languages is there."""
    code = lang['code']
    v = {'lang': lang['tag'], 'code': code, 'language': lang, 'locale': lang['locale'], 'page': page_id,
         'root': '../' * here.count('/'), 'w': w, 'pictures': pictures, 'canonical': ORIGIN + here,
         'og_image': ORIGIN + 'assets/og-%s.png' % og, 'og_locale': lang['locale'].replace('-', '_'),
         'og_alternates': '\n'.join('<meta property="og:locale:alternate" content="%s">' % o['locale'].replace('-', '_')
                                    for o in langs if o is not lang),
         'hreflangs': '\n'.join(['<link rel="alternate" hreflang="%s" href="%s">' % (o['tag'], ORIGIN + o['dir'] + alt)
                                 for o in langs] +
                                ['<link rel="alternate" hreflang="x-default" href="%s">' % (ORIGIN + alt)]),
         # the header: the current language by its name (the region in brackets is kept for the list), the list — all
         # of them in the program's order; a link to the general address carries «?lang=en»: English asked for by name
         'lang_name': esc(re.sub(r'\s*\(.*\)$', '', lang['name'])),
         'lang_code': code.upper(),                    # stands in for the name where the header is too narrow for it (site.js)
         'lang_menu': ''.join(
             '<span class="here" lang="%s" aria-current="true">%s</span>' % (o['tag'], esc(o['name'])) if o is lang else
             '<a href="%s%s" lang="%s" hreflang="%s" data-lang="%s">%s</a>'
             % (rel(here, o['dir'] + alt), '?lang=en' if o['code'] == GENERAL else '', o['tag'], o['tag'], o['code'], esc(o['name']))
             for o in langs),
         # the page of the general address tells lang.js where its twins are: a first visit goes to the browser's language
         'html_attrs': ' data-locale="%s"' % lang['locale'] + (
             ' data-root="%s" data-page="%s" data-langs="%s"' % ('../' * here.count('/'), alt,
                                                                 ' '.join(o['code'] for o in langs if o is not lang))
             if code == GENERAL and len(langs) > 1 else ''),
         'ggg_lang': ' lang="en"' if lang['tag'] != 'en' else '',
         # «Боссы», «Эмоции», «Уникальные» and «Свойства» in the header of every page; on a section's own pages it is
         # marked as the current place
         'bosses': rel(here, lang['dir'] + 'bosses/'), 'bosses_here': '',
         'emotions': rel(here, lang['dir'] + 'emotions/'), 'emotions_here': '',
         'uniques': rel(here, lang['dir'] + 'uniques/'), 'uniques_here': '',
         'mods': rel(here, lang['dir'] + 'mods/'), 'mods_here': '', 'extra_head': ''}
    for q in PAGES:
        v[q['id']] = rel(here, lang['dir'] + q['dir'])
    v['brand_href'] = '#top' if page_id == 'overview' else v['overview']
    # the program's languages by their own names — the list of the install page
    v['program_langs'] = ', '.join('<span lang="%s">%s</span>' % (o['tag'], esc(o['name'])) for o in everyone)
    v['dl_href'] = ('' if page_id == 'install' else v['install']) + '#download'
    v['plans_offer'] = w.get('plans_offer', '').replace(
        '{link}', '<a data-contact href="%s#contact" rel="noopener noreferrer"></a>' % v['about'])
    return v


def build(langs, donor):
    """Pages of the given languages. «donor» (a trial build only): the language whose texts stand in for missing ones."""
    out = {}
    for lang in langs:
        code = lang['code']
        w = words(lang) or words(donor)
        if donor and words(donor):
            w = dict(words(donor), **w)        # a trial build: a shell word the language lacks yet is the general one's
        text = lang if conf['words'].get(code) else donor                    # whose fragments and titles this language shows
        pictures = code if all(asset('%s-%s.webp' % (n, code)) for n in PICTURES) else (donor or lang)['code']
        og = code if asset('og-%s.png' % code) else (donor or lang)['code']
        main = main_page(text, words(text))
        if main is None:
            stop('%s: no main page (no word table, no kept fragment)' % code)
        if main[4] and main[4] not in notes:
            notes.append(main[4])
        for page in PAGES:
            here = lang['dir'] + page['dir']
            v = shell(lang, langs, here, page['id'], page['dir'], w, pictures, og)
            if page['id'] == 'overview':
                body, title, description = main[:3]
                og_title, name = title, 'the main page (%s)' % text['code']
            else:
                p = page[text['code']]
                title, og_title, description = p['title'], p['og_title'], p['description']
                name = '%s.%s.html' % (page['id'], text['code'])
                body = (SRC / name).read_text(encoding='utf-8').rstrip('\n')
            # the link picture is one for all pages of a language: the main page's headline and its first picture
            v.update(title=esc(title), og_title=esc(og_title), description=esc(description), og_description=esc(description),
                     og_alt=esc(main[3]))
            body = fill(body, v, name)
            # no line begins with a dash: in the page's own text the space before a dash does not break
            body = body.replace(' — ', '&nbsp;— ').replace(' – ', '&nbsp;– ')
            # the first page lays its own sections out; the others are one column of text
            v['body'] = body if page['id'] == 'overview' else '<div class="wrap page">\n%s\n</div>' % body
            page_html = fill(layout, v, 'layout.html')
            # a link to a place on this very page is just «#place»: nothing is loaded again
            out[here + 'index.html'] = page_html.replace('href="./#', 'href="#').replace('\r\n', '\n')
        # the section «Боссы» (work/site/tools/bosses/pages.py): the list, a page per boss, «Карты»
        for sp in section.pages(lang):
            v = shell(lang, langs, sp['here'], sp['page'], sp['alt'], w, pictures, og)
            v.update(title=esc(sp['title']), og_title=esc(sp['og_title']), description=esc(sp['description']),
                     og_description=esc(sp['description']), og_alt=esc(main[3]), bosses_here=' here')
            v['extra_head'] = ''.join(
                '\n<link rel="stylesheet" href="%sassets/%s">' % (v['root'], a) if a.endswith('.css') else
                '\n<script src="%sassets/%s" defer></script>' % (v['root'], a) for a in sp['assets'])
            body = fill(sp['body'], v, 'bosses: %s' % sp['here'])
            v['body'] = body.replace(' — ', '&nbsp;— ').replace(' – ', '&nbsp;– ')
            page_html = widen_csp(fill(layout, v, 'layout.html'), sp.get('csp'))
            out[sp['here'] + 'index.html'] = page_html.replace('href="./#', 'href="#').replace('\r\n', '\n')
            if 'count' in sp and lang['code'] == GENERAL:
                section_count[0] += 1
                section_count[1] += sp['count'][0]
                section_count[2] += sp['count'][0] + sp['count'][1]
            if sp.get('loops') and lang['code'] == GENERAL:
                section_loops.append(sp['alt'])
        # the section «Жидкие эмоции» (work/site/tools/emotions/pages.py): the amulet recipes and the jewels page
        for sp in emotions.pages(lang):
            v = shell(lang, langs, sp['here'], sp['page'], sp['alt'], w, pictures, og)
            v.update(title=esc(sp['title']), og_title=esc(sp['og_title']), description=esc(sp['description']),
                     og_description=esc(sp['description']), og_alt=esc(main[3]), emotions_here=' here')
            v['extra_head'] = ''.join(
                '\n<link rel="stylesheet" href="%sassets/%s">' % (v['root'], a) if a.endswith('.css') else
                '\n<script src="%sassets/%s" defer></script>' % (v['root'], a) for a in sp['assets'])
            body = fill(sp['body'], v, 'emotions: %s' % sp['here'])
            v['body'] = body.replace(' — ', '&nbsp;— ').replace(' – ', '&nbsp;– ')
            page_html = fill(layout, v, 'layout.html')
            out[sp['here'] + 'index.html'] = page_html.replace('href="./#', 'href="#').replace('\r\n', '\n')
        # the section «Уникальные предметы» (work/site/tools/uniques/pages.py): one page of three tables
        for sp in uniques.pages(lang):
            v = shell(lang, langs, sp['here'], sp['page'], sp['alt'], w, pictures, og)
            v.update(title=esc(sp['title']), og_title=esc(sp['og_title']), description=esc(sp['description']),
                     og_description=esc(sp['description']), og_alt=esc(main[3]), uniques_here=' here')
            v['extra_head'] = ''.join(
                '\n<link rel="stylesheet" href="%sassets/%s">' % (v['root'], a) if a.endswith('.css') else
                '\n<script src="%sassets/%s" defer></script>' % (v['root'], a) for a in sp['assets'])
            body = fill(sp['body'], v, 'uniques: %s' % sp['here'])
            v['body'] = body.replace(' — ', '&nbsp;— ').replace(' – ', '&nbsp;– ')
            page_html = fill(layout, v, 'layout.html')
            out[sp['here'] + 'index.html'] = page_html.replace('href="./#', 'href="#').replace('\r\n', '\n')
        # the section «Свойства» (work/site/tools/mods/pages.py): the first page of classes and a page per class
        for sp in mods.pages(lang):
            v = shell(lang, langs, sp['here'], sp['page'], sp['alt'], w, pictures, og)
            v.update(title=esc(sp['title']), og_title=esc(sp['og_title']), description=esc(sp['description']),
                     og_description=esc(sp['description']), og_alt=esc(main[3]), mods_here=' here')
            v['extra_head'] = ''.join(
                '\n<link rel="stylesheet" href="%sassets/%s">' % (v['root'], a) if a.endswith('.css') else
                '\n<script src="%sassets/%s" defer></script>' % (v['root'], a) for a in sp['assets'])
            body = fill(sp['body'], v, 'mods: %s' % sp['here'])
            v['body'] = body.replace(' — ', '&nbsp;— ').replace(' – ', '&nbsp;– ')
            page_html = fill(layout, v, 'layout.html')
            out[sp['here'] + 'index.html'] = page_html.replace('href="./#', 'href="#').replace('\r\n', '\n')
    return out


def sitemap(pages):
    """sitemap.xml of the whole site: every page of every language (404.html is not a page)."""
    urls = sorted(ORIGIN + path[:-len('index.html')] for path in pages if path.endswith('index.html'))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + ''.join('<url><loc>%s</loc></url>\n' % u for u in urls) + '</urlset>\n')


def lint(pages, langs):
    """What the pages' own rules forbid, and links that lead nowhere."""
    bad = []
    ids = {path: set(re.findall(r'\sid="([^"]+)"', page)) for path, page in pages.items() if path.endswith('.html')}
    for path, page in pages.items():
        if not path.endswith('.html'):
            continue                 # the section's scripts and styles, sitemap.xml: files, not pages
        if '{{' in page or '}}' in page:
            bad.append('%s: a mark is left' % path)
        if re.search(r'<[^>]+\sstyle=', page) or re.search(r'<style\b', page):
            bad.append('%s: an inline style (the Content-Security-Policy would drop it)' % path)
        if re.search(r'<script(?![^>]*\ssrc=)', page) or re.search(r'<[^>]+\son[a-z]+=', page):
            bad.append('%s: an inline script or handler' % path)
        folder = posixpath.dirname(path)
        for attr, url in re.findall(r'\s(href|src)="([^"]*)"', page):
            if re.match(r'(https?:|mailto:)', url):
                continue
            if url.startswith('/'):
                bad.append('%s: %s="%s" starts at the root — only relative paths' % (path, attr, url))
                continue
            target, _, frag = url.partition('#')
            target = target.split('?')[0]
            full = posixpath.normpath(posixpath.join(folder, target)) if target else path
            if target.endswith('/') or target in ('', '.'):
                full = (full + '/index.html').lstrip('./') if target else path
                full = full.replace('//', '/')
                if full == 'index.html/index.html':
                    full = 'index.html'
            if full in pages:
                if frag and frag not in ids[full]:
                    bad.append('%s: %s="%s" — no id «%s» on %s' % (path, attr, url, frag, full))
            elif full in RETIRED:
                bad.append('%s: %s="%s" — a page the site no longer has (retired)' % (path, attr, url))
            elif not (SITE / full).is_file() and not (OUT / full).is_file():
                # update/latest.json and plans/index.json appear with the first release: a link to them may wait
                if full not in ('update/latest.json', 'plans/index.json'):
                    bad.append('%s: %s="%s" — no such file in site/' % (path, attr, url))
    return bad


def lost_page(langs):
    """404.html — the page the hosting gives for any missing address, at any depth: its paths start at the root, its
    styles are inside (it has a policy of its own), and it names every language's first page by the language's name."""
    links = ''.join('<a href="/%s" lang="%s" hreflang="%s">%s</a>' % (x['dir'], x['tag'], x['tag'], esc(x['name'])) for x in langs)
    page = (SRC / '404.html').read_text(encoding='utf-8')
    if page.count('{{langs}}') != 1:
        stop('src/404.html: the mark {{langs}} must stand in it once')
    return page.replace('{{langs}}', links).replace('\r\n', '\n')


everyone = program_languages()
general = next((x for x in everyone if x['code'] == GENERAL), None)
if not general or lacks(general):
    stop('the general address is %s, and it lacks: %s' % (GENERAL, said(lacks(general)) if general else 'its language file'))
if trial:
    trial.mkdir(parents=True, exist_ok=True)
    (trial / 'assets').mkdir(exist_ok=True)
    langs = everyone
    for lang in langs:
        miss = lacks(lang)
        if said(miss):
            notes.append('%s (%s): borrowed from %s — %s' % (lang['code'], lang['name'], GENERAL, said(miss)))
else:
    langs = [x for x in everyone if not lacks(x)]
    notes += ['%s (%s) is not on the site yet — it lacks: %s' % (x['code'], x['name'], said(lacks(x)))
              for x in everyone if lacks(x)]
# the section «Боссы» goes out in every language of the site at once: a language that lacks one of its words or attack
# names stops the build (a trial build borrows them from English and says so)
section = bosses_pages.Section(project, everyone, GENERAL, pics=boss_pics, clips=clips_address)
# site/ takes only a picture set named by a game version (pics.py writes no other into src/bosses/pics; this is the second lock)
if section.pics and not trial and not re.fullmatch(r'\d+(\.\d+)+', str(section.pics.get('set'))):
    stop('src/bosses/pics holds the set «%s», not named by a game version — not for site/ (pics.py <project>)'
         % section.pics.get('set'))
section_count = [0, 0, 0]
section_loops = []                                    # boss pages with hit loops (the general language's addresses)
for _lang in langs:
    _miss = section.lacks(_lang['code'])
    if _miss and trial:
        notes.append('%s: the section «Боссы» borrows from %s — %s' % (_lang['code'], GENERAL, '; '.join(_miss)))
    elif _miss:
        stop('the section «Боссы» in %s (%s) lacks: %s — nothing written' % (_lang['name'], _lang['code'], '; '.join(_miss)))
# the section «Жидкие эмоции»: the same rule — a language that lacks a word of it stops the build
emotions = emotions_pages.Section(project, everyone, GENERAL, bosses_pages.sort_key, bosses_pages.plural)
for _lang in langs:
    _miss = emotions.lacks(_lang['code'])
    if _miss and trial:
        notes.append('%s: the section «Жидкие эмоции» borrows from %s — %s' % (_lang['code'], GENERAL, '; '.join(_miss)))
    elif _miss:
        stop('the section «Жидкие эмоции» in %s (%s) lacks: %s — nothing written' % (_lang['name'], _lang['code'], '; '.join(_miss)))
if emotions.no_icon:
    notes.append('the section «Жидкие эмоции»: %d node icon(s) are not in src/emotions/pics yet — their rows stand without a '
                 'picture (work/site/tools/emotions/fetch.py)' % len(emotions.no_icon))
# the section «Уникальные предметы»: the same rule again
uniques = uniques_pages.Section(project, everyone, GENERAL, bosses_pages.sort_key, bosses_pages.plural)
for _lang in langs:
    _miss = uniques.lacks(_lang['code'])
    if _miss and trial:
        notes.append('%s: the section «Уникальные предметы» borrows from %s — %s' % (_lang['code'], GENERAL, '; '.join(_miss)))
    elif _miss:
        stop('the section «Уникальные предметы» in %s (%s) lacks: %s — nothing written' % (_lang['name'], _lang['code'], '; '.join(_miss)))
if uniques.no_pic:
    notes.append('the section «Уникальные предметы»: %d picture(s) are not in src/uniques/pics — their rows stand without a '
                 'picture (work/site/tools/uniques/fetch.py: pics, then shrink)' % len(uniques.no_pic))
# the section «Свойства»: the same rule again
mods = mods_pages.Section(project, everyone, GENERAL, bosses_pages.sort_key, bosses_pages.plural)
for _lang in langs:
    _miss = mods.lacks(_lang['code'])
    if _miss and trial:
        notes.append('%s: the section «Свойства» borrows from %s — %s' % (_lang['code'], GENERAL, '; '.join(_miss)))
    elif _miss:
        stop('the section «Свойства» in %s (%s) lacks: %s — nothing written' % (_lang['name'], _lang['code'], '; '.join(_miss)))
if mods.no_pic:
    notes.append('the section «Свойства»: %d picture(s) are not in src/mods/pics — they stand as empty frames '
                 '(work/site/tools/mods/fetch.py: pics, then shrink)' % len(mods.no_pic))
pages = build(langs, general if trial else None)
# what a section no longer builds: a link to it stops the build, its old file leaves site/ (below)
RETIRED = set(section.retired(everyone))
pages.update(section.assets(langs))
pages.update(emotions.assets(langs))       # its pictures are bytes: assets/emo/*.webp
pages.update(uniques.assets(langs))        # and its pictures: assets/uniq/*.webp
pages.update(mods.assets(langs))           # and the pictures of «Свойства»: assets/mods/*.webp
pages['sitemap.xml'] = sitemap(pages)
pages.update(section.moved_pages(langs, ORIGIN))    # former addresses of bosses that are now a part of another page: they only lead there
styles = (CSS_HEAD + (SAMPLE / 'mock.css').read_text(encoding='utf-8').rstrip('\n') + '\n'
          + (SRC / 'extra.css').read_text(encoding='utf-8')).replace('\r\n', '\n')
problems = lint(pages, langs)
if problems:
    print('\n'.join(problems))
    stop('%d problem(s): nothing written' % len(problems))
changed = []
pages = dict(pages)
pages['assets/site.css'] = styles
pages['404.html'] = lost_page(langs)
def raw(page):
    return page if isinstance(page, bytes) else page.encode('utf-8')


for path, page in pages.items():
    file = OUT / path
    if not file.is_file() or file.read_bytes() != raw(page):
        changed.append(path)
        if not check:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(raw(page))
# the files a section no longer builds leave site/ (a folder they emptied goes too): the hosting must not serve them
gone = sorted(path for path in RETIRED if path not in pages and (OUT / path).is_file())
for path in gone:
    changed.append(path)
    if not check:
        (OUT / path).unlink()
        folder = (OUT / path).parent
        if folder != OUT and not any(folder.iterdir()):
            folder.rmdir()
PICS_DIRS = ('assets/emo/', 'assets/uniq/', 'assets/mods/', 'assets/boss/')   # the pictures of the sections: a line each
for path, page in sorted(pages.items()):
    if not path.startswith(PICS_DIRS):
        print('%-26s %6d bytes%s' % (path, len(raw(page)), '  <- differs' if path in changed and check else
                                     ('  written' if path in changed else '')))
for path in gone:
    print('%-26s %s' % (path, '<- to remove (retired)' if check else 'removed (retired)'))
for PICS_DIR in PICS_DIRS:
    _pics = [p for p in pages if p.startswith(PICS_DIR)]
    _pics_changed = [p for p in _pics if p in changed]
    print('%-26s %6d bytes%s' % ('%s (%d pictures)' % (PICS_DIR, len(_pics)), sum(len(raw(pages[p])) for p in _pics),
                                 ('  <- %d differ' if check else '  %d written') % len(_pics_changed) if _pics_changed else ''))
print('languages: %s' % ', '.join('%s /%s' % (x['code'], x['dir']) for x in langs))
print('section «Жидкие эмоции» (game data %s): %d recipes on the tree, %d off the tree, %d emotions, node icons %d of %d' % (
    emotions.version, len(emotions.plain), len(emotions.hidden), len(emotions.emotions),
    len({n['icon'] for n in emotions.data['nodes'] if n['icon'] in emotions.pics}),
    len({n['icon'] for n in emotions.data['nodes'] if n['icon']})))
print('section «Уникальные предметы» (game data %s): %d items — %d by the orb from %d white items, %d only ready-made, %d from %d '
      'sources; without lines %d' % (uniques.version, len(uniques.uniques), sum(len(r) for _, r in uniques.orb), len(uniques.orb),
                                     len(uniques.drop), sum(len(r) for _, r in uniques.boss), len(uniques.boss),
                                     sum(1 for u in uniques.uniques if u['lines'][GENERAL] is None)))
print('section «Свойства» (game data %s): %d classes, %d kinds and sides with rows of %d' % (
    mods.version, len(mods.classes), sum(1 for c in mods.classes for k in c['kinds'] for s in 'PS'
                                         if (mods.rows.get(k['page']) or {}).get(s)),
    sum(2 * len(c['kinds']) for c in mods.classes)))
print('section «Боссы» (game data %s): %d bosses, %d with a page, %d attacks with a number, %d cards' % (
    section.version, len(section.bosses), section_count[0], section_count[1], section_count[2]))
print('  hit loops: %s' % ('%d page(s) with frames (%s), address %s' % (len(section_loops), ', '.join(section_loops), section.clips)
                            if section_loops else 'no frames (%s)' % (
                                'address %s; no bundle of src/bosses/clips has loops' % section.clips if section.clips else
                                'no clips address: src/bosses/clips/address.txt is empty')))
_with_pic = [s for s in section.bosses if section.pics_of(s)]
print('  boss pictures: %s' % ('%d of %d bosses, set «%s» (%s)' % (
    len(_with_pic), len(section.bosses), section.pics.get('set'), section.pics_dir) if section.pics else
    'none (src/bosses/pics is empty: frames say there is no picture yet — work/site/tools/bosses/pics.py)'))
_pieces = [b.get('pieces') or {} for b in section.bosses.values()]
print('  pieces of the bosses\' skills: %d on the pages, %d without a sign of damage, %d with a sign of damage on no page' % (
    sum(p.get('placed', 0) for p in _pieces), sum(p.get('silent', 0) for p in _pieces),
    sum(len(p.get('unplaced') or []) for p in _pieces)))
for note in notes:
    print('  ' + note)
if check and changed:
    stop('site/ differs from work/site/src (and the sample) in %d file(s): run build_site.py' % len(changed))
print('%d pages, 404.html and the stylesheet%s: %s' % (len(pages) - 2, ' -> %s' % trial if trial else '',
                                             'the same as the sources' if not changed else ('%d written' % len(changed))))
