# Kurs języka C w BTW (`cTutorial.md`)

Ten poradnik uczy języka **C od podstaw aż po programowanie niskopoziomowe i pisanie systemów operacyjnych** przy użyciu narzędzia **BTW (0.0.4)**.

Wszystkie przykłady sprawdzisz u siebie komendami `btw build` i `btw run`.

> [!TIP]
> Jeśli chcesz najpierw zobaczyć gotowy system operacyjny krok po kroku, zajrzyj do [howToOsBtw.md](file:///home/debianbtw/PycharmProjects/btw/howToOsBtw.md). Jeśli interesuje Cię sam asembler, zobacz [asmTutorial.md](file:///home/debianbtw/PycharmProjects/btw/asmTutorial.md).

---

## 1. Jak BTW buduje kod w C?

Kiedy uruchamiasz `btw build`, BTW:
1. Odczytuje pliki z `.btw/btw.toml` (w tym wzorce z gwiazdką, np. `["src/*.c", "src/**/*.c"]`).
2. Śledzi nagłówki `.h` dzięki plikom zależności `.d` — gdy zmienisz `include/moje.h`, BTW automatycznie przekompiluje tylko te pliki `.c`, które go używają.
3. Zapisuje skompilowane obiekty `.o` do `.btw/oFiles/` (korzystając z równoległości `[jobs]`).
4. Linkuje całość do katalogu `build/` (albo `release/` przy `btw release`).

### Przykładowa konfiguracja zwykłej aplikacji w C (`.btw/btw.toml`)

```toml
[projekt]
name = "moj-program"
lang = ["c"]
version = "0.0.4"
debug = false

[build]
workDir = "src/"
files = ["*.c"]
include = "include/"
out = "app"
cFlags = ["-Wall", "-Wextra", "-O2"]

[runtime]
run = "c"
execute = "app"
```

### Różnica między zwykłym C a C dla OS (`freestanding`)

| Cecha | Zwykła aplikacja (`hosted`) | System operacyjny (`freestanding`) |
|---|---|---|
| Punkt startu | `int main(void)` | `void kernel_main(void)` (wywoływane przez `boot.asm`) |
| Standardowe biblioteki | Działa `<stdio.h>`, `printf`, `malloc` | Brak systemu -> brak `stdio.h`, `stdlib.h`! |
| Co jest dostępne zawsze? | Pełne libc | `<stdint.h>`, `<stddef.h>`, `<stdbool.h>` (nagłówki kompilatora) |
| Flaga w `.btw/btw.toml` | Domyślna | Sekcja `[os]` automatycznie włącza `freestanding = true` |

---

## 2. Pierwszy program w C

Utwórz plik `src/main.c`:

```c
#include <stdio.h>

int main(void) {
    printf("Witaj w C z BTW!\n");
    return 0;
}
```

Uruchomienie:

```bash
btw run
```

Co tu się stało?
- `#include <stdio.h>` dołącza deklarację funkcji `printf`.
- `int main(void)` to funkcja główna, od której startuje zwykły program.
- `return 0;` zwraca do systemu operacyjnego informację „program zakończył się bez błędu”.

---

## 3. Zmienne i typy danych (ważne w OS!)

W C każda zmienna ma stały typ i zajmuje określoną liczbę bajtów w pamięci:

| Typ | Typowy rozmiar | Zakres / Zastosowanie |
|---|---|---|
| `char` | 1 bajt | Pojedynczy znak ASCII lub liczba -128..127 |
| `int` | 4 bajty (x86/x64) | Zwykłe liczby całkowite |
| `unsigned int` | 4 bajty | Tylko liczby >= 0 |
| `float` / `double` | 4 / 8 bajtów | Liczby zmiennoprzecinkowe *(uwaga: w prostych jądrach OS wyłącza się FPU/SSE!)* |

### Typy o gwarantowanym rozmiarze (`<stdint.h>`)
W programowaniu sprzętowym i OS **rozmiar musi być znany co do bita**, dlatego zamiast gołego `int` czy `long` używaj `<stdint.h>` (działa też w OS bez systemu!):

```c
#include <stdint.h>

uint8_t  bajt = 0xFF;        // dokładnie 8 bitów (0..255)
uint16_t slowo = 0xB800;     // dokładnie 16 bitów (np. znak VGA)
uint32_t adres32 = 0x100000; // dokładnie 32 bity
uint64_t adres64 = 0ULL;     // dokładnie 64 bity
int32_t  zeZnakiem = -42;    // 32 bity ze znakiem
```

---

## 4. Warunki, pętle i funkcje

### Warunki `if` / `else` i `switch`

```c
int kod = 2;

if (kod == 0) {
    // OK
} else if (kod > 0) {
    // Ostrzeżenie
} else {
    // Błąd
}

switch (kod) {
    case 1:
        break;
    case 2:
        break;
    default:
        break;
}
```

### Pętle `for` i `while`

```c
// Policz od 0 do 9
for (int i = 0; i < 10; i++) {
    // powtarza się 10 razy
}

// Dopóki wskaźnik nie trafi na znak końca napisu '\0'
const char *tekst = "BTW OS";
while (*tekst != '\0') {
    tekst++;
}
```

Nieskończona pętla w systemie operacyjnym (zamiast kończyć program, usypiamy CPU):

```c
for (;;) {
    __asm__ volatile ("hlt");
}
```

---

## 5. Podział kodu na pliki `.h` i `.c`

W większym projekcie deklaracje dajesz do `include/screen.h`, a kod do `src/screen.c`.

`include/screen.h`:

```c
#ifndef SCREEN_H
#define SCREEN_H

#include <stdint.h>

void screen_clear(uint8_t color);
void screen_print(const char *msg);

#endif
```

Dyrektywy `#ifndef SCREEN_H ... #define SCREEN_H ... #endif` (tzw. *include guard*) chronią przed błędem podwójnego wczytania tego samego pliku `.h`.

W pliku `src/main.c` lub `src/kernel.c` dołączasz własny plik w cudzysłowiu:

```c
#include "screen.h"
```

---

## 6. Wskaźniki i tablice (fundament języka C)

**Wskaźnik** to zmienna przechowująca **adres w pamięci RAM** zamiast samej wartości.

```c
int x = 10;
int *ptr = &x;   // & pobiera adres zmiennej x
*ptr = 25;       // * zapisuje 25 pod tym adresem -> teraz x == 25!
```

### Tablice i napisy
Napis w C to po prostu tablica znaków `char` zakończona zerem (`'\0'`):

```c
char napis[] = "Hello"; // w pamięci: {'H', 'e', 'l', 'l', 'o', '\0'}
```

W trybie **freestanding** (własny OS) nie masz funkcji `strlen` ani `memcpy` ze standardowej biblioteki — piszesz własne w kilku linijkach:

```c
#include <stddef.h>
#include <stdint.h>

size_t kstrlen(const char *s) {
    size_t len = 0;
    while (s[len] != '\0') {
        len++;
    }
    return len;
}

void *kmemcpy(void *dst, const void *src, size_t n) {
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    for (size_t i = 0; i < n; i++) {
        d[i] = s[i];
    }
    return dst;
}
```

### Rzutowanie adresu fizycznego na wskaźnik (pisanie do sprzętu!)
W systemie operacyjnym możesz zamienić dowolną liczbę (adres sprzętowy) na wskaźnik:

```c
volatile uint16_t *vga = (volatile uint16_t *)0xB8000;
vga[0] = (0x0A << 8) | '!'; // zielone '!' w lewym górnym rogu ekranu
```

---

## 7. Operacje bitowe (niezbędne przy sterownikach)

Sprzęt używa pojedynczych bitów jako przełączników (flag).

| Operator | Nazwa | Przykład i działanie |
|---|---|---|
| `&` | AND | `val & 0x80` — sprawdza, czy bit 7 jest zapalony |
| `\|` | OR | `(color << 8) \| ch` — łączy dwa bajty w jedną wartość |
| `^` | XOR | `flags ^ 0x01` — odwraca bit 0 |
| `~` | NOT | `~(uint8_t)0x02` — wszystkie bity na 1 oprócz bitu 1 |
| `<<` | Przesunięcie w lewo | `1 << 3` daje `8` (bit nr 3) |
| `>>` | Przesunięcie w prawo | `(addr >> 16) & 0xFFFF` — wyciąga górne 16 bitów adresu |

Przykład z prawdziwego OS — sprawdzanie czy klawisz został puszczony (`bit 7 == 1` w kodzie klawiatury PS/2):

```c
uint8_t scancode = inb(0x60);
if (scancode & 0x80) {
    // bit 7 zapalony -> klawisz puszczony
} else {
    // bit 7 wyzerowany -> klawisz naciśnięty
}
```

---

## 8. Struktury i `__attribute__((packed))`

Struktura (`struct`) grupuje powiązane pola w jeden rekord:

```c
struct kolor_punktu {
    uint8_t r;
    uint8_t g;
    uint8_t b;
};
```

### Uwaga na wyrównanie pamięci (padding) w OS!
Domyślnie kompilator C dla wydajności potrafi wstawiać „niewidzialne puste bajty” między polami struktury.
Gdy definiujesz struktury sprzętowe dla procesora (np. **IDT**, **GDT**, nagłówki plików binarnych), musisz tego zabronić przez `__attribute__((packed))`:

```c
struct idt_entry {
    uint16_t base_low;
    uint16_t selector;
    uint8_t  zero;
    uint8_t  type_attr;
    uint16_t base_high;
} __attribute__((packed));
```

Bez `packed` procesor odczytałby przesunięte bajty i system natychmiast by się zresetował (Triple Fault).

---

## 9. `volatile` i wstawki asemblerowe w C

### Po co jest `volatile`?
Kompilator C z flagą `-O2` usuwa „niepotrzebne” odczyty i zapisy pamięci.
Jeśli zapisujesz dane do pamięci ekranu (`0xB8000`) albo zmiennej modyfikowanej przez przerwanie IRQ, **zawsze** oznacz ją jako `volatile`:

```c
volatile uint32_t ticks = 0; // zmieniana w przerwaniu timera
```

### Krótkie instrukcje CPU wewnątrz C (`inline asm`)
Aby w C wywołać instrukcję niedostępną bezpośrednio w języku C (np. `outb`, `inb`, `hlt`, `sti`, `cli`), używamy `__asm__ volatile`:

```c
static inline void outb(uint16_t port, uint8_t val) {
    __asm__ volatile ("outb %0, %1" : : "a"(val), "Nd"(port));
}

static inline uint8_t inb(uint16_t port) {
    uint8_t ret;
    __asm__ volatile ("inb %1, %0" : "=a"(ret) : "Nd"(port));
    return ret;
}
```

---

## 10. Łączenie C z kodem NASM w BTW

W BTW wystarczy dodać oba pliki do `files` w `.btw/btw.toml`:

```toml
[projekt]
name = "c-plus-asm"
lang = ["c", "asm"]
version = "0.0.4"

[build]
workDir = "src/"
files = ["*.c", "*.asm"]
out = "program"
```

1. **Wywołanie funkcji z ASM w C:**
   - W `.asm`: zadeklaruj `global add_nums`.
   - W `.c`: zadeklaruj `extern int add_nums(int a, int b);` i wywołaj normalnie `add_nums(3, 4)`.
2. **Wywołanie funkcji z C w ASM:**
   - W `.c`: napisz normalną funkcję bez `static`, np. `void kernel_main(void)`.
   - W `.asm`: zadeklaruj `extern kernel_main` i użyj `call kernel_main`.

Więcej o przekazywaniu argumentów i rejestrach między C a ASM znajdziesz w [asmTutorial.md](file:///home/debianbtw/PycharmProjects/btw/asmTutorial.md).
