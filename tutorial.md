# Tutorial BTW (`0.0.2`)

Ten poradnik pokazuje krok po kroku, jak używać narzędzia **BTW** do prowadzenia projektów w Pythonie, C oraz asemblerze (NASM), a także jak szyfrować wrażliwe pliki projektu.

---

## 1. Instalacja

### Linux (Debian / Ubuntu) z paczki `.deb`
Pobierz `btw_0.0.2_amd64.deb` z GitHub Releases i zainstaluj:
```bash
sudo apt install ./btw_0.0.2_amd64.deb
btw --help
```

### Linux z pliku binarnego ELF
```bash
chmod +x btw
sudo install -m 755 btw /usr/bin/btw
```

### Windows
Pobierz `btw.exe` z GitHub Releases i uruchom z terminala (np. `btw.exe --help` albo po dodaniu katalogu do `PATH`: `btw --help`).

### Narzędzia potrzebne przy budowaniu C / ASM
- **Linux**: `gcc`, `nasm` (`sudo apt install gcc nasm`)
- **Cross-kompilacja z Linuxa do Windows `.exe`**: `sudo apt install gcc-mingw-w64-x86-64`

---

## 2. Inicjalizacja projektu (`btw init`)

W katalogu projektu uruchom:
```bash
btw init
```

Polecenie utworzy strukturę `.btw/`:
- `.btw/btw.toml` — główny plik konfiguracyjny projektu,
- `.btw/oFiles/` — katalog na pliki obiektowe `.o`,
- `.btw/venv/` — środowisko wirtualne Pythona dla tego projektu.

---

## 3. Praca z Pythonem

### Instalacja pakietów do `.btw/venv` (`--install-pip`)
```bash
btw --install-pip PyQt6
```
Możesz podać kilka pakietów naraz:
```bash
btw --install-pip requests rich
```

### Konfiguracja uruchomienia Pythona w `.btw/btw.toml`
```toml
[projekt]
name = "moj-skrypt"
lang = ["py"]
version = "0.0.1v"

[runtime]
run = "py"
file = "main.py"
flags = ["--verbose"]
```

Uruchomienie:
```bash
btw run
```
`btw run` automatycznie użyje Pythona z `.btw/venv` i przekaże `flags` do `main.py`.

### Kompilacja projektu Pythona do ELF (Linux) / `.exe` (Windows)
Zainstaluj `pyinstaller` do `.btw/venv` (jednorazowo):
```bash
btw --install-pip pyinstaller
```
Następnie ustaw sekcję `[build]` w `.btw/btw.toml`:
```toml
[projekt]
name = "moj-skrypt"
lang = ["py"]
version = "0.0.2"
debug = false

[runtime]
run = "py"
file = "main.py"
flags = []

[build]
workDir = ""
files = ["main.py"]
out = "moj-skrypt"
crossCompile = true
os = ["linux"] # na Windowsie: ["windows"]; z Linuxa do .exe wymaga Wine + Windows Python
```
Komendy `btw build` oraz `btw release` zbudują gotową binarkę w `build/` lub `release/` (z cache hashy w `.btw/hashes.json`). Opcjonalnie możesz podać `compiler = "nuitka"` oraz `pyFlags = ["--noconsole"]` w `[build]`.

---

## 4. Praca z C i ASM (NASM)

### Przykładowa struktura plików
```text
moj-projekt/
├── .btw/
│   └── btw.toml
├── include/
│   └── lib.h
└── src/
    ├── main.c
    └── lib.asm
```

Przykładowy plik `.btw/btw.toml`:
```toml
[projekt]
name = "moj-program"
lang = ["c", "asm"]
version = "0.0.2"
debug = false

[runtime]
run = "c"
execute = "a.out"
flags = []

[build]
workDir = "src/"
files = ["main.c", "lib.asm"]
include = "include/"
out = "a.out"
crossCompile = true
arch = ["x86_64"]
os = ["windows", "linux"]

[jobs]
parallel = true
count = 0
```

### Komendy budowania i uruchamiania
- **`btw build`** — kompiluje z flagami debugowymi (`-g -O0` dla `gcc`, `-g -F dwarf` dla `nasm` na Linuxie) do katalogu `build/`.
- **`btw release`** — kompiluje z optymalizacją (`-O2`) do katalogu `release/`.
- **`btw run`** — dla `run = "c"` najpierw wykonuje `build` dla bieżącego systemu, a potem uruchamia `build/<execute>` z podanymi `flags`.

### Jak działa cache hashy?
`btw` zapisuje hashe SHA-256 w `.btw/hashes.json`:
- jeśli nie zmieniłeś pliku `.c`/`.asm`, nagłówków w `include/`, flag ani trybu (`build`/`release`), plik nie jest kompilowany ponownie (`cached (unchanged)`),
- jeśli zmienisz jeden plik źródłowy, rekompiluje się tylko on,
- jeśli zmienisz plik w `include/`, rekompilują się tylko te pliki `.c`/`.asm`, które go faktycznie dołączają (dzięki plikom zależności `.d` generowanym przez `gcc -MMD` / `nasm -MD`),
- jeśli przełączysz `build` ↔ `release`, niezmienione obiekty są odtwarzane z `.btw/cache/` (gdy używasz `btw cache`).

### Dodatkowe opcje `[build]` i `[jobs]`
- `files` obsługuje wildcardy względem `workDir`, np. `files = ["*.c", "modules/**/*.c", "*.asm"]`.
- `include` może być pojedynczym katalogiem (`"include/"`), listą (`["include/", "vendor/inc/"]`) lub używać wildcardów (`"modules/*/include"`).
- `cFlags = ["-Wall", "-Wextra"]` oraz `ldFlags = ["-lm"]` przekazują dodatkowe flagi kompilatora i linkera.
- Tworzenie bibliotek współdzielonych **`.so`** (Linux) i **`.dll`** (Windows): ustaw `type = "shared"`, albo nazwij wyjście z rozszerzeniem `.so`/`.dll` (`out = "libcalc.so"`), albo użyj `outFormat = ["so", "dll"]` (`gcc` automatycznie dodaje `-fPIC` i `-shared`).
- W `[jobs]`: `count = 0` automatycznie dobiera liczbę rdzeni CPU, a `parallel = false` (lub `count = 1`) kompiluje sekwencyjnie.
- Jeśli chcesz budować tylko na system lokalny, ustaw `crossCompile = false` (albo zostaw samo swoje `os`).

### Uwaga o cross-kompilacji Windows + Linux w ASM
`btw` tylko kompiluje — kod musi być zgodny z docelowym ABI (np. w NASM dla Linuxa `elf64` argumenty są w `edi`/`esi`, a dla Windowsa `win64` w `ecx`/`edx`):
```nasm
section .text
global add_nums

%ifidn __OUTPUT_FORMAT__, win64
add_nums:
    mov eax, ecx
    add eax, edx
    ret
%else
add_nums:
    mov eax, edi
    add eax, esi
    ret
%endif
```

---

## 5. Instalacja zbudowanego programu w systemie (`--install-build`)

```bash
btw --install-build
```
Polecenie buduje plik wykonywalny dla bieżącego systemu w `build/` i instaluje go:
- na **Linuxie**: do `/usr/bin/<out>` (w razie potrzeby używa `sudo install -m 755`),
- na **Windowsie**: do `%LOCALAPPDATA%\btw\bin\<out>.exe` i dopisuje ten folder do `PATH` użytkownika.

---

## 6. Projekty systemów operacyjnych (`[os]`, `[os.image]`, `[os.vm]`)

Dodaj sekcję `[os]` w `.btw/btw.toml`, aby automatycznie budować obrazy ISO/IMG i uruchamiać je w QEMU:

```toml
[projekt]
name = "MaroOS"
lang = ["c", "asm"]
version = "0.0.2"

[build]
workDir = "src/"
files = ["*.c", "*.asm"]
include = "include/"
out = "kernel.elf"
ldFlags = ["-T", "linker.ld", "-nostdlib"]
crossCompile = false

[os]
name = "MaroOS"
arch = "x86_64"          # x86_64, x86, arm64
bootloader = "limine"    # limine, grub, raw

[os.image]
format = ["iso", "img"]
name = "MaroOS"

[os.vm]
type = "qemu"
memory = "512M"
cpu = 2
```

- `btw build` / `btw release` kompiluje jądro, przygotowuje strukturę bootloadera w `.btw/osStage/` (automatycznie generując `limine.conf` / `grub.cfg`, jeśli brak własnego) i tworzy `build/MaroOS.iso` oraz `build/MaroOS.img`.
- `btw run` buduje obraz i uruchamia go w `qemu-system-x86_64` (lub `i386` / `aarch64`) z ustawionym RAM (`-m`) i CPU (`-smp`).

---

## 7. Szyfrowanie i deszyfrowanie plików (`btw encrypt`, `btw decrypt`)

Dodaj sekcję `[crypt]` do `.btw/btw.toml`:
```toml
[crypt]
files = [
    "config.toml",
    "secrets.txt",
    "private/"
]
btwFolder = false
```

- `files` — lista plików i katalogów względnych względem katalogu projektu (katalogi szyfrowane są rekurencyjnie).
- `btwFolder` — `true` szyfruje również katalog `.btw/`, `false` zostawia `.btw/` bez zmian.

### Użycie
```bash
btw encrypt
btw decrypt
```

- W trybie interaktywnym `btw` poprosi o hasło (przy `encrypt` z potwierdzeniem).
- W skryptach / CI możesz przekazać hasło przez zmienną środowiskową `BTW_CRYPT_PASSWORD`:
  ```bash
  BTW_CRYPT_PASSWORD="moje-silne-haslo" btw encrypt
  BTW_CRYPT_PASSWORD="moje-silne-haslo" btw decrypt
  ```
- Dane są szyfrowane algorytmem **AES-256-GCM** z kluczem wyprowadzanym przez **Scrypt** — przy błędnym haśle lub uszkodzonym pliku `btw decrypt` przerywa pracę i nie modyfikuje plików.
- Hasło nigdy nie jest zapisywane w `.btw/` ani w repozytorium.

---

## 8. Ściąga komend

| Polecenie | Co robi |
| --- | --- |
| `btw init` | Tworzy `.btw/`, `btw.toml`, `oFiles/` i `.btw/venv/` |
| `btw build` | Kompiluje tryb debugowy do `build/` |
| `btw release` | Kompiluje tryb zoptymalizowany do `release/` |
| `btw run` | Uruchamia projekt (`py` w venv albo `c` po `build`) |
| `btw cache` | Tworzy i zapisuje cache hashy (`.btw/hashes.json`) oraz obiektów (`.btw/cache/`) |
| `btw clean` | Usuwa `build/`, `release/`, `.btw/oFiles/`, `.btw/cache/` i `.btw/hashes.json` |
| `btw encrypt` | Szyfruje pliki wskazane w `[crypt]` |
| `btw decrypt` | Deszyfruje pliki wskazane w `[crypt]` |
| `btw --install-pip <pakiet...>` | Instaluje pakiety pip do `.btw/venv/` |
| `btw --install-build` | Instaluje wynik z `build/` do systemu (`/usr/bin` / `PATH`) |

---

## 9. Wersje okienkowe GUI (`btwLinuxGui` i `btwWindowsGui`)

Jeśli nie chcesz korzystać z terminala, możesz uruchomić osobny program graficzny:
- **Linux**: `./btwLinuxGui` (albo `python3 btwLinuxGui.py`, po instalacji z `.deb` dostępne także z menu aplikacji jako **BTW Linux GUI**).
- **Windows**: `btwWindowsGui.exe` (albo `btwWindowsGui.bat` / `python btwWindowsGui.py`).

W oknie GUI możesz bez wpisywania poleceń:
- wybrać katalog projektu i odczytać podsumowanie `.btw/btw.toml`,
- uruchamiać jednym kliknięciem: `Init`, `Build`, `Release`, `Run`, `Cache`, `Clean`, `Install Build`,
- instalować pakiety Pythona (`Install Pip`) oraz szyfrować/deszyfrować pliki (`Encrypt` / `Decrypt`),
- edytować ustawienia projektu zarówno przez formularz, jak i bezpośredni edytor `btw.toml` z walidacją,
- podglądać logi budowania i wyjście programu na żywo oraz zatrzymywać uruchomiony proces przyciskiem `Stop`.
