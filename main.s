%include "stdio.h"
%include "stdlib.h"
%include "string.h"

section .text
    global _start

_start:
    lea rax,hello_msg
    call printf

    mov rax, 60            
    mov rdi, 0             
    syscall

section .data
    hello_msg str "Hello, world!", 0xa   ; message + newline
    hello_len len - hello_msg        ;ta funckja pochodzi z string.h