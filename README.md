# Markdown Link Preflight

A small offline checker for relative links and heading references in Markdown
documentation. Find broken cross-page references before publishing documentation
or shipping release notes. It uses Python's standard library and makes **no
network requests**. It checks local documents rather than monitoring website
uptime or validating media assets.

## Quick start

Requires Python 3.10 or newer. Run it from the downloaded source directory:

```sh
python3 md_link_preflight.py ./docs
python3 md_link_preflight.py ./docs --json
```

Pass your documentation repository or a specific documentation directory as the
required root. The tool reads UTF-8 `.md` and `.markdown` files recursively,
without modifying files. Output lists source-relative filenames, line numbers,
link destinations and diagnostic reasons. **Reports may contain private local
paths or secrets already present in your links; inspect before sharing.**

Exit codes: 0 = no findings, 1 = broken/unsupported/unreadable local reference,
2 = invalid root or command-line arguments. JSON output is suitable for CI
processing:

```json
{
  "documents": 1,
  "checked_links": 1,
  "findings": [
    {
      "file": "README.md",
      "line": 3,
      "target": "gone.md",
      "reason": "target does not exist"
    }
  ]
}
```

### Coverage

- Common inline Markdown links such as `[guide](guide.md#installation)`,
  relative parent links, balanced or escaped parentheses, angle-bracket
  destinations containing spaces, optional titles, and reference definitions
  such as `[guide]: guide.md` (even unused definitions).
- Document-only fragments such as `#start`, links to other Markdown headings,
  percent-encoded destinations/fragments, and root-relative paths interpreted
  from the supplied documentation root. Query strings do not affect file lookup.
- ATX headings (`# Title`), Setext headings, repeated heading slugs, and
  explicit quoted HTML anchor IDs/names on `<a>` tags.
- Missing paths, common spelling/case errors, references outside the selected
  root and symbolic-link targets. Common generated directories (.git,
  node_modules, virtual environments, __pycache__) are skipped.
- Fenced or indented code and inline code/comment content are ignored on a
  best-effort basis. External URLs and mail addresses are not fetched.

### Limits

The scanner is deliberately small rather than a full CommonMark parser. It uses
an approximation of common GitHub heading slugs; renderer-specific punctuation,
formatting, HTML entities, Unicode transformations, duplicate headings, nested
blocks, escapes, inline HTML links and extensions can differ. Some complex
multiline links, bracket nesting, code spans, images, definition forms, and
anchors in custom HTML are not recognized. Images are intentionally excluded;
a non-Markdown target's fragment is not checked. Directory existence is checked,
not its landing page. Links to generated/ignored Markdown paths cannot have their
fragments checked. Symlink directories/files are not traversed or read. Inspect
findings and verify the final rendered documentation on your platform.

This is a read-only local file checker, not a security/privacy guarantee.

## Tests

```sh
python3 -m unittest discover -s tests -v
python3 md_link_preflight.py .
```

Tests use temporary synthetic files and local CLI invocations only. The included
GitHub Actions workflow runs unit tests on Linux and macOS with Python 3.10 and
3.12; the existence of this workflow is not a claim of successful hosted runs.

---

## 中文说明

Markdown Link Preflight 是离线文档链接检查工具，适用于发布项目说明书、
教程、版本日志前检查相对链接与标题锚点。只需要 Python 3.10+，不安装
第三方依赖，不联网，不修改文档。

```sh
python3 md_link_preflight.py docs
python3 md_link_preflight.py docs --json
```

- 指定的目录是文档根目录，程序不会跟随符号链接。
- 检查常见 Markdown 内联链接、引用定义、相对/根目录文件路径、标题锚点及常见
  大小写错误；外网链接不检查。
- 输出文档路径、行号、链接地址及错误原因，也可输出 JSON 用于持续集成。
- 退出码 0 为未发现问题，1 为发现问题，2 为参数或扫描根目录无效。
- 不支持所有 Markdown 方言、复杂嵌套语法、渲染器特有锚点规则、图片链接
  或任意 HTML 链接；请人工复核渲染效果。
- 报告可能包含文档本身的敏感链接或查询参数，分享前应人工脱敏。
  测试只使用临时虚构文档。

Licensed under the MIT License; see [LICENSE](LICENSE).
