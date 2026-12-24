from __future__ import annotations

import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

from md_link_preflight import parse_document, scan

SCRIPT = Path(__file__).resolve().parents[1] / "md_link_preflight.py"


class ParserTests(unittest.TestCase):
    def test_common_heading_patterns(self):
        doc = parse_document("# Start Here!\n## Install 中文\n# Start Here!\nBuild docs\n----------\n")
        self.assertEqual(doc.anchors, {"start-here", "install-中文", "start-here-1", "build-docs"})

    def test_colliding_slugs(self):
        doc = parse_document("# A\n# A-1\n# A\n# A\n")
        self.assertEqual(doc.anchors, {"a", "a-1", "a-2", "a-3"})

    def test_ignores_code_comments_and_images(self):
        doc = parse_document("""# Valid
[go](ok.md) ![img](absent.png)
`[code](missing.md)`
```markdown
# Fake
[code](missing.md)
```
    [indented](missing.md)
<!-- [hidden](missing.md)
## Hidden -->
[final](good.md)
""")
        self.assertEqual(doc.anchors, {"valid"})
        self.assertEqual(doc.links, [(2, "ok.md"), (11, "good.md")])

    def test_balanced_and_escaped_targets(self):
        doc = parse_document(r'[a](<directory/with space.md#heading> "title") [b](file(1).md) [c](a\(1\).md)')
        self.assertEqual([target for _, target in doc.links], ["directory/with space.md#heading", "file(1).md", "a(1).md"])

    def test_ref_definition_and_html_anchor(self):
        doc = parse_document('[entry]: guide.md#start "Optional title"\n<a id="stable-id"></a>')
        self.assertIn("stable-id", doc.anchors)
        self.assertEqual(doc.links, [(1, "guide.md#start")])

    def test_malformed_inline_and_remote_not_overparsed(self):
        doc = parse_document('[a](absent.md not-a-title) [b](https://example.invalid/page)')
        self.assertEqual(doc.links, [(1, "https://example.invalid/page")])


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        (self.root / "docs").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")

    def test_valid_relative_root_and_fragment_links(self):
        self.write("README.md", "# Start\n[same](#start)\n[relative](docs/user%20guide.md#安装)\n[root](/docs/user%20guide.md#setup)")
        self.write("docs/user guide.md", "# Setup\n## 安装\n[up](../README.md#start)\n[directory](../docs/)")
        self.assertEqual(scan(self.root), ([], 2, 5))

    def test_broken_links_and_anchors_report_line(self):
        self.write("README.md", "# Start\n[bad](#other)\n[x](gone.md)\n[reference]: docs/also-missing.md")
        findings, docs, checked = scan(self.root)
        self.assertEqual((docs, checked), (1, 3))
        self.assertEqual([(f.line, f.reason) for f in findings], [(2, "heading fragment not found"), (3, "target does not exist"), (4, "target does not exist")])

    def test_external_links_are_not_checked(self):
        self.write("README.md", "[web](https://example.invalid/1) [mail](mailto:sample@example.invalid) [proto](//example.invalid)")
        self.assertEqual(scan(self.root), ([], 1, 0))

    def test_outside_root_link_blocked_without_read(self):
        self.write("README.md", "[escape](../outside.md)")
        findings, _, _ = scan(self.root)
        self.assertEqual(findings[0].reason, "target escapes document root")

    def test_symbolic_link_is_not_followed(self):
        self.write("docs/real.md", "# Present")
        os.symlink("docs/real.md", self.root / "alias.md")
        self.write("README.md", "[link](alias.md#present)")
        findings, docs, checked = scan(self.root)
        self.assertEqual((docs, checked), (2, 1))
        self.assertEqual(findings[0].reason, "symbolic-link target is not supported")

    def test_case_mismatch_detected(self):
        self.write("docs/Guide.md", "# Heading")
        self.write("README.md", "[wrong](docs/guide.md#heading)")
        findings, _, _ = scan(self.root)
        self.assertIn(findings[0].reason, {"target does not exist", "target spelling or case differs from filesystem"})

    def test_ignore_generated_folders(self):
        self.write("node_modules/pkg/README.md", "[bad](absent.md)")
        self.write("README.md", "[ok](#heading)\n# Heading")
        self.assertEqual(scan(self.root), ([], 1, 1))

    def test_invalid_utf8_reported(self):
        (self.root / "invalid.md").write_bytes(b"\xff")
        findings, docs, links = scan(self.root)
        self.assertEqual((docs, links), (0, 0))
        self.assertEqual(findings[0].line, 0)
        self.assertIn("cannot read", findings[0].reason)

    def test_non_markdown_fragment_not_checked(self):
        self.write("README.md", "[demo](docs/mock.html#user)")
        self.write("docs/mock.html", "<p>Mock</p>")
        self.assertEqual(scan(self.root), ([], 1, 1))

    def test_cli_json_and_exit_codes(self):
        self.write("README.md", "# Title\n[good](#title)")
        run = subprocess.run([sys.executable, str(SCRIPT), str(self.root), "--json"], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), {"documents": 1, "checked_links": 1, "findings": []})
        self.write("README.md", "[bad](gone.md)")
        run = subprocess.run([sys.executable, str(SCRIPT), str(self.root), "--json"], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(json.loads(run.stdout)["findings"][0]["file"], "README.md")
        run = subprocess.run([sys.executable, str(SCRIPT), str(self.root / "gone")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn("cannot scan document root", run.stderr)


if __name__ == "__main__":
    unittest.main()
