"""Hints that reveal a clue a little at a time.

The explanations come from the harvested blog notes when there are any. The engine only adds
detail that agrees with them, because its own readings often settle on the wrong definition.
"""
import csv
import re
from functools import lru_cache
from pathlib import Path

from .clue import parse_clue
from .engine import Parser, _steps, explain, solve
from .grid import split_enum
from .text import letters, norm

NOTES = Path(__file__).resolve().parent.parent / 'data' / 'harvest' / 'hindu.csv'
TYPES = {
    'anagram': 'an anagram: rearrange some letters',
    'hidden': 'a hidden word: the answer is written inside the clue',
    'container': 'a container: one piece goes inside another',
    'reversal': 'a reversal: something is written backwards',
    'homophone': 'a sound-alike: the answer sounds like something else',
    'spoonerism': 'a spoonerism: swap the opening sounds of two words',
    'deletion': 'a deletion: a word loses some of its letters',
    'selection': 'picked letters: take only certain letters of a word',
    'substitution': 'a substitution: one letter is swapped for another',
    'charade': 'a charade: join pieces one after another',
    'double definition': 'a double definition: two meanings of the same answer, side by side',
    'cryptic definition': 'a cryptic definition: the whole clue is one misleading description',
}


@lru_cache(maxsize=1)
def notes():
    if not NOTES.exists():
        return {}
    with open(NOTES, encoding='utf-8', newline='') as f:
        return {(norm(split_enum(r['clue'])[0]), r['answer'].lower()): r for r in csv.DictReader(f)}


def pieces(note):
    """Building blocks in the blog's notation: '{FRE{SAME<=}ON}' -> ['SAME', 'FREON']."""
    out, stack = [], []
    for ch in note:
        if ch == '{':
            stack.append('')
        elif ch == '}' and stack:
            out.append(re.sub(r'[^A-Z]', '', stack.pop()))
        elif stack:
            stack[-1] += ch
    return [p for p in out if p]


def wordplay_types(note, clue=''):
    """Kinds of wordplay the blog's notation shows, most telling first."""
    if re.search(r'spooner', clue, re.I):
        return ['spoonerism']
    if re.search(r'\[?\bC\s?&\s?DD?\b|\[CD\]|\bCD\b', note):
        return ['cryptic definition']
    if re.search(r'\bDD\b', note):
        return ['double definition']
    out = []
    if re.search(r'\[T\]|\[HIPS\]', note):
        out.append('hidden')
    if '~' in note:
        out.append('homophone')
    if '*' in note:
        out.append('anagram')
    if (re.search(r'\{[^{}]*[A-Za-z][^{}]*(\{[^{}]*\}[^{}]*)+[A-Za-z]+[^{}]*\}', note)
            or re.search(r'\}[*<=]* *(in|over|around|about|inside|outside) *\{', note, re.I)):
        out.append('container')
    if re.search(r'<=(?!>)|<-', note):                  # '<=>' only swaps the order of two pieces
        out.append('reversal')
    if re.search(r'\([-+][a-z]+ ?[-+][a-z]+\)', note):
        out.append('substitution')
    for word in re.findall(r"[A-Za-z.']+", re.sub(r'\([^)]*\)|\[[^\]]*\]|-? ?See comments.*', '', note)):
        upper, lower = len(re.findall('[A-Z]', word)), len(re.findall('[a-z]', word))
        if upper and (lower or '..' in word):
            alternate = len(re.findall('[A-Z][a-z]|[a-z][A-Z]', word)) > 2
            initial = re.fullmatch('[A-Z][a-z]+', word)
            kind = 'selection' if '..' in word or alternate or initial or lower >= 2 * upper else 'deletion'
            if kind not in out:
                out.append(kind)
    if not {'hidden', 'homophone'} & set(out) and len(re.findall(r'\{', re.sub(r'\{[^{}]*\{[^{}]*\}[^{}]*\}', '{}', note))) > 1:
        out.append('charade')
    return out


def _place(clue, definition):
    """(start, end) of the definition among the clue's words, or None if it isn't at an edge."""
    words = [t[1][0] for t in clue.tokens]
    want = norm(definition).replace(' ', '')
    for d in range(1, len(words) + 1):
        if ''.join(words[:d]) == want:
            return 0, d
        if ''.join(words[-d:]) == want:
            return len(words) - d, len(words)
    return None


def _engine_steps(clue, answer, place):
    """The engine's reading of the rest of the clue, once the definition is known."""
    n = len(clue.tokens)
    if not place or place == (0, n):
        return []
    found = Parser(clue).explain(*((place[1], n) if place[0] == 0 else (0, place[0])), answer)
    out = []
    if found:
        _steps(found[1], out)
    return out


def _ladder(clue, answer, definition, types, steps, blocks, last):
    out = []

    def add(title, text):
        out.append(dict(title=title, text=text))

    n = len(clue.tokens)
    place = _place(clue, definition) if definition else None
    whole = place == (0, n) or bool({'double definition', 'cryptic definition'} & set(types))
    if place and not whole:
        add('Where the definition is', 'At the start of the clue.' if place[0] == 0 else 'At the end of the clue.')
    if types:
        many = [TYPES[t] for t in types]
        add('Type of clue', f'It uses {many[0]}.' if len(many) == 1 else 'It combines:\n' + '\n'.join('• ' + m for m in many))
    if place and not whole:
        add('The definition', f'“{definition}”')
    signals = [(s['op'], s['note'].split(':')[0]) for s in steps if s['op'] in types and s['note']]
    if signals:
        add('The signal', '\n'.join(f'“{word}” signals the {"hidden word" if op == "hidden" else op}.' for op, word in dict.fromkeys(signals)))
    fodder = next((s for s in steps if s['op'] in ('anagram', 'hidden') and s['op'] in types), None)
    known = [s for s in steps if s['out'] in blocks and s['out'].lower() != answer and s['op'] in ('synonym', 'abbreviation')]
    spare = [b for b in blocks if b.lower() != answer and len(b) < len(answer)]
    if fodder:
        verb = 'Rearrange the letters of' if fodder['op'] == 'anagram' else 'Look inside'
        add('A building block', f'{verb} “{fodder["clue"]}”.')
    elif known:
        s = max(known, key=lambda s: len(s['out']))
        add('A building block', f'“{s["clue"]}” gives {s["out"]}.')
    elif spare and 'double definition' not in types:
        add('A building block', f'One of the pieces is {max(spare, key=len)}.')
    if len(out) < 2:                 # never go straight to the answer when little is known
        add('The first letter', f'It starts with {answer[0].upper()}. There is no reliable explanation for this clue yet.'
            if not out else f'It starts with {answer[0].upper()}.')
    out.append(dict(title='The answer', **last))
    return out


def hints(text, lengths, answer=''):
    """{'steps': [{'title', 'text'}], 'source', 'types'}; the last step is the answer."""
    clue = parse_clue(text, lengths)
    if not clue.tokens:
        raise ValueError('Add the clue first')
    guessed = not answer
    if guessed:
        best = solve(clue, top=1)
        if not best or best[0].confidence < .6:
            raise ValueError('This puzzle has no stored solution, and the solver is not sure enough of this clue to give hints')
        answer = best[0].answer
    if len(answer) != clue.length:
        raise ValueError('The stored answer does not match the length given')
    row = notes().get((norm(clue.text), answer))
    if row:
        note = re.sub(r'\s*-?\s*\(?See comments.*$', '', row['annotation'], flags=re.I).strip()
        definition = re.sub(r'\s*/\s*', ' ', row['definition'])
        types = wordplay_types(note, clue.text)
        steps = _engine_steps(clue, answer, _place(clue, definition)) if definition else []
        last = dict(text=answer.upper(), note=note)
        return dict(steps=_ladder(clue, answer, definition, types, steps, pieces(note), last), types=types, source='blog')
    s = explain(clue, answer)
    steps = s.steps() if s.wordplay and not s.unexplained else []
    types = list(dict.fromkeys(x['op'] for x in steps if x['op'] in TYPES))
    if s.kind == 'double definition':
        types = [s.kind]
    definition = s.definition if s.definition_strength >= .5 else ''
    last = dict(text=answer.upper(), note='')
    return dict(steps=_ladder(clue, answer, definition, types, steps, [x['out'] for x in steps], last), types=types,
                source='guess' if guessed else 'solver')
