# Cryptic crossword solver and setter

A web app for solving and setting cryptic crosswords, in `crossword/` (Python 3.11+). It is built on the word lists, indicators and test clues of [Robin Deits' original clue solver](https://github.com/rdeits/cryptics).

See [the plan](docs/plan.md) for where this is going, and [the findings](docs/findings.md) for test results and related research.

## Run it

	pip install -e .
	python -m crossword build-data    # once: downloads WordNet and CMUdict, about 30 seconds
	python -m crossword serve         # then open http://localhost:8080

Recommended: let it learn from past clues first, then build. Accuracy on unseen Hindu clues rises from about 1 in 4 right first time to more than 2 in 5.

	python tools/fetch_clues.py       # George Ho's dataset, 125 MB
	python tools/harvest_hindu.py --posts 1900    # The Hindu since May 2022, from a blog's public feed
	python -m crossword build-data

One clue from the command line:

	python -m crossword solve "Spin broken shingle (7) e......"

## What it does

**Solve.** Open a `.puz` or `.ipuz` file, or copy a printed puzzle by drawing the blocks and pasting the clues. For any clue, ask for answers with their wordplay explained, or have your own answer explained. "Solve whole grid" combines every clue with the crossing letters. Letters you typed are kept, in blue ink; the solver's are pencilled in grey, or orange italics when it is guessing.

**Learn.** Puzzles lists every puzzle in `data/puzzles/`. Each has its own address, such as `http://localhost:8080/#hindu-14982`, to bookmark. Hint reveals a clue one step at a time: where the definition is, the type of clue, the definition, the signal word, a building block, and finally the answer. Hints come from the harvested blog notes; without a note they are the solver's own reading, and say so. Progress, hints used and time spent are saved for each puzzle in `data/progress/`. The clock stops when the page is hidden or untouched for five minutes.

To write grid letters in a font of your own, save it as `data/hand.ttf`.

**Set.** Start from a symmetrical pattern or draw one, type the words you want, and autofill the rest. For each answer it offers definitions and wordplay ideas, and "Test this clue" shows whether the solver can crack your clue and how it reads it.

## How it works

| File | Role |
| --- | --- |
| `build_data.py` | compiles the word lists into `data/lexicon.pickle` |
| `lexicon.py` | meanings, indicators, abbreviations, homophones |
| `engine.py` | asks of each plausible answer: can these clue words produce these letters? |
| `gridsolve.py` | belief propagation between crossing answers, then local repair |
| `fill.py`, `setter.py` | autofill and wordplay ideas |
| `hints.py` | step-by-step hints from the blog's notes, checked against the engine |
| `progress.py` | the puzzle list and saved progress |
| `server.py`, `web/` | JSON API and interface; the server only listens on this computer |

`engine.solve(clue, suggestions=[...])` accepts extra answers from any source and checks them like its own.

## Tests

	python -m pytest tests          # quick
	python -m tests.benchmark       # accuracy on the clue files, about a minute
	python -m tests.solve_sample    # solves the sample puzzle from an empty grid

Scores with past clues learned:

| Clues, with no crossing letters | Right first time | In the top 25 |
| --- | --- | --- |
| The Hindu, 600 clues from October 2026 on, never learned from | 48% | 77% |
| Sample puzzle | 72% | 91% |

To repeat the Hindu test, run `python tools/harvest_hindu.py --posts 1900`, which keeps puzzles from `--split` (2026-10-01) on in `hindu_test.csv` and earlier ones in `hindu_dev.csv`. `build-data` learns only from `hindu_dev.csv`, and `tools/fit_weights.py` refits the ranking on it.

### Whole Hindu puzzles

`python tools/rebuild_grids.py` works out the grids of the harvested Hindu puzzles from their clue numbers and answers. It takes about 9 minutes for 1,900 posts, downloads nothing, and writes `.ipuz` files to `data/puzzles/`; use Open in the app to play them. On 8 puzzles from October 2026 on, never learned from, the solver got 188 of 226 answers (83%) from empty grids.

### Puzzles from a PDF

	python tools/import_pdf.py ~/Downloads/14983.pdf

This adds a printed Hindu crossword to the Puzzles list. If you also have the printed solution, add `--answers ~/Downloads/14983-soln.pdf`. It needs poppler (`brew install poppler`). The blog usually adds the answers later the same day; run `python tools/harvest_hindu.py --posts 1900` and then import the PDF again to add them, along with full hints. Progress on the puzzle is kept.

### Past clues and copyright

Everything the tools download stays in `data/`, which git ignores. The clue dataset is by [George Ho](https://cryptics.georgeho.org), under the Open Database License. The Hindu clues belong to the paper and its setters, and the annotations to [The Hindu Crossword Corner](https://thehinducrosswordcorner.blogspot.com), so keep them private.

To teach it more vocabulary, edit `indicators/extra` and `indicators/abbreviations_extra`. Run `build-data` again after changing abbreviations.

## Acknowledgements

This program uses the English bigrams corpus from [After the Deadline](http://blog.afterthedeadline.com/2010/07/20/after-the-deadline-bigram-corpus-our-gift-to-you/) licensed under the [Creative Commons Attribution 3.0 Unported License](http://creativecommons.org/licenses/by/3.0/). 

In addition, it uses the UK Advanced Cryptics Dictionary, Copyright (c) 2009 J Ross Beresford. For license information see `raw_data/UKACD.txt.`

Indicator word lists are from:
http://sutherland-studios.com.au/puzzles/anagram.php
http://www.crosswordunclued.com/2008/09/dictionary.html

## License

See `LICENSE`.
