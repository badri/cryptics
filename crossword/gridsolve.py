"""Solve a whole grid by combining clue evidence with crossing letters.

Loopy belief propagation: each answer slot holds a probability for every word that
fits, each crossing square passes letter probabilities between its two slots, and
after a few rounds the slots agree. Clues whose crossings have become clear are then
solved again with those letters, which reveals answers the first pass never tried.
"""
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import nullcontext

import numpy as np

from .clue import parse_clue
from .engine import score, solve
from .lexicon import get_lexicon

UNSEEN = 11.5         # cost of a word that fits but has no known link to the clue
PASSES = 4
RECONSIDER = 150      # crossing-favoured words to evaluate per clue and pass
TEMPERATURE = 1.35    # clue costs are over-confident; soften them


def _solve_clue(args):
    si, text, lengths, pattern, answers = args
    clue = parse_clue(text, lengths, pattern)
    if answers:
        return si, score(clue, answers)
    return si, [(s.answer, s.cost) for s in solve(clue, top=0)]


def make_pool(workers=None):
    """Worker processes with the lexicon loaded. Forking (Linux) shares its memory."""
    get_lexicon()
    fork = sys.platform == 'linux'
    pool = ProcessPoolExecutor(workers or min(4, os.cpu_count() or 1),
                               mp_context=multiprocessing.get_context('fork' if fork else 'spawn'),
                               initializer=None if fork else get_lexicon)
    pool.submit(int).result()        # start workers now, before a server adds threads
    return pool


class GridSolver:
    def __init__(self, puzzle, pool=None):
        self.p, self.pool = puzzle, pool
        self.lex = get_lexicon()
        self.slots = puzzle.slots()
        self.given = {i: c for i, c in enumerate(puzzle.cells) if c and c != '#'}
        by_cell = {}
        for si, s in enumerate(self.slots):
            for pos, k in enumerate(s.cells):
                by_cell.setdefault(k, []).append((si, pos))
        self.links = {(a[0], a[1]): b for pair in by_cell.values() if len(pair) == 2
                      for a, b in (pair, pair[::-1])}
        self.words, self.codes, self.prior = {}, {}, {}
        self.evidence = {}

    def text(self, s):
        return self.p.clues.get(s.id, {}).get('text', '')

    def set_evidence(self, si, scored):
        """Turn [(answer, cost)] into a distribution over every word that fits."""
        s = self.slots[si]
        self.evidence[si] = scored
        pat = self.p.pattern(s)
        L = len(s.cells)
        words = [w for w in self.lex.by_length[L] if all(p in ('.', c) for p, c in zip(pat, w))]
        have = set(words)
        words += [a for a, _ in scored if a not in have]
        if not words:
            words = [pat.replace('.', 'e')]
        at = {w: i for i, w in enumerate(words)}
        lengths = self.p.lengths(s)
        # A word nobody evaluated costs what an evaluated but unexplained one would.
        cost = np.array([UNSEEN + 4 * (1 - self.lex.commonness(w))
                         + (0 if w in self.lex.words and self.lex.fits(w, lengths) else 2.5)
                         for w in words])
        for a, c in scored:
            cost[at[a]] = min(c, cost[at[a]])
        base = np.exp(-(cost - cost.min()) / TEMPERATURE)
        self.words[si] = words
        self.codes[si] = np.array([[ord(ch) - 97 for ch in w] for w in words])
        self.prior[si] = base / base.sum()

    def propagate(self, rounds=12):
        """Returns ({slot: word probabilities}, messages)."""
        n = len(self.slots)
        msg = {}                       # (slot, pos) -> letter belief from the crossing slot
        belief = {}
        for _ in range(rounds):
            new = {}
            for si in range(n):
                codes, L = self.codes[si], self.codes[si].shape[1]
                incoming = [msg.get((si, pos)) for pos in range(L)]
                logs = np.log(self.prior[si])
                for pos, m in enumerate(incoming):
                    if m is not None:
                        logs = logs + np.log(m[codes[:, pos]])
                b = np.exp(logs - logs.max())
                belief[si] = b / b.sum()
                for pos in range(L):
                    other = self.links.get((si, pos))
                    if not other:
                        continue
                    out = belief[si]
                    if incoming[pos] is not None:        # don't echo its own message back
                        out = out / incoming[pos][codes[:, pos]]
                    m = np.bincount(codes[:, pos], out, minlength=26)
                    m = m / m.sum() + 1e-5
                    old = msg.get(other)
                    new[other] = m / m.sum() if old is None else .7 * m / m.sum() + .3 * old
            msg = new
        return belief

    def assign(self, belief):
        """Fix slots greedily, most certain first, keeping crossings consistent."""
        cells = dict(self.given)
        chosen, used = {}, set()
        remaining = set(range(len(self.slots)))
        while remaining:
            best = None
            for si in remaining:
                ks = self.slots[si].cells
                mask = np.ones(len(self.words[si]), bool)
                for pos, k in enumerate(ks):
                    if k in cells:
                        mask &= self.codes[si][:, pos] == ord(cells[k]) - 97
                b = belief[si] * mask
                i = int(b.argmax())
                if b[i] > 0 and self.words[si][i] in used:
                    b = b.copy(); b[i] = 0; i = int(b.argmax())
                if b[i] > 0 and (best is None or b[i] > best[0]):
                    best = b[i], si, i
            if best is None:
                break
            prob, si, i = best
            w = self.words[si][i]
            remaining.discard(si)
            chosen[si] = w, float(prob)
            used.add(w)
            for ch, k in zip(w, self.slots[si].cells):
                cells[k] = ch
        return chosen

    def improve(self, chosen, belief, tries=15, sweeps=4):
        """Local search: force an alternative word, refit its crossings, keep if better."""
        n = len(self.slots)
        logp = {si: np.log(self.prior[si]) for si in range(n)}
        at = {si: {w: i for i, w in enumerate(self.words[si])} for si in range(n)}
        neighbours = {si: {self.links[si, p][0] for p in range(len(s.cells)) if (si, p) in self.links}
                      for si, s in enumerate(self.slots)}
        current = {si: w for si, (w, _) in chosen.items()}
        value = lambda si, words: logp[si][at[si][words[si]]] if si in words else -22.0

        def refit(si, words):
            """Best word for si given its neighbours, or None."""
            mask = np.zeros(len(self.words[si]))
            for pos in range(len(self.slots[si].cells)):
                link = self.links.get((si, pos))
                if link and link[0] in words:
                    mask -= 1e9 * (self.codes[si][:, pos] != ord(words[link[0]][link[1]]) - 97)
            total = logp[si] + mask
            i = int(total.argmax())
            return self.words[si][i] if total[i] > -1e8 else None

        for _ in range(sweeps):
            changed = False
            unsure = [k for k in range(n) if k not in current or belief[k][at[k][current[k]]] < .9]
            for si in sorted(unsure, key=lambda k: value(k, current)):
                k = min(tries, len(self.words[si]))
                pick = np.concatenate([np.argpartition(-logp[si], k - 1)[:k],
                                       np.argpartition(-belief[si], k - 1)[:k]])
                fitted = refit(si, {x: w for x, w in current.items() if x != si})
                options = {self.words[si][i] for i in pick} | ({fitted} if fitted else set())
                best = None
                for w in options - {current.get(si)}:
                    trial = {**current, si: w}
                    broken = [o for o in neighbours[si] if o in trial and any(
                        (l := self.links.get((si, p))) and l[0] == o and trial[o][l[1]] != w[p]
                        for p in range(len(w)))]
                    for o in broken:
                        del trial[o]
                    todo = broken + [o for o in neighbours[si] if o not in current]
                    for o in todo:
                        r = refit(o, trial)
                        if r and r not in trial.values():
                            trial[o] = r
                    touched = {si, *todo}
                    gain = sum(value(x, trial) - value(x, current) for x in touched)
                    if gain > 1e-6 and (best is None or gain > best[0]):
                        best = gain, trial
                if best:
                    current, changed = best[1], True
            if not changed:
                break
        return {si: (w, float(belief[si][at[si][w]])) for si, w in current.items()}

    def run(self):
        """Yields progress dicts; the last has type 'result'."""
        slots = self.slots
        n = len(slots)
        with nullcontext(self.pool) if self.pool else make_pool() as pool:
            def solve_all(wanted):
                """wanted: {slot: answers to score, or None to search}. Longest first."""
                jobs = [(si, self.text(slots[si]), self.p.lengths(slots[si]), self.p.pattern(slots[si]), ans)
                        for si, ans in wanted.items()]
                jobs.sort(key=lambda j: -len(j[1]))
                for f in as_completed([pool.submit(_solve_clue, j) for j in jobs]):
                    yield f.result()

            first = {si: None for si, s in enumerate(slots) if self.text(s)}
            for si in range(n):
                self.set_evidence(si, [])
            for done, (si, scored) in enumerate(solve_all(first), 1):
                self.set_evidence(si, scored)
                yield dict(type='progress', stage='Reading clues', done=done, total=len(first))
            belief = self.propagate()
            for round_ in range(PASSES):
                chosen = self.improve(self.assign(belief), belief, tries=6, sweeps=1)
                yield dict(type='partial', stage=f'Fitting crossings, pass {round_ + 1} of {PASSES}',
                           **self.report(chosen, belief))
                # Words the crossings favour but the clue engine has not judged yet
                fresh = {}
                for si in first:
                    if belief[si].max() > .97:
                        continue
                    judged = {a for a, _ in self.evidence[si]}
                    top = np.argsort(-belief[si])[:RECONSIDER]
                    words = [w for i in top if (w := self.words[si][i]) not in judged]
                    if words:
                        fresh[si] = words
                for si, scored in solve_all(fresh):
                    self.set_evidence(si, sorted(self.evidence[si] + scored, key=lambda x: x[1]))
                belief = self.propagate()
            chosen = self.improve(self.assign(belief), belief)
            yield dict(type='result', stage='Done', **self.report(chosen, belief))

    def report(self, chosen, belief):
        cells = [None] * len(self.p.cells)
        sure = [0.0] * len(self.p.cells)
        answers = {}
        for si, (w, prob) in chosen.items():
            answers[self.slots[si].id] = dict(answer=w, display=self.lex.display(w), confidence=round(prob, 3))
            for ch, k in zip(w, self.slots[si].cells):
                cells[k] = ch
                sure[k] = max(sure[k], round(prob, 3))
        for k, c in self.given.items():
            cells[k], sure[k] = c, 1.0
        return dict(cells=cells, sure=sure, answers=answers)
