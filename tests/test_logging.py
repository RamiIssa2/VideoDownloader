import logging

from app.infra.logging_setup import redact, setup_logging


def test_keeps_video_id_and_hides_other_query_values():
    result = redact("see https://www.youtube.com/watch?v=abc123&token=SECRET done")
    assert "v=abc123" in result
    assert "SECRET" not in result


def test_hides_signed_media_path_and_password():
    result = redact(
        "https://x.googlevideo.com/videoplayback/sig/SECRET/ip/1.2.3.4 "
        "https://user:hunter2@example.com/a"
    )
    for secret in ("SECRET", "1.2.3.4", "hunter2"):
        assert secret not in result


def test_hides_headers():
    result = redact("Cookie: SID=abc; HSID=def\nAuthorization: Bearer zzz")
    for secret in ("abc", "def", "zzz"):
        assert secret not in result


def test_log_file_redacts_tracebacks(tmp_path):
    log_file = setup_logging(tmp_path)
    logger = logging.getLogger("app.test")
    try:
        raise ValueError("bad https://example.com/?key=SECRET")
    except ValueError:
        logger.exception("failed")
    for handler in logging.getLogger("app").handlers:
        handler.close()
    text = log_file.read_text(encoding="utf-8")
    assert "ValueError" in text
    assert "SECRET" not in text
