"""Turn a printed Hindu crossword PDF into a puzzle for the app.

    python tools/import_pdf.py ~/Downloads/14983.pdf [--answers ~/Downloads/14983-soln.pdf]

Needs poppler (brew install poppler). Reads the blocks from the picture of the grid and the
clues from the text, then checks that the numbers and lengths of the two agree. Answers come
from a printed solution if given, or else from the blog harvest. Writes data/puzzles/hindu-<number>.ipuz.
"""
import argparse
import csv
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from crossword.clue import parse_lengths  # noqa: E402
from crossword.grid import BLOCK, Puzzle, split_enum, to_ipuz  # noqa: E402


def run(*args):
    return subprocess.run(args, check=True, capture_output=True).stdout


def picture(pdf):
    """The first page in grey, as an array."""
    blob = run('pdftoppm', '-gray', '-r', '150', '-f', '1', '-l', '1', str(pdf))
    m = re.match(rb'P5\s+(\d+)\s+(\d+)\s+255\s', blob)
    if not m:
        raise SystemExit('That PDF page could not be turned into a picture')
    return np.frombuffer(blob, np.uint8, offset=m.end()).reshape(int(m[2]), int(m[1]))


def grid_box(page):
    """(left, top, right, bottom) of the grid: the rows holding equally long ruled lines."""
    lines = []
    for y, row in enumerate(page < 235):
        edges = np.flatnonzero(np.diff(np.concatenate(([0], row.astype(np.int8), [0]))))
        runs = list(zip(edges[::2], edges[1::2]))
        a, b = max(runs, key=lambda r: r[1] - r[0], default=(0, 0))
        if .25 * page.shape[1] < b - a < .7 * page.shape[1]:      # longer lines are page rules
            lines.append((y, a, b))
    if not lines:
        raise SystemExit('No crossword grid found on the first page')
    left, right = min(a for _, a, _ in lines), max(b for _, _, b in lines)
    return left, lines[0][0], right, lines[-1][0]


def blocks(page, box, size):
    left, top, right, bottom = box
    w, h = (right - left) / size, (bottom - top) / size
    out = []
    for r in range(size):
        for q in range(size):
            # the lower right of a square, away from its number and borders
            cell = page[int(top + (r + .5) * h):int(top + (r + .85) * h), int(left + (q + .5) * w):int(left + (q + .85) * w)]
            out.append(BLOCK if np.median(cell) < 160 else '')
    return out


def clues(text):
    """[(number, clue)] in printed order. Column breaks can put the headings anywhere, so skip them."""
    text = re.sub('\\d+\u200d|[\u200b-\u200d\ufeff]', '', text)      # the grid's own numbers end in an invisible joiner
    text = re.sub(r'(?m)^\s*(ACROSS|DOWN)\s*$', '', text).replace('\u00ad\n', '').replace('\f', '\n')
    found = re.findall(r'(?ms)^\s*(\d{1,2})\s+(\S.*?\(\d[\d,\-\s]*\))\s*$', text)
    return [(int(n), re.sub(r'\s+', ' ', c)) for n, c in found]


def match(found, slots):
    """{slot id: clue}, or None if the numbers differ. Columns can be out of order in the text,
    so a number used both ways is told apart by length, and only then by order."""
    if sorted(n for n, _ in found) != sorted(s.number for s in slots):
        return None
    out = {}
    for number in {s.number for s in slots}:
        mine = [s for s in slots if s.number == number]              # across comes first
        texts = [c for n, c in found if n == number]
        fits = lambda order: sum(sum(parse_lengths(split_enum(c)[1])) == len(s.cells) for s, c in zip(mine, order))
        for s, c in zip(mine, max((texts, texts[::-1]), key=fits)):
            out[s.id] = c
    return out


def read(pdf):
    text = run('pdftotext', str(pdf), '-').decode()
    page = picture(pdf)
    box, found = grid_box(page), clues(text)
    for size in (15, 13, 11, 17, 21):
        p = Puzzle(size, size, blocks(page, box, size))
        listed = match(found, p.slots())
        if listed:
            break
    else:
        numbers = [s.number for s in Puzzle(15, 15, blocks(page, box, 15)).slots()]
        raise SystemExit(f'The grid and clues do not agree. Numbers in the grid: {sorted(numbers)}. '
                         f'In the clues: {sorted(n for n, _ in found)}')
    for s in p.slots():
        body, enum = split_enum(listed[s.id])
        if sum(parse_lengths(enum)) != len(s.cells):
            print(f'{s.id}: the clue says ({enum}) but the grid has {len(s.cells)} squares, so it may continue elsewhere')
            body, enum = listed[s.id], ''
        p.clues[s.id] = dict(text=body, enum=enum)
    number = re.search(r'(?m)^\s*(\d{5})\s*$', text)
    setter = re.search(r'(?m)^\s*By (.+?)\s*$', text)
    printed = re.search(r'(\d{2}/\d{2}/\d{4}), \d', text)
    p.author = setter[1] if setter else ''
    return p, number[1] if number else Path(pdf).stem, \
        datetime.strptime(printed[1], '%d/%m/%Y').date().isoformat() if printed else ''


def printed_answers(p, pdf):
    """Fill p.solution from a PDF of the same grid with its letters in."""
    page, n = picture(pdf), p.width
    left, top, right, bottom = grid_box(page)
    if [c == BLOCK for c in blocks(page, (left, top, right, bottom), n)] != [c == BLOCK for c in p.cells]:
        raise SystemExit('The solution PDF has a different grid')
    grid = list(p.cells)
    text = run('pdftotext', '-bbox', '-l', '1', str(pdf), '-').decode()
    for m in re.finditer(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([A-Z])</word', text):
        x0, y0, x1, y1 = (float(v) * 150 / 72 for v in m.groups()[:4])       # points to picture pixels
        q = int(((x0 + x1) / 2 - left) * n / (right - left) // 1)
        r = int(((y0 + y1) / 2 - top) * n / (bottom - top) // 1)
        if 0 <= q < n and 0 <= r < n:
            if grid[r * n + q] != '':
                raise SystemExit(f'Row {r + 1}, column {q + 1} of the solution holds two letters or a block')
            grid[r * n + q] = m[5].lower()
    if '' in grid:
        raise SystemExit(f'The solution PDF leaves {grid.count("")} squares empty')
    p.solution = grid


def harvested(number):
    """This puzzle's rows from the blog harvest, if any."""
    path = ROOT / 'data' / 'harvest' / 'hindu.csv'
    if not path.exists():
        return []
    with open(path, encoding='utf-8', newline='') as f:
        return [r for r in csv.DictReader(f) if r['puzzle'] == number]


def add_answers(p, rows):
    """Fill p.solution from the harvest; False unless every answer is there and they all cross."""
    answers = {r['number']: r['answer'].lower() for r in rows}
    grid = list(p.cells)
    for s in p.slots():
        word = answers.get(s.id, '')
        if len(word) == len(s.cells):
            for k, ch in zip(s.cells, word):
                if grid[k] not in ('', ch):
                    return False
                grid[k] = ch
    if '' in grid:
        return False
    p.solution = grid
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pdf', type=Path)
    ap.add_argument('--answers', type=Path, help='a PDF of the same grid, filled in')
    a = ap.parse_args()
    p, number, date = read(a.pdf)
    p.title = f'The Hindu Cryptic {number}'
    if a.answers:
        printed_answers(p, a.answers)
    rows = harvested(number)
    solved = bool(p.solution) or add_answers(p, rows)
    date = rows[0]['date'] if rows else date             # the PDF only says when it was printed
    out = ROOT / 'data' / 'puzzles' / f'hindu-{re.sub("[^0-9a-z]+", "-", number.lower())}.ipuz'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(to_ipuz(p), date=date)), 'utf-8')
    print(f'{p.title} by {p.author}: {p.width}x{p.height}, {len(p.clues)} clues, '
          f'{"with" if solved else "without"} answers -> {out}')


if __name__ == '__main__':
    main()
