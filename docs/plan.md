# The plan

Written on 24 December 2026. The evidence behind it is in [findings.md](findings.md).

## Goals, in order

1. **Learn to solve.** Become good at The Hindu's cryptic crossword by hand, with the app and Claude as coaches.
2. **Improve the solver.** Let Claude lead on clues, and use crossing letters and code to check it.
3. **Build a setter, alongside the solver.** Help a person write clues that are fair and enjoyable.

Learning comes first because it feeds the other two. You can't judge a clue, or a solver's explanation, until you can solve.

## 1. Learn to solve

**Now, with what exists:** play the puzzles in `data/puzzles/` and work through clues with Claude. The coach gives hints before answers.

**Hint ladder.** Each step reveals a little more, so you do as much as possible yourself:

1. Which end of the clue the definition is at
2. The type of wordplay
3. The indicator word
4. One building block
5. The answer, with a full explanation

**To build in the app:**

- [x] Hint button that follows the ladder. The harvested notes already mark most definitions and explain the wordplay.
- [x] Save progress for each puzzle: answers, hints used and time spent. Kept in `data/progress/`, out of git.
- [ ] Add the wordplay type to that record.
- [ ] Practice by type, for example ten anagrams or ten containers.
- [ ] Weekly review of the types missed most often.

**Order of study:** anagrams and hidden words, then charades and abbreviations, containers, reversals, deletions, homophones, double and cryptic definitions, and finally combinations.

**Measure:** clues solved without hints per puzzle, week by week.

**Done when:** you regularly finish a Hindu puzzle without hints.

## 2. Improve the solver

- [ ] Whole-puzzle test: Opus answers every clue in at least four December puzzles, and the grid solver combines its confidence with ours. Compare the solver alone, Claude alone and both together.
- [ ] If it helps, add Claude to the app as an option. The key comes from `ANTHROPIC_API_KEY` and is never stored in the repository.
- [ ] Ask for wordplay as fixed steps and check the letters with the engine. Do this only if the remaining mistakes call for it.
- [ ] Lower the confidence of answers whose wordplay is only partly explained.
- [ ] Add a spoonerism rule.

The current solver stays as the free, private and offline option.

**Measure:** the tests in [findings.md](findings.md), on puzzles the solver has never learned from. Keep some aside, so we don't tune to the test.

**Not planned:** collecting more past clues to raise accuracy, because the last 33,000 made little difference.

## 3. Build a setter

The grid, autofill, wordplay ideas and letter checks already exist. Writing and judging clues is missing.

- [ ] Trial: 10 answers with 3 drafted clues each, rated by a person.
- [ ] Clue helper: choose an answer, pick a way to break it up, and get several drafts.
- [ ] Letter check: code confirms that the wordplay gives the answer.
- [ ] Solving check: a fresh Claude session tries the clue without seeing the answer.
- [ ] Record which drafts are kept, edited or rejected, and why. That becomes our definition of a good clue.

**What makes a clue good:** an exact definition, fair wordplay, no wasted words, and a surface that reads naturally while pointing the wrong way.

**Done when:** a complete puzzle with our own clues is good enough to give to another solver.

## Rules for all three

- Harvested clues and notes stay in `data/` and never reach the public repository.
- Collect only from sources that allow it, slowly.
- Test before and after every change, on the same unseen puzzles.
- Keep each trial small until it shows a result.
