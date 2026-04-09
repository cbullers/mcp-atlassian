"""Unit tests for the local cache utility module."""

import json
from pathlib import Path

import pytest

from src.mcp_atlassian.utils.local_cache import (
    get_cache_dir,
    page_attachments_dir,
    page_content_path,
    page_dir,
    page_meta_path,
    page_preview_path,
    read_checkout,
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


class TestPageDir:
    def test_creates_page_directory(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        d = page_dir("123")
        assert d.exists()
        assert d.name == "123"
        assert d.parent.name == "pages"


class TestPagePaths:
    def test_content_path(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        path = page_content_path("123")
        assert path.name == "content.xhtml"
        assert path.parent.name == "123"

    def test_preview_path(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        path = page_preview_path("123")
        assert path.name == "preview.md"
        assert path.parent.name == "123"

    def test_meta_path(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        path = page_meta_path("123")
        assert path.name == "meta.json"
        assert path.parent.name == "123"

    def test_attachments_dir(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        d = page_attachments_dir("123")
        assert d.exists()
        assert d.name == "attachments"
        assert d.parent.name == "123"


class TestWriteAndReadCheckout:
    @pytest.fixture
    def cache_env(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        return tmp_path

    def test_write_creates_files(self, cache_env):
        metadata = {"page_id": "42", "title": "Test", "version": 1}
        content_path = write_checkout(
            "42", "Test", "<p>Hello</p>", "# Hello", metadata
        )
        assert content_path.exists()
        assert page_preview_path("42").exists()
        assert page_meta_path("42").exists()

    def test_write_stores_raw_xhtml(self, cache_env):
        metadata = {"page_id": "42", "title": "Test", "version": 1}
        content_path = write_checkout(
            "42", "Test", "<p>Hello</p>", "# Hello", metadata
        )
        content = content_path.read_text(encoding="utf-8")
        assert content == "<p>Hello</p>"

    def test_preview_has_readonly_header(self, cache_env):
        metadata = {"page_id": "42", "title": "Test", "version": 1}
        write_checkout("42", "Test", "<p>Hello</p>", "# Hello", metadata)
        preview = page_preview_path("42").read_text(encoding="utf-8")
        assert "READ-ONLY PREVIEW" in preview
        assert "# Hello" in preview

    def test_read_returns_raw_xhtml(self, cache_env):
        xhtml = '<ac:structured-macro ac:name="code"><p>test</p></ac:structured-macro>'
        metadata = {"page_id": "42", "title": "Test", "version": 3}
        write_checkout("42", "Test", xhtml, "preview", metadata)
        content, meta = read_checkout("42")
        assert content == xhtml
        assert meta["version"] == 3

    def test_read_missing_file_raises(self, cache_env):
        with pytest.raises(FileNotFoundError, match="No checkout found"):
            read_checkout("99999")

    def test_overwrite_existing(self, cache_env):
        metadata = {"page_id": "42", "title": "Test", "version": 1}
        write_checkout("42", "Test", "<p>Old</p>", "old", metadata)
        metadata["version"] = 2
        write_checkout("42", "Test", "<p>New</p>", "new", metadata)
        content, meta = read_checkout("42")
        assert content == "<p>New</p>"
        assert meta["version"] == 2


class TestUpdateMetaVersion:
    def test_updates_version(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        metadata = {"page_id": "42", "title": "Test", "version": 1}
        write_checkout("42", "Test", "<p>Hello</p>", "preview", metadata)

        update_meta_version("42", 5)

        meta = json.loads(
            page_meta_path("42").read_text(encoding="utf-8")
        )
        assert meta["version"] == 5
        assert "last_push_timestamp" in meta
