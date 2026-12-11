---
name: shortcut-ledger
description: "List every declared shortcut (`shortcut: <limit>, <when to upgrade>` comments) in the repository or in a branch's diff. Use when: \"what shortcuts did we take\", \"show the tech debt we declared\", \"shortcut ledger\"."
argument-hint: "[--since <git-ref>] [--json]"
role: worker
user-invocable: true
disable-model-invocation: true
allowed-tools: >-
  Bash(python3 *)
---

# Shortcut Ledger

Role: worker. Lists the shortcuts that code declares, so that deliberate limits are a list someone can act on.

The software engineer's Declared Shortcuts reflex ([Per-Edit Authoring Discipline](../../agents/software-engineer.md#per-edit-authoring-discipline)) marks each deliberately limited implementation with one comment, in any comment syntax:

```text
shortcut: <the limit>, <when to upgrade>
```

A deterministic script reads the comments. Do not search for them by reading files.

## Steps

1. Run the script from the repository root:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/shortcut-ledger/scripts/shortcut_ledger.py" [--since <git-ref>] [--json]
   ```

   - Without `--since`, it scans every git-tracked file.
   - With `--since <ref>`, it reports only shortcuts on lines that `<ref>...HEAD` adds. `/pr` uses this form for the evidence bundle's residual risks.
   - It skips `.md`, `.rst` and `.txt` files, binary files, and files over 1 MB.
   - It exits 0, or 2 when `git diff` fails (for example, an unknown ref).
2. Show the output as is. Each line is `path:line — limit — upgrade trigger`.
3. If a line shows `(no upgrade trigger given)`, name it as incomplete: a shortcut without an upgrade trigger cannot be scheduled.

Keep the reply to the list plus at most one sentence. Do not propose fixes unless asked.
