# -*- coding: utf-8 -*-
"""A static server for trying the site locally, close to how GitHub Pages serves it:
a folder's index.html for the folder, 404.html with status 404 for what is missing, nothing cached.

    python -X utf8 -u serve.py <site folder> <port> [overlay folder]

A file found in the overlay folder is served in place of the site's (and where the site has none), a folder's
index.html included: that is how update/latest.json is tried without ever creating it inside site/, and how a trial
build of all languages (build_site.py --trial) is looked at.

An empty file «<name>.hidden» in the overlay hides the site's file <name> (for a folder's address — its index.html):
the answer is 404 with 404.html, as the hosting answers a file it does not have. That is how the site is tried without
update/latest.json or plans/index.json while site/ has them; site/ itself is not touched. A file of the overlay itself
is served whatever marker stands beside it."""
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

root, port = Path(sys.argv[1]).resolve(), int(sys.argv[2])
overlay = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else None
HIDDEN = '.hidden'
TYPES = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
         '.json': 'application/json; charset=utf-8', '.webp': 'image/webp', '.png': 'image/png', '.ico': 'image/x-icon',
         '': 'text/plain; charset=utf-8'}


class Handler(SimpleHTTPRequestHandler):
    # one connection for many files. Under HTTP/1.0 every picture opened its own, and a walk over the boss pages in six
    # browsers used up all 16 384 free ports of the machine in two minutes: nothing else could connect (2026-12-25)
    protocol_version = 'HTTP/1.1'
    disable_nagle_algorithm = True          # headers and body go out separately: without this a kept connection waits

    def __init__(self, *args, **kw):
        super().__init__(*args, directory=str(root), **kw)

    def translate_path(self, path):
        here = Path(super().translate_path(path))
        if overlay is not None:
            try:
                over = overlay / here.relative_to(root)
            except ValueError:
                return str(here)
            if over.is_file():
                return str(over)
            # a folder's own page: the overlay's stands in for the site's, and for a folder the site does not have
            if path.split('?')[0].split('#')[0].endswith('/') and (over / 'index.html').is_file():
                return str(over / 'index.html')
        return str(here)

    def hidden(self):
        """The site's file this address names is hidden by an empty «<its name>.hidden» in the overlay."""
        if overlay is None:
            return False
        here = Path(SimpleHTTPRequestHandler.translate_path(self, self.path))
        try:
            over = overlay / here.relative_to(root)
        except ValueError:
            return False
        if self.path.split('?')[0].split('#')[0].endswith('/'):
            over = over / 'index.html'
        return not over.is_file() and over.with_name(over.name + HIDDEN).is_file()

    def send_head(self):
        if self.hidden():
            self.send_error(404)
            return None
        return super().send_head()

    def guess_type(self, path):
        return TYPES.get(Path(path).suffix.lower(), 'application/octet-stream')

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def send_error(self, code, message=None, explain=None):
        page = root / '404.html'
        if code == 404 and page.is_file():
            body = page.read_bytes()
            self.send_response(404)
            self.send_header('Content-Type', TYPES['.html'])
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(body)
            return
        super().send_error(code, message, explain)

    def list_directory(self, path):          # no folder listings, as on the hosting
        self.send_error(404)
        return None


class Server(ThreadingHTTPServer):
    """The standard server lets Windows give it a port that is already served, and the first server goes on answering:
    a check would read a foreign site and call it clean. Here a busy port is an error."""
    allow_reuse_address = False
    request_queue_size = 128            # several browsers at once; the default is 5


try:
    server = Server(('127.0.0.1', port), Handler)
except OSError as e:
    sys.exit('port %d is busy: %s' % (port, e))
# said only when the port is ours: a check waits for this line
print('site %s on http://127.0.0.1:%d/%s' % (root, port, ' (overlay %s)' % overlay if overlay else ''), flush=True)
server.serve_forever()
