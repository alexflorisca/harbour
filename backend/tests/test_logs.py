import logging
import os

import pytest

from app import logs


@pytest.mark.skipif(os.name == "nt", reason="service.ps1 starts a new log instead")
def test_a_long_log_is_cut_to_its_end_and_writing_carries_on(tmp_path, monkeypatch):
    monkeypatch.setattr(logs, "MAX_BYTES", 1000)
    monkeypatch.setattr(logs, "KEEP_BYTES", 100)
    path = tmp_path / "server.log"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    os.write(fd, b"".join(b"line %d\n" % i for i in range(500)))
    assert logs.trim(fd)
    os.write(fd, b"after\n")
    os.close(fd)
    text = path.read_text()
    assert len(text) < 200 and "line 499\n" in text and text.endswith("after\n") and "line 0\n" not in text


@pytest.mark.skipif(os.name == "nt", reason="service.ps1 starts a new log instead")
def test_a_log_not_opened_for_appending_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(logs, "MAX_BYTES", 10)
    fd = os.open(tmp_path / "x.log", os.O_WRONLY | os.O_CREAT)
    os.write(fd, b"x" * 100)
    assert not logs.trim(fd)
    os.close(fd)


def test_successful_requests_are_left_out_of_the_access_log():
    keep = logs._Failures().filter

    def record(status):
        return logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                                 ("127.0.0.1", "GET", "/api/stats", "1.1", status), None)

    assert not keep(record(200)) and not keep(record(304)) and keep(record(404)) and keep(record(500))
