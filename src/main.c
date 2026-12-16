#include <stdio.h>
#include "lib.h"

int main(void) {
    int a = 6;
    int b = 7;
    printf("add(%d, %d) = %d\n", a, b, add_nums(a, b));
    printf("mul(%d, %d) = %d\n", a, b, mul_nums(a, b));
    return 0;
}
