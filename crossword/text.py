"""Text normalisation shared by the data build and the engine."""
import re
import unicodedata
from functools import lru_cache


@lru_cache(maxsize=1 << 18)
def norm(s):
    """Lowercase phrase: 'Flip-flop, Café' -> 'flip flop cafe'."""
    if s.isascii() and s.isalpha():
        return s.lower()
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()
    s = re.sub(r"[\'`]", '', s.lower())
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', s).split())


def letters(s):
    """Only the letters, as they'd be written in a grid."""
    if s.isascii() and s.isalpha():
        return s.lower()
    return ''.join(filter(str.isalpha, norm(s)))


STOP = set('a an the of to in on for and or is are be by with from at as it its that this '
           'one some someone something ones i you my your his her their who which was were '
           'not used having has have been being esp etc'.split())


@lru_cache(maxsize=1 << 18)
def stem(w):
    """Crude stemmer, only ever used to compare words with each other."""
    for suf in ('ings', 'ing', 'ers', 'ies', 'edly', 'ed', 'er', 'es', 'ly', 's', 'y', 'e'):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[:-len(suf)]
            break
    if len(w) > 3 and w[-1] == w[-2]:
        w = w[:-1]
    return w


def content_stems(phrase):
    return [stem(w) for w in norm(phrase).split() if w not in STOP]
