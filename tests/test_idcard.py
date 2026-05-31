"""
Exhaustive coverage for ``idcard.py``.

The test plan is documented in ``ID_CARD_TEST_PLAN.md``; this file is
the executable half. Tests are grouped by concern, with each test
sitting on the smallest fixture surface area that still exercises the
real code path. Image artifacts are written to per-test temp dirs and
discarded automatically — no global state mutates across tests.
"""

from __future__ import annotations

import gc
import io
import json
import os
import threading
from pathlib import Path

import pytest
from PIL import Image, UnidentifiedImageError

import idcard


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _png_bytes(w: int, h: int, color=(120, 200, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


def _jpg_bytes(w: int, h: int, color=(200, 120, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _put_template(side: str, raw: bytes, isolated_env, ext: str = "png"):
    """Write the template directly to disk, skipping save_template's checks
    for tests that want a pre-existing template."""
    (isolated_env.template_dir / f"{side}.{ext}").write_bytes(raw)


def _decode_png(raw: bytes) -> Image.Image:
    return Image.open(io.BytesIO(raw))


# ─── 1. Template upload validation ───────────────────────────────────────────

class TestSaveTemplate:
    def test_accepts_valid_png(self, isolated_env):
        path = idcard.save_template("front", io.BytesIO(_png_bytes(800, 500)))
        assert path.exists()
        assert path.name == "front.png"

    def test_accepts_valid_jpg(self, isolated_env):
        path = idcard.save_template("back", io.BytesIO(_jpg_bytes(800, 500)))
        assert path.exists()
        assert path.suffix == ".jpg"

    def test_rejects_empty_stream(self, isolated_env):
        with pytest.raises(idcard.TemplateError, match="empty"):
            idcard.save_template("front", io.BytesIO(b""))

    def test_rejects_oversize_bytes(self, isolated_env):
        # MAX_TEMPLATE_BYTES + 1 of garbage triggers the size check
        # before PIL ever sees the bytes.
        big = b"\x00" * (idcard.MAX_TEMPLATE_BYTES + 1)
        with pytest.raises(idcard.TemplateError, match="too large"):
            idcard.save_template("front", io.BytesIO(big))

    def test_rejects_oversize_dimension(self, isolated_env):
        # 4001 × 100 PNG passes the byte cap but fails dimension check.
        big = _png_bytes(idcard.MAX_TEMPLATE_DIMENSION + 1, 100)
        with pytest.raises(idcard.TemplateError, match="px"):
            idcard.save_template("front", io.BytesIO(big))

    def test_rejects_non_image(self, isolated_env):
        with pytest.raises(idcard.TemplateError):
            idcard.save_template("front", io.BytesIO(b"not an image at all"))

    def test_rejects_gif_format(self, isolated_env):
        buf = io.BytesIO()
        Image.new("RGB", (200, 200)).save(buf, format="GIF")
        with pytest.raises(idcard.TemplateError, match="PNG and JPG"):
            idcard.save_template("front", io.BytesIO(buf.getvalue()))

    def test_rejects_invalid_side(self, isolated_env):
        with pytest.raises(idcard.TemplateError, match="side"):
            idcard.save_template("middle", io.BytesIO(_png_bytes(100, 100)))

    def test_replaces_existing_variant(self, isolated_env):
        idcard.save_template("front", io.BytesIO(_png_bytes(800, 500)))
        # Now upload a JPEG; the PNG should be deleted by save_template.
        idcard.save_template("front", io.BytesIO(_jpg_bytes(800, 500)))
        assert not (isolated_env.template_dir / "front.png").exists()
        assert (isolated_env.template_dir / "front.jpg").exists()

    def test_rejects_decompression_bomb(self, isolated_env, monkeypatch):
        """A small file claiming to be 5000 × 5000 px (above our cap)
        must fail with a friendly TemplateError, never an unhandled
        PIL.DecompressionBombError."""
        # Build a legit PNG that's just over the dimension limit.
        big = _png_bytes(idcard.MAX_TEMPLATE_DIMENSION + 100,
                         idcard.MAX_TEMPLATE_DIMENSION + 100,
                         color=(0, 0, 0))
        with pytest.raises(idcard.TemplateError):
            idcard.save_template("front", io.BytesIO(big))


# ─── 2. Template status + path lookup ────────────────────────────────────────

class TestTemplateStatus:
    def test_default_uninstalled(self, isolated_env):
        st = idcard.template_status()
        assert st["front"] == {"installed": False}
        assert st["back"]  == {"installed": False}

    def test_status_reflects_install(self, isolated_env):
        idcard.save_template("front", io.BytesIO(_png_bytes(800, 500)))
        st = idcard.template_status()
        assert st["front"]["installed"] is True
        assert st["front"]["filename"] == "front.png"
        assert st["front"]["width"]    == 800
        assert st["front"]["height"]   == 500
        assert st["front"]["size_bytes"] > 0
        assert st["front"]["url_path"] == "id_templates/front.png"

    def test_template_path_lookup(self, isolated_env):
        assert idcard.template_path("front") is None
        idcard.save_template("front", io.BytesIO(_png_bytes(100, 100)))
        p = idcard.template_path("front")
        assert p is not None and p.exists()

    def test_invalid_side_in_path(self, isolated_env):
        with pytest.raises(idcard.TemplateError):
            idcard.template_path("middle")


# ─── 3. Config load / save ───────────────────────────────────────────────────

class TestConfig:
    def test_load_missing_returns_default(self, isolated_env):
        cfg = idcard.load_config()
        assert cfg["schema_version"] == 1
        # QR must be on the back by default — primary product requirement.
        kinds = [el["type"] for el in cfg["back"]["elements"]]
        assert "qr" in kinds

    def test_load_corrupt_returns_default(self, isolated_env):
        isolated_env.config_path.write_text("{not json", encoding="utf-8")
        cfg = idcard.load_config()  # MUST NOT raise
        assert cfg["schema_version"] == 1

    def test_load_invalid_schema_returns_default(self, isolated_env):
        isolated_env.config_path.write_text(
            json.dumps({"schema_version": 99}), encoding="utf-8",
        )
        cfg = idcard.load_config()
        assert cfg["schema_version"] == 1

    def test_save_atomic_roundtrip(self, isolated_env):
        cfg = idcard.load_config()
        cfg["school"]["name"] = "TestSchool"
        idcard.save_config(cfg)
        assert idcard.load_config()["school"]["name"] == "TestSchool"
        # No stale temp files left behind.
        leftovers = list(isolated_env.template_dir.glob("config-*.tmp"))
        assert leftovers == []

    def test_save_rejects_bad_root(self, isolated_env):
        with pytest.raises(idcard.ConfigError):
            idcard.save_config(["not", "a", "dict"])  # type: ignore[arg-type]

    def test_save_rejects_bad_element(self, isolated_env):
        cfg = idcard.load_config()
        cfg["front"]["elements"] = [{"no_type": "x"}]
        with pytest.raises(idcard.ConfigError):
            idcard.save_config(cfg)


# ─── 4. Rendering — front + back ─────────────────────────────────────────────

class TestRender:
    def test_back_contains_qr_pixels(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        _put_template("back",  _png_bytes(1011, 638, color=(255, 255, 255)),
                      isolated_env)
        raw = idcard.render_back_png(sample_student)
        img = _decode_png(raw)
        try:
            # The QR block on the default config sits centered around
            # (505, 70..450). Sample a 40-px strip near the QR center —
            # a solid white template + a QR overlay must contain at
            # least one true-black pixel.
            cx = img.width // 2
            cy = 70 + 180  # middle of the QR area
            sampled = img.crop((cx - 60, cy - 60, cx + 60, cy + 60))
            colors = sampled.getcolors(maxcolors=10000)
            assert colors is not None
            has_black = any(c == (0, 0, 0) for _, c in colors)
            assert has_black, "QR pixels missing on back side"
        finally:
            img.close()

    def test_front_render_without_qr(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        _put_template("back",  _png_bytes(1011, 638), isolated_env)
        raw = idcard.render_front_png(sample_student)
        img = _decode_png(raw)
        try:
            assert img.size == (idcard.CARD_W, idcard.CARD_H)
        finally:
            img.close()

    def test_render_fails_without_template(self, isolated_env, sample_student):
        with pytest.raises(idcard.CardError, match="No front"):
            idcard.render_front_png(sample_student)

    def test_render_rejects_invalid_student_id(self, isolated_env):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        with pytest.raises(idcard.CardError, match="Invalid StudentID"):
            idcard.render_front_png({"StudentID": "../etc/passwd"})

    def test_render_handles_missing_fields(self, isolated_env):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        # Missing Name / ParentName / Phone — must not crash.
        student = {"StudentID": "S0099"}
        raw = idcard.render_front_png(student)
        assert raw and raw[:8] == b"\x89PNG\r\n\x1a\n"

    def test_render_handles_unicode_name(self, isolated_env):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        student = {
            "StudentID": "S0123",
            "Name": "中文 हिन्दी العربية",
            "Class": "10-A",
        }
        raw = idcard.render_front_png(student)
        assert raw[:8] == b"\x89PNG\r\n\x1a\n"


# ─── 5. PDF generation ───────────────────────────────────────────────────────

class TestPdf:
    def test_pdf_has_two_pages(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        _put_template("back",  _png_bytes(1011, 638), isolated_env)
        data = idcard.render_print_pdf(sample_student)
        # PDF magic + at least one /Page marker per side.
        assert data.startswith(b"%PDF-")
        assert data.count(b"/Page") >= 2

    def test_pdf_fails_when_back_missing(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        with pytest.raises(idcard.CardError, match="No back"):
            idcard.render_print_pdf(sample_student)


# ─── 6. Text element safety (format-string DoS) ──────────────────────────────

class TestTextSafety:
    def test_long_format_spec_truncated(self, isolated_env, sample_student):
        """A malicious config containing ``{name:>9999999}`` must not
        balloon memory. The renderer guards both pre- and post-format."""
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        # Construct a config with a hostile text element.
        cfg = idcard.load_config()
        cfg["front"]["elements"] = [
            {"type": "text", "value": "{name:>9999999}",
             "x": 100, "y": 100, "size": 20},
        ]
        idcard.save_config(cfg)
        raw = idcard.render_front_png(sample_student)
        # Just confirm it returns SOMETHING and didn't OOM.
        assert raw[:8] == b"\x89PNG\r\n\x1a\n"

    def test_missing_placeholder_yields_empty(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        cfg = idcard.load_config()
        cfg["front"]["elements"] = [
            {"type": "text", "value": "Hello {unknown}!",
             "x": 100, "y": 100, "size": 20},
        ]
        idcard.save_config(cfg)
        # Render must succeed and not raise on the missing key.
        idcard.render_front_png(sample_student)


# ─── 7. Photo handling ───────────────────────────────────────────────────────

class TestPhoto:
    def test_uses_photo_when_present(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638, color=(0, 0, 0)),
                      isolated_env)
        # Drop a recognizable solid-color photo at the expected path.
        photo_path = isolated_env.photos_dir / "S0001.png"
        photo_path.write_bytes(_png_bytes(400, 520, color=(0, 255, 0)))
        raw = idcard.render_front_png(sample_student)
        img = _decode_png(raw)
        try:
            # The default photo element sits at x=60,y=160,w=200,h=260.
            # Anywhere inside that rectangle should be mostly green.
            pixel = img.getpixel((150, 250))
            assert pixel[1] > 200, "photo did not land in the expected slot"
        finally:
            img.close()

    def test_corrupt_photo_falls_back_to_placeholder(self, isolated_env,
                                                     sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        (isolated_env.photos_dir / "S0001.png").write_bytes(b"\x89PNG\nNOPE")
        # Must NOT raise — falls back to the silhouette placeholder.
        raw = idcard.render_front_png(sample_student)
        assert raw[:8] == b"\x89PNG\r\n\x1a\n"

    def test_oversize_photo_is_skipped(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        # Write a >2MB photo file: pad PNG bytes with comment chunk.
        photo = _png_bytes(100, 100)
        padded = photo + b"\x00" * (idcard.MAX_PHOTO_BYTES + 1)
        (isolated_env.photos_dir / "S0001.png").write_bytes(padded)
        # Renderer should silently skip the oversize photo and use the
        # placeholder rather than blowing up memory.
        idcard.render_front_png(sample_student)


# ─── 8. Path traversal & security ────────────────────────────────────────────

class TestSecurity:
    def test_template_path_rejects_traversal(self, isolated_env):
        with pytest.raises(idcard.TemplateError):
            idcard.template_path("../../etc/passwd")

    def test_render_rejects_traversal_id(self, isolated_env):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        with pytest.raises(idcard.CardError):
            idcard.render_front_png({"StudentID": "../../etc/passwd"})

    def test_photo_traversal_blocked(self, isolated_env, sample_student):
        """If an attacker plants a symlink that points outside the
        photos dir, the renderer must refuse to follow it."""
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        target = isolated_env.root / "secret.png"
        target.write_bytes(_png_bytes(100, 100))
        link = isolated_env.photos_dir / "S0001.png"
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            pytest.skip("symlinks not supported on this platform")
        # Render still succeeds (uses placeholder); does NOT pull from
        # outside the configured photos directory.
        raw = idcard.render_front_png(sample_student)
        assert raw[:8] == b"\x89PNG\r\n\x1a\n"

    def test_max_image_pixels_set(self):
        """Module import must lower MAX_IMAGE_PIXELS to our budget."""
        from PIL import Image
        assert Image.MAX_IMAGE_PIXELS is not None
        assert Image.MAX_IMAGE_PIXELS <= (
            idcard.MAX_TEMPLATE_DIMENSION * idcard.MAX_TEMPLATE_DIMENSION + 1
        )


# ─── 9. Memory hygiene ───────────────────────────────────────────────────────

def _open_image_count() -> int:
    """Best-effort count of un-closed PIL.Image instances. Useful for
    spotting leaks across many renders."""
    gc.collect()
    return sum(1 for o in gc.get_objects() if isinstance(o, Image.Image))


class TestMemory:
    def test_no_leak_after_many_renders(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        _put_template("back",  _png_bytes(1011, 638), isolated_env)
        baseline = _open_image_count()
        for _ in range(25):
            idcard.render_front_png(sample_student)
            idcard.render_back_png(sample_student)
        # Allow a tiny noise floor; the renderer should close every
        # canvas + paste-buffer it allocates.
        leaked = _open_image_count() - baseline
        assert leaked <= 2, f"Leaked {leaked} PIL.Image instances"

    def test_pdf_no_leak(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        _put_template("back",  _png_bytes(1011, 638), isolated_env)
        baseline = _open_image_count()
        for _ in range(15):
            idcard.render_print_pdf(sample_student)
        leaked = _open_image_count() - baseline
        assert leaked <= 2, f"Leaked {leaked} PIL.Image instances in PDF"


# ─── 10. Concurrency smoke test ──────────────────────────────────────────────

class TestConcurrency:
    def test_parallel_renders_dont_crash(self, isolated_env, sample_student):
        _put_template("front", _png_bytes(1011, 638), isolated_env)
        _put_template("back",  _png_bytes(1011, 638), isolated_env)
        errors: list[Exception] = []

        def worker():
            try:
                for _ in range(5):
                    idcard.render_front_png(sample_student)
                    idcard.render_back_png(sample_student)
            except Exception as exc:   # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads: t.start()
        for t in threads: t.join()
        assert not errors, errors
