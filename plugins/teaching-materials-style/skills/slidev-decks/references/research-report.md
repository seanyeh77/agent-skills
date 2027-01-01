# Research and evaluation reports

For a deck that reports experiments to people who will question them. These are the problems reviewers and listeners kept finding in finished decks; no script finds them.

Create the deck with `new_deck.py --report`: its OUTLINE has three columns, checked by `--check`, for the conditions that differ from the default, what a result is compared with, and whether a cause was measured. In an OUTLINE without them, add them by hand.

## Order of the slides

1. The setup, on its own slide before any result: programs, scale (ranks, nodes, placement), versions, number of runs, what is compared with what.
2. One slide per change that was tried: the state before and after, the measured value, the prediction if there is one. One change, one number.
3. The table of all changes, last.

A slide about the method says only how it works. Measured numbers go on the result slides or in an appendix.

No slide uses the result of an experiment that a later slide introduces: move it, or introduce the experiment first.

## Conditions

- While writing the OUTLINE, list every environment variable and flag of the run scripts and ask of each: is it the default, and would another value change how the result reads? Those that would are on the setup slide and on each result slide they affect.
- A number holds only where it was measured, and the title says no more than that: the mean of a few calls with small messages is not the cost of "every call". Results from runs of another length, placement or version are not in one table without saying so.
- A part that uses an older version or definition says so on its section slide, not halfway through.
- A step order that looks wrong and a remark such as 「不影響結論」 are followed by the reason, on the slide.

## What a number shows

- Compare every hit rate with the simplest answer: 8 of 10 correct says little when always giving the same answer gets 7.
- 「10 種中有 9 種」 names the one that is left, on the same slide, and whether its cause is known.
- A count says how it was reached and what was left out: 「10 次，不含執行失敗的 2 次」. Two counts that happen to be equal but count different things (cases, runs) get different words.
- A grouping, baseline or threshold chosen after the results were seen is called that on the slide.
- A difference whose interval contains 0 (a ratio: contains 1) is 「看不出差別」, never 「不變」, 「相同」 or 「接近 0」.
- A range says of what: the medians of the runs, or the smallest to the largest single run.
- A cause is one of three, and the slide says which: measured, inferred, not examined. No related example that hints at a cause nobody checked.
- A negative result or a key number is on the slide itself, not only in one step of the note.

## Titles and names

- A title names what is compared and the direction: 「預設多 30 s，不綁核只多 10 s」, not 「不綁核只多 10 s」; 「分散執行變快，集中執行變慢」, not 「時間都會變」.
- It holds for every row of its table, not for the one that fits.
- One kind of time has one name in the whole deck, and one letter stands for one thing: with clusters A and B, the runs are "before" and "after".

## Reviews

- Have the evidence reviewed when the OUTLINE is written, not only at the end: a reviewer with the raw records and run scripts recomputes the numbers and checks the conditions above.
- Read the whole deck once for contradictions: the table of what was verified against the limits, the next steps against the open problems.
- A correction replaces, it does not add: before a condition goes into a note, take out or move the least important sentence of that note. After every round compare the speaking time and the number of `note` warnings with the round before: neither keeps growing.
- Then the reviews in `reading-test.md`.
