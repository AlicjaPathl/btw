import shutil
import subprocess
from pathlib import Path


_QEMU_ARCH_MAP = {
    "x86_64": "qemu-system-x86_64",
    "x86": "qemu-system-i386",
    "arm64": "qemu-system-aarch64",
}

_LIMINE_BIOS_FILES = ("limine-bios.sys", "limine-bios-cd.bin", "limine-uefi-cd.bin")
_LIMINE_EFI_FILES = ("BOOTX64.EFI", "BOOTIA32.EFI", "BOOTAA64.EFI")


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
        sCfg = (
            "set timeout=3\n"
            "set default=0\n\n"
            f'menuentry "{sOsLabel}" {{\n'
            f"    multiboot2 /boot/{oKernelPath.name}\n"
            "    boot\n"
            "}\n"
        )
    (oGrubDir / "grub.cfg").write_text(sCfg, encoding="utf-8")
    oLog.fDebug("prepared GRUB staging directory in %s", oStageDir)


def _iBuildIso(oToml, oStageDir, oIsoPath, oLog):
    sBootloader = oToml.sOsBootloader
    if sBootloader == "grub":
        sMkRescue = shutil.which("grub-mkrescue")
        if sMkRescue is None:
            oLog.fError("grub-mkrescue not found in PATH (required for grub ISO)")
            return 1
        aCmd = [sMkRescue, "-o", str(oIsoPath), str(oStageDir)]
        oLog.fDebug("creating GRUB ISO: %s", " ".join(aCmd))
        oRes = subprocess.run(aCmd)
        return oRes.returncode

    sXorriso = shutil.which("xorriso")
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

        sLimineCli = shutil.which("limine")
        if sLimineCli is not None:
            oInstRes = subprocess.run([sLimineCli, "bios-install", str(oIsoPath)])
            if oInstRes.returncode != 0:
                return oInstRes.returncode
        return 0

    aCmd = [sXorriso, "-as", "mkisofs", "-R", "-J", str(oStageDir), "-o", str(oIsoPath)]
    oLog.fDebug("creating ISO: %s", " ".join(aCmd))
    oRes = subprocess.run(aCmd)
    return oRes.returncode


def _iBuildImg(oToml, oKernelPath, oStageDir, oImgPath, oLog):
    sBootloader = oToml.sOsBootloader
    if sBootloader in ("raw", "none"):
        bData = oKernelPath.read_bytes()
        iRem = len(bData) % 512
        if iRem:
            bData += b"\x00" * (512 - iRem)
        oImgPath.write_bytes(bData)
        oLog.fDebug("created raw IMG: %s (%d bytes)", oImgPath, len(bData))
        return 0

    sMkfs = shutil.which("mkfs.fat") or shutil.which("mkfs.vfat")
    sMcopy = shutil.which("mcopy")
    sMmd = shutil.which("mmd")
    if sMkfs is None or sMcopy is None or sMmd is None:
        oLog.fError("mkfs.fat and mtools (mcopy/mmd) are required to create %s", oImgPath)
        return 1

    iImgSize = 64 * 1024 * 1024
    with open(oImgPath, "wb") as fImg:
        fImg.truncate(iImgSize)

    oFmtRes = subprocess.run([sMkfs, "-F", "32", str(oImgPath)], stdout=subprocess.DEVNULL)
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
        sLimineCli = shutil.which("limine")
        if sLimineCli is not None:
            oInstRes = subprocess.run([sLimineCli, "bios-install", str(oImgPath)])
            if oInstRes.returncode != 0:
                return oInstRes.returncode

    oLog.fDebug("created %s disk IMG: %s", sBootloader, oImgPath)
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


def fRunOsVm(oToml, oObjDir, oHashesFile, oCacheDir, oStageBaseDir, oVenvPath, oLog, fBuildFunc):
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

    if shutil.which(sQemuBin) is None:
        oLog.fError("%s not found in PATH", sQemuBin)
        return 1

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

    aCmd.extend([*oToml.tOsVmFlags, *oToml.tFlags])
    oLog.fDebug("launching QEMU: %s", " ".join(aCmd))
    oRes = subprocess.run(aCmd)
    return oRes.returncode
