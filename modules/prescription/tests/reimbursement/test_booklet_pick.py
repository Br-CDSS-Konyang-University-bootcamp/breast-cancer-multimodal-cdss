"""시행일 전에 올라온 책자는 받아만 두고, 시행된 책자 중 가장 늦은 것을 쓴다 (2026-12-01 D).

2026-11-01판은 10-29에 올라왔다. 그날 바로 바꾸면 옛 행은 색인에서 지워지고, 새 공고로 바뀐 행은 시행일 전이라
검색에서 빠져 며칠 동안 행이 사라진다. PDF 없이 파일 이름만으로 시험한다.
"""
from datetime import date

from src.reimbursement.pipeline import pick_booklet


def _touch(raw, *names):
    for n in names:
        (raw / n).write_bytes(b"%PDF-1.4\n")


def test_waits_for_effective_date(tmp_path):
    _touch(tmp_path, "공고책자_20261001.pdf", "공고책자_20261101.pdf")
    current, waiting = pick_booklet(tmp_path, date(2026, 10, 29))
    assert current.name == "공고책자_20261001.pdf"
    assert waiting.name == "공고책자_20261101.pdf"


def test_switches_on_effective_date(tmp_path):
    _touch(tmp_path, "공고책자_20261001.pdf", "공고책자_20261101.pdf")
    for today in (date(2026, 11, 1), date(2026, 11, 15)):
        current, waiting = pick_booklet(tmp_path, today)
        assert current.name == "공고책자_20261101.pdf" and waiting is None


def test_only_future_booklet_is_still_returned_as_waiting(tmp_path):
    # 처음 받는 PC: 시행된 책자가 없으면 current는 없고, 파이프라인이 기다리는 책자를 경고와 함께 쓴다
    _touch(tmp_path, "공고책자_20261201.pdf")
    current, waiting = pick_booklet(tmp_path, date(2026, 11, 30))
    assert current is None and waiting.name == "공고책자_20261201.pdf"


def test_no_booklet(tmp_path):
    assert pick_booklet(tmp_path, date(2026, 12, 1)) == (None, None)
