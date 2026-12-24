#!/usr/bin/env python3
"""Check local Markdown links and heading fragments without network access."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import unquote, urlsplit

VERSION = "0.1.0"
MARKDOWN_SUFFIXES = {".md", ".markdown"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__"}
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
ATX = re.compile(r"^ {0,3}#{1,6}(?:\s+|$)(.*?)\s*$")
SETEXT = re.compile(r"^ {0,3}(?:=+|-+)\s*$")
LINK = re.compile(r"(?<![!\\])\[(?:\\.|[^\]\\])*\]\(")
REF = re.compile(r"^ {0,3}\[[^\]]+\]:\s*")
HTML_ANCHOR = re.compile(r"<a\b[^>]*?\b(?:id|name)\s*=\s*([\"'])(.*?)\1", re.I)
CODE = re.compile(r"(`+)(.*?)\1")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
ESCAPED = re.compile(r"\\([!#()*+.\[\]\\_`{}|<>-])")


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    target: str
    reason: str


@dataclass
class Document:
    anchors: set[str]
    links: list[tuple[int, str]]


def _blank(match: re.Match[str]) -> str:
    return "".join("\n" if char == "\n" else " " for char in match.group())


def _slug(text: str) -> str:
    """Approximate GitHub's common heading slug rules; preserve Unicode letters."""
    text = re.sub(r"!?\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = ESCAPED.sub(r"\1", text)
    text = text.strip().lower()
    output: list[str] = []
    for char in text:
        if char.isspace():
            output.append("-")
        elif char in "_-" or unicodedata.category(char)[0] in "LMN":
            output.append(char)
    return "".join(output)


def _destination(text: str, start: int) -> tuple[str, int] | None:
    """Extract an inline link target, supporting escaped/balanced parentheses."""
    i = start
    while i < len(text) and text[i].isspace():
        i += 1
    if i == len(text):
        return None
    if text[i] == "<":
        end = i + 1
        while end < len(text) and text[end] != ">":
            if text[end] == "\\" and end + 1 < len(text):
                end += 1
            end += 1
        if end == len(text):
            return None
        return text[i + 1:end], end + 1

    begin, depth = i, 0
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            i += 2
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            if depth == 0:
                break
            depth -= 1
        elif char.isspace() and depth == 0:
            break
        i += 1
    if depth:
        return None
    return text[begin:i], i


def _inline_end(text: str, i: int) -> int | None:
    """Check that the destination is followed by optional title and closing paren."""
    while i < len(text) and text[i].isspace():
        i += 1
    if i < len(text) and text[i] in "\"'(":
        closing = ")" if text[i] == "(" else text[i]
        i += 1
        while i < len(text) and text[i] != closing:
            if text[i] == "\\" and i + 1 < len(text):
                i += 1
            i += 1
        if i == len(text):
            return None
        i += 1
        while i < len(text) and text[i].isspace():
            i += 1
    return i + 1 if i < len(text) and text[i] == ")" else None


def parse_document(text: str) -> Document:
    doc = Document(set(), [])
    lines = COMMENT.sub(_blank, text).splitlines()
    fence: str | None = None
    previous: str | None = None
    used_heading_slugs: set[str] = set()

    def add_heading(heading: str) -> None:
        base = _slug(heading)
        if not base:
            return
        anchor, n = base, 1
        while anchor in used_heading_slugs:
            anchor, n = f"{base}-{n}", n + 1
        used_heading_slugs.add(anchor)
        doc.anchors.add(anchor)

    for number, line in enumerate(lines, 1):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            previous = None
            continue
        if marker:
            fence = marker[1]
            previous = None
            continue
        if line.startswith(("    ", "\t")):
            previous = None
            continue
        heading = ATX.match(line)
        if heading:
            add_heading(re.sub(r"\s+#+\s*$", "", heading[1]))
            previous = None
        elif previous and SETEXT.fullmatch(line):
            add_heading(previous)
            previous = None
        else:
            previous = line.strip() if line.strip() else None

        visible = CODE.sub(_blank, line)
        for html_anchor in HTML_ANCHOR.finditer(visible):
            doc.anchors.add(html_anchor[2])
        ref = REF.match(visible)
        if ref:
            target = _destination(visible, ref.end())
            if target and target[0]:
                doc.links.append((number, ESCAPED.sub(r"\1", target[0])))
        for link in LINK.finditer(visible):
            target = _destination(visible, link.end())
            if target and target[0] and _inline_end(visible, target[1]) is not None:
                doc.links.append((number, ESCAPED.sub(r"\1", target[0])))
    return doc


def _exact_path(root: Path, path: Path) -> bool:
    """Detect wrong-case names even on case-insensitive macOS filesystems."""
    try:
        parts = path.relative_to(root).parts
        current = root
        for part in parts:
            if part not in os.listdir(current):
                return False
            current /= part
        return True
    except (ValueError, OSError):
        return False


def scan(root: Path) -> tuple[list[Finding], int, int]:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("root must be a directory")
    documents: dict[Path, Document] = {}
    findings: list[Finding] = []

    # Never follow a symbolic link into a different tree.
    def raise_walk_error(err: OSError) -> None:
        raise err

    for directory, dirs, files in os.walk(root, followlinks=False, onerror=raise_walk_error):
        folder = Path(directory)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (folder / d).is_symlink())
        for name in sorted(files):
            path = folder / name
            if path.suffix.lower() not in MARKDOWN_SUFFIXES or path.is_symlink():
                continue
            try:
                documents[path] = parse_document(path.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError) as exc:
                findings.append(Finding(path.relative_to(root).as_posix(), 0, "", f"cannot read Markdown ({type(exc).__name__})"))

    checked = 0
    for source, document in documents.items():
        for line, raw in document.links:
            label = source.relative_to(root).as_posix()
            try:
                url = urlsplit(raw)
            except ValueError:
                findings.append(Finding(label, line, raw, "malformed link"))
                continue
            if url.scheme or url.netloc or raw.startswith("//"):
                continue
            checked += 1

            def fail(reason: str) -> None:
                findings.append(Finding(label, line, raw, reason))

            try:
                location = unquote(url.path, errors="strict")
                fragment = unquote(url.fragment, errors="strict")
                candidate = root / location.lstrip("/") if location.startswith("/") else source.parent / location if location else source
                resolved = candidate.resolve(strict=False)
                if not resolved.is_relative_to(root):
                    fail("target escapes document root")
                    continue
                lexical = Path(os.path.abspath(candidate))
                if not lexical.is_relative_to(root):
                    fail("target escapes document root")
                    continue
                # Symlinks (including ancestors) cannot be guaranteed to work
                # for an archived checkout, and outside-root links are unsafe.
                test = root
                if any((test := test / part).is_symlink() for part in lexical.relative_to(root).parts):
                    fail("symbolic-link target is not supported")
                    continue
                if not candidate.exists():
                    fail("target does not exist")
                    continue
                if not _exact_path(root, lexical):
                    fail("target spelling or case differs from filesystem")
                    continue
                if fragment and resolved.suffix.lower() in MARKDOWN_SUFFIXES and resolved.is_file():
                    target_doc = documents.get(resolved)
                    if target_doc is None:
                        fail("Markdown target not scanned or unreadable")
                    elif fragment not in target_doc.anchors:
                        fail("heading fragment not found")
            except (UnicodeError, ValueError, OSError, RuntimeError):
                fail("invalid or unreadable local target")
    return sorted(findings, key=lambda f: (f.file, f.line, f.target, f.reason)), len(documents), checked


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="document root directory; no network requests")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    try:
        findings, docs, links = scan(args.root)
    except (OSError, ValueError) as exc:
        print(f"md-link-preflight: cannot scan document root ({type(exc).__name__})", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"documents": docs, "checked_links": links, "findings": [asdict(f) for f in findings]}, ensure_ascii=False, indent=2))
    else:
        for finding in findings:
            print(f"{finding.file}:{finding.line}: {finding.reason}: {finding.target}")
        print(f"documents={docs} checked_links={links} findings={len(findings)}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
