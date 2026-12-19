import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from btwSrc.toml_parse import BtwToml


class TestBtwOsProjects(unittest.TestCase):
    def setUp(self):
        self.oTmpDir = tempfile.TemporaryDirectory()
        self.oRoot = Path(self.oTmpDir.name)
        (self.oRoot / ".btw").mkdir(parents=True)
        self.oTomlPath = self.oRoot / ".btw" / "btw.toml"

    def tearDown(self):
        self.oTmpDir.cleanup()

    def test_toml_parses_os_image_and_vm_sections(self):
        self.oTomlPath.write_text("""[projekt]
name = "MaroOS"
lang = ["c", "asm"]
version = "0.0.2"

[os]
name = "MaroOS"
arch = "x86_64"
bootloader = "limine"

[os.image]
format = ["iso", "img"]
name = "MaroOS"

[os.vm]
type = "qemu"
memory = "512M"
cpu = 2
""", encoding="utf-8")

        oToml = BtwToml(str(self.oTomlPath))
        self.assertTrue(oToml.bLoad())
        self.assertTrue(oToml.bHasOs)
        self.assertEqual(oToml.sOsName, "MaroOS")
        self.assertEqual(oToml.sOsArch, "x86_64")
        self.assertEqual(oToml.sOsBootloader, "limine")
        self.assertEqual(oToml.tOsImageFormats, ["iso", "img"])
        self.assertEqual(oToml.sOsImageName, "MaroOS")
        self.assertEqual(oToml.sOsVmType, "qemu")
        self.assertEqual(oToml.sOsVmMemory, "512M")
        self.assertEqual(oToml.iOsVmCpu, 2)

    def test_toml_os_rejects_invalid_values(self):
        aBadBlocks = [
            '[os]\nname = 123',
            '[os]\narch = "mips"',
            '[os]\nbootloader = "unknownboot"',
            '[os.image]\nformat = ["vhd"]',
            '[os.vm]\ntype = "virtualbox"',
            '[os.vm]\ncpu = 0',
            '[os.vm]\ncpu = true',
            '[os.vm]\nmemory = ""',
            '[os.vm]\nmemory = -64',
        ]
        for sBlock in aBadBlocks:
            self.oTomlPath.write_text(f"""[projekt]
name = "bad"
lang = ["c"]
version = "0.0.2"

{sBlock}
""", encoding="utf-8")
            oToml = BtwToml(str(self.oTomlPath))
            self.assertFalse(oToml.bLoad(), f"Expected failure for:\n{sBlock}")

    def test_os_limine_iso_img_and_qemu_run(self):
        # Create minimal freestanding C kernel (compiled to ELF via real gcc -nostdlib)
        (self.oRoot / "src").mkdir()
        (self.oRoot / "src" / "kernel.c").write_text("void _start(void) { for (;;) {} }\n", encoding="utf-8")

        # Create mock Limine boot files
        oLimineDir = self.oRoot / "limine"
        oLimineDir.mkdir()
        for sF in ("limine-bios.sys", "limine-bios-cd.bin", "limine-uefi-cd.bin", "BOOTX64.EFI"):
            (oLimineDir / sF).write_bytes(b"LIMINE_" + sF.encode("ascii"))

        # Extra file to include in image
        (self.oRoot / "README.txt").write_text("MaroOS extra\n", encoding="utf-8")

        # Create mock tools for xorriso, limine, mkfs.fat, mmd, mcopy, qemu-system-x86_64
        oMockBin = self.oRoot / "mockbin"
        oMockBin.mkdir()
        oToolLog = self.oRoot / "tools.log"

        def _vWriteMock(sName, sExtraBody=""):
            oScript = oMockBin / sName
            oScript.write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
with open({str(oToolLog)!r}, "a") as f:
    f.write({sName!r} + " " + " ".join(sys.argv[1:]) + "\\n")
{sExtraBody}
""", encoding="utf-8")
            oScript.chmod(oScript.stat().st_mode | stat.S_IEXEC)

        _vWriteMock("xorriso", """
out_idx = sys.argv.index("-o") + 1
Path(sys.argv[out_idx]).write_bytes(b"ISO9660_MOCK")
""")
        _vWriteMock("limine")
        _vWriteMock("mkfs.fat")
        _vWriteMock("mmd")
        _vWriteMock("mcopy")
        _vWriteMock("qemu-system-x86_64")

        self.oTomlPath.write_text("""[projekt]
name = "MaroOS"
lang = ["c"]
version = "0.0.2"
debug = true

[build]
workDir = "src/"
files = ["kernel.c"]
out = "kernel.elf"
ldFlags = ["-nostdlib"]
crossCompile = false

[os]
name = "MaroOS"
arch = "x86_64"
bootloader = "limine"
extraFiles = ["README.txt"]

[os.image]
format = ["iso", "img"]
name = "MaroOS"

[os.vm]
type = "qemu"
memory = "512M"
cpu = 2
""", encoding="utf-8")

        dEnv = os.environ.copy()
        dEnv["PATH"] = str(oMockBin) + os.pathsep + dEnv["PATH"]

        # 1. `btw build` builds kernel.elf, stages Limine files + generated limine.conf, and creates MaroOS.iso + MaroOS.img
        rBuild = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            env=dEnv,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rBuild.returncode, 0, rBuild.stdout + rBuild.stderr)
        self.assertTrue((self.oRoot / "build" / "kernel.elf").is_file())
        self.assertTrue((self.oRoot / "build" / "MaroOS.iso").is_file())
        self.assertTrue((self.oRoot / "build" / "MaroOS.img").is_file())

        oStage = self.oRoot / ".btw" / "osStage" / "build"
        self.assertTrue((oStage / "boot" / "kernel.elf").is_file())
        self.assertTrue((oStage / "boot" / "limine" / "limine-bios-cd.bin").is_file())
        self.assertTrue((oStage / "EFI" / "BOOT" / "BOOTX64.EFI").is_file())
        self.assertTrue((oStage / "README.txt").is_file())
        sLimineConf = (oStage / "boot" / "limine" / "limine.conf").read_text(encoding="utf-8")
        self.assertIn("/MaroOS", sLimineConf)
        self.assertIn("path: boot():/boot/kernel.elf", sLimineConf)

        # 2. `btw run` launches qemu-system-x86_64 with configured memory, cpu, and ISO
        rRun = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "run"],
            cwd=self.oRoot,
            env=dEnv,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rRun.returncode, 0, rRun.stdout + rRun.stderr)
        sLog = oToolLog.read_text(encoding="utf-8")
        self.assertIn("xorriso -as mkisofs", sLog)
        self.assertIn("limine bios-install build/MaroOS.iso", sLog)
        self.assertIn("mkfs.fat -F 32 build/MaroOS.img", sLog)
        self.assertIn("limine bios-install build/MaroOS.img", sLog)
        self.assertIn("qemu-system-x86_64 -m 512M -smp 2 -cdrom build/MaroOS.iso", sLog)

        # 3. `btw clean` removes osStage as well as build/ and oFiles/
        rClean = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "clean"],
            cwd=self.oRoot,
            env=dEnv,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rClean.returncode, 0, rClean.stdout + rClean.stderr)
        self.assertFalse((self.oRoot / ".btw" / "osStage").exists())
        self.assertFalse((self.oRoot / "build").exists())

    def test_os_raw_img_and_qemu_drive_mode(self):
        (self.oRoot / "boot.bin").write_bytes(b"\x90" * 510 + b"\x55\xaa")
        oMockBin = self.oRoot / "mockbin"
        oMockBin.mkdir()
        oQemuLog = self.oRoot / "qemu.log"
        oMockQemu = oMockBin / "qemu-system-i386"
        oMockQemu.write_text(f"""#!{sys.executable}
import sys
with open({str(oQemuLog)!r}, "w") as f:
    f.write(" ".join(sys.argv[1:]))
""", encoding="utf-8")
        oMockQemu.chmod(oMockQemu.stat().st_mode | stat.S_IEXEC)

        self.oTomlPath.write_text("""[projekt]
name = "RawOS"
lang = ["asm"]
version = "0.0.2"

[os]
name = "RawOS"
arch = "x86"
bootloader = "raw"
kernel = "boot.bin"

[os.image]
format = ["img"]
name = "RawOS"

[os.vm]
type = "qemu"
memory = "128M"
cpu = 1
""", encoding="utf-8")

        dEnv = os.environ.copy()
        dEnv["PATH"] = str(oMockBin) + os.pathsep + dEnv["PATH"]

        rRun = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "run"],
            cwd=self.oRoot,
            env=dEnv,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rRun.returncode, 0, rRun.stdout + rRun.stderr)
        oImg = self.oRoot / "build" / "RawOS.img"
        self.assertTrue(oImg.is_file())
        self.assertEqual(len(oImg.read_bytes()), 512)
        self.assertEqual(oImg.read_bytes()[-2:], b"\x55\xaa")
        self.assertEqual(
            oQemuLog.read_text(encoding="utf-8"),
            "-m 128M -smp 1 -drive format=raw,file=build/RawOS.img",
        )

    def test_toml_parses_extended_os_and_freestanding_fields(self):
        with tempfile.TemporaryDirectory() as sTmp:
            oTmp = Path(sTmp)
            oTomlPath = oTmp / "btw.toml"
            oTomlPath.write_text(
                '\n'.join([
                    '[projekt]',
                    'name = "AdvOS"',
                    'lang = ["c", "asm"]',
                    'version = "0.0.4"',
                    '[build]',
                    'files = ["src/*.c", "src/*.asm"]',
                    'out = "kernel.elf"',
                    'linkerScript = "src/linker.ld"',
                    '[os]',
                    'name = "AdvOS"',
                    'arch = "x86"',
                    'bootloader = "uefi"',
                    'freestanding = true',
                    '[os.image]',
                    'format = ["img"]',
                    'name = "AdvOS"',
                    'size = "32M"',
                    'filesystem = "fat32"',
                    '[os.vm]',
                    'type = "qemu"',
                    'memory = "256M"',
                    'cpu = 2',
                    'uefi = true',
                    'serial = "stdio"',
                    'display = "none"',
                    'gdb = true',
                    'noReboot = true',
                    '[runtime]',
                    'run = "os"',
                ]) + '\n',
                encoding="utf-8",
            )
            oToml = BtwToml(str(oTomlPath))
            self.assertTrue(oToml.bLoad())
            self.assertTrue(oToml.bHasOs)
            self.assertEqual(oToml.sLinkerScript, "src/linker.ld")
            self.assertEqual(oToml.sOsBootloader, "uefi")
            self.assertTrue(oToml.bOsFreestanding)
            self.assertEqual(oToml.sOsImageSize, "32M")
            self.assertEqual(oToml.sOsImageFs, "fat32")
            self.assertTrue(oToml.bOsVmUefi)
            self.assertEqual(oToml.sOsVmSerial, "stdio")
            self.assertEqual(oToml.sOsVmDisplay, "none")
            self.assertTrue(oToml.bOsVmGdb)
            self.assertTrue(oToml.bOsVmNoReboot)

    def test_toml_rejects_invalid_extended_os_values(self):
        with tempfile.TemporaryDirectory() as sTmp:
            oTmp = Path(sTmp)
            for sBadLine in [
                'filesystem = "ntfs"',
                'size = -10',
                'size = true',
                'uefi = "yes"',
                'noReboot = "no"',
                'gdb = 1',
            ]:
                oTomlPath = oTmp / "btw.toml"
                sSection = "[os.image]" if ("filesystem" in sBadLine or "size" in sBadLine) else "[os.vm]"
                oTomlPath.write_text(
                    f'[projekt]\nname = "Bad"\nlang = ["c"]\nversion = "0.0.4"\n\n[os]\nname = "Bad"\n{sSection}\n{sBadLine}\n',
                    encoding="utf-8",
                )
                oToml = BtwToml(str(oTomlPath))
                self.assertFalse(oToml.bLoad(), f"Expected failure for {sBadLine}")

    def test_os_doctor_cli(self):
        oRes = subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parents[1] / "btw.py"), "os", "doctor"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(oRes.returncode, 0, oRes.stdout + oRes.stderr)

    def test_os_init_raw_and_build_bootsector(self):
        if not shutil.which("nasm"):
            self.skipTest("nasm not installed")
        oBtwPy = Path(__file__).resolve().parents[1] / "btw.py"
        with tempfile.TemporaryDirectory() as sTmp:
            oTmp = Path(sTmp)
            oInit = subprocess.run(
                [sys.executable, str(oBtwPy), "os", "init", "raw"],
                cwd=oTmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(oInit.returncode, 0, oInit.stdout + oInit.stderr)
            oBuild = subprocess.run(
                [sys.executable, str(oBtwPy), "build"],
                cwd=oTmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(oBuild.returncode, 0, oBuild.stdout + oBuild.stderr)
            aImgs = list((oTmp / "build").glob("*.img"))
            self.assertTrue(aImgs, f"No .img generated in {list((oTmp / 'build').iterdir())}")
            bData = aImgs[0].read_bytes()
            self.assertGreaterEqual(len(bData), 512)
            self.assertEqual(bData[510:512], b"\x55\xaa")

    def test_os_init_grub_build_and_real_qemu_boot(self):
        for sTool in ("gcc", "nasm", "ld", "grub-mkrescue", "xorriso", "qemu-system-i386"):
            if not shutil.which(sTool):
                self.skipTest(f"{sTool} not installed")
        oBtwPy = Path(__file__).resolve().parents[1] / "btw.py"
        with tempfile.TemporaryDirectory() as sTmp:
            oTmp = Path(sTmp)
            oInit = subprocess.run(
                [sys.executable, str(oBtwPy), "os", "init", "grub"],
                cwd=oTmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(oInit.returncode, 0, oInit.stdout + oInit.stderr)
            # Patch kmain in src/kernel.c to also emit marker over COM1 and exit QEMU via isa-debug-exit (0xF4)
            oKernelC = next((oTmp / "src").glob("*.c"))
            sSrc = oKernelC.read_text(encoding="utf-8")
            sMarkerHook = (
                '\nstatic inline void _test_outb(unsigned short p, unsigned char v) { '
                '__asm__ volatile("outb %0, %1" : : "a"(v), "Nd"(p)); }\n'
                'static void _test_serial(const char *s) { while (*s) _test_outb(0x3F8, (unsigned char)*s++); }\n'
            )
            sTargetLine = 'kprint("Zbudowano za pomoca BTW 0.0.4\\n");'
            self.assertIn(sTargetLine, sSrc)
            sPatched = sMarkerHook + sSrc.replace(
                sTargetLine,
                sTargetLine + '\n    _test_serial("BTW_TEST_OK\\n");\n    _test_outb(0xF4, 0x00);',
            )
            oKernelC.write_text(sPatched, encoding="utf-8")

            oBuild = subprocess.run(
                [sys.executable, str(oBtwPy), "build"],
                cwd=oTmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(oBuild.returncode, 0, oBuild.stdout + oBuild.stderr)
            aIsos = list((oTmp / "build").glob("*.iso"))
            self.assertTrue(aIsos, f"No .iso generated in {list((oTmp / 'build').iterdir())}")

            oQemu = subprocess.run(
                [
                    "qemu-system-i386",
                    "-cdrom", str(aIsos[0]),
                    "-display", "none",
                    "-serial", "stdio",
                    "-device", "isa-debug-exit,iobase=0xf4,iosize=0x04",
                    "-no-reboot",
                ],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertIn("BTW_TEST_OK", oQemu.stdout)

    def test_toml_parses_x86_64_codemodel_simd_and_qemu_fields(self):
        from btwSrc.build_cmd import sResolveOutputName
        from btwSrc.os_cmd import _aBuildQemuCmd

        self.oTomlPath.write_text("""[projekt]
name = "X64Kernel"
lang = ["c", "asm"]
version = "0.0.4"

[build]
files = ["src/*.c"]
out = "BOOTX64.EFI"

[os]
name = "X64Kernel"
arch = "x86_64"
bootloader = "uefi"
freestanding = true
codeModel = "kernel"
disableSimd = false

[os.vm]
type = "qemu"
memory = "1G"
cpu = 4
cpuModel = "max"
machine = "q35"
uefi = true
serial = "stdio"
debugcon = true
noReboot = true
""", encoding="utf-8")

        oToml = BtwToml(str(self.oTomlPath))
        self.assertTrue(oToml.bLoad())
        self.assertEqual(oToml.sOsCodeModel, "kernel")
        self.assertFalse(oToml.bOsDisableSimd)
        self.assertEqual(oToml.sOsVmCpuModel, "max")
        self.assertEqual(oToml.sOsVmMachine, "q35")
        self.assertTrue(oToml.bOsVmDebugcon)
        self.assertEqual(sResolveOutputName("BOOTX64.EFI", "windows", "x86_64", ["x86_64"], sFormat="efi"), "BOOTX64.EFI")
        self.assertEqual(sResolveOutputName("MyOS", "linux", "x86_64", ["x86_64"], sFormat="efi"), "MyOS.efi")

        aQemuCmd = _aBuildQemuCmd(oToml, Path("build/X64Kernel.img"), "img")
        self.assertIn("-cpu", aQemuCmd)
        self.assertIn("max", aQemuCmd)
        self.assertIn("-machine", aQemuCmd)
        self.assertIn("q35", aQemuCmd)
        self.assertIn("-debugcon", aQemuCmd)
        self.assertIn("file:build/debugcon.log", aQemuCmd)

        oToml.sOsVmSerial = ""
        aQemuCmd2 = _aBuildQemuCmd(oToml, Path("build/X64Kernel.img"), "img")
        iDbgIdx = aQemuCmd2.index("-debugcon")
        self.assertEqual(aQemuCmd2[iDbgIdx + 1], "stdio")

    def test_toml_rejects_invalid_x86_64_os_values(self):
        for sBadLine in (
            'codeModel = "huge"',
            'disableSimd = "yes"',
            'cpuModel = 123',
            'machine = false',
            'debugcon = 1',
        ):
            sSec = "[os]" if ("codeModel" in sBadLine or "disableSimd" in sBadLine) else "[os.vm]"
            self.oTomlPath.write_text(
                f'[projekt]\nname = "bad"\nlang = ["c"]\nversion = "0.0.4"\n\n[os]\nname = "bad"\n{sSec}\n{sBadLine}\n',
                encoding="utf-8",
            )
            oToml = BtwToml(str(self.oTomlPath))
            self.assertFalse(oToml.bLoad(), f"Expected failure for {sBadLine}")

    def test_os_init_grub64_build_and_real_qemu_x86_64_long_mode(self):
        for sTool in ("gcc", "nasm", "ld", "grub-mkrescue", "xorriso", "qemu-system-x86_64"):
            if not shutil.which(sTool):
                self.skipTest(f"{sTool} not installed")
        oBtwPy = Path(__file__).resolve().parents[1] / "btw.py"
        with tempfile.TemporaryDirectory() as sTmp:
            oTmp = Path(sTmp)
            oInit = subprocess.run(
                [sys.executable, str(oBtwPy), "os", "init", "grub64"],
                cwd=oTmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(oInit.returncode, 0, oInit.stdout + oInit.stderr)

            oKernelC = oTmp / "src" / "kernel64.c"
            sSrc = oKernelC.read_text(encoding="utf-8")
            sTargetLine = 'kprint("\\n");'
            self.assertIn(sTargetLine, sSrc)
            sPatched = sSrc.replace(
                sTargetLine,
                sTargetLine + '\n    kprint("BTW_X86_64_OK\\n");\n    outb(0xF4, 0x00);',
                1,
            )
            oKernelC.write_text(sPatched, encoding="utf-8")

            oBuild = subprocess.run(
                [sys.executable, str(oBtwPy), "build"],
                cwd=oTmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(oBuild.returncode, 0, oBuild.stdout + oBuild.stderr)
            aIsos = list((oTmp / "build").glob("*.iso"))
            self.assertTrue(aIsos, f"No .iso generated in {list((oTmp / 'build').iterdir())}")

            oQemu = subprocess.run(
                [
                    "qemu-system-x86_64",
                    "-cdrom", str(aIsos[0]),
                    "-display", "none",
                    "-serial", "stdio",
                    "-device", "isa-debug-exit,iobase=0xf4,iosize=0x04",
                    "-no-reboot",
                ],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertIn("BTW_X86_64_OK", oQemu.stdout)

    def test_os_init_uefi_build_iso_and_real_qemu_ovmf_boot(self):
        from btwSrc.os_cmd import _oFindOvmf, _sFindTool
        if not shutil.which("x86_64-w64-mingw32-gcc"):
            self.skipTest("x86_64-w64-mingw32-gcc not installed")
        if not (_sFindTool("mkfs.fat") and _sFindTool("mcopy") and shutil.which("qemu-system-x86_64")):
            self.skipTest("FAT/QEMU tools not installed")
        oOvmf = _oFindOvmf()
        if oOvmf is None:
            self.skipTest("OVMF firmware not installed")

        oBtwPy = Path(__file__).resolve().parents[1] / "btw.py"
        with tempfile.TemporaryDirectory() as sTmp:
            oTmp = Path(sTmp)
            oInit = subprocess.run(
                [sys.executable, str(oBtwPy), "os", "init", "uefi"],
                cwd=oTmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(oInit.returncode, 0, oInit.stdout + oInit.stderr)

            # Also enable ISO creation to verify El Torito UEFI ISO generation
            oTomlPath = oTmp / ".btw" / "btw.toml"
            oTomlPath.write_text(
                oTomlPath.read_text(encoding="utf-8").replace('format = ["img"]', 'format = ["img", "iso"]'),
                encoding="utf-8",
            )

            oEfiC = oTmp / "src" / "efi_main.c"
            sSrc = oEfiC.read_text(encoding="utf-8")
            sTarget = 'serial_print("Hello World from x86_64 UEFI OS (BTW 0.0.4)!\\n");'
            self.assertIn(sTarget, sSrc)
            oEfiC.write_text(
                sSrc.replace(sTarget, sTarget + '\n    serial_print("BTW_UEFI_TEST_OK\\n");\n    outb(0xF4, 0x00);'),
                encoding="utf-8",
            )

            oBuild = subprocess.run(
                [sys.executable, str(oBtwPy), "build"],
                cwd=oTmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(oBuild.returncode, 0, oBuild.stdout + oBuild.stderr)
            aImgs = list((oTmp / "build").glob("*.img"))
            aIsos = list((oTmp / "build").glob("*.iso"))
            self.assertTrue(aImgs, "No UEFI .img generated")
            self.assertTrue(aIsos, "No UEFI .iso generated")

            oQemu = subprocess.run(
                [
                    "qemu-system-x86_64",
                    "-bios", str(oOvmf),
                    "-drive", f"format=raw,file={aImgs[0]}",
                    "-display", "none",
                    "-serial", "stdio",
                    "-device", "isa-debug-exit,iobase=0xf4,iosize=0x04",
                    "-no-reboot",
                    "-net", "none",
                ],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertIn("BTW_UEFI_TEST_OK", oQemu.stdout)


if __name__ == "__main__":
    unittest.main()
