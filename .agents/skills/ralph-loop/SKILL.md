---
name: ralph-loop
description: >-
  Autonomous iterative development engine using the Ralph Wiggum agent loop pattern.
  Breaks complex requirements into atomic tasks, uses the file system as long-term memory
  (PRD, TASK_LIST, PROGRESS), applies rigorous test-driven backpressure, makes atomic git commits,
  and iterates relentlessly until every task is complete and passing.
---

# Ralph Loop: Autonomous Iterative Agent Engine

The **Ralph Loop** (popularized by Geoffrey Huntley) is an autonomous, brute-force resilient execution pattern designed to defeat context window degradation, hallucination, and task drift.

Instead of trying to solve a 30-step project in a single drifting, token-bloated conversation turn, the **Ralph Loop** runs as an iterative state machine using the **file system as its persistent source of truth**.

---

## Core Architecture & State Machine

```
   ┌─────────────────────────────────────────────────────────────┐
   │                  1. Read State from Disk                     │
   │  Read .ralph/TASK_LIST.md, .ralph/PROGRESS.md & git log      │
   └──────────────────────────────┬──────────────────────────────┘
                                  ▼
   ┌─────────────────────────────────────────────────────────────┐
   │                  2. Select Next Micro-Task                   │
   │  Pick the highest-priority incomplete atomic task           │
   └──────────────────────────────┬──────────────────────────────┘
                                  ▼
   ┌─────────────────────────────────────────────────────────────┐
   │                  3. Implement Atomic Change                 │
   │  Make targeted edits strictly scoped to this single task    │
   └──────────────────────────────┬──────────────────────────────┘
                                  ▼
   ┌─────────────────────────────────────────────────────────────┐
   │               4. Backpressure Verification                  │
   │  Run pytest / npm test / typecheck / syntax checks          │
   └──────────────┬───────────────────────────────┬──────────────┘
                  │ [Fails]                       │ [Passes]
                  ▼                               ▼
   ┌──────────────────────────────┐ ┌────────────────────────────┐
   │     Fix & Retry Loop         │ │      5. Atomic Commit      │
   │  Diagnose error, fix code    │ │  git commit -m "ralph:..." │
   │  If 3x stuck: add to RULES.md│ └─────────────┬──────────────┘
   └──────────────┬───────────────┘               ▼
                  └────────────────►┌────────────────────────────┐
                                    │    6. Update Progress      │
                                    │  Mark [X] in TASK_LIST.md  │
                                    └─────────────┬──────────────┘
                                                  ▼
                                    ┌────────────────────────────┐
                                    │   7. Completion Check      │
                                    │  More tasks? ──► REPEAT    │
                                    │  All done?   ──► FINISH    │
                                    └────────────────────────────┘
```

---

## Step-by-Step Ralph Execution Protocol

### Step 1: Initialize the Ralph Workspace
When activated on a new task or feature:
1. Ensure `.ralph/` directory exists in the workspace root.
2. Initialize `.ralph/TASK_LIST.md` with every requirement decomposed into small, testable micro-tasks (15–30 minute units of work).
3. Initialize `.ralph/PROGRESS.md` logging:
   - Target goal
   - Verification command (e.g. `pytest tests/`, `npm test`, `npm run build`)
   - Completed milestones
4. Initialize `.ralph/RULES.md` for recording signs/learnings whenever a failure occurs.

### Step 2: The Loop Contract (Zero Deviations)
For every iteration of the loop:
1. **Never Bite Off More Than One Task:** Execute exactly ONE checklist item per cycle.
2. **Never Commit Broken Code:** Verification must pass 100% green before committing.
3. **Atomic Commits:** Every passing task produces a clean commit:
   `git commit -m "ralph: <verb> <component/task description>"`
4. **Update Disk Memory:** Immediately mark the task `[X]` in `.ralph/TASK_LIST.md` and log the result in `.ralph/PROGRESS.md`.
5. **Fresh Context Principle:** If a subagent or tool call is used, treat the disk files as the only memory. Do not assume in-memory variables survived between steps.

---

## Handling Failure & Putting Up Signs

When a test or build fails:
1. **Inspect Output Immediately:** Read stdout/stderr directly.
2. **Diagnose Root Cause:** Do not guess—check the exact line and assertion.
3. **Apply Targeted Fix:** Fix the code and re-run the verification command.
4. **The "Put Up a Sign" Rule:** If a particular error happens more than once:
   - Append an explicit rule to `.ralph/RULES.md` (e.g., *"Rule: Always mock network calls in tests; never connect to port 11434 directly in sandbox"*).
   - Read `.ralph/RULES.md` at the start of every cycle to prevent repeating past mistakes.

---

## Completion Criteria
The Ralph Loop terminates ONLY when:
- [x] All items in `.ralph/TASK_LIST.md` are marked complete.
- [x] Full test suite / build verification runs with 0 errors.
- [x] Git working tree is clean with all changes committed.
- [x] Final deliverable summary is reported to the user.
