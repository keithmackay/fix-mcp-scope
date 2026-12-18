# ABOUTME: Converts README.md to plain text and writes README.txt, so the two never drift apart.
# ABOUTME: Run `python3 tools/make_readme_txt.py` from anywhere; a test fails if README.txt is stale.
import re
import sys
from pathlib import Path

TABLE_SEPARATOR = re.compile(r"^\|[\s:|-]+\|\s*$")


def _address_or_text(match):
    text, address = match.group(1), match.group(2)
    return text if text == address else f"{text} ({address})"


def _inline(text):
    text = re.sub(r"!\[([^\]]*)\]\(([^)]*)\)", _address_or_text, text)
    text = re.sub(r"\[([^\]]*)\]\(([^)]*)\)", _address_or_text, text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])", r"\1", text)
    return text.replace("`", "")


def _heading(level, text):
    if level == 1:
        return [text.upper(), "=" * len(text)]
    if level == 2:
        return [text, "-" * len(text)]
    return [text]


def markdown_to_text(markdown):
    lines = []
    in_code_block = False
    for line in markdown.splitlines():
        if line.startswith("```"):
            in_code_block = not in_code_block
        elif in_code_block:
            lines.append(f"    {line}" if line else "")
        elif line.startswith("<!--") and line.endswith("-->"):
            continue
        elif re.match(r"#{1,6} ", line):
            level = len(line) - len(line.lstrip("#"))
            lines += _heading(level, _inline(line[level + 1 :]))
        elif TABLE_SEPARATOR.match(line):
            continue
        elif line.startswith("|"):
            cells = line.strip().strip("|").split("|")
            lines.append(" | ".join(_inline(cell.strip()) for cell in cells))
        else:
            lines.append(_inline(line))
    return "\n".join(lines).strip("\n") + "\n"


def main():
    root = Path(__file__).resolve().parent.parent
    (root / "README.txt").write_text(markdown_to_text((root / "README.md").read_text()))


if __name__ == "__main__":
    sys.exit(main())
