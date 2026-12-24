# Findings

What we have measured and read so far, as of 24 December 2026. The plan that follows from it is in [plan.md](plan.md).

## In short

- Our solver is a good helper, but it can't be relied on to finish a Hindu puzzle alone.
- Its main weakness is recognising definitions. More past clues barely help.
- Claude Opus 5.6 is far better at single clues than our solver.
- Strong AI systems now solve cryptics at championship level. Setting a good one is still an open problem.

## How good our solver is

All of these puzzles are from October 2026 on, and the solver never learned from them.

| Test | Result |
| --- | --- |
| 600 single clues, no crossing letters: right first time | 48.5% |
| Right answer in its top 5 | 62.7% |
| Right answer in its top 25 | 77.5% |
| 8 whole puzzles from empty grids | 188 of 226 answers (83%) |
| Range across those puzzles | 15 of 28 up to 24 of 24 |

- An earlier sample of 200 clues gave 43% right first time. The larger sample is the better figure.
- On whole grids, answers it rated at 90% or higher were nearly always right: 162 of 165 before the older clues were added.
- The whole-puzzle figure may be flattering. Puzzles with "See 1 Across" clues are mostly missing from the set, and those are hard for the solver.

### Why it fails

We went through its weakest puzzle, number 14916, clue by clue. It got 13 of 28 answers wrong, and all 13 were in its word list.

- It never considered 9 of the 13 when given the clue alone. It didn't know, for example, that "admit defeat" can mean YIELD.
- Given the right answer for those 9, it still couldn't explain 8 of them. Suggesting more answers is not enough on its own.
- Two wrong answers had about 90% confidence, which spoiled the crossing answers.
- It has no rule for spoonerisms.

## More past clues barely help

We added 1,500 older blog posts, taking the Hindu clues from 8,820 to 41,659, and repeated the same tests.

| Test | Before | After |
| --- | --- | --- |
| Right first time (600 clues) | 47.7% | 48.5% |
| In the top 25 | 76.2% | 77.5% |
| 8 whole puzzles | 188 of 226 | 188 of 226 |

The first gain could be chance: 9 clues became right and 4 became wrong. The solver had already learned about 480,000 definitions, so 30,000 more changed little.

The older posts are still useful as puzzles to play: 727 whole puzzles could be rebuilt from them.

## Claude against our solver

We gave 40 clues to each model through Claude Code. Each batch of 10 ran in a fresh session with no web access, files or crossing letters.

| Right first time | Our solver | Sonnet 5.6 | Opus 5.6 |
| --- | --- | --- | --- |
| 20 random clues from 10 to 23 December 2026 | 9 | 15 | 18 |
| 13 answers our solver got wrong in puzzle 14916 | 0 | 9 | 11 |
| 7 answers it got right in that puzzle | 3 | 5 | 6 |
| All 40 | 12 | 29 | 35 |

- **Opus knew when it was right.** All 34 answers it rated at 80% or higher were correct. For Sonnet it was 28 of 31.
- **Plain suggestions don't work.** Passing Claude's answers to `engine.solve(suggestions=...)` left the solver at 12 of 40, because it ranks answers it can't explain too low. Claude's confidence has to count as evidence.
- **Limits:** 40 clues is a small sample, and 13 of them were chosen for being hard for our solver. The December row is the fairest comparison. Those puzzles appeared after the model's training data ends, but 14916 may not have.

## Literature

Accuracy figures come from different clue sets and test splits, so don't compare them directly with each other or with ours.

### Solving

- **Cryptonite**, Efrat and others, EMNLP 2021. [Paper](https://aclanthology.org/2021.emnlp-main.344/). 523,000 clues from The Times and The Telegraph. A tuned T5-Large model got 7.6%, about the same as the rule-based solver. It keeps each answer in only one of the training and test sets, which matters for a fair score.
- **Language Models are Crossword Solvers**, Saha and others, NAACL 2025. [Paper](https://arxiv.org/abs/2406.09043). Uses crossing letters to correct a language model's answers. It solved 93% of New York Times grids, which are not cryptic, and improved on earlier cryptic results by a factor of 2 to 3.
- **What Makes Cryptic Crosswords Challenging for LLMs?**, Sadallah and others, COLING 2025. [Paper](https://arxiv.org/abs/2412.09012). Studies where the models of the time fail. It cites 99% accuracy for expert humans and 74% for amateurs.
- **A Reasoning-Based Approach to Cryptic Crossword Clue Solving**, Andrews and Witteveen, ICML 2025. [Paper](https://arxiv.org/abs/2506.04824), [code](https://github.com/mdda/cryptic-crossword-reasoning-verifier). See below.
- **Darmok**, Sid Chatterjee, 2026. [Guardian article](https://www.theguardian.com/puzzles/crossword-blog/2026/oct/20/could-this-be-a-deep-blue-moment-for-the-cryptic-crossword). Solved the final puzzle of the Times championship about three minutes faster than the human winner. It mainly uses Gemini 3.1 Pro and Claude Fable 5, with two GPT models joining when needed. Waiting until every clue had been tried before entering answers was one of the improvements.
- **Robin Deits' solver**. [Write-up](http://blog.robindeits.com/2013/02/11/a-cryptic-crossword-clue-solver/), [code](https://github.com/rdeits/cryptics). The project this one grew from.

### The reasoning verifier in more detail

One model suggests 20 answers, a second writes the wordplay, and a third turns each explanation into a short Python program. Code runs the program and sends failures back for a rewrite. If nothing passes, the most frequent suggestion wins.

| Method, on Times and Telegraph clues | Right first time |
| --- | --- |
| GPT-4o alone | 27.6% |
| Most frequent of 20 suggestions | 25.5% |
| Full method with checking | 32.5% |

What we take from it:

- Ask for the wordplay as fixed steps, and check the letters with code. Our engine can already do most of that checking.
- For uncertain clues, ask several times and see which answer keeps coming up.
- Let a failed check lower confidence without rejecting the answer. On their easier clues, the full method scored below simple voting (46.7% against 55.3%).

### Setting

- **ENIGMA**, David Hardcastle, Birkbeck, 2000s. [Project page](https://dwhardcastle.wordpress.com/enigma/), [description](https://www.crosswordunclued.com/2012/02/). Generated cryptic clues for any word, long before large language models.
- Darmok's creator calls setting a much bigger challenge than solving, because a clue must read smoothly both as normal English and as cryptic instructions.
