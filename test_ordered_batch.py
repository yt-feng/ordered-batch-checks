"""Small synthetic examples for the public API."""

from contextlib import closing
from multiprocessing import get_all_start_methods
import unittest

from ordered_batch import compare_groups, ordered_map


def square(key):
    return key, key * key


def malformed(key):
    return {1: (), 2: [2], 3: (4,)}[key]


def repeat_first(key):
    return (1,)


def fail(key):
    raise RuntimeError("worker failed")


class InputChecks(unittest.TestCase):
    def test_no_work(self):
        self.assertEqual(list(ordered_map(fail, [])), [])

    def test_duplicate_precedes_work(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            list(ordered_map(fail, iter([1, 2, 1])))

    def test_bad_work_arguments(self):
        for count in (0, -1, True, 1.5):
            with self.subTest(workers=count), self.assertRaises(ValueError):
                list(ordered_map(fail, [1], count))
        with self.assertRaises(TypeError):
            list(ordered_map(fail, {1, 2}))


@unittest.skipUnless("fork" in get_all_start_methods(), "requires POSIX fork")
class ProcessChecks(unittest.TestCase):
    def test_order_and_generator(self):
        rows = ordered_map(square, iter([3, 1, 2]))
        self.assertEqual(list(rows), [(3, 9), (1, 1), (2, 4)])

    def test_malformed(self):
        for key in (1, 2, 3):
            with self.subTest(key=key), self.assertRaises(ValueError):
                list(ordered_map(malformed, [key], workers=1))

    def test_repeated_result(self):
        with closing(ordered_map(repeat_first, [1, 2], 1)) as rows:
            self.assertEqual(next(rows), (1,))
            with self.assertRaisesRegex(ValueError, "index 1"):
                next(rows)

    def test_worker_error(self):
        with self.assertRaisesRegex(RuntimeError, "worker failed"):
            list(ordered_map(fail, [1], workers=1))

    def test_early_exit(self):
        with closing(ordered_map(square, [2, 3], 1)) as rows:
            self.assertEqual(next(rows), (2, 4))
        self.assertEqual(list(rows), [])


class GroupChecks(unittest.TestCase):
    def test_mixed_transitions(self):
        before = [False, False, True, True, True, False]
        after = [True, True, True, False, False, True]
        self.assertEqual(
            compare_groups(iter(before), iter(after), 2),
            dict(added=3, lost=2, up=1, down=1),
        )

    def test_singletons_and_unchanged(self):
        flags = [True, False]
        self.assertEqual(
            compare_groups(flags, reversed(flags), 1),
            dict(added=1, lost=1, up=1, down=1),
        )
        self.assertEqual(
            compare_groups(flags, flags, 2),
            dict(added=0, lost=0, up=0, down=0),
        )

    def test_bad_dimensions(self):
        for a, b, width in (
            ([], [], 1),
            ([True], [], 1),
            ([True], [True, False], 1),
            ([True], [True], 2),
            ([True], [True], 0),
            ([True], [True], -1),
            ([True], [True], True),
            ([True], [True], 1.5),
        ):
            with self.subTest(a=a, b=b, width=width), self.assertRaises(ValueError):
                compare_groups(a, b, width)

    def test_strict_flags(self):
        for a, b in (([1], [True]), ([False], [None]), ({True}, [True])):
            with self.subTest(a=a, b=b), self.assertRaises(TypeError):
                compare_groups(a, b, 1)


if __name__ == "__main__":
    unittest.main()
