"""Answer-directed cryptic clue engine.

Rather than enumerating every way to parse a clue, we ask of each plausible answer:
"can this run of clue words produce these letters?" The recursion is memoised on
(start, end, letters), so fragments are shared between candidate answers. The same
question solves clues, explains known answers and checks a setter's draft.

Costs behave like negative log probabilities: lower is a more natural reading.
"""
import math
from bisect import bisect_left
from dataclasses import dataclass, field

from .clue import Clue
from .lexicon import get_lexicon
from .text import letters

UNEXPLAINED = 3.0      # a clue word that plays no part
MAX_PHRASE = 5
NONE_OF_THESE = 11.0     # cost at which 'the answer is something else' is as likely
WORK_LIMIT = 250_000     # fragments examined before nested containers are given up
WEAK_DEFINITION = .045


@dataclass(frozen=True)
class Node:
    op: str
    text: str              # clue words consumed
    out: str               # letters produced
    kids: tuple = ()
    note: str = ''         # indicator or source word


@dataclass
class Solution:
    answer: str
    display: str
    cost: float
    definition: str
    definition_strength: float
    wordplay: Node = None
    kind: str = 'wordplay'
    second_definition: str = ''
    unexplained: list = field(default_factory=list)
    confidence: float = 0.0
    wordplay_cost: float = 0.0
    prior: float = 0.0

    def steps(self):
        out = []
        if self.wordplay:
            _steps(self.wordplay, out)
        return out

    def to_dict(self):
        return dict(answer=self.answer, display=self.display, cost=round(self.cost, 2),
                    confidence=round(self.confidence, 4), definition=self.definition,
                    definitionStrength=round(self.definition_strength, 2), kind=self.kind,
                    secondDefinition=self.second_definition, unexplained=self.unexplained,
                    steps=self.steps())


DESCRIBE = {
    'literal': 'taken as written', 'letter': 'first letter', 'abbreviation': 'abbreviation',
    'anagram': 'anagram', 'container': 'one part goes inside the other', 'reversal': 'reversed',
    'hidden': 'hidden in these words', 'initials': 'first letters', 'finals': 'last letters',
    'alternate': 'alternate letters', 'ends': 'outer letters', 'middle': 'inner letters',
    'gutted': 'middle removed', 'behead': 'first letter removed', 'curtail': 'last letter removed',
    'start': 'opening letters', 'homophone': 'sounds like', 'after': 'order swapped',
}


def _steps(n, out):
    if n.op == 'charade':
        for k in n.kids:
            _steps(k, out)
        return
    if n.op == 'skip':
        return
    for k in n.kids:
        _steps(k, out)
    how = DESCRIBE.get(n.op, n.op)
    if n.op == 'synonym':
        how = 'synonym'
    out.append(dict(op=n.op, clue=n.text, out=n.out.upper(), how=how, note=n.note))


# Letter-trimming operations and the indicator lists that can call for them
EDGE_OPS = (
    ('initials', ('first', 'sub_init')), ('finals', ('last', 'sub_final')),
    ('start', ('first', 'sub_init', 'sub')), ('ends', ('ends', 'sub')),
    ('middle', ('mid', 'sub')), ('gutted', ('gut', 'ends', 'sub')),
    ('behead', ('behead', 'sub_final')), ('curtail', ('curtail', 'sub_init')),
    ('alternate', ('alt', 'sub')),
)

ROLES = EDGE_OPS + (('anagram', ('ana',)), ('reversal', ('rev',)), ('hidden', ('hid', 'sub')),
                    ('homophone', ('hom',)), ('container', ('ins',)), ('after', ('aft',)))


class Parser:
    def __init__(self, clue: Clue, lex=None):
        self.lex = lex or get_lexicon()
        self.clue = clue
        self.tokens = clue.tokens
        self.n = len(self.tokens)
        self.L = clue.length
        self.memo = {}
        self.work = 0
        self.atoms = {}
        self.span_cache = {}
        self.ind_cache = {}
        self.sub_cache = {}
        self.fodder_cache = {}
        self.meaning_cache = {}
        # [(start, end, {role: cost})]: what each possible indicator span could signal
        self.inds = []
        for i in range(self.n):
            for j in range(i + 1, min(self.n, i + self.lex.max_indicator) + 1):
                roles = {op: c for op, kinds in ROLES if (c := self.kinds(i, j, *kinds)) is not None}
                if roles:
                    self.inds.append((i, j, roles))

    # -- span properties -----------------------------------------------------

    def surface(self, i, j):
        return ' '.join(t[0] for t in self.tokens[i:j])

    def phrases(self, i, j):
        """Readings of a span: a trailing 's may be dropped as 'is/has'."""
        head = [t[1][0] for t in self.tokens[i:j - 1]]
        return [' '.join(head + [v]) for v in self.tokens[j - 1][1]]

    def ind(self, kind, i, j):
        """Cost of reading span as this kind of indicator, or None."""
        key = kind, i, j
        if key not in self.ind_cache:
            best = max(self.lex.is_indicator(kind, p) for p in self.phrases(i, j))
            self.ind_cache[key] = None if best == 0 else (.4 if best == 1 else .8)
        return self.ind_cache[key]

    def kinds(self, i, j, *kinds):
        costs = [c + .15 * n for n, k in enumerate(kinds) if (c := self.ind(k, i, j)) is not None]
        return min(costs) if costs else None

    def direct(self, i, j):
        """{letters: (cost, op, note)} for indicator-free readings of a span."""
        key = i, j
        if key in self.span_cache:
            return self.span_cache[key]
        out = {}

        def add(s, cost, op, note=''):
            if s and len(s) <= self.L + 3 and (s not in out or out[s][0] > cost):
                out[s] = cost, op, note

        for v, p in enumerate(self.phrases(i, j)):
            if j - i <= MAX_PHRASE:
                for s, w in self.lex.synonyms(p).items():
                    rare = 1 - self.lex.commonness(s)
                    add(s, .5 + 2.2 * (1 - w) + .8 * rare + (.9 if len(s) < 3 else 0), 'synonym')
                for s in self.lex.abbreviations(p):
                    add(s, .45, 'abbreviation')
                    if v == 1:
                        add(s + 's', 1.0, 'abbreviation', "with the 's")
            if j - i == 1:
                w = p.replace(' ', '')
                if w.isalpha():
                    add(w, .35 if len(w) < 3 else .6 + .12 * len(w), 'literal')
                    if v == 0:
                        add(w[0], 2.6, 'letter')
        self.span_cache[key] = out
        return out

    def substrings(self, i, j):
        """{letters: (cost, op, source)} for the trims a span allows, per operation kind."""
        key = i, j
        if key in self.sub_cache:
            return self.sub_cache[key]
        ops = {k: {} for k in ('initials', 'finals', 'ends', 'middle', 'gutted', 'behead',
                               'curtail', 'start', 'alternate')}

        def add(op, s, cost, src):
            if s and len(s) <= self.L and (s not in ops[op] or ops[op][s][0] > cost):
                ops[op][s] = cost, src

        if j - i <= MAX_PHRASE:
            sources = [(s, c, op) for s, (c, op, _) in self.direct(i, j).items()
                       if len(s) > 2 and op in ('synonym', 'literal')]
        else:
            sources = []
        if j - i > 1:
            for v in self.joined(i, j):
                sources.append((v, .3, 'literal'))
        for s, c, op in sources:
            m = len(s)
            extra = .3 if op == 'literal' else .5
            src = s if op == 'synonym' else ''
            c = (c if op == 'synonym' else .3) + extra
            add('behead', s[1:], c, src)
            add('curtail', s[:-1], c, src)
            if m > 3:
                add('middle', s[1:-1], c, src)
                add('ends', s[0] + s[-1], c + (1 if src else 0), src)
                h = m // 2
                add('gutted', s[:h] + s[h + 1:] if m % 2 else s[:h - 1] + s[h + 1:], c, src)
            if op == 'literal':
                h = m // 2
                add('middle', s[h] if m % 2 else s[h - 1:h + 1], c, src)
                add('middle', s[h - 1:h + 2] if m % 2 else s[h - 1:h + 1], c + .3, src)
                add('initials', s[0], c - .2, src)
                add('finals', s[-1], c - .2, src)
                add('ends', s[0] + s[-1], c, src)
                for k in range(2, min(m - 1, 5)):
                    add('start', s[:k], c + .8, src)
                if m >= 4:
                    add('alternate', s[::2], c, src)
                    add('alternate', s[1::2], c, src)
        if j - i > 1:
            words = [t[1][0] for t in self.tokens[i:j]]
            if all(w.isalpha() for w in words):
                add('initials', ''.join(w[0] for w in words), .3, '')
                add('finals', ''.join(w[-1] for w in words), .3, '')
                add('ends', ''.join(w[0] + w[-1] if len(w) > 1 else w for w in words), .5, '')
        self.sub_cache[key] = ops
        return ops

    def joined(self, i, j):
        base = ''.join(t[1][0] for t in self.tokens[i:j - 1])
        return [base + v for v in self.tokens[j - 1][1] if (base + v).isalpha()]

    def fodder(self, i, j):
        """{sorted letters: (cost, letters)} for anagram material, allowing some words
        to be abbreviated or to be mere links ('nerd AND a...')."""
        key = i, j
        if key in self.fodder_cache:
            return self.fodder_cache[key]
        partial = {'': (0.0, 0)}
        for k in range(i, j):
            new = {}
            options = [(v, .02) for v in self.tokens[k][1] if v.isalpha()]
            for v in self.tokens[k][1]:
                options += [(a, .7) for a in self.lex.abbreviations(v) if len(a) <= 2]
            if self.ind('link', k, k + 1) is not None:
                options.append(('', .6))
            for s, (c, m) in partial.items():
                for o, oc in options:
                    z = s + o
                    if len(z) <= self.L and (z not in new or new[z][0] > c + oc):
                        new[z] = c + oc, m + (oc > .5)
            if len(new) > 1500:
                new = dict(sorted(new.items(), key=lambda kv: kv[1][0])[:1500])
            partial = new
        out = {}
        for s, (c, m) in partial.items():
            z = ''.join(sorted(s))
            if len(s) > 1 and m <= 3 and (z not in out or out[z][0] > c):
                out[z] = c, s
        self.fodder_cache[key] = out
        return out

    # -- the recursion -------------------------------------------------------

    def explain(self, i, j, t):
        """Cheapest (cost, Node) by which words [i, j) yield letters t, or None."""
        key = i, j, t
        if key in self.memo:
            return self.memo[key]
        self.memo[key] = None                    # guards against self-reference
        best = self.atom(i, j, t)

        def offer(cost, make):
            nonlocal best
            if best is None or cost < best[0]:
                best = cost, make()

        if j - i > 1:
            # leading or trailing word that contributes nothing
            for a, b, k in ((i + 1, j, i), (i, j - 1, j - 1)):
                c = .5 if self.ind('link', k, k + 1) is not None else UNEXPLAINED
                if best is None or c < best[0]:
                    r = self.explain(a, b, t)
                    if r:
                        offer(c + r[0], lambda: Node('charade', self.surface(i, j), t, tuple(
                            [Node('skip', self.surface(k, k + 1), '', note='link' if c < 1 else 'unexplained')] * (k == i)
                            + [r[1]]
                            + [Node('skip', self.surface(k, k + 1), '', note='link' if c < 1 else 'unexplained')] * (k != i))))
            # charade: an atom followed by anything
            for k in range(i + 1, j):
                for p in range(1, len(t)):
                    a = self.atom(i, k, t[:p])
                    if a and (best is None or a[0] + .5 < best[0]):
                        r = self.explain(k, j, t[p:])
                        if r:
                            offer(a[0] + r[0] + .4, lambda: Node('charade', self.surface(i, j), t, (a[1], r[1])))
        self.memo[key] = best
        return best

    def atom(self, i, j, t):
        key = i, j, t
        if key in self.atoms:
            return self.atoms[key]
        self.work += 1
        best = None
        d = self.direct(i, j).get(t) if j - i <= MAX_PHRASE else None
        if d:
            best = d[0], Node(d[1], self.surface(i, j), t, note=d[2])
        if j - i > 1:
            for a, b, roles in self.inds:
                if a < i or b > j or b - a == j - i:
                    continue
                if a > i and b < j and 'container' not in roles and 'after' not in roles:
                    continue
                r = self.indicated(i, j, a, b, roles, t)
                if r and (best is None or r[0] < best[0]):
                    best = r
            # A long anagram or hidden word is strong evidence without a listed indicator
            if len(t) >= 4:
                for a, b in ((i, i + 1), (j - 1, j)):
                    rest = (b, j) if a == i else (i, a)
                    f = self.fodder(*rest).get(''.join(sorted(t)))
                    if f and f[1] != t:
                        c = max(.8, 3.1 - .25 * len(t)) + (.6 if len(t) == 4 else 0) + f[0]
                        if best is None or c < best[0]:
                            best = c, Node('anagram', self.surface(*rest), t, note=self.surface(a, b))
        self.atoms[key] = best
        return best

    def indicated(self, i, j, a, b, roles, t):
        """Readings of [i, j) in which [a, b) is the indicator."""
        best = None

        def offer(cost, op, span, out=t, kids=(), note=''):
            nonlocal best
            if best is None or cost < best[0]:
                best = cost, Node(op, self.surface(*span), out, kids,
                                  self.surface(a, b) + (f': {note}' if note else ''))

        if a == i or b == j:                      # indicator at one edge, one operand
            s, e = (b, j) if a == i else (i, a)
            c = roles.get('anagram')
            if c is not None and len(t) > 1:
                f = self.fodder(s, e).get(''.join(sorted(t)))
                if f and f[1] != t:
                    offer(c + f[0] + max(-.6, 1.2 - .25 * len(t)), 'anagram', (s, e))
            c = roles.get('reversal')
            if c is not None and len(t) > 1 and t != t[::-1]:
                r = self.explain(s, e, t[::-1])
                if r:
                    offer(c + r[0], 'reversal', (s, e), kids=(r[1],))
            c = roles.get('hidden')
            if c is not None and len(t) > 2:
                for text in self.joined(s, e):
                    self._hidden(text, s, e, t, c, offer)
            c = roles.get('homophone')
            if c is not None and e - s <= MAX_PHRASE:
                direct = self.direct(s, e)
                for h in self.lex.homophones(t):
                    d = direct.get(h)
                    if d and d[1] in ('synonym', 'literal'):
                        offer(c + d[0] + .2, 'homophone', (s, e), note=h)
            subs = self.substrings(s, e)
            for op, c in roles.items():
                if op in subs:
                    r = subs[op].get(t)
                    if r:
                        offer(c + r[0], op, (s, e), note=r[1])
        if a > i and len(t) > 1:
            # container, 'A in B' / 'A holding B' / 'A B outside'
            c = roles.get('container')
            if c is not None and len(t) > 2 and self.work < WORK_LIMIT:
                splits = [((i, a), (b, j))] if b < j else [((i, k), (k, a)) for k in range(i + 1, a)]
                for x, y in splits:
                    for p in range(1, len(t) - 1):
                        for q in range(p + 1, len(t)):
                            inner, outer = t[p:q], t[:p] + t[q:]
                            for u, v in ((x, y), (y, x)):
                                r1 = self.explain(*u, outer)
                                if r1 and (best is None or r1[0] + c < best[0]):
                                    r2 = self.explain(*v, inner)
                                    if r2:
                                        offer(c + r1[0] + r2[0] + .3, 'container', (i, j),
                                              kids=(r1[1], r2[1]),
                                              note=f'{inner.upper()} inside {outer.upper()}')
            c = roles.get('after')
            if c is not None and b < j:
                for p in range(1, len(t)):
                    r1 = self.explain(i, a, t[p:])
                    if r1:
                        r2 = self.explain(b, j, t[:p])
                        if r2:
                            offer(c + r1[0] + r2[0] + .5, 'after', (i, j), kids=(r2[1], r1[1]))
        return best

    def _hidden(self, text, s, e, t, c, offer):
        at = text.find(t, 1)
        if at <= 0 or at + len(t) >= len(text):
            return
        # every word must be used, and a whole word isn't hidden
        first = len(self.tokens[s][1][0])
        last = len(self.tokens[e - 1][1][0])
        if at < first and at + len(t) > len(text) - last:
            offer(c + max(-.6, 1.8 - .3 * len(t)), 'hidden', (s, e))

    # -- whole clue ----------------------------------------------------------

    def definition_spans(self):
        n = self.n
        top = min(n, 9)
        return [(0, d) for d in range(1, top)] + [(d, n) for d in range(max(1, n - top + 1), n)]

    def meanings(self, i, j):
        if (i, j) not in self.meaning_cache:
            self.meaning_cache[i, j] = self._meanings(i, j)
        return self.meaning_cache[i, j]

    def _meanings(self, i, j):
        ds = [self.lex.definitions(p) for p in self.phrases(i, j)]
        if len(ds) == 1:
            return ds[0]
        out = dict(ds[0])
        for a, w in ds[1].items():
            if out.get(a, 0) < w:
                out[a] = w
        return out

    def solve_answer(self, t):
        """Best full reading of the clue that yields answer t."""
        n = self.n
        best = None
        whole = self.meanings(0, n).get(t, 0) if n else 0
        for i, j in self.definition_spans():
            strength = self.meanings(i, j).get(t, 0)
            # Longer definitions leave less wordplay to verify; charge a little per word.
            dcost = def_cost(strength) + .12 * (j - i)
            if best is not None and dcost >= best.cost:
                continue
            s, e = (j, n) if i == 0 else (0, i)
            r = self.explain(s, e, t)
            if r and not (r[1].op == 'literal') and (best is None or dcost + r[0] < best.cost):
                best = Solution(t, '', dcost + r[0], self.surface(i, j), strength, r[1], wordplay_cost=r[0])
            # double definition
            if strength >= .5:
                other = self.meanings(s, e).get(t, 0)
                skip = 0
                if other < .5 and e - s > 1:
                    if self.ind('link', s, s + 1) is not None:
                        o2 = self.meanings(s + 1, e).get(t, 0)
                        other, skip = max((other, skip), (o2, .4))
                if other >= .5:
                    c = dcost + def_cost(other) + 1.3 + skip
                    if best is None or c < best.cost:
                        best = Solution(t, '', c, self.surface(i, j), strength, None,
                                        'double definition', self.surface(s, e))
            # definition only
            c = dcost + 5.0 + .7 * (e - s)
            if strength > .1 and (best is None or c < best.cost):
                best = Solution(t, '', c, self.surface(i, j), strength, None,
                                'definition only', unexplained=[self.surface(s, e)])
        c = def_cost(whole) + 6.5
        if best is None or c < best.cost:
            kind = 'cryptic definition' if whole > .1 else 'fits the pattern only'
            best = Solution(t, '', c, self.surface(0, n), whole, None, kind)
        if best.wordplay:
            best.unexplained = _unexplained(best.wordplay)
        return best

    def prior(self, t):
        """Cost of the answer itself, before looking at the clue."""
        lex = self.lex
        c = 1.6 * (1 - lex.commonness(t))
        if t not in lex.words:
            return c + 5
        if not lex.fits(t, self.clue.lengths):
            c += 2.5
        if lex.words[t][2]:
            c += 1.0
        for _, variants in self.tokens:
            if t in variants or (len(t) > 3 and any(len(v) > 3 and (t.startswith(v) or v.startswith(t)) for v in variants)):
                c += 3
                break
        return c

    def outputs(self, i, j):
        """Letters a span can yield by itself, with or without one edge indicator."""
        out = {s for s, (c, op, _) in self.direct(i, j).items() if op != 'letter' and c < 2.8}
        for a, b, roles in self.inds:
            if j - i > b - a and (a == i and b < j or b == j and a > i):
                s, e = (b, j) if a == i else (i, a)
                if 'reversal' in roles:
                    out.update(x[::-1] for x in self.direct(s, e) if len(x) > 1)
                subs = self.substrings(s, e)
                for op in roles.keys() & subs.keys():
                    out.update(subs[op])
        return out

    def combinations(self, ok):
        """Answers built from two parts, found without help from the definition."""
        n, L = self.n, self.L
        words = sorted(ok)
        ranges = {}

        def starting(prefix):
            if prefix not in ranges:
                lo = bisect_left(words, prefix)
                ranges[prefix] = words[lo:bisect_left(words, prefix + '{', lo)]
            return ranges[prefix]

        outs = {}
        def outputs(i, j):
            if (i, j) not in outs:
                outs[i, j] = {s for s in self.outputs(i, j) if len(s) < L}
            return outs[i, j]

        found = set()
        for d0, d1 in self.definition_spans():
            s, e = (d1, n) if d0 == 0 else (0, d0)
            found.update(x for x in self.outputs(s, e) if len(x) == L)
            if e - s > 7:
                continue
            for k in range(s + 1, e):
                for k2 in range(k, min(e, k + 3)):
                    ins = k2 > k and self.ind('ins', k, k2) is not None
                    link = k2 == k or k2 == k + 1 and self.ind('link', k, k2) is not None
                    if not (ins or link):
                        continue
                    A, B = outputs(s, k), outputs(k2, e)
                    if not A or not B:
                        continue
                    if link:
                        for a in A:
                            if len(a) > 1:
                                m = len(a)
                                found.update(w for w in starting(a) if w[m:] in B)
                        for w in (words if any(len(a) == 1 for a in A) else ()):
                            if w[0] in A and w[1:] in B:
                                found.add(w)
                    if ins:
                        for X, Y in ((A, B), (B, A)):
                            lens = {len(y) for y in Y}
                            for o in X:
                                if L - len(o) not in lens or len(o) < 2:
                                    continue
                                for p in range(1, len(o)):
                                    tail = o[p:]
                                    q = p + L - len(o)
                                    found.update(w for w in starting(o[:p])
                                                 if w[q:] == tail and w[p:q] in Y)
        return found

    def promise(self, t):
        return max((self.meanings(i, j).get(t, 0) for i, j in self.definition_spans()), default=0) + .5 * self.lex.commonness(t)

    def candidates(self, limit):
        """Plausible answers: anything defined, plus anything cheap wordplay produces."""
        lex, clue, L = self.lex, self.clue, self.L
        pool = [w for w in lex.by_length[L] if clue.matches(w)]
        if len(pool) <= limit:
            return set(pool)
        ok = set(pool)
        found = set()
        for i in range(self.n):
            for j in range(i + 1, self.n + 1):
                if j - i < self.n or self.n == 1:
                    for z in self.fodder(i, j):
                        if len(z) == L:
                            found.update(lex.by_anagram.get(z, ()))
                for s in self.joined(i, j):
                    if len(s) > L:
                        found.update(s[k:k + L] for k in range(1, len(s) - L))
                        r = s[::-1]
                        found.update(r[k:k + L] for k in range(1, len(s) - L))
                    found.update((s[::2], s[1::2]))
                if j - i == L:
                    words = [t[1][0] for t in self.tokens[i:j]]
                    found.update((''.join(w[0] for w in words), ''.join(w[-1] for w in words)))
                if j - i <= MAX_PHRASE:
                    for s in self.direct(i, j):
                        found.add(s[::-1])
                        found.update(lex.homophones(s))
        found |= self.combinations(ok)
        found &= ok
        score = {}
        for i, j in self.definition_spans():
            for a, w in self.meanings(i, j).items():
                if a in ok and score.get(a, 0) < w:
                    score[a] = w
        ranked = sorted(score, key=lambda a: -score[a] * (.4 + lex.commonness(a)))
        found.update(ranked[:limit])
        return found


def def_cost(strength):
    """Cost of a definition; an unrecognised one is tolerated at a flat price because
    a complete parse of a long answer hardly ever happens by accident."""
    return -1.35 * math.log(max(strength, WEAK_DEFINITION))


def _unexplained(n):
    if n.op == 'skip':
        return [n.text] if n.note == 'unexplained' else []
    return [x for k in n.kids for x in _unexplained(k)]


# Final ranking: one weight per feature below, fitted by tools/fit_weights.py. Lower totals win.
WEIGHTS = (1.16, 2.47, 0.94, -0.01, -1.68, 6.22, 1.31, 6.18, 5.45, 1.02, -0.25)


def features(s: Solution):
    """What the ranking looks at in a solution."""
    only = s.kind == 'definition only'
    return (
        s.prior,
        def_cost(s.definition_strength),
        s.wordplay_cost,
        len(s.unexplained) if s.wordplay else 0,
        s.wordplay is not None and s.definition_strength < .05,    # no known definition
        only,
        s.kind == 'double definition',
        s.kind == 'cryptic definition',
        s.kind == 'fits the pattern only',
        len(' '.join(s.unexplained).split()) if only else 0,
        s.wordplay_cost / len(s.answer),
    )


def judge(p, t):
    """Best reading for answer t with its final cost."""
    s = p.solve_answer(t)
    s.prior = p.prior(t)
    s.cost = sum(w * f for w, f in zip(WEIGHTS, features(s)))
    s.display = p.lex.display(t)
    return s


def solve(clue: Clue, limit=350, top=25, lex=None, suggestions=()):
    """Ranked solutions, with confidences that sum to at most 1.

    `suggestions` are extra answers to consider from any outside source (a person, an
    LLM). They get no bonus: they are checked against the wordplay like the rest."""
    p = Parser(clue, lex)
    if not p.n:
        return []
    out = []
    extra = {w for w in map(letters, suggestions) if clue.matches(w)}
    # likeliest first, so that a long clue spends its work where it counts
    for t in sorted(p.candidates(limit) | extra, key=lambda t: (-p.promise(t), t)):
        out.append(judge(p, t))
    out.sort(key=lambda s: (s.cost, s.answer))
    if out:
        low = out[0].cost
        # softmax, with a constant share reserved for "none of these"
        z = sum(math.exp(low - s.cost) for s in out) + math.exp(low - NONE_OF_THESE)
        for s in out:
            s.confidence = math.exp(low - s.cost) / z
    return out[:top] if top else out


def score(clue: Clue, answers, lex=None):
    """[(answer, cost)] for specific answers, without searching for others."""
    p = Parser(clue, lex)
    return [(t, judge(p, t).cost) for t in sorted(answers, key=p.promise, reverse=True) if clue.matches(t)] if p.n else []


def explain(clue: Clue, answer, lex=None):
    """Best reading of the clue for a known answer, plus how the engine ranks it."""
    p = Parser(clue, lex)
    return judge(p, answer)
