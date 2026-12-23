---
name: Verify
description: Run the project verification gates locally and report exact evidence.
---

# Verify

Run from the repository root. Do not edit files as part of verification.

1. Prefer the project gate if it exists:

```bash
./tools/verify.sh
```

2. If it does not exist or is still a placeholder, use the documented fallback
   commands from `AGENTS.md` (for example analyzer/lint + tests + language
   parity + any extra test scripts).

3. For a small targeted iteration, run only the relevant test file first, but
   the final gate before reporting done should run the full project gate.

4. Report exactly:

```markdown
## Verification result: PASS | FAIL
- Command: `...`
- Exit code: ...
- Tests: <count passed / failed / skipped>
- Failures: <exact excerpts if any>
- Unverified: <physical device, emulator, remote DB, etc.>
```

Never claim a check passed without seeing exit code 0. Never hide a failure.
Do not run remote DB/schema pushes, `git push` or release scripts.
