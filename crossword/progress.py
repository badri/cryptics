"""The puzzle library in data/puzzles/ and the player's progress in data/progress/."""
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from .grid import BLOCK, from_ipuz

DATA = Path(__file__).resolve().parent.parent / 'data'
LIBRARY, SAVED = DATA / 'puzzles', DATA / 'progress'


def _path(folder, key, suffix):
    if not re.fullmatch(r'[a-z0-9-]{1,60}', str(key)):
        raise ValueError('That is not a puzzle name')
    return folder / f'{key}{suffix}'


@lru_cache(maxsize=2048)
def _read(path, _changed):
    d = json.loads(path.read_text('utf-8'))
    return from_ipuz(d), d.get('date', '')


def identify(puzzle):
    """A stable name for an opened file, so that its progress is found again."""
    m = re.fullmatch(r'The Hindu Cryptic (\d+)', puzzle.title)
    if m and (path := LIBRARY / f'hindu-{m[1]}.ipuz').exists():
        if _read(path, path.stat().st_mtime)[0].solution == puzzle.solution:
            return path.stem
    blocks = [c == BLOCK for c in puzzle.cells]
    text = json.dumps([puzzle.width, blocks, sorted((k, c['text']) for k, c in puzzle.clues.items())])
    return 'file-' + hashlib.sha1(text.encode()).hexdigest()[:16]


def load(key):
    """The saved state, or None."""
    path = _path(SAVED, key, '.json')
    if not path.exists():
        return None
    state = json.loads(path.read_text('utf-8'))
    source = _path(LIBRARY, key, '.ipuz')
    if not state.get('solution') and source.exists():      # answers can arrive after play has begun
        found = _read(source, source.stat().st_mtime)[0].solution
        if found and [c == BLOCK for c in found] == [c == BLOCK for c in state['cells']]:
            state['solution'] = found
    return state


def open_puzzle(key):
    state = load(key)
    if state:
        return state
    path = _path(LIBRARY, key, '.ipuz')
    if not path.exists():
        raise ValueError('That puzzle is no longer in the library')
    return dict(_read(path, path.stat().st_mtime)[0].to_dict(), id=key)


def save(state, tab, base):
    """Store a state unless another tab has saved since `base`, the last version this tab saw."""
    path = _path(SAVED, state['id'], '.json')
    old = load(state['id'])
    if old and old.get('tab') != tab and old.get('touched') != base:
        return dict(conflict=True)
    SAVED.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f'.{re.sub("[^a-z0-9]", "", str(tab))[:20]}.tmp')
    tmp.write_text(json.dumps(dict(state, tab=tab)), 'utf-8')
    tmp.replace(path)
    return dict(conflict=False)


def library():
    """Every known puzzle: ones in progress first, then the newest."""
    out = {}
    for path in LIBRARY.glob('*.ipuz') if LIBRARY.exists() else ():
        p, date = _read(path, path.stat().st_mtime)
        out[path.stem] = dict(id=path.stem, title=p.title, author=p.author, date=date)
    for path in SAVED.glob('*.json') if SAVED.exists() else ():
        s = json.loads(path.read_text('utf-8'))
        out.setdefault(path.stem, dict(id=path.stem, title=s.get('title') or 'Untitled puzzle', author=s.get('author', ''), date=''))
        out[path.stem].update(summary=s.get('summary'), touched=s.get('touched', 0))
    done = lambda x: bool((x.get('summary') or {}).get('done'))
    return sorted(sorted(out.values(), key=lambda x: (x['date'], x['id']), reverse=True),
                  key=lambda x: (0, -x['touched']) if x.get('touched') and not done(x) else (2, 0) if done(x) else (1, 0))
