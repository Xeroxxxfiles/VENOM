+++
id = "playbook"
title = "Operator Playbook"
audience = "operators"
default_persona = "Engineers who will run this procedure, possibly for the first time, possibly under time pressure, without having read the source report."
filename = "playbook.md"
kind = "markdown"
effort = "high"
required_headings = ["## When to use this", "## Prerequisites", "## Procedure", "## Verify", "## If it goes wrong"]
max_words = 900
+++
Write a playbook an engineer can follow from top to bottom without opening the source report.

- Open with a level-1 heading that names the procedure, then one sentence on what it achieves.
- Use the required level-2 headings, in order, spelled exactly as given. Add no other level-2 headings.
- Prerequisites: access, tools and inputs the operator needs before step 1, taken from the brief's procedure and constraints.
- Procedure: a numbered list, one action per step, imperative mood. Keep the brief's step order. Put commands, file names and settings in code formatting exactly as the brief gives them.
- Verify: how the operator can tell each stage worked.
- If it goes wrong: built from the brief's risks and constraints only. When the brief names no remedy for a risk, say to stop and escalate rather than inventing a fix.
- No ROI, no persuasion, no adjectives about how great the approach is. Operators need to act, not be convinced.
