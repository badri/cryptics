"""Puzzle model: numbering, checks, and ipuz / .puz import and export."""
import random
import re
from dataclasses import dataclass, field

from .clue import parse_lengths

BLOCK = '#'


@dataclass
class Slot:
    number: int
    direction: str          # 'A' or 'D'
    cells: tuple            # flat indexes

    @property
    def id(self):
        return f'{self.number}{self.direction}'


@dataclass
class Puzzle:
    width: int
    height: int
    cells: list                                  # '#', '' or a lowercase letter
    clues: dict = field(default_factory=dict)    # '1A' -> {'text', 'enum'}
    title: str = ''
    author: str = ''
    solution: list = None

    def slots(self):
        w, h, c = self.width, self.height, self.cells
        opened = lambda r, q: 0 <= r < h and 0 <= q < w and c[r * w + q] != BLOCK
        out, number = [], 0
        for r in range(h):
            for q in range(w):
                if not opened(r, q):
                    continue
                across = not opened(r, q - 1) and opened(r, q + 1)
                down = not opened(r - 1, q) and opened(r + 1, q)
                number += across or down
                if across:
                    e = q
                    while opened(r, e):
                        e += 1
                    out.append(Slot(number, 'A', tuple(r * w + k for k in range(q, e))))
                if down:
                    e = r
                    while opened(e, q):
                        e += 1
                    out.append(Slot(number, 'D', tuple(k * w + q for k in range(r, e))))
        return sorted(out, key=lambda s: (s.direction, s.number))

    def pattern(self, slot):
        return ''.join(self.cells[k] or '.' for k in slot.cells)

    def lengths(self, slot):
        """The clue's enumeration if it agrees with the grid, else the slot length."""
        n = len(slot.cells)
        clue = self.clues.get(slot.id, {})
        for source in (clue.get('enum', ''), (re.findall(r'\(([\d,\- ]+)\)\s*$', clue.get('text', '')) or [''])[0]):
            lens = parse_lengths(source)
            if lens and sum(lens) == n:
                return lens
        return (n,)

    @classmethod
    def from_dict(cls, d):
        w, h = int(d['width']), int(d['height'])
        if not (2 <= w <= 25 and 2 <= h <= 25):
            raise ValueError('Grids can be from 2x2 to 25x25')
        cells = [str(c or '').lower()[:1] for c in d['cells']]
        if len(cells) != w * h or any(c not in ('', BLOCK) and not ('a' <= c <= 'z') for c in cells):
            raise ValueError('The grid contents do not match its size')
        clues = {str(k): dict(text=str(v.get('text', '')), enum=str(v.get('enum', '')))
                 for k, v in (d.get('clues') or {}).items()}
        solution = d.get('solution')
        if solution is not None:
            solution = [str(c or '').lower()[:1] for c in solution]
            if len(solution) != w * h:
                raise ValueError('The solution does not match the size of the grid')
        return cls(w, h, cells, clues, str(d.get('title', '')), str(d.get('author', '')), solution)

    def to_dict(self):
        return dict(width=self.width, height=self.height, cells=self.cells, clues=self.clues,
                    title=self.title, author=self.author, solution=self.solution)


def check(p):
    """Problems a crossword editor would raise about the grid. [{level, text, cells}]"""
    w, h, c = p.width, p.height, p.cells
    slots = p.slots()
    issues = []
    white = {i for i, x in enumerate(c) if x != BLOCK}
    if not white:
        return [dict(level='error', text='The grid is all blocks', cells=[])]
    seen, todo = set(), [min(white)]
    while todo:
        i = todo.pop()
        if i in seen:
            continue
        seen.add(i)
        r, q = divmod(i, w)
        todo += [k for k, ok in ((i - w, r), (i + w, r < h - 1), (i - 1, q), (i + 1, q < w - 1))
                 if ok and k in white]
    if seen != white:
        issues.append(dict(level='error', text='Part of the grid is cut off from the rest', cells=sorted(white - seen)))
    odd = [i for i in range(w * h) if (c[i] == BLOCK) != (c[w * h - 1 - i] == BLOCK)]
    if odd:
        issues.append(dict(level='warning', text='Blocks are not rotationally symmetrical', cells=odd))
    uses = {}
    for s in slots:
        for k in s.cells:
            uses[k] = uses.get(k, 0) + 1
    lonely = sorted(white - uses.keys())
    if lonely:
        issues.append(dict(level='error', text='Some squares belong to no answer', cells=lonely))
    for s in slots:
        name = f'{s.number} {"across" if s.direction == "A" else "down"}'
        n = len(s.cells)
        checked = [uses[k] > 1 for k in s.cells]
        if n == 2:
            issues.append(dict(level='warning', text=f'{name} has only two letters', cells=list(s.cells)))
        elif sum(checked) < n // 2:
            issues.append(dict(level='warning', text=f'{name} has {sum(checked)} of {n} letters crossed; half is the usual minimum', cells=list(s.cells)))
        elif 'nnn' in ''.join('y' if x else 'n' for x in checked):
            issues.append(dict(level='warning', text=f'{name} has three uncrossed letters in a row', cells=list(s.cells)))
    words = {}
    for s in slots:
        t = p.pattern(s)
        if '.' not in t:
            words.setdefault(t, []).append(s)
    for t, ss in words.items():
        if len(ss) > 1:
            issues.append(dict(level='error', text=f'{t.upper()} appears more than once', cells=[k for s in ss for k in s.cells]))
    return issues


def template(size, seed=None):
    """A random symmetrical British-style lattice that passes every check.

    Squares with two odd coordinates are blocked; each open row and column is then
    broken by blocks so that answers run from 3 to about 10 letters."""
    if size % 2 == 0:
        raise ValueError('Ready-made patterns need an odd size')
    rng = random.Random(seed)
    longest = 11
    for _ in range(3000):
        cells = [BLOCK if r % 2 and q % 2 else '' for r in range(size) for q in range(size)]
        for line in range(0, size // 2 + 1, 2):
            for across in (True, False):
                places = [k for k in range(3, size - 3, 2)]
                breaks = rng.sample(places, min(len(places), max(1, size // 9) if size > 9 else rng.randrange(2)))
                for k in breaks:
                    i = line * size + k if across else k * size + line
                    cells[i] = cells[size * size - 1 - i] = BLOCK
        p = Puzzle(size, size, cells)
        if max(len(s.cells) for s in p.slots()) <= longest and not check(p):
            return p
    return Puzzle(size, size, [''] * (size * size))


# -- file formats ------------------------------------------------------------

def split_enum(text):
    m = re.match(r'^(.*?)\s*\(([\d,\- ]+)\)\s*$', text, re.S)
    return (m[1], m[2].replace(' ', '')) if m else (text.strip(), '')


def to_ipuz(p):
    slots = p.slots()
    number = {s.cells[0]: s.number for s in slots}
    rows = lambda f: [[f(r * p.width + q) for q in range(p.width)] for r in range(p.height)]
    clues = {'Across': [], 'Down': []}
    for s in slots:
        c = p.clues.get(s.id, {})
        entry = dict(number=s.number, clue=c.get('text', ''))
        if c.get('enum'):
            entry['enumeration'] = c['enum']
        clues['Across' if s.direction == 'A' else 'Down'].append(entry)
    letters_in = lambda cells: rows(lambda i: '#' if p.cells[i] == BLOCK else (cells[i].upper() or None))
    # `saved` is what the player has entered; `solution` is only ever the real answers
    known = dict(solution=letters_in(p.solution)) if p.solution else {}
    return dict(version='http://ipuz.org/v2', kind=['http://ipuz.org/crossword#1'],
                title=p.title, author=p.author, dimensions=dict(width=p.width, height=p.height),
                puzzle=rows(lambda i: '#' if p.cells[i] == BLOCK else number.get(i, 0)),
                saved=letters_in(p.cells), clues=clues, **known)


def from_ipuz(d):
    w, h = int(d['dimensions']['width']), int(d['dimensions']['height'])

    def value(x):
        return x.get('cell', x.get('value')) if isinstance(x, dict) else x

    grid = [value(x) for row in d['puzzle'] for x in row]
    blocked = [g == '#' or g is None for g in grid]

    def filled(name):
        flat = [value(x) for row in d[name] for x in row]
        return [BLOCK if b else (str(x).lower()[:1] if x and str(x)[:1].isalpha() else '')
                for b, x in zip(blocked, flat, strict=True)]

    solution = filled('solution') if d.get('solution') else None
    cells = filled('saved') if d.get('saved') else [BLOCK if b else '' for b in blocked]
    clues = {}
    for name, items in d.get('clues', {}).items():
        letter = name.split(':')[0][:1].upper()
        if letter not in 'AD':
            continue
        for it in items:
            if isinstance(it, dict):
                num, text, enum = it.get('number'), it.get('clue', ''), it.get('enumeration', '')
            else:
                num, text, enum = it[0], it[1], ''
            text, found = split_enum(text)
            clues[f'{num}{letter}'] = dict(text=text, enum=str(enum or found))
    return Puzzle(w, h, cells, clues,
                  d.get('title', ''), d.get('author', ''), solution)


def _windows(text):
    """.puz text is nominally Latin-1 but really Windows-1252: curly quotes, dashes."""
    try:
        return text.encode('latin-1').decode('cp1252')
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def from_puz(blob):
    import puz
    z = puz.load(blob)
    # z.fill holds the player's progress, z.solution the answers
    cells = [BLOCK if ch in '.:' else '' for ch in z.solution]
    solution = [BLOCK if ch in '.:' else ch.lower() if ch.isalpha() else '' for ch in z.solution]
    p = Puzzle(z.width, z.height, cells, {}, _windows(z.title), _windows(z.author), solution)
    if z.is_solution_locked():
        p.solution = None
    n = z.clue_numbering()
    for letter, group in (('A', n.across), ('D', n.down)):
        for c in group:
            text, enum = split_enum(_windows(c['clue']))
            p.clues[f"{c['num']}{letter}"] = dict(text=text, enum=enum)
    return p


def _plain(text):
    """Punctuation every .puz reader can show."""
    for a, b in ('“"', '”"', "‘'", "’'", '–-', '—-'):
        text = text.replace(a, b)
    return text.replace('…', '...').encode('latin-1', 'replace').decode('latin-1')


def to_puz(p):
    import puz
    answers = p.solution or p.cells
    if any(c == '' for c in answers):
        raise ValueError('A .puz file needs every square filled in')
    z = puz.Puzzle()
    z.width, z.height = p.width, p.height
    z.title, z.author = _plain(p.title), _plain(p.author)
    z.solution = ''.join('.' if c == BLOCK else c.upper() for c in answers)
    z.fill = ''.join('.' if c == BLOCK else '-' for c in p.cells)

    def text(s):
        c = p.clues.get(s.id, {})
        return _plain(f"{c.get('text', '')} ({c.get('enum') or len(s.cells)})".strip())

    z.clues = [text(s) for s in sorted(p.slots(), key=lambda s: (s.number, s.direction))]
    return z.tobytes()
