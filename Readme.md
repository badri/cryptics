# Cryptic crossword solver and setter

A web app for solving and setting cryptic crosswords, in `crossword/` (Python 3.11+). It is built on the word lists, indicators and test clues of Robin Deits' original clue solver, which is still here, unchanged, in `pycryptics/`.

## Run it

	pip install -e .
	python -m crossword build-data    # once: downloads WordNet and CMUdict, about 30 seconds
	python -m crossword serve         # then open http://localhost:8080

Recommended: let it learn from past clues first, then build. Accuracy on unseen Hindu clues rises from about 1 in 4 right first time to more than 2 in 5.

	python tools/fetch_clues.py       # George Ho's dataset, 125 MB
	python tools/harvest_hindu.py     # a year of The Hindu, from a blog's public feed
	python -m crossword build-data

One clue from the command line:

	python -m crossword solve "Spin broken shingle (7) e......"

## What it does

**Solve.** Open a `.puz` or `.ipuz` file, or copy a printed puzzle by drawing the blocks and pasting the clues. For any clue, ask for answers with their wordplay explained, or have your own answer explained. "Solve whole grid" combines every clue with the crossing letters. Letters you typed are kept; the solver's are pencilled in blue, or orange italics when it is guessing.

**Set.** Start from a symmetrical pattern or draw one, type the words you want, and autofill the rest. For each answer it offers definitions and wordplay ideas, and "Test this clue" shows whether the solver can crack your clue and how it reads it.

## How it works

| File | Role |
| --- | --- |
| `build_data.py` | compiles the word lists into `data/lexicon.pickle` |
| `lexicon.py` | meanings, indicators, abbreviations, homophones |
| `engine.py` | asks of each plausible answer: can these clue words produce these letters? |
| `gridsolve.py` | belief propagation between crossing answers, then local repair |
| `fill.py`, `setter.py` | autofill and wordplay ideas |
| `server.py`, `web/` | JSON API and interface; the server only listens on this computer |

`engine.solve(clue, suggestions=[...])` accepts extra answers from any source and checks them like its own.

## Tests

	python -m pytest tests          # quick
	python -m tests.benchmark       # accuracy on the clue files, about a minute
	python -m tests.solve_sample    # solves the sample puzzle from an empty grid

Scores with past clues learned:

| Clues, with no crossing letters | Right first time | In the top 25 |
| --- | --- | --- |
| The Hindu, 200 clues from October 2026 on, never learned from | 43% | 73% |
| Sample puzzle | 72% | 91% |

To repeat the Hindu test, run `python tools/harvest_hindu.py`, which keeps puzzles from `--split` (2026-10-01) on in `hindu_test.csv` and earlier ones in `hindu_dev.csv`. `build-data` learns only from `hindu_dev.csv`, and `tools/fit_weights.py` refits the ranking on it.

### Past clues and copyright

Everything the tools download stays in `data/`, which git ignores. The clue dataset is by [George Ho](https://cryptics.georgeho.org), under the Open Database License. The Hindu clues belong to the paper and its setters, and the annotations to [The Hindu Crossword Corner](https://thehinducrosswordcorner.blogspot.com), so keep them private.

To teach it more vocabulary, edit `indicators/extra` and `indicators/abbreviations_extra`. Run `build-data` again after changing abbreviations.

---

# The original solver (Python 2.7)

# Introduction
This is a general cryptic crossword clue solver, written in Python

[![Build Status](https://travis-ci.org/rdeits/cryptics.svg?branch=master)](https://travis-ci.org/rdeits/cryptics)

# Required python packages:
	
(see `requirements.txt`)
The easiest way to install the correct version of all the required packages is:

Optionally, create a new virtual environment so that your system python isn't affected:

	pip install virtualenv
	virtualenv env
	source env/bin/activate

Install all required python packages:

	pip install -r requirements.txt

# Other requirements:

	python (tested with 2.7)
	rake

# Installation:

Clone this repository somewhere convenient, then `cd` to the folder containing this file. 

Run this command to download the python NLTK Wordnet corpus from [http://nltk.org/data.html](http://nltk.org/data.html):

	rake download
	
Generate the n-grams and synonyms datasets by running

	rake data

in the main cryptics folder (this will take a few minutes to finish). 

# Usage:

Web interface: http://localhost:8080/

	rake server

Test cases (requires the python nose package):

	rake test

## Clue format:

For each clue, you _must_ give the number of letters in the answer, and you _may_ give a letter pattern for the answer to follow, where a '.' represents an unknown letter (ignoring spaces). For example:

Clue:

	Initially babies are naked (4)

Answer:

	BARE

Clue: 

	Lees horse galloping to dangerous_coasts (3,6) l.....r..

Answer: 

	LEE_SHORES

You can give the solver a hint that a set of words form a phrase (and need not be treated separately) by combining them with an underscore (as in 'dangerous_coasts' above). 

## Output format: 

The output is given both as a hierarchical representation of the clue structure and as a natural-language description:

	100%: (top (sub (sub_ "initially") (lit "babies") -> B) (lit "are") (d "naked") -> BARE) 
	'initially' means to take a substring of 'babies' to get B. 
	'naked' is the definition. 
	Combine 'b' and 'are' to get BARE. 
	BARE matches 'naked' with confidence score 100%. 

and

	90%: (top (lit "lees") (ana (lit "horse") (ana_ "galloping") -> HORES) (d "to_dangerous_coasts") -> LEE_SHORES) 
	'galloping' means to anagram 'horse' to get HORES. 
	'to_dangerous_coasts' is the definition. 
	Combine 'lees' and 'hores' to get LEE_SHORES. 
	LEE_SHORES matches 'to_dangerous_coasts' with confidence score 90%. 

# Interacting with the solver

Here's a demo of more ways you can play with the solver interactively: [cryptic_demo.ipynb](http://nbviewer.ipython.org/github/rdeits/cryptics/blob/master/cryptic_demo.ipynb)

# More Information

To learn more about how the solver works, see this blog post: [http://blog.robindeits.com/2013/02/11/a-cryptic-crossword-clue-solver/](http://blog.robindeits.com/2013/02/11/a-cryptic-crossword-clue-solver/).


# Acknowledgements

This program uses the English bigrams corpus from [After the Deadline](http://blog.afterthedeadline.com/2010/07/20/after-the-deadline-bigram-corpus-our-gift-to-you/) licensed under the [Creative Commons Attribution 3.0 Unported License](http://creativecommons.org/licenses/by/3.0/). 

In addition, it uses the UK Advanced Cryptics Dictionary, Copyright (c) 2009 J Ross Beresford. For license information see `raw_data/UKACD.txt.`

Indicator word lists are from:
http://sutherland-studios.com.au/puzzles/anagram.php
http://www.crosswordunclued.com/2008/09/dictionary.html

# License

See LICENSE.txt

