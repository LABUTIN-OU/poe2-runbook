# -*- coding: utf-8 -*-
"""Raw pictures of the program for its site — from a trial copy with a fictional hero, never from the player's own data.

    python -X utf8 make_shots.py <program folder with planner/> <project> <work dir> <out dir> <language code> [port] [names]

One run for one language (any language of the program). The pictures need three states of the hero, one after another
(SCENES): the first act at the step «Hunting Grounds» — the page, the list, the boss, «Разбор», the editor; maps with a
good find — the answer of F2; maps with items that each lack one thing — «Крафт». For each: fresh trial data in that
language of the game client (prep_trial.py: the plan of the site's catalogue, a log and items made up from the game's
tables) -> the program's server on a free port (every data path inside the work dir; --offline: no request leaves the
computer) -> an ordinary state of the hero (dress_trial.py) -> pictures in a hidden Chrome. The program shows its pages in
the client's language by itself and counts the hero's damage with the copy of Path of Building that stands beside it: the
program folder needs planner/ AND pob/. Each picture is taken twice as dense as it is shown at its largest on the site, so
nothing is resampled afterwards (pack_shots.py only places two of them on a canvas). The servers are this script's own
children and are stopped at the end. «names» — only these pictures, by their names with commas (answer,craft); without it —
all of them.

What is taken (names get the language at the end; «shown» is the largest width on the page, set by the sample):
  window  the «Игра» page in the program's window, down to the step card      shown 1040 -> 2080 px   «Вы просто играете»
  tiles   the three time tiles of that page: stage, act, current zone         shown 1040 -> 2080 px   «В темпе автора»
  time    «Разбор»: steps, time bars with the target mark, time in the zone   shown  876 -> 1752 px   «Каждая минута на счету»
  plan    «Редактор», the route tab: steps and their target time              shown  511 -> 1040 px   «Знаете, как лучше?»
  answer  the answer of F2 to a find that is better: damage, survivability    shown  560 -> 1120 px   «Надеть или выбросить»
  list    the step list that stands over the game, opened                     shown  832 -> 1664 px   the first screen
  late    the same list with one goal late, its first rows close up           shown  992 -> 1984 px   «Красная строка не уйдёт»
  craft   «Крафт»: the block «Улучшение надетого» — every worn item's step    shown  876 -> 1752 px   «Улучшить или заменить»
  boss    the fight of the step's boss on the «Игра» page, its hits opened    shown  876 -> 1752 px   «Рисковать или нет»
The list is taken at the moment the step's time reads LIST_TIME: the page's description of that picture names it.
Beside every picture <name>-<code>.txt holds all the text inside its frame — words_check.py reads it."""
import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from cdp import Chrome  # noqa: E402

program, project, work, out = (Path(a).resolve() for a in sys.argv[1:5])
lang = sys.argv[5]
port = int(sys.argv[6]) if len(sys.argv) > 6 else 4751
ONLY = set(sys.argv[7].split(',')) if len(sys.argv) > 7 else None      # only these pictures; None — all of them
HERO = 'Проба' if lang == 'ru' else 'Trial'
# the editor's tab with the route, by the program's own name for it in this language
TAB = 'Маршрут' if lang == 'ru' else json.loads((program / 'planner' / 'lang' / ('%s.json' % lang)).read_text(encoding='utf-8'))['texts']['Маршрут']
WINDOW, WINDOW_RATIO = 2080, 1400 / 1850                 # the program's window: pixels wide; height to width, as in the sample page
TILES, TILES_RATIO = 2080, 212 / 1772                    # the strip of time tiles: pixels wide; height to width, as in the sample
REVIEW, REVIEW_PAD = (1752, 984), (72, 52)               # the «Разбор» picture's canvas and the least margins of its piece, pixels
PLAN = (1040, 584)                                       # the editor picture, pixels
LIST, CLOSE, ANSWER = 1664, 1984, 1120                   # pixels wide; the windows themselves are 540 and 480 points
CRAFT, BOSS = 1752, 1752                                 # pixels wide: a block of the «Крафт» page, a fight of the «Игра» page
CLOSE_ROWS = 3                                           # the close-up: so many first rows of the list
LATE = 'skill-essence-drain'                             # the goal left undone: its row is red in the list
LIST_TIME = '1:26'                                       # the step's time on the list picture
# the states of the hero: whose items (items.py HEROES) -> the plan's step the hero stands on, the pictures taken there
SCENES = {'act1': ('hunting', ('list', 'late', 'boss', 'window', 'tiles', 'time', 'plan')), 'maps': ('maps-70', ('answer',)), 'craft': ('maps-70', ('craft',))}
URL = 'http://127.0.0.1:%d' % port


def free(p):
    s = socket.socket()
    try:
        s.bind(('127.0.0.1', p))
        return True
    except OSError:
        return False
    finally:
        s.close()


def run(script, *args):
    subprocess.run([sys.executable, '-X', 'utf8', str(HERE / script)] + [str(a) for a in args], check=True)


def view():
    with urllib.request.urlopen('%s/api/view?lang=%s' % (URL, lang), timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))


def mark(goal, status):
    req = urllib.request.Request(URL + '/api/mark', data=json.dumps({'goal': goal, 'status': status}).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8')).get('ok')


def want(*names):
    return ONLY is None or any(n in ONLY for n in names)


def trial_hero():
    """The page is the trial one: the hero on it is the fictional hero and nobody else."""
    v = view()
    names = {r.get('name') for r in v.get('runs') or []} | {v['hero'].get('name')}
    if names != {HERO}:
        raise SystemExit('NOT the trial hero on port %d — no picture taken' % port)


if not free(port) or not free(port + 7):
    raise SystemExit('port %d or %d is busy' % (port, port + 7))
out.mkdir(parents=True, exist_ok=True)
server, chrome = None, None


def stop_server():
    global server
    if server is not None:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()
        server = None


def scene(hero):
    """The trial hero of this state, freshly made, in the program's own server."""
    global server
    stop_server()
    trial = work / 'trial' / ('%s-%s' % (lang, hero))
    run('prep_trial.py', project, trial, lang, SCENES[hero][0], hero)
    for _ in range(40):
        if free(port):
            break
        time.sleep(0.25)
    server = subprocess.Popen(
        [sys.executable, '-X', 'utf8', '-B', '-u', str(program / 'planner' / 'server.py'), '--port', str(port),
         '--log', str(trial / 'game' / 'logs' / 'Client.txt'), '--runs', str(trial / 'runs'),
         '--archive', str(trial / 'archive'), '--config', str(trial / 'config.ini'),
         '--filters', str(trial / 'OnlineFilters'), '--plans', str(trial / 'plans'),
         '--settings', str(trial / 'settings.json'), '--clip-file', str(trial / 'clip' / 'now.txt'),
         '--hotkey-file', str(trial / 'clip' / 'key.txt'), '--catalog', str(project / 'catalog' / 'data'),
         '--knowledge', str(project / 'knowledge'), '--lang', 'en', '--offline'],
        cwd=str(program), stdout=open(trial / 'server.log', 'w', encoding='utf-8'), stderr=subprocess.STDOUT)
    for _ in range(160):
        try:
            view()
            break
        except OSError:
            time.sleep(0.25)
    trial_hero()
    log = (trial / 'server.log').read_text(encoding='utf-8', errors='replace')
    if 'catalogue: version' not in log:
        raise SystemExit('the trial server runs without the game-data catalogue — see %s' % (trial / 'server.log'))
    run('dress_trial.py', port, lang, trial, 'dress')
    if 'damage count: ready' not in (trial / 'server.log').read_text(encoding='utf-8', errors='replace'):
        raise SystemExit('the trial server does not count damage (no pob/ beside planner/?) — see %s' % (trial / 'server.log'))
    return trial


try:
    chrome = Chrome(str(work / 'chrome-profile'), port + 7)
    tab = chrome.tab()

    def page(path, width, height, scale, ready):
        tab.size(width, height, scale=scale, dark=True)
        tab.go(URL + path)
        tab.wait("document.readyState === 'complete' && (%s)" % ready, 40)
        time.sleep(2.0)
        shown = tab.js('document.documentElement.lang')
        if shown != lang:
            raise SystemExit('the page %s is shown in %r, %r wanted' % (path, shown, lang))

    def calm():
        """The «Взято» check of the tree points and other pop-ups leave by themselves in a few seconds."""
        for _ in range(40):
            if not tab.js("[...document.querySelectorAll('#cmp,#way,#pts')].some(e => e.getBoundingClientRect().height > 0)"):
                return
            time.sleep(0.5)

    # every piece of text a picture shows: text nodes and field values whose box lies inside the picture's frame
    SEEN = ("(function(c){var out=[], w=document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), n, r=document.createRange();"
            "var inside=function(b){var x=b.left+scrollX, y=b.top+scrollY; return b.width>0 && b.height>0 && x<c.x+c.width && x+b.width>c.x && y<c.y+c.height && y+b.height>c.y};"
            "var shown=function(e){for(;e;e=e.parentElement){var s=getComputedStyle(e); if(s.display==='none'||s.visibility==='hidden'||+s.opacity===0) return false;} return true};"
            "while((n=w.nextNode())){var t=n.nodeValue.trim(); if(!t||!shown(n.parentElement)) continue; r.selectNodeContents(n); if(inside(r.getBoundingClientRect())) out.push(t);}"
            "document.querySelectorAll('input,textarea,select').forEach(function(e){var t=(e.tagName==='SELECT'?(e.selectedOptions[0]||{}).text:e.value)||'';"
            "if(t.trim()&&shown(e)&&inside(e.getBoundingClientRect())) out.push(t.trim());});"
            "return out})(%s)")

    def take(name, clip, say=None, checked=False):
        if not checked:
            trial_hero()
        n = tab.shot(out / ('%s-%s.png' % (name, lang)), clip=clip)
        print('%-8s %7d bytes  %s x %s' % (name, n, round(clip['width'], 1), round(clip['height'], 1)))
        # what the picture says, for the check of words that are not in the page's language (words_check.py)
        (out / ('%s-%s.txt' % (name, lang))).write_text('\n'.join(tab.js(SEEN % json.dumps(clip))), encoding='utf-8')
        if say:
            print('   ', repr(tab.js(say)))

    def fit(path, width, pixels, ready):
        """A page in a window of the given width, at the density that makes its own width (without the gutter it
        keeps for the scrollbar) exactly the wanted number of pixels."""
        page(path, width, 900, pixels / (width - 15), ready)
        wide = round(tab.js('document.body.getBoundingClientRect().width'))     # the gutter is kept even with no scrollbar drawn
        if wide != width - 15:
            tab.size(width, 900, scale=pixels / wide, dark=True)
            time.sleep(1.0)
        return wide

    def dense(selector_js, pixels, pad=0):
        """The density at which the box a script returns is exactly «pixels» wide; the box at that density."""
        box = tab.js(selector_js)
        if not box:
            raise SystemExit('nothing to take: %s' % selector_js[:80])
        tab.size(940, 900, scale=pixels / (box['width'] + 2 * pad), dark=True)
        time.sleep(1.0)
        box = tab.js(selector_js)
        return {'x': box['x'] - pad, 'y': box['y'] - pad, 'width': box['width'] + 2 * pad, 'height': box['height'] + 2 * pad}

    def settled(selector, seconds):
        """Wait until the block has said everything: no «still counting» sign in it and its text stands still for three seconds."""
        text, since, end = None, time.time(), time.time() + seconds
        while time.time() < end:
            now = tab.js("(function(){var e=document.querySelector(%s); return e && !e.querySelector('.cx-spin') ? e.innerText : null})()" % json.dumps(selector))
            if now != text or not now:
                text, since = now, time.time()
            elif time.time() - since > 3:
                return
            time.sleep(0.25)
        raise SystemExit('%s is still counting after %d seconds' % (selector, seconds))

    # --- the step list that stands over the game: opened, as with Alt held ------------------------------------------------
    def step_list(name, pixels):
        page('/?ov=list&arm=0', 540, 600, pixels / 540, "document.querySelector('#app') && document.querySelector('#app').getBoundingClientRect().height > 30")
        tab.js('window.ovArm && (ovArm(0), ovArm(2))')
        tab.wait("document.documentElement.classList.contains('ov-armed') && !document.querySelector('#ovl .ovf')", 10)
        time.sleep(1.0)
        box = tab.rect('#app')
        if name == 'late':                          # the close-up: the late goal and the rows under it
            box['height'] = tab.js("(function(){var r=[...document.querySelectorAll('#ovl .ovr')].slice(0,%d).pop().getBoundingClientRect();"
                                   "return r.bottom + 5 - document.querySelector('#app').getBoundingClientRect().top})()" % CLOSE_ROWS)
            return take(name, box, "document.querySelector('#app').innerText.replace(/\\s+/g,' ')")
        # the list is taken in the very second the step's time reads LIST_TIME: wait for the second before it, then for it
        trial_hero()
        reads = "new RegExp('(^|[^0-9:])%s([^0-9]|$)').test(document.querySelector('#app').innerText)"
        m, s = (int(x) for x in LIST_TIME.split(':'))
        before = '%d:%02d' % divmod(m * 60 + s - 1, 60)
        try:
            tab.wait(reads % before, 90, every=0.1)
            tab.wait(reads % LIST_TIME, 5, every=0.03)
        except TimeoutError:
            raise SystemExit('the list never read %s — it reads: %r' % (LIST_TIME, tab.js("document.querySelector('#app').innerText.replace(/\\s+/g,' ')")))
        take(name, box, "document.querySelector('#app').innerText.replace(/\\s+/g,' ')", checked=True)

    def shoot_list(_trial):
        step_list('list', LIST)

    def shoot_late(_trial):
        # one goal is left undone: its row is red and stays in the list
        print('    leave undone:', LATE, mark(LATE, 0))
        time.sleep(1.0)
        step_list('late', CLOSE)
        print('    mark back   :', mark(LATE, 2))

    # --- the fight of the step's boss on the «Игра» page: the boss, the level word, the hits against this hero --------------
    def shoot_boss(_trial):
        page('/', 940, 900, 2, "document.querySelector('.status') && document.querySelector('details.bz > summary')")
        calm()
        tab.js("document.querySelector('details.bz > summary').click()")
        tab.wait("document.querySelector('details.bz .bz-row')", 20)
        tab.wait("[...document.querySelectorAll('details.bz img')].every(i => i.complete && i.naturalWidth)", 10)
        time.sleep(1.5)
        # from the heading above the boss's tile down to the end of the opened fight
        fight = ("(function(){var d=document.querySelector('details.bz'), c=d.previousElementSibling, h=c && c.previousElementSibling;"
                 "if(!c||!h||h.tagName!=='H3') return null; var a=h.getBoundingClientRect(), b=d.getBoundingClientRect();"
                 "return {x:b.left+scrollX, y:a.top+scrollY, width:b.width, height:b.bottom-a.top}})()")
        take('boss', dense(fight, BOSS, pad=10), "document.querySelector('details.bz').innerText.replace(/\\s+/g,' ')")

    # --- the «Игра» page in the program's window ---------------------------------------------------------------------
    def shoot_window(_trial):
        wide = fit('/', 940, WINDOW, "document.querySelector('.status') && document.querySelector('.zname') && document.querySelector('#s-route')")
        calm()
        take('window', {'x': 0, 'y': 0, 'width': wide, 'height': round(wide * WINDOW_RATIO)},
             "document.querySelector('.top').innerText.replace(/\\s+/g,' ') + ' | ' + document.querySelector('.srow').innerText.replace(/\\s+/g,' ')")

    # --- its three time tiles: stage, act, the current zone ------------------------------------------------------------
    def tiles_box(pad=8):
        """The three tiles with a margin of the page around them: «pad» at the sides, above and below as much as
        gives the strip the sample's proportion."""
        box = tab.js("(function(){var t=[...document.querySelectorAll('.tt')].map(e => e.getBoundingClientRect()).filter(r => r.width > 0);"
                     "if(!t.length) return null;"
                     "var l=Math.min(...t.map(r => r.left)), r=Math.max(...t.map(r => r.right)), a=Math.min(...t.map(r => r.top)), b=Math.max(...t.map(r => r.bottom));"
                     "return {x:l-%d+scrollX, y:a+scrollY, width:r-l+%d, height:b-a, n:t.length}})()" % (pad, 2 * pad))
        if box:
            tall = box['width'] * TILES_RATIO
            if tall < box['height'] + 4:
                raise SystemExit('the time tiles are taller than the strip of the sample allows: %r' % box)
            box['y'] -= (tall - box['height']) / 2
            box['height'] = tall
        return box

    def shoot_tiles(_trial):
        fit('/', 940, WINDOW, "document.querySelector('.status') && document.querySelector('.tt')")
        calm()
        box = tiles_box()
        if not box or box.pop('n') != 3:
            raise SystemExit('the «Игра» page shows no three time tiles: %r' % box)
        tab.size(940, 900, scale=TILES / box['width'], dark=True)
        time.sleep(1.0)
        box = tiles_box()
        box.pop('n')
        take('tiles', box, "[...document.querySelectorAll('.tt')].map(e => e.innerText.replace(/\\s+/g,' ')).join(' | ')")

    # --- «Разбор»: the table's left part — steps, bars with the target mark, time in the zone ----------------------------
    def shoot_time(_trial):
        # the piece with even margins on the canvas: as dense as its width allows, as many rows as the height allows
        page('/review', 940, 900, 2, "document.querySelector('#rv-tb tbody tr')")
        review_box = ("(function(room){var t=document.querySelector('#rv-tb').getBoundingClientRect(), top=document.querySelector('#rv-tb tbody').getBoundingClientRect().top-32,"
                      "c=document.querySelectorAll('#rv-tb thead th'), r=[...document.querySelectorAll('#rv-tb tbody tr')].filter(e => e.getBoundingClientRect().bottom-top<=room);"
                      "return {x:t.left+scrollX, y:top+scrollY, width:c[2].getBoundingClientRect().right-t.left, height:r.pop().getBoundingClientRect().bottom-top, n:r.length+1,"
                      "heads:[...c].map(e => e.innerText.trim())}})(%f)")
        scale = (REVIEW[0] - 2 * REVIEW_PAD[0]) / tab.js(review_box % 900)['width']
        tab.size(940, 900, scale=scale, dark=True)
        time.sleep(1.0)
        box = tab.js(review_box % ((REVIEW[1] - 2 * REVIEW_PAD[1]) / scale))
        print('    review columns:', box['heads'], 'rows:', box['n'])
        take('time', {k: box[k] for k in ('x', 'y', 'width', 'height')},
             "[...document.querySelectorAll('#rv-tb tbody tr')].slice(0, %d).map(r => r.innerText.replace(/\\s+/g,' ').trim()).join(' | ')" % box['n'])

    # --- «Редактор», the route tab ---------------------------------------------------------------------------------------
    def shoot_plan(_trial):
        wide = fit('/admin', 620, PLAN[0], "document.querySelector('nav.tabs button')")
        if not tab.js("(function(){var b=[...document.querySelectorAll('nav.tabs button')].find(e => e.textContent.trim() === %s);"
                      "if(b) b.click(); return !!b})()" % json.dumps(TAB)):
            raise SystemExit('the editor has no tab %r' % TAB)
        time.sleep(1.2)
        tabs = tab.js("document.querySelector('nav.tabs').getBoundingClientRect().top")
        take('plan', {'x': 0, 'y': tabs, 'width': wide, 'height': wide * PLAN[1] / PLAN[0]},
             "document.querySelector('nav.tabs').innerText.replace(/\\s+/g,' ') + ' | ' + "
             "document.querySelector('#app').innerText.replace(/\\s+/g,' ').slice(0, 160)")

    # --- the answer of F2 to the find, as its window over the game shows it --------------------------------------------------
    def shoot_answer(trial):
        page('/?ov=answer&arm=0', 480, 900, ANSWER / 480, "document.querySelector('#cmp')")
        run('dress_trial.py', port, lang, trial, 'copy')
        tab.wait("document.querySelector('#cmp').getBoundingClientRect().height > 150", 20)
        settled('#cmp', 40)
        take('answer', tab.rect('#cmp'), "document.querySelector('#cmp').innerText.replace(/\\s+/g,' ')")

    # --- «Крафт»: the block «Улучшение надетого» — what to do with every worn item and the chance of the step --------------
    def shoot_craft(_trial):
        page('/craft', 940, 900, 2, "document.querySelector('#cr-up .cr-row')")
        settled('#cr-up', 90)
        block = ("(function(){var r=document.querySelector('#cr-up').getBoundingClientRect();"
                 "return {x:r.left+scrollX, y:r.top+scrollY, width:r.width, height:r.height}})()")
        take('craft', dense(block, CRAFT), "document.querySelector('#cr-up').innerText.replace(/\\s+/g,' ')")

    for hero, (_step, names) in SCENES.items():
        if want(*names):
            trial = scene(hero)
            for name in names:
                if want(name):
                    globals()['shoot_' + name](trial)
finally:
    if chrome is not None:
        chrome.stop()
    stop_server()
