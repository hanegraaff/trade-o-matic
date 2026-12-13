"""Public repository checks run with python3 -m unittest discover -s tests -v."""

import json
import re
import subprocess
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]


def git_paths(*args):
    """Return repository paths selected by the supplied git ls-files arguments."""
    output = subprocess.check_output(["git", "ls-files", "-z", *args], cwd=ROOT)
    return [ROOT / name.decode("utf-8", "surrogateescape") for name in output.split(b"\0") if name]


def local_link_errors(path, root):
    """List relative Markdown links that escape the repository or have missing targets."""
    errors = []
    # Project docs use inline relative links. Ignore fenced examples and web URLs.
    in_fence = False
    for line in path.read_text().splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for target in re.findall(r"\]\(([^)\s]+)\)", line):
            link = urlsplit(target)
            if link.scheme or link.netloc or not link.path:
                continue
            destination = (path.parent / unquote(link.path)).resolve()
            if not destination.is_relative_to(root) or not destination.exists():
                errors.append(f"{path.name} points to {target}")
    return errors


class RepositoryAcceptance(unittest.TestCase):
    """Verify repository entry points, links, and public source hygiene."""

    def test_project_entry_points(self):
        """Verify the roadmap, steering document, and research skill are present."""
        for name in ("AGENTS.md", "ROADMAP.md", ".agents/skills/quant-research/SKILL.md"):
            with self.subTest(name=name):
                self.assertTrue((ROOT / name).is_file(), name)

    def test_relative_document_links(self):
        """Verify relative links in repository Markdown files resolve."""
        errors = []
        for path in git_paths("--cached", "--others", "--exclude-standard", "--", "*.md"):
            if path.exists():
                errors.extend(local_link_errors(path, ROOT))
        self.assertEqual(errors, [])

    def test_ignored_files_are_not_tracked(self):
        """Verify Git tracks no files covered by repository ignore rules."""
        tracked = git_paths("--cached", "--ignored", "--exclude-per-directory=.gitignore")
        self.assertEqual([str(path.relative_to(ROOT)) for path in tracked], [])

    def test_source_notebooks_are_clean(self):
        """Verify source notebooks contain no execution state, outputs, or attachments."""
        for path in git_paths("--cached", "--others", "--exclude-standard", "--", "*.ipynb"):
            if not path.exists():
                continue
            with self.subTest(path=path.relative_to(ROOT)):
                notebook = json.loads(path.read_text())
                self.assertNotIn("widgets", notebook.get("metadata", {}))
                for cell in notebook["cells"]:
                    self.assertFalse(cell.get("outputs"), "strip cell outputs")
                    self.assertIsNone(cell.get("execution_count"), "clear execution counts")
                    self.assertFalse(cell.get("attachments"), "remove embedded attachments")
