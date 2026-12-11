from routers.labs import _detect_document_content_type


def test_detects_allowlisted_document_signatures():
    assert _detect_document_content_type(b"%PDF-1.7\n") == "application/pdf"
    assert _detect_document_content_type(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert _detect_document_content_type(b"\x89PNG\r\n\x1a\nrest") == "image/png"
    assert _detect_document_content_type(b"RIFF\x00\x00\x00\x00WEBPrest") == "image/webp"
    assert _detect_document_content_type(b"II*\x00rest") == "image/tiff"
    assert _detect_document_content_type(b"\x00\x00\x00\x18ftypheicrest") == "image/heic"


def test_rejects_html_disguised_as_pdf_or_image():
    assert _detect_document_content_type(b"<html><script>alert(1)</script>") is None
    assert _detect_document_content_type(b"not really a png") is None
