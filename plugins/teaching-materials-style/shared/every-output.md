## Rules for every output

Throughout, "audience" means whoever reads or watches: students, reviewers, teammates, judges.

- Load the `writing-style` skill before writing. For Chinese, do its last step too: zh-tw-writing at the commit named there, and its `check_zh.py` on the finished text.
- Every figure (accuracy, counts, sizes) has a recorded source: where it came from, when, and under what conditions (test set version, sample count, per-class or overall). Do not state a condition the source does not show (for example "all measured on unseen data"); ask instead.
- Fill tables of results from the data files with a script (print every number from the JSON or CSV, then copy), not by retyping from memory or from another report.
- When results on one slide or table come from different versions of a method, program or rule set, say which version each comes from on that slide (title or note), for example "P and S2 under rules /4, S1 under /5".
- Commands, output and measured numbers shown in a document or slide come from an actual run, never invented: run the commands when possible, keep example output faithful to current versions, and keep the same object's IDs, sizes and names consistent everywhere it appears.
- Invented numbers that could be read as measurements (times, sizes, rates) carry 示意 in the caption row, unless the user says the audience knows. Structure diagrams and plain labels such as block numbers do not.
