"""Local file cache for Confluence pages.

Provides checkout/push workflow: pages are cached locally at
``~/.confluence/pages/{page_id}.md`` with a metadata sidecar
``{page_id}.meta.json`` for version tracking and conflict detection.
"""

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_HEADER_PATTERN = re.compile(r"^<!-- CONFLUENCE SYNC:.*?-->\r?\n?")

# Matches anchor IDs concatenated with heading text.
# Confluence anchors become e.g. "implementation-planImplementation Plan"
# where the kebab-case slug is prepended to the actual title.
_ANCHOR_HEADING_PATTERN = re.compile(
    r"^([a-z0-9]+(?:-[a-z0-9]+)+)([A-Z0-9])", re.MULTILINE
)

# Matches code blocks that lost their fences during HTML-to-markdown
# conversion. Confluence code macros become e.g.
# "Defaultjavascriptvar x = 1;" where "Default" is the theme and
# "javascript" is the language.
_CODE_BLOCK_LANGUAGES = (
    "javascript|python|java|sql|bash|sh|xml|html|css|json|yaml"
    "|groovy|ruby|php|csharp|typescript|powershell|text|none"
)
_CODE_BLOCK_PATTERN = re.compile(
    rf"Default({_CODE_BLOCK_LANGUAGES})(.*?)(?=\n\n|\Z)",
    re.DOTALL,
)


def validate_page_id(page_id: str) -> None:
    """Validate that *page_id* is numeric to prevent path traversal.

    Args:
        page_id: The Confluence page ID to validate.

    Raises:
        ValueError: If page_id contains non-numeric characters.
    """
    if not page_id.isdigit():
        msg = f"Invalid page_id '{page_id}': must be a numeric Confluence page ID."
        raise ValueError(msg)


def get_cache_dir() -> Path:
    """Return the local cache directory, creating it if necessary.

    Returns:
        Path to ``~/.confluence/pages/``.
    """
    cache_dir = Path.home() / ".confluence" / "pages"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def page_md_path(page_id: str) -> Path:
    """Return the local Markdown file path for a page.

    Args:
        page_id: Confluence page ID.
    """
    validate_page_id(page_id)
    return get_cache_dir() / f"{page_id}.md"


def page_meta_path(page_id: str) -> Path:
    """Return the metadata sidecar path for a page.

    Args:
        page_id: Confluence page ID.
    """
    validate_page_id(page_id)
    return get_cache_dir() / f"{page_id}.meta.json"


def build_header_comment(page_id: str, title: str) -> str:
    """Build the sync header comment prepended to local Markdown files.

    Args:
        page_id: Confluence page ID.
        title: Page title.

    Returns:
        A single-line HTML comment string (no trailing newline).
    """
    return (
        f"<!-- CONFLUENCE SYNC: page_id={page_id}"
        f" | title={title} | DO NOT REMOVE THIS LINE -->"
    )


def strip_header_comment(content: str) -> str:
    """Remove the sync header comment from content before push.

    Only strips a matching header at the very beginning of the string.

    Args:
        content: File content that may start with the sync header.

    Returns:
        Content with the header removed.
    """
    return _HEADER_PATTERN.sub("", content, count=1)


def cleanup_markdown(content: str) -> str:
    """Clean up markdown converted from Confluence storage format.

    Fixes common conversion artifacts:
    - Anchor IDs concatenated with heading text
    - Code blocks missing fences (theme+language prepended to code)

    Args:
        content: Raw markdown from the Confluence converter.

    Returns:
        Cleaned markdown suitable for local editing.
    """

    def _fix_anchor_heading(match: re.Match) -> str:
        # Keep only the actual heading text (the uppercase start)
        return match.group(2)

    content = _ANCHOR_HEADING_PATTERN.sub(_fix_anchor_heading, content)

    def _fix_code_block(match: re.Match) -> str:
        lang = match.group(1)
        code = match.group(2)
        if lang == "none":
            lang = ""
        return f"```{lang}\n{code}\n```"

    content = _CODE_BLOCK_PATTERN.sub(_fix_code_block, content)

    return content


def write_checkout(
    page_id: str,
    title: str,
    content: str,
    metadata: dict[str, Any],
) -> Path:
    """Write a checked-out page to local cache.

    Writes the Markdown file with a sync header and a JSON metadata sidecar.

    Args:
        page_id: Confluence page ID.
        title: Page title.
        content: Page content in Markdown.
        metadata: Metadata dict to persist as the sidecar.

    Returns:
        Path to the local Markdown file.
    """
    validate_page_id(page_id)
    md_path = page_md_path(page_id)
    meta_path = page_meta_path(page_id)

    content = cleanup_markdown(content)
    header = build_header_comment(page_id, title)
    md_path.write_text(f"{header}\n{content}", encoding="utf-8")
    meta_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    logger.info("Checked out page %s to %s", page_id, md_path)
    return md_path


def read_checkout(page_id: str) -> tuple[str, dict[str, Any]]:
    """Read a previously checked-out page from local cache.

    Args:
        page_id: Confluence page ID.

    Returns:
        Tuple of (content with header stripped, metadata dict).

    Raises:
        FileNotFoundError: If the checkout files do not exist.
    """
    validate_page_id(page_id)
    md_path = page_md_path(page_id)
    meta_path = page_meta_path(page_id)

    if not md_path.exists():
        msg = (
            f"No checkout found for page {page_id}. "
            f"Expected file at {md_path}. Run confluence_checkout first."
        )
        raise FileNotFoundError(msg)
    if not meta_path.exists():
        msg = (
            f"Metadata sidecar missing for page {page_id}. "
            f"Expected file at {meta_path}. Run confluence_checkout first."
        )
        raise FileNotFoundError(msg)

    content = md_path.read_text(encoding="utf-8")
    content = strip_header_comment(content)

    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    return content, metadata


def update_meta_version(page_id: str, new_version: int) -> None:
    """Update the version number in the metadata sidecar after a push.

    Args:
        page_id: Confluence page ID.
        new_version: The new version number from Confluence.
    """
    validate_page_id(page_id)
    meta_path = page_meta_path(page_id)
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    metadata["version"] = new_version
    metadata["last_push_timestamp"] = datetime.now(timezone.utc).isoformat()
    meta_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
