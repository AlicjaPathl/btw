import shutil
from pathlib import Path
from btwSrc.build_cmd import (
    _dCollectFileDeps,
    _dLoadHashes,
    _oSafeDepPath,
    _oSafeObjPath,
    _sHashDepsDict,
    _sHashFile,
    _sHashFlags,
    _sHashPyFiles,
    _tResolveBuildFormats,
    _tResolveTargets,
    _vSaveHashes,
    aExpandBuildFiles,
    aExpandIncludeDirs,
    sComputeArtifactCacheKey,
    sResolveOutputName,
)


def fCache(oToml, oObjDir, oCacheDir, oHashesFile, oLog, sMode="build"):
    """Create and populate .btw/cache/ and .btw/hashes.json from current project files."""
    if not oToml.bLoad():
        oLog.fError("toml loading failed")
        return 1

    oObjDir = Path(oObjDir)
    oCacheDir = Path(oCacheDir)
    oHashesFile = Path(oHashesFile)
    oCacheDir.mkdir(parents=True, exist_ok=True)

    dAllHashes = _dLoadHashes(oHashesFile)
    oWorkDir = Path(oToml.sWorkDir) if oToml.sWorkDir else Path(".")
    tTargets = _tResolveTargets(oToml, bHostOnly=False)
    tAllArches = list(dict.fromkeys(sArch for _, sArch in tTargets))

    tExpandedFiles = aExpandBuildFiles(oWorkDir, oToml.tBuildFiles, oLog) if oToml.tBuildFiles else []
    if tExpandedFiles is None:
        return 1

    aExts = {Path(sItem).suffix.lower() for sItem in tExpandedFiles}
    bIsPython = ".py" in aExts or (not tExpandedFiles and oToml.bUsePy and not oToml.bUseC and not oToml.bUseAsm)

    iCachedEntries = 0
    iStoredObjects = 0

    if bIsPython:
        sOut = oToml.sOut.strip()
        if not sOut:
            oLog.fError("missing [build].out in btw.toml")
            return 1

        aPyPaths = []
        if tExpandedFiles:
            for sRelFile in tExpandedFiles:
                oSrcPath = oWorkDir / sRelFile
                if not oSrcPath.is_file():
                    oLog.fError("source file not found: %s", oSrcPath)
                    return 1
                aPyPaths.append(oSrcPath)
        else:
            sEntry = oToml.sFile.strip()
            if not sEntry:
                oLog.fError("no Python entry file in [build].files or [runtime].file")
                return 1
            oDirect = Path(sEntry)
            oInWorkDir = oWorkDir / sEntry
            oEntry = oDirect if oDirect.is_file() else oInWorkDir
            if not oEntry.is_file():
                oLog.fError("Python entry file not found: %s", sEntry)
                return 1
            aPyPaths.append(oEntry)

        oEntryPath = aPyPaths[0]
        tBuildTargets = _tResolveBuildFormats(oToml, bHostOnly=False)
        for sTargetOs, sTargetArch, sOutFormat in tBuildTargets:
            bShared = sOutFormat in ("so", "dll")
            sTargetPrefix = f"{sTargetOs}-{sTargetArch}{'-shared' if bShared else ''}"
            sOutName = sResolveOutputName(sOut, sTargetOs, sTargetArch, tAllArches)
            sCombinedHash = _sHashPyFiles(aPyPaths, sMode, oToml.sPyCompiler, oToml.tPyFlags, sOutName)
            sCacheKey = f"py:{sTargetPrefix}:{oEntryPath.as_posix()}"
            dAllHashes[sCacheKey] = {"hash": sCombinedHash}
            iCachedEntries += 1
    else:
        if not tExpandedFiles:
            oLog.fError("no files defined in [build].files")
            return 1

        tIncludeDirs = aExpandIncludeDirs(oToml.tInclude, oLog)
        if tIncludeDirs is None:
            return 1
        sLinkerScript = oToml.sLinkerScript or oToml.sOsLinkerScript
        if oToml.bHasOs and not sLinkerScript and "-T" not in oToml.tLdFlags and Path("linker.ld").is_file():
            sLinkerScript = "linker.ld"
        bUefiTarget = oToml.bHasOs and (
            oToml.sOsBootloader == "uefi" or oToml.sOut.strip().lower().endswith(".efi")
        )
        sFlagsHash = _sHashFlags(
            oToml.tCFlags,
            oToml.tLdFlags,
            tIncludeDirs,
            sLinkerScript=sLinkerScript,
            bOsFreestanding=oToml.bHasOs and oToml.bOsFreestanding,
            bOsDisableSimd=oToml.bOsDisableSimd if oToml.bHasOs else True,
            sOsCodeModel=oToml.sOsCodeModel if oToml.bHasOs else "",
            bUefiTarget=bUefiTarget,
        )
        tUniqueFiles = tExpandedFiles

        tBuildTargets = _tResolveBuildFormats(oToml, bHostOnly=False)
        for sTargetOs, sTargetArch, sOutFormat in tBuildTargets:
            bShared = sOutFormat in ("so", "dll")
            sTargetPrefix = f"{sTargetOs}-{sTargetArch}{'-shared' if bShared else ''}"
            oTargetObjDir = oObjDir / sTargetPrefix
            for sRelFile in tUniqueFiles:
                oSrcPath = oWorkDir / sRelFile
                if not oSrcPath.is_file():
                    oLog.fError("source file not found: %s", oSrcPath)
                    return 1

                sSrcKey = f"{sTargetPrefix}:{oSrcPath.as_posix()}"
                sSrcHash = _sHashFile(oSrcPath)
                oObjPath = _oSafeObjPath(oTargetObjDir, sRelFile)
                oDepPath = _oSafeDepPath(oObjPath)
                dFileDeps = _dCollectFileDeps(oDepPath, oSrcPath)
                sDepsHash = _sHashDepsDict(dFileDeps)
                sArtifactKey = sComputeArtifactCacheKey(
                    sTargetPrefix,
                    sMode,
                    sSrcKey,
                    sSrcHash,
                    sDepsHash,
                    sFlagsHash,
                )

                if oObjPath.is_file():
                    shutil.copy2(oObjPath, oCacheDir / f"{sArtifactKey}.o")
                    if oDepPath.is_file():
                        shutil.copy2(oDepPath, oCacheDir / f"{sArtifactKey}.d")
                    iStoredObjects += 1

                dAllHashes[sSrcKey] = {
                    "hash": sSrcHash,
                    "mode": sMode,
                    "flags_hash": sFlagsHash,
                    "deps": dFileDeps,
                    "deps_hash": sDepsHash,
                }
                iCachedEntries += 1

    _vSaveHashes(oHashesFile, dAllHashes)
    oLog.fDebug(
        "cache created (%d hash entries, %d object(s) in %s)",
        iCachedEntries,
        iStoredObjects,
        oCacheDir,
    )
    return 0
