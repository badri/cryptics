"""Runtime access to the compiled lexicon: words, meanings, sounds, indicators."""
import gc
import math
import os
import pickle
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .text import STOP, content_stems, letters, norm

ROOT = Path(__file__).resolve().parent.parent
VOWELS = set('aeiou')


def inflect(w, tag):
    """Regular inflections; callers keep only the ones that are real words."""
    if tag == 's':
        out = [w + 's', w + 'es']
        if w[-1:] == 'y':
            out.append(w[:-1] + 'ies')
        return out
    suffix = tag
    out = [w + suffix, w + w[-1:] + suffix]
    if w[-1:] == 'e':
        out = [w[:-1] + suffix]
    elif w[-1:] == 'y' and tag != 'ing':
        out.append(w[:-1] + 'i' + suffix)
    return out


class Lexicon:
    def __init__(self, path=None):
        path = path or os.environ.get('CROSSWORD_LEXICON') or ROOT / 'data' / 'lexicon.pickle'
        if not Path(path).exists():
            raise SystemExit('No compiled lexicon found. Run: python -m crossword build-data')
        gc.disable()          # half a million small objects; don't scan them while loading
        with open(path, 'rb') as f:
            self.__dict__.update(pickle.load(f))
        gc.enable()
        gc.freeze()
        self.by_length = defaultdict(list)
        self.by_anagram = defaultdict(list)
        for w in self.words:
            self.by_length[len(w)].append(w)
            self.by_anagram[''.join(sorted(w))].append(w)
        self.irregular = defaultdict(list)      # (base, tag) -> forms
        for form, bases in self.exc.items():
            for base, tag in bases:
                self.irregular[base, tag].append(form)
        self.by_sound = defaultdict(set)
        for w, prons in self.pron.items():
            for p in prons:
                self.by_sound[p].add(w)
        self.indicators = {}
        for path in (ROOT / 'indicators').iterdir():
            if path.name.endswith('_'):
                self.indicators[path.name.rstrip('_')] = {
                    norm(l.replace('_', ' ')) for l in path.read_text().splitlines()
                    if l.strip() and not l.startswith('#')}
        for line in (ROOT / 'indicators' / 'extra').read_text().splitlines():
            if line.strip() and not line.startswith('#'):
                kind, _, phrases = line.partition(':')
                self.indicators.setdefault(kind, set()).update(
                    norm(p) for p in phrases.split(','))
        for kind, phrases in self.learned.items():
            self.indicators.setdefault(kind, set()).update(phrases)
        self.max_indicator = max(len(p.split()) for ps in self.indicators.values() for p in ps)

    # -- words ---------------------------------------------------------------

    def display(self, key):
        return self.words[key][0] if key in self.words else key

    def commonness(self, key):
        return self.words[key][1] if key in self.words else 0.0

    def in_dictionary(self, key):
        return key in self.words and self.words[key][2] == 0

    def fits(self, key, lengths):
        """Does the usual spelling of `key` break into words of these lengths?"""
        parts = self.words[key][0].split()
        return tuple(map(len, parts)) == tuple(lengths)

    # -- meanings ------------------------------------------------------------

    @lru_cache(maxsize=1 << 16)
    def lemmas(self, w):
        out = {(b, t) for b, t in self.exc.get(w, ()) if b != w}
        def add(base, tag):
            if len(base) > 1 and base in self.thes:
                out.add((base, tag))
        if w.endswith('s') and not w.endswith('ss'):
            add(w[:-1], 's')
            if w.endswith('es'):
                add(w[:-2], 's')
            if w.endswith('ies'):
                add(w[:-3] + 'y', 's')
        for tag in ('ed', 'ing', 'er', 'est'):
            if w.endswith(tag):
                r = w[:-len(tag)]
                add(r, tag)
                add(r + 'e', tag)
                if len(r) > 2 and r[-1] == r[-2]:
                    add(r[:-1], tag)
                if r.endswith('i'):
                    add(r[:-1] + 'y', tag)
        return tuple(out)

    @lru_cache(maxsize=1 << 16)
    def forms(self, phrase, tag):
        """Inflect a phrase, trying its first word (verbs) and last word (nouns)."""
        parts = phrase.split()
        out = set()
        for i in {0, len(parts) - 1}:
            irregular = self.irregular.get((parts[i], tag))
            for f in irregular or inflect(parts[i], tag):
                if f in self.words or irregular:
                    out.add(' '.join(parts[:i] + [f] + parts[i + 1:]))
        return out

    @lru_cache(maxsize=1 << 14)
    def synonyms(self, phrase):
        """{letters: strength} for everything the thesaurus says `phrase` can mean."""
        out = {}

        def add(s, w):
            k = letters(s)
            if k and out.get(k, 0) < w:
                out[k] = w

        for s, w in self.thes.get(phrase, {}).items():
            add(s, w)
        parts = phrase.split()
        for i in {0, len(parts) - 1} if parts else ():
            for base, tag in self.lemmas(parts[i]):
                base_phrase = ' '.join(parts[:i] + [base] + parts[i + 1:])
                for s, w in self.thes.get(base_phrase, {}).items():
                    for f in self.forms(s, tag):
                        add(f, w * .95)
                    if tag == 'ed':
                        add(s, w * .45)
        if parts and parts[0] in ('a', 'an', 'the', 'to', 'some') and len(parts) > 1:
            for s, w in self.synonyms(' '.join(parts[1:])).items():
                add(s, w * .97)
        out.pop(letters(phrase), None)
        return out

    @lru_cache(maxsize=1 << 12)
    def fuzzy(self, phrase):
        """{answer: 0..1} by overlap with dictionary glosses and past clues."""
        q = {s for s in content_stems(phrase) if s in self.idf}
        if not q:
            return {}
        qn = math.sqrt(sum(self.idf[s] ** 2 for s in q))
        dots = defaultdict(float)
        for s in q:
            w2 = self.idf[s] ** 2
            for d in self.index[s]:
                dots[d] += w2
        out = {}
        for d, dot in dots.items():
            score = dot / (qn * self.doc_norm[d])
            a = self.answers[self.doc_ans[d]]
            if score > .15 and score > out.get(a, 0):
                out[a] = score
        return out

    @lru_cache(maxsize=1 << 12)
    def definitions(self, phrase):
        """{answer: 0..1}: how well each answer is defined by `phrase`."""
        out = {a: .55 * s for a, s in self.fuzzy(phrase).items()}

        def merge(d, scale):
            for a, w in d.items():
                if out.get(a, 0) < w * scale:
                    out[a] = w * scale

        direct = self.synonyms(phrase)
        merge(direct, 1)
        for a, w in direct.items():           # two steps away
            if w >= .75:
                merge(self.synonyms(self.display(a)), .45 * w)
        content = [w for w in phrase.split() if w not in STOP]
        if len(content) > 1 or len(phrase.split()) > 1:
            for w in content:
                merge(self.synonyms(w), .75 / max(len(content), 1) ** .8)
        out.pop(letters(phrase), None)
        return out

    # -- clue words ----------------------------------------------------------

    def is_indicator(self, kind, phrase):
        """1.0 for a listed indicator, .8 for an inflection of one, else 0."""
        listed = self.indicators.get(kind, ())
        if phrase in listed:
            return 1.0
        return .8 if phrase in self._indicator_forms(kind) else 0.0

    @lru_cache(maxsize=None)
    def _indicator_forms(self, kind):
        out = set()
        for p in self.indicators.get(kind, ()):
            if ' ' in p or len(p) < 5:
                continue
            bases = {p} | {b for b, _ in self.lemmas(p)}
            for b in bases:
                out.add(b)
                for tag in ('s', 'ed', 'ing'):
                    out.update(self.forms(b, tag))
        return out

    def abbreviations(self, phrase):
        return self.abbrevs.get(phrase, ())

    @lru_cache(maxsize=1 << 14)
    def homophones(self, key):
        return {w for p in self.pron.get(key, ()) for w in self.by_sound[p]} - {key}


@lru_cache(maxsize=1)
def get_lexicon():
    return Lexicon()
