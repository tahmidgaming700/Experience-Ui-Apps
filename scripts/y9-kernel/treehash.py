#!/usr/bin/env python3
"""Content hash of a directory tree, for downloads whose archive bytes change.

android.googlesource.com builds "+archive" tarballs on the fly and stamps every
file with the current time, so the tarball's own sha256 differs on each
download. The files inside do not change for a pinned commit. This script
hashes the files instead: one line per entry, sorted by path:

    f <sha256> <mode> <path>      regular file (mode is 755 or 644)
    l <target> <path>             symbolic link
    d - <path>                    directory

and prints the sha256 of that text. Usage: treehash.py DIR
"""
import hashlib
import os
import sys


def tree_lines(root):
    lines = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        rel_dir = os.path.relpath(dirpath, root)
        for name in sorted(dirnames):
            full = os.path.join(dirpath, name)
            rel = os.path.normpath(os.path.join(rel_dir, name))
            if os.path.islink(full):
                lines.append("l %s %s" % (os.readlink(full), rel))
            else:
                lines.append("d - %s" % rel)
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.normpath(os.path.join(rel_dir, name))
            if os.path.islink(full):
                lines.append("l %s %s" % (os.readlink(full), rel))
                continue
            h = hashlib.sha256()
            with open(full, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            mode = "755" if os.stat(full).st_mode & 0o111 else "644"
            lines.append("f %s %s %s" % (h.hexdigest(), mode, rel))
    lines.sort(key=lambda s: s.rsplit(" ", 1)[-1])
    return lines


def tree_hash(root):
    text = "\n".join(tree_lines(root)) + "\n"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main(argv):
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        sys.stderr.write("usage: treehash.py DIR\n")
        return 2
    print(tree_hash(argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
