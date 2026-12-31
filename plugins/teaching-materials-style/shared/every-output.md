## Rules for every output

Throughout, "audience" means whoever reads or watches: students, reviewers, teammates, judges.

- Load the `writing-style` skill before writing. For Chinese, do its last step too: zh-tw-writing at the commit named there, and its `check_zh.py` on the finished text.
- Every figure has a recorded source: where it came from, when, under what conditions (test set version, sample count, per-class or overall). Do not state a condition the source does not show; ask instead. A chosen number (threshold, tolerance, pass range) needs its reason on record too: without one, leave it out and say the rule in words.
- Fill tables of results from the data files with a script, never by retyping.
- When results on one slide or table come from different versions of a method, program or rule set, say which version each comes from on that slide (title or note), for example "P and S2 under rules /4, S1 under /5".
- Commands, output and measured numbers shown in a document or slide come from an actual run, never invented: run the commands when possible, keep example output faithful to current versions, and keep the same object's IDs, sizes and names consistent everywhere it appears.
- Numbers made up for an example carry no label (no 「示意」, 「數字為舉例」), and no figure is titled 「示意圖」. Never present them as measured.
