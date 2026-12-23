"""Fit the final ranking weights to past Hindu clues (needs data/harvest/hindu_dev.csv).

    python tools/fit_weights.py [--clues 400]

Uses puzzles from TUNE_FROM on, with a lexicon built without them, so that the
definitions being judged are not already memorised. Never touches hindu_test.csv."""
import argparse
import csv
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TUNE_FROM = '2026-07-01'
LEXICON = ROOT / 'data' / 'lexicon_tune.pickle'
os.environ['CROSSWORD_LEXICON'] = str(LEXICON)

import numpy as np  # noqa: E402

from crossword import engine  # noqa: E402
from crossword.clue import parse_clue  # noqa: E402
from crossword.lexicon import get_lexicon  # noqa: E402


def run(row):
    text, answer = row
    try:
        found = engine.solve(parse_clue(text), top=0)
    except ValueError:
        return None
    if not any(s.answer == answer for s in found):
        return 'missing'
    return np.array([engine.features(s) for s in found]), np.array([s.answer == answer for s in found])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--clues', type=int, default=400)
    a = ap.parse_args()
    if not LEXICON.exists():
        from crossword.build_data import main as build
        build(LEXICON, TUNE_FROM)
    get_lexicon()
    with open(ROOT / 'data' / 'harvest' / 'hindu_dev.csv', encoding='utf-8') as f:
        rows = [(r['clue'], r['answer'].lower()) for r in csv.DictReader(f) if r['date'] >= TUNE_FROM]
    rows = random.Random(7).sample(rows, a.clues)
    with ProcessPoolExecutor(4) as ex:
        res = [r for r in ex.map(run, rows, chunksize=4) if r is not None]
    data = [r for r in res if r != 'missing']
    n = len(res)
    print(n, 'clues;', n - len(data), 'where the answer was never considered')

    def loss(w, part):
        g, total, hits = np.zeros_like(w), 0, 0
        for x, y in part:
            z = -(x @ w)
            p = np.exp(z - z.max())
            p /= p.sum()
            total -= np.log(p[y].sum())
            g += x[y].mean(0) - p @ x
            hits += bool(y[p.argmax()])
        return total / len(part), g / len(part), hits / len(part)

    def fit(part):
        w, m, v = np.array(engine.WEIGHTS, float), 0, 0
        for t in range(1, 401):
            _, g, _ = loss(w, part)
            g = g + .01 * (w - engine.WEIGHTS)
            m, v = .9 * m + .1 * g, .99 * v + .01 * g * g
            w = w - .03 * (m / (1 - .9 ** t)) / (np.sqrt(v / (1 - .99 ** t)) + 1e-8)
        return w

    old = new = 0
    for k in range(4):                         # cross-validated, to see if fitting is worth it
        held = data[k::4]
        w = fit([d for i, d in enumerate(data) if i % 4 != k])
        old += loss(np.array(engine.WEIGHTS, float), held)[2] * len(held)
        new += loss(w, held)[2] * len(held)
    print(f'right first time: {old / n:.1%} with current weights, {new / n:.1%} fitted')
    print('WEIGHTS = (' + ', '.join(f'{x:.2f}' for x in fit(data)) + ')')


if __name__ == '__main__':
    main()
