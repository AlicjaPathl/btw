# Jak stworzyć własny System Operacyjny w BTW (`howToOsBtw.md`)

Ten poradnik prowadzi Cię **od całkowitego zera** do własnego, uruchamiającego się systemu operacyjnego 32-bit z obsługą ekranu tekstowego VGA (**Hello World OS**) oraz **klawiatury PS/2 przez przerwania sprzętowe (IDT + PIC + IRQ1)**.

Nie musisz jeszcze znać C ani asemblera — każda linia kodu jest dokładnie wytłumaczona, a resztę dopowiadają:
- [cTutorial.md](file:///home/debianbtw/PycharmProjects/btw/cTutorial.md) — pełny kurs języka C dla BTW i programowania niskopoziomowego,
- [asmTutorial.md](file:///home/debianbtw/PycharmProjects/btw/asmTutorial.md) — pełny kurs asemblera NASM dla BTW i OS.

---

## 1. Jak działa tworzenie OS w BTW (wersja 0.0.4)

W zwykłym programie (np. w Pythonie albo C na Linuksie) Twój kod korzysta z systemu operacyjnego (`printf`, `open`, `malloc`). Gdy **piszesz własny OS**, pod spodem **nie ma żadnego systemu** — jest tylko goły procesor, pamięć RAM, BIOS/UEFI i bootloader.

BTW automatyzuje cały trudny proces budowania jądra i obrazu dysku:
1. Kompiluje pliki `.asm` przez **NASM** i pliki `.c` przez **GCC** w trybie `freestanding` (bez standardowej biblioteki systemu).
2. Łączy obiekty (`.o`) w jedno jądro ELF przy pomocy skryptu linkera (`linker.ld`).
3. Tworzy gotowy obraz bootowalny **`.iso`** (GRUB / Limine) lub **`.img`** (RAW / FAT32 / UEFI).
4. Uruchamia obraz w emulatorze **QEMU** jedną komendą: `btw run`, albo otwiera sesję debugowania: `btw os gdb`.

---

## 2. Krok 0 — Sprawdzenie narzędzi (`btw os doctor`)

Zanim zaczniesz, sprawdź czy masz potrzebne narzędzia systemowe:

```bash
btw os doctor
```

Przykładowe wymagane narzędzia (Debian / Ubuntu):

```bash
sudo apt update
sudo apt install -y build-essential nasm binutils gcc-multilib \
    grub-pc-bin grub-common xorriso mtools dosfstools \
    qemu-system-x86 ovmf gdb
```

> [!TIP]
> `grub-pc-bin`, `xorriso` i `mtools` są wymagane przez `grub-mkrescue` do tworzenia bootowalnych obrazów `.iso`. Pakiet `ovmf` jest potrzebny tylko jeśli chcesz uruchamiać system w trybie UEFI.

---

## 3. Krok 1 — Twój pierwszy OS w 30 sekund (`btw os init`)

Utwórz nowy katalog i wygeneruj gotowy szkielet systemu operacyjnego:

```bash
mkdir moj_os
cd moj_os
btw os init grub
```

Dostępne szablony w `btw os init`:
- `btw os init grub64` *(lub `btw os init x86_64`)* — gotowe jądro **64-bit Long Mode (`x86_64`)** C + NASM (4-poziomowy paging PML4/PDPT/PD + GDT64) do obrazu `.iso`,
- `btw os init uefi` — natywna **64-bitowa aplikacja / OS UEFI (`BOOTX64.EFI`)** na `x86_64` w obrazie FAT32 `.img` uruchamiana przez OVMF,
- `btw os init grub` — jądro 32-bit C + NASM uruchamiane przez **GRUB (Multiboot)** do obrazu `.iso` *(najprostsze na start nauki IDT/przerwań)*,
- `btw os init limine` — nowoczesny szkielet **64-bit `x86_64`** pod bootloader **Limine** (`codeModel = "kernel"`),
- `btw os init raw` — czysty 16-bitowy sektor rozruchowy `boot.asm` (512 bajtów) jako surowy obraz `.img`.

Zbuduj i uruchom swój system w QEMU:

```bash
btw build
btw run
```

Jeśli QEMU otworzyło okno i wyświetliło komunikat powitalny — gratulacje, właśnie uruchomiłeś swój pierwszy własny kod bez udziału Linuksa ani Windowsa!

---

## 4. Co powstało w projekcie? (Szybka mapa plików)

Po wywołaniu `btw os init grub` masz 4 najważniejsze pliki:

1. **`.btw/btw.toml`** — konfiguracja projektu dla BTW:

```toml
[projekt]
name = "MyOS"
lang = ["c", "asm"]
version = "0.0.4"

[build]
files = ["src/*.asm", "src/*.c"]
out = "kernel.elf"
linkerScript = "src/linker.ld"

[os]
name = "MyOS"
arch = "x86"
bootloader = "grub"
freestanding = true

[os.image]
format = ["iso"]
name = "MyOS"

[os.vm]
type = "qemu"
memory = "256M"
cpu = 1

[runtime]
run = "os"
```

2. **`src/linker.ld`** — mówi linkerowi `ld`, pod jakim adresem pamięci ma umieścić jądro (`1 MB`, czyli `0x00100000`) i żeby nagłówek Multiboot znalazł się na samym początku pliku.
3. **`src/boot.asm`** — pierwsze instrukcje procesora po oddaniu kontroli przez GRUB-a: ustawia stos (`esp`), skacze do funkcji `kernel_main` w C i zatrzymuje CPU, jeśli `kernel_main` się zakończy.
4. **`src/kernel.c`** — serce systemu w języku C.

---

## 5. Podstawy od zera (bez znajomości ASM i C)

Zanim napiszemy własne Hello World i sterownik klawiatury, musisz wiedzieć tylko 4 rzeczy:

### A. Jak startuje komputer?
1. Włączasz komputer (lub QEMU).
2. **BIOS** sprawdza sprzęt i wczytuje bootloader (**GRUB**).
3. **GRUB** włącza 32-bitowy tryb chroniony procesora, szuka w pliku `kernel.elf` magicznej liczby `0x1BADB002` (Multiboot), ładuje jądro pod adres `1 MB` w RAM i skacze do etykiety `_start` w `boot.asm`.
4. `boot.asm` przygotowuje **stos** (kawałek RAM na zmienne tymczasowe funkcji) i wywołuje `kernel_main()` w C.

### B. Jak działa ekran tekstowy VGA (`0xB8000`)?
W trybie tekstowym karta graficzna mapuje ekran **80 kolumn x 25 wierszy** bezpośrednio pod adresem RAM `0xB8000`.
Każda kratka na ekranie zajmuje **2 bajty**:
- **Bajt 0 (młodszy):** kod znaku ASCII (np. `'A'` = `65`).
- **Bajt 1 (starszy):** atrybut koloru: starsze 4 bity = kolor tła, młodsze 4 bity = kolor liter (np. `0x0F` = biały na czarnym, `0x1F` = biały na niebieskim).

W języku C dostęp do tego adresu wygląda tak:

```c
volatile uint16_t *vga = (volatile uint16_t *)0xB8000;
vga[0] = (0x0F << 8) | 'A'; // znak 'A' biały na czarnym w lewym górnym rogu
```

Słowo kluczowe `volatile` jest **krytyczne**: mówi kompilatorowi C „nie optymalizuj ani nie usuwaj tego zapisu, bo ten adres to prawdziwy sprzęt (ekran), a nie zwykła zmienna”.

### C. Porty I/O (`outb` / `inb`)
Ekran VGA leży w pamięci RAM, ale urządzenia takie jak **klawiatura PS/2**, **kontroler przerwań PIC** czy **port szeregowy COM1** komunikują się przez osobną przestrzeń **portów I/O** (numery od `0x0000` do `0xFFFF`).
W C używa się dwóch krótkich funkcji ze wstawką asemblerową:
- `outb(port, wartosc)` — wyślij 1 bajt do urządzenia,
- `inb(port)` — odbierz 1 bajt z urządzenia.

### D. Co to jest przerwanie sprzętowe (IRQ + IDT)?
Bez przerwań program musiałby w kółko pytać klawiaturę: *„Czy ktoś nacisnął klawisz? A teraz? A teraz?”* (tzw. polling — marnuje 100% procesora).
Z przerwaniami procesor śpi instrukcją `hlt`. Gdy naciśniesz klawisz:
1. Klawiatura wysyła sygnał **IRQ1** do układu **PIC 8259** (kontroler przerwań).
2. PIC przekazuje numer przerwania do procesora (po przemapowaniu IRQ1 dostaje numer **33**, czyli `0x21`).
3. Procesor patrzy do tablicy **IDT (Interrupt Descriptor Table)** pod indeks `33` i natychmiast przerywa to, co robił, aby wykonać naszą funkcję obsługi klawiatury!
4. Funkcja odczytuje kod klawisza (*scancode*) z portu `0x60`, wysyła do PIC potwierdzenie **EOI** (`0x20` na port `0x20`) i wraca instrukcją `iretd`.

---

## 6. Lekcja 1 — Rozbudowane "Hello World OS"

W tej lekcji zrobimy czyste jądro z funkcjami:
- czyszczenie ekranu wybranym kolorem,
- wypisywanie napisów z obsługą znaku nowej linii `\n`,
- równoległe wysyłanie logów na port szeregowy `COM1` (`0x3F8`), dzięki czemu zobaczysz komunikaty również w terminalu.

Zastąp zawartość plików w projekcie z `btw os init grub`:

### `src/linker.ld`

```ld
ENTRY(_start)

SECTIONS
{
    . = 1M;

    .text BLOCK(4K) : ALIGN(4K)
    {
        *(.multiboot)
        *(.text*)
    }

    .rodata BLOCK(4K) : ALIGN(4K)
    {
        *(.rodata*)
    }

    .data BLOCK(4K) : ALIGN(4K)
    {
        *(.data*)
    }

    .bss BLOCK(4K) : ALIGN(4K)
    {
        *(COMMON)
        *(.bss*)
    }
}
```

### `src/boot.asm`

```nasm
bits 32

MB_MAGIC    equ 0x1BADB002
MB_FLAGS    equ 0x00000003
MB_CHECKSUM equ -(MB_MAGIC + MB_FLAGS)

section .multiboot
align 4
    dd MB_MAGIC
    dd MB_FLAGS
    dd MB_CHECKSUM

section .text
global _start
extern kernel_main

_start:
    cli                     ; wyłącz przerwania na czas konfiguracji
    mov esp, stack_top      ; ustaw wskaźnik stosu na górę zarezerwowanej pamięci
    push ebx                ; multiboot_info*
    push eax                ; magic number (0x2BADB002)
    call kernel_main        ; wejście do C

.hang:
    cli
    hlt
    jmp .hang

section .bss
align 16
stack_bottom:
    resb 16384              ; 16 KB stosu
stack_top:
```

### `src/kernel.c`

```c
#include <stdint.h>

#define VGA_WIDTH  80
#define VGA_HEIGHT 25
#define VGA_ADDR   ((volatile uint16_t *)0xB8000)

static int cursor_col = 0;
static int cursor_row = 0;
static uint8_t term_color = 0x0F; /* biały tekst na czarnym tle */

static inline void outb(uint16_t port, uint8_t val) {
    __asm__ volatile ("outb %0, %1" : : "a"(val), "Nd"(port));
}

static uint16_t vga_entry(char c, uint8_t color) {
    return ((uint16_t)color << 8) | (uint8_t)c;
}

static void term_clear(uint8_t color) {
    term_color = color;
    for (int y = 0; y < VGA_HEIGHT; y++) {
        for (int x = 0; x < VGA_WIDTH; x++) {
            VGA_ADDR[y * VGA_WIDTH + x] = vga_entry(' ', term_color);
        }
    }
    cursor_col = 0;
    cursor_row = 0;
}

static void term_scroll(void) {
    for (int y = 1; y < VGA_HEIGHT; y++) {
        for (int x = 0; x < VGA_WIDTH; x++) {
            VGA_ADDR[(y - 1) * VGA_WIDTH + x] = VGA_ADDR[y * VGA_WIDTH + x];
        }
    }
    for (int x = 0; x < VGA_WIDTH; x++) {
        VGA_ADDR[(VGA_HEIGHT - 1) * VGA_WIDTH + x] = vga_entry(' ', term_color);
    }
    cursor_row = VGA_HEIGHT - 1;
}

static void serial_putc(char c) {
    outb(0x3F8, (uint8_t)c);
}

static void term_putc(char c) {
    serial_putc(c);
    if (c == '\n') {
        cursor_col = 0;
        cursor_row++;
    } else {
        VGA_ADDR[cursor_row * VGA_WIDTH + cursor_col] = vga_entry(c, term_color);
        cursor_col++;
        if (cursor_col >= VGA_WIDTH) {
            cursor_col = 0;
            cursor_row++;
        }
    }
    if (cursor_row >= VGA_HEIGHT) {
        term_scroll();
    }
}

static void term_print(const char *s) {
    while (*s) {
        term_putc(*s++);
    }
}

void kernel_main(uint32_t magic, uint32_t mb_info) {
    (void)magic;
    (void)mb_info;

    term_clear(0x1F); /* biały tekst na niebieskim tle */
    term_print("========================================\n");
    term_print("   Hello World from MyOS (BTW 0.0.4)!   \n");
    term_print("========================================\n\n");
    term_print("System uruchomiony w trybie 32-bitowym.\n");

    for (;;) {
        __asm__ volatile ("hlt");
    }
}
```

Uruchom:

```bash
btw run
```

BTW skompiluje oba pliki do `.btw/oFiles/`, połączy je w `kernel.elf`, zbuduje `build/MyOS.iso` i uruchomi system w QEMU.

---

## 7. Lekcja 2 — Klawiatura PS/2 przez przerwania (IDT + PIC + IRQ1)

Teraz zamienimy nasz system w interaktywny OS, w którym **możesz pisać na klawiaturze** (obsługa liter, cyfr, spacji, `Enter`, `Backspace` oraz `Shift`).

### Co dodajemy w `src/boot.asm`?
1. `idt_load(uint32_t idtr_ptr)` — wykonuje instrukcję procesora `lidt`, czyli wczytuje naszą tablicę przerwań.
2. `irq1_stub` — niskopoziomowy „opakowywacz” przerwania klawiatury:
   - zapisuje wszystkie rejestry procesora (`pushad`),
   - wywołuje funkcję `irq1_handler_c` napisaną w C,
   - przywraca rejestry (`popad`),
   - kończy przerwanie specjalną instrukcją `iretd` (zwykłe `ret` zawiesiłoby CPU!).

Zaktualizuj `src/boot.asm`:

```nasm
bits 32

MB_MAGIC    equ 0x1BADB002
MB_FLAGS    equ 0x00000003
MB_CHECKSUM equ -(MB_MAGIC + MB_FLAGS)

section .multiboot
align 4
    dd MB_MAGIC
    dd MB_FLAGS
    dd MB_CHECKSUM

section .text
global _start
global idt_load
global irq1_stub
extern kernel_main
extern irq1_handler_c

_start:
    cli
    mov esp, stack_top
    push ebx
    push eax
    call kernel_main

.hang:
    cli
    hlt
    jmp .hang

; void idt_load(uint32_t idt_ptr_addr)
idt_load:
    mov eax, [esp + 4]
    lidt [eax]
    ret

; Obsługa sprzętowego przerwania klawiatury (IRQ1 -> wektor 33)
irq1_stub:
    pushad
    call irq1_handler_c
    popad
    iretd

section .bss
align 16
stack_bottom:
    resb 16384
stack_top:
```

### Co dzieje się w `src/kernel.c`?
1. **Struktura wpisu IDT (`struct idt_entry`)** — ma dokładnie 8 bajtów ułożonych tak, jak wymaga procesor x86 (`__attribute__((packed))` blokuje dodawanie pustych bajtów przez kompilator).
2. **Remapowanie PIC 8259 (`pic_remap_keyboard_only`)** — domyślnie w trybie BIOS przerwania sprzętowe IRQ 0..7 kolidują z wyjątkami procesora (numery 0..31). Przesuwamy je na numery **32..47**, dzięki czemu klawiatura (**IRQ1**) ląduje pod numerem **33 (`0x21`)**. Następnie na porcie `0x21` ustawiamy maskę `0xFD` (`11111101` binarnie — bit 1 wyzerowany, więc przepuszcza tylko IRQ1).
3. **`irq1_handler_c`** — czyta kod klawisza (*scancode*) z portu `0x60`:
   - gdy bit 7 (`0x80`) jest równy `1`, klawisz został **puszczony** (sprawdzamy tylko puszczenie klawisza Shift: `0xAA` / `0xB6`),
   - w przeciwnym razie klawisz został **naciśnięty** — tłumaczymy kod z tablicy US QWERTY na znak ASCII i drukujemy na VGA,
   - na końcu **zawsze** wysyłamy `outb(0x20, 0x20)` (EOI — End Of Interrupt), inaczej PIC nigdy nie przyśle kolejnego przerwania!

Zaktualizuj `src/kernel.c`:

```c
#include <stdint.h>

#define VGA_WIDTH  80
#define VGA_HEIGHT 25
#define VGA_ADDR   ((volatile uint16_t *)0xB8000)

static int cursor_col = 0;
static int cursor_row = 0;
static uint8_t term_color = 0x0F;
static int shift_pressed = 0;

/* --- Porty I/O --- */
static inline void outb(uint16_t port, uint8_t val) {
    __asm__ volatile ("outb %0, %1" : : "a"(val), "Nd"(port));
}

static inline uint8_t inb(uint16_t port) {
    uint8_t ret;
    __asm__ volatile ("inb %1, %0" : "=a"(ret) : "Nd"(port));
    return ret;
}

static inline void io_wait(void) {
    outb(0x80, 0);
}

/* --- Ekran VGA + port szeregowy --- */
static uint16_t vga_entry(char c, uint8_t color) {
    return ((uint16_t)color << 8) | (uint8_t)c;
}

static void term_update_hw_cursor(void) {
    uint16_t pos = (uint16_t)(cursor_row * VGA_WIDTH + cursor_col);
    outb(0x3D4, 0x0F);
    outb(0x3D5, (uint8_t)(pos & 0xFF));
    outb(0x3D4, 0x0E);
    outb(0x3D5, (uint8_t)((pos >> 8) & 0xFF));
}

static void term_clear(uint8_t color) {
    term_color = color;
    for (int y = 0; y < VGA_HEIGHT; y++) {
        for (int x = 0; x < VGA_WIDTH; x++) {
            VGA_ADDR[y * VGA_WIDTH + x] = vga_entry(' ', term_color);
        }
    }
    cursor_col = 0;
    cursor_row = 0;
    term_update_hw_cursor();
}

static void term_scroll(void) {
    for (int y = 1; y < VGA_HEIGHT; y++) {
        for (int x = 0; x < VGA_WIDTH; x++) {
            VGA_ADDR[(y - 1) * VGA_WIDTH + x] = VGA_ADDR[y * VGA_WIDTH + x];
        }
    }
    for (int x = 0; x < VGA_WIDTH; x++) {
        VGA_ADDR[(VGA_HEIGHT - 1) * VGA_WIDTH + x] = vga_entry(' ', term_color);
    }
    cursor_row = VGA_HEIGHT - 1;
}

static void term_putc(char c) {
    outb(0x3F8, (uint8_t)c);

    if (c == '\b') {
        if (cursor_col > 0) {
            cursor_col--;
        } else if (cursor_row > 0) {
            cursor_row--;
            cursor_col = VGA_WIDTH - 1;
        }
        VGA_ADDR[cursor_row * VGA_WIDTH + cursor_col] = vga_entry(' ', term_color);
    } else if (c == '\n') {
        cursor_col = 0;
        cursor_row++;
    } else {
        VGA_ADDR[cursor_row * VGA_WIDTH + cursor_col] = vga_entry(c, term_color);
        cursor_col++;
        if (cursor_col >= VGA_WIDTH) {
            cursor_col = 0;
            cursor_row++;
        }
    }

    if (cursor_row >= VGA_HEIGHT) {
        term_scroll();
    }
    term_update_hw_cursor();
}

static void term_print(const char *s) {
    while (*s) {
        term_putc(*s++);
    }
}

/* --- IDT (Tablica deskryptorów przerwań) --- */
struct idt_entry {
    uint16_t base_low;
    uint16_t selector;
    uint8_t  zero;
    uint8_t  type_attr;
    uint16_t base_high;
} __attribute__((packed));

struct idt_ptr {
    uint16_t limit;
    uint32_t base;
} __attribute__((packed));

static struct idt_entry idt[256];
static struct idt_ptr idtr;

extern void idt_load(uint32_t idt_ptr_addr);
extern void irq1_stub(void);

static uint16_t get_cs(void) {
    uint16_t cs;
    __asm__ volatile ("mov %%cs, %0" : "=r"(cs));
    return cs;
}

static void idt_set_gate(uint8_t num, uint32_t handler_addr, uint16_t sel, uint8_t flags) {
    idt[num].base_low  = (uint16_t)(handler_addr & 0xFFFF);
    idt[num].base_high = (uint16_t)((handler_addr >> 16) & 0xFFFF);
    idt[num].selector  = sel;
    idt[num].zero      = 0;
    idt[num].type_attr = flags; /* 0x8E = Present, Ring 0, 32-bit Interrupt Gate */
}

/* --- PIC 8259 --- */
static void pic_remap_keyboard_only(void) {
    /* ICW1: inicjalizacja obu układów PIC */
    outb(0x20, 0x11); io_wait();
    outb(0xA0, 0x11); io_wait();

    /* ICW2: nowe offsety przerwań (Master = 32, Slave = 40) */
    outb(0x21, 0x20); io_wait();
    outb(0xA1, 0x28); io_wait();

    /* ICW3: połączenie kaskadowe Master <-> Slave */
    outb(0x21, 0x04); io_wait();
    outb(0xA1, 0x02); io_wait();

    /* ICW4: tryb 8086 */
    outb(0x21, 0x01); io_wait();
    outb(0xA1, 0x01); io_wait();

    /* Maska: włącz tylko IRQ1 (klawiatura) na Master PIC */
    outb(0x21, 0xFD);
    outb(0xA1, 0xFF);
}

/* --- Klawiatura PS/2 (Scancode Set 1 -> ASCII) --- */
static const char kbd_map_lower[128] = {
    0,  27, '1','2','3','4','5','6','7','8','9','0','-','=', '\b',
    '\t','q','w','e','r','t','y','u','i','o','p','[',']','\n', 0,
    'a','s','d','f','g','h','j','k','l',';','\'','`',  0, '\\',
    'z','x','c','v','b','n','m',',','.','/',   0, '*',  0, ' ',
};

static const char kbd_map_upper[128] = {
    0,  27, '!','@','#','$','%','^','&','*','(',')','_','+', '\b',
    '\t','Q','W','E','R','T','Y','U','I','O','P','{','}','\n', 0,
    'A','S','D','F','G','H','J','K','L',':','\"','~',  0, '|',
    'Z','X','C','V','B','N','M','<','>','?',   0, '*',  0, ' ',
};

void irq1_handler_c(void) {
    uint8_t sc = inb(0x60);

    if (sc == 0x2A || sc == 0x36) {
        shift_pressed = 1;
    } else if (sc == 0xAA || sc == 0xB6) {
        shift_pressed = 0;
    } else if ((sc & 0x80) == 0 && sc < 128) {
        char ch = shift_pressed ? kbd_map_upper[sc] : kbd_map_lower[sc];
        if (ch != 0) {
            term_putc(ch);
        }
    }

    /* Powiadom Master PIC o zakończeniu obsługi przerwania (EOI) */
    outb(0x20, 0x20);
}

void kernel_main(uint32_t magic, uint32_t mb_info) {
    (void)magic;
    (void)mb_info;

    term_clear(0x0A); /* jasnozielony tekst na czarnym tle */
    term_print("MyOS 0.0.4 - Klawiatura PS/2 przez przerwania (IDT + PIC + IRQ1)\n");
    term_print("Wpisz dowolny tekst:\n> ");

    for (int i = 0; i < 256; i++) {
        idt_set_gate((uint8_t)i, 0, 0, 0);
    }

    /* Wektor 33 = 0x20 + 1 (IRQ1 klawiatury) */
    idt_set_gate(33, (uint32_t)irq1_stub, get_cs(), 0x8E);

    idtr.limit = (uint16_t)(sizeof(idt) - 1);
    idtr.base  = (uint32_t)&idt[0];
    idt_load((uint32_t)&idtr);

    pic_remap_keyboard_only();

    /* Włącz przerwania CPU */
    __asm__ volatile ("sti");

    for (;;) {
        __asm__ volatile ("hlt");
    }
}
```

Zbuduj i uruchom:

```bash
btw run
```

Kliknij okno QEMU i zacznij pisać! Każdy klawisz wywoła sprzętowe przerwanie IRQ1 i pojawi się natychmiast na ekranie Twojego systemu operacyjnego.

---

## 8. Systemy operacyjne **x86_64 (64-bit Long Mode oraz UEFI)**

Gdy opanujesz podstawy trybu 32-bitowego, BTW daje Ci pełne wsparcie dla nowoczesnych systemów **64-bitowych (`arch = "x86_64"`)** na dwa sposoby:
1. **BIOS / Multiboot -> Long Mode (`btw os init grub64` lub `btw os init x86_64`)** — klasyczny boot z przejściem do trybu 64-bitowego.
2. **Natywne UEFI (`btw os init uefi`)** — procesor startuje od razu w 64-bitowym Long Mode bez pisania kodu startowego w ASM (`BOOTX64.EFI`).

### Co BTW robi automatycznie dla `arch = "x86_64"`?
- Dodaje flagi krytyczne dla jądra 64-bit: `-ffreestanding -fno-stack-protector -fno-pie -mno-red-zone`.
- Gdy `disableSimd = true` *(domyślnie włączone przy `[os]`)*, dodaje `-mno-mmx -mno-sse -mno-sse2`, aby kompilator nie używał rejestrów SSE przed ich inicjalizacją w `CR0`/`CR4`.
- Gdy ustawisz `codeModel = "kernel"` (np. dla jąder mapowanych w górnej połowie pamięci `0xffffffff80000000` jak w Limine), automatycznie dodaje `-mcmodel=kernel`.
- Linkerowi przekazuje `-m elf_x86_64 -z max-page-size=0x1000`.

### Sposób A — `btw os init grub64` (64-bit Long Mode przez GRUB)

```bash
mkdir moj_os64 && cd moj_os64
btw os init grub64
btw run
```

Jak to działa krok po kroku?
1. GRUB uruchamia `_start` w `src/boot64.asm` w trybie 32-bitowym (`bits 32`), przekazując magic w `EAX` i adres `multiboot_info` w `EBX`.
2. `boot64.asm` tworzy minimalne **4-poziomowe tablice stronicowania (Paging)**:
   - `PML4[0] -> PDPT[0] -> PD[0..511]` (mapowanie tożsamościowe pierwszego **1 GiB RAM** stronami po 2 MiB).
3. Włącza `PAE` w `CR4`, ustawia bit `LME` w rejestrze MSR `IA32_EFER` (`0xC0000080`), włącza `PG` w `CR0` i ładuje **64-bitową tablicę GDT** (`0x08` = kod 64-bit).
4. Wykonuje daleki skok `jmp 0x08:long_mode_start` do `bits 64` i wywołuje w C funkcję `kmain64(uint32_t magic, uint64_t mb_info)` zgodnie z konwencją System V AMD64 (`RDI`, `RSI`).

#### Przerwania w x86_64 (16-bajtowy deskryptor IDT64 i `iretq`)
Uwaga: w trybie 64-bitowym każdy wpis tablicy IDT ma **16 bajtów** (a nie 8 jak w 32-bit!), a zamiast `iretd` / `pushad` używamy `iretq` oraz zapisu rejestrów `push rax ...`:

```c
struct idt_entry64 {
    uint16_t offset_low;
    uint16_t selector;
    uint8_t  ist;        /* 0 lub indeks stosu IST */
    uint8_t  type_attr;  /* 0x8E = Present, Ring 0, Interrupt Gate */
    uint16_t offset_mid;
    uint32_t offset_high;
    uint32_t zero;
} __attribute__((packed));

struct idt_ptr64 {
    uint16_t limit;
    uint64_t base;
} __attribute__((packed));
```

W `src/boot64.asm` funkcja `idt64_load(uint64_t idtr_addr)` jest już wyeksportowana i gotowa do użycia z C (`lidt [rdi]`).

### Sposób B — `btw os init uefi` (natywne `BOOTX64.EFI` + OVMF)

Do zbudowania systemu UEFI potrzebujesz kompilatora MinGW (`x86_64-w64-mingw32-gcc`) oraz firmware'u `ovmf` (sprawdź komendą `btw os doctor`):

```bash
mkdir moj_uefi_os && cd moj_uefi_os
btw os init uefi
btw run
```

BTW:
1. Kompiluje `src/efi_main.c` z flagami `-fshort-wchar -mno-red-zone -nostdlib -Wl,--subsystem,10 -e efi_main` do `build/BOOTX64.EFI`.
2. Tworzy dysk FAT32 `build/<Nazwa>.img` z plikiem `\EFI\BOOT\BOOTX64.EFI` (lub bootowalny obraz UEFI `.iso`, jeśli dodasz `"iso"` do `format`).
3. Uruchamia `qemu-system-x86_64 -bios /usr/share/ovmf/OVMF.fd ...` i wypisuje napis zarówno w oknie UEFI (GOP/ConOut), jak i przez port szeregowy `COM1` w terminalu.

---

## 9. Zaawansowane opcje OS w `.btw/btw.toml` (BTW 0.0.4)

W BTW `0.0.4` masz pełną kontrolę nad architekturą `x86` / `x86_64`, obrazami dysków i maszyną wirtualną QEMU:

```toml
[build]
files = ["src/*.asm", "src/*.c"]
out = "kernel.elf"
linkerScript = "linker.ld"       # opcjonalnie wykrywane automatycznie, jeśli istnieje linker.ld
cFlags = ["-O2", "-Wall", "-Wextra"]

[os]
name = "MyOS64"
arch = "x86_64"                  # "x86", "x86_64" lub "arm64"
bootloader = "grub"              # "grub", "limine", "uefi", "raw", "none"
freestanding = true              # automatycznie dodaje -ffreestanding -fno-stack-protector -mno-red-zone
codeModel = "kernel"             # opcjonalnie dla x86_64: "small", "kernel", "medium", "large"
disableSimd = true               # dodaje -mno-mmx -mno-sse -mno-sse2 (bezpieczne w jądrze przed inicjalizacją FPU)

[os.image]
format = ["iso", "img"]
name = "MyOS64"
size = "64M"                     # rozmiar obrazu .img (np. "32M", "64M", "128M")
filesystem = "fat32"             # "fat32", "fat16" albo "raw"

[os.vm]
type = "qemu"
memory = "512M"
cpu = 2
cpuModel = "max"                 # opcjonalnie: -cpu max / qemu64 / host
machine = "q35"                  # opcjonalnie: -machine q35 / pc
uefi = false                     # true -> automatycznie wykrywa OVMF.fd
serial = "stdio"                 # przekierowanie COM1 do terminala (opcjonalnie)
debugcon = false                 # true -> port 0xE9 debugcon (-debugcon stdio lub file:build/debugcon.log)
display = "gtk"                  # "gtk", "sdl", "vnc", "none"
gdb = false                      # true -> uruchamia serwer GDB na porcie :1234 (-s -S)
noReboot = true                  # ułatwia wyłapanie Triple Fault zamiast pętli restartu
```

### Dodatkowe komendy OS w BTW:
- `btw os doctor` — sprawdza zainstalowane narzędzia (GCC, MinGW UEFI, NASM, `ld`, `grub-mkrescue`, `/usr/lib/grub/x86_64-efi`, `xorriso`, `mtools`, `qemu`, `OVMF`, `gdb`).
- `btw os init <grub|grub64|x86_64|uefi|limine|raw>` — tworzy gotowy projekt startowy.
- `btw os image` — buduje jądro oraz generuje wyłącznie obrazy `.iso` / `.img` bez uruchamiania QEMU.
- `btw os gdb` — uruchamia QEMU wstrzymane na starcie (`-s -S`) gotowe na podłączenie `gdb`:

```bash
# Terminal 1:
btw os gdb

# Terminal 2:
gdb build/kernel.elf
(gdb) target remote :1234
(gdb) break kmain64
(gdb) continue
```

---

## 10. Co dalej?

Aby pisać własne sterowniki, system plików, zarządzanie pamięcią (paging) i wielozadaniowość, przejdź do kursów językowych:
- [cTutorial.md](file:///home/debianbtw/PycharmProjects/btw/cTutorial.md) — wskaźniki, struktury `__attribute__((packed))`, operacje bitowe, `volatile` i organizacja dużego kodu C w BTW.
- [asmTutorial.md](file:///home/debianbtw/PycharmProjects/btw/asmTutorial.md) — rejestry CPU, stos, konwencje wywołań z C, tryby pracy x86/x86_64 oraz procedury przerwań w NASM.
