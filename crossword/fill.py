"""Fill a grid with words: backtracking over bitsets, most constrained slot first."""
import random
import time

from .lexicon import get_lexicon


class Index:
    """For each length, words in quality order and a bitset per (position, letter)."""
    cache = {}

    def __init__(self, length, min_common):
        lex = get_lexicon()
        self.words = [w for w in lex.by_length[length]
                      if lex.in_dictionary(w) and lex.commonness(w) >= min_common]
        self.common = [lex.commonness(w) for w in self.words]
        self.bits = {}
        for i, w in enumerate(self.words):
            for pos, ch in enumerate(w):
                self.bits[pos, ch] = self.bits.get((pos, ch), 0) | 1 << i
        self.all = (1 << len(self.words)) - 1

    @classmethod
    def get(cls, length, min_common):
        key = length, min_common
        if key not in cls.cache:
            cls.cache[key] = cls(length, min_common)
        return cls.cache[key]


def members(bits):
    while bits:
        low = bits & -bits
        yield low.bit_length() - 1
        bits ^= low


def fill(puzzle, min_common=.45, seconds=12, seed=None, exclude=()):
    """Returns (cells or None, message). Letters already in the grid are kept."""
    rng = random.Random(seed)
    slots = puzzle.slots()
    if not slots:
        return None, 'There are no answers to fill'
    cells0 = {i: c for i, c in enumerate(puzzle.cells) if c and c != '#'}
    crossing = {}
    for si, s in enumerate(slots):
        for pos, k in enumerate(s.cells):
            crossing.setdefault(k, []).append((si, pos))
    index = [Index.get(len(s.cells), min_common) for s in slots]
    deadline = time.time() + seconds
    preset = {si for si, s in enumerate(slots) if all(k in cells0 for k in s.cells)}
    used0 = {puzzle.pattern(slots[si]) for si in preset} | set(exclude)

    domains = []
    for si, s in enumerate(slots):
        d = index[si].all
        for pos, k in enumerate(s.cells):
            if k in cells0:
                d &= index[si].bits.get((pos, cells0[k]), 0)
        if not d and si not in preset:
            name = f'{s.number} {"across" if s.direction == "A" else "down"}'
            return None, f'Nothing fits {name} ({puzzle.pattern(s).upper().replace(".", "?")}) at this word level'
        domains.append(d)

    class Timeout(Exception):
        pass

    def letters_at(si, d, pos):
        bits = index[si].bits
        return [ch for ch in 'abcdefghijklmnopqrstuvwxyz' if d & bits.get((pos, ch), 0)]

    def prune(domains, queue, done):
        """Arc consistency from changed slots; None if some slot runs out of words."""
        domains = list(domains)
        while queue:
            si = queue.pop()
            for pos, k in enumerate(slots[si].cells):
                for sj, q in crossing[k]:
                    if sj == si or sj in done:
                        continue
                    allowed = 0
                    for ch in letters_at(si, domains[si], pos):
                        allowed |= index[sj].bits.get((q, ch), 0)
                    d = domains[sj] & allowed
                    if d != domains[sj]:
                        if not d:
                            return None
                        domains[sj] = d
                        queue.add(sj)
        return domains

    nodes = 0

    def search(domains, assigned, used, budget):
        nonlocal nodes
        nodes += 1
        if time.time() > deadline or nodes > budget:
            raise Timeout
        todo = [si for si in range(len(slots)) if si not in assigned]
        if not todo:
            return assigned
        si = min(todo, key=lambda i: (domains[i].bit_count() / len(slots[i].cells), rng.random()))
        options = list(members(domains[si]))
        if len(options) > 400:
            options = rng.sample(options, 400)
        options.sort(key=lambda i: -index[si].common[i] - rng.random() * .5)
        for i in options[:40]:
            w = index[si].words[i]
            if w in used:
                continue
            d2 = list(domains)
            d2[si] = 1 << i
            d2 = prune(d2, {si}, assigned)
            if d2 is None:
                continue
            r = search(d2, {**assigned, si: w}, used | {w}, budget)
            if r:
                return r
        return None

    start = {si: puzzle.pattern(slots[si]) for si in preset}
    domains = prune(domains, set(range(len(slots))) - preset, preset)
    if domains is None:
        return None, ('The letters already placed cannot be completed at this word level' if cells0
                      else 'This pattern of blocks cannot be filled at this word level')
    budget, tries = 300, 0
    while time.time() < deadline:                 # restart often: early bad luck is expensive
        nodes, tries = 0, tries + 1
        try:
            r = search(domains, start, used0, budget)
        except Timeout:
            budget = int(budget * 1.3)
            continue
        if r:
            cells = list(puzzle.cells)
            for si, w in r.items():
                for ch, k in zip(w, slots[si].cells):
                    cells[k] = ch
            return cells, 'Filled'
        if tries > 5:
            return None, 'No fill found at this word level. Allow rarer words or change the grid'
    return None, f'No fill found in {seconds} seconds. Allow rarer words or change the grid'


def options(puzzle, slot_id, min_common=.3, top=60):
    """Words for one slot, preferring those that keep the crossing slots flexible."""
    slots = puzzle.slots()
    slot = next(s for s in slots if s.id == slot_id)
    idx = Index.get(len(slot.cells), min_common)
    d = idx.all
    for pos, k in enumerate(slot.cells):
        if puzzle.cells[k]:
            d &= idx.bits.get((pos, puzzle.cells[k]), 0)
    counts = []          # per position: letter -> how many crossing words remain
    for k in slot.cells:
        other = next((s for s in slots if s.id != slot_id and k in s.cells), None)
        if other is None or puzzle.cells[k]:
            counts.append(None)
            continue
        oi = Index.get(len(other.cells), min_common)
        od = oi.all
        for pos, c in enumerate(other.cells):
            if puzzle.cells[c]:
                od &= oi.bits.get((pos, puzzle.cells[c]), 0)
        q = other.cells.index(k)
        counts.append({ch: (od & oi.bits.get((q, ch), 0)).bit_count() for ch in 'abcdefghijklmnopqrstuvwxyz'})
    lex = get_lexicon()
    out = []
    for i in members(d):
        w = idx.words[i]
        room = min((c[ch] for c, ch in zip(counts, w) if c), default=99)
        out.append((min(room, 20) / 20 + idx.common[i], w, room))
    out.sort(reverse=True)
    return [dict(answer=w, display=lex.display(w), crossings=room) for _, w, room in out[:top]]
