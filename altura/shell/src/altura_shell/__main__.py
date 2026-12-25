import sys

from . import layout

# Check the command line before app.py imports GTK, so a bad --layout exits 2 even where GTK or
# its typelibs are missing (and without a display). main() parses it again.
if "--version" not in sys.argv:
    try:
        layout.parse_args(sys.argv[1:])
    except layout.UsageError as exc:
        print(f"altura-shell: {exc}", file=sys.stderr)
        sys.exit(2)

from .app import main  # noqa: E402

sys.exit(main())
