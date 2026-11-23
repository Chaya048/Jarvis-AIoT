import pytest

from jarvis.speech import correct_transcript


@pytest.mark.parametrize("heard,expected", [
    ("ถ้า อุณหภูม เกิน 30 องศาให้เปิดไฟแดง", "ถ้า อุณหภูมิ เกิน 30 องศาให้เปิดไฟแดง"),
    ("ท่าอุณภูมเกิน 30 องศา", "ท่าอุณหภูมิเกิน 30 องศา"),
    ("บอร์สอง ออลลาย อยู่ไหม", "บอร์ด 2 ออนไลน์ อยู่ไหม"),
    ("มีกดอะไรตั้งไว้บ้าง", "มีกฎอะไรตั้งไว้บ้าง"),
    ("ขอกราฟ อุณหภูม สิบนาที ละสุด", "ขอกราฟ อุณหภูมิ 10นาที ล่าสุด"),
    ("อุณหภูมิ 10 นาที แล้วสุด", "อุณหภูมิ 10 นาที ล่าสุด"),   # heard in the Docker voice test
    ("ห้องร้อนไหม", "ห้องร้อนไหม"),                     # correct text stays untouched
    ("อุณหภูมิ 25 องศา", "อุณหภูมิ 25 องศา"),           # no double "ิ"
    ("ห้าสิบนาที", "ห้าสิบนาที"),                       # 50, not "ห้า10"
])
def test_correct_transcript(heard, expected):
    assert correct_transcript(heard) == expected
