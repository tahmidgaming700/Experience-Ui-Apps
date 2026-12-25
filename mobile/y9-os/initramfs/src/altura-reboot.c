/*
 * altura-reboot: tiny reboot(2) helper for the Altura OS Mobile (Y9) initramfs.
 *
 *   altura-reboot restart            LINUX_REBOOT_CMD_RESTART
 *   altura-reboot restart <arg>      LINUX_REBOOT_CMD_RESTART2 with <arg> (e.g. "bootloader")
 *   altura-reboot poweroff           LINUX_REBOOT_CMD_POWER_OFF
 *
 * Built with -nostdlib -static -Os for aarch64: no C library is linked, every system call is a
 * raw "svc #0", so the binary carries no libc code (no source obligation beyond this file).
 * It calls sync(2) before reboot(2). It never opens any file or device.
 *
 * SPDX-License-Identifier: GPL-2.0-only
 */

#define SYS_write 64
#define SYS_sync 81
#define SYS_exit 93
#define SYS_reboot 142

#define LINUX_REBOOT_MAGIC1 0xfee1deadUL
#define LINUX_REBOOT_MAGIC2 672274793UL
#define LINUX_REBOOT_CMD_RESTART 0x01234567UL
#define LINUX_REBOOT_CMD_RESTART2 0xA1B2C3D4UL
#define LINUX_REBOOT_CMD_POWER_OFF 0x4321FEDCUL

static long sys4(long n, long a, long b, long c, long d)
{
	register long x8 __asm__("x8") = n;
	register long x0 __asm__("x0") = a;
	register long x1 __asm__("x1") = b;
	register long x2 __asm__("x2") = c;
	register long x3 __asm__("x3") = d;
	__asm__ volatile("svc #0"
			 : "+r"(x0)
			 : "r"(x8), "r"(x1), "r"(x2), "r"(x3)
			 : "memory", "cc");
	return x0;
}

static unsigned long slen(const char *s)
{
	unsigned long n = 0;
	while (s[n])
		n++;
	return n;
}

static int seq(const char *a, const char *b)
{
	while (*a && *a == *b) {
		a++;
		b++;
	}
	return *a == *b;
}

static void say(const char *s)
{
	sys4(SYS_write, 2, (long)s, (long)slen(s), 0);
}

static void quit(int code) __attribute__((noreturn));

static void quit(int code)
{
	for (;;)
		sys4(SYS_exit, code, 0, 0, 0);
}

static const char usage[] =
	"usage: altura-reboot restart [arg] | altura-reboot poweroff\n";

void altura_main(long *sp) __attribute__((used, noreturn));

void altura_main(long *sp)
{
	long argc = sp[0];
	char **argv = (char **)(sp + 1);
	long rc;

	if (argc < 2 || argc > 3) {
		say(usage);
		quit(2);
	}
	if (seq(argv[1], "restart")) {
		sys4(SYS_sync, 0, 0, 0, 0);
		if (argc == 3 && argv[2][0] != '\0')
			rc = sys4(SYS_reboot, (long)LINUX_REBOOT_MAGIC1, (long)LINUX_REBOOT_MAGIC2,
				  (long)LINUX_REBOOT_CMD_RESTART2, (long)argv[2]);
		else
			rc = sys4(SYS_reboot, (long)LINUX_REBOOT_MAGIC1, (long)LINUX_REBOOT_MAGIC2,
				  (long)LINUX_REBOOT_CMD_RESTART, 0);
	} else if (seq(argv[1], "poweroff") && argc == 2) {
		sys4(SYS_sync, 0, 0, 0, 0);
		rc = sys4(SYS_reboot, (long)LINUX_REBOOT_MAGIC1, (long)LINUX_REBOOT_MAGIC2,
			  (long)LINUX_REBOOT_CMD_POWER_OFF, 0);
	} else {
		say(usage);
		quit(2);
	}
	(void)rc;
	say("altura-reboot: reboot(2) failed\n");
	quit(1);
}

/* Entry point: the kernel puts argc at [sp], then argv[]. */
__asm__(".text\n"
	".global _start\n"
	".type _start, %function\n"
	"_start:\n"
	"	mov x29, #0\n"
	"	mov x30, #0\n"
	"	mov x0, sp\n"
	"	and sp, x0, #-16\n"
	"	bl altura_main\n"
	"	brk #0\n");
