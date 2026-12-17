import subprocess
from pathlib import Path
from btwSrc.build_cmd import _tResolveBuildFormats, fBuild, sHostArch, sHostOs, sResolveOutputName
from btwSrc.os_cmd import fRunOsVm
from btwSrc.venv_utils import oGetVenvPython


def fRun(oToml, oVenvPath, oObjDir, oHashesFile, oLog, oCacheDir=None, oOsStageDir=None):
    """Run Python script in .btw/venv, build & execute C/ASM target, or boot OS image in QEMU."""
    if not oToml.bLoad():
        oLog.fError("toml loading failed")
        return 1

    sRun = oToml.sRun.strip()
    sRunLower = sRun.lower()
    tFlags = oToml.tFlags

    if sRunLower in ("os", "qemu") or (oToml.bHasOs and not sRun and not oToml.sFile.strip()):
        oStage = oOsStageDir if oOsStageDir is not None else (Path(oObjDir).parent / "osStage")
        return fRunOsVm(
            oToml,
            oObjDir,
            oHashesFile,
            oCacheDir,
            oStage,
            oVenvPath,
            oLog,
            fBuild,
        )

    if sRunLower in ("py", "python"):
        sFile = oToml.sFile.strip()
        if not sFile:
            oLog.fError("runtime 'file' is missing in btw.toml")
            return 1
        if not oToml.bUsePy:
            oLog.fDebug("warning: runtime is 'py' but 'py' is not in [projekt].lang")
        oVenvPython = oGetVenvPython(oVenvPath)
        if not oVenvPython.exists():
            oLog.fError("venv not found in %s, run 'btw init' first", oVenvPath)
            return 1
        aCmd = [str(oVenvPython), sFile, *tFlags]
    elif sRunLower == "c":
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

        sRawExe = oToml.sExecute.strip() or oToml.sOut.strip()
        if not sRawExe:
            oLog.fError("runtime 'execute' and build 'out' are missing in btw.toml")
            return 1

        sCurOs = sHostOs()
        sCurArch = sHostArch()
        aHostFormats = _tResolveBuildFormats(oToml, bHostOnly=True)
        sHostFmt = aHostFormats[0][2] if aHostFormats else ("exe" if sCurOs == "windows" else "elf")
        if sHostFmt in ("so", "dll"):
            oLog.fError("cannot execute shared library directly (%s)", sHostFmt)
            return 1
        sExeName = sResolveOutputName(sRawExe, sCurOs, sCurArch, [sCurArch], sFormat=sHostFmt)
        oExePath = Path("build") / sExeName
        if not oExePath.exists():
            oLog.fError("executable not found: %s", oExePath)
            return 1
        aCmd = [str(oExePath), *tFlags]
    else:
        sFile = oToml.sFile.strip()
        if not sRun or not sFile:
            oLog.fError("runtime 'run' or 'file' is missing in btw.toml")
            return 1
        aCmd = [sRun, sFile, *tFlags]

    oLog.fDebug("running: %s", " ".join(aCmd))
    oResult = subprocess.run(aCmd)
    return oResult.returncode
