# Tasks and the reading test

The checker measures the look and `check_facts.py` whether a fact is there. Neither notices that a reader cannot use the deck: a graph on one slide and its program on the next pass both. Only doing the task shows it.

## Before building: the table 主題與任務

One row per topic in the OUTLINE.

- **What the audience can do afterwards** is an action with a result someone can check: "given a new precedence graph, write the wait and signal of every process". Not "understands semaphores".
- **What must be seen together** lists what the eye goes back and forth between while doing it: the graph, the names on its edges, the program. All of it is on one slide. When it does not fit, shorten it; split only where the reader no longer needs the first part.

Signs in the OUTLINE that a slide is cut in the wrong place: two neighbouring rows about the same object (「X」 and 「X 的程式」); a row that only makes sense with the one before it; calls or symbols listed with no row that uses them in a whole program.

## After building: the reading test

1. Take a screenshot of every slide at its last click (`--shots`), and at every click of the slides that play a mechanism.
2. Write one exercise per topic from the table, with other data than the slide shows, and keep the answers to yourself.
3. Start one or two agents that have not seen the deck. Give each half of the topics, the paths of the screenshots and the prompt below. Never give them the sources, the NOTES, the OUTLINE or your suspicions.
4. Compare the answers with yours. Check every reported gap on the slide before changing anything: a reader also misreads.
5. Fix by bringing together what was apart, then by adding the missing line. A note in the script does not count. Repeat the exercises that failed, with a new reader.

```
You are a student who knows <what the BRIEF says the audience knows> and nothing else about <subject>.
Read only these screenshots, in order: <paths>. Open no other file and do not search.
Answer from the slides, not from what you already know: name the slide each step of an answer comes from.
When you use knowledge that no slide shows, say so; that is a gap.

Tasks:
1. <task>

For each task report: your answer; done, partly or not done; the slides you needed, and whether you had to go
back and forth between them; what was missing, unclear or contradictory, with the slide number.
```

A task counts as done when the answer is right, every step comes from a slide, and the reader did not have to go back and forth between slides for it.
