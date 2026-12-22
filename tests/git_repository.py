import subprocess
from pathlib import Path


def git(repository: Path, *args: str) -> str:
    """Run `git` in `repository` with a test identity, and return its output."""
    result = subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()
