import shutil
from pathlib import Path


def fClean(oObjDir, oCacheDir, oHashesFile, oLog, oOsStageDir=None):
    """Remove generated object files, cache, hashes, OS stage, and build/release outputs."""
    iRemoved = 0

    aDirs = [Path(oObjDir), Path(oCacheDir), Path("build"), Path("release")]
    if oOsStageDir is not None:
        aDirs.append(Path(oOsStageDir))

    for oDir in aDirs:
        if oDir.is_dir():
            try:
                shutil.rmtree(oDir)
                oLog.fDebug("removed directory: %s", oDir)
                iRemoved += 1
            except OSError as oErr:
                oLog.fError("failed to remove %s: %s", oDir, oErr)
                return 1

    oHashPath = Path(oHashesFile)
    if oHashPath.is_file():
        try:
            oHashPath.unlink()
            oLog.fDebug("removed file: %s", oHashPath)
            iRemoved += 1
        except OSError as oErr:
            oLog.fError("failed to remove %s: %s", oHashPath, oErr)
            return 1

    if iRemoved == 0:
        oLog.fDebug("nothing to clean")
    else:
        oLog.fDebug("clean completed (%d item(s) removed)", iRemoved)
    return 0
