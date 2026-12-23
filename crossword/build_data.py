"""Compile raw word lists into data/lexicon.pickle.

Inputs: the repo's raw_data/ files, plus WordNet 3.0 and CMUdict, which are
downloaded once from the NLTK data repository into data/.
"""
import csv
import gc
import io
import json
import math
import pickle
import re
import urllib.request
import zipfile
from array import array
from collections import Counter, defaultdict
from pathlib import Path

from .text import content_stems, letters, norm

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'raw_data'
DATA = ROOT / 'data'
OUT = DATA / 'lexicon.pickle'
NLTK = 'https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/corpora/'


def fetch(name):
    path = DATA / name
    if not path.exists():
        print('downloading', name)
        with urllib.request.urlopen(NLTK + name) as r:
            blob = r.read()
        path.write_bytes(blob)
    return zipfile.ZipFile(path)


def load_ukacd():
    text = (RAW / 'UKACD.txt').read_text('latin-1')
    body = text.split('-' * 40, 1)[1].lstrip('-')
    return [l.strip() for l in body.splitlines() if l.strip()]


def load_bigrams():
    """Word counts and two-word phrase counts. The 90 MB pass is cached in data/."""
    cache = DATA / 'bigrams.pickle'
    if cache.exists() and cache.stat().st_mtime > (RAW / 'bigrams.txt').stat().st_mtime:
        return pickle.loads(cache.read_bytes())
    uni, bi = defaultdict(int), defaultdict(int)
    with open(RAW / 'bigrams.txt', encoding='utf-8') as f:
        for line in f:
            pair, _, n = line.rstrip('\n').partition('\t')
            a, _, b = pair.partition(' ')
            if a == '0BEGIN.0':
                continue
            n = int(n)
            a = a.lower() if a.isascii() and a.isalpha() else norm(a)
            uni[a] += n
            if n >= 5 and b != '0END.0':
                bi[a + ' ' + norm(b)] += n
    result = dict(uni), dict(bi)
    cache.write_bytes(pickle.dumps(result, protocol=5))
    return result


def load_wordnet(zf):
    """Returns (thesaurus edges, exceptions, gloss docs)."""
    synsets = {}
    for pos in ('noun', 'verb', 'adj', 'adv'):
        for line in io.TextIOWrapper(zf.open(f'wordnet/data.{pos}'), 'utf-8'):
            if line.startswith('  '):
                continue
            head, _, gloss = line.partition('|')
            f = head.split()
            n = int(f[3], 16)
            words = [norm(f[4 + 2 * i].split('(')[0]) for i in range(n)]
            p = 4 + 2 * n
            ptrs = [(f[p + 1 + 4 * i], f[p + 2 + 4 * i], f[p + 3 + 4 * i], f[p + 4 + 4 * i])
                    for i in range(int(f[p]))]
            synsets[f[2].replace('s', 'a'), f[0]] = (words, ptrs, gloss.split(';')[0].strip())
    exc = defaultdict(list)
    for pos in ('noun', 'verb', 'adj'):
        for line in zf.read(f'wordnet/{pos}.exc').decode().splitlines():
            form, *bases = line.split()
            if form.endswith('ing'):
                tag = 'ing'
            elif pos == 'verb':
                tag = 'ed'
            elif pos == 'noun':
                tag = 's'
            else:
                tag = 'est' if form.endswith('st') else 'er'
            for b in bases:
                exc[norm(form)].append((norm(b), tag))
    return synsets, dict(exc)


def build_thesaurus(synsets):
    thes = defaultdict(dict)

    def add(a, b, w):
        if a and b and a != b and thes[a].get(b, 0) < w:
            thes[a][b] = w

    for (pos, _), (words, ptrs, _) in synsets.items():
        for a in words:
            for b in words:
                add(a, b, 1.0)
        for sym, off, tpos, idx in ptrs:
            other = synsets.get((tpos.replace('s', 'a'), off))
            if not other:
                continue
            if sym == '&':
                for a in words:
                    for b in other[0]:
                        add(a, b, .9)
            elif sym in ('~', '~i'):       # clue names the category: 'fruit' -> apple
                for a in words:
                    for b in other[0]:
                        add(a, b, .75)
                        add(b, a, .5)
                for sym2, off2, tpos2, _ in other[1]:
                    if sym2 in ('~', '~i'):
                        for a in words:
                            for b in synsets[tpos2, off2][0]:
                                add(a, b, .6)
            elif sym in ('+', '\\', '<') and idx != '0000':
                s, t = int(idx[:2], 16) - 1, int(idx[2:], 16) - 1
                add(words[s], other[0][t], .5)
    return thes


INDICATOR_KINDS = {'alternation': 'alt', 'anagram': 'ana', 'container': 'ins', 'insertion': 'ins',
                   'hidden': 'hid', 'homophone': 'hom', 'reversal': 'rev'}


def load_past_clues(before='9999', folder=DATA / 'harvest'):
    """Optional: what past clues teach, if tools/ has downloaded any.

    Returns ([(definition, answer, display)], [(clue words, letters)], {kind: indicators}).
    hindu_test.csv is never read, so that it stays a fair test."""
    definitions, pieces, indicators = [], [], defaultdict(set)
    csv.field_size_limit(10 ** 8)

    def rows(name):
        path = folder / name
        if path.exists():
            with open(path, encoding='utf-8', newline='') as f:
                yield from csv.DictReader(f)

    for name in ('clues.csv', 'hindu_dev.csv'):
        for r in rows(name):
            if name == 'hindu_dev.csv' and r['date'] >= before:
                continue
            answer, m = letters(r['answer'] or ''), re.search(r'\(([\d,\- ]+)\)\s*$', r['clue'] or '')
            if not answer or not m:
                continue
            lens = [int(x) for x in re.findall(r'\d+', m[1])]
            if sum(lens) != len(answer):
                continue
            it = iter(answer)
            display = ' '.join(''.join(next(it) for _ in range(n)) for n in lens)
            for d in re.split(r' / ', r['definition'] or ''):
                d = norm(d)
                if d and len(d.split()) <= 9:
                    definitions.append((d, answer, display))
    for r in rows('charades.csv'):
        k, v = norm(r['charade'] or ''), letters(r['answer'] or '')
        if k and 0 < len(v) <= 8 and len(k.split()) <= 4 and k != v:
            pieces.append((k, v, r['clue_rowids'].count('/data/clues/')))
    for r in rows('indicators.csv'):
        kind, p = INDICATOR_KINDS.get(r['wordplay']), norm(r['indicator'] or '')
        # a phrase seen once may be a scraping slip
        if kind and p and len(p.split()) <= 4 and r['clue_rowids'].count('/data/clues/') >= 2:
            indicators[kind].add(p)
    return definitions, pieces, dict(indicators)


def main(out=OUT, before='9999'):
    """`before` leaves out later Hindu puzzles, so that weights can be fitted on them."""
    DATA.mkdir(exist_ok=True)
    gc.disable()
    synsets, exc = load_wordnet(fetch('wordnet.zip'))
    thes = build_thesaurus(synsets)
    print('wordnet:', len(synsets), 'synsets,', len(thes), 'phrases')

    clue_count = defaultdict(int)
    docs = []          # (answer letters, gloss or clue text)
    clue_displays = {}
    with open(RAW / 'American.csv', encoding='latin-1', newline='') as f:
        for answer, clue in csv.reader(f):
            a, c = norm(answer), norm(clue)
            if not letters(a) or not c or '___' in clue:
                continue
            clue_count[letters(a)] += 1
            clue_displays[letters(a)] = a
            docs.append((letters(a), c))
            if thes[c].get(a, 0) < 1:
                thes[c][a] = 1.0
            if len(c.split()) <= 3 and thes[a].get(c, 0) < .8:
                thes[a][c] = .8
    past, pieces, learned = load_past_clues(before)
    past_words = {}
    for (d, a, display), n in Counter(past).items():
        docs.append((a, d))
        clue_count[a] += n
        past_words[a] = display
        w = .92 if n == 1 else 1.0
        if thes[d].get(display, 0) < w:
            thes[d][display] = w
    print('past clues:', len(past), 'definitions,', len(pieces), 'wordplay pieces')
    for words, _, gloss in synsets.values():
        for w in words:
            docs.append((letters(w), gloss))

    abbrevs = defaultdict(set)
    for k, vals in json.loads((RAW / 'abbreviations.json').read_text()).items():
        for v in vals:
            abbrevs[norm(k)].add(letters(v))
    for line in (ROOT / 'indicators' / 'abbreviations_extra').read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            k, _, vals = line.partition(':')
            abbrevs[norm(k)].update(vals.split())

    for k, v, n in pieces:
        if len(v) <= 3 and n >= 2:
            abbrevs[k].add(v)
        elif len(v) > 3 and thes[k].get(v, 0) < .85:
            thes[k][v] = .85

    uni, bi = load_bigrams()

    # words: letters -> (display, commonness 0..1, tier). Tier 0 is dictionary, 1 is
    # inferred from corpora: usable as a solver guess, never offered by the grid filler.
    words = {}

    def common(display):
        parts = display.split()
        freq = min(uni.get(p, 0) for p in parts)
        if len(parts) > 1:
            freq = max(bi.get(display, 0), freq // 200)
        s = math.log10(1 + freq) / 5.5
        s += min(clue_count.get(letters(display), 0), 8) / 20
        s += .12 * (display in thes)
        return round(min(1, s), 3)

    for w in load_ukacd():
        d, key = norm(w), letters(w)
        if len(key) < 2:
            continue
        proper = w[0].isupper()
        c = common(d) * (.7 if proper else 1)
        if key not in words or words[key][1] < c:
            words[key] = (d, round(c, 3), 0)
    for a, display in past_words.items():
        if len(a) > 2 and a not in words:
            words[a] = (display, common(display), 0 if clue_count[a] > 1 else 1)
    n0 = len(words)
    clue_phrases = set(clue_displays.values())
    for w in list(thes):
        if letters(w) and len(letters(w)) > 2 and not any(ch.isdigit() for ch in w) and len(w.split()) <= 4:
            if w in clue_phrases:
                words.setdefault(letters(w), (w, common(w) * .7, 1))
    for ws, _, _ in synsets.values():
        for w in ws:
            if letters(w) == w.replace(' ', '') and len(w) > 2:
                words.setdefault(letters(w), (w, common(w) * .7, 1))
    for w, n in bi.items():
        parts = w.split()
        if n >= 60 and len(parts) > 1 and all(p in words for p in parts):
            words.setdefault(letters(w), (w, common(w) * .5, 1))
    for d, _, _ in list(words.values()):            # 'lee shore' implies 'lee shores'
        if ' ' in d and d.rsplit(' ', 1)[1] + 's' in words:
            words.setdefault(letters(d) + 's', (d + 's', common(d) * .7, 1))
    print('words:', n0, 'dictionary +', len(words) - n0, 'inferred')

    # Fuzzy index: stem -> documents mentioning it
    answers, answer_id = [], {}
    doc_ans, doc_norm = array('i'), array('f')
    df, stems = defaultdict(int), []
    for a, text in docs:
        st = set(content_stems(text))
        if a not in words or not st:
            continue
        if a not in answer_id:
            answer_id[a] = len(answers)
            answers.append(a)
        doc_ans.append(answer_id[a])
        stems.append(st)
        for s in st:
            df[s] += 1
    N = len(stems)
    idf = {s: math.log(N / n) for s, n in df.items()}
    index = defaultdict(lambda: array('i'))
    for i, st in enumerate(stems):
        doc_norm.append(math.sqrt(sum(idf[s] ** 2 for s in st)))
        for s in st:
            index[s].append(i)

    pron = defaultdict(set)
    for line in fetch('cmudict.zip').read('cmudict/cmudict').decode('latin-1').splitlines():
        w, _, *ph = line.split()
        if letters(w) == w.lower():
            pron[w.lower()].add(' '.join(p.rstrip('012') for p in ph))

    blob = dict(words=words, thes={k: v for k, v in thes.items() if v}, exc=exc,
                abbrevs=dict(abbrevs), answers=answers, doc_ans=doc_ans, doc_norm=doc_norm,
                idf=idf, index=dict(index), pron=dict(pron), learned=learned)
    tmp = out.with_suffix('.tmp')
    with open(tmp, 'wb') as f:
        pickle.dump(blob, f, protocol=5)
    tmp.replace(out)
    print('wrote', out, f'{out.stat().st_size / 1e6:.0f} MB')


if __name__ == '__main__':
    main()
