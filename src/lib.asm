section .text
global add_nums
global mul_nums

%ifidn __OUTPUT_FORMAT__, win64
add_nums:
    mov eax, ecx
    add eax, edx
    ret

mul_nums:
    mov eax, ecx
    imul eax, edx
    ret
%else
add_nums:
    mov eax, edi
    add eax, esi
    ret

mul_nums:
    mov eax, edi
    imul eax, esi
    ret

section .note.GNU-stack noalloc noexec nowrite progbits
%endif
