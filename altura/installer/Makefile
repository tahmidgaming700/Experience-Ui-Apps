# Altura OS installer (our own, replaces Calamares since 1.1).
#   make install DESTDIR=/path/to/rootfs   install into a root file system (prefix /usr)
#   make check                             offline unit tests (no root, no disks, no display)
PREFIX   ?= /usr
DESTDIR  ?=
PYTHON   ?= python3
INSTALL  ?= install
TOP      := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
REPO     := $(abspath $(TOP)/../..)
LIBDIR   := $(PREFIX)/lib/altura-installer
SHARE    := $(DESTDIR)$(PREFIX)/share

.PHONY: all install check

all:
	@echo "Nothing to build (pure Python). Use 'make install DESTDIR=...' or 'make check'."

install:
	# Python package (backend + UI)
	cd $(TOP)/src && find altura_installer -name '*.py' | sort | while read -r f; do \
	  $(INSTALL) -D -m 0644 "$$f" "$(DESTDIR)$(LIBDIR)/$$f"; done
	# programs: UI (live user), root helper (pkexec), non-interactive installer
	if [ -f $(TOP)/bin/altura-installer ]; then \
	  $(INSTALL) -D -m 0755 $(TOP)/bin/altura-installer $(DESTDIR)$(PREFIX)/bin/altura-installer; fi
	$(INSTALL) -d $(DESTDIR)$(PREFIX)/libexec/altura $(DESTDIR)$(PREFIX)/sbin
	sed 's|@LIBDIR@|$(LIBDIR)|' $(TOP)/bin/altura-install-helper > $(DESTDIR)$(PREFIX)/libexec/altura/altura-install-helper
	chmod 0755 $(DESTDIR)$(PREFIX)/libexec/altura/altura-install-helper
	sed 's|@LIBDIR@|$(LIBDIR)|' $(TOP)/bin/altura-autoinstall > $(DESTDIR)$(PREFIX)/sbin/altura-autoinstall
	chmod 0755 $(DESTDIR)$(PREFIX)/sbin/altura-autoinstall
	# desktop entry, icons and UI assets (owned by the UI part; installed when present)
	for f in $(TOP)/data/applications/*.desktop; do [ -f "$$f" ] || continue; \
	  $(INSTALL) -D -m 0644 "$$f" $(SHARE)/applications/$$(basename "$$f"); done
	if [ -d $(TOP)/data/icons ]; then cd $(TOP)/data/icons && find . -type f | while read -r f; do \
	  $(INSTALL) -D -m 0644 "$$f" "$(SHARE)/icons/$$f"; done; fi
	if [ -d $(TOP)/data/ui ]; then cd $(TOP)/data/ui && find . -type f | while read -r f; do \
	  $(INSTALL) -D -m 0644 "$$f" "$(SHARE)/altura/installer/ui/$$f"; done; fi
	# polkit action for the helper (allow_active=yes is meant for the live session only: the
	# installer deletes this file from the installed system)
	$(INSTALL) -D -m 0644 $(TOP)/data/polkit/org.altura.installer.policy \
	  $(SHARE)/polkit-1/actions/org.altura.installer.policy
	# automated test install (inert unless the kernel command line has altura.autoinstall=1)
	$(INSTALL) -D -m 0644 $(TOP)/data/systemd/altura-autoinstall.service \
	  $(DESTDIR)$(PREFIX)/lib/systemd/system/altura-autoinstall.service
	$(INSTALL) -d $(DESTDIR)/etc/systemd/system/multi-user.target.wants
	ln -sfn $(PREFIX)/lib/systemd/system/altura-autoinstall.service \
	  $(DESTDIR)/etc/systemd/system/multi-user.target.wants/altura-autoinstall.service
	$(INSTALL) -D -m 0644 $(TOP)/README.md $(SHARE)/doc/altura-installer/README.md

check:
	cd $(REPO) && $(PYTHON) -m unittest discover -s tests/altura -p 'test_installer*.py'
