"""Run the full regression suite, then the paired-opening HTTP scenario."""
import subprocess
import sys


COMMANDS = (
    [sys.executable, '-B', 'check_project.py'],
    [sys.executable, '-B', '-m', 'examples.common_opening', 'feature'],
)


def main():
    for command in COMMANDS:
        completed = subprocess.run(command)
        if completed.returncode != 0:
            return completed.returncode
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
