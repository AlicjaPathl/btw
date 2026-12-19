import os
import re
import shutil
import subprocess
from pathlib import Path
from btwSrc.venv_utils import bCreateVenv


_QEMU_ARCH_MAP = {
    "x86_64": "qemu-system-x86_64",
    "x86": "qemu-system-i386",
    "arm64": "qemu-system-aarch64",
}

_LIMINE_BIOS_FILES = ("limine-bios.sys", "limine-bios-cd.bin", "limine-uefi-cd.bin")
_LIMINE_EFI_FILES = ("BOOTX64.EFI", "BOOTIA32.EFI", "BOOTAA64.EFI")

_OVMF_CANDIDATES = (
    "/usr/share/ovmf/OVMF.fd",
    "/usr/share/OVMF/OVMF_CODE_4M.fd",
    "/usr/share/OVMF/OVMF_CODE.fd",
    "/usr/share/edk2/ovmf/OVMF_CODE.fd",
    "/usr/share/qemu/OVMF.fd",
)


def _sFindTool(sName):
    """Find a system binary in PATH or standard Debian/Linux /sbin directories."""
    sFound = shutil.which(sName)
    if sFound:
        return sFound
    for sDir in ("/sbin", "/usr/sbin", "/usr/local/sbin"):
        oCand = Path(sDir) / sName
        if oCand.is_file() and os.access(oCand, os.X_OK):
            return str(oCand)
    return None


def _oFindOvmf():
    for sPath in _OVMF_CANDIDATES:
        oPath = Path(sPath)
        if oPath.is_file():
            return oPath
    return None


def _iParseImageSizeBytes(sSizeText, iDefault=64 * 1024 * 1024):
    sClean = (sSizeText or "").strip().upper()
    mSize = re.fullmatch(r"([0-9]+)\s*([KMG]?B?)?", sClean)
    if not mSize:
        return iDefault
    iVal = int(mSize.group(1))
    sUnit = mSize.group(2) or "M"
    if sUnit.startswith("K"):
        return max(512, iVal * 1024)
    if sUnit.startswith("G"):
        return max(512, iVal * 1024 * 1024 * 1024)
    return max(512, iVal * 1024 * 1024)


def _aGetLimineSearchDirs(oToml):
    aDirs = []
    if oToml.sOsBootloaderDir:
        aDirs.append(Path(oToml.sOsBootloaderDir))
    aDirs.extend([
        Path("limine"),
        Path("boot/limine"),
        Path(".btw/limine"),
        Path("/usr/share/limine"),
        Path("/usr/local/share/limine"),
    ])
    return [oDir for oDir in aDirs if oDir.is_dir()]


def _vCopyExtraFiles(oToml, oStageDir):
    for sExtra in oToml.tOsExtraFiles:
        sClean = sExtra.strip()
        if not sClean:
            continue
        oSrc = Path(sClean)
        if oSrc.is_file():
            oDst = oStageDir / oSrc.name
            oDst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(oSrc, oDst)
        elif oSrc.is_dir():
            shutil.copytree(oSrc, oStageDir / oSrc.name, dirs_exist_ok=True)


def _oResolveKernelPath(oToml, sMode):
    if oToml.sOsKernel:
        return Path(oToml.sOsKernel)
    sOut = oToml.sOut.strip()
    if not sOut:
        return None
    sOutDir = "release" if sMode == "release" else "build"
    return Path(sOutDir) / sOut


def _sDetectGrubMultibootCmd(oKernelPath):
    """Detect whether ELF kernel uses Multiboot2 (0xE85250D6) or Multiboot1 (0x1BADB002)."""
    try:
        bHead = oKernelPath.read_bytes()[:65536]
    except OSError:
        return "multiboot2"
    bMb1 = b"\x02\xb0\xad\x1b"  # 0x1BADB002 little-endian
    bMb2 = b"\xd6\x50\x52\xe8"  # 0xE85250D6 little-endian
    iPos1 = bHead.find(bMb1)
    iPos2 = bHead.find(bMb2)
    if iPos1 != -1 and (iPos2 == -1 or iPos1 < iPos2):
        return "multiboot"
    return "multiboot2"


def _vPrepareLimineStage(oToml, oKernelPath, oStageDir, oLog):
    oBootDir = oStageDir / "boot"
    oLimineBootDir = oBootDir / "limine"
    oEfiBootDir = oStageDir / "EFI" / "BOOT"
    oLimineBootDir.mkdir(parents=True, exist_ok=True)
    oEfiBootDir.mkdir(parents=True, exist_ok=True)

    oKernelDest = oBootDir / oKernelPath.name
    shutil.copy2(oKernelPath, oKernelDest)

    oUserConf = None
    for oCand in (
        Path("limine.conf"),
        Path("limine.cfg"),
        Path("boot/limine/limine.conf"),
        Path("boot/limine/limine.cfg"),
        Path(oToml.sOsBootloaderDir) / "limine.conf" if oToml.sOsBootloaderDir else Path(""),
        Path(oToml.sOsBootloaderDir) / "limine.cfg" if oToml.sOsBootloaderDir else Path(""),
    ):
        if str(oCand) and oCand.is_file():
            oUserConf = oCand
            break

    if oUserConf is not None:
        sConfText = oUserConf.read_text(encoding="utf-8")
        sConfName = oUserConf.name
    else:
        sOsLabel = oToml.sOsName or oToml.sName or "BTW OS"
        sConfName = "limine.conf"
        sConfText = (
            "timeout: 3\n\n"
            f"/{sOsLabel}\n"
            "    protocol: limine\n"
            f"    path: boot():/boot/{oKernelPath.name}\n"
        )

    (oLimineBootDir / sConfName).write_text(sConfText, encoding="utf-8")
    (oStageDir / sConfName).write_text(sConfText, encoding="utf-8")

    aSearchDirs = _aGetLimineSearchDirs(oToml)
    for sFile in _LIMINE_BIOS_FILES:
        for oDir in aSearchDirs:
            oCand = oDir / sFile
            if oCand.is_file():
                shutil.copy2(oCand, oLimineBootDir / sFile)
                break

    for sFile in _LIMINE_EFI_FILES:
        for oDir in aSearchDirs:
            oCand = oDir / sFile
            if oCand.is_file():
                shutil.copy2(oCand, oEfiBootDir / sFile)
                break

    oLog.fDebug("prepared Limine staging directory in %s", oStageDir)


def _vPrepareGrubStage(oToml, oKernelPath, oStageDir, oLog):
    oBootDir = oStageDir / "boot"
    oGrubDir = oBootDir / "grub"
    oGrubDir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(oKernelPath, oBootDir / oKernelPath.name)

    oUserCfg = None
    for oCand in (
        Path("boot/grub/grub.cfg"),
        Path("grub.cfg"),
        Path(oToml.sOsBootloaderDir) / "grub.cfg" if oToml.sOsBootloaderDir else Path(""),
    ):
        if str(oCand) and oCand.is_file():
            oUserCfg = oCand
            break

    if oUserCfg is not None:
        sCfg = oUserCfg.read_text(encoding="utf-8")
    else:
        sOsLabel = oToml.sOsName or oToml.sName or "BTW OS"
        sMbCmd = _sDetectGrubMultibootCmd(oKernelPath)
        sCfg = (
            "set timeout=0\n"
            "set default=0\n\n"
            f'menuentry "{sOsLabel}" {{\n'
            f"    {sMbCmd} /boot/{oKernelPath.name}\n"
            "    boot\n"
            "}\n"
        )
    (oGrubDir / "grub.cfg").write_text(sCfg, encoding="utf-8")
    oLog.fDebug("prepared GRUB staging directory in %s", oStageDir)


def _vPrepareUefiStage(oToml, oKernelPath, oStageDir, oLog):
    oEfiDir = oStageDir / "EFI" / "BOOT"
    oEfiDir.mkdir(parents=True, exist_ok=True)
    sEfiName = {
        "x86": "BOOTIA32.EFI",
        "arm64": "BOOTAA64.EFI",
    }.get(oToml.sOsArch, "BOOTX64.EFI")
    if oKernelPath.suffix.lower() == ".efi":
        shutil.copy2(oKernelPath, oEfiDir / sEfiName)
    else:
        shutil.copy2(oKernelPath, oStageDir / oKernelPath.name)
        for oDir in _aGetLimineSearchDirs(oToml):
            oEfiCand = oDir / sEfiName
            if oEfiCand.is_file():
                shutil.copy2(oEfiCand, oEfiDir / sEfiName)
                break
    oLog.fDebug("prepared UEFI staging directory in %s", oStageDir)


def _iBuildIso(oToml, oStageDir, oIsoPath, oLog):
    sBootloader = oToml.sOsBootloader
    if sBootloader == "grub":
        sMkRescue = _sFindTool("grub-mkrescue")
        if sMkRescue is None:
            oLog.fError("grub-mkrescue not found in PATH (required for grub ISO)")
            return 1
        aCmd = [sMkRescue, "-o", str(oIsoPath), str(oStageDir)]
        oLog.fDebug("creating GRUB ISO: %s", " ".join(aCmd))
        oRes = subprocess.run(aCmd)
        return oRes.returncode

    sXorriso = _sFindTool("xorriso")
    if sXorriso is None:
        oLog.fError("xorriso not found in PATH (required to create %s)", oIsoPath)
        return 1

    if sBootloader == "limine":
        oLimineDir = oStageDir / "boot" / "limine"
        oBiosCd = oLimineDir / "limine-bios-cd.bin"
        oUefiCd = oLimineDir / "limine-uefi-cd.bin"
        if not oBiosCd.is_file() and not oUefiCd.is_file():
            oLog.fError(
                "limine-bios-cd.bin / limine-uefi-cd.bin not found (set [os].bootloaderDir or place Limine files in limine/)"
            )
            return 1

        aCmd = [sXorriso, "-as", "mkisofs", "-R", "-r", "-J"]
        if oBiosCd.is_file():
            aCmd.extend([
                "-b",
                "boot/limine/limine-bios-cd.bin",
                "-no-emul-boot",
                "-boot-load-size",
                "4",
                "-boot-info-table",
            ])
        if oUefiCd.is_file():
            aCmd.extend([
                "--efi-boot",
                "boot/limine/limine-uefi-cd.bin",
                "-efi-boot-part",
                "--efi-boot-image",
                "--protective-msdos-label",
            ])
        aCmd.extend([str(oStageDir), "-o", str(oIsoPath)])
        oLog.fDebug("creating Limine ISO: %s", " ".join(aCmd))
        oRes = subprocess.run(aCmd)
        if oRes.returncode != 0:
            return oRes.returncode

        sLimineCli = _sFindTool("limine")
        if sLimineCli is not None:
            oInstRes = subprocess.run([sLimineCli, "bios-install", str(oIsoPath)])
            if oInstRes.returncode != 0:
                return oInstRes.returncode
        return 0

    if sBootloader == "uefi" and (oStageDir / "EFI" / "BOOT").is_dir():
        sMkfs = _sFindTool("mkfs.fat") or _sFindTool("mkfs.vfat")
        sMcopy = _sFindTool("mcopy")
        sMmd = _sFindTool("mmd")
        if sMkfs and sMcopy and sMmd:
            oBootSub = oStageDir / "boot"
            oBootSub.mkdir(parents=True, exist_ok=True)
            oEfiBootImg = oBootSub / "efiboot.img"
            with open(oEfiBootImg, "wb") as fEsp:
                fEsp.truncate(4 * 1024 * 1024)
            if subprocess.run([sMkfs, "-F", "16", str(oEfiBootImg)], stdout=subprocess.DEVNULL).returncode == 0:
                subprocess.run([sMmd, "-i", str(oEfiBootImg), "::/EFI"])
                subprocess.run([sMmd, "-i", str(oEfiBootImg), "::/EFI/BOOT"])
                for oEfiFile in sorted((oStageDir / "EFI" / "BOOT").glob("*")):
                    if oEfiFile.is_file():
                        subprocess.run([sMcopy, "-i", str(oEfiBootImg), str(oEfiFile), f"::/EFI/BOOT/{oEfiFile.name}"])
                aCmd = [
                    sXorriso,
                    "-as",
                    "mkisofs",
                    "-R",
                    "-J",
                    "-e",
                    "boot/efiboot.img",
                    "-no-emul-boot",
                    str(oStageDir),
                    "-o",
                    str(oIsoPath),
                ]
                oLog.fDebug("creating UEFI ISO: %s", " ".join(aCmd))
                return subprocess.run(aCmd).returncode

    aCmd = [sXorriso, "-as", "mkisofs", "-R", "-J", str(oStageDir), "-o", str(oIsoPath)]
    oLog.fDebug("creating ISO: %s", " ".join(aCmd))
    oRes = subprocess.run(aCmd)
    return oRes.returncode


def _iBuildImg(oToml, oKernelPath, oStageDir, oImgPath, oLog):
    sBootloader = oToml.sOsBootloader
    if sBootloader in ("raw", "none") or oToml.sOsImageFs == "raw":
        bData = oKernelPath.read_bytes()
        iRem = len(bData) % 512
        if iRem:
            bData += b"\x00" * (512 - iRem)
        oImgPath.write_bytes(bData)
        oLog.fDebug("created raw IMG: %s (%d bytes)", oImgPath, len(bData))
        return 0

    sMkfs = _sFindTool("mkfs.fat") or _sFindTool("mkfs.vfat")
    sMcopy = _sFindTool("mcopy")
    sMmd = _sFindTool("mmd")
    if sMkfs is None or sMcopy is None or sMmd is None:
        oLog.fError("mkfs.fat and mtools (mcopy/mmd) are required to create %s", oImgPath)
        return 1

    iImgSize = _iParseImageSizeBytes(oToml.sOsImageSize)
    with open(oImgPath, "wb") as fImg:
        fImg.truncate(iImgSize)

    sFatBits = "16" if oToml.sOsImageFs == "fat16" else "32"
    oFmtRes = subprocess.run([sMkfs, "-F", sFatBits, str(oImgPath)], stdout=subprocess.DEVNULL)
    if oFmtRes.returncode != 0:
        return oFmtRes.returncode

    for oDir in sorted(oItem for oItem in oStageDir.rglob("*") if oItem.is_dir()):
        sRel = oDir.relative_to(oStageDir).as_posix()
        oMmdRes = subprocess.run([sMmd, "-i", str(oImgPath), f"::/{sRel}"])
        if oMmdRes.returncode != 0:
            return oMmdRes.returncode

    for oFile in sorted(oItem for oItem in oStageDir.rglob("*") if oItem.is_file()):
        sRel = oFile.relative_to(oStageDir).as_posix()
        oMcRes = subprocess.run([sMcopy, "-i", str(oImgPath), str(oFile), f"::/{sRel}"])
        if oMcRes.returncode != 0:
            return oMcRes.returncode

    if sBootloader == "limine":
        sLimineCli = _sFindTool("limine")
        if sLimineCli is not None:
            oInstRes = subprocess.run([sLimineCli, "bios-install", str(oImgPath)])
            if oInstRes.returncode != 0:
                return oInstRes.returncode

    oLog.fDebug("created %s disk IMG: %s (%d bytes)", sBootloader, oImgPath, iImgSize)
    return 0


def fBuildOsImages(oToml, oStageBaseDir, oLog, sMode="build"):
    """Package built kernel and bootloader files into .iso / .img images in build/ or release/."""
    if not oToml.bHasOs:
        return 0

    oKernelPath = _oResolveKernelPath(oToml, sMode)
    if oKernelPath is None or not oKernelPath.is_file():
        oLog.fError("OS kernel binary not found: %s", oKernelPath or "(not configured)")
        return 1

    aFormats = oToml.tOsImageFormats or ["iso"]
    sImageName = oToml.sOsImageName or oToml.sOsName or oToml.sName or "os"
    oOutDir = Path("release" if sMode == "release" else "build")
    oOutDir.mkdir(parents=True, exist_ok=True)

    oStageDir = Path(oStageBaseDir) / sMode
    if oStageDir.exists():
        shutil.rmtree(oStageDir)
    oStageDir.mkdir(parents=True, exist_ok=True)

    _vCopyExtraFiles(oToml, oStageDir)

    sBootloader = oToml.sOsBootloader
    if sBootloader == "limine":
        _vPrepareLimineStage(oToml, oKernelPath, oStageDir, oLog)
    elif sBootloader == "grub":
        _vPrepareGrubStage(oToml, oKernelPath, oStageDir, oLog)
    elif sBootloader == "uefi":
        _vPrepareUefiStage(oToml, oKernelPath, oStageDir, oLog)
    else:
        shutil.copy2(oKernelPath, oStageDir / oKernelPath.name)

    for sFmt in aFormats:
        oImgOut = oOutDir / f"{sImageName}.{sFmt}"
        if sFmt == "iso":
            iCode = _iBuildIso(oToml, oStageDir, oImgOut, oLog)
        elif sFmt == "img":
            iCode = _iBuildImg(oToml, oKernelPath, oStageDir, oImgOut, oLog)
        else:
            oLog.fError("unsupported OS image format: %s", sFmt)
            return 1
        if iCode != 0:
            return iCode

    return 0


def _aBuildQemuCmd(oToml, oBootImage, sChosenFmt, bForceGdb=False):
    sQemuBin = _QEMU_ARCH_MAP.get(oToml.sOsArch)
    aCmd = [
        sQemuBin,
        "-m",
        oToml.sOsVmMemory,
        "-smp",
        str(oToml.iOsVmCpu),
    ]
    if sChosenFmt == "iso":
        aCmd.extend(["-cdrom", str(oBootImage)])
    else:
        aCmd.extend(["-drive", f"format=raw,file={oBootImage}"])

    if oToml.sOsVmCpuModel:
        aCmd.extend(["-cpu", oToml.sOsVmCpuModel])

    if oToml.sOsVmMachine:
        aCmd.extend(["-machine", oToml.sOsVmMachine])

    if oToml.bOsVmUefi or oToml.sOsBootloader == "uefi":
        oOvmf = _oFindOvmf()
        if oOvmf is not None:
            aCmd.extend(["-bios", str(oOvmf)])

    if oToml.sOsVmDisplay == "nographic":
        aCmd.append("-nographic")
    elif oToml.sOsVmDisplay:
        aCmd.extend(["-display", oToml.sOsVmDisplay])

    if oToml.sOsVmSerial:
        aCmd.extend(["-serial", oToml.sOsVmSerial])

    if oToml.bOsVmDebugcon:
        sDbgTarget = "file:build/debugcon.log" if (oToml.sOsVmSerial == "stdio" or oToml.sOsVmDisplay == "nographic") else "stdio"
        aCmd.extend(["-debugcon", sDbgTarget])

    if oToml.bOsVmNoReboot:
        aCmd.extend(["-no-reboot", "-no-shutdown"])

    if bForceGdb or oToml.bOsVmGdb:
        aCmd.extend(["-s", "-S"])

    aCmd.extend([*oToml.tOsVmFlags, *oToml.tFlags])
    return aCmd


def fRunOsVm(
    oToml,
    oObjDir,
    oHashesFile,
    oCacheDir,
    oStageBaseDir,
    oVenvPath,
    oLog,
    fBuildFunc,
    bForceGdb=False,
):
    """Build OS kernel & images in build/ and launch them in QEMU."""
    if not oToml.bHasOs:
        oLog.fError("missing [os] section in btw.toml")
        return 1

    sQemuBin = _QEMU_ARCH_MAP.get(oToml.sOsArch)
    if sQemuBin is None:
        oLog.fError("unsupported OS architecture for QEMU: %s", oToml.sOsArch)
        return 1

    if oToml.tBuildFiles:
        iBuildCode = fBuildFunc(
            oToml,
            oObjDir,
            oHashesFile,
            oLog,
            sMode="build",
            bHostOnly=True,
            oVenvPath=oVenvPath,
            oCacheDir=oCacheDir,
        )
        if iBuildCode != 0:
            return iBuildCode

    iImgCode = fBuildOsImages(oToml, oStageBaseDir, oLog, sMode="build")
    if iImgCode != 0:
        return iImgCode

    aFormats = oToml.tOsImageFormats or ["iso"]
    sImageName = oToml.sOsImageName or oToml.sOsName or oToml.sName or "os"
    sChosenFmt = "iso" if "iso" in aFormats else aFormats[0]
    oBootImage = Path("build") / f"{sImageName}.{sChosenFmt}"
    if not oBootImage.is_file():
        oLog.fError("OS image not found: %s", oBootImage)
        return 1

    if _sFindTool(sQemuBin) is None:
        oLog.fError("%s not found in PATH", sQemuBin)
        return 1

    aCmd = _aBuildQemuCmd(oToml, oBootImage, sChosenFmt, bForceGdb=bForceGdb)
    oLog.fDebug("launching QEMU: %s", " ".join(aCmd))
    oRes = subprocess.run(aCmd)
    return oRes.returncode


def fOsDoctor():
    """Inspect OS development toolchain and print readiness report."""
    aChecks = [
        ("gcc", "Kompilator C (wymagany dla jądra w C)"),
        ("x86_64-w64-mingw32-gcc", "Kompilator PE/COFF dla UEFI x86_64 (BOOTX64.EFI)"),
        ("nasm", "Assembler NASM (wymagany dla boot.asm / ISR)"),
        ("ld", "Linker GNU ld (łączenie jądra ELF)"),
        ("objcopy", "GNU objcopy"),
        ("grub-mkrescue", "Generator ISO dla GRUB"),
        ("xorriso", "Tworzenie obrazów ISO-9660"),
        ("mkfs.fat", "Formatowanie obrazów dysków FAT (.img)"),
        ("mcopy", "Kopiowanie plików do obrazów FAT (mtools)"),
        ("qemu-system-x86_64", "Emulator QEMU 64-bit (x86_64)"),
        ("qemu-system-i386", "Emulator QEMU 32-bit (x86)"),
        ("gdb", "Debugger GDB dla jądra (btw os gdb)"),
        ("limine", "Limine CLI (opcjonalne przy bootloader = limine)"),
    ]
    print("BTW OS Toolchain Check (0.0.4):")
    iFound = 0
    for sTool, sDesc in aChecks:
        sPath = _sFindTool(sTool)
        if sPath:
            iFound += 1
            print(f"  [OK]      {sTool:<22} {sPath} ({sDesc})")
        else:
            print(f"  [MISSING] {sTool:<22} {sDesc}")

    oOvmf = _oFindOvmf()
    if oOvmf is not None:
        print(f"  [OK]      {'OVMF':<22} {oOvmf} (Firmware UEFI dla QEMU)")
    else:
        print(f"  [MISSING] {'OVMF':<22} Firmware UEFI dla QEMU (pakiet ovmf)")

    oGrubEfi = Path("/usr/lib/grub/x86_64-efi/modinfo.sh")
    if oGrubEfi.is_file():
        print(f"  [OK]      {'grub-efi-amd64':<22} /usr/lib/grub/x86_64-efi (GRUB UEFI x86_64)")
    else:
        print(f"  [MISSING] {'grub-efi-amd64':<22} Moduły GRUB UEFI x86_64 (pakiet grub-efi-amd64-bin)")

    print(f"\nPodsumowanie: znaleziono {iFound}/{len(aChecks)} narzędzi.")
    return 0


def fOsInit(sTemplate, oConfigDir, oObjDir, oVenvPath, oLog):
    """Scaffold a ready-to-run OS project (grub, grub64/x86_64, uefi, limine, or raw)."""
    sTpl = (sTemplate or "grub").strip().lower()
    if sTpl == "x86_64":
        sTpl = "grub64"
    if sTpl not in ("grub", "grub64", "uefi", "limine", "raw"):
        oLog.fError("unknown OS template: %s (choose grub, grub64, x86_64, uefi, limine, or raw)", sTpl)
        return 1

    Path(oConfigDir).mkdir(parents=True, exist_ok=True)
    Path(oObjDir).mkdir(parents=True, exist_ok=True)
    bCreateVenv(oConfigDir, oVenvPath, oLog)
    Path("src").mkdir(parents=True, exist_ok=True)
    Path("include").mkdir(parents=True, exist_ok=True)

    oTomlPath = Path(oConfigDir) / "btw.toml"
    sProjectName = Path.cwd().name or "MyOS"

    if sTpl == "raw":
        oBootAsm = Path("src") / "boot.asm"
        if not oBootAsm.exists():
            oBootAsm.write_text("""bits 16
org 0x7c00

start:
    xor ax, ax
    mov ds, ax
    mov si, msg
.loop:
    lodsb
    test al, al
    jz .done
    mov ah, 0x0e
    int 0x10
    jmp .loop
.done:
    cli
    hlt
    jmp .done

msg: db "Hello from BTW OS (16-bit raw boot sector)!", 13, 10, 0

times 510 - ($ - $$) db 0
dw 0xaa55
""", encoding="utf-8")

        if not oTomlPath.exists():
            oTomlPath.write_text(f"""[projekt]
name = "{sProjectName}"
lang = ["asm"]
version = "0.0.4"
debug = false

[build]
workDir = "src/"
files = ["boot.asm"]
out = "boot.bin"
crossCompile = false

[os]
name = "{sProjectName}"
arch = "x86"
bootloader = "raw"

[os.image]
format = ["img"]
name = "{sProjectName}"
filesystem = "raw"

[os.vm]
type = "qemu"
memory = "128M"
cpu = 1
""", encoding="utf-8")

    elif sTpl == "grub64":
        oHeader = Path("include") / "kernel.h"
        oBootAsm = Path("src") / "boot64.asm"
        oKernelC = Path("src") / "kernel64.c"
        oLinker = Path("linker.ld")

        if not oHeader.exists():
            oHeader.write_text("""#ifndef KERNEL64_H
#define KERNEL64_H

#include <stdint.h>

void kprint(const char *str);
void kprint_hex64(uint64_t val);
void kmain64(uint32_t magic, uint64_t mb_info);

#endif
""", encoding="utf-8")

        if not oBootAsm.exists():
            oBootAsm.write_text("""MB_MAGIC    equ 0x1BADB002
MB_FLAGS    equ 0x00000003
MB_CHECKSUM equ -(MB_MAGIC + MB_FLAGS)

section .multiboot
align 4
    dd MB_MAGIC
    dd MB_FLAGS
    dd MB_CHECKSUM

section .text
bits 32
global _start
global idt64_load
extern kmain64

_start:
    cli
    mov esp, stack_top
    mov edi, eax                ; zapisz multiboot magic dla kmain64 (System V rdi)
    mov esi, ebx                ; zapisz wskaźnik multiboot_info (System V rsi)

    ; Wyzeruj tablice stronicowania (PML4, PDPT, PD)
    mov eax, pml4_table
    xor edx, edx
    mov ecx, (4096 * 3) / 4
.zero_pt:
    mov [eax], edx
    add eax, 4
    loop .zero_pt

    ; PML4[0] -> PDPT, PDPT[0] -> PD (Present + Writable)
    mov eax, pdpt_table
    or eax, 0x03
    mov [pml4_table], eax

    mov eax, pd_table
    or eax, 0x03
    mov [pdpt_table], eax

    ; Mapowanie tożsamościowe 1 GiB (512 x 2 MiB huge pages)
    xor ecx, ecx
.map_pd:
    mov eax, 0x200000
    mul ecx
    or eax, 0x83                ; Present | Writable | Huge Page (2 MiB)
    mov [pd_table + ecx * 8], eax
    mov dword [pd_table + ecx * 8 + 4], 0
    inc ecx
    cmp ecx, 512
    jne .map_pd

    ; Włącz PAE (CR4.PAE = bit 5) i załaduj CR3
    mov eax, cr4
    or eax, (1 << 5)
    mov cr4, eax

    mov eax, pml4_table
    mov cr3, eax

    ; Włącz Long Mode w IA32_EFER (MSR 0xC0000080, bit 8)
    mov ecx, 0xC0000080
    rdmsr
    or eax, (1 << 8)
    wrmsr

    ; Włącz Paging (CR0.PG = bit 31)
    mov eax, cr0
    or eax, (1 << 31)
    mov cr0, eax

    ; Załaduj 64-bitowe GDT i skocz do trybu 64-bitowego
    lgdt [gdt64_ptr]
    jmp 0x08:long_mode_start

bits 64
long_mode_start:
    mov ax, 0x10
    mov ds, ax
    mov es, ax
    mov fs, ax
    mov gs, ax
    mov ss, ax

    mov rsp, stack_top
    and rsp, -16
    call kmain64

.hang64:
    cli
    hlt
    jmp .hang64

; void idt64_load(uint64_t idtr_addr)
idt64_load:
    lidt [rdi]
    ret

section .rodata
align 8
gdt64:
    dq 0                        ; Null descriptor
    dq 0x00AF9A000000FFFF       ; 64-bit Code segment (0x08)
    dq 0x00AF92000000FFFF       ; 64-bit Data segment (0x10)
gdt64_ptr:
    dw gdt64_ptr - gdt64 - 1
    dd gdt64
    dd 0

section .bss
align 4096
pml4_table:
    resb 4096
pdpt_table:
    resb 4096
pd_table:
    resb 4096
align 16
stack_bottom:
    resb 32768
stack_top:
""", encoding="utf-8")

        if not oKernelC.exists():
            oKernelC.write_text("""#include "kernel.h"

static volatile uint16_t *const VGA = (volatile uint16_t *)0xB8000;
static int cursor_row = 0;
static int cursor_col = 0;

static inline void outb(uint16_t port, uint8_t val) {
    __asm__ volatile ("outb %0, %1" : : "a"(val), "Nd"(port));
}

static void kputc(char c) {
    outb(0x3F8, (uint8_t)c);
    if (c == '\\n') {
        cursor_col = 0;
        cursor_row++;
        return;
    }
    if (cursor_row < 25) {
        VGA[cursor_row * 80 + cursor_col] = (uint16_t)c | (0x0B << 8);
    }
    cursor_col++;
    if (cursor_col >= 80) {
        cursor_col = 0;
        cursor_row++;
    }
}

void kprint(const char *str) {
    for (int i = 0; str[i] != '\\0'; i++) {
        kputc(str[i]);
    }
}

void kprint_hex64(uint64_t val) {
    static const char hex[] = "0123456789ABCDEF";
    kprint("0x");
    for (int shift = 60; shift >= 0; shift -= 4) {
        kputc(hex[(val >> shift) & 0xF]);
    }
}

void kmain64(uint32_t magic, uint64_t mb_info) {
    (void)magic;
    for (int i = 0; i < 80 * 25; i++) {
        VGA[i] = (uint16_t)' ' | (0x07 << 8);
    }
    kprint("Hello World from x86_64 Long Mode OS (BTW 0.0.4)!\\n");
    kprint("Multiboot info ptr: ");
    kprint_hex64(mb_info);
    kprint("\\n");
}
""", encoding="utf-8")

        if not oLinker.exists():
            oLinker.write_text("""OUTPUT_FORMAT(elf64-x86-64)
ENTRY(_start)

SECTIONS
{
    . = 1M;
    .text BLOCK(4K) : ALIGN(4K) { *(.multiboot) *(.text*) }
    .rodata BLOCK(4K) : ALIGN(4K) { *(.rodata*) }
    .data BLOCK(4K) : ALIGN(4K) { *(.data*) }
    .bss BLOCK(4K) : ALIGN(4K) { *(COMMON) *(.bss*) }
}
""", encoding="utf-8")

        if not oTomlPath.exists():
            oTomlPath.write_text(f"""[projekt]
name = "{sProjectName}"
lang = ["c", "asm"]
version = "0.0.4"
debug = false

[build]
workDir = "src/"
files = ["*.asm", "*.c"]
include = "include/"
out = "kernel.elf"
linkerScript = "linker.ld"
crossCompile = false

[os]
name = "{sProjectName}"
arch = "x86_64"
bootloader = "grub"
freestanding = true
disableSimd = true

[os.image]
format = ["iso"]
name = "{sProjectName}"

[os.vm]
type = "qemu"
memory = "512M"
cpu = 2
serial = "stdio"
noReboot = true

[runtime]
run = "os"
""", encoding="utf-8")

    elif sTpl == "uefi":
        oHeader = Path("include") / "efi.h"
        oEfiMainC = Path("src") / "efi_main.c"
        if not oHeader.exists():
            oHeader.write_text("""#ifndef BTW_EFI_H
#define BTW_EFI_H

#include <stdint.h>

typedef uint16_t CHAR16;
typedef uint64_t UINTN;
typedef uint64_t EFI_STATUS;
typedef void *EFI_HANDLE;

#define EFIAPI __attribute__((ms_abi))

struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL;

typedef EFI_STATUS (EFIAPI *EFI_TEXT_RESET)(
    struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This,
    uint8_t ExtendedVerification);

typedef EFI_STATUS (EFIAPI *EFI_TEXT_STRING)(
    struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This,
    CHAR16 *String);

typedef EFI_STATUS (EFIAPI *EFI_TEXT_CLEAR_SCREEN)(
    struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This);

typedef struct EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL {
    EFI_TEXT_RESET Reset;
    EFI_TEXT_STRING OutputString;
    void *TestString;
    void *QueryMode;
    void *SetMode;
    void *SetAttribute;
    EFI_TEXT_CLEAR_SCREEN ClearScreen;
} EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL;

typedef struct {
    uint64_t Signature;
    uint32_t Revision;
    uint32_t HeaderSize;
    uint32_t CRC32;
    uint32_t Reserved;
} EFI_TABLE_HEADER;

typedef struct {
    EFI_TABLE_HEADER Hdr;
    CHAR16 *FirmwareVendor;
    uint32_t FirmwareRevision;
    EFI_HANDLE ConsoleInHandle;
    void *ConIn;
    EFI_HANDLE ConsoleOutHandle;
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *ConOut;
} EFI_SYSTEM_TABLE;

#endif
""", encoding="utf-8")

        if not oEfiMainC.exists():
            oEfiMainC.write_text("""#include "efi.h"

static inline void outb(uint16_t port, uint8_t val) {
    __asm__ volatile ("outb %0, %1" : : "a"(val), "Nd"(port));
}

static void serial_print(const char *s) {
    while (*s) {
        outb(0x3F8, (uint8_t)*s++);
    }
}

EFI_STATUS EFIAPI efi_main(EFI_HANDLE ImageHandle, EFI_SYSTEM_TABLE *SystemTable) {
    (void)ImageHandle;
    if (SystemTable && SystemTable->ConOut) {
        SystemTable->ConOut->ClearScreen(SystemTable->ConOut);
        SystemTable->ConOut->OutputString(
            SystemTable->ConOut,
            (CHAR16 *)u"Hello World from x86_64 UEFI OS (BTW 0.0.4)!\\r\\n"
        );
    }
    serial_print("Hello World from x86_64 UEFI OS (BTW 0.0.4)!\\n");
    for (;;) {
        __asm__ volatile ("hlt");
    }
    return 0;
}
""", encoding="utf-8")

        if not oTomlPath.exists():
            oTomlPath.write_text(f"""[projekt]
name = "{sProjectName}"
lang = ["c"]
version = "0.0.4"
debug = false

[build]
workDir = "src/"
files = ["*.c"]
include = "include/"
out = "BOOTX64.EFI"
crossCompile = false

[os]
name = "{sProjectName}"
arch = "x86_64"
bootloader = "uefi"
freestanding = true
disableSimd = true

[os.image]
format = ["img"]
name = "{sProjectName}"
size = "64M"
filesystem = "fat32"

[os.vm]
type = "qemu"
memory = "512M"
cpu = 2
uefi = true
serial = "stdio"
noReboot = true

[runtime]
run = "os"
""", encoding="utf-8")

    elif sTpl == "limine":
        oBootAsm = Path("src") / "boot.asm"
        oKernelC = Path("src") / "kernel.c"
        oLinker = Path("linker.ld")
        if not oBootAsm.exists():
            oBootAsm.write_text("""bits 64
section .text
global _start
extern kmain

_start:
    cli
    call kmain
.hang:
    hlt
    jmp .hang
""", encoding="utf-8")
        if not oKernelC.exists():
            oKernelC.write_text("""#include <stdint.h>

static inline void outb(uint16_t port, uint8_t val) {
    __asm__ volatile ("outb %0, %1" : : "a"(val), "Nd"(port));
}

void kmain(void) {
    const char *msg = "Hello from Limine 64-bit kernel!\\n";
    for (int i = 0; msg[i]; i++) {
        outb(0x3F8, (uint8_t)msg[i]);
    }
    for (;;) {
        __asm__ volatile ("hlt");
    }
}
""", encoding="utf-8")
        if not oLinker.exists():
            oLinker.write_text("""OUTPUT_FORMAT(elf64-x86-64)
ENTRY(_start)

SECTIONS
{
    . = 0xffffffff80000000;
    .text : { *(.text .text.*) }
    . = ALIGN(4096);
    .rodata : { *(.rodata .rodata.*) }
    . = ALIGN(4096);
    .data : { *(.data .data.*) }
    . = ALIGN(4096);
    .bss : { *(COMMON) *(.bss .bss.*) }
}
""", encoding="utf-8")
        if not oTomlPath.exists():
            oTomlPath.write_text(f"""[projekt]
name = "{sProjectName}"
lang = ["c", "asm"]
version = "0.0.4"
debug = false

[build]
workDir = "src/"
files = ["boot.asm", "kernel.c"]
include = "include/"
out = "kernel.elf"
cFlags = ["-mcmodel=kernel"]
linkerScript = "linker.ld"
crossCompile = false

[os]
name = "{sProjectName}"
arch = "x86_64"
bootloader = "limine"
freestanding = true
codeModel = "kernel"
disableSimd = true

[os.image]
format = ["iso", "img"]
name = "{sProjectName}"

[os.vm]
type = "qemu"
memory = "512M"
cpu = 2
serial = "stdio"
noReboot = true

[runtime]
run = "os"
""", encoding="utf-8")

    else:
        # Default: 32-bit GRUB Multiboot OS with VGA + Serial Hello World
        oHeader = Path("include") / "kernel.h"
        oBootAsm = Path("src") / "boot.asm"
        oKernelC = Path("src") / "kernel.c"
        oLinker = Path("linker.ld")

        if not oHeader.exists():
            oHeader.write_text("""#ifndef KERNEL_H
#define KERNEL_H

#include <stdint.h>

void kprint(const char *str);
void kmain(void);

#endif
""", encoding="utf-8")

        if not oBootAsm.exists():
            oBootAsm.write_text("""bits 32
section .multiboot
align 4
    dd 0x1BADB002
    dd 0x00
    dd -(0x1BADB002 + 0x00)

section .text
global _start
extern kmain

_start:
    mov esp, stack_top
    call kmain
.hang:
    cli
    hlt
    jmp .hang

section .bss
align 16
stack_bottom:
    resb 16384
stack_top:
""", encoding="utf-8")

        if not oKernelC.exists():
            oKernelC.write_text("""#include "kernel.h"

static volatile uint16_t *const VGA = (volatile uint16_t *)0xB8000;
static int cursor_row = 0;
static int cursor_col = 0;

static inline void outb(uint16_t port, uint8_t val) {
    __asm__ volatile ("outb %0, %1" : : "a"(val), "Nd"(port));
}

static void kputc(char c) {
    outb(0x3F8, (uint8_t)c);
    if (c == '\\n') {
        cursor_col = 0;
        cursor_row++;
        return;
    }
    VGA[cursor_row * 80 + cursor_col] = (uint16_t)c | (0x0A << 8);
    cursor_col++;
    if (cursor_col >= 80) {
        cursor_col = 0;
        cursor_row++;
    }
}

void kprint(const char *str) {
    for (int i = 0; str[i] != '\\0'; i++) {
        kputc(str[i]);
    }
}

void kmain(void) {
    for (int i = 0; i < 80 * 25; i++) {
        VGA[i] = (uint16_t)' ' | (0x07 << 8);
    }
    kprint("Hello World from BTW OS!\\n");
    kprint("Zbudowano za pomoca BTW 0.0.4\\n");
}
""", encoding="utf-8")

        if not oLinker.exists():
            oLinker.write_text("""ENTRY(_start)

SECTIONS
{
    . = 1M;
    .text BLOCK(4K) : ALIGN(4K) { *(.multiboot) *(.text*) }
    .rodata BLOCK(4K) : ALIGN(4K) { *(.rodata*) }
    .data BLOCK(4K) : ALIGN(4K) { *(.data*) }
    .bss BLOCK(4K) : ALIGN(4K) { *(COMMON) *(.bss*) }
}
""", encoding="utf-8")

        if not oTomlPath.exists():
            oTomlPath.write_text(f"""[projekt]
name = "{sProjectName}"
lang = ["c", "asm"]
version = "0.0.4"
debug = false

[build]
workDir = "src/"
files = ["*.asm", "*.c"]
include = "include/"
out = "kernel.elf"
linkerScript = "linker.ld"
crossCompile = false

[os]
name = "{sProjectName}"
arch = "x86"
bootloader = "grub"
freestanding = true

[os.image]
format = ["iso"]
name = "{sProjectName}"

[os.vm]
type = "qemu"
memory = "256M"
cpu = 1
serial = "stdio"
""", encoding="utf-8")

    print(f"Zainicjowano projekt OS (szablon: {sTpl}) — uruchom 'btw build' lub 'btw run'.")
    return 0


def fOsCommand(
    tOsArgs,
    oConfigDir,
    oObjDir,
    oHashesFile,
    oCacheDir,
    oStageBaseDir,
    oVenvPath,
    oToml,
    oLog,
    fBuildFunc,
):
    """Handle `btw os <init|doctor|image|gdb> [arg]`."""
    if not tOsArgs:
        oLog.fError("os requires an action: init, doctor, image, gdb")
        return 1

    sAction = tOsArgs[0]
    if sAction == "doctor":
        return fOsDoctor()

    if sAction == "init":
        sTpl = tOsArgs[1] if len(tOsArgs) >= 2 else "grub"
        return fOsInit(sTpl, oConfigDir, oObjDir, oVenvPath, oLog)

    if sAction == "image":
        if not oToml.bLoad():
            oLog.fError("toml loading failed")
            return 1
        if not oToml.bHasOs:
            oLog.fError("missing [os] section in btw.toml")
            return 1
        if oToml.tBuildFiles:
            iBuildCode = fBuildFunc(
                oToml,
                oObjDir,
                oHashesFile,
                oLog,
                sMode="build",
                bHostOnly=True,
                oVenvPath=oVenvPath,
                oCacheDir=oCacheDir,
            )
            if iBuildCode != 0:
                return iBuildCode
        return fBuildOsImages(oToml, oStageBaseDir, oLog, sMode="build")

    if sAction == "gdb":
        if not oToml.bLoad():
            oLog.fError("toml loading failed")
            return 1
        if not oToml.bHasOs:
            oLog.fError("missing [os] section in btw.toml")
            return 1
        sGdb = _sFindTool("gdb")
        if sGdb is None:
            oLog.fError("gdb not found in PATH")
            return 1

        sQemuBin = _QEMU_ARCH_MAP.get(oToml.sOsArch)
        if _sFindTool(sQemuBin) is None:
            oLog.fError("%s not found in PATH", sQemuBin)
            return 1

        if oToml.tBuildFiles:
            iBuildCode = fBuildFunc(
                oToml,
                oObjDir,
                oHashesFile,
                oLog,
                sMode="build",
                bHostOnly=True,
                oVenvPath=oVenvPath,
                oCacheDir=oCacheDir,
            )
            if iBuildCode != 0:
                return iBuildCode
        iImgCode = fBuildOsImages(oToml, oStageBaseDir, oLog, sMode="build")
        if iImgCode != 0:
            return iImgCode

        oKernel = _oResolveKernelPath(oToml, "build")
        aFormats = oToml.tOsImageFormats or ["iso"]
        sImageName = oToml.sOsImageName or oToml.sOsName or oToml.sName or "os"
        sChosenFmt = "iso" if "iso" in aFormats else aFormats[0]
        oBootImage = Path("build") / f"{sImageName}.{sChosenFmt}"

        aQemuCmd = _aBuildQemuCmd(oToml, oBootImage, sChosenFmt, bForceGdb=True)
        oQemuProc = subprocess.Popen(aQemuCmd)
        try:
            aGdbCmd = [
                sGdb,
                "-ex",
                f"file {oKernel}",
                "-ex",
                "target remote localhost:1234",
            ]
            oGdbRes = subprocess.run(aGdbCmd)
            return oGdbRes.returncode
        finally:
            if oQemuProc.poll() is None:
                oQemuProc.terminate()
                oQemuProc.wait(timeout=5)

    oLog.fError("unknown os action: %s", sAction)
    return 1
