"""python3 -m altura_installer.ui  ==  altura-installer (--help / --version work without GTK)."""
import sys

USAGE = """usage: altura-installer [--version]

Install Altura OS on this computer (graphical installer). Runs as the normal user; the disk work
is done by /usr/libexec/altura/altura-install-helper through pkexec.

Development: ALTURA_INSTALLER_FAKE=1 altura-installer   (sample disks, nothing is changed)"""


def run(argv):
    if "--help" in argv[1:] or "-h" in argv[1:]:
        print(USAGE)
        return 0
    if "--version" in argv[1:]:
        from .. import __version__
        print(f"altura-installer {__version__}")
        return 0
    from .app import main
    return main(argv)


if __name__ == "__main__":
    sys.exit(run(sys.argv))
