"""Local web app: standard library HTTP server, JSON API and static files."""
import json
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import engine, fill, grid, hints, progress, setter
from .clue import parse_clue, parse_lengths
from .gridsolve import GridSolver, make_pool
from .lexicon import get_lexicon
from .text import letters

WEB = Path(__file__).parent / 'web'
SAMPLE = Path(__file__).resolve().parent.parent / 'sample_puzzles' / 'kegler_cryptic_1.puz'
HAND = progress.DATA / 'hand.ttf'      # optional: the player's own font for grid letters
TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css'}
MAX_BODY = 2_000_000


def read_clue(d):
    lengths = parse_lengths(str(d.get('enum', ''))) or None
    return parse_clue(str(d['text']), lengths, str(d.get('pattern', '')))


def api_clue(d):
    clue = read_clue(d)
    if not clue.tokens:
        raise ValueError('This clue has no words yet')
    found = engine.solve(clue, top=12, suggestions=d.get('suggestions', ()))
    return dict(solutions=[s.to_dict() for s in found])


def api_explain(d):
    clue = read_clue(d)
    answer = letters(d['answer'])
    if len(answer) != clue.length:
        raise ValueError('The answer does not match the length given')
    if not clue.tokens:
        raise ValueError('This clue has no words yet')
    return dict(solution=engine.explain(clue, answer).to_dict())


def api_test(d):
    """How would a solver without crossing letters fare with this clue?"""
    clue = read_clue({**d, 'pattern': ''})
    answer = letters(d['answer'])
    mine = api_explain({**d, 'pattern': ''})['solution']
    ranked = engine.solve(clue, top=0, suggestions=[answer])
    rank = next((i + 1 for i, s in enumerate(ranked) if s.answer == answer), None)
    return dict(solution=mine, rank=rank, rivals=[s.to_dict() for s in ranked[:4] if s.answer != answer][:3])


def api_fill(d):
    p = grid.Puzzle.from_dict(d['puzzle'])
    cells, message = fill.fill(p, min(.8, max(0, float(d.get('level', .6)))), seconds=12)
    enums = {}
    if cells:
        p.cells = cells
        lex = get_lexicon()
        for s in p.slots():
            parts = lex.display(p.pattern(s)).split()
            enums[s.id] = ','.join(str(len(x)) for x in parts) if len(parts) > 1 else ''
    return dict(cells=cells, message=message, enums=enums)


def api_options(d):
    p = grid.Puzzle.from_dict(d['puzzle'])
    if d['slot'] not in {s.id for s in p.slots()}:
        raise ValueError('That answer is no longer in the grid')
    return dict(options=fill.options(p, d['slot']))


def api_template(d):
    """A block pattern known to be fillable with familiar words."""
    size = min(21, max(5, int(d['size'])))
    for _ in range(8):
        p = grid.template(size)
        if fill.fill(p, .6, seconds=1.5)[0]:
            break
    return dict(puzzle=p.to_dict())


def api_hints(d):
    answer = letters(str(d.get('answer') or ''))
    return hints.hints(str(d['text']), parse_lengths(str(d.get('enum', ''))) or None, answer)


API = {
    'hints': api_hints,
    'library': lambda d: dict(puzzles=progress.library()),
    'open': lambda d: dict(puzzle=progress.open_puzzle(d['id'])),
    'progress': lambda d: dict(state=progress.load(d['id'])),
    'save': lambda d: progress.save(d['state'], str(d['tab']), d.get('base')),
    'clue': api_clue,
    'explain': api_explain,
    'test': api_test,
    'fill': api_fill,
    'options': api_options,
    'ideas': lambda d: setter.ideas(str(d['answer'])[:25]),
    'check': lambda d: dict(issues=grid.check(grid.Puzzle.from_dict(d['puzzle']))),
    'template': api_template,
    'sample': lambda d: dict(puzzle=grid.from_puz(SAMPLE.read_bytes()).to_dict()),
}


class Handler(BaseHTTPRequestHandler):
    pool = None

    def log_message(self, *args):
        pass

    def send(self, status, body, ctype='application/json', extra=()):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', ctype + ('; charset=utf-8' if ctype.startswith('text') else ''))
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        name = self.path.split('?')[0].lstrip('/') or 'index.html'
        if name == 'hand.ttf' and HAND.exists():
            return self.send(200, HAND.read_bytes(), 'font/ttf')
        path = WEB / name
        if '/' in name or path.suffix not in TYPES or not path.is_file():
            return self.send(404, dict(error='Not found'))
        self.send(200, path.read_bytes(), TYPES[path.suffix])

    def do_POST(self):
        name = self.path.removeprefix('/api/')
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host'):
            return self.send(403, dict(error='Requests from other sites are not allowed'))
        try:
            size = int(self.headers.get('Content-Length', 0))
            if size > MAX_BODY:
                return self.send(413, dict(error='That file is too large'))
            body = self.rfile.read(size)
            if name == 'import':
                p = self.load(body)
                return self.send(200, dict(puzzle=dict(p.to_dict(), id=progress.identify(p))))
            d = json.loads(body or b'{}')
            if name == 'solve-grid':
                return self.solve_grid(d)
            if name in ('export-puz', 'export-ipuz'):
                p = grid.Puzzle.from_dict(d['puzzle'])
                blob = grid.to_puz(p) if name == 'export-puz' else json.dumps(grid.to_ipuz(p), indent=1).encode()
                return self.send(200, blob, 'application/octet-stream')
            if name not in API:
                return self.send(404, dict(error='Not found'))
            self.send(200, API[name](d))
        except (ValueError, KeyError) as e:
            text = str(e) if isinstance(e, ValueError) and not isinstance(e, json.JSONDecodeError) else 'The request was incomplete or unreadable'
            self.send(400, dict(error=text))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self.send(500, dict(error='Something went wrong. The terminal running the server has the details'))

    @staticmethod
    def load(body):
        try:
            if body.lstrip()[:1] == b'{' or body.lstrip().startswith(b'ipuz('):
                text = body.decode('utf-8').strip()
                return grid.from_ipuz(json.loads(text.removeprefix('ipuz(').removesuffix(')')))
            return grid.from_puz(body)
        except Exception:
            raise ValueError('That file is not a readable .puz or .ipuz crossword')

    def solve_grid(self, d):
        solver = GridSolver(grid.Puzzle.from_dict(d['puzzle']), self.pool)
        if not any(solver.text(s) for s in solver.slots):
            raise ValueError('Add some clues first')
        self.send_response(200)
        self.send_header('Content-Type', 'application/x-ndjson')
        self.end_headers()          # HTTP/1.0: the stream ends when the connection closes
        try:
            for update in solver.run():
                self.wfile.write(json.dumps(update).encode() + b'\n')
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self.wfile.write(b'{"type": "error", "error": "Solving stopped unexpectedly"}\n')


def serve(port=8080, host='127.0.0.1'):
    print('Loading word lists...')
    Handler.pool = make_pool()
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    print(f'Ready: http://localhost:{port}  (Ctrl+C to stop)', flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        Handler.pool.shutdown(cancel_futures=True)
