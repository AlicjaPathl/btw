import hashlib
import json
import os
import platform
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from btwSrc.toml_parse import sNormalizeArch, sNormalizeOs


def sHostOs():
    """Return normalized host OS name ('linux' or 'windows')."""
    if os.name == "nt":
        return "windows"
    return sNormalizeOs(platform.system())


def sHostArch():
    """Return normalized host CPU architecture."""
    return sNormalizeArch(platform.machine() or "x86_64")


def sResolveOutputName(sOut, sTargetOs, sTargetArch, tAllArches):
    """Resolve output binary filename for the given target OS and architecture."""
    bMultiArch = len(tAllArches) > 1
    if sTargetOs == "windows":
        sLower = sOut.lower()
        if sLower.endswith(".exe") or sLower.endswith(".out"):
            sStem = sOut[:-4]
        else:
            sStem = sOut
        if bMultiArch:
            return f"{sStem}-{sTargetArch}.exe"
        return f"{sStem}.exe"

    if bMultiArch:
        oOut = Path(sOut)
        return f"{oOut.stem}-{sTargetArch}{oOut.suffix}"
    return sOut


def _dGetToolchain(sTargetOs, sTargetArch, sMode):
    """Return compiler, linker, and assembler configuration for target (os, arch)."""
    sCurOs = sHostOs()
    bRelease = sMode == "release"

    if sTargetOs == "linux":
        aBaseCFlags = ["-O2"] if bRelease else ["-g", "-O0"]
        aArchFlags = ["-m32"] if sTargetArch == "x86" else []
        sNasmFmt = "elf32" if sTargetArch == "x86" else "elf64"
        aNasmDebug = [] if bRelease else ["-g", "-F", "dwarf"]
        sGcc = "gcc" if sCurOs == "linux" else "x86_64-linux-gnu-gcc"
        return {
            "gcc": sGcc,
            "c_flags": [*aArchFlags, *aBaseCFlags],
            "link_flags": aArchFlags,
            "nasm_fmt": sNasmFmt,
            "nasm_flags": aNasmDebug,
        }

    if sTargetOs == "windows":
        aBaseCFlags = ["-O2"] if bRelease else ["-g", "-O0"]
        if sCurOs == "windows":
            sGcc = "gcc"
            aArchFlags = ["-m32"] if sTargetArch == "x86" else []
        elif sTargetArch == "x86":
            sGcc = "i686-w64-mingw32-gcc"
            aArchFlags = []
        else:
            sGcc = "x86_64-w64-mingw32-gcc"
            aArchFlags = []
        sNasmFmt = "win32" if sTargetArch == "x86" else "win64"
        aNasmDebug = [] if bRelease else ["-g"]
        return {
            "gcc": sGcc,
            "c_flags": [*aArchFlags, *aBaseCFlags],
            "link_flags": aArchFlags,
            "nasm_fmt": sNasmFmt,
            "nasm_flags": aNasmDebug,
        }

    return None


def _sHashFile(oFilePath):
    oHash = hashlib.sha256()
    with open(oFilePath, "rb") as fFile:
        while bChunk := fFile.read(65536):
            oHash.update(bChunk)
    return oHash.hexdigest()


def _sHashIncludeDirs(tIncludeDirs):
    if not tIncludeDirs:
        return ""
    oHash = hashlib.sha256()
    for oIncludePath in tIncludeDirs:
        if not oIncludePath.is_dir():
            continue
        oHash.update(oIncludePath.as_posix().encode("utf-8"))
        oHash.update(b"\0")
        aHeaderFiles = sorted(
            oItem
            for oItem in oIncludePath.rglob("*")
            if not oItem.is_symlink() and oItem.is_file()
        )
        for oHeader in aHeaderFiles:
            sRel = oHeader.relative_to(oIncludePath).as_posix()
            oHash.update(sRel.encode("utf-8"))
            oHash.update(b"\0")
            with open(oHeader, "rb") as fFile:
                while bChunk := fFile.read(65536):
                    oHash.update(bChunk)
            oHash.update(b"\0")
    return oHash.hexdigest()


def _sHashFlags(tCFlags, tLdFlags, tIncludeDirs):
    oHash = hashlib.sha256()
    oHash.update(json.dumps({"c": tCFlags, "ld": tLdFlags, "inc": [p.as_posix() for p in tIncludeDirs]}).encode("utf-8"))
    return oHash.hexdigest()


def _oSafeObjPath(oTargetObjDir, sRelFile):
    aCleanParts = []
    for sPart in Path(sRelFile).parts:
        if sPart in ("", ".", "/"):
            continue
        aCleanParts.append("__up__" if sPart == ".." else sPart)
    if not aCleanParts:
        aCleanParts = [hashlib.sha256(sRelFile.encode("utf-8")).hexdigest()[:12]]
    oObjPath = oTargetObjDir.joinpath(*aCleanParts)
    return Path(str(oObjPath) + ".o")


def _vCleanupStaleObjects(oTargetObjDir, setActiveObjPaths):
    if not oTargetObjDir.is_dir():
        return
    for oItem in oTargetObjDir.rglob("*.o"):
        if oItem.is_file() and oItem.resolve() not in setActiveObjPaths:
            try:
                oItem.unlink()
            except OSError:
                pass


def _dLoadHashes(oHashesFile):
    if not oHashesFile.exists():
        return {}
    try:
        dData = json.loads(oHashesFile.read_text(encoding="utf-8"))
        return dData if isinstance(dData, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _vSaveHashes(oHashesFile, dHashes):
    oHashesFile.parent.mkdir(parents=True, exist_ok=True)
    oHashesFile.write_text(json.dumps(dHashes, indent=2) + "\n", encoding="utf-8")


def _tResolveTargets(oToml, bHostOnly):
    if bHostOnly or not oToml.bCrossCompile:
        return [(sHostOs(), sHostArch())]
    tOs = oToml.tOs or [sHostOs()]
    tArch = oToml.tArch or [sHostArch()]
    return [(sTargetOs, sTargetArch) for sTargetOs in tOs for sTargetArch in tArch]


def _iRunCompileTask(aCmd, sMode, sTargetPrefix, oLog, bCaptureOutput):
    oLog.fDebug("compiling (%s, %s): %s", sMode, sTargetPrefix, " ".join(aCmd))
    if bCaptureOutput:
        oRes = subprocess.run(aCmd, capture_output=True, text=True)
        oLog.fPrintOutput(oRes.stdout, oRes.stderr)
        return oRes.returncode
    oRes = subprocess.run(aCmd)
    return oRes.returncode


def fBuild(oToml, oObjDir, oHashesFile, oLog, sMode="build", bHostOnly=False):
    """Compile .c and .asm sources incrementally into .btw/oFiles and link to build/ or release/."""
    if not oToml.bLoad():
        oLog.fDebug("toml loading failed")
        return 1

    if not oToml.tBuildFiles:
        oLog.fDebug("no files defined in [build].files")
        return 1

    sOut = oToml.sOut.strip()
    if not sOut:
        oLog.fDebug("missing [build].out in btw.toml")
        return 1

    oWorkDir = Path(oToml.sWorkDir) if oToml.sWorkDir else Path(".")
    oOutDir = Path("release" if sMode == "release" else "build")
    tIncludeDirs = [Path(sInc) for sInc in oToml.tInclude]

    oObjDir = Path(oObjDir)
    oHashesFile = Path(oHashesFile)
    oObjDir.mkdir(parents=True, exist_ok=True)
    oOutDir.mkdir(parents=True, exist_ok=True)

    tTargets = _tResolveTargets(oToml, bHostOnly)
    tAllArches = list(dict.fromkeys(sArch for _, sArch in tTargets))

    sIncludeHash = _sHashIncludeDirs(tIncludeDirs)
    sFlagsHash = _sHashFlags(oToml.tCFlags, oToml.tLdFlags, tIncludeDirs)
    dAllHashes = _dLoadHashes(oHashesFile)
    tUniqueFiles = list(dict.fromkeys(oToml.tBuildFiles))

    for sTargetOs, sTargetArch in tTargets:
        dToolchain = _dGetToolchain(sTargetOs, sTargetArch, sMode)
        if dToolchain is None:
            oLog.fDebug("unsupported target: %s/%s", sTargetOs, sTargetArch)
            return 1

        sTargetPrefix = f"{sTargetOs}-{sTargetArch}"
        oTargetObjDir = oObjDir / sTargetPrefix
        oTargetObjDir.mkdir(parents=True, exist_ok=True)

        sOutName = sResolveOutputName(sOut, sTargetOs, sTargetArch, tAllArches)
        oOutBinary = oOutDir / sOutName

        aObjFiles = []
        setActiveObjPaths = set()
        bAnyRecompiled = False
        dTargetNewHashes = {}
        aPrefixOldKeys = [
            sKey for sKey in dAllHashes if sKey.startswith(sTargetPrefix + ":")
        ]
        aCompileTasks = []

        for sRelFile in tUniqueFiles:
            oSrcPath = oWorkDir / sRelFile
            if not oSrcPath.is_file():
                oLog.fDebug("source file not found: %s", oSrcPath)
                return 1

            oObjPath = _oSafeObjPath(oTargetObjDir, sRelFile)
            oObjPath.parent.mkdir(parents=True, exist_ok=True)
            aObjFiles.append(str(oObjPath))
            setActiveObjPaths.add(oObjPath.resolve())

            sSrcKey = f"{sTargetPrefix}:{oSrcPath.as_posix()}"
            sSrcHash = _sHashFile(oSrcPath)
            dCached = dAllHashes.get(sSrcKey, {})
            bUpToDate = (
                oObjPath.exists()
                and isinstance(dCached, dict)
                and dCached.get("hash") == sSrcHash
                and dCached.get("mode") == sMode
                and dCached.get("include_hash") == sIncludeHash
                and dCached.get("flags_hash") == sFlagsHash
            )

            if bUpToDate:
                oLog.fDebug("cached (unchanged) [%s]: %s", sTargetPrefix, oSrcPath.as_posix())
                dTargetNewHashes[sSrcKey] = dCached
                continue

            sExt = oSrcPath.suffix.lower()
            if sExt == ".c":
                sGcc = dToolchain["gcc"]
                if shutil.which(sGcc) is None:
                    oLog.fDebug("%s not found in PATH", sGcc)
                    return 1
                aCmd = [sGcc, "-c", *dToolchain["c_flags"], *oToml.tCFlags]
                for oIncludeDir in tIncludeDirs:
                    if oIncludeDir.is_dir():
                        aCmd.extend(["-I", str(oIncludeDir)])
                aCmd.extend([str(oSrcPath), "-o", str(oObjPath)])
            elif sExt == ".asm":
                if shutil.which("nasm") is None:
                    oLog.fDebug("nasm not found in PATH (install nasm)")
                    return 1
                aCmd = ["nasm", "-f", dToolchain["nasm_fmt"], *dToolchain["nasm_flags"]]
                for oIncludeDir in tIncludeDirs:
                    if oIncludeDir.is_dir():
                        sIncDir = str(oIncludeDir).rstrip("/") + "/"
                        aCmd.extend(["-I", sIncDir])
                aCmd.extend([str(oSrcPath), "-o", str(oObjPath)])
            else:
                oLog.fDebug("unsupported source extension: %s", oSrcPath)
                return 1

            aCompileTasks.append((sSrcKey, sSrcHash, aCmd))

        if aCompileTasks:
            iWorkers = min(oToml.iJobsCount, len(aCompileTasks))
            if iWorkers > 1:
                oLog.fDebug(
                    "compiling %d file(s) in parallel (jobs=%d) [%s]",
                    len(aCompileTasks),
                    iWorkers,
                    sTargetPrefix,
                )
                iFirstFailure = 0
                with ThreadPoolExecutor(max_workers=iWorkers) as oPool:
                    dFutures = {
                        oPool.submit(
                            _iRunCompileTask,
                            aCmd,
                            sMode,
                            sTargetPrefix,
                            oLog,
                            True,
                        ): (sSrcKey, sSrcHash)
                        for sSrcKey, sSrcHash, aCmd in aCompileTasks
                    }
                    for oFuture in as_completed(dFutures):
                        sSrcKey, sSrcHash = dFutures[oFuture]
                        iRet = oFuture.result()
                        if iRet != 0:
                            dAllHashes.pop(sSrcKey, None)
                            if iFirstFailure == 0:
                                iFirstFailure = iRet
                        else:
                            bAnyRecompiled = True
                            dTargetNewHashes[sSrcKey] = {
                                "hash": sSrcHash,
                                "mode": sMode,
                                "include_hash": sIncludeHash,
                                "flags_hash": sFlagsHash,
                            }

                if iFirstFailure != 0:
                    dAllHashes.update(dTargetNewHashes)
                    _vSaveHashes(oHashesFile, dAllHashes)
                    return iFirstFailure
            else:
                for sSrcKey, sSrcHash, aCmd in aCompileTasks:
                    iRet = _iRunCompileTask(aCmd, sMode, sTargetPrefix, oLog, False)
                    if iRet != 0:
                        dAllHashes.pop(sSrcKey, None)
                        dAllHashes.update(dTargetNewHashes)
                        _vSaveHashes(oHashesFile, dAllHashes)
                        return iRet
                    bAnyRecompiled = True
                    dTargetNewHashes[sSrcKey] = {
                        "hash": sSrcHash,
                        "mode": sMode,
                        "include_hash": sIncludeHash,
                        "flags_hash": sFlagsHash,
                    }

        _vCleanupStaleObjects(oTargetObjDir, setActiveObjPaths)

        for sOldKey in aPrefixOldKeys:
            dAllHashes.pop(sOldKey, None)
        dAllHashes.update(dTargetNewHashes)
        _vSaveHashes(oHashesFile, dAllHashes)

        bNeedLink = (
            bAnyRecompiled
            or not oOutBinary.exists()
            or set(aPrefixOldKeys) != set(dTargetNewHashes.keys())
        )
        if bNeedLink:
            sLinker = dToolchain["gcc"]
            if shutil.which(sLinker) is None:
                oLog.fDebug("%s not found in PATH for linking", sLinker)
                return 1

            oRspPath = None
            if len(aObjFiles) > 50:
                oRspPath = oTargetObjDir / "link.rsp"
                sRspContent = "\n".join(
                    '"' + sObj.replace("\\", "\\\\").replace('"', '\\"') + '"'
                    for sObj in aObjFiles
                )
                oRspPath.write_text(sRspContent + "\n", encoding="utf-8")
                aLinkInputs = [f"@{oRspPath}"]
            else:
                aLinkInputs = aObjFiles

            aLinkCmd = [
                sLinker,
                *dToolchain["link_flags"],
                *aLinkInputs,
                *oToml.tLdFlags,
                "-o",
                str(oOutBinary),
            ]
            oLog.fDebug("linking (%s, %s): %s", sMode, sTargetPrefix, " ".join(aLinkCmd))
            oLinkRes = subprocess.run(aLinkCmd)
            if oRspPath is not None and oRspPath.exists():
                try:
                    oRspPath.unlink()
                except OSError:
                    pass
            if oLinkRes.returncode != 0:
                return oLinkRes.returncode
        else:
            oLog.fDebug("up to date [%s]: %s", sTargetPrefix, oOutBinary)

    return 0
