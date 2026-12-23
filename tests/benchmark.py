"""Clue benchmark: python -m tests.benchmark [--misses]

Hints in the old clue files (underscored phrases, letter patterns) are stripped,
so these numbers are harder than the original project's test suite.
"""
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import puz

from crossword.clue import parse_clue
from crossword.engine import solve
from crossword.lexicon import get_lexicon
from crossword.text import letters

ROOT = Path(__file__).resolve().parent.parent


def load():
    sets = {}
    for name in ('known_clues', 'more_known_clues', 'failed_clues'):
        rows = []
        for line in (ROOT / 'clues' / f'{name}.txt').read_text().splitlines():
            m = re.match(r'^(.*\([\d,\- ]+\))[^|]*\|\s*(.+)$', line)
            if m:
                rows.append((m[1].replace('_', ' '), letters(m[2])))
        sets[name] = rows
    p = puz.read(str(ROOT / 'sample_puzzles' / 'kegler_cryptic_1.puz'))
    n = p.clue_numbering()
    sets['kegler'] = [(c['clue'], ''.join(p.solution[c['cell'] + k * step] for k in range(c['len'])).lower())
                      for group, step in ((n.across, 1), (n.down, p.width)) for c in group]
    return sets


def run(row):
    text, answer = row
    t = time.time()
    res = solve(parse_clue(text), top=0)
    rank = next((k + 1 for k, s in enumerate(res) if s.answer == answer), None)
    return text, answer, rank, [(s.answer, round(s.cost, 1)) for s in res[:3]], time.time() - t, \
        next((s.cost for s in res if s.answer == answer), None)


def main():
    get_lexicon()
    with ProcessPoolExecutor(4) as ex:
        for name, rows in load().items():
            rs = list(ex.map(run, rows))
            n = len(rs)
            hit = lambda k: sum(1 for r in rs if r[2] and r[2] <= k)
            print(f'{name:18} n={n:3} top1={hit(1)/n:4.0%} top5={hit(5)/n:4.0%} top25={hit(25)/n:4.0%} '
                  f'mean {sum(r[4] for r in rs)/n:.2f}s max {max(r[4] for r in rs):.1f}s')
            for r in rs:
                if r[4] > 4:
                    print(f'    slow: {r[4]:.1f}s {r[0]}')
            if '--misses' in sys.argv:
                for r in rs:
                    if r[2] != 1:
                        print('   ', r[2], r[1], r[5] and round(r[5], 1), '|', r[0], '|', r[3])


if __name__ == '__main__':
    main()
