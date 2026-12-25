import json
import re
from pathlib import Path

import pytest

from crossword.clue import parse_clue, tokenize
from crossword.engine import explain, solve
from crossword.fill import fill, options
from crossword.grid import Puzzle, check, from_ipuz, from_puz, template, to_ipuz, to_puz
from crossword.lexicon import get_lexicon
from crossword.setter import ideas

SAMPLE = Path(__file__).parent.parent / 'sample_puzzles' / 'kegler_cryptic_1.puz'


def sample():
    return from_puz(SAMPLE.read_bytes())


def test_parse_clue():
    c = parse_clue("Be aware of nerd's flip-flop (4) k...")
    assert c.lengths == (4,) and c.pattern == 'k...'
    assert tokenize("nerd's flip-flop") == [("nerd's", ['nerds', 'nerd']), ('flip', ['flip']), ('flop', ['flop'])]
    assert parse_clue('TV genre host walks out (4,5)').lengths == (4, 5)
    with pytest.raises(ValueError):
        parse_clue('No length here')
    with pytest.raises(ValueError):
        parse_clue('Bad pattern (4) k..')


@pytest.mark.parametrize('text, answer, op', [
    ('Spin broken shingle (7)', 'english', 'anagram'),
    ('Underwriter primarily sent lire abroad, not laundered (9)', 'unsterile', 'anagram'),
    ('Line around a shopping center is constricting (9)', 'strapping', 'container'),
    ("Be aware of nerd's flip-flop (4)", 'know', 'reversal'),
    ('Partially misconstrue fulminations; sorry (6)', 'rueful', 'hidden'),
    ('Initially babies are naked (4)', 'bare', 'initials'),
    ('Sink graduate with sin (5)', 'basin', 'abbreviation'),
    ("Traveler's stray mistake heard (8)", 'wayfarer', None),
])
def test_explains(text, answer, op):
    s = explain(parse_clue(text), answer)
    ops = {x['op'] for x in s.steps()}
    if op:
        assert op in ops and not s.unexplained


@pytest.mark.parametrize('text, answer', [
    ('Spin broken shingle (7)', 'english'), ('Canoe wrecked in large sea (5)', 'ocean'),
    ('Male done mixing drink (8)', 'lemonade'), ('Virginia allows hoboes (8)', 'vagrants'),
    ('Excitedly print Camus document (10)', 'manuscript'),
])
def test_solves_first_time(text, answer):
    assert solve(parse_clue(text))[0].answer == answer


def test_pattern_and_suggestions():
    found = solve(parse_clue('Desire bawdy slut (4) l...'))
    assert all(s.answer[0] == 'l' for s in found) and found[0].answer == 'lust'
    odd = solve(parse_clue('Desire bawdy slut (4)'), top=0, suggestions=['Zzzq', 'too long'])
    assert 'zzzq' in {s.answer for s in odd}


def test_numbering_and_round_trips():
    p = sample()
    assert len(p.slots()) == 32 and p.clues['1A']['enum'] == '5,5' and not check(p)
    assert p.clues['1A']['text'].startswith('“Eternal Flame”')
    p.cells = list(p.solution)
    for q in (from_puz(to_puz(p)), from_ipuz(json.loads(json.dumps(to_ipuz(p))))):
        assert q.solution == p.solution
        assert {k: v['text'] for k, v in q.clues.items()} == {k: v['text'] for k, v in p.clues.items()} or q.clues['1A']['text'].startswith('"Eternal')


def test_saving_midway_keeps_solution_and_progress():
    p = sample()
    p.cells[0] = 'q'
    q = from_ipuz(json.loads(json.dumps(to_ipuz(Puzzle.from_dict(p.to_dict())))))
    assert q.cells == p.cells and q.solution == p.solution
    assert from_puz(to_puz(p)).solution == p.solution
    p.solution = None
    assert from_ipuz(to_ipuz(p)).solution is None


def test_check_reports_problems():
    p = Puzzle(5, 5, [''] * 5 + ['#'] * 5 + [''] * 15)
    text = ' '.join(i['text'] for i in check(p))
    assert 'cut off' in text and 'symmetrical' in text


@pytest.mark.parametrize('size', [9, 11, 13, 15, 17, 21])
def test_templates_can_be_filled(size):
    p = template(size, seed=3)
    assert '#' in p.cells and not check(p)
    cells, message = fill(p, .45, seed=1)
    assert cells, message
    p.cells = cells
    assert not check(p)
    lex = get_lexicon()
    assert all(lex.in_dictionary(p.pattern(s)) for s in p.slots())


def test_fill_keeps_typed_letters():
    p = sample()
    for k, ch in zip(p.slots()[0].cells, 'manuscript'):
        p.cells[k] = ch
    cells, _ = fill(p, .5, seed=1)
    assert ''.join(cells[:10]) == 'manuscript'
    assert options(sample(), '1A')


def test_ideas_use_the_right_letters():
    d = ideas('manuscript')
    for dev in d['devices']:
        for i in dev['items']:
            if dev['name'] in ('Anagram', 'Charade'):
                assert sorted(re.sub('[^A-Z]', '', i['text'])) == sorted('MANUSCRIPT')


def test_bad_puzzles_rejected():
    with pytest.raises(ValueError):
        Puzzle.from_dict(dict(width=3, height=3, cells=['a']))


def test_rebuilds_a_grid_from_numbered_answers():
    from tools.rebuild_grids import fit, rebuild
    p = sample()
    words = {s.id: ''.join(p.solution[k] for k in s.cells) for s in p.slots()}
    assert fit(words, p.cells) == p.solution
    assert not fit({**words, '1A': 'x' * 10}, p.cells)
    grids, finished = rebuild(words)
    assert not finished or p.solution in grids


def test_reads_answers_added_later():
    from tools.harvest_hindu import late_answer
    assert late_answer('?L?A? (Addendum - CLEAR {C}{LEAR})', 5)[0] == 'CLEAR'
    assert late_answer('?L?A? (Addendum - BREAD)', 5) is None


def test_hints_give_the_answer_last(monkeypatch):
    from crossword import hints
    monkeypatch.setattr(hints, 'notes', lambda: {})
    d = hints.hints('Spin broken shingle', (7,), 'english')
    assert d['source'] == 'solver' and d['types'] == ['anagram']
    assert d['steps'][0]['text'] == 'At the start of the clue.' and d['steps'][-1]['text'] == 'ENGLISH'
    assert not any('english' in s['text'].lower() for s in d['steps'][:-1])


@pytest.mark.parametrize('note, types', [
    ('*', ['anagram']), ('[T]', ['hidden']), ('[DD]', ['double definition']), ('{FRE{SAME<=}ON}', ['container', 'reversal']),
    ('{CHA}{Gin}{ALL}', ['selection', 'charade']), ('yEGGS', ['deletion']), ('{A} in {BC}', ['container', 'charade']),
])
def test_reads_blog_notes(note, types):
    from crossword.hints import pieces, wordplay_types
    assert wordplay_types(note) == types
    assert pieces('{FRE{SAME<=}ON}') == ['SAME', 'FREON']


def test_progress_is_kept_and_never_overwritten_by_a_stale_tab(monkeypatch, tmp_path):
    from crossword import progress
    monkeypatch.setattr(progress, 'SAVED', tmp_path)
    state = dict(id='hindu-1', touched=5, cells=['a'])
    assert not progress.save(state, 'one', None)['conflict'] and progress.load('hindu-1')['cells'] == ['a']
    assert not progress.save(dict(state, touched=6), 'one', None)['conflict']
    assert progress.save(dict(state, touched=9), 'two', 5)['conflict'] and progress.load('hindu-1')['touched'] == 6
    assert not progress.save(dict(state, touched=9), 'two', 6)['conflict']
    with pytest.raises(ValueError):
        progress.load('../../etc/passwd')


def test_matches_printed_clues_whatever_their_order():
    from tools.import_pdf import clues, match
    p = Puzzle(3, 3, ['', '', '', '', '#', '#', '', '', ''])
    text = '1\u200d 2\u200d\nDOWN\n1 Second clue\nhere (3)\nACROSS\n2 Third (3)\n1 First (3)\n'
    assert clues(text) == [(1, 'Second clue here (3)'), (2, 'Third (3)'), (1, 'First (3)')]
    assert match(clues(text), p.slots()).keys() == {'1A', '1D', '2A'}
    assert match([(1, 'Only one (3)')], p.slots()) is None


def test_late_answers_reach_a_started_puzzle(monkeypatch, tmp_path):
    from crossword import progress
    monkeypatch.setattr(progress, 'SAVED', tmp_path / 's')
    monkeypatch.setattr(progress, 'LIBRARY', tmp_path)
    p = sample()
    (tmp_path / 'hindu-1.ipuz').write_text(json.dumps(to_ipuz(p)), 'utf-8')
    progress.save(dict(p.to_dict(), id='hindu-1', solution=None, touched=1), 'one', None)
    assert progress.load('hindu-1')['solution'] == p.solution


def test_first_hint_is_never_the_answer(monkeypatch):
    from crossword import hints
    monkeypatch.setattr(hints, 'notes', lambda: {})
    d = hints.hints('Purple table sings quietly', (5,), 'zebra')
    assert [s['title'] for s in d['steps']][-2:] == ['The first letter', 'The answer']
