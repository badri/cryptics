"""Solve the sample puzzle from clues and an empty grid; compare with its solution."""
import sys, time
from pathlib import Path
from crossword.grid import from_puz
from crossword.gridsolve import GridSolver

def main():
    p = from_puz((Path(__file__).parent.parent / 'sample_puzzles/kegler_cryptic_1.puz').read_bytes())
    t = time.time()
    for u in GridSolver(p).run():
        if u['type'] != 'progress':
            truth = {s.id: ''.join(p.solution[k] for k in s.cells) for s in p.slots()}
            ok = sum(u['answers'].get(k, {}).get('answer') == v for k, v in truth.items())
            letters = [a == b for a, b in zip(u['cells'], p.solution) if b != '#']
            print(f"{time.time()-t:.0f}s {u['stage']}: {ok}/{len(truth)} answers, {sum(letters)}/{len(letters)} letters")
    for k, v in truth.items():
        a = u['answers'].get(k, {})
        if a.get('answer') != v:
            print('  ', k, v, a, p.clues[k]['text'])

if __name__ == '__main__':
    main()
