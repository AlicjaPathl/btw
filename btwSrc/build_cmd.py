import glob
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from btwSrc.toml_parse import sNormalizeArch, sNormalizeOs
from btwSrc.venv_utils import oGetVenvPython


def sHostOs():
    """Return normalized host OS name ('linux' or 'windows')."""
    if os.name == "nt":
        return "windows"
    return sNormalizeOs(platform.system())


def sHostArch():
    """Return normalized host CPU architecture."""
    return sNormalizeArch(platform.machine() or "x86_64")


def sResolveOutputName(sOut, sTargetOs, sTargetArch, tAllArches, sFormat=None):
    """Resolve output binary filename for the given target OS, architecture, and format."""
    bMultiArch = len(tAllArches) > 1
    sLower = sOut.lower()
    if sFormat == "efi" or sLower.endswith(".efi"):
        if not bMultiArch and sLower.endswith(".efi"):
            return sOut
        oOut = Path(sOut)
        sBase = oOut.stem if sLower.endswith(".efi") else sOut
        sExt = oOut.suffix if sLower.endswith(".efi") else ".efi"
        if bMultiArch:
            return f"{sBase}-{sTargetArch}{sExt}"
        return f"{sBase}.efi"

    if sLower.endswith((".exe", ".out", ".dll")):
        sStem = sOut[:-4]
    elif sLower.endswith(".so"):
        sStem = sOut[:-3]
    else:
        sStem = sOut

    if sFormat in ("so", "dll"):
        sExt = ".dll" if (sTargetOs == "windows" or sFormat == "dll") else ".so"
        if bMultiArch:
            return f"{sStem}-{sTargetArch}{sExt}"
        return f"{sStem}{sExt}"

    if sTargetOs == "windows" or sFormat == "exe":
        if bMultiArch:
            return f"{sStem}-{sTargetArch}.exe"
        return f"{sStem}.exe"

    if bMultiArch:
        oOut = Path(sOut)
        return f"{oOut.stem}-{sTargetArch}{oOut.suffix}"
    return sOut


def _dGetToolchain(
    sTargetOs,
    sTargetArch,
    sMode,
    sFormat=None,
    bOsFreestanding=False,
    bOsDisableSimd=True,
    sOsCodeModel="",
    bUefiTarget=False,
):
    """Return compiler, linker, and assembler configuration for target (os, arch, format)."""
    sCurOs = sHostOs()
    sCurArch = sHostArch()
    bRelease = sMode == "release"
    bShared = sFormat in ("so", "dll")

    if bUefiTarget:
        aUefiCFlags = [
            "-O2" if bRelease else "-g",
            "-ffreestanding",
            "-fno-stack-protector",
            "-fshort-wchar",
        ]
        if not bRelease:
            aUefiCFlags.append("-O0")
        if sTargetArch == "x86_64":
            aUefiCFlags.append("-mno-red-zone")
            if bOsDisableSimd:
                aUefiCFlags.extend(["-mno-mmx", "-mno-sse", "-mno-sse2"])
            if sOsCodeModel:
                aUefiCFlags.append(f"-mcmodel={sOsCodeModel}")
        if sCurOs == "windows":
            sGcc = "gcc"
            if sTargetArch == "x86":
                aUefiCFlags.insert(0, "-m32")
        elif sTargetArch == "x86":
            sGcc = "i686-w64-mingw32-gcc"
        else:
            sGcc = "x86_64-w64-mingw32-gcc"
        sNasmFmt = "win32" if sTargetArch == "x86" else "win64"
        aNasmDebug = [] if bRelease else ["-g"]
        return {
            "gcc": sGcc,
            "c_flags": aUefiCFlags,
            "link_flags": ["-nostdlib", "-Wl,--subsystem,10", "-e", "efi_main"],
            "ld_emul": "",
            "nasm_fmt": sNasmFmt,
            "nasm_flags": aNasmDebug,
            "is_uefi": True,
        }

    if sTargetOs == "linux":
        aBaseCFlags = ["-O2"] if bRelease else ["-g", "-O0"]
        if bShared:
            aBaseCFlags.append("-fPIC")
        if bOsFreestanding:
            aBaseCFlags.extend(["-ffreestanding", "-fno-stack-protector", "-fno-pie"])
            if sTargetArch == "x86_64":
                aBaseCFlags.append("-mno-red-zone")
                if bOsDisableSimd:
                    aBaseCFlags.extend(["-mno-mmx", "-mno-sse", "-mno-sse2"])
                if sOsCodeModel:
                    aBaseCFlags.append(f"-mcmodel={sOsCodeModel}")
        aArchFlags = ["-m32"] if sTargetArch == "x86" else []
        aLinkFlags = [*aArchFlags, *(["-shared"] if bShared else [])]
        sNasmFmt = "elf32" if sTargetArch == "x86" else "elf64"
        aNasmDebug = [] if bRelease else ["-g", "-F", "dwarf"]
        if sTargetArch == "arm64" and sCurArch != "arm64":
            sGcc = "aarch64-linux-gnu-gcc"
        else:
            sGcc = "gcc" if sCurOs == "linux" else "x86_64-linux-gnu-gcc"
        sLdEmul = {"x86": "elf_i386", "x86_64": "elf_x86_64", "arm64": "aarch64linux"}.get(
            sTargetArch, "elf_x86_64"
        )
        return {
            "gcc": sGcc,
            "c_flags": [*aArchFlags, *aBaseCFlags],
            "link_flags": aLinkFlags,
            "ld_emul": sLdEmul,
            "nasm_fmt": sNasmFmt,
            "nasm_flags": aNasmDebug,
            "is_uefi": False,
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
        aLinkFlags = [*aArchFlags, *(["-shared"] if bShared else [])]
        sNasmFmt = "win32" if sTargetArch == "x86" else "win64"
        aNasmDebug = [] if bRelease else ["-g"]
        return {
            "gcc": sGcc,
            "c_flags": [*aArchFlags, *aBaseCFlags],
            "link_flags": aLinkFlags,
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


def _sHashFlags(
    tCFlags,
    tLdFlags,
    tIncludeDirs,
    sLinkerScript="",
    bOsFreestanding=False,
    bOsDisableSimd=True,
    sOsCodeModel="",
    bUefiTarget=False,
):
    oHash = hashlib.sha256()
    sLinkerHash = _sHashFile(Path(sLinkerScript)) if sLinkerScript and Path(sLinkerScript).is_file() else ""
    oHash.update(
        json.dumps(
            {
                "c": tCFlags,
                "ld": tLdFlags,
                "inc": [p.as_posix() for p in tIncludeDirs],
                "ls": sLinkerScript,
                "lsh": sLinkerHash,
                "fs": bOsFreestanding,
                "simd": bOsDisableSimd,
                "cm": sOsCodeModel,
                "uefi": bUefiTarget,
            }
        ).encode("utf-8")
    )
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


def _oSafeDepPath(oObjPath):
    return oObjPath.with_suffix(".d")


def _aParseDepFile(oDepPath):
    """Parse a Makefile-style .d file (from gcc -MMD or nasm -MD) into dependency paths."""
    if not oDepPath.is_file():
        return []
    try:
        sText = oDepPath.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []

    sText = sText.replace("\r\n", "\n").replace("\\\n", " ")
    sRuleLine = ""
    for sLine in sText.splitlines():
        sStrip = sLine.strip()
        if not sStrip or sStrip.startswith("#"):
            continue
        sRuleLine = sStrip
        break

    if not sRuleLine:
        return []

    mSplit = re.split(r":(?:\s|$)", sRuleLine, maxsplit=1)
    if len(mSplit) < 2:
        return []
    sDepsPart = mSplit[1]

    aDeps = []
    aCur = []
    bEsc = False
    for sCh in sDepsPart:
        if bEsc:
            aCur.append(sCh)
            bEsc = False
            continue
        if sCh == "\\":
            bEsc = True
            continue
        if sCh.isspace():
            if aCur:
                aDeps.append("".join(aCur))
                aCur.clear()
        else:
            aCur.append(sCh)
    if aCur:
        aDeps.append("".join(aCur))

    return list(dict.fromkeys(aDeps))


def _dCollectFileDeps(oDepPath, oSrcPath):
    """Hash all dependency files recorded in .d (falling back to source file if .d absent)."""
    aDeps = _aParseDepFile(oDepPath)
    if not aDeps:
        sKey = oSrcPath.as_posix()
        return {sKey: _sHashFile(oSrcPath)} if oSrcPath.is_file() else {}

    dHashes = {}
    for sDep in aDeps:
        oDep = Path(sDep)
        if oDep.is_file():
            dHashes[oDep.as_posix()] = _sHashFile(oDep)
    return dHashes


def _bDepsUpToDate(dCachedDeps):
    if not isinstance(dCachedDeps, dict) or not dCachedDeps:
        return False
    for sDepPath, sOldHash in dCachedDeps.items():
        oDep = Path(sDepPath)
        if not oDep.is_file() or _sHashFile(oDep) != sOldHash:
            return False
    return True


def _sHashDepsDict(dDeps):
    oHash = hashlib.sha256()
    oHash.update(json.dumps(dDeps, sort_keys=True).encode("utf-8"))
    return oHash.hexdigest()


def _vCleanupStaleObjects(oTargetObjDir, setActiveObjPaths):
    if not oTargetObjDir.is_dir():
        return
    setActiveDepPaths = {_oSafeDepPath(oPath) for oPath in setActiveObjPaths}
    for oItem in oTargetObjDir.rglob("*"):
        if not oItem.is_file():
            continue
        if oItem.suffix == ".o" and oItem.resolve() not in setActiveObjPaths:
            try:
                oItem.unlink()
            except OSError:
                pass
        elif oItem.suffix == ".d" and oItem.resolve() not in setActiveDepPaths:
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


def _tResolveBuildFormats(oToml, bHostOnly):
    """Return deduplicated list of (target_os, target_arch, out_format) tuples."""
    bUefiOut = oToml.bHasOs and (
        oToml.sOsBootloader == "uefi" or oToml.sOut.strip().lower().endswith(".efi")
    )
    if oToml.bHasOs and not oToml.tOutFormat and (bHostOnly or not oToml.bCrossCompile):
        return [("linux", oToml.sOsArch or sHostArch(), "efi" if bUefiOut else "elf")]

    bInferredShared = (
        oToml.sBuildType == "shared"
        or (oToml.sBuildType == "auto" and oToml.sOut.strip().lower().endswith((".so", ".dll")))
    )

    if bHostOnly or not oToml.tOutFormat:
        tTargets = _tResolveTargets(oToml, bHostOnly)
        if bInferredShared:
            return [
                (sOs, sArch, "dll" if sOs == "windows" else "so")
                for sOs, sArch in tTargets
            ]
        return [
            (sOs, sArch, "exe" if sOs == "windows" else "elf")
            for sOs, sArch in tTargets
        ]

    tArches = (oToml.tArch or [sHostArch()]) if oToml.bCrossCompile else [sHostArch()]
    tOsList = oToml.tOs if (oToml.bCrossCompile and oToml.tOs) else [sHostOs()]
    aResult = []
    for sFmt in oToml.tOutFormat:
        if sFmt == "elf":
            if "linux" in tOsList or not oToml.tOs:
                for sArch in tArches:
                    aResult.append(("linux", sArch, "elf"))
        elif sFmt == "exe":
            if "windows" in tOsList or not oToml.tOs:
                for sArch in tArches:
                    aResult.append(("windows", sArch, "exe"))
        elif sFmt == "so":
            if "linux" in tOsList or not oToml.tOs:
                for sArch in tArches:
                    aResult.append(("linux", sArch, "so"))
        elif sFmt == "dll":
            if "windows" in tOsList or not oToml.tOs:
                for sArch in tArches:
                    aResult.append(("windows", sArch, "dll"))
        elif sFmt == "shared":
            for sOs in tOsList:
                for sArch in tArches:
                    aResult.append((sOs, sArch, "dll" if sOs == "windows" else "so"))

    return list(dict.fromkeys(aResult)) or [
        (sHostOs(), sHostArch(), "dll" if sHostOs() == "windows" else "exe")
    ]


def _iRunCompileTask(aCmd, sMode, sTargetPrefix, oLog, bCaptureOutput):
    oLog.fDebug("compiling (%s, %s): %s", sMode, sTargetPrefix, " ".join(aCmd))
    if bCaptureOutput:
        oRes = subprocess.run(aCmd, capture_output=True, text=True)
        oLog.fPrintOutput(oRes.stdout, oRes.stderr)
        return oRes.returncode
    oRes = subprocess.run(aCmd)
    return oRes.returncode


def _aResolvePythonTool(oVenvPath, sModule, sBinName):
    """Find a working runner for a Python packaging tool (PyInstaller/Nuitka)."""
    aCandidates = []
    if oVenvPath is not None:
        oVenvPy = oGetVenvPython(oVenvPath)
        if oVenvPy.exists():
            aCandidates.append([str(oVenvPy), "-m", sModule])
    for sPyName in ("python3", "python"):
        sPy = shutil.which(sPyName)
        if sPy:
            aCandidates.append([sPy, "-m", sModule])
    sDirect = shutil.which(sBinName)
    if sDirect:
        aCandidates.append([sDirect])

    for aPrefix in aCandidates:
        try:
            oCheck = subprocess.run(
                [*aPrefix, "--version"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if oCheck.returncode == 0:
                return aPrefix
        except OSError:
            continue
    return None


def _aResolveWinePythonTool(sModule):
    """Find Windows Python + packaging tool via Wine when cross-compiling from Linux."""
    sWine = shutil.which("wine")
    if not sWine:
        return None
    for sWinPy in ("python", "py"):
        aPrefix = [sWine, sWinPy, "-m", sModule]
        try:
            oCheck = subprocess.run(
                [*aPrefix, "--version"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if oCheck.returncode == 0:
                return aPrefix
        except OSError:
            continue
    return None


def _sHashPyFiles(aPyPaths, sMode, sCompiler, tPyFlags, sOutName):
    oHash = hashlib.sha256()
    oHash.update(
        json.dumps(
            {
                "mode": sMode,
                "compiler": sCompiler,
                "flags": tPyFlags,
                "out": sOutName,
            }
        ).encode("utf-8")
    )
    oHash.update(b"\0")
    for oPath in aPyPaths:
        oHash.update(oPath.as_posix().encode("utf-8"))
        oHash.update(b"\0")
        oHash.update(_sHashFile(oPath).encode("utf-8"))
        oHash.update(b"\0")
    return oHash.hexdigest()


def aExpandBuildFiles(oWorkDir, tPatterns, oLog):
    """Expand wildcard patterns (e.g. *.c, **/*.c) in [build].files relative to workDir."""
    aResolved = []
    for sRawPattern in tPatterns:
        sPattern = sRawPattern.strip()
        if not sPattern:
            oLog.fError("empty file entry in [build].files")
            return None

        if glob.has_magic(sPattern):
            if Path(sPattern).is_absolute():
                oLog.fError("absolute wildcard path not allowed in [build].files: %s", sPattern)
                return None
            if not oWorkDir.is_dir():
                oLog.fError("workDir does not exist: %s", oWorkDir)
                return None
            aMatches = sorted(
                oItem
                for oItem in oWorkDir.glob(sPattern)
                if not oItem.is_symlink() and oItem.is_file()
            )
            if not aMatches:
                oLog.fError("wildcard pattern matched no files: %s", oWorkDir / sPattern)
                return None
            for oMatch in aMatches:
                aResolved.append(oMatch.relative_to(oWorkDir).as_posix())
        else:
            aResolved.append(sPattern)

    return list(dict.fromkeys(aResolved))


def aExpandIncludeDirs(tRawIncludes, oLog):
    """Expand optional wildcards in [build].include directories."""
    aResolved = []
    for sRaw in tRawIncludes:
        sPattern = sRaw.strip()
        if not sPattern:
            continue
        if glob.has_magic(sPattern):
            if Path(sPattern).is_absolute():
                oLog.fError("absolute wildcard path not allowed in [build].include: %s", sPattern)
                return None
            aMatches = sorted(
                oItem
                for oItem in Path(".").glob(sPattern)
                if not oItem.is_symlink() and oItem.is_dir()
            )
            if not aMatches:
                oLog.fError("include wildcard pattern matched no directories: %s", sPattern)
                return None
            aResolved.extend(aMatches)
        else:
            aResolved.append(Path(sPattern))
    return aResolved


def _fBuildPython(oToml, oObjDir, oHashesFile, oLog, sMode, bHostOnly, oVenvPath, tBuildFiles=None):
    """Build Python project into standalone ELF (Linux) and/or EXE (Windows)."""
    sOut = oToml.sOut.strip()
    if not sOut:
        oLog.fError("missing [build].out in btw.toml")
        return 1

    oWorkDir = Path(oToml.sWorkDir) if oToml.sWorkDir else Path(".")
    tSourceFiles = tBuildFiles if tBuildFiles is not None else oToml.tBuildFiles
    aPyPaths = []
    if tSourceFiles:
        for sRelFile in dict.fromkeys(tSourceFiles):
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
        if oDirect.is_file():
            aPyPaths.append(oDirect)
        elif oInWorkDir.is_file():
            aPyPaths.append(oInWorkDir)
        else:
            oLog.fError("Python entry file not found: %s", sEntry)
            return 1

    oEntryPath = aPyPaths[0]
    oOutDir = Path("release" if sMode == "release" else "build")
    oObjDir = Path(oObjDir)
    oHashesFile = Path(oHashesFile)
    oObjDir.mkdir(parents=True, exist_ok=True)
    oOutDir.mkdir(parents=True, exist_ok=True)

    tTargets = _tResolveTargets(oToml, bHostOnly)
    tAllArches = list(dict.fromkeys(sArch for _, sArch in tTargets))
    dAllHashes = _dLoadHashes(oHashesFile)

    sCompiler = oToml.sPyCompiler
    sModule = "nuitka" if sCompiler == "nuitka" else "PyInstaller"
    sBinName = "nuitka" if sCompiler == "nuitka" else "pyinstaller"
    sCurOs = sHostOs()

    for sTargetOs, sTargetArch in tTargets:
        if sTargetOs not in ("linux", "windows"):
            oLog.fError("unsupported target OS for Python build: %s", sTargetOs)
            return 1

        sTargetPrefix = f"{sTargetOs}-{sTargetArch}"
        oTargetObjDir = oObjDir / sTargetPrefix
        oTargetObjDir.mkdir(parents=True, exist_ok=True)

        sOutName = sResolveOutputName(sOut, sTargetOs, sTargetArch, tAllArches)
        oOutBinary = oOutDir / sOutName

        sCacheKey = f"py:{sTargetPrefix}:{oEntryPath.as_posix()}"
        sCombinedHash = _sHashPyFiles(aPyPaths, sMode, sCompiler, oToml.tPyFlags, sOutName)
        dCached = dAllHashes.get(sCacheKey, {})
        if (
            oOutBinary.exists()
            and isinstance(dCached, dict)
            and dCached.get("hash") == sCombinedHash
        ):
            oLog.fDebug("cached (unchanged) [%s]: %s", sTargetPrefix, oEntryPath.as_posix())
            continue

        if sTargetOs == sCurOs:
            aToolPrefix = _aResolvePythonTool(oVenvPath, sModule, sBinName)
            if aToolPrefix is None:
                oLog.fError(
                    "%s not found (install with 'btw --install-pip %s')",
                    sBinName,
                    sBinName,
                )
                return 1
        elif sTargetOs == "windows" and sCurOs == "linux":
            aToolPrefix = _aResolveWinePythonTool(sModule)
            if aToolPrefix is None:
                oLog.fError(
                    "cannot cross-compile Python to windows on linux without wine + Windows Python (%s); run on Windows or set os = [\"linux\"]",
                    sBinName,
                )
                return 1
        else:
            oLog.fError(
                "cannot cross-compile Python to %s from %s",
                sTargetOs,
                sCurOs,
            )
            return 1

        oPyWorkDir = oTargetObjDir / "pybuild"
        oPyWorkDir.mkdir(parents=True, exist_ok=True)

        if sCompiler == "nuitka":
            aCmd = [
                *aToolPrefix,
                "--onefile",
                f"--output-dir={oOutDir}",
                f"--output-filename={sOutName}",
                "--remove-output",
                *oToml.tPyFlags,
                str(oEntryPath),
            ]
        else:
            sNameArg = (
                sOutName[:-4]
                if sTargetOs == "windows" and sOutName.lower().endswith(".exe")
                else sOutName
            )
            aCmd = [
                *aToolPrefix,
                "--onefile",
                "--noconfirm",
                "--clean",
                "--name",
                sNameArg,
                "--distpath",
                str(oOutDir),
                "--workpath",
                str(oPyWorkDir),
                "--specpath",
                str(oPyWorkDir),
            ]
            if oEntryPath.parent != Path(".") and oEntryPath.parent.is_dir():
                aCmd.extend(["--paths", str(oEntryPath.parent)])
            if oWorkDir != Path(".") and oWorkDir.is_dir():
                aCmd.extend(["--paths", str(oWorkDir)])
            if sMode == "release" and sTargetOs == "linux" and shutil.which("strip"):
                aCmd.append("--strip")
            aCmd.extend([*oToml.tPyFlags, str(oEntryPath)])

        oLog.fDebug("compiling python (%s, %s): %s", sMode, sTargetPrefix, " ".join(aCmd))
        oRes = subprocess.run(aCmd)
        if oRes.returncode != 0:
            dAllHashes.pop(sCacheKey, None)
            _vSaveHashes(oHashesFile, dAllHashes)
            return oRes.returncode

        dAllHashes[sCacheKey] = {"hash": sCombinedHash}
        _vSaveHashes(oHashesFile, dAllHashes)

    return 0


def sComputeArtifactCacheKey(sTargetPrefix, sMode, sSrcKey, sSrcHash, sDepsHash, sFlagsHash):
    """Compute a deterministic cache key for a compiled object artifact."""
    oHash = hashlib.sha256()
    oHash.update(
        json.dumps(
            {
                "target": sTargetPrefix,
                "mode": sMode,
                "src": sSrcKey,
                "hash": sSrcHash,
                "deps": sDepsHash,
                "flags": sFlagsHash,
            },
            sort_keys=True,
        ).encode("utf-8")
    )
    return oHash.hexdigest()


def fBuild(oToml, oObjDir, oHashesFile, oLog, sMode="build", bHostOnly=False, oVenvPath=None, oCacheDir=None):
    """Compile C/ASM or Python sources incrementally into .btw/oFiles and link to build/ or release/."""
    if not oToml.bLoad():
        oLog.fError("toml loading failed")
        return 1

    oWorkDir = Path(oToml.sWorkDir) if oToml.sWorkDir else Path(".")
    tExpandedFiles = aExpandBuildFiles(oWorkDir, oToml.tBuildFiles, oLog) if oToml.tBuildFiles else []
    if tExpandedFiles is None:
        return 1

    aExts = {Path(sItem).suffix.lower() for sItem in tExpandedFiles}
    if ".py" in aExts:
        if len(aExts) > 1:
            oLog.fError("cannot mix .py with .c/.asm in [build].files")
            return 1
        return _fBuildPython(oToml, oObjDir, oHashesFile, oLog, sMode, bHostOnly, oVenvPath, tBuildFiles=tExpandedFiles)

    if not tExpandedFiles and oToml.bUsePy and not oToml.bUseC and not oToml.bUseAsm:
        return _fBuildPython(oToml, oObjDir, oHashesFile, oLog, sMode, bHostOnly, oVenvPath, tBuildFiles=tExpandedFiles)

    if not tExpandedFiles:
        oLog.fError("no files defined in [build].files")
        return 1

    sOut = oToml.sOut.strip()
    if not sOut:
        oLog.fError("missing [build].out in btw.toml")
        return 1

    oOutDir = Path("release" if sMode == "release" else "build")
    tIncludeDirs = aExpandIncludeDirs(oToml.tInclude, oLog)
    if tIncludeDirs is None:
        return 1

    oObjDir = Path(oObjDir)
    oCacheDir = Path(oCacheDir) if oCacheDir is not None else (oObjDir.parent / "cache")
    oHashesFile = Path(oHashesFile)
    oObjDir.mkdir(parents=True, exist_ok=True)
    oOutDir.mkdir(parents=True, exist_ok=True)

    tTargets = _tResolveBuildFormats(oToml, bHostOnly)
    tAllArches = list(dict.fromkeys(sArch for _, sArch, _ in tTargets))

    sLinkerScript = oToml.sLinkerScript or oToml.sOsLinkerScript
    if oToml.bHasOs and not sLinkerScript and "-T" not in oToml.tLdFlags and Path("linker.ld").is_file():
        sLinkerScript = "linker.ld"

    bUefiTarget = oToml.bHasOs and (
        oToml.sOsBootloader == "uefi" or sOut.lower().endswith(".efi")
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
    dAllHashes = _dLoadHashes(oHashesFile)
    tUniqueFiles = tExpandedFiles

    for sTargetOs, sTargetArch, sOutFormat in tTargets:
        bFreestanding = oToml.bHasOs and oToml.bOsFreestanding
        dToolchain = _dGetToolchain(
            sTargetOs,
            sTargetArch,
            sMode,
            sOutFormat,
            bOsFreestanding=bFreestanding,
            bOsDisableSimd=oToml.bOsDisableSimd if oToml.bHasOs else True,
            sOsCodeModel=oToml.sOsCodeModel if oToml.bHasOs else "",
            bUefiTarget=bUefiTarget,
        )
        if dToolchain is None:
            oLog.fError("unsupported target: %s/%s", sTargetOs, sTargetArch)
            return 1

        bShared = sOutFormat in ("so", "dll")
        sTargetPrefix = f"{sTargetOs}-{sTargetArch}{'-shared' if bShared else ''}"
        oTargetObjDir = oObjDir / sTargetPrefix
        oTargetObjDir.mkdir(parents=True, exist_ok=True)

        sOutName = sResolveOutputName(sOut, sTargetOs, sTargetArch, tAllArches, sFormat=sOutFormat)
        oOutBinary = oOutDir / sOutName

        # Check if OS raw boot-sector / flat asm binary mode applies
        bDirectFlatBin = False
        if (
            oToml.bHasOs
            and (oToml.sOsBootloader == "raw" or sOutName.lower().endswith(".bin"))
            and len(tUniqueFiles) == 1
            and Path(tUniqueFiles[0]).suffix.lower() == ".asm"
        ):
            sPeekAsm = (oWorkDir / tUniqueFiles[0]).read_text(encoding="utf-8", errors="replace")
            if re.search(r"^\s*(?:org\b|bits\s+(?:16|32)\b|\[bits\s+(?:16|32)\])", sPeekAsm, re.IGNORECASE | re.MULTILINE):
                bDirectFlatBin = True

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
                oLog.fError("source file not found: %s", oSrcPath)
                return 1

            oObjPath = _oSafeObjPath(oTargetObjDir, sRelFile)
            oDepPath = _oSafeDepPath(oObjPath)
            oObjPath.parent.mkdir(parents=True, exist_ok=True)
            aObjFiles.append(str(oObjPath))
            setActiveObjPaths.add(oObjPath.resolve())

            sSrcKey = f"{sTargetPrefix}:{oSrcPath.as_posix()}"
            sSrcHash = _sHashFile(oSrcPath)
            dCached = dAllHashes.get(sSrcKey, {})
            bHasValidDeps = (
                isinstance(dCached, dict)
                and _bDepsUpToDate(dCached.get("deps"))
            )
            bOutExists = oOutBinary.exists() if bDirectFlatBin else oObjPath.exists()
            bUpToDate = (
                bOutExists
                and (bDirectFlatBin or oDepPath.exists())
                and bHasValidDeps
                and dCached.get("hash") == sSrcHash
                and dCached.get("mode") == sMode
                and dCached.get("flags_hash") == sFlagsHash
            )

            if bUpToDate:
                oLog.fDebug("cached (unchanged) [%s]: %s", sTargetPrefix, oSrcPath.as_posix())
                dTargetNewHashes[sSrcKey] = dCached
                continue

            # Check content-addressable cache in .btw/cache/ if deps are known and unchanged
            sKnownDepsHash = None
            dKnownDeps = None
            if bHasValidDeps and dCached.get("hash") == sSrcHash:
                dKnownDeps = dCached["deps"]
                sKnownDepsHash = dCached.get("deps_hash") or _sHashDepsDict(dKnownDeps)
            elif oDepPath.is_file():
                dKnownDeps = _dCollectFileDeps(oDepPath, oSrcPath)
                sKnownDepsHash = _sHashDepsDict(dKnownDeps)

            if sKnownDepsHash is not None:
                sArtifactKey = sComputeArtifactCacheKey(
                    sTargetPrefix,
                    sMode,
                    sSrcKey,
                    sSrcHash,
                    sKnownDepsHash,
                    sFlagsHash,
                )
                oCachedObj = oCacheDir / f"{sArtifactKey}.o"
                oCachedDep = oCacheDir / f"{sArtifactKey}.d"
                if oCachedObj.is_file() and oCachedDep.is_file():
                    shutil.copy2(oCachedObj, oObjPath)
                    shutil.copy2(oCachedDep, oDepPath)
                    oLog.fDebug("restored from cache [%s]: %s", sTargetPrefix, oSrcPath.as_posix())
                    bAnyRecompiled = True
                    dTargetNewHashes[sSrcKey] = {
                        "hash": sSrcHash,
                        "mode": sMode,
                        "flags_hash": sFlagsHash,
                        "deps": dKnownDeps,
                        "deps_hash": sKnownDepsHash,
                    }
                    continue

            sExt = oSrcPath.suffix.lower()
            if sExt == ".c":
                sGcc = dToolchain["gcc"]
                if shutil.which(sGcc) is None:
                    oLog.fError("%s not found in PATH", sGcc)
                    return 1
                aCmd = [
                    sGcc,
                    "-c",
                    *dToolchain["c_flags"],
                    *oToml.tCFlags,
                    "-MMD",
                    "-MP",
                    "-MF",
                    str(oDepPath),
                ]
                for oIncludeDir in tIncludeDirs:
                    if oIncludeDir.is_dir():
                        aCmd.extend(["-I", str(oIncludeDir)])
                aCmd.extend([str(oSrcPath), "-o", str(oObjPath)])
            elif sExt == ".asm":
                if shutil.which("nasm") is None:
                    oLog.fError("nasm not found in PATH (install nasm)")
                    return 1
                if bDirectFlatBin:
                    aCmd = ["nasm", "-f", "bin", "-MD", str(oDepPath)]
                    for oIncludeDir in tIncludeDirs:
                        if oIncludeDir.is_dir():
                            aCmd.extend(["-I", str(oIncludeDir).rstrip("/") + "/"])
                    aCmd.extend([str(oSrcPath), "-o", str(oOutBinary)])
                else:
                    aCmd = [
                        "nasm",
                        "-f",
                        dToolchain["nasm_fmt"],
                        *dToolchain["nasm_flags"],
                        "-MD",
                        str(oDepPath),
                    ]
                    for oIncludeDir in tIncludeDirs:
                        if oIncludeDir.is_dir():
                            sIncDir = str(oIncludeDir).rstrip("/") + "/"
                            aCmd.extend(["-I", sIncDir])
                    aCmd.extend([str(oSrcPath), "-o", str(oObjPath)])
            else:
                oLog.fError("unsupported source extension: %s", oSrcPath)
                return 1

            aCompileTasks.append((sSrcKey, sSrcHash, oSrcPath, oObjPath, oDepPath, aCmd))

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
                        ): (sSrcKey, sSrcHash, oSrcPath, oObjPath, oDepPath)
                        for sSrcKey, sSrcHash, oSrcPath, oObjPath, oDepPath, aCmd in aCompileTasks
                    }
                    for oFuture in as_completed(dFutures):
                        sSrcKey, sSrcHash, oSrcPath, oObjPath, oDepPath = dFutures[oFuture]
                        iRet = oFuture.result()
                        if iRet != 0:
                            dAllHashes.pop(sSrcKey, None)
                            if iFirstFailure == 0:
                                iFirstFailure = iRet
                        else:
                            bAnyRecompiled = True
                            dFileDeps = _dCollectFileDeps(oDepPath, oSrcPath)
                            sDepsHash = _sHashDepsDict(dFileDeps)
                            if oCacheDir.is_dir() and oObjPath.is_file():
                                sArtifactKey = sComputeArtifactCacheKey(
                                    sTargetPrefix,
                                    sMode,
                                    sSrcKey,
                                    sSrcHash,
                                    sDepsHash,
                                    sFlagsHash,
                                )
                                shutil.copy2(oObjPath, oCacheDir / f"{sArtifactKey}.o")
                                if oDepPath.is_file():
                                    shutil.copy2(oDepPath, oCacheDir / f"{sArtifactKey}.d")
                            dTargetNewHashes[sSrcKey] = {
                                "hash": sSrcHash,
                                "mode": sMode,
                                "flags_hash": sFlagsHash,
                                "deps": dFileDeps,
                                "deps_hash": sDepsHash,
                            }

                if iFirstFailure != 0:
                    dAllHashes.update(dTargetNewHashes)
                    _vSaveHashes(oHashesFile, dAllHashes)
                    return iFirstFailure
            else:
                for sSrcKey, sSrcHash, oSrcPath, oObjPath, oDepPath, aCmd in aCompileTasks:
                    iRet = _iRunCompileTask(aCmd, sMode, sTargetPrefix, oLog, False)
                    if iRet != 0:
                        dAllHashes.pop(sSrcKey, None)
                        dAllHashes.update(dTargetNewHashes)
                        _vSaveHashes(oHashesFile, dAllHashes)
                        return iRet
                    bAnyRecompiled = True
                    dFileDeps = _dCollectFileDeps(oDepPath, oSrcPath)
                    sDepsHash = _sHashDepsDict(dFileDeps)
                    if oCacheDir.is_dir() and oObjPath.is_file():
                        sArtifactKey = sComputeArtifactCacheKey(
                            sTargetPrefix,
                            sMode,
                            sSrcKey,
                            sSrcHash,
                            sDepsHash,
                            sFlagsHash,
                        )
                        shutil.copy2(oObjPath, oCacheDir / f"{sArtifactKey}.o")
                        if oDepPath.is_file():
                            shutil.copy2(oDepPath, oCacheDir / f"{sArtifactKey}.d")
                    dTargetNewHashes[sSrcKey] = {
                        "hash": sSrcHash,
                        "mode": sMode,
                        "flags_hash": sFlagsHash,
                        "deps": dFileDeps,
                        "deps_hash": sDepsHash,
                    }

        if not bDirectFlatBin:
            _vCleanupStaleObjects(oTargetObjDir, setActiveObjPaths)

        for sOldKey in aPrefixOldKeys:
            dAllHashes.pop(sOldKey, None)
        dAllHashes.update(dTargetNewHashes)
        _vSaveHashes(oHashesFile, dAllHashes)

        if bDirectFlatBin:
            continue

        bNeedLink = (
            bAnyRecompiled
            or not oOutBinary.exists()
            or set(aPrefixOldKeys) != set(dTargetNewHashes.keys())
        )
        if bNeedLink:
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

            aEffectiveLdFlags = list(oToml.tLdFlags)
            if sLinkerScript and "-T" not in aEffectiveLdFlags:
                aEffectiveLdFlags = ["-T", sLinkerScript, *aEffectiveLdFlags]

            bHasWlFlag = any(sFlag.startswith("-Wl,") for sFlag in aEffectiveLdFlags)
            bUseLdDirect = (
                not dToolchain.get("is_uefi", False)
                and not bHasWlFlag
                and (
                    "-nostdlib" in aEffectiveLdFlags
                    or (oToml.bHasOs and oToml.bOsFreestanding)
                    or sOutName.lower().endswith(".bin")
                )
            )

            if bUseLdDirect:
                if shutil.which("ld") is None:
                    oLog.fError("ld not found in PATH for linking")
                    return 1
                aExtraLd = []
                if oToml.bHasOs and sTargetArch == "x86_64" and "-z" not in aEffectiveLdFlags:
                    aExtraLd.extend(["-z", "max-page-size=0x1000"])
                if oToml.bHasOs and sOutName.lower().endswith(".bin") and "--oformat" not in aEffectiveLdFlags:
                    aExtraLd.extend(["--oformat", "binary"])
                aLinkCmd = [
                    "ld",
                    "-m",
                    dToolchain["ld_emul"],
                    *aEffectiveLdFlags,
                    *aExtraLd,
                    *aLinkInputs,
                    "-o",
                    str(oOutBinary),
                ]
            else:
                sLinker = dToolchain["gcc"]
                if shutil.which(sLinker) is None:
                    oLog.fError("%s not found in PATH for linking", sLinker)
                    return 1
                aBaseLinkFlags = list(dToolchain["link_flags"])
                if dToolchain.get("is_uefi", False) and "-e" in aEffectiveLdFlags:
                    aBaseLinkFlags = [sF for sF in aBaseLinkFlags if sF not in ("-e", "efi_main")]
                aLinkCmd = [
                    sLinker,
                    *aBaseLinkFlags,
                    *aLinkInputs,
                    *aEffectiveLdFlags,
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
