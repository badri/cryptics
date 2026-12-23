"""Collect The Hindu clues from The Hindu Crossword Corner's public feed, for private testing.

    python tools/harvest_hindu.py [--posts 400] [--start 1] [--split 2026-10-01]

Writes data/harvest/hindu.csv, plus hindu_dev.csv (before the split date, learned from by
build-data) and hindu_test.csv (kept back for scoring). All are git-ignored: the clues belong to their setters and
the annotations to the bloggers, so keep them off public repositories. Pages are cached and
requests are spaced out; please don't lower the delay.
"""
import argparse
import csv
import html
import json
import re
import time
import urllib.request
from pathlib import Path

FEED = 'https://thehinducrosswordcorner.blogspot.com/feeds/posts/default?alt=json&max-results={n}&start-index={s}'
OUT = Path(__file__).resolve().parent.parent / 'data' / 'harvest'
PAGE, DELAY = 50, 3
FIELDS = ['clue', 'answer', 'definition', 'number', 'puzzle', 'date', 'setter', 'annotation', 'url']


def fetch(start):
    path = OUT / 'pages' / f'{start:05}.json'
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(FEED.format(n=PAGE, s=start), timeout=60) as r:
            path.write_bytes(r.read())
        time.sleep(DELAY)
    return json.loads(path.read_text('utf-8'))['feed'].get('entry', [])


def lines(markup):
    """Text lines, with bold-italic (the blog's definition style) wrapped in \\x01 .. \\x02."""
    markup = re.sub(r'\s*\n\s*', ' ', markup)
    out, bold, ital, marked = [], 0, 0, False
    for part in re.split(r'(<[^>]+>)', markup):
        if not part.startswith('<'):
            text = html.unescape(part).replace('\xa0', ' ')
            if text:
                on = bold > 0 and ital > 0
                if on != marked:
                    out.append('\x01' if on else '\x02')
                    marked = on
                out.append(text)
            continue
        tag = re.match(r'</?\s*(\w+)', part)
        name, step = (tag[1].lower() if tag else ''), -1 if part.startswith('</') else 1
        if name in ('b', 'strong'):
            bold = max(0, bold + step)
        elif name in ('i', 'em'):
            ital = max(0, ital + step)
        elif name in ('br', 'p', 'div', 'tr', 'li'):
            out.append('\n')
    return [re.sub(r'[ \t]+', ' ', l).strip() for l in ''.join(out).split('\n')]


CLUE = re.compile(r'^(\d{1,2})\s*[.):]?\s*(?=\D)(.+?)\s*\(\s*(\d[\d,\- ]*)\)\s*(.*)$')


def late_answer(text, size):
    """'?L?A? (Addendum - CLEAR {..})' -> ('CLEAR', rest): solved later, in the comments."""
    m = re.match(r"[A-Z?][A-Z? \-'’]*", text)
    known = re.sub(r'[^A-Z?]', '', m[0]) if m else ''
    if len(known) != size or '?' not in known:
        return None
    for w in re.finditer(r"[A-Z][A-Z \-'’]*", text[m.end():]):
        word = re.sub(r'[^A-Z]', '', w[0])
        if len(word) == size and all(k in ('?', c) for k, c in zip(known, word)):
            return word, text[m.end() + w.end():]
    return None


PLAIN = str.maketrans('', '', '\x01\x02')


def parse(entry):
    title = entry['title']['$t']
    m = re.match(r'No\.? *(\d+),? .*?\d{4}\s*,?\s*(.*)$', title)
    if not m:
        return []
    side, rows = None, []
    url = next((l['href'] for l in entry['link'] if l['rel'] == 'alternate'), '')
    for raw in lines(entry.get('content', {}).get('$t', '')):
        line = raw.translate(PLAIN).strip()
        if re.match(r'^ACROSS\b', line, re.I):
            side = 'A'
            continue
        if re.match(r'^DOWN\b', line, re.I):
            side = 'D'
            continue
        c = CLUE.match(line)
        if not side or not c:
            continue
        lengths = [int(x) for x in re.findall(r'\d+', c[3])]
        # The answer is the leading run of capitals; it must have exactly the stated length
        letters, end = '', 0
        for ch in c[4]:
            if len(letters) == sum(lengths) or ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ -'’.,/":
                break
            letters += ch if ch.isalpha() else ''
            end += 1
        note = c[4][end:]
        if len(letters) != sum(lengths) or not letters:
            late = late_answer(c[4], sum(lengths))
            if not late:
                continue
            letters, note = late
        spans = re.findall('\x01(.*?)(?:\x02|$)', raw.split('(' + c[3])[0])
        rows.append(dict(clue=f'{c[2].strip()} ({c[3].replace(" ", "")})', answer=letters,
                         definition=' / '.join(s.strip() for s in spans if s.strip()),
                         number=c[1] + side, puzzle=m[1], date=entry['published']['$t'][:10],
                         setter=m[2].strip(), annotation=note.strip(), url=url))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--posts', type=int, default=400)
    ap.add_argument('--start', type=int, default=1)
    ap.add_argument('--split', default='2026-10-01')
    a = ap.parse_args()
    rows = []
    for s in range(a.start, a.start + a.posts, PAGE):
        rows += [r for e in fetch(s) for r in parse(e)]
    OUT.mkdir(parents=True, exist_ok=True)
    for name, part in (('hindu', rows), ('hindu_dev', [r for r in rows if r['date'] < a.split]),
                       ('hindu_test', [r for r in rows if r['date'] >= a.split])):
        with open(OUT / f'{name}.csv', 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, FIELDS)
            w.writeheader()
            w.writerows(part)
    print(len(rows), 'clues from', len({r['puzzle'] for r in rows}), 'puzzles ->', OUT / 'hindu.csv')


if __name__ == '__main__':
    main()
