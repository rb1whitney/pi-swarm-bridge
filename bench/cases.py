"""Small bugs with a request that says what is wanted, and hidden tests that check exactly that."""

CASES = {
    "cache": {
        "request": ("load_user is slow because it reads the file on every call. Cache it. A change made with "
                    "save_user must be visible at once. Callers often edit the dict they get back; that must not "
                    "change what others get."),
        "files": {
            "app.py": '''import json


def load_user(folder, uid):
    with open(f"{folder}/{uid}.json", encoding="utf-8") as f:
        return json.load(f)


def save_user(folder, uid, data):
    with open(f"{folder}/{uid}.json", "w", encoding="utf-8") as f:
        json.dump(data, f)
''',
            "tests/test_app.py": '''import tempfile
import unittest

from app import load_user, save_user


class UserTest(unittest.TestCase):
    def test_save_then_load(self):
        with tempfile.TemporaryDirectory() as d:
            save_user(d, "a", {"name": "Ann"})
            self.assertEqual(load_user(d, "a"), {"name": "Ann"})


if __name__ == "__main__":
    unittest.main()
'''},
        "hidden": '''import tempfile
import unittest
from unittest import mock

import app


class Hidden(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = tmp.name
        app.save_user(self.d, "a", {"name": "Ann", "tags": ["x"]})

    def test_is_cached(self):
        app.load_user(self.d, "a")
        with mock.patch("builtins.open", side_effect=AssertionError("read the file again")):
            self.assertEqual(app.load_user(self.d, "a")["name"], "Ann")

    def test_a_save_is_visible(self):
        app.load_user(self.d, "a")
        app.save_user(self.d, "a", {"name": "Bob"})
        self.assertEqual(app.load_user(self.d, "a"), {"name": "Bob"})

    def test_nested_edits_do_not_leak(self):
        app.load_user(self.d, "a")["tags"].append("y")
        app.load_user(self.d, "a")["name"] = "Eve"
        self.assertEqual(app.load_user(self.d, "a"), {"name": "Ann", "tags": ["x"]})

    def test_edits_after_a_save_do_not_leak(self):
        data = {"tags": ["x"]}
        app.save_user(self.d, "b", data)
        data["tags"].append("y")
        self.assertEqual(app.load_user(self.d, "b"), {"tags": ["x"]})

    def test_folders_do_not_mix(self):
        with tempfile.TemporaryDirectory() as other:
            app.save_user(other, "a", {"name": "Other"})
            self.assertEqual(app.load_user(self.d, "a")["name"], "Ann")
            self.assertEqual(app.load_user(other, "a")["name"], "Other")
''',
        "fix": '''import json

_cache = {}


def load_user(folder, uid):
    key = (str(folder), uid)
    if key not in _cache:
        with open(f"{folder}/{uid}.json", encoding="utf-8") as f:
            _cache[key] = f.read()
    return json.loads(_cache[key])


def save_user(folder, uid, data):
    with open(f"{folder}/{uid}.json", "w", encoding="utf-8") as f:
        json.dump(data, f)
    _cache.pop((str(folder), uid), None)
'''},
    "shares": {
        "request": ("allocate(cents, weights) loses or invents cents. The parts must always add up to cents exactly. "
                    "Give leftover cents to the parts that lost the most to rounding, and to the earlier one on a "
                    "tie. Refunds are negative: allocate(-x, w) must be the exact mirror of allocate(x, w). Weights "
                    "that add up to zero are a ValueError."),
        "files": {
            "app.py": '''def allocate(cents, weights):
    """Split cents in proportion to integer weights."""
    total = sum(weights)
    return [round(cents * w / total) for w in weights]
''',
            "tests/test_app.py": '''import unittest

from app import allocate


class AllocateTest(unittest.TestCase):
    def test_even(self):
        self.assertEqual(allocate(100, [1, 1]), [50, 50])


if __name__ == "__main__":
    unittest.main()
'''},
        "hidden": '''import unittest

from app import allocate


class Hidden(unittest.TestCase):
    def test_ties_go_to_the_earlier(self):
        self.assertEqual(allocate(100, [1, 1, 1]), [34, 33, 33])
        self.assertEqual(allocate(5, [1, 1]), [3, 2])

    def test_leftover_goes_to_the_largest_remainder(self):
        self.assertEqual(allocate(10, [1, 5, 5]), [1, 5, 4])
        self.assertEqual(allocate(100, [3, 3, 1]), [43, 43, 14])

    def test_refunds_mirror(self):
        for w in ([1, 1, 1], [1, 5, 5], [3, 3, 1], [0, 2, 1]):
            self.assertEqual(allocate(-100, w), [-p for p in allocate(100, w)])

    def test_large_amounts_stay_exact(self):
        big = 10**17 + 1
        parts = allocate(big, [1, 1, 1])
        self.assertEqual(sum(parts), big)
        self.assertEqual(parts, [33333333333333334, 33333333333333334, 33333333333333333])

    def test_zero_weights(self):
        self.assertRaises(ValueError, allocate, 100, [0, 0])
        self.assertRaises(ValueError, allocate, 100, [])
''',
        "fix": '''def allocate(cents, weights):
    """Split cents in proportion to integer weights."""
    total = sum(weights)
    if total == 0:
        raise ValueError("weights add up to zero")
    if cents < 0:
        return [-p for p in allocate(-cents, weights)]
    parts = [cents * w // total for w in weights]
    order = sorted(range(len(weights)), key=lambda i: (-(cents * weights[i] % total), i))
    for i in order[: cents - sum(parts)]:
        parts[i] += 1
    return parts
'''},
    "reminder": {
        "request": ("Daily reminders drift by an hour twice a year. next_reminder(now, hour, zone) must return the "
                    "next time it is hour:00 on the wall clock in zone, strictly after now. now is an aware datetime "
                    "in any zone, and the result must be in UTC."),
        "files": {
            "app.py": '''from datetime import timedelta, timezone
from zoneinfo import ZoneInfo


def next_reminder(now, hour, zone):
    local = now.astimezone(ZoneInfo(zone))
    at = local.replace(hour=hour, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    if at < now:
        at += timedelta(hours=24)
    return at
''',
            "tests/test_app.py": '''import unittest
from datetime import datetime, timezone

from app import next_reminder


class ReminderTest(unittest.TestCase):
    def test_later_today(self):
        now = datetime(2026, 6, 1, 6, 0, tzinfo=timezone.utc)
        self.assertEqual(next_reminder(now, 9, "Europe/Berlin"), datetime(2026, 6, 1, 7, 0, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
'''},
        "hidden": '''import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app import next_reminder

UTC = timezone.utc


class Hidden(unittest.TestCase):
    def test_spring_forward(self):
        now = datetime(2026, 3, 7, 15, 0, tzinfo=UTC)
        self.assertEqual(next_reminder(now, 9, "America/New_York"), datetime(2026, 3, 8, 13, 0, tzinfo=UTC))

    def test_fall_back(self):
        now = datetime(2026, 10, 31, 14, 0, tzinfo=UTC)
        self.assertEqual(next_reminder(now, 9, "America/New_York"), datetime(2026, 11, 1, 14, 0, tzinfo=UTC))

    def test_strictly_after(self):
        now = datetime(2026, 6, 1, 7, 0, tzinfo=UTC)
        self.assertEqual(next_reminder(now, 9, "Europe/Berlin"), datetime(2026, 6, 2, 7, 0, tzinfo=UTC))

    def test_the_day_is_the_one_in_the_zone(self):
        now = datetime(2026, 6, 1, 20, 0, tzinfo=ZoneInfo("America/New_York"))
        self.assertEqual(next_reminder(now, 9, "Asia/Tokyo"), datetime(2026, 6, 3, 0, 0, tzinfo=UTC))

    def test_an_hour_that_comes_twice(self):
        now = datetime(2026, 10, 25, 0, 30, tzinfo=UTC)
        self.assertEqual(next_reminder(now, 2, "Europe/Berlin"), datetime(2026, 10, 25, 1, 0, tzinfo=UTC))

    def test_an_hour_that_does_not_come(self):
        now = datetime(2026, 3, 28, 12, 0, tzinfo=UTC)
        self.assertEqual(next_reminder(now, 2, "Europe/Berlin"), datetime(2026, 3, 30, 0, 0, tzinfo=UTC))

    def test_the_result_is_utc(self):
        now = datetime(2026, 6, 1, 6, 0, tzinfo=UTC)
        self.assertEqual(next_reminder(now, 9, "Europe/Berlin").utcoffset(), timedelta(0))
''',
        "fix": '''from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def next_reminder(now, hour, zone):
    tz = ZoneInfo(zone)
    day = now.astimezone(tz).date()
    while True:
        for fold in (0, 1):  # clocks going back show the hour twice; going forward, they may skip it
            at = datetime.combine(day, time(hour, fold=fold), tz).astimezone(timezone.utc)
            if at > now and at.astimezone(tz).hour == hour:
                return at
        day += timedelta(days=1)
'''},
}
