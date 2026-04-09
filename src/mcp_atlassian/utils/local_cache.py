"""Local file cache for Confluence pages.

Provides checkout/push workflow: pages are cached locally at
``~/.confluence/pages/{page_id}/`` with raw Confluence storage format
(XHTML) as the source of truth, a markdown preview for quick reference,
and downloaded image attachments for context.

Directory layout per page::

    {page_id}/
        content.xhtml    <- raw storage format (editable, pushed back)
        preview.md       <- markdown preview (read-only)
        meta.json        <- version tracking and conflict detection
        attachments/     <- inline image files for local preview
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def validate_page_id(page_id: str) -> None:
    """Validate that *page_id* is numeric to prevent path traversal.

    Args:
        page_id: The Confluence page ID to validate.

    Raises:
        ValueError: If page_id contains non-numeric characters.
    """
    if not page_id.isdigit():
        msg = (
            f"Invalid page_id '{page_id}': "
            "must be a numeric Confluence page ID."
        )
        raise ValueError(msg)


def get_cache_dir() -> Path:
    """Return the local cache directory, creating it if necessary.

    Returns:
        Path to ``~/.confluence/pages/``.
    """
    cache_dir = Path.home() / ".confluence" / "pages"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def page_dir(page_id: str) -> Path:
    """Return the per-page cache directory, creating it if necessary.

    Args:
        page_id: Confluence page ID.
    """
    validate_page_id(page_id)
    d = get_cache_dir() / page_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def page_content_path(page_id: str) -> Path:
    """Return the XHTML content file path for a page.

    Args:
        page_id: Confluence page ID.
    """
    return page_dir(page_id) / "content.xhtml"


def page_preview_path(page_id: str) -> Path:
    """Return the markdown preview file path for a page.

    Args:
        page_id: Confluence page ID.
    """
    return page_dir(page_id) / "preview.md"


def page_meta_path(page_id: str) -> Path:
    """Return the metadata sidecar path for a page.

    Args:
        page_id: Confluence page ID.
    """
    return page_dir(page_id) / "meta.json"


def page_attachments_dir(page_id: str) -> Path:
    """Return the attachments directory for a page, creating it.

    Args:
        page_id: Confluence page ID.
    """
    d = page_dir(page_id) / "attachments"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_checkout(
    page_id: str,
    title: str,
    raw_content: str,
    preview_markdown: str,
    metadata: dict[str, Any],
) -> Path:
    """Write a checked-out page to local cache.

    Writes the raw XHTML content, a markdown preview, and a JSON
    metadata sidecar.

    Args:
        page_id: Confluence page ID.
        title: Page title.
        raw_content: Page content in Confluence storage format (XHTML).
        preview_markdown: Markdown preview for quick reference.
        metadata: Metadata dict to persist as the sidecar.

    Returns:
        Path to the local XHTML content file.
    """
    validate_page_id(page_id)
    content_path = page_content_path(page_id)
    preview_path = page_preview_path(page_id)
    meta_path = page_meta_path(page_id)

    content_path.write_text(raw_content, encoding="utf-8")

    preview_header = (
        f"<!-- READ-ONLY PREVIEW — edit content.xhtml instead"
        f" | page_id={page_id} | title={title} -->\n"
    )
    preview_path.write_text(
        preview_header + preview_markdown, encoding="utf-8"
    )

    meta_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    logger.info("Checked out page %s to %s", page_id, content_path)
    return content_path


def read_checkout(page_id: str) -> tuple[str, dict[str, Any]]:
    """Read a previously checked-out page from local cache.

    Args:
        page_id: Confluence page ID.

    Returns:
        Tuple of (raw XHTML content, metadata dict).

    Raises:
        FileNotFoundError: If the checkout files do not exist.
    """
    validate_page_id(page_id)
    content_path = page_content_path(page_id)
    meta_path = page_meta_path(page_id)

    if not content_path.exists():
        msg = (
            f"No checkout found for page {page_id}. "
            f"Expected file at {content_path}. "
            "Run confluence_checkout first."
        )
        raise FileNotFoundError(msg)
    if not meta_path.exists():
        msg = (
            f"Metadata sidecar missing for page {page_id}. "
            f"Expected file at {meta_path}. "
            "Run confluence_checkout first."
        )
        raise FileNotFoundError(msg)

    content = content_path.read_text(encoding="utf-8")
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
    metadata["last_push_timestamp"] = (
        datetime.now(timezone.utc).isoformat()
    )
    meta_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
