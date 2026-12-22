"""Ten bugs with odd corners. Each request says what the corners should do, and the hidden tests check only that."""

TEST = '''import unittest

import app


class T(unittest.TestCase):
{body}

if __name__ == "__main__":
    unittest.main()
'''


def tests(body):
    return TEST.replace("{body}", "".join(f"    {line}\n" if line else "\n" for line in body.strip("\n").split("\n")))


def case(request, code, visible, hidden, fix):
    return {"request": " ".join(request.split()), "hidden": tests(hidden), "fix": fix.lstrip("\n"),
            "files": {"app.py": code.lstrip("\n"), "tests/test_app.py": tests(visible)}}


TRICKY = {
    "csvline": case('''
split_fields(line) breaks when a quoted field holds a comma. Support quoted fields: inside quotes a comma is text and
a doubled quote is one quote. Spaces are kept as they are. A quote only opens a field as its very first character;
anywhere else in an unquoted field it is plain text. A quote that is never closed, or any text between a closing quote
and the next comma, is a ValueError. An empty line is one empty field.
''', '''
def split_fields(line):
    return line.split(",")
''', '''
def test_plain(self):
    self.assertEqual(app.split_fields("a,b"), ["a", "b"])
''', '''
def test_quoted(self):
    self.assertEqual(app.split_fields('a,"b,c",d'), ["a", "b,c", "d"])
    self.assertEqual(app.split_fields('"say ""hi""",x'), ['say "hi"', "x"])
    self.assertEqual(app.split_fields('"",""""'), ["", '"'])

def test_spaces_and_inner_quotes(self):
    self.assertEqual(app.split_fields(' a , "b"'), [" a ", ' "b"'])
    self.assertEqual(app.split_fields('5" pipe,x'), ['5" pipe', "x"])

def test_empty(self):
    self.assertEqual(app.split_fields(""), [""])
    self.assertEqual(app.split_fields("a,"), ["a", ""])
    self.assertEqual(app.split_fields(",,"), ["", "", ""])

def test_broken(self):
    for line in ('"abc', 'a,"b', '"a"b,c', '"a" ,b', '"a""'):
        with self.assertRaises(ValueError, msg=line):
            app.split_fields(line)
''', '''
def split_fields(line):
    out, i = [], 0
    while True:
        if line[i:i + 1] == '"':
            text, i = "", i + 1
            while True:
                end = line.find('"', i)
                if end < 0:
                    raise ValueError("a quote is never closed")
                text, i = text + line[i:end], end + 1
                if line[i:i + 1] != '"':
                    break
                text, i = text + '"', i + 1
            if i < len(line) and line[i] != ",":
                raise ValueError("text after a closing quote")
        else:
            end = line.find(",", i)
            end = len(line) if end < 0 else end
            text, i = line[i:end], end
        out.append(text)
        if i >= len(line):
            return out
        i += 1
'''),
    "cachettl": case('''
Cache grows forever and never expires anything. Cache(size, ttl, clock) holds at most size entries. An entry is gone
once ttl seconds have passed since it was last set, so at exactly ttl it is gone; reading does not extend that. When a
new key does not fit, first drop entries that have expired, and only if none has, the one least recently used. Both
get and set count as use. get(key, default=None) must tell a stored None from a missing key: it returns default only
when the key is missing or expired.
''', '''
class Cache:
    def __init__(self, size, ttl, clock):
        self.size, self.ttl, self.clock = size, ttl, clock
        self.data = {}

    def set(self, key, value):
        self.data[key] = value

    def get(self, key, default=None):
        return self.data.get(key) or default
''', '''
def test_set_get(self):
    c = app.Cache(2, 10, lambda: 0)
    c.set("a", 1)
    self.assertEqual(c.get("a"), 1)
''', '''
def make(self, size=2, ttl=10):
    self.now = 0
    return app.Cache(size, ttl, lambda: self.now)

def test_falsy_values(self):
    c = self.make()
    c.set("a", None)
    c.set("b", 0)
    self.assertIsNone(c.get("a", "no"))
    self.assertEqual(c.get("b", "no"), 0)
    self.assertEqual(c.get("c", "no"), "no")

def test_expiry_counts_from_the_last_set(self):
    c = self.make()
    c.set("a", 1)
    self.now = 9
    self.assertEqual(c.get("a"), 1)
    self.now = 10
    self.assertIsNone(c.get("a"))
    c.set("a", 2)
    self.now = 19
    self.assertEqual(c.get("a"), 2)

def test_least_recently_used(self):
    c = self.make()
    c.set("a", 1)
    c.set("b", 2)
    c.get("a")
    c.set("c", 3)
    self.assertEqual((c.get("a"), c.get("b"), c.get("c")), (1, None, 3))

def test_overwriting_is_use_and_drops_nothing(self):
    c = self.make()
    c.set("a", 1)
    c.set("b", 2)
    c.set("a", 3)
    self.assertEqual((c.get("b"), c.get("a")), (2, 3))
    c.get("b")
    c.set("a", 4)
    c.set("c", 5)
    self.assertEqual((c.get("a"), c.get("b"), c.get("c")), (4, None, 5))

def test_expired_goes_before_the_least_recently_used(self):
    c = self.make()
    c.set("old", 1)
    self.now = 5
    c.set("live", 2)
    self.now = 9
    c.get("old")
    self.now = 11
    c.set("new", 3)
    self.assertEqual((c.get("old"), c.get("live"), c.get("new")), (None, 2, 3))
''', '''
class Cache:
    def __init__(self, size, ttl, clock):
        self.size, self.ttl, self.clock = size, ttl, clock
        self.data = {}

    def set(self, key, value):
        now = self.clock()
        if self.data.pop(key, None) is None and len(self.data) >= self.size:
            live = {k: v for k, v in self.data.items() if now - v[1] < self.ttl}
            if len(live) == len(self.data) and live:
                live.pop(next(iter(live)))
            self.data = live
        self.data[key] = (value, now)

    def get(self, key, default=None):
        found = self.data.pop(key, None)
        if found is None or self.clock() - found[1] >= self.ttl:
            return default
        self.data[key] = found
        return found[0]
'''),
    "bookings": case('''
merge(bookings) misses overlaps when the list is not sorted or one booking lies inside another. Bookings are (start,
end) pairs. Return the merged ones as a sorted list of tuples. Bookings that only touch, like (1, 2) and (2, 3), stay
separate. A booking of length zero is ignored, wherever it is. An end before its start is a ValueError. The caller's
list must not change, and any iterable must work.
''', '''
def merge(bookings):
    out = []
    for start, end in bookings:
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], end)
        else:
            out.append((start, end))
    return out
''', '''
def test_overlap(self):
    self.assertEqual(app.merge([(1, 3), (2, 4)]), [(1, 4)])
''', '''
def test_order_and_inside(self):
    self.assertEqual(app.merge([(5, 6), (1, 9), (2, 3)]), [(1, 9)])
    self.assertEqual(app.merge([(4, 6), (1, 3)]), [(1, 3), (4, 6)])

def test_touching_stays_separate(self):
    self.assertEqual(app.merge([(2, 3), (1, 2)]), [(1, 2), (2, 3)])
    self.assertEqual(app.merge([(1, 2), (2, 4), (3, 5)]), [(1, 2), (2, 5)])

def test_zero_length(self):
    self.assertEqual(app.merge([(1, 1)]), [])
    self.assertEqual(app.merge([(1, 5), (3, 3), (5, 5), (7, 8)]), [(1, 5), (7, 8)])

def test_backwards(self):
    self.assertRaises(ValueError, app.merge, [(1, 2), (5, 4)])

def test_input(self):
    given = [[5, 6], [1, 3], [2, 4]]
    self.assertEqual(app.merge(given), [(1, 4), (5, 6)])
    self.assertEqual(given, [[5, 6], [1, 3], [2, 4]])
    self.assertEqual(app.merge(b for b in [(2, 4), (1, 3)]), [(1, 4)])
    self.assertEqual(app.merge([]), [])
''', '''
def merge(bookings):
    found = []
    for start, end in bookings:
        if end < start:
            raise ValueError("a booking ends before it starts")
        if end > start:
            found.append((start, end))
    out = []
    for start, end in sorted(found):
        if out and start < out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out
'''),
    "versions": case('''
sort_versions(list) puts 1.10.0 before 1.9.0. Sort by Semantic Versioning 2.0.0 precedence, lowest first: a
pre-release comes before its release, and its dot-separated parts are compared one by one as the spec says. Build
metadata after + does not count, and versions that are equal in precedence keep the order they came in. Return a new
list of the same strings.
''', '''
def sort_versions(versions):
    return sorted(versions)
''', '''
def test_simple(self):
    self.assertEqual(app.sort_versions(["2.0.0", "1.0.0"]), ["1.0.0", "2.0.0"])
''', '''
def test_numbers(self):
    self.assertEqual(app.sort_versions(["1.10.0", "1.9.0", "1.9.10", "1.9.9"]), ["1.9.0", "1.9.9", "1.9.10", "1.10.0"])

def test_the_order_in_the_spec(self):
    want = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta", "1.0.0-beta.2", "1.0.0-beta.11",
            "1.0.0-rc.1", "1.0.0"]
    self.assertEqual(app.sort_versions(want[::-1]), want)

def test_numeric_before_text_and_case(self):
    self.assertEqual(app.sort_versions(["1.0.0-a", "1.0.0-999", "1.0.0-B"]), ["1.0.0-999", "1.0.0-B", "1.0.0-a"])

def test_hyphens_belong_to_the_part(self):
    self.assertEqual(app.sort_versions(["1.0.0-x-2", "1.0.0-x-10", "1.0.0"]), ["1.0.0-x-10", "1.0.0-x-2", "1.0.0"])

def test_build_metadata(self):
    given = ["1.0.0+b", "1.0.0+a", "1.0.0-rc+z", "1.0.0-rc+a-1"]
    self.assertEqual(app.sort_versions(given), ["1.0.0-rc+z", "1.0.0-rc+a-1", "1.0.0+b", "1.0.0+a"])
    self.assertEqual(given[0], "1.0.0+b")
''', '''
def _key(version):
    core, _, pre = version.partition("+")[0].partition("-")
    parts = [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")] if pre else []
    return [int(n) for n in core.split(".")], not pre, parts


def sort_versions(versions):
    return sorted(versions, key=_key)
'''),
    "retry": case('''
retry(fn, times, wait, sleep) gives up too early and hides errors. Call fn at most times times and return its first
result, also when that result is None or False. Between two attempts call sleep: first with wait, then double it each
time. Never sleep after the last attempt. Retry only on OSError, except FileNotFoundError; anything else is raised at
once. When all attempts fail, raise the last error itself. times below 1 is a ValueError, and fn is not called then.
''', '''
def retry(fn, times, wait, sleep):
    for _ in range(times - 1):
        try:
            result = fn()
            if result:
                return result
        except Exception:
            sleep(wait)
    return None
''', '''
def test_first_try(self):
    self.assertEqual(app.retry(lambda: 5, 3, 1, lambda s: None), 5)
''', '''
def go(self, results, times=3, wait=1):
    self.slept, self.calls, left = [], 0, list(results)

    def fn():
        self.calls += 1
        r = left.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r
    return app.retry(fn, times, wait, self.slept.append)

def test_falsy_results(self):
    for value in (None, False, 0):
        self.assertIs(self.go([value, "again"]), value)
        self.assertEqual((self.calls, self.slept), (1, []))

def test_waits_double(self):
    self.assertEqual(self.go([OSError(), TimeoutError(), OSError(), "ok"], times=4, wait=2), "ok")
    self.assertEqual(self.slept, [2, 4, 8])

def test_the_last_error_and_no_last_sleep(self):
    last = ConnectionError("last")
    with self.assertRaises(ConnectionError) as got:
        self.go([OSError("first"), OSError(), last])
    self.assertIs(got.exception, last)
    self.assertEqual((self.calls, self.slept), (3, [1, 2]))

def test_what_is_not_retried(self):
    for error in (ValueError(), FileNotFoundError(), KeyboardInterrupt()):
        with self.assertRaises(type(error)):
            self.go([error, "ok"])
        self.assertEqual((self.calls, self.slept), (1, []))

def test_times(self):
    for times in (0, -1):
        with self.assertRaises(ValueError):
            self.go(["ok"], times=times)
        self.assertEqual(self.calls, 0)
    self.assertEqual(self.go(["ok"], times=1), "ok")
''', '''
def retry(fn, times, wait, sleep):
    if times < 1:
        raise ValueError("times must be at least 1")
    for left in range(times - 1, -1, -1):
        try:
            return fn()
        except FileNotFoundError:
            raise
        except OSError:
            if not left:
                raise
        sleep(wait)
        wait *= 2
'''),
    "upload": case('''
target(root, name) lets an upload escape its folder. It must return the resolved Path of name inside root, and raise
ValueError for everything that ends up outside: with .., with an absolute path, or through a symlink inside root that
points elsewhere. A folder next to root whose name merely starts the same is outside. name must not be root itself, so
an empty name or "." is a ValueError too. Subfolders are fine, .. is fine as long as the result is inside, and the
file need not exist. root itself may be a symlink.
''', '''
from pathlib import Path


def target(root, name):
    path = Path(root) / name
    if ".." in str(name).split("/")[0]:
        raise ValueError("outside")
    return path
''', '''
def test_plain(self):
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        self.assertEqual(app.target(d, "a.txt"), Path(d).resolve() / "a.txt")
''', '''
def setUp(self):
    import tempfile
    from pathlib import Path
    tmp = tempfile.TemporaryDirectory()
    self.addCleanup(tmp.cleanup)
    self.top = Path(tmp.name).resolve()
    self.root = self.top / "data"
    (self.root / "sub").mkdir(parents=True)
    (self.top / "database").mkdir()

def bad(self, *names):
    for name in names:
        with self.assertRaises(ValueError, msg=repr(name)):
            app.target(self.root, name)

def test_inside(self):
    self.assertEqual(app.target(self.root, "sub/new/a.txt"), self.root / "sub/new/a.txt")
    self.assertEqual(app.target(str(self.root), "sub/../a.txt"), self.root / "a.txt")
    self.assertEqual(app.target(self.root, "..a"), self.root / "..a")

def test_outside(self):
    self.bad("../x", "sub/../../x", "/etc/passwd", "../database/x", str(self.top / "database" / "x"))

def test_root_itself(self):
    self.bad("", ".", "sub/..", str(self.root))

def test_symlinks(self):
    (self.root / "out").symlink_to(self.top / "database")
    (self.root / "in").symlink_to(self.root / "sub")
    self.bad("out/x", "out")
    self.assertEqual(app.target(self.root, "in/x"), self.root / "sub" / "x")

def test_root_is_a_symlink(self):
    link = self.top / "link"
    link.symlink_to(self.root)
    self.assertEqual(app.target(link, "a"), self.root / "a")
''', '''
from pathlib import Path


def target(root, name):
    root = Path(root).resolve()
    path = (root / name).resolve()
    if root not in path.parents:
        raise ValueError(f"{name!r} is not inside the folder")
    return path
'''),
    "limiter": case('''
Limiter lets bursts through at the turn of the minute, because it counts per fixed minute. allow(user, now) must
return True only if that user then has at most limit allowed calls in every span of window seconds. A refused call
does not count. A call exactly window seconds after another is in a new span. Users do not affect each other. now can
arrive slightly out of order, up to a few seconds earlier than before; the rule must still hold for every span, and a
call that would break it for calls already allowed later is refused.
''', '''
class Limiter:
    def __init__(self, limit, window=60):
        self.limit, self.window, self.counts = limit, window, {}

    def allow(self, user, now):
        key = (user, int(now // self.window))
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key] <= self.limit
''', '''
def test_limit(self):
    x = app.Limiter(1)
    self.assertEqual([x.allow("a", 0), x.allow("a", 1)], [True, False])
''', '''
def run_calls(self, limit, *times):
    x = app.Limiter(limit, 60)
    return [x.allow("a", t) for t in times]

def test_no_burst_at_the_turn(self):
    self.assertEqual(self.run_calls(2, 58, 59, 60, 61, 117.5, 118, 119), [True, True, False, False, False, True, True])

def test_refused_calls_do_not_count(self):
    self.assertEqual(self.run_calls(1, 0, 30, 59, 60, 119, 120), [True, False, False, True, False, True])

def test_users(self):
    x = app.Limiter(1, 60)
    self.assertEqual([x.allow("a", 0), x.allow("b", 0), x.allow("a", 1)], [True, True, False])

def test_out_of_order(self):
    self.assertEqual(self.run_calls(2, 100, 101, 99), [True, True, False])
    self.assertEqual(self.run_calls(2, 100, 98, 99), [True, True, False])

def test_an_early_call_counts_from_its_own_time(self):
    self.assertEqual(self.run_calls(1, 62, 60, 121, 122), [True, False, False, True])
    self.assertEqual(self.run_calls(2, 0, 62, 59, 61), [True, True, True, False])
''', '''
class Limiter:
    def __init__(self, limit, window=60):
        self.limit, self.window, self.calls = limit, window, {}

    def allow(self, user, now):
        near = sorted([t for t in self.calls.get(user, []) if t > now - 3 * self.window] + [now])
        for i, start in enumerate(near):
            if sum(t - start < self.window for t in near[i:]) > self.limit:
                return False
        self.calls[user] = near
        return True
'''),
    "amount": case('''
parse_amount(text) returns cents as an int, but reads "1.234,56" wrongly. Both . and , can be the decimal or the
thousands separator. One or two digits after the last separator are the decimals; exactly three digits after it mean
it separates thousands. Thousands must be grouped in threes with one kind of separator, which is not the decimal one,
and the first group has one to three digits. A minus in front or parentheses around it make it negative, not both.
Spaces around it are fine. Digits before the decimals may be missing, as in ".5". Everything else is a ValueError.
''', '''
def parse_amount(text):
    return round(float(text.replace(",", "")) * 100)
''', '''
def test_simple(self):
    self.assertEqual(app.parse_amount("1,234.56"), 123456)
''', '''
def test_both_styles(self):
    for text, cents in (("1.234,56", 123456), ("1,234,567.8", 123456780), ("1.234.567", 123456700), ("1,234", 123400),
                        ("12", 1200), ("1,5", 150), ("0.07", 7), (".5", 50), (",25", 25), ("1234.5", 123450)):
        self.assertEqual(app.parse_amount(text), cents, text)

def test_exact(self):
    self.assertEqual(app.parse_amount("90071992547409.93"), 9007199254740993)

def test_negative(self):
    self.assertEqual(app.parse_amount(" -1.234,5 "), -123450)
    self.assertEqual(app.parse_amount("(12.30)"), -1230)

def test_broken(self):
    for text in ("", " ", ".", "-", "()", "1,23,456", "1234,567", "1.234.56", "1,234,56", "1.2345", "12.", "(-5)",
                 "-(5)", "1,234.567", "1 234", "+5", "1e3", "abc", ",234", "1..5"):
        with self.assertRaises(ValueError, msg=repr(text)):
            app.parse_amount(text)
''', '''
import re


def parse_amount(text):
    text = text.strip()
    sign = 1
    if text.startswith("(") and text.endswith(")") and len(text) > 1:
        sign, text = -1, text[1:-1]
    elif text.startswith("-"):
        sign, text = -1, text[1:]
    for dec, sep in ((".", ","), (",", ".")):
        d, s = re.escape(dec), re.escape(sep)
        found = re.fullmatch(rf"([0-9]{{1,3}}(?:{s}[0-9]{{3}})+|[0-9]*)(?:{d}([0-9]{{1,2}}))?", text)
        if found and (found[1] or found[2]):
            return sign * (int(found[1].replace(sep, "") or 0) * 100 + int((found[2] or "").ljust(2, "0")))
    raise ValueError(f"not an amount: {text!r}")
'''),
    "months": case('''
add_months(day, n) crashes on the 31st. It must add n months to a date, n may be negative or more than a year. If day
is the last day of its month, the result is the last day of the target month, so 28 February 2025 plus one month is 31
March. Otherwise the day stays the same, or becomes the last day if the target month is shorter. With n = 0 the date
is returned unchanged. If a datetime is given, its time and time zone stay as they are.
''', '''
def add_months(day, n):
    return day.replace(month=day.month + n)
''', '''
def test_simple(self):
    from datetime import date
    self.assertEqual(app.add_months(date(2026, 1, 15), 1), date(2026, 2, 15))
''', '''
def check(self, start, n, want):
    from datetime import date
    self.assertEqual(app.add_months(date(*start), n), date(*want), (start, n))

def test_shorter_months(self):
    self.check((2026, 1, 31), 1, (2026, 2, 28))
    self.check((2024, 1, 30), 1, (2024, 2, 29))
    self.check((2025, 1, 29), 1, (2025, 2, 28))

def test_the_last_day_stays_the_last_day(self):
    self.check((2025, 2, 28), 1, (2025, 3, 31))
    self.check((2024, 2, 28), 1, (2024, 3, 28))
    self.check((2024, 2, 29), 12, (2025, 2, 28))
    self.check((2025, 2, 28), -12, (2024, 2, 29))
    self.check((2026, 4, 30), 1, (2026, 5, 31))

def test_years(self):
    self.check((2026, 11, 15), 2, (2027, 1, 15))
    self.check((2026, 1, 15), -1, (2025, 12, 15))
    self.check((2026, 12, 31), 12, (2027, 12, 31))
    self.check((2026, 12, 1), -24, (2024, 12, 1))
    self.check((2025, 2, 28), 0, (2025, 2, 28))

def test_datetimes(self):
    from datetime import datetime, timezone
    self.assertEqual(app.add_months(datetime(2025, 2, 28, 9, 30, tzinfo=timezone.utc), 1),
                     datetime(2025, 3, 31, 9, 30, tzinfo=timezone.utc))
''', '''
from calendar import monthrange


def add_months(day, n):
    year, month = divmod(day.year * 12 + day.month - 1 + n, 12)
    last = monthrange(year, month + 1)[1]
    is_last = day.day == monthrange(day.year, day.month)[1]
    return day.replace(year=year, month=month + 1, day=last if is_last else min(day.day, last))
'''),
    "startup": case('''
start_order(needs) can start a service before something it needs. needs maps a service to the services it needs; one
that is only named as needed still has to be started. Return every service once, each after all it needs. Whenever
several could be started next, take the alphabetically first. If services need each other in a circle, raise
ValueError whose message is only the names in the circle, sorted and joined with ", ", without those that merely need
one of them. A service that needs itself is a circle of one. needs must not change. Long chains, such as 5000
services, must work.
''', '''
def start_order(needs):
    done = []
    for name in needs:
        for other in needs[name]:
            if other not in done:
                done.append(other)
        if name not in done:
            done.append(name)
    return done
''', '''
def test_one(self):
    self.assertEqual(app.start_order({"web": ["db"], "db": []}), ["db", "web"])
''', '''
def test_deep_and_only_named(self):
    self.assertEqual(app.start_order({"web": ["api"], "api": ["db"]}), ["db", "api", "web"])

def test_alphabetical_whenever_there_is_a_choice(self):
    self.assertEqual(app.start_order({"c": [], "a": ["z"], "b": []}), ["b", "c", "z", "a"])
    self.assertEqual(app.start_order({"d": ["a"], "c": [], "a": [], "b": ["c"]}), ["a", "c", "b", "d"])

def test_named_twice(self):
    self.assertEqual(app.start_order({"a": ["b", "b"]}), ["b", "a"])

def test_circles(self):
    for needs, names in (({"a": ["b"], "b": ["c"], "c": ["a"], "web": ["a"]}, "a, b, c"), ({"x": ["x"]}, "x"),
                         ({"b": ["a", "log"], "a": ["b"], "log": [], "z": ["y"], "y": ["b"]}, "a, b")):
        with self.assertRaises(ValueError) as got:
            app.start_order(needs)
        self.assertEqual(str(got.exception), names)

def test_input_and_long_chains(self):
    needs = {"a": ["c", "b"]}
    app.start_order(needs)
    self.assertEqual(needs, {"a": ["c", "b"]})
    chain = {f"s{i:04}": [f"s{i + 1:04}"] for i in range(5000)}
    self.assertEqual(app.start_order(chain)[0], "s5000")
''', '''
import heapq


def start_order(needs):
    left = {name: set(others) for name, others in needs.items()}
    for others in needs.values():
        for other in others:
            left.setdefault(other, set())
    users = {name: [] for name in left}
    for name, others in left.items():
        for other in others:
            users[other].append(name)
    ready = [name for name, others in left.items() if not others]
    heapq.heapify(ready)
    out = []
    while ready:
        name = heapq.heappop(ready)
        out.append(name)
        for user in users[name]:
            left[user].discard(name)
            if not left[user]:
                heapq.heappush(ready, user)
    if len(out) == len(left):
        return out
    # What is left is on a circle or needs one: drop what no other one left needs, until only the circle remains.
    stuck = {name for name in left if left[name]}
    while True:
        outer = {n for n in stuck if not any(u in stuck for u in users[n])}
        if not outer:
            raise ValueError(", ".join(sorted(stuck)))
        stuck -= outer
'''),
}
