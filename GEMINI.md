# Project Operating Guidelines: Ralph Loop Enabled

This project is configured with the **Ralph Loop** autonomous execution pattern.

## Autonomous Task Execution Protocol (Ralph Loop)
When tasked with implementing complex features, refactoring, or multi-step fixes:

1. **Persistent State on Disk (Anti-Drift)**:
   - Always decompose requirements into atomic items in `.ralph/TASK_LIST.md`.
   - Never rely on conversational working memory across long tasks; read state directly from the file system.
   - Maintain a running execution log in `.ralph/PROGRESS.md`.

2. **Test-Driven Backpressure**:
   - Every atomic task MUST be verified with backpressure before proceeding:
     - Python: `.venv\Scripts\python -m py_compile ...` and `.venv\Scripts\pytest ...`
     - Frontend: `npm test` or `npm run build`
   - If a test fails, enter the diagnostic-fix loop until green. Never proceed with failing tests.

3. **Atomic Commits**:
   - Produce a single atomic git commit for each passing checklist item:
     `git commit -m "ralph: <task description>"`

4. **Continuous Learning ("Put Up a Sign")**:
   - Whenever an environment or syntax error occurs more than once, append an explicit rule to `.ralph/RULES.md`.
   - Review `.ralph/RULES.md` at the start of each iteration to avoid repeating past mistakes.
