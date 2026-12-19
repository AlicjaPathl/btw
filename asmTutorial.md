# Kurs asemblera NASM w BTW (`asmTutorial.md`)

Ten poradnik tłumaczy asembler **NASM (x86 i x86_64)** od zera w kontekście narzędzia **BTW (0.0.4)** — zarówno do łączenia szybkich funkcji z językiem C, jak i do pisania **bootsectorów oraz jąder własnych systemów operacyjnych**.

> [!TIP]
> Zobacz także: [cTutorial.md](file:///home/debianbtw/PycharmProjects/btw/cTutorial.md) oraz kompletny poradnik tworzenia systemu operacyjnego [howToOsBtw.md](file:///home/debianbtw/PycharmProjects/btw/howToOsBtw.md).

---

## 1. Jak BTW obsługuje pliki `.asm`?

BTW używa kompilatora **NASM** i automatycznie dobiera format wyjściowy na podstawie konfiguracji w `.btw/btw.toml`:
- **Zwykła aplikacja Linux (`x86_64` / `x86`)**: `nasm -f elf64` lub `nasm -f elf32` -> plik `.o` w `.btw/oFiles/` -> linkowanie z C przez `ld` / `gcc`.
- **Cross-compile na Windows (`x86_64`)**: `nasm -f win64` -> plik `.o` -> plik `.exe` / `.dll`.
- **Sektor rozruchowy OS (`bootloader = "raw"` w `[os]`)**: `nasm -f bin` -> surowy plik binarny np. `boot.bin` (512 bajtów) umieszczany w `build/*.img`.
- **Jądro OS (`grub` / `limine`)**: `nasm -f elf32` lub `nasm -f elf64` łączone z C według skryptu `linkerScript`.

Przykładowa konfiguracja C + ASM w `.btw/btw.toml`:

```toml
[projekt]
name = "asm-demo"
lang = ["c", "asm"]
version = "0.0.4"
debug = false

[build]
workDir = "src/"
files = ["*.c", "*.asm"]
out = "app"

[runtime]
run = "c"
execute = "app"
```

---

## 2. Rejestry procesora x86 / x86_64

Rejestry to najszybsze „zmienne” umieszczone bezpośrednio wewnątrz procesora.
Każdy rejestr 64-bitowy zawiera w sobie mniejsze kawałki (32, 16 i 8 bitów):

| 64-bit | 32-bit | 16-bit | 8-bit (młodszy) | Typowa rola |
|---|---|---|---|---|
| `RAX` | `EAX` | `AX` | `AL` | Akumulator, **wartość zwracana z funkcji** |
| `RBX` | `EBX` | `BX` | `BL` | Rejestr bazowy |
| `RCX` | `ECX` | `CX` | `CL` | Licznik pętli, 4. argument (SysV) / 1. argument (Win64) |
| `RDX` | `EDX` | `DX` | `DL` | Dane / numer portu I/O (`in al, dx`, `out dx, al`) |
| `RSI` | `ESI` | `SI` | `SIL` | Indeks źródłowy (*Source Index*) |
| `RDI` | `EDI` | `DI` | `DIL` | Indeks docelowy (*Destination Index*) |
| `RSP` | `ESP` | `SP` | — | **Wskaźnik szczytu stosu** (*Stack Pointer*) |
| `RBP` | `EBP` | `BP` | — | Wskaźnik ramki stosu (*Base Pointer*) |

Dodatkowo procesor posiada rejestr wskaźnika instrukcji (`RIP` / `EIP` — adres aktualnie wykonywanego rozkazu) oraz rejestr flag (`RFLAGS` / `EFLAGS`), m.in.:
- `ZF` (*Zero Flag*) — wynik poprzedniej operacji wyszedł zero,
- `CF` (*Carry Flag*) — nastąpiło przeniesienie/pożyczka,
- `IF` (*Interrupt Flag*) — czy przerwania sprzętowe są włączone (`sti` włącza, `cli` wyłącza).

---

## 3. Budowa pliku `.asm` (sekcje i dane)

Składnia NASM dzieli kod na sekcje oraz przypomina czytelny format `instrukcja cel, źródło`:

```nasm
bits 32                     ; tryb 32-bitowy (dla 64-bit piszemy: bits 64)

section .rodata             ; stałe tylko do odczytu
    powitanie db "Hello!", 0    ; napis ASCII zakończony zerem

section .data               ; zmienne zainicjalizowane
    licznik dd 42               ; 32-bitowa liczba (Double Word = 4 bajty)

section .bss                ; zmienne niezainicjalizowane (wyzerowane przy starcie)
    bufor resb 1024             ; rezerwuje 1024 bajty

section .text               ; kod programu
global moja_funkcja         ; eksportuje symbol dla linkera / języka C
extern funkcja_z_c          ; importuje symbol z innego pliku (.c lub .asm)

moja_funkcja:
    mov eax, [licznik]      ; wczytaj wartość spod adresu licznik do EAX
    ret                     ; powrót do wywołującego
```

### Najważniejsze dyrektywy danych w NASM
- `db` (*Define Byte*) — 1 bajt, np. `db 0x55`, `db "ABC", 10, 0`
- `dw` (*Define Word*) — 2 bajty, np. `dw 0xAA55`
- `dd` (*Define Doubleword*) — 4 bajty, np. `dd 0x1BADB002`
- `dq` (*Define Quadword*) — 8 bajtów
- `resb N` — zarezerwuj `N` bajtów w `.bss`
- `equ` — stała czasu kompilacji, np. `VGA_PORT equ 0x3D4`
- `times N ...` — powtórz definicję `N` razy (klasyk w bootsectorze: `times 510 - ($ - $$) db 0`)

---

## 4. Nawiasy kwadratowe `[]` w NASM (kluczowa zasada!)

Początkujący najczęściej mylą adres z wartością spod adresu. W NASM reguła jest bezwzględna:
- **Bez nawiasów (`mov eax, bufor`)** — kopiujesz **adres** etykiety `bufor` (jak `&bufor` w C).
- **Z nawiasami (`mov eax, [bufor]`)** — kopiujesz **wartość z pamięci** spod tego adresu (jak `*bufor` w C).

Możesz też podawać złożone adresy bezpośrednio w nawiasach:

```nasm
mov al, [ebx + ecx*2 + 4]   ; odczytaj bajt spod (ebx + 2*ecx + 4)
mov dword [0xB8000], 0x0F41 ; zapisz znak VGA bezpośrednio pod adres fizyczny
```

Słowa `byte`, `word`, `dword`, `qword` mówią NASM-owi, ile bajtów zapisać lub odczytać, gdy oba argumenty nie jednoznacznie określają rozmiaru.

---

## 5. Najważniejsze instrukcje CPU

### Kopiowanie i adresy
- `mov dst, src` — kopiuje `src` do `dst` (uwaga: nie można robić `mov [a], [b]` bezpośrednio z pamięci do pamięci!)
- `lea dst, [expr]` — oblicza adres `[expr]` i zapisuje sam adres do `dst` (bez czytania pamięci)

### Arytmetyka i bity
- `add a, b` (`a = a + b`), `sub a, b` (`a = a - b`)
- `inc a` (`a++`), `dec a` (`a--`)
- `imul a, b` (mnożenie ze znakiem)
- `and`, `or`, `xor`, `not`
  - trik profesjonalistów: `xor eax, eax` zeruje rejestr `EAX` szybciej i krócej niż `mov eax, 0`!
- `shl a, N` / `shr a, N` — przesunięcie bitów w lewo / prawo

### Porównania i skoki warunkowe
`cmp a, b` odejmuje `a - b` tylko po to, aby ustawić flagi (nie niszczy `a`), a `test a, b` wykonuje bitowe `AND`:

```nasm
    cmp eax, 10
    je  .rowne          ; Jump if Equal (eax == 10)
    jne .rozne          ; Jump if Not Equal (eax != 10)
    jl  .mniejsze       ; Jump if Less (ze znakiem)
    jg  .wieksze        ; Jump if Greater (ze znakiem)

    test al, 0x80       ; sprawdź czy bit 7 jest zapalony
    jnz  .bit_zapalony  ; Jump if Not Zero
```

### Stos (`push`, `pop`, `call`, `ret`)
Stos rośnie **w dół** (od wyższych adresów do niższych!).
- `push eax` — zmniejsza `ESP` o 4 i wrzuca `EAX` na stos.
- `pop eax` — zdejmuje 4 bajty ze stosu do `EAX` i zwiększa `ESP` o 4.
- `call fn` — wrzuca adres powrotu na stos i skacze do `fn`.
- `ret` — zdejmuje adres powrotu ze stosu i wraca do miejsca wywołania.

---

## 6. Jak C rozmawia z ASM? (Konwencje wywołań / ABI)

Żeby wywołać funkcję z ASM w C (i odwrotnie), musisz wiedzieć, gdzie C wrzuca argumenty i skąd odbiera wynik.

### A. Linux / OS 32-bit (`cdecl` — używane w kernelach 32-bit jak w `howToOsBtw.md`)
- Argumenty leżą na **stosie** od prawej do lewej:
  - `[esp + 0]` — adres powrotu (`call`)
  - `[esp + 4]` — **1. argument**
  - `[esp + 8]` — **2. argument**
- Wynik zwracasz w `EAX`.

Przykład funkcji `int add32(int a, int b)`:

```nasm
bits 32
section .text
global add32

add32:
    mov eax, [esp + 4]      ; pierwszy argument (a)
    add eax, [esp + 8]      ; dodaj drugi argument (b)
    ret                     ; wynik w EAX
```

### B. Linux 64-bit (`System V AMD64 ABI`)
- Pierwsze 6 argumentów całkowitych idzie w rejestrach: **`RDI`, `RSI`, `RDX`, `RCX`, `R8`, `R9`**.
- Wynik zwracasz w **`RAX`**.

Przykład funkcji `long add64(long a, long b)`:

```nasm
bits 64
section .text
global add64

add64:
    lea rax, [rdi + rsi]    ; rdi = a, rsi = b, wynik -> rax
    ret
```

### C. Windows 64-bit (`Microsoft x64 ABI`, przy `crossCompile = true` / `os = ["windows"]`)
- Pierwsze 4 argumenty całkowite idą w rejestrach: **`RCX`, `RDX`, `R8`, `R9`**.
- Wynik zwracasz w **`RAX`**.

Jeśli piszesz bibliotekę cross-platformową w NASM dla Linuxa i Windowsa, możesz wykrywać format za pomocą makra `%ifidn __OUTPUT_FORMAT__, win64`:

```nasm
bits 64
section .text
global add_cross

add_cross:
%ifidn __OUTPUT_FORMAT__, win64
    lea rax, [rcx + rdx]
%else
    lea rax, [rdi + rsi]
%endif
    ret
```

> [!NOTE]
> Na Linuksie plik wynikowy ELF nie potrzebuje dopisku `section .note.GNU-stack`, ale dobrze dodać `section .note.GNU-stack noalloc noexec nowrite progbits` na końcu plików ELF pod Linuxa, żeby linker nie zgłaszał ostrzeżenia o wykonywalnym stosie (BTW w razie potrzeby używa domyślnych reguł linkera).

---

## 7. Asembler w systemach operacyjnych (OS Dev)

W systemie operacyjnym jest kilka rzeczy, których **nie da się zapisać w czystym C** (albo wymagają ASM):

### 1. Sektor rozruchowy BIOS 16-bit (`btw os init raw`)

Po włączeniu komputera BIOS wczytuje pierwsze 512 bajtów dysku pod adres `0x7C00` w trybie **16-bit Real Mode**. Sektor musi kończyć się bajtami `0x55`, `0xAA`:

```nasm
bits 16
org 0x7c00

start:
    cli
    xor ax, ax
    mov ds, ax
    mov es, ax
    mov ss, ax
    mov sp, 0x7c00
    sti

    mov si, msg
.print_loop:
    lodsb                   ; wczytaj znak z [DS:SI] do AL i zwiększ SI
    test al, al
    jz .halt
    mov ah, 0x0e            ; funkcja BIOS: wypisz znak w trybie teletype
    int 0x10                ; wywołanie przerwania BIOS ekranu
    jmp .print_loop

.halt:
    cli
    hlt
    jmp .halt

msg: db "Hello from raw boot sector!", 13, 10, 0

times 510 - ($ - $$) db 0
dw 0xAA55
```

### 2. Punkt startowy jądra 32-bit z GRUB-a (`section .multiboot`)

```nasm
bits 32
section .multiboot
align 4
    dd 0x1BADB002                   ; magic
    dd 0x00000003                   ; flags
    dd -(0x1BADB002 + 0x00000003)   ; checksum (suma == 0)

section .text
global _start
extern kernel_main

_start:
    mov esp, stack_top
    call kernel_main
.hang:
    cli
    hlt
    jmp .hang

section .bss
align 16
    resb 16384
stack_top:
```

### 3. Instrukcje specjalne dla sterowników i przerwań
- `out dx, al` / `in al, dx` — wysyłanie i odbieranie bajtu z portu I/O (np. klawiatura `0x60`, PIC `0x20`/`0x21`, COM1 `0x3F8`).
- `lidt [eax]` — załadowanie tablicy przerwań **IDT** z adresu przekazanego z C.
- `lgdt [eax]` — załadowanie tablicy segmentów **GDT**.
- `pushad` / `popad` — błyskawiczny zapis/odczyt wszystkich 8 rejestrów 32-bitowych podczas obsługi przerwania.
- `iretd` — powrót z przerwania sprzętowego 32-bit (zamiast zwykłego `ret` zdejmuje też `CS` oraz `EFLAGS`).
- `cli` / `sti` / `hlt` — wyłączenie przerwań, włączenie przerwań, uśpienie procesora do kolejnego przerwania.

Pełny, działający przykład użycia `idt_load`, `pushad`/`popad`/`iretd` oraz obsługi klawiatury PS/2 w BTW znajdziesz w [howToOsBtw.md](file:///home/debianbtw/PycharmProjects/btw/howToOsBtw.md).
