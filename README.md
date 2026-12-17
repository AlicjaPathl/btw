# BTW (`0.0.2`)

Lekki system budowania i narzędzie CLI do projektów w **C**, **ASM (NASM)** oraz **Pythonie**.

Pełny poradnik krok po kroku po polsku znajdziesz w [tutorial.md](tutorial.md).

## Możliwości

- **Inicjalizacja projektu (`btw init`)**: tworzy `.btw/btw.toml` (domyślnie `debug = false`), `.btw/oFiles/` oraz środowisko wirtualne `.btw/venv/`.
- **Budowanie przyrostowe (`btw build`, `btw release`)**:
  - **C / ASM**: kompilacja `.c` (`gcc` / `mingw-w64`) oraz `.asm` (`nasm`) do `.btw/oFiles/<os>-<arch>/`.
  - **Python**: kompilacja projektów `.py` do natywnego pliku wykonywalnego **ELF** (Linux) lub **`.exe`** (Windows / Linux przez Wine) za pomocą `pyinstaller` (lub `nuitka`).
  - Cache hashy SHA-256 w `.btw/hashes.json` (źródła, nagłówki z `include`, tryb `build`/`release`, flagi) — rekompiluje tylko zmienione pliki.
  - Równoległa kompilacja przez sekcję `[jobs]` oraz linkowanie dużych projektów przez `@link.rsp`.
  - Cross-kompilacja z konfiguracji `[build]` (`linux` ELF oraz `windows` `.exe`).
- **Uruchamianie (`btw run`)**:
  - Dla `run = "py"` uruchamia skrypt w `.btw/venv`.
  - Dla `run = "c"` buduje wersję `build/` i uruchamia plik binarny z flagami.
- **Zarządzanie pakietami i instalacja**:
  - `btw --install-pip <pakiet...>` instaluje pakiety bezpośrednio do `.btw/venv`.
  - `btw --install-build` buduje i instaluje plik wynikowy z `build/` do `/usr/bin` (Linux) lub katalogu użytkownika w `PATH` (Windows).
- **Szyfrowanie plików (`btw encrypt`, `btw decrypt`)**:
  - Uwierzytelnione szyfrowanie **AES-256-GCM** (derywacja klucza **Scrypt**) na podstawie sekcji `[crypt]` w `.btw/btw.toml`.

## Instalacja

### Z GitHub Releases (`0.0.2`)

- **Debian / Ubuntu (`.deb`)**:
  ```bash
  sudo apt install ./btw_0.0.2_amd64.deb
  ```
- **Linux (sam plik binarny ELF)**:
  ```bash
  chmod +x btw
  sudo install -m 755 btw /usr/bin/btw
  ```
- **Windows**: pobierz `btw.exe` z zakładki Releases i dodaj jego katalog do `PATH`.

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
