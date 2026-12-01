"""Locate the code in a Markdown answer, so text clean-up can leave it alone."""
import re
from bisect import bisect_right

from markdown_it import MarkdownIt

_PARSER = MarkdownIt("commonmark").enable("table")
_LINE_END = re.compile(r"\r\n|\r|\n")
_BACKTICKS = re.compile(r"`+")


def in_ranges(position: int, ranges: list[tuple[int, int]]) -> bool:
    """Whether position falls inside one of the sorted, non-overlapping ranges."""
    i = bisect_right(ranges, position, key=lambda r: r[0])
    return i > 0 and position < ranges[i - 1][1]


def code_ranges(markdown: str) -> list[tuple[int, int]]:
    """Sorted (start, end) offsets of every code block and inline code span."""
    line_starts = [0, *(m.end() for m in _LINE_END.finditer(markdown)), len(markdown)]

    ranges: list[tuple[int, int]] = []
    inline_lines: set[tuple[int, int]] = set()  # table cells share their row's lines
    for token in _PARSER.parse(markdown):
        if token.map is None:
            continue
        if token.type in ("fence", "code_block"):
            first, after = token.map
            ranges.append((line_starts[first], line_starts[after]))
        elif token.type == "inline":
            inline_lines.add((token.map[0], token.map[1]))

    # The parser gives line numbers but no columns for inline code, so find the
    # spans within each paragraph, heading, list item or table row.
    for first, after in inline_lines:
        offset = line_starts[first]
        block = markdown[offset : line_starts[after]]
        ranges.extend((offset + start, offset + end) for start, end in _code_spans(block))
    return sorted(ranges)


def _code_spans(block: str) -> list[tuple[int, int]]:
    """CommonMark code spans: a run of backticks closed by a run of the same length."""
    runs = [m.span() for m in _BACKTICKS.finditer(block)]
    spans: list[tuple[int, int]] = []
    i = 0
    while i < len(runs):
        start, end = runs[i]
        first_slash = start
        while first_slash and block[first_slash - 1] == "\\":
            first_slash -= 1
        if (start - first_slash) % 2:  # an escaped backtick is literal text
            start += 1
        length = end - start
        close = next(
            (j for j in range(i + 1, len(runs)) if runs[j][1] - runs[j][0] == length), None
        )
        if length and close is not None:
            spans.append((start, runs[close][1]))
            i = close + 1
        else:
            i += 1
    return spans
