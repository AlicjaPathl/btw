import os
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


if __name__ == "__main__":
    unittest.main()
