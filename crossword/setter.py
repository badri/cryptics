"""Raw material for writing a clue: ways to break an answer into wordplay."""
from .lexicon import get_lexicon
from .text import letters


def definitions(answer, top=24):
    lex = get_lexicon()
    seen = {}
    d = lex.display(answer)
    for s, w in lex.thes.get(d, {}).items():
        seen[s] = w
    past = {}
    for phrase, meanings in _reverse(lex).get(answer, ()):
        past[phrase] = max(meanings, past.get(phrase, 0))
    for s, w in past.items():
        seen[s] = max(seen.get(s, 0), w)
    ok = [s for s in seen if answer not in letters(s) and letters(s)[:5] != answer[:5]]
    ok.sort(key=lambda s: (-seen[s], len(s.split()), s))
    return ok[:top]


def _reverse(lex):
    if not hasattr(lex, '_reverse'):
        rev = {}
        for phrase, d in lex.thes.items():
            for s, w in d.items():
                if w >= .75:
                    rev.setdefault(letters(s), []).append((phrase, w))
        lex._reverse = rev
    return lex._reverse


def clue_words(lex, piece, top=5):
    """Short ways to clue a fragment by meaning or abbreviation."""
    if not hasattr(lex, '_abbr_reverse'):
        rev = {}
        for k, vals in lex.abbrevs.items():
            for v in vals:
                rev.setdefault(v, []).append(k)
        lex._abbr_reverse = rev
    out = sorted(lex._abbr_reverse.get(piece, ()), key=lambda s: (len(s.split()), len(s)))
    if len(piece) > 2 and lex.commonness(piece) > .3:
        out += [s for s in definitions(piece, top) if s not in out]
    return out[:top]


def anagrams(lex, answer, top=14):
    """Single words, then pairs of common words, using exactly the answer's letters."""
    singles = [w for w in lex.by_anagram.get(''.join(sorted(answer)), ()) if w != answer and lex.in_dictionary(w)]
    have = {c: answer.count(c) for c in set(answer)}
    n = len(answer)
    pairs = []
    if n <= 15:
        by_key = {}
        for L in range(2 if n < 7 else 3, n - 1):
            for w in lex.by_length[L]:
                if lex.commonness(w) > (.6 if L > 3 else .75) and lex.in_dictionary(w) \
                        and all(w.count(c) <= have.get(c, 0) for c in set(w)):
                    by_key.setdefault(''.join(sorted(w)), []).append(w)
        for k, ws in by_key.items():
            if len(k) * 2 > n:
                continue
            rest = list(answer)
            for c in k:
                rest.remove(c)
            for b in by_key.get(''.join(sorted(rest)), ()):
                for a in ws:
                    if a + b != answer and b + a != answer:
                        pairs.append((lex.commonness(a) + lex.commonness(b), f'{a} {b}'))
    pairs.sort(reverse=True)
    return [lex.display(s) for s in singles] + [p for _, p in pairs[:top]]


def ideas(answer, top=12):
    """{device: [{parts, note}]} for an answer."""
    lex = get_lexicon()
    a = letters(answer)
    n = len(a)
    if n < 2:
        return dict(definitions=[], devices=[])
    good = lambda w, c=.45: len(w) > 1 and lex.in_dictionary(w) and lex.commonness(w) > c
    devices = []

    def add(name, hint, items):
        if items:
            devices.append(dict(name=name, hint=hint, items=items[:top]))

    add('Anagram', 'Add an indicator such as "broken" or "wild"',
        [dict(text=w.upper(), clues=[]) for w in anagrams(lex, a)])

    def piece(s):
        c = clue_words(lex, s)
        return (dict(piece=s.upper(), words=c), (lex.commonness(s) if good(s) else 0) + .5 * bool(c)) if c or good(s) else None

    charades = []
    for i in range(1, n):
        x, y = piece(a[:i]), piece(a[i:])
        if x and y:
            charades.append((x[1] + y[1], [x[0], y[0]]))
        for j in range(i + 1, n):
            if n - (j - i) < 3 and n > 5:
                continue
            x, y, z = piece(a[:i]), piece(a[i:j]), piece(a[j:])
            if x and y and z and sum(len(q[0]['piece']) == 1 for q in (x, y, z)) < 2:
                charades.append((x[1] + y[1] + z[1] - 1, [x[0], y[0], z[0]]))
    charades.sort(key=lambda t: -t[0])
    add('Charade', 'Clue each piece in order',
        [dict(text=' + '.join(q['piece'] for q in ps), clues=[q for q in ps if q['words']]) for _, ps in charades])

    boxes = []
    for i in range(1, n - 1):
        for j in range(i + 1, n):
            outer, inner = a[:i] + a[j:], a[i:j]
            if len(outer) > 1:
                x, y = piece(outer), piece(inner)
                if x and y:
                    boxes.append((x[1] + y[1], f'{inner.upper()} inside {a[:i].upper()}·{a[j:].upper()}', [y[0], x[0]]))
    boxes.sort(key=lambda t: -t[0])
    add('Container', 'Indicate with "in", "holding", "about"',
        [dict(text=t, clues=[q for q in ps if q['words']]) for _, t, ps in boxes])

    r = a[::-1]
    rev = [dict(text=r.upper(), clues=[piece(r)[0]])] if good(r) and r != a and piece(r) else []
    for i in range(2, n - 1):
        x, y = piece(r[:i]), piece(r[i:])
        if x and y and good(r[:i]) and good(r[i:]):
            rev.append(dict(text=f'{r[:i].upper()} + {r[i:].upper()}', clues=[x[0], y[0]]))
    add('Reversal', 'Indicate with "back", or "up" for a down clue', rev)

    hidden = []
    if n <= 9:
        starts, ends = {}, {}
        for i in range(1, n):
            starts[i] = [w for w in _ending(lex, a[:i]) if len(w) > i][:4]
            ends[i] = [w for w in _starting(lex, a[i:]) if len(w) > n - i][:4]
            for x in starts[i][:2]:
                for y in ends[i][:2]:
                    hidden.append((lex.commonness(x) + lex.commonness(y),
                                   f'{x[:-i]}{a[:i].upper()} {a[i:].upper()}{y[n - i:]}'))
    hidden.sort(reverse=True)
    add('Hidden', 'Indicate with "some", "part of"', [dict(text=t, clues=[]) for _, t in hidden])

    trims = []
    for c in 'abcdefghijklmnopqrstuvwxyz':
        for w, how in ((c + a, 'without its first letter'), (a + c, 'without its last letter')):
            if good(w) and w != a + 's':
                trims.append((lex.commonness(w), dict(text=f'{w.upper()} {how}', clues=[piece(w)[0]])))
    trims.sort(key=lambda t: -t[0])
    add('Trimmed word', 'Indicate with "headless", "endless"', [t for _, t in trims])
    add('Homophone', 'Indicate with "we hear"',
        [dict(text=w.upper(), clues=[q[0]] if (q := piece(w)) else []) for w in sorted(lex.homophones(a)) if lex.commonness(w) > .3])
    return dict(definitions=definitions(a), devices=devices)


def _build(lex):
    if not hasattr(lex, '_pre'):
        lex._pre, lex._suf = {}, {}
        ws = [w for w in lex.words if 3 <= len(w) <= 9 and lex.commonness(w) > .6 and lex.in_dictionary(w) and ' ' not in lex.display(w)]
        ws.sort(key=lambda w: -lex.commonness(w))
        for w in ws:
            for i in range(1, len(w)):
                lex._pre.setdefault(w[:i], []).append(w)
                lex._suf.setdefault(w[-i:], []).append(w)


def _starting(lex, s):
    _build(lex)
    return lex._pre.get(s, ())


def _ending(lex, s):
    _build(lex)
    return lex._suf.get(s, ())
