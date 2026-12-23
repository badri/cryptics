"""Rebuild whole Hindu puzzles from the harvested clues and answers; downloads nothing.

    python tools/rebuild_grids.py

The numbering, the answers and the grid's half-turn symmetry limit where the blocks can
go. The paper reuses its patterns, so puzzles with the same answer lengths are worked out
together: a wrong pattern may suit the letters of one of them, but rarely of all. Writes data/puzzles/hindu-<number>.ipuz, git-ignored like all of data/.
Puzzles with missing clues, or with more than one possible grid, are left out.
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from crossword.grid import BLOCK, Puzzle, check, split_enum, to_ipuz  # noqa: E402

OPEN = '?'          # known to be open, letter not yet known
STEPS = 4_000_000     # give up on a puzzle after this many squares


def cut_off(g, size):
    return any('cut off' in x['text'] for x in check(Puzzle(size, size, [BLOCK if x == BLOCK else '' for x in g])))


def fit(words, pattern, size=15):
    """The grid if these answers fit this pattern of blocks exactly, else None."""
    slots = {s.id: s.cells for s in Puzzle(size, size, list(pattern)).slots()}
    if {k: len(v) for k, v in slots.items()} != {k: len(v) for k, v in words.items()}:
        return None
    g = list(pattern)
    for k, cells in slots.items():
        for i, ch in zip(cells, words[k]):
            if g[i] not in ('', ch):
                return None
            g[i] = ch
    return g


def rebuild(words, size=15):
    """{'1A': 'answer'} -> (list of possible grids, at most 2; whether the search finished).

    To solve several puzzles as one, give a list with a tuple of their letters per square."""
    last = max(int(k[:-1]) for k in words)
    found, steps = [], 0

    def put(g, r, c, value):
        """Set a square and its symmetrical partner; False if that contradicts the grid."""
        if not (0 <= r < size and 0 <= c < size):
            return value == BLOCK
        i = r * size + c
        for k, v in ((i, value), (size * size - 1 - i, BLOCK if value == BLOCK else OPEN)):
            if g[k] is None or g[k] == OPEN and v != BLOCK:
                g[k] = v
            elif g[k] != v and (v != OPEN or g[k] == BLOCK):
                return False
        return True

    def closed(g, r, c):
        return r < 0 or c < 0 or g[r * size + c] == BLOCK

    def place(g, r, c, across, down):
        """Start these answers here. A direction without an answer must not look like a start."""
        for word, dr, dc in ((across, 0, 1), (down, 1, 0)):
            if word:
                ok = (closed(g, r - dr, c - dc) and put(g, r + dr * len(word), c + dc * len(word), BLOCK)
                      and all(put(g, r + dr * n, c + dc * n, ch) for n, ch in enumerate(word)))
            else:
                ok = not closed(g, r - dr, c - dc) or put(g, r + dr, c + dc, BLOCK)
            if not ok:
                return False
        return True

    def scan(g, i, number):
        nonlocal steps
        while True:
            steps += 1
            if steps > STEPS or len(found) > 1:
                return
            if i == size * size:
                if number > last and OPEN not in g and not cut_off(g, size):
                    found.append(g)
                return
            r, c = divmod(i, size)
            if c == 0 and r and all(x == BLOCK for x in g[i - size:i]):
                return              # a whole row of blocks would cut the grid in two
            if g[i] != BLOCK and number <= last:
                start = list(g)
                if place(start, r, c, words.get(f'{number}A'), words.get(f'{number}D')):
                    scan(start, i + 1, number + 1)
            # otherwise nothing starts here: an uncovered square is a block
            if g[i] == OPEN or g[i] is None and not put(g, r, c, BLOCK):
                return
            if g[i] != BLOCK and not place(g, r, c, None, None):
                return
            i += 1

    scan([None] * (size * size), 0, 1)
    return found, steps <= STEPS


def main():
    puzzles = defaultdict(list)
    with open(ROOT / 'data' / 'harvest' / 'hindu.csv', encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            puzzles[r['puzzle'], r['url']].append(r)
    out = ROOT / 'data' / 'puzzles'
    out.mkdir(parents=True, exist_ok=True)
    tally, todo = Counter(), []
    for (name, _), rows in puzzles.items():
        words = {r['number']: r['answer'].lower() for r in rows}
        numbers = {int(k[:-1]) for k in words}
        if len(words) < len(rows) or numbers != set(range(1, max(numbers) + 1)):
            tally['clues missing or repeated'] += 1
        else:
            todo.append((name, rows, words))
    groups = defaultdict(list)
    for t in todo:
        groups[frozenset((k, len(w)) for k, w in t[2].items())].append(t)
    together = [{k: list(zip(*(t[2][k] for t in g))) for k in g[0][2]} for g in groups.values()]
    with ProcessPoolExecutor(4) as ex:
        results = list(ex.map(rebuild, together))
        # one wrong answer, or two patterns with the same lengths, spoils a group
        split = [t for g, r in zip(groups.values(), results) if r == ([], True) and len(g) > 1 for t in g]
        alone = dict(zip((t[0] for t in split), ex.map(rebuild, [t[2] for t in split])))
    done = []
    for group, (grids, finished) in zip(groups.values(), results):
        if len(grids) == 1 and finished:
            pattern = [BLOCK if x == BLOCK else '' for x in grids[0]]
            done += [(name, rows, words, fit(words, pattern)) for name, rows, words in group]
            continue
        patterns = {tuple(BLOCK if x == BLOCK else '' for x in alone[t[0]][0][0]) for t in group
                    if t[0] in alone and alone[t[0]][1] and len(alone[t[0]][0]) == 1}
        for name, rows, words in group:
            fits = [g for p in patterns if (g := fit(words, p))]
            if len(fits) == 1:
                done.append((name, rows, words, fits[0]))
            else:
                tally['no grid fits' if finished and not grids else 'uncertain'] += 1
    print(len(groups), 'sets of answer lengths; puzzles in each:', sorted(map(len, groups.values()), reverse=True))
    for name, rows, words, grid in done:
        clues = {}
        for r in rows:
            text, enum = split_enum(r['clue'])
            clues[r['number']] = dict(text=text, enum=enum)
        p = Puzzle(15, 15, [BLOCK if x == BLOCK else '' for x in grid], clues,
                   f'The Hindu Cryptic {name}', rows[0]['setter'], grid)
        assert {s.id: ''.join(grid[k] for k in s.cells) for s in p.slots()} == words
        (out / f'hindu-{name}.ipuz').write_text(json.dumps(dict(to_ipuz(p), date=rows[0]['date'])), 'utf-8')
        tally['rebuilt'] += 1
    print(dict(tally), '->', out)


if __name__ == '__main__':
    main()
