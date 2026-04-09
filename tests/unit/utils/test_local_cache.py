"""Unit tests for the local cache utility module."""

import json
from pathlib import Path

import pytest

from src.mcp_atlassian.utils.local_cache import (
    build_header_comment,
    cleanup_markdown,
    get_cache_dir,
    page_md_path,
    page_meta_path,
    read_checkout,
    strip_header_comment,
    update_meta_version,
    validate_page_id,
    write_checkout,
)


class TestValidatePageId:
    def test_valid_numeric_id(self):
        validate_page_id("123456789")

    def test_rejects_non_numeric(self):
        with pytest.raises(ValueError, match="must be a numeric"):
            validate_page_id("abc")

    def test_rejects_path_traversal(self):
        with pytest.raises(ValueError, match="must be a numeric"):
            validate_page_id("../../etc/passwd")

    def test_rejects_empty_string(self):
        with pytest.raises(ValueError, match="must be a numeric"):
            validate_page_id("")


class TestGetCacheDir:
    def test_returns_path_under_home(self):
        cache_dir = get_cache_dir()
        assert cache_dir == Path.home() / ".confluence" / "pages"

    def test_creates_directory(self, tmp_path, monkeypatch):
        fake_home = tmp_path / "fakehome"
        monkeypatch.setattr(Path, "home", lambda: fake_home)
        cache_dir = get_cache_dir()
        assert cache_dir.exists()
        assert cache_dir.is_dir()


class TestPagePaths:
    def test_md_path(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        path = page_md_path("123")
        assert path.name == "123.md"
        assert ".confluence" in str(path)

    def test_meta_path(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        path = page_meta_path("123")
        assert path.name == "123.meta.json"


class TestHeaderComment:
    def test_build_header(self):
        header = build_header_comment("123", "My Page")
        assert "page_id=123" in header
        assert "title=My Page" in header
        assert "DO NOT REMOVE" in header
        assert header.startswith("<!--")
        assert header.endswith("-->")

    def test_strip_header(self):
        header = build_header_comment("123", "My Page")
        content = f"{header}\n# Hello\n\nBody text"
        stripped = strip_header_comment(content)
        assert stripped == "# Hello\n\nBody text"

    def test_strip_no_header(self):
        content = "# Hello\n\nBody text"
        assert strip_header_comment(content) == content

    def test_strip_only_first_line(self):
        header = build_header_comment("123", "My Page")
        content = f"{header}\nSome text\n{header}\nMore text"
        stripped = strip_header_comment(content)
        assert stripped.startswith("Some text")
        assert "CONFLUENCE SYNC" in stripped  # second header remains


class TestCleanupMarkdown:
    def test_strips_anchor_from_heading(self):
        content = "implementation-planImplementation Plan\n------"
        result = cleanup_markdown(content)
        assert result.startswith("Implementation Plan")
        assert "implementation-plan" not in result

    def test_strips_anchor_from_setext_heading(self):
        content = (
            "background-infoBackground Info\n"
            "------------------------------\n"
        )
        result = cleanup_markdown(content)
        assert result.startswith("Background Info")

    def test_preserves_normal_headings(self):
        content = "## Normal Heading\n\nSome text"
        assert cleanup_markdown(content) == content

    def test_preserves_kebab_case_in_non_heading_context(self):
        # A kebab-case word followed by lowercase should NOT be stripped
        content = "use my-variable here"
        assert cleanup_markdown(content) == content

    def test_fixes_code_block_with_language(self):
        content = "Defaultjavascriptvar x = 1;\nvar y = 2;"
        result = cleanup_markdown(content)
        assert result.startswith("```javascript")
        assert "var x = 1;" in result
        assert result.strip().endswith("```")
        assert "Default" not in result

    def test_fixes_code_block_none_language(self):
        content = "DefaultnoneQLI (Quote Line Item)"
        result = cleanup_markdown(content)
        assert result.startswith("```\n")
        assert "QLI (Quote Line Item)" in result
        assert "Default" not in result

    def test_preserves_non_code_text(self):
        content = "This is a normal paragraph with no code."
        assert cleanup_markdown(content) == content

    def test_multiple_anchors_and_code_blocks(self):
        content = (
            "my-headingMy Heading\n"
            "----------\n\n"
            "Some text\n\n"
            "Defaultjavascriptconsole.log('hi');\n\n"
            "another-sectionAnother Section\n"
            "----------\n"
        )
        result = cleanup_markdown(content)
        assert "my-heading" not in result
        assert "My Heading" in result
        assert "```javascript" in result
        assert "another-section" not in result
        assert "Another Section" in result


class TestWriteAndReadCheckout:
    @pytest.fixture
    def cache_env(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        return tmp_path

    def test_write_creates_files(self, cache_env):
        metadata = {
            "page_id": "42",
            "title": "Test",
            "version": 1,
        }
        md_path = write_checkout("42", "Test", "# Hello", metadata)
        assert md_path.exists()
        assert page_meta_path("42").exists()

    def test_write_prepends_header(self, cache_env):
        metadata = {"page_id": "42", "title": "Test", "version": 1}
        md_path = write_checkout("42", "Test", "# Hello", metadata)
        content = md_path.read_text(encoding="utf-8")
        assert content.startswith("<!-- CONFLUENCE SYNC:")
        assert "# Hello" in content

    def test_read_strips_header(self, cache_env):
        metadata = {"page_id": "42", "title": "Test", "version": 1}
        write_checkout("42", "Test", "# Hello", metadata)
        content, meta = read_checkout("42")
        assert content == "# Hello"
        assert meta["version"] == 1

    def test_read_missing_file_raises(self, cache_env):
        with pytest.raises(FileNotFoundError, match="No checkout found"):
            read_checkout("99999")

    def test_overwrite_existing(self, cache_env):
        metadata = {"page_id": "42", "title": "Test", "version": 1}
        write_checkout("42", "Test", "# Old", metadata)
        metadata["version"] = 2
        write_checkout("42", "Test", "# New", metadata)
        content, meta = read_checkout("42")
        assert content == "# New"
        assert meta["version"] == 2


class TestUpdateMetaVersion:
    def test_updates_version(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        metadata = {"page_id": "42", "title": "Test", "version": 1}
        write_checkout("42", "Test", "# Hello", metadata)

        update_meta_version("42", 5)

        meta = json.loads(page_meta_path("42").read_text(encoding="utf-8"))
        assert meta["version"] == 5
        assert "last_push_timestamp" in meta
