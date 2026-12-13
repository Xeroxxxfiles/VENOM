1/5 You finish the post-mortem. Then you write it again as a runbook for the on-call team, again as a summary for your director, and again as a post so anyone else hears about it. Same facts, three drafts, and by the third the numbers have drifted.

2/5 The fix: write the facts once. Capture the finished report as a structured brief, the single source of truth, and generate every other format from it. Facts live in one file; how to write for each reader lives in another.

3/5 How it works: a JSON schema holds context, steps, constraints and every claim with its evidence. Each format (playbook, exec brief, launch thread) is a separate spec. One run renders all of them in parallel, then checks each against the brief.

4/5 Honest status: the pattern claims about 70% less documentation overhead. That is a target, not yet measured. What the checks do guarantee: no figure appears that is not in the brief, and no estimate is dressed up as a result.

5/5 Try it on your next post-mortem: extract its brief, review it, then render all three formats from it. Define the facts once; stop drafting the same material three times.
