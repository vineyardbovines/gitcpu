# Prior art and sources

Investigated 2026-10-07. These are relevant context, not a claim of an exhaustive
historical search or independent invention of Boolean algebra.

- **[legit — blinry, 2019](https://blinry.org/legit/)**, with
  [implementation](https://github.com/blinry/legit): an esoteric programming
  language defined by Git commit graphs, with instructions in commit messages
  and graph edges providing control flow. Its interpreter/compiler supplies
  instruction semantics. It is direct prior art for Git-as-computing-medium and
  `git log` as a program view. GitCPU instead uses built-in file merges to compute
  dual-rail circuit gates and commits to store execution checkpoints.
- **[Git's merge-file manual](https://git-scm.com/docs/git-merge-file)** describes
  the three-file primitive and conflict exit behavior. GitCPU uses its default
  clean-merge behavior on single-line Boolean inputs, without a custom driver
  or conflict-favoring option. The manual notes its relationship to RCS merge;
  this underlying merge idea predates Git.
- **[Git xdiff merge implementation](https://github.com/git/git/blob/v2.54.0/xdiff/xmerge.c)**
  and **[built-in merge-file command](https://github.com/git/git/blob/v2.54.0/builtin/merge-file.c)**
  are the implementation to audit for the actual operation. The project invokes
  stock Git rather than copying or modifying those routines.

Searches included “GitCPU”, “git CPU merge-file”, “git logic gates”, and
“git Turing-complete merge”. They located legit and conventional circuit tools;
this limited search did not establish whether someone previously built precisely
this single-line dual-rail merge CPU. **No world-first claim is made.** The
single-line OR/AND and dual-rail construction were supplied in the project brief,
then verified independently here.
