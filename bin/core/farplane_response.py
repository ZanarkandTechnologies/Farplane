"""Deterministic Markdown accounting for user-facing Farplane responses."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any


DEFAULT_MAX_PROSE_WORDS = 500
DEFAULT_MAX_PROSE_LINES = 50

_REFERENCE_HEADING = re.compile(
    r"^(?:#{1,6}\s+)?(?:references|citations)\s*:?\s*$", re.IGNORECASE
)
_REFERENCE_ENTRY = re.compile(
    r"^(?:[-*+]\s+)?\[[^\]]+\]\((?:<[^>]+>|[^)]+)\)\s*$"
)
_MERMAID_FENCE_OPEN = re.compile(
    r"^\s*(`{3,}|~{3,})\s*mermaid\s*$", re.IGNORECASE
)
_WIREFRAME_FENCE_OPEN = re.compile(
    r"^\s*(`{3,}|~{3,})\s*wireframe\s*$", re.IGNORECASE
)
_MEDIA_EMBED = re.compile(
    r"^!\[[^\]]*\]\((?P<target><[^>]+>|[^)]+)\)\s*$", re.IGNORECASE
)
_FENCE_OPEN_ANY = re.compile(r"^ {0,3}(`{3,}|~{3,}).*$")
_BLOCKQUOTE_SPACER = re.compile(r"^ {0,3}(?:>\s*)+$")
# A short labeled proof or context line cites evidence or recalls the task; long ones stay prose so the label
# cannot hide a paragraph from the budget.
_PROOF_LINE = re.compile(
    r"^ {0,3}(?:>\s*)?(?:[-*+]\s+)?[*_]{0,2}"
    r"(?:verified|unverified|limit|grounding|context|before|after|example)"
    r"[*_]{0,2}\s*:[*_]{0,2}\s+\S",
    re.IGNORECASE,
)
MAX_PROOF_LINE_WORDS = 40
# Same-page and theory lines or table rows (16 Nov / 8 Dec 2026): the reply that
# restates the user's point and shows the reasoning was being cut by the length
# limit, so these labelled lines/rows count toward neither budget. Long ones stay
# counted.
_SAME_PAGE_LINE = re.compile(
    r"^(?: {0,3}(?:>\s*)?(?:[-*+]\s+)?[*_`]{0,2}"
    r"(?:got it|plan|concerns|facts|theory|wrong if|sure)"
    r"[*_`]{0,2}\s*:[*_`]{0,2}\s+\S"
    r"| {0,3}\|\s*[*_`]{0,2}"
    r"(?:got it|plan|concerns|facts|theory|wrong if|sure)"
    r"[*_`]{0,2}\s*\|\s*\S.*\|\s*$)",
    re.IGNORECASE,
)
MAX_SAME_PAGE_LINE_WORDS = 60
# Tables, fenced blocks and labelled lines sit outside the prose budget; this
# ceiling counts every word, so a long answer cannot hide in them.
MAX_TOTAL_WORDS = 500
_TABLE_ROW = re.compile(r"^ {0,3}\|.*\|\s*$")
_MEDIA_EXTENSIONS = (
    ".avif",
    ".gif",
    ".jpeg",
    ".jpg",
    ".m4v",
    ".mov",
    ".mp4",
    ".png",
    ".webm",
    ".webp",
)


@dataclass(frozen=True)
class ResponseMeasure:
    total_words: int
    total_nonblank_lines: int
    prose_words: int
    prose_nonblank_lines: int
    blockquote_spacers: int
    blockquote_spacer_words: int
    blockquote_spacer_nonblank_lines: int
    mermaid_blocks: int
    mermaid_words: int
    mermaid_nonblank_lines: int
    wireframe_blocks: int
    wireframe_words: int
    wireframe_nonblank_lines: int
    media_embeds: int
    media_words: int
    media_nonblank_lines: int
    proof_lines: int
    proof_words: int
    reference_entries: int
    reference_words: int
    reference_nonblank_lines: int
    table_rows: int = 0
    table_words: int = 0
    block_words: int = 0

    def violations(self, max_prose_words: int, max_prose_lines: int) -> list[str]:
        violations: list[str] = []
        if self.total_words > MAX_TOTAL_WORDS:
            violations.append("total_words")
        if self.prose_words > max_prose_words:
            violations.append("prose_words")
        if self.prose_nonblank_lines > max_prose_lines:
            violations.append("prose_nonblank_lines")
        return violations

    def result(self, max_prose_words: int, max_prose_lines: int) -> dict[str, Any]:
        violations = self.violations(max_prose_words, max_prose_lines)
        return {
            "ok": not violations,
            "limits": {
                "prose_words": max_prose_words,
                "prose_nonblank_lines": max_prose_lines,
            },
            "counts": asdict(self),
            "excluded": {
                "blockquote_spacers": self.blockquote_spacers,
                "blockquote_spacer_words": self.blockquote_spacer_words,
                "blockquote_spacer_nonblank_lines": self.blockquote_spacer_nonblank_lines,
                "mermaid_blocks": self.mermaid_blocks,
                "mermaid_words": self.mermaid_words,
                "mermaid_nonblank_lines": self.mermaid_nonblank_lines,
                "wireframe_blocks": self.wireframe_blocks,
                "wireframe_words": self.wireframe_words,
                "wireframe_nonblank_lines": self.wireframe_nonblank_lines,
                "table_rows": self.table_rows,
                "table_words": self.table_words,
                "block_words": self.block_words,
                "media_embeds": self.media_embeds,
                "media_words": self.media_words,
                "media_nonblank_lines": self.media_nonblank_lines,
                "proof_lines": self.proof_lines,
                "proof_words": self.proof_words,
                "reference_entries": self.reference_entries,
                "reference_words": self.reference_words,
                "reference_nonblank_lines": self.reference_nonblank_lines,
            },
            "violations": violations,
        }


def _word_count(lines: list[str]) -> int:
    return sum(len(line.split()) for line in lines)


def _nonblank_count(lines: list[str]) -> int:
    return sum(1 for line in lines if line.strip())


def _reference_indices(
    lines: list[str], fence_indices: set[int]
) -> tuple[set[int], int]:
    for heading_index in range(len(lines) - 1, -1, -1):
        if heading_index in fence_indices:
            continue
        if not _REFERENCE_HEADING.fullmatch(lines[heading_index].strip()):
            continue
        body = [line.strip() for line in lines[heading_index + 1 :] if line.strip()]
        if body and all(_REFERENCE_ENTRY.fullmatch(line) for line in body):
            indices = set(range(heading_index, len(lines)))
            if indices & fence_indices:
                continue
            return indices, len(body)
    return set(), 0


def _closed_fence_indices(
    lines: list[str], fence_open: re.Pattern[str]
) -> tuple[set[int], int]:
    indices: set[int] = set()
    blocks = 0
    index = 0
    while index < len(lines):
        match = fence_open.fullmatch(lines[index])
        if not match:
            index += 1
            continue
        fence = match.group(1)
        close_pattern = re.compile(rf"^\s*{re.escape(fence[0])}{{{len(fence)},}}\s*$")
        close_index = index + 1
        while close_index < len(lines) and not close_pattern.fullmatch(lines[close_index]):
            close_index += 1
        if close_index >= len(lines):
            index += 1
            continue
        indices.update(range(index, close_index + 1))
        blocks += 1
        index = close_index + 1
    return indices, blocks


def _fence_indices(lines: list[str]) -> set[int]:
    indices: set[int] = set()
    index = 0
    while index < len(lines):
        match = _FENCE_OPEN_ANY.fullmatch(lines[index])
        if not match:
            index += 1
            continue
        fence = match.group(1)
        close_pattern = re.compile(rf"^ {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}\s*$")
        close_index = index + 1
        while close_index < len(lines) and not close_pattern.fullmatch(lines[close_index]):
            close_index += 1
        if close_index >= len(lines):
            indices.update(range(index, len(lines)))
            break
        indices.update(range(index, close_index + 1))
        index = close_index + 1
    return indices


def _is_media_embed(line: str) -> bool:
    match = _MEDIA_EMBED.fullmatch(line.strip())
    if not match:
        return False
    target = match.group("target").strip("<>").split("#", 1)[0].split("?", 1)[0]
    return target.lower().endswith(_MEDIA_EXTENSIONS) and (
        target.startswith("/") or target.startswith("https://")
    )


def _is_proof_line(line: str) -> bool:
    return bool(_PROOF_LINE.match(line)) and len(line.split()) <= MAX_PROOF_LINE_WORDS


def measure_response(markdown: str) -> ResponseMeasure:
    lines = markdown.splitlines()
    fence_indices = _fence_indices(lines)
    reference_indices, reference_entries = _reference_indices(lines, fence_indices)
    mermaid_indices, mermaid_blocks = _closed_fence_indices(
        lines, _MERMAID_FENCE_OPEN
    )
    wireframe_indices, wireframe_blocks = _closed_fence_indices(
        lines, _WIREFRAME_FENCE_OPEN
    )
    block_indices, _ = _closed_fence_indices(lines, _FENCE_OPEN_ANY)
    block_indices -= mermaid_indices | wireframe_indices
    rows = {index for index, line in enumerate(lines)
            if index not in fence_indices and _TABLE_ROW.fullmatch(line)}
    # A table is at least a header and a separator row.
    table_indices = {index for index in rows if index - 1 in rows or index + 1 in rows}
    blockquote_spacer_indices = {
        index
        for index, line in enumerate(lines)
        if index not in reference_indices
        and index not in mermaid_indices
        and index not in wireframe_indices
        and index not in fence_indices
        and _BLOCKQUOTE_SPACER.fullmatch(line)
    }
    media_indices = {
        index
        for index, line in enumerate(lines)
        if index not in reference_indices
        and index not in mermaid_indices
        and index not in wireframe_indices
        and index not in blockquote_spacer_indices
        and index not in fence_indices
        and _is_media_embed(line)
    }
    proof_indices = {
        index
        for index, line in enumerate(lines)
        if index not in reference_indices
        and index not in mermaid_indices
        and index not in wireframe_indices
        and index not in fence_indices
        and _is_proof_line(line)
    }
    same_page_indices = {
        index
        for index, line in enumerate(lines)
        if index not in fence_indices and index not in reference_indices
        and _SAME_PAGE_LINE.match(line) and len(line.split()) <= MAX_SAME_PAGE_LINE_WORDS
    }
    prose_indices = (
        set(range(len(lines)))
        - same_page_indices
        - reference_indices
        - mermaid_indices
        - wireframe_indices
        - blockquote_spacer_indices
        - media_indices
        - proof_indices
        - block_indices
        - table_indices
    )

    def selected(indices: set[int]) -> list[str]:
        return [lines[index] for index in sorted(indices)]

    prose_lines = selected(prose_indices)
    blockquote_spacer_lines = selected(blockquote_spacer_indices)
    mermaid_lines = selected(mermaid_indices)
    wireframe_lines = selected(wireframe_indices)
    media_lines = selected(media_indices)
    proof_lines = selected(proof_indices)
    reference_lines = selected(reference_indices)
    return ResponseMeasure(
        total_words=_word_count(lines) - _word_count(selected(same_page_indices)),
        total_nonblank_lines=_nonblank_count(lines),
        prose_words=_word_count(prose_lines),
        prose_nonblank_lines=_nonblank_count(prose_lines),
        blockquote_spacers=len(blockquote_spacer_indices),
        blockquote_spacer_words=_word_count(blockquote_spacer_lines),
        blockquote_spacer_nonblank_lines=_nonblank_count(blockquote_spacer_lines),
        mermaid_blocks=mermaid_blocks,
        mermaid_words=_word_count(mermaid_lines),
        mermaid_nonblank_lines=_nonblank_count(mermaid_lines),
        wireframe_blocks=wireframe_blocks,
        wireframe_words=_word_count(wireframe_lines),
        wireframe_nonblank_lines=_nonblank_count(wireframe_lines),
        media_embeds=len(media_indices),
        media_words=_word_count(media_lines),
        media_nonblank_lines=_nonblank_count(media_lines),
        proof_lines=len(proof_indices),
        proof_words=_word_count(proof_lines),
        reference_entries=reference_entries,
        reference_words=_word_count(reference_lines),
        reference_nonblank_lines=_nonblank_count(reference_lines),
        table_rows=len(table_indices),
        table_words=_word_count(selected(table_indices)),
        block_words=_word_count(selected(block_indices)),
    )


def check_response(
    markdown: str,
    max_prose_words: int = DEFAULT_MAX_PROSE_WORDS,
    max_prose_lines: int = DEFAULT_MAX_PROSE_LINES,
) -> dict[str, Any]:
    return measure_response(markdown).result(max_prose_words, max_prose_lines)
