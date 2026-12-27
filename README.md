# Ordered batch checks

A small Python 3.11 standard library module for processing keyed work in order
and comparing paired batches of boolean checks.

## Process a batch

Save the following example in a script beside `ordered_batch.py` and run it
on a system that supports POSIX fork.

```python
from ordered_batch import ordered_map


def square(key):
    return key, key * key


if __name__ == "__main__":
    for row in ordered_map(square, [3, 1, 2]):
        print(row)
```

The rows arrive as `(3, 9)`, `(1, 1)`, and `(2, 4)`. The iterator validates
all input keys before launching a pool. Keys must be unique, hashable, and
supplied in a defined order. An empty input produces no rows. The worker
must be importable at module scope. Its arguments and results must be
picklable. Each result must be a nonempty tuple whose first field equals the
corresponding input key.

The default is two processes. The pool uses `imap` with a chunk size of one.
A slow earlier job delays delivery of later results. Validation and worker
exceptions surface during iteration, so previously delivered rows may have
already been consumed. Exhaust the iterator or use `contextlib.closing` to
release the pool when exiting early. Use a single-threaded parent process
where forking is safe.

## Compare paired checks

```python
from ordered_batch import compare_groups

before = [False, False, True, True, True, False]
after = [True, True, True, False, False, True]
assert compare_groups(before, after, 2) == {
    "added": 3, "lost": 2, "up": 1, "down": 1
}
```

The two vectors describe the same items in the same order. Each consecutive
block of `width` items forms one group.

| Field | Count |
| --- | --- |
| `added` | Individual checks changing from false to true |
| `lost` | Individual checks changing from true to false |
| `up` | Groups that newly pass every check |
| `down` | Groups that previously passed every check and now fail at least one |

Both vectors must be nonempty and equally long. Every item must be a Python
boolean. The length must be divisible by the group width. Both `width` and
`workers` must be positive integers. The module materializes input iterables
in memory. Use finite inputs that fit comfortably.

## Tests

Run `python3 -B -m unittest -v`. All examples use synthetic
values. Process tests are skipped on platforms without fork support.

## Downstream compatibility

Push and pull request checks use only the synthetic tests. An owner-only
manual check also exercises both APIs in a pinned private consumer with
versioned fixtures. It checks ordered parallel processing and group changes
against the consumer's reference implementation. Downstream assertions and
encrypted test reports stay in the consumer repository. A GitHub App
installed on the consumer repository provides a short-lived token with
read and write access to repository contents. The workflow uses repository
secrets to authenticate the app. Only the Git fetch and push commands
receive the token, and reports go to the consumer's report branch.
No public artifacts or caches are used.

For a manual access check, select `verify_only`. This fetches the tip
of the consumer's main branch and dry-runs a push of that same commit.
It skips the consumer tests and leaves the repository unchanged. A dry run
cannot confirm whether a real update would pass all branch rules.
