# Approve a pilot of single-source content automation

Recommend piloting a pipeline that turns each finished technical report into its playbook, executive brief and launch thread in one run, because hand-rewriting the same findings for every audience costs hours per report and lets the versions drift apart.

## The ask

Approve a pilot on our next completed post-mortems: one team extracts each report's facts into a structured brief, reviews it, and generates the three documents from it, then reports back on time spent and accuracy.

## Why it matters

- **Time.** Engineers currently rewrite each report by hand for engineering, management and social channels. The pattern's claimed saving is about 70% of that documentation overhead; that is a target, not yet measured here.
- **Consistency.** Every document comes from one reviewed set of facts, so figures cannot quietly change between versions.
- **Focus.** The intended effect is that engineers spend their time on architectural decisions rather than reformatting.

## Cost and risk

- **Cost.** API usage per report and the time for the author to review each brief.
- **Single point of error.** A wrong fact in the brief appears in every document at once. Human review of the brief is the control.
- **Overstatement.** Generated text could present an estimate as a result. Automated checks block figures not in the brief and flag unmeasured figures stated as fact, but a person still reads every document before it is published.

## How we will know it worked

Log the hours spent producing the derivative documents for each pilot report and compare them with recent reports written by hand. Track corrections needed after publishing. If the time saved is far below the 70% target, or corrections rise, stop the pilot.
