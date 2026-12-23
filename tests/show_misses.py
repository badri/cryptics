"""Show the engine's best reading of each known answer: python -m tests.show_misses [set] [word...]"""
import sys, time
from concurrent.futures import ProcessPoolExecutor
from crossword.clue import parse_clue
from crossword.engine import explain
from crossword.lexicon import get_lexicon
from tests.benchmark import load

def f(r):
    t = time.time()
    s = explain(parse_clue(r[0]), r[1])
    return r, s, time.time() - t

if __name__ == '__main__':
    sets = load(); get_lexicon()
    rows = {a: (c, a) for n in sets for c, a in sets[n]}.values()
    if sys.argv[1:]: rows = [r for r in rows if r[1] in sys.argv[1:]]
    with ProcessPoolExecutor(4) as ex:
        for (c, a), s, t in ex.map(f, rows):
            if s.cost > 7 or t > 1 or sys.argv[1:]:
                print(f'{a} {s.cost:.1f} def="{s.definition}" {s.definition_strength:.2f} {s.kind} t={t:.1f} | {c}\n     ', '; '.join(f"{x['clue']}→{x['out']}({x['op']}{':' if x['note'] else ''}{x['note']})" for x in s.steps()), '| unexpl', s.unexplained)
