import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from btwSrc.build_cmd import _tResolveBuildFormats, fBuild, sHostArch, sHostOs, sResolveOutputName
from btwSrc.venv_utils import bCreateVenv, oGetVenvPython


def fInstallPip(oConfigDir, oVenvPath, tPackages, oLog):
    """Install one or more pip packages into .btw/venv."""
    oVenvPython = oGetVenvPython(oVenvPath)
    if not oVenvPython.exists():
        oLog.fDebug("venv not found, creating %s", oVenvPath)
        if not bCreateVenv(oConfigDir, oVenvPath, oLog):
            return 1

    oCheckPip = subprocess.run(
        [str(oVenvPython), "-m", "pip", "--version"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if oCheckPip.returncode == 0:
        aCmd = [str(oVenvPython), "-m", "pip", "install", *tPackages]
    elif importlib.util.find_spec("pip") is not None:
        aCmd = [sys.executable, "-m", "pip", "--python", str(oVenvPython), "install", *tPackages]
    else:
        oLog.fError("pip is not available (install python3-venv or pip)")
        return 1

    oLog.fDebug("installing in venv: %s", ", ".join(tPackages))
    oResult = subprocess.run(aCmd)
    return oResult.returncode


def _iAddWindowsUserPath(oBinDir, oLog):
    """Ensure oBinDir is present in the Windows user PATH registry entry."""
    try:
        import winreg
    except ImportError:
        return 0

    sBinDir = str(oBinDir.resolve())
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        "Environment",
        0,
        winreg.KEY_READ | winreg.KEY_WRITE,
    ) as oKey:
        try:
            sCurPath, iType = winreg.QueryValueEx(oKey, "Path")
        except FileNotFoundError:
            sCurPath, iType = "", winreg.REG_EXPAND_SZ

        aParts = [sItem for sItem in sCurPath.split(";") if sItem]
        if any(sItem.lower() == sBinDir.lower() for sItem in aParts):
            return 0

        sNewPath = ";".join([*aParts, sBinDir]) if aParts else sBinDir
        winreg.SetValueEx(oKey, "Path", 0, iType, sNewPath)
        oLog.fDebug("added %s to user PATH (restart terminal to pick up)", sBinDir)
    return 0


def fInstallBuild(oToml, oObjDir, oHashesFile, oLog, oVenvPath=None):
    """Build host binary in build/ and install it to /usr/bin (Linux) or PATH bin (Windows)."""
    if not oToml.bLoad():
        oLog.fError("toml loading failed")
        return 1

    sOut = oToml.sOut.strip()
    if not sOut:
        oLog.fError("missing [build].out in btw.toml")
        return 1

    iBuildCode = fBuild(
        oToml,
        oObjDir,
        oHashesFile,
        oLog,
        sMode="build",
        bHostOnly=True,
        oVenvPath=oVenvPath,
    )
    if iBuildCode != 0:
        return iBuildCode

    sCurOs = sHostOs()
    sCurArch = sHostArch()
    aHostFormats = _tResolveBuildFormats(oToml, bHostOnly=True)
    sHostFmt = aHostFormats[0][2] if aHostFormats else ("exe" if sCurOs == "windows" else "elf")
    sBinName = sResolveOutputName(sOut, sCurOs, sCurArch, [sCurArch], sFormat=sHostFmt)
    oSrcBin = Path("build") / sBinName
    if not oSrcBin.is_file():
        oLog.fError("built binary not found: %s", oSrcBin)
        return 1

    if os.name == "nt":
        sLocalAppData = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        oInstallDir = Path(sLocalAppData) / "btw" / "bin"
        oInstallDir.mkdir(parents=True, exist_ok=True)
        oDest = oInstallDir / sBinName
        shutil.copy2(oSrcBin, oDest)
        oLog.fDebug("installed %s -> %s", oSrcBin, oDest)
        return _iAddWindowsUserPath(oInstallDir, oLog)

    sLinuxDir = "/usr/lib" if sHostFmt == "so" else "/usr/bin"
    iMode = 0o644 if sHostFmt == "so" else 0o755
    sModeStr = "644" if sHostFmt == "so" else "755"
    oDest = Path(sLinuxDir) / sBinName
    if os.access(sLinuxDir, os.W_OK):
        shutil.copy2(oSrcBin, oDest)
        oDest.chmod(iMode)
        oLog.fDebug("installed %s -> %s", oSrcBin, oDest)
        return 0

    if shutil.which("sudo") is None:
        oLog.fError("cannot write to %s and sudo is not available", sLinuxDir)
        return 1

    aCmd = ["sudo", "install", "-m", sModeStr, str(oSrcBin), str(oDest)]
    oLog.fDebug("installing with sudo: %s", " ".join(aCmd))
    oResult = subprocess.run(aCmd)
    return oResult.returncode
