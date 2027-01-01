#!/usr/bin/env python3
"""Patch a UniXNULib tree already patched by progress_trial.py so the
splash auto-boot appends -v: L" -noprogress" -> L" -noprogress -v"."""

import sys
from pathlib import Path

OLD_LITERAL = b'L" -noprogress"'
NEW_LITERAL = b'L" -noprogress -v"'

ANCHORS = [
    (
        b'      if ((ArgsLen + sizeof (L" -noprogress") / sizeof (CHAR16)) <= (sizeof (TrialArgs) / sizeof (TrialArgs[0]))) {',
        b'      if ((ArgsLen + sizeof (L" -noprogress -v") / sizeof (CHAR16)) <= (sizeof (TrialArgs) / sizeof (TrialArgs[0]))) {',
    ),
    (
        b'        CopyMem (TrialArgs + ArgsLen, L" -noprogress", sizeof (L" -noprogress"));',
        b'        CopyMem (TrialArgs + ArgsLen, L" -noprogress -v", sizeof (L" -noprogress -v"));',
    ),
]


def main():
    if len(sys.argv) != 2:
        print("usage: python3 final_logo_trial.py /path/to/UniXNULib", file=sys.stderr)
        return 2

    root = Path(sys.argv[1])
    if not root.is_dir():
        print("error: target directory is not accessible", file=sys.stderr)
        return 1

    path = root / "Main.c"
    try:
        data = path.read_bytes()
    except OSError:
        print("error: Main.c could not be read", file=sys.stderr)
        return 1

    if data.count(OLD_LITERAL) != 3:
        print("error: Main.c: expected 3 occurrences of %s, found %d" % (OLD_LITERAL.decode(), data.count(OLD_LITERAL)), file=sys.stderr)
        return 1

    updated = data
    for old, new in ANCHORS:
        count = updated.count(old)
        if count != 1:
            print("error: Main.c: expected 1 unique anchor, found %d" % count, file=sys.stderr)
            return 1
        updated = updated.replace(old, new, 1)

    if updated.count(NEW_LITERAL) != 3 or updated.count(OLD_LITERAL) != 0 or updated.count(b'L"-noprogress"') != 1:
        print("error: Main.c: post-patch verification failed", file=sys.stderr)
        return 1

    try:
        path.write_bytes(updated)
    except OSError:
        print("error: Main.c could not be written", file=sys.stderr)
        return 1

    print("patched Main.c")
    return 0


if __name__ == "__main__":
    sys.exit(main())
