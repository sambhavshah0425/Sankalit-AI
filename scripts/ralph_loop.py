"""Ralph Loop Autonomous Task Runner for Sankalit Intelligence.
Implements the Ralph Wiggum autonomous agent loop:
- Maintains task state on disk in .ralph/
- Runs verification commands as backpressure (pytest, typecheck, npm build)
- Commits atomically upon green verification
- Logs progress and rules to prevent repeat mistakes
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

RALPH_DIR = Path(".ralph")
TASK_LIST_PATH = RALPH_DIR / "TASK_LIST.md"
PROGRESS_PATH = RALPH_DIR / "PROGRESS.md"
RULES_PATH = RALPH_DIR / "RULES.md"


def init_ralph_workspace(goal: str, verification_cmd: str, tasks: list[str]) -> None:
    """Initialize .ralph directory and tracking files."""
    RALPH_DIR.mkdir(parents=True, exist_ok=True)

    if not RULES_PATH.exists():
        RULES_PATH.write_text(
            "# Ralph Learned Rules & Signs\n\n"
            "<!-- Add persistent rules discovered during failed loops here -->\n"
            "- Always verify syntax with py_compile or tsc before running tests.\n"
            "- Never commit files that fail linting or unit tests.\n",
            encoding="utf-8"
        )

    task_content = f"# Ralph Task List: {goal}\n\n"
    for idx, t in enumerate(tasks, 1):
        task_content += f"- [ ] Task {idx}: {t.strip()}\n"

    TASK_LIST_PATH.write_text(task_content, encoding="utf-8")

    prog_content = (
        f"# Ralph Execution Progress Log\n\n"
        f"**Goal**: {goal}\n"
        f"**Verification Command**: `{verification_cmd}`\n"
        f"**Started At**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        f"## Iteration Log\n"
    )
    PROGRESS_PATH.write_text(prog_content, encoding="utf-8")
    print(f"[Ralph] Initialized workspace at {RALPH_DIR.resolve()}")
    print(f"[Ralph] {len(tasks)} tasks registered.")


def get_pending_tasks() -> list[tuple[int, str]]:
    """Parse TASK_LIST.md and return pending [ ] tasks."""
    if not TASK_LIST_PATH.exists():
        return []
    content = TASK_LIST_PATH.read_text(encoding="utf-8")
    pending = []
    for line in content.splitlines():
        match = re.match(r"^-\s*\[\s*\]\s*(.*)$", line)
        if match:
            pending.append((len(pending) + 1, match.group(1).strip()))
    return pending


def mark_task_complete(task_text: str) -> None:
    """Mark a task complete in TASK_LIST.md."""
    if not TASK_LIST_PATH.exists():
        return
    lines = TASK_LIST_PATH.read_text(encoding="utf-8").splitlines()
    updated = []
    for line in lines:
        if task_text in line and line.strip().startswith("- [ ]"):
            updated.append(line.replace("- [ ]", "- [x]"))
        else:
            updated.append(line)
    TASK_LIST_PATH.write_text("\n".join(updated) + "\n", encoding="utf-8")


def log_iteration(iteration: int, task: str, status: str, details: str = "") -> None:
    """Append iteration record to PROGRESS.md."""
    if not PROGRESS_PATH.exists():
        return
    with open(PROGRESS_PATH, "a", encoding="utf-8") as f:
        f.write(
            f"\n### Iteration {iteration} - [{status.upper()}] - {datetime.now().strftime('%H:%M:%S')}\n"
            f"- **Task**: {task}\n"
            f"- **Status**: {status}\n"
        )
        if details:
            f.write(f"- **Notes**: {details}\n")


def run_verification(command: str) -> bool:
    """Run verification command and return True if exit code is 0."""
    print(f"[Ralph:Backpressure] Running verification: {command}")
    try:
        res = subprocess.run(command, shell=True, capture_output=True, text=True)
        if res.returncode == 0:
            print("[Ralph:Backpressure] Verification PASSED (code 0).")
            return True
        else:
            print(f"[Ralph:Backpressure] Verification FAILED (code {res.returncode}):")
            print(res.stderr[:500] or res.stdout[:500])
            return False
    except Exception as e:
        print(f"[Ralph:Backpressure] Error executing verification: {e}")
        return False


def git_commit(task_description: str) -> None:
    """Commit current changes atomically with ralph prefix."""
    try:
        subprocess.run(["git", "add", "-A"], check=True)
        commit_msg = f"ralph: {task_description}"
        subprocess.run(["git", "commit", "-m", commit_msg], check=True)
        print(f"[Ralph:Git] Committed: {commit_msg}")
    except subprocess.CalledProcessError as e:
        print(f"[Ralph:Git] Commit skipped or clean: {e}")


def status_report() -> None:
    """Print current Ralph status."""
    if not TASK_LIST_PATH.exists():
        print("[Ralph] No active Ralph workspace found. Run with --init to start.")
        return
    tasks = TASK_LIST_PATH.read_text(encoding="utf-8")
    print(tasks)


def main():
    parser = argparse.ArgumentParser(description="Ralph Autonomous Loop Runner")
    parser.add_argument("--init", action="store_true", help="Initialize Ralph workspace")
    parser.add_argument("--goal", type=str, default="Complete development milestone", help="Goal description")
    parser.add_argument("--verify", type=str, default=".venv\\Scripts\\pytest", help="Verification command")
    parser.add_argument("--tasks", nargs="+", help="List of tasks to initialize")
    parser.add_argument("--status", action="store_true", help="Show current Ralph task status")

    args = parser.parse_args()

    if args.status:
        status_report()
        return

    if args.init:
        tasks = args.tasks or [
            "Verify environment & syntax",
            "Implement primary requirement",
            "Add tests & verify backpressure",
            "Update documentation"
        ]
        init_ralph_workspace(args.goal, args.verify, tasks)
        return

    # Check status
    pending = get_pending_tasks()
    print(f"[Ralph] Active workspace. {len(pending)} pending tasks.")


if __name__ == "__main__":
    main()
