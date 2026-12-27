"""Ordered process batches and paired checks for fixed-width groups."""

from collections.abc import Callable, Hashable, Iterable, Iterator, Set
from multiprocessing import get_context
from typing import TypeVar

Key = TypeVar("Key", bound=Hashable)


def _positive(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")


def ordered_map(
    worker: Callable[[Key], tuple],
    keys: Iterable[Key],
    workers: int = 2,
) -> Iterator[tuple]:
    """Yield one checked tuple per key, in input order, using POSIX fork.

    Materialize and validate the keys before starting any work. Each worker
    result must have the corresponding key in its first position. Validation
    starts on first iteration. Close the iterator if abandoning it early.
    """
    _positive(workers, "workers")
    if isinstance(keys, Set):
        raise TypeError("keys must have a defined order")
    order = tuple(keys)
    if len(set(order)) != len(order):
        raise ValueError("duplicate input key")
    if not order:
        return
    with get_context("fork").Pool(processes=workers) as pool:
        rows = pool.imap(worker, order, chunksize=1)
        for index, (key, row) in enumerate(zip(order, rows, strict=True)):
            if not isinstance(row, tuple) or not row:
                raise ValueError(f"expected a nonempty tuple at index {index}")
            if row[0] != key:
                raise ValueError(f"result key mismatch at index {index}")
            yield row


def compare_groups(
    before: Iterable[bool],
    after: Iterable[bool],
    width: int,
) -> dict[str, int]:
    """Count changed flags and changes in all-true status of contiguous groups.

    Inputs must be nonempty, equally long, strictly boolean, and divisible
    into complete groups of the specified positive integer width.
    """
    _positive(width, "width")
    if isinstance(before, Set) or isinstance(after, Set):
        raise TypeError("flags must have a defined order")
    left, right = tuple(before), tuple(after)
    if not left or len(left) != len(right) or len(left) % width:
        raise ValueError("expected equal, nonempty vectors of complete groups")
    if any(type(flag) is not bool for vector in (left, right) for flag in vector):
        raise TypeError("flags must be booleans")

    added = lost = up = down = 0
    for start in range(0, len(left), width):
        end = start + width
        old_all = new_all = True
        for i in range(start, end):
            old, new = left[i], right[i]
            added += not old and new
            lost += old and not new
            old_all &= old
            new_all &= new
        up += not old_all and new_all
        down += old_all and not new_all
    return dict(added=added, lost=lost, up=up, down=down)
