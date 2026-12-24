# Altura OS desktop shell + branding integration.
#   make install DESTDIR=/path/to/rootfs   install into a root filesystem (prefix /usr, config /etc)
#   make check                             offline unit tests (no display, no network)
#   make screenshots                       headless labwc screenshots (needs labwc, grim, gtk4-layer-shell)
PREFIX     ?= /usr
SYSCONFDIR ?= /etc
DESTDIR    ?=
PYTHON     ?= python3
TOP        := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
REPO       := $(abspath $(TOP)/../..)
BRANDING   := $(abspath $(TOP)/../branding)
LIBDIR     := $(DESTDIR)$(PREFIX)/lib/altura-shell
SHARE      := $(DESTDIR)$(PREFIX)/share
ALTSHARE   := $(SHARE)/altura
INSTALL    ?= install
BINS       := altura-shell altura-shellctl altura-settings altura-run-windows-app \
              altura-install-android-app altura-open-files altura-session altura-session-start
ICON_SIZES := 64 128 256 512

.PHONY: all install check screenshots

all:
	@echo "Nothing to build (pure Python). Use 'make install DESTDIR=...' or 'make check'."

install:
	# Python package
	cd $(TOP)/src && find altura_shell -name '*.py' | sort | while read -r f; do \
	  $(INSTALL) -D -m 0644 "$$f" "$(LIBDIR)/$$f"; done
	# programs
	for b in $(BINS); do $(INSTALL) -D -m 0755 $(TOP)/bin/$$b $(DESTDIR)$(PREFIX)/bin/$$b; done
	# desktop entries, session, portals, mime defaults, GTK defaults
	for f in $(TOP)/data/applications/*.desktop; do \
	  $(INSTALL) -D -m 0644 "$$f" $(SHARE)/applications/$$(basename "$$f"); done
	$(INSTALL) -D -m 0644 $(TOP)/data/xdg/altura-session.desktop $(SHARE)/wayland-sessions/altura.desktop
	$(INSTALL) -D -m 0644 $(TOP)/data/xdg/altura-portals.conf $(SHARE)/xdg-desktop-portal/altura-portals.conf
	$(INSTALL) -D -m 0644 $(TOP)/data/xdg/altura-mimeapps.list $(DESTDIR)$(SYSCONFDIR)/xdg/altura-mimeapps.list
	$(INSTALL) -D -m 0644 $(TOP)/data/xdg/gtk-4.0-settings.ini $(DESTDIR)$(SYSCONFDIR)/xdg/gtk-4.0/settings.ini
	$(INSTALL) -D -m 0644 $(TOP)/data/xdg/gtk-3.0-settings.ini $(DESTDIR)$(SYSCONFDIR)/xdg/gtk-3.0/settings.ini
	$(INSTALL) -D -m 0644 $(TOP)/data/xdg/90_altura.gschema.override \
	  $(SHARE)/glib-2.0/schemas/90_altura.gschema.override
	# labwc configuration and window theme
	for f in rc.xml menu.xml autostart environment; do \
	  $(INSTALL) -D -m 0644 $(TOP)/data/labwc/$$f $(DESTDIR)$(SYSCONFDIR)/xdg/labwc/$$f; done
	$(INSTALL) -D -m 0644 $(TOP)/data/theme/Altura/labwc/themerc $(SHARE)/themes/Altura/labwc/themerc
	# shell data
	$(INSTALL) -D -m 0644 $(TOP)/data/shell/defaults.json $(ALTSHARE)/shell/defaults.json
	$(INSTALL) -D -m 0644 $(TOP)/data/shell/swaylock.conf $(ALTSHARE)/swaylock.conf
	$(INSTALL) -D -m 0644 $(TOP)/protocols/wlr-foreign-toplevel-management-unstable-v1.xml \
	  $(ALTSHARE)/protocols/wlr-foreign-toplevel-management-unstable-v1.xml
	for f in $(TOP)/data/wallpapers/*.jpg; do \
	  $(INSTALL) -D -m 0644 "$$f" $(ALTSHARE)/wallpapers/$$(basename "$$f"); done
	ln -sfn altura-glass-dark-3840x2160.jpg $(ALTSHARE)/wallpapers/altura-glass-dark.jpg
	if [ -f $(REPO)/altura/VERSION ]; then $(INSTALL) -D -m 0644 $(REPO)/altura/VERSION $(ALTSHARE)/VERSION; fi
	# branding: the logo mark as the 'altura' icon, palette for other components
	$(INSTALL) -D -m 0644 $(BRANDING)/altura-mark.svg $(SHARE)/icons/hicolor/scalable/apps/altura.svg
	for s in $(ICON_SIZES); do \
	  $(INSTALL) -D -m 0644 $(BRANDING)/altura-mark-$$s.png $(SHARE)/icons/hicolor/$${s}x$${s}/apps/altura.png; done
	$(INSTALL) -D -m 0644 $(BRANDING)/altura-mark.svg $(ALTSHARE)/branding/altura-mark.svg
	$(INSTALL) -D -m 0644 $(BRANDING)/palette.json $(ALTSHARE)/branding/palette.json
	# Settings: privileged helper (run through pkexec only) and its polkit action
	$(INSTALL) -D -m 0755 $(TOP)/bin/altura-settings-helper $(DESTDIR)$(PREFIX)/libexec/altura/altura-settings-helper
	$(INSTALL) -D -m 0644 $(TOP)/data/polkit/os.altura.settings.policy \
	  $(SHARE)/polkit-1/actions/os.altura.settings.policy
	$(INSTALL) -D -m 0644 $(TOP)/README.md $(SHARE)/doc/altura-shell/README.md

check:
	cd $(REPO) && $(PYTHON) -m unittest discover -s tests/altura -p 'test_shell*.py' -v

screenshots:
	$(TOP)/tools/headless-screenshots.sh
