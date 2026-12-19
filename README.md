# BTW (`0.0.4`)

Lekki system budowania i narzędzie CLI do projektów w **C**, **ASM (NASM)**, **Pythonie** oraz tworzenia **własnych systemów operacyjnych (OS Dev)**.

Pełne poradniki po polsku:
- [tutorial.md](tutorial.md) — ogólny poradnik BTW
- [howToOsBtw.md](howToOsBtw.md) — jak stworzyć własny OS od zera (Hello World OS + klawiatura PS/2 przez przerwania IDT/PIC/IRQ1)
- [cTutorial.md](cTutorial.md) — kurs języka C dla BTW i programowania niskopoziomowego
- [asmTutorial.md](asmTutorial.md) — kurs asemblera NASM dla BTW i OS

## Możliwości

- **Inicjalizacja projektu (`btw init`)**: tworzy `.btw/btw.toml` (domyślnie `debug = false`), `.btw/oFiles/` oraz środowisko wirtualne `.btw/venv/`.
- **Budowanie przyrostowe (`btw build`, `btw release`)**:
  - **C / ASM**: kompilacja `.c` (`gcc` / `mingw-w64`) oraz `.asm` (`nasm`) do `.btw/oFiles/<os>-<arch>/` z obsługą wildcardów w `files` i `include` (np. `*.c`, `**/*.c`).
  - **Python**: kompilacja projektów `.py` do natywnego pliku wykonywalnego **ELF** (Linux) lub **`.exe`** (Windows / Linux przez Wine) za pomocą `pyinstaller` (lub `nuitka`).
  - Śledzenie zależności nagłówków przez pliki `.d` (`gcc -MMD -MP` i `nasm -MD`), cache hashy SHA-256 w `.btw/hashes.json` oraz pamięć obiektów w `.btw/cache/` (`btw cache` / `btw clean`) — rekompiluje tylko pliki faktycznie dotknięte zmianą nagłówka lub źródła.
  - Równoległa kompilacja przez sekcję `[jobs]` oraz linkowanie dużych projektów przez `@link.rsp`.
  - Cross-kompilacja z konfiguracji `[build]` (`linux` ELF / `.so` oraz `windows` `.exe` / `.dll` — przez `type = "shared"` lub `outFormat = ["so", "dll"]`).
- **Uruchamianie (`btw run`)**:
  - Dla `run = "py"` uruchamia skrypt w `.btw/venv`.
  - Dla `run = "c"` buduje wersję `build/` i uruchamia plik binarny z flagami.
- **Zarządzanie pakietami i instalacja**:
  - `btw --install-pip <pakiet...>` instaluje pakiety bezpośrednio do `.btw/venv`.
  - `btw --install-build` buduje i instaluje plik wynikowy z `build/` do `/usr/bin` (Linux) lub katalogu użytkownika w `PATH` (Windows).
  - **BTW Service Manager (`systemd` na Linuxie)**: `btw --add-systemd <program>` generuje i instaluje usługę `.service` (z obsługą `.btw/venv`, ścieżek bezwzględnych i sekcji `[service]`), a `btw service <start|stop|restart|status|logs|remove> [nazwa]` zarządza usługą.
- **Projekty systemów operacyjnych (`[os]`, `[os.image]`, `[os.vm]`, `btw os`)**:
  - `btw os doctor` — diagnostyka narzędzi (`gcc`, `x86_64-w64-mingw32-gcc`, `nasm`, `ld`, `grub-mkrescue`, `/usr/lib/grub/x86_64-efi`, `xorriso`, `mtools`, `mkfs.fat`, `qemu`, `OVMF`, `gdb`).
  - `btw os init <grub|grub64|x86_64|uefi|limine|raw>` — generowanie kompletnych projektów startowych OS (32-bit GRUB Multiboot, **64-bit `x86_64` Long Mode z pagingiem PML4/GDT64**, **natywne `x86_64` UEFI `BOOTX64.EFI` + OVMF**, 64-bit Limine `kernel`, 16-bit raw boot sector).
  - `btw os image` oraz `btw os gdb` — budowanie obrazów `.iso` / `.img` (`fat32` / `fat16` / `raw`, El Torito UEFI ISO, `size`, OVMF) i debugowanie w QEMU + GDB (`-s -S`, `-cpu`, `-machine`, `-debugcon`), z automatycznymi flagami `freestanding` (`-mno-red-zone`, `disableSimd`, `codeModel`) oraz wykrywaniem `linker.ld` / `linkerScript`.
- **Szyfrowanie plików (`btw encrypt`, `btw decrypt`)**:
  - Uwierzytelnione szyfrowanie **AES-256-GCM** (derywacja klucza **Scrypt**) na podstawie sekcji `[crypt]` w `.btw/btw.toml`.
- **Aplikacje okienkowe GUI (bez terminala)**:
  - **`btwLinuxGui`** (natywne GTK 3 z fallbackiem do Tkinter) oraz **`btwWindowsGui.exe`** (Tkinter) — wybór folderu projektu, klikalne akcje (`Init`, `Build`, `Release`, `Run`, `Cache`, `Clean`, `Install Build`, `Install Pip`, `Encrypt`/`Decrypt`), formularz konfiguracji, edytor `btw.toml` oraz konsola wyjścia na żywo.

## Instalacja

### Z GitHub Releases (`0.0.4`)

- **Debian / Ubuntu (`.deb`)**:
  ```bash
  sudo apt install ./btw_0.0.4_amd64.deb
  ```
- **Linux (sam plik binarny ELF)**:
  ```bash
  chmod +x btw btwLinuxGui
  sudo install -m 755 btw /usr/bin/btw
  sudo install -m 755 btwLinuxGui /usr/bin/btwLinuxGui
  ```
- **Windows**: pobierz `btw.exe` (CLI) lub `btwWindowsGui.exe` (GUI) z zakładki Releases i dodaj katalog do `PATH`.

### Ze źródeł

Wymagania: Python 3.11+ oraz opcjonalnie `cryptography` (do `encrypt`/`decrypt`), `gcc`, `nasm`, `gcc-mingw-w64-x86-64` (do C/ASM i cross-kompilacji Windows).

```bash
git clone https://github.com/AlicjaPathl/btw.git
cd btw
./btw --help
```

## Szybki start

```bash
btw init
btw build
btw run
```

## Testy

```bash
python3 -m unittest discover -s tests -v
```
