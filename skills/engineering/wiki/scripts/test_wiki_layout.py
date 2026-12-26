from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from wiki_layout import check, initialize, log_retention_notice


class LayoutTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        with redirect_stdout(StringIO()):
            initialize(self.root, "Example Wiki")

    def check_output(self, expected_status):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            self.assertEqual(check(self.root), expected_status, output.getvalue())
        return output.getvalue()

    def test_starter_is_valid_without_change_log(self):
        self.assertEqual(
            {path.name for path in self.root.iterdir()},
            {"AGENTS.md", "index.md", "repos.md", "references.md", ".gitignore"},
        )
        self.assertIn("Layout OK", self.check_output(0))
        with self.assertRaisesRegex(ValueError, "not empty"):
            initialize(self.root, "Do not overwrite")
        self.assertIn("Example Wiki", (self.root / "index.md").read_text(encoding="utf-8"))

    def test_existing_log_is_checked_without_being_changed(self):
        index = self.root / "index.md"
        with index.open("a", encoding="utf-8") as out:
            out.write("\n- [Change history](log.md)\n")
        log = self.root / "log.md"
        old = date.today() - timedelta(days=91)
        text = f"## [{old}] lint | Old entry\n\n[Home](index.md)\n"
        log.write_text(text, encoding="utf-8")
        self.assertIn("dated entries older than 90 days: 1", self.check_output(0))
        self.assertEqual(log.read_text(encoding="utf-8"), text)
        log.write_text(f"{text}\n[Broken](gone.md)\n", encoding="utf-8")
        self.assertIn("missing local target (gone.md)", self.check_output(1))

    def add_page(self, relative, text):
        page = self.root / relative
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(text, encoding="utf-8")

    def test_linked_category_indexes_make_pages_discoverable(self):
        index = self.root / "index.md"
        index.write_text(
            index.read_text(encoding="utf-8") + "\n- [Topics](docs/topics/index.md)\n",
            encoding="utf-8",
        )
        self.add_page("docs/topics/index.md", "[Build](build/index.md)\n")
        self.add_page("docs/topics/build/index.md", "[Build guide](guide.md)\n[Topics](../index.md)\n")
        self.add_page("docs/topics/build/guide.md", "# Build guide\n")
        self.assertIn("Layout OK", self.check_output(0))

        self.add_page("docs/topics/index.md", "[Build guide](build/guide.md)\n")
        self.add_page("docs/topics/build/guide.md", "[Build index](index.md)\n")
        self.assertIn(
            "Not reachable from index.md through index links: docs/topics/build/index.md",
            self.check_output(1),
        )

    def test_large_category_index_warns_without_failing(self):
        index = self.root / "index.md"
        index.write_text(
            index.read_text(encoding="utf-8") + "\n- [Topics](docs/topics/index.md)\n",
            encoding="utf-8",
        )
        entries = []
        for number in range(50):
            filename = f"topic-{number}.md"
            self.add_page(f"docs/topics/{filename}", f"# Topic {number}\n")
            entries.append(f"- [Topic {number}]({filename})\n")
        self.add_page("docs/topics/index.md", "".join(entries))
        self.assertNotIn("Review or split the index", self.check_output(0))

        self.add_page("docs/topics/topic-50.md", "# Topic 50\n")
        entries.append("- [Topic 50](topic-50.md)\n")
        self.add_page("docs/topics/index.md", "".join(entries))
        self.assertIn("docs/topics/index.md: 51 page links", self.check_output(0))

    def test_log_retention_boundaries_and_fenced_examples(self):
        today = date(2026, 12, 4)
        cutoff = today - timedelta(days=90)
        entry = f"## [{cutoff}] lint | Keep\n"
        example = "```md\n## [2000-01-01] lint | Example only\n```\n"
        self.assertIsNone(log_retention_notice(example + entry * 50, today))
        self.assertIn("51 remaining", log_retention_notice(entry * 51, today))


if __name__ == "__main__":
    unittest.main()
