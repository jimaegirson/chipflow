---
name: Save Correction
description: Turn a repeated user correction into a durable rule in AGENTS.md or a project skill.
---

# Save Correction

Use when the owner corrects the agent's behavior in a way that is likely to
recur.

1. Identify the general rule behind the correction. Do not overfit to one file
   or one incident.
2. Check whether a similar rule already exists in `AGENTS.md` or a skill under
   `.opencode/skills/`. If it does, tighten that rule instead of adding a
   duplicate.
3. Add one short, testable rule:
   - project-wide convention -> `AGENTS.md`
   - workflow/tooling rule -> the relevant skill
4. Show the diff of the rule to the owner.
5. Do not add personal data, secrets or one-off ticket details to permanent
   rules.
