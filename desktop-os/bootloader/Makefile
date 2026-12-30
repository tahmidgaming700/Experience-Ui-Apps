ARCH       ?= x86_64
TARGET      = BOOTX64.EFI

GNU_EFI    ?= /usr/include/efi
GNU_EFI_LIB?= /usr/lib
LIB_DIR    ?= $(GNU_EFI_LIB)

CC          = $(CROSS_COMPILE)gcc
LD          = $(CROSS_COMPILE)ld
OBJCOPY     = $(CROSS_COMPILE)objcopy

CFLAGS      = -std=c11 -Wall -Wextra -Werror \
              -ffreestanding -fno-stack-protector -fshort-wchar \
              -mno-red-zone -DEFI_FUNCTION_WRAPPER \
              -I$(GNU_EFI) -I$(GNU_EFI)/$(ARCH) -I$(GNU_EFI)/protocol \
              -Isrc

LDFLAGS     = -nostdlib -znocombreloc -shared -Bsymbolic \
              -T $(LIB_DIR)/elf_$(ARCH)_efi.lds \
              -L$(LIB_DIR) $(LIB_DIR)/crt0-efi-$(ARCH).o

LIBS        = -lefi -lgnuefi

SRCDIR      = src
OBJDIR      = build
SOURCES     = $(SRCDIR)/harmony_boot.c
OBJECTS     = $(OBJDIR)/harmony_boot.o
SO_TARGET   = $(OBJDIR)/harmony_boot.so

.PHONY: all clean install check

all: $(TARGET)

$(OBJDIR):
	mkdir -p $(OBJDIR)

$(OBJDIR)/%.o: $(SRCDIR)/%.c $(SRCDIR)/config.h | $(OBJDIR)
	$(CC) $(CFLAGS) -c -o $@ $<

$(SO_TARGET): $(OBJECTS)
	$(LD) $(LDFLAGS) -o $@ $(OBJECTS) $(LIBS)

$(TARGET): $(SO_TARGET)
	$(OBJCOPY) -j .text -j .sdata -j .data -j .dynamic \
	           -j .dynsym -j .rel -j .rela -j .reloc \
	           --target=efi-app-$(ARCH) $< $@

clean:
	rm -rf $(OBJDIR) $(TARGET)

ESP ?= /boot/efi
install: $(TARGET)
	mkdir -p $(ESP)/EFI/harmony
	cp $(TARGET) $(ESP)/EFI/BOOT/BOOTX64.EFI
	cp boot.cfg  $(ESP)/EFI/harmony/boot.cfg

check:
	@echo "=== source check ==="
	test -f $(SRCDIR)/harmony_boot.c
	test -f $(SRCDIR)/config.h
	@echo "=== config check ==="
	test -f boot.cfg
	grep -q '^\[entry\]' boot.cfg
	@echo "=== all checks passed ==="
