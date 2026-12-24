# Guide for coding agents

A cryptic crossword solver and setter. The user mostly solves The Hindu's crosswords, so accuracy on Hindu clues matters most.

Read `docs/plan.md` for the goals and their order, and `docs/findings.md` before proposing solver changes.

## Where things are

- `crossword/`: the current app (Python 3.11+). **Work here.** The Readme has a table of what each file does.
- `crossword/web/`: the interface, in plain JavaScript with no build step.
- `tools/`: downloads past clues and fits the ranking weights.
- `tests/`: unit tests and accuracy benchmarks.
- `indicators/`, `raw_data/`, `clues/`, `sample_puzzles/`: inputs that the app and its tests read. Don't move them.

## Set up

	pip install -e '.[test]'
	python tools/fetch_clues.py       # recommended: 125 MB of past clues
	python tools/harvest_hindu.py --posts 1900    # recommended: Hindu clues since May 2022
	python -m crossword build-data    # required: writes data/lexicon.pickle
	python -m crossword serve         # http://localhost:8080

Everything runs without the two downloads, but noticeably less accurately. Check which build you have before comparing scores: `build-data` prints how many past definitions it used.

Run `build-data` again after changing `build_data.py`, `raw_data/`, `indicators/abbreviations_extra` or anything in `data/harvest/`. `indicators/extra` is read at start-up.

## Check your work

	python -m pytest tests            # seconds; needs data/lexicon.pickle
	python -m tests.benchmark         # accuracy on the clue files, about a minute
	python -m tests.solve_sample      # whole sample grid, about 20 seconds
	python -m tests.benchmark --csv data/harvest/hindu_test.csv --sample 200    # about 2 minutes

After changing the engine, ranking, lexicon or grid solver, run all four and report the scores before and after. With 200 clues, a difference of a few points can be chance. Scores at the time of writing, with past clues learned: Hindu 48% right first time and 77% in the top 25 on 600 clues (43% and 73% on the 200-clue sample above, before the older clues were added); sample grid 32 of 32 answers.

After changing the interface, try it in a browser at desktop and phone widths.

## Rules

- **Never learn from or tune on `hindu_test.csv`.** It exists only for scoring. Use `hindu_dev.csv` to study mistakes and fit weights.
- **Never commit anything from `data/`**, or paste harvested clues or annotations into code, tests or docs. They belong to the paper, its setters and the bloggers. Write your own clues for tests.
- Be gentle with the sites the tools read: keep the delay and the page cache in `harvest_hindu.py`, and don't bulk-download from cryptics.georgeho.org.
- Keep dependencies few: `numpy` and `puzpy` at run time, and the standard library for the server.
- The server has no login. Keep it listening on this computer only.

## How the engine thinks

- It works backwards from answers: for each plausible answer, `Parser.explain(i, j, letters)` asks whether clue words `i` to `j` can produce those letters. It does not generate answers from wordplay.
- Costs behave like negative log probabilities. Lower is better, and they add up.
- `WEIGHTS` in `engine.py` pairs with `features()` in order. If you change `features()`, refit with `python tools/fit_weights.py` (about 5 minutes). Delete `data/lexicon_tune.pickle` first, or it reuses an old build.
- `UNSEEN` and `TEMPERATURE` in `gridsolve.py` depend on the scale of those costs, so recheck the sample grid after refitting.
- `WORK_LIMIT` caps the time spent on one clue. Raising it makes long clues much slower.
- `engine.solve(clue, suggestions=[...])` checks answers from any outside source, such as a language model, against the wordplay.

## Known gaps

- About a quarter of unseen Hindu clues don't have the answer in the top 25. Unknown definitions have been the main cause.
- Whole Hindu grids: 83% of answers right on 8 unseen puzzles from `data/puzzles/`. Only about half of the harvested puzzles can be rebuilt.
- `harvest_hindu.py` never refreshes its cached pages, so a second run finds no new puzzles. A run without `--posts 1900` drops the older clues from training.
- Clues that refer to other clues, spoonerisms and purely cryptic definitions are weak.
- Without the downloaded clues, the sample grid reaches only 26 of 32 answers.
