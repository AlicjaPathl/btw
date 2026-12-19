import os
import shutil
import subprocess
import sys
import threading
import tomllib
from pathlib import Path
from btwSrc.toml_parse import BtwToml


def bIsEncryptedToml(oTomlPath):
    try:
        with open(oTomlPath, "rb") as fFile:
            return fFile.read(8) == b"BTWCRYPT"
    except OSError:
        return False


def aSplitCsv(sText):
    return [sItem.strip() for sItem in sText.split(",") if sItem.strip()]


class BtwGuiController:
    """Platform-independent controller backing btwLinuxGui and btwWindowsGui."""

    def __init__(self):
        self.oLock = threading.Lock()
        self.oActiveProc = None

    def sResolveRunnerCmd(self, aArgs):
        """Return command list to invoke BTW CLI in a subprocess."""
        if getattr(sys, "frozen", False):
            return [sys.executable, "--cli", *aArgs]

        oRepoRoot = Path(__file__).resolve().parent.parent
        oBtwPy = oRepoRoot / "btw.py"
        if oBtwPy.is_file():
            return [sys.executable, str(oBtwPy), *aArgs]

        for sBin in ("btw", "btw.exe"):
            sFound = shutil.which(sBin)
            if sFound:
                return [sFound, *aArgs]

        return [sys.executable, "--cli", *aArgs]

    def dInspectProject(self, sProjectDir):
        """Inspect .btw/btw.toml in sProjectDir and return a structured summary dict."""
        oRoot = Path(sProjectDir)
        oBtwDir = oRoot / ".btw"
        oTomlPath = oBtwDir / "btw.toml"
        dInfo = {
            "root": str(oRoot.resolve()) if oRoot.exists() else str(oRoot),
            "exists": oRoot.is_dir(),
            "initialized": oBtwDir.is_dir() and oTomlPath.is_file(),
            "encrypted": False,
            "valid": False,
            "name": "-",
            "version": "-",
            "langs": [],
            "debug": False,
            "run": "",
            "file": "",
            "execute": "",
            "flags": [],
            "workDir": "src/",
            "files": [],
            "include": [],
            "out": "a.out",
            "crossCompile": False,
            "os": [],
            "arch": [],
            "jobsParallel": False,
            "jobsCount": 1,
            "hasOs": False,
            "osName": "",
            "osArch": "x86_64",
            "osBootloader": "limine",
            "raw_toml": "",
        }

        if not oTomlPath.is_file():
            return dInfo

        if bIsEncryptedToml(oTomlPath):
            dInfo["encrypted"] = True
            return dInfo

        try:
            sRaw = oTomlPath.read_text(encoding="utf-8")
        except OSError:
            return dInfo

        dInfo["raw_toml"] = sRaw
        oToml = BtwToml(str(oTomlPath))
        if not oToml.bLoad():
            return dInfo

        dInfo.update({
            "valid": True,
            "name": oToml.sName,
            "version": oToml.sVersion,
            "langs": list(oToml.tLang),
            "debug": oToml.bDebug,
            "run": oToml.sRun,
            "file": oToml.sFile,
            "execute": oToml.sExecute,
            "flags": list(oToml.tFlags),
            "workDir": oToml.sWorkDir,
            "files": list(oToml.tBuildFiles),
            "include": list(oToml.tInclude),
            "out": oToml.sOut,
            "crossCompile": oToml.bCrossCompile,
            "os": list(oToml.tOs),
            "arch": list(oToml.tArch),
            "jobsParallel": oToml.bJobsParallel,
            "jobsCount": oToml.iJobsCount,
            "hasOs": oToml.bHasOs,
            "osName": oToml.sOsName,
            "osArch": oToml.sOsArch,
            "osBootloader": oToml.sOsBootloader,
        })
        return dInfo

    def tSaveRawToml(self, sProjectDir, sTomlText):
        """Validate TOML syntax + BTW schema and write .btw/btw.toml."""
        oRoot = Path(sProjectDir)
        if not oRoot.is_dir():
            return False, f"Project directory does not exist: {oRoot}"

        try:
            dParsed = tomllib.loads(sTomlText)
        except tomllib.TOMLDecodeError as oErr:
            return False, f"TOML syntax error: {oErr}"

        oTomlPath = oRoot / ".btw" / "btw.toml"
        oTester = BtwToml(str(oTomlPath))
        if not oTester.bLoadFromDict(dParsed):
            return False, "Invalid BTW configuration schema in btw.toml"

        try:
            oTomlPath.parent.mkdir(parents=True, exist_ok=True)
            sClean = sTomlText if sTomlText.endswith("\n") else sTomlText + "\n"
            oTomlPath.write_text(sClean, encoding="utf-8")
        except OSError as oErr:
            return False, f"Failed writing btw.toml: {oErr}"

        return True, "Saved .btw/btw.toml"

    def sBuildTomlFromFields(self, dFields, sExistingRaw=""):
        """Build a clean btw.toml string from Quick Config form fields, preserving optional sections."""
        aExtraSections = []
        if sExistingRaw.strip():
            try:
                dOld = tomllib.loads(sExistingRaw)
            except tomllib.TOMLDecodeError:
                dOld = {}
            for sSection in ("crypt", "os", "service"):
                if sSection in dOld and isinstance(dOld[sSection], dict):
                    aExtraSections.append(self._sSerializeTable(sSection, dOld[sSection]))

        def _sTomlList(aItems):
            return "[" + ", ".join('"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"' for s in aItems) + "]"

        def _sTomlStr(sVal):
            return '"' + sVal.replace("\\", "\\\\").replace('"', '\\"') + '"'

        sName = _sTomlStr(dFields.get("name", "name"))
        sLangs = _sTomlList(dFields.get("langs", []))
        sVersion = _sTomlStr(dFields.get("version", "0.0.4"))
        sDebug = "true" if dFields.get("debug", False) else "false"

        sRun = _sTomlStr(dFields.get("run", ""))
        sFile = _sTomlStr(dFields.get("file", ""))
        sExecute = _sTomlStr(dFields.get("execute", ""))
        sFlags = _sTomlList(dFields.get("flags", []))

        sWorkDir = _sTomlStr(dFields.get("workDir", "src/"))
        sFiles = _sTomlList(dFields.get("files", []))
        aInc = dFields.get("include", [])
        if len(aInc) == 1:
            sInclude = _sTomlStr(aInc[0])
        elif not aInc:
            sInclude = '""'
        else:
            sInclude = _sTomlList(aInc)
        sOut = _sTomlStr(dFields.get("out", "a.out"))
        sCross = "true" if dFields.get("crossCompile", False) else "false"
        sArch = _sTomlList(dFields.get("arch", ["x86_64"]))
        sOs = _sTomlList(dFields.get("os", ["linux"]))

        sJobsPar = "true" if dFields.get("jobsParallel", True) else "false"
        iJobsCnt = max(0, int(dFields.get("jobsCount", 0)))

        aBlocks = [
            f"""[projekt]
name = {sName}
lang = {sLangs}
version = {sVersion}
debug = {sDebug}

[runtime]
run = {sRun}
file = {sFile}
execute = {sExecute}
flags = {sFlags}

[build]
workDir = {sWorkDir}
files = {sFiles}
include = {sInclude}
out = {sOut}
crossCompile = {sCross}
arch = {sArch}
os = {sOs}

[jobs]
parallel = {sJobsPar}
count = {iJobsCnt}
""".rstrip()
        ]
        aBlocks.extend(aExtraSections)
        return "\n\n".join(aBlocks) + "\n"

    def _sSerializeTable(self, sHeader, dTable):
        aLines = [f"[{sHeader}]"]
        aSubTables = []
        for sKey, vVal in dTable.items():
            if isinstance(vVal, dict):
                aSubTables.append((f"{sHeader}.{sKey}", vVal))
            else:
                aLines.append(f"{sKey} = {self._sTomlValue(vVal)}")
        aOut = ["\n".join(aLines)]
        for sSubHeader, dSub in aSubTables:
            aOut.append(self._sSerializeTable(sSubHeader, dSub))
        return "\n\n".join(aOut)

    def _sTomlValue(self, vVal):
        if isinstance(vVal, bool):
            return "true" if vVal else "false"
        if isinstance(vVal, int):
            return str(vVal)
        if isinstance(vVal, str):
            return '"' + vVal.replace("\\", "\\\\").replace('"', '\\"') + '"'
        if isinstance(vVal, list):
            return "[" + ", ".join(self._sTomlValue(v) for v in vVal) + "]"
        return '""'

    def bIsRunning(self):
        with self.oLock:
            return self.oActiveProc is not None and self.oActiveProc.poll() is None

    def bStopActive(self):
        """Terminate currently running subprocess, if any."""
        with self.oLock:
            oProc = self.oActiveProc
        if oProc is None or oProc.poll() is not None:
            return False
        try:
            oProc.terminate()
            return True
        except OSError:
            return False

    def bRunCommandAsync(self, sProjectDir, aArgs, fnOnOutput, fnOnDone, dExtraEnv=None):
        """Run a BTW command in a background thread and stream output line by line."""
        oRoot = Path(sProjectDir)
        if not oRoot.is_dir():
            fnOnOutput(f"[error]: Directory does not exist: {oRoot}\n")
            fnOnDone(1)
            return False

        if self.bIsRunning():
            fnOnOutput("[error]: Another command is already running (press Stop first)\n")
            return False

        aCmd = self.sResolveRunnerCmd(aArgs)
        dEnv = os.environ.copy()
        dEnv["PYTHONUNBUFFERED"] = "1"
        if dExtraEnv:
            dEnv.update(dExtraEnv)

        def _vWorker():
            iExitCode = 1
            try:
                fnOnOutput(f"$ btw {' '.join(aArgs)}\n")
                oProc = subprocess.Popen(
                    aCmd,
                    cwd=str(oRoot),
                    env=dEnv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    errors="replace",
                    bufsize=1,
                )
                with self.oLock:
                    self.oActiveProc = oProc

                if oProc.stdout is not None:
                    try:
                        for sLine in oProc.stdout:
                            fnOnOutput(sLine)
                    finally:
                        oProc.stdout.close()
                iExitCode = oProc.wait()
            except OSError as oErr:
                fnOnOutput(f"[error]: Failed to start process: {oErr}\n")
                iExitCode = 1
            finally:
                with self.oLock:
                    self.oActiveProc = None
                fnOnDone(iExitCode)

        oThread = threading.Thread(target=_vWorker, daemon=True)
        oThread.start()
        return True


def iLaunchGuiApp(sPlatformHint, sInitialDir=None, bHeadlessCheck=False):
    """Launch either btwLinuxGui (GTK3 preferred) or btwWindowsGui (Tkinter preferred)."""
    oController = BtwGuiController()
    sStartDir = str(Path(sInitialDir).resolve()) if sInitialDir else os.getcwd()

    if sPlatformHint == "linux":
        aBackends = ("gtk", "tk")
        sAppTitle = "btwLinuxGui"
    else:
        aBackends = ("tk", "gtk")
        sAppTitle = "btwWindowsGui"

    oLastErr = None
    for sBackend in aBackends:
        if sBackend == "gtk":
            try:
                from btwSrc.gui_gtk import bGtkAvailable, iRunGtkGui
                if not bGtkAvailable():
                    continue
                if bHeadlessCheck:
                    return 0
                return iRunGtkGui(oController, sStartDir, sAppTitle)
            except Exception as oErr:
                oLastErr = oErr
                continue
        else:
            try:
                from btwSrc.gui_tk import bTkAvailable, iRunTkGui
                if not bTkAvailable():
                    continue
                if bHeadlessCheck:
                    return 0
                return iRunTkGui(oController, sStartDir, sAppTitle)
            except Exception as oErr:
                oLastErr = oErr
                continue

    print(
        f"[error]: No GUI toolkit available for {sAppTitle} (install python3-tk or python3-gi/gtk3): {oLastErr}",
        file=sys.stderr,
    )
    return 1
