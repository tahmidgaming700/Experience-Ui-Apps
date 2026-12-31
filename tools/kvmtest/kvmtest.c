/*
 * kvmtest: can this ARM64 phone run a 32-bit ARM guest (what iOS 1 to 7 needs) through KVM?
 *
 * Starts a virtual machine with one 32-bit CPU, runs a counting loop in it and compares its speed with
 * the same loop outside. Changes nothing on the phone. Freestanding (no libc), so one static file runs
 * on any Android version. See README.md.
 */
#include <linux/kvm.h>
#include <stddef.h>

typedef unsigned long ulong;
typedef unsigned int u32;
typedef unsigned long long u64;

static long sys6(long n, long a, long b, long c, long d, long e, long f) {
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d, x4 __asm__("x4") = e, x5 __asm__("x5") = f;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}
#define SYS_openat 56
#define SYS_write 64
#define SYS_ioctl 29
#define SYS_mmap 222
#define SYS_clock_gettime 113
#define SYS_exit_group 94
#define SYS_sched_setaffinity 122

static void print(const char *s) {
    ulong n = 0;
    while (s[n]) n++;
    sys6(SYS_write, 1, (long)s, n, 0, 0, 0);
}
static void number(long v) {
    char b[24], *p = b + sizeof b;
    int minus = v < 0;
    if (minus) v = -v;
    *--p = 0;
    do *--p = '0' + v % 10; while (v /= 10);
    if (minus) *--p = '-';
    print(p);
}
static void line(const char *what, long v) { print(what); number(v); print("\n"); }

static __attribute__((noreturn)) void finish(int code) { for (;;) sys6(SYS_exit_group, code, 0, 0, 0, 0, 0); }
static __attribute__((noreturn)) void fail(const char *step, long error) {
    print("RESULT: NO - "); print(step); print(" (error "); number(-error); print(")\n");
    finish(1);
}
static long ioctl(long fd, ulong request, const void *arg) { return sys6(SYS_ioctl, fd, request, (long)arg, 0, 0, 0); }
static u64 now(void) {
    long t[2];
    sys6(SYS_clock_gettime, 1, (long)t, 0, 0, 0, 0);
    return (u64)t[0] * 1000000000ull + t[1];
}
static void *map(ulong size, long fd) {
    long p = sys6(SYS_mmap, 0, size, 3, fd < 0 ? 0x22 : 1, fd, 0); /* private anonymous, or shared fd */
    if (p < 0 && p > -4096) fail("no memory", p);
    return (void *)p;
}
static void set_reg(long vcpu, u64 id, u64 value) {
    struct kvm_one_reg reg = { .id = id, .addr = (u64)&value };
    long r = ioctl(vcpu, KVM_SET_ONE_REG, &reg);
    if (r < 0) fail("a guest register could not be set", r);
}
#define CORE(field) (KVM_REG_ARM64 | KVM_REG_SIZE_U64 | KVM_REG_ARM_CORE | KVM_REG_ARM_CORE_REG(field))

#define GUEST_CODE 0x40000000ull
#define GUEST_DONE 0x10000000ull /* no memory here: writing to it hands control back */
#define LOOPS 0x08000000ul

static const u32 guest_code[] = {
    0xe3a00302, /*       mov  r0, #0x08000000 */
    0xe2500001, /* loop: subs r0, r0, #1      */
    0x1afffffd, /*       bne  loop            */
    0xe3a01201, /*       mov  r1, #0x10000000 */
    0xe10f2000, /*       mrs  r2, cpsr        */
    0xe5812000, /*       str  r2, [r1]        */
    0xeafffffe, /*       b    .               */
};

void run(void) {
    print("kvmtest 1 - 32-bit guests through KVM\n");
    /* Stay on the last CPU (a fast one on big.LITTLE phones), so both loops run on the same core. */
    for (int cpu = 63; cpu >= 0; cpu--) {
        ulong mask = 1ul << cpu;
        if (sys6(SYS_sched_setaffinity, 0, sizeof mask, (long)&mask, 0, 0, 0) >= 0) { line("cpu: ", cpu); break; }
    }

    long kvm = sys6(SYS_openat, -100, (long)"/dev/kvm", 02000002, 0, 0, 0);
    if (kvm == -2 || kvm == -19 || kvm == -6) fail("this kernel has no working /dev/kvm", kvm);
    if (kvm == -13 || kvm == -1) fail("/dev/kvm is there but closed to this user; run it as root", kvm);
    if (kvm < 0) fail("/dev/kvm did not open", kvm);
    print("/dev/kvm: opened\n");
    line("KVM version (12 expected): ", ioctl(kvm, KVM_GET_API_VERSION, 0));

    long vm = ioctl(kvm, KVM_CREATE_VM, 0);
    if (vm < 0) fail("no virtual machine could be made", vm);
    print("virtual machine: made\n");
    long wide = ioctl(vm, KVM_CHECK_EXTENSION, (void *)KVM_CAP_ARM_EL1_32BIT);
    if (wide <= 0) wide = ioctl(kvm, KVM_CHECK_EXTENSION, (void *)KVM_CAP_ARM_EL1_32BIT);
    if (wide <= 0) fail("KVM works, but only for 64-bit guests", wide);
    print("32-bit guests: supported\n");

    u32 *memory = map(65536, -1);
    for (ulong i = 0; i < sizeof guest_code / 4; i++) memory[i] = guest_code[i];
    __asm__ volatile("dc civac, %0\n dsb sy" :: "r"(memory) : "memory"); /* the guest starts uncached */
    struct kvm_userspace_memory_region region = { .guest_phys_addr = GUEST_CODE, .memory_size = 65536, .userspace_addr = (u64)memory };
    long r = ioctl(vm, KVM_SET_USER_MEMORY_REGION, &region);
    if (r < 0) fail("the guest got no memory", r);

    long vcpu = ioctl(vm, KVM_CREATE_VCPU, 0);
    if (vcpu < 0) fail("no guest CPU could be made", vcpu);
    struct kvm_vcpu_init init;
    r = ioctl(vm, KVM_ARM_PREFERRED_TARGET, &init);
    if (r < 0) fail("KVM names no guest CPU type", r);
    init.features[0] |= 1u << KVM_ARM_VCPU_EL1_32BIT;
    r = ioctl(vcpu, KVM_ARM_VCPU_INIT, &init);
    if (r < 0) fail("the 32-bit guest CPU did not start", r);
    set_reg(vcpu, CORE(regs.pc), GUEST_CODE);
    set_reg(vcpu, CORE(regs.pstate), 0x1d3); /* ARM code, supervisor mode, interrupts off */
    long size = ioctl(kvm, KVM_GET_VCPU_MMAP_SIZE, 0);
    if (size < 0) fail("no shared page", size);
    struct kvm_run *shared = map(size, vcpu);

    u64 count = LOOPS, start = now();
    __asm__ volatile("1: subs %0, %0, #1\n b.ne 1b" : "+r"(count) :: "cc");
    u64 outside = now() - start;

    start = now();
    do r = ioctl(vcpu, KVM_RUN, 0); while (r == -4); /* interrupted: go on */
    u64 inside = now() - start;
    if (r < 0) fail("the guest did not run", r);
    if (shared->exit_reason != KVM_EXIT_MMIO || shared->mmio.phys_addr != GUEST_DONE || !shared->mmio.is_write) {
        line("exit reason: ", shared->exit_reason);
        fail("the guest stopped in an unexpected way", 0);
    }
    u32 cpsr = *(u32 *)shared->mmio.data;
    if ((cpsr & 0x3f) != 0x13) fail("the guest was not in 32-bit ARM mode", 0);

    line("loop on the phone, ms: ", outside / 1000000);
    line("loop in the guest, ms: ", inside / 1000000);
    if (!inside) inside = 1;
    line("guest speed, percent of the phone's: ", outside * 100 / inside);
    print("RESULT: YES - this phone runs 32-bit guests through KVM\n");
    finish(0);
}

/* The kernel enters with an aligned stack, so C code can start at once. */
__asm__(".text\n.globl _start\n_start:\n mov x29, xzr\n mov x30, xzr\n b run\n");
