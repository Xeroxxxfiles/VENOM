# Turn a finished report into a playbook, an executive brief and a launch thread

Produce all three derivative documents from one reviewed source brief, in one run.

## When to use this

Use it after a technical report is finished, such as a post-mortem, a migration write-up or a design review, when engineers need the procedure, managers need a summary and the work should be announced. Do not use it to discover facts: the chain repeats what the report already says.

## Prerequisites

- A completed report as a text or Markdown file, for example `report.md`.
- Claude API access: run `ant auth login`, or set `ANTHROPIC_API_KEY`.
- `venom` installed from this repository.
- Time to review the brief yourself. Every output repeats it.

## Procedure

1. Confirm the report is final. Changes made after this point have to be carried into the brief by hand.
2. Extract the brief: `venom extract report.md -o brief.json`. The file follows `venom/source-brief.schema.json`.
3. Review `brief.json`. Correct any fact that is wrong. For each entry in `claims`, set `status` to `verified` only if `evidence` names where the figure comes from; otherwise leave it `unverified`.
4. Render every format: `venom render brief.json -o out/`. The playbook, executive brief and launch thread are generated in parallel from the same brief.
5. Read the command output. Each file is listed as `ok` or with the issues that remain after one automatic repair round.
6. Read every output. To change a fact, edit `brief.json` and render again; do not edit a figure in one output only.
7. After any manual edit to an output, re-check it: `venom lint brief.json out/`.
8. Publish.

## Verify

- After step 2: `brief.json` exists and `venom` printed the list of unverified claims.
- After step 4: `out/playbook.md`, `out/exec-brief.md` and `out/thread.md` exist, and the command exited with status 0.
- After step 7: `venom lint` reports 0 issues.
- Every figure in the outputs appears in `brief.json`, and every unverified figure is described as a target or as not yet measured.

## If it goes wrong

- **A fact is wrong in every output.** The brief is wrong. Fix it in `brief.json` and render again.
- **`venom render` exits non-zero.** An output still fails a check after the repair round. Read the listed issues, then fix the brief or edit the output and run `venom lint brief.json out/`.
- **The 70% figure appears as a result.** It has not been measured. It may only appear as a target. Re-render, or edit the sentence so it says so.
- **Tone or judgement is off.** The checks cover structure and figures, not tone. Edit the output by hand before publishing.
- **Anything else.** Stop and escalate to the report author before publishing.
