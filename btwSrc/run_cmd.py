import subprocess
from pathlib import Path
from btwSrc.build_cmd import fBuild, sHostArch, sHostOs, sResolveOutputName
from btwSrc.venv_utils import oGetVenvPython


def fRun(oToml, oVenvPath, oObjDir, oHashesFile, oLog):
    """Run Python script in .btw/venv or build & execute C/ASM target."""
    if not oToml.bLoad():
        oLog.fError("toml loading failed")
        return 1

    sRun = oToml.sRun.strip()
    sRunLower = sRun.lower()
    tFlags = oToml.tFlags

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
        sExeName = sResolveOutputName(sRawExe, sCurOs, sCurArch, [sCurArch])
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
