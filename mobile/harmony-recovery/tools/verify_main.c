/* Standalone CLI around harmony_verify_file(), used both for manual checks and
 * by the test suite to prove the verifier accepts a validly signed package and
 * rejects a tampered one. Builds on the host or on-device:
 *
 *   cc -I../src verify_main.c ../src/verify.c ../src/sha256.c -o verify_main
 *   ./verify_main package.zip   # exit 0 = valid Harmony signature
 */
#include "verify.h"

#include <stdio.h>

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: verify_main <signed-file>\n");
        return 2;
    }
    uint64_t payload = 0;
    int rc = harmony_verify_file(argv[1], &payload);
    switch (rc) {
        case HARMONY_VERIFY_OK:
            printf("OK: valid Harmony signature, payload %llu bytes\n",
                   (unsigned long long)payload);
            return 0;
        case HARMONY_VERIFY_NO_SIGNATURE:
            printf("REJECT: no Harmony signature\n");
            return 3;
        case HARMONY_VERIFY_BAD_SIGNATURE:
            printf("REJECT: bad Harmony signature\n");
            return 4;
        default:
            printf("ERROR: cannot read file\n");
            return 1;
    }
}
