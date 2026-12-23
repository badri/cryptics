"""Clue text: 'Be aware of nerd's flip-flop (4) k...' -> tokens, lengths, pattern."""
import re
import unicodedata
from dataclasses import dataclass, field

from .text import letters, norm


@dataclass
class Clue:
    text: str
    lengths: tuple
    pattern: str = ''                          # '.' for unknown letters
    tokens: list = field(default_factory=list)  # [(surface, variants)]

    @property
    def length(self):
        return sum(self.lengths)

    def matches(self, word):
        return len(word) == self.length and all(
            p == '.' or p == c for p, c in zip(self.pattern, word))


def tokenize(text):
    """Each token is (surface, variants); "nerd's" may read as 'nerd' or 'nerds'."""
    text = unicodedata.normalize('NFKC', text).replace('’', "'").replace('‘', "'")
    out = []
    for raw in re.split(r'[\s_\-–—/]+', text):
        raw = re.sub(r"^[^\w$&+]+|[^\w$&+]+$", '', raw)
        n = norm(raw)
        if not n:
            continue
        variants = [n.replace(' ', '')]
        if raw.lower().endswith("'s"):
            variants.append(norm(raw[:-2]))
        out.append((raw, variants))
    return out


def parse_lengths(s):
    return tuple(int(x) for x in re.findall(r'\d+', s))


def parse_clue(text, lengths=None, pattern=''):
    """Accepts 'words (3,4)' with an optional trailing pattern such as '..a..'."""
    m = re.match(r'^(.*)\(([\d,\-\s.]+)(?:words?)?\)\s*([a-zA-Z.?_\s]*)$', text.strip(), re.S)
    if m:
        text, lens, tail = m.groups()
        lengths = lengths or parse_lengths(lens)
        pattern = pattern or tail
    if not lengths or not all(0 < n < 40 for n in lengths) or sum(lengths) > 40:
        raise ValueError('Add the answer length in brackets, for example: Spin broken shingle (7)')
    pattern = re.sub(r'[^a-z]', '.', re.sub(r'\s', '', pattern.lower()))
    if pattern and len(pattern) != sum(lengths):
        raise ValueError(f'The letter pattern has {len(pattern)} characters but the answer has {sum(lengths)}')
    return Clue(text.strip(), tuple(lengths), pattern or '.' * sum(lengths), tokenize(text))
