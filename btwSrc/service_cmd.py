import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from btwSrc.venv_utils import oGetVenvPython

DEFAULT_SYSTEMD_DIR = "/etc/systemd/system"
_VALID_SERVICE_NAME_RE = re.compile(r"^[A-Za-z0-9_.@-]+$")
_VALID_USER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*\$?$")
_VALID_RESTART_POLICIES = {
    "no",
    "always",
    "on-success",
    "on-failure",
    "on-abnormal",
    "on-abort",
    "on-watchdog",
}


def _bIsLinuxHost(oLog):
    if os.name == "nt" or platform.system().lower() != "linux":
        oLog.fError(
            "systemd service management is only supported on Linux (current OS: %s)",
            platform.system() or os.name,
        )
        return False
    return True


def _sSanitizeUnitText(sText):
    return sText.replace("\r", " ").replace("\n", " ").strip()


def _sNormalizeServiceName(sRawName, oLog):
    sClean = sRawName.strip()
    if sClean.endswith(".service"):
        sClean = sClean[:-8]
    if not sClean or sClean in (".", "..") or "/" in sClean or "\\" in sClean:
        oLog.fError("invalid service name: %s", sRawName)
        return None
    if not _VALID_SERVICE_NAME_RE.match(sClean):
        oLog.fError("invalid service name (allowed A-Z, 0-9, _, ., @, -): %s", sRawName)
        return None
    return sClean


def _sQuoteSystemdArg(sArg):
    """Quote an argument safely for systemd ExecStart."""
    if not sArg:
        return '""'
    if re.fullmatch(r"[A-Za-z0-9_./:@=+-]+", sArg):
        return sArg
    sEscaped = sArg.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'"{sEscaped}"'


def _aBuildPrivilegedCmd(aCmd):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return list(aCmd)
    if shutil.which("sudo") is not None:
        return ["sudo", *aCmd]
    return list(aCmd)


def _iRunSystemctl(aArgs, oLog, bNeedRoot=True):
    if shutil.which("systemctl") is None:
        oLog.fError("systemctl not found in PATH (systemd is required)")
        return 1
    aBase = ["systemctl", *aArgs]
    aCmd = _aBuildPrivilegedCmd(aBase) if bNeedRoot else aBase
    oLog.fDebug("running: %s", " ".join(aCmd))
    oRes = subprocess.run(aCmd)
    return oRes.returncode


def _oResolveProgramTarget(sEntry, oCwd, oLog):
    """Resolve target program path (absolute, relative to cwd, build/, or PATH)."""
    oEntry = Path(sEntry)
    if oEntry.is_absolute():
        oAbs = Path(os.path.abspath(str(oEntry)))
        if oAbs.is_file():
            return oAbs
        oLog.fError("program not found: %s", oAbs)
        return None

    oInCwd = Path(os.path.abspath(str(oCwd / oEntry)))
    if oInCwd.is_file():
        return oInCwd

    oInBuild = Path(os.path.abspath(str(oCwd / "build" / oEntry)))
    if oInBuild.is_file():
        return oInBuild

    sInPath = shutil.which(sEntry)
    if sInPath:
        return Path(os.path.abspath(sInPath))

    oLog.fError("program not found: %s (checked %s and build/)", sEntry, oInCwd)
    return None


def _sResolvePythonInterpreter(oCwd, oVenvPath):
    """Find project venv Python (without dereferencing venv symlink) or system python3."""
    aVenvCandidates = []
    if oVenvPath is not None:
        aVenvCandidates.append(oGetVenvPython(oVenvPath))
    aVenvCandidates.extend([
        oCwd / ".btw" / "venv" / "bin" / "python",
        oCwd / ".btw" / "venv" / "bin" / "python3",
        oCwd / ".venv" / "bin" / "python",
        oCwd / ".venv" / "bin" / "python3",
    ])
    for oCand in aVenvCandidates:
        if oCand.exists():
            # Preserve the venv path so Python loads pyvenv.cfg instead of dereferencing to /usr/bin/python3
            return os.path.abspath(str(oCand))

    sSysPy = shutil.which("python3") or sys.executable
    return os.path.abspath(sSysPy)


def _tDetectExecAndWorkDir(sProgramSpec, oToml, oVenvPath, oLog):
    """Detect runtime, ExecStart command list, default service name, and WorkingDirectory."""
    try:
        aParts = shlex.split(sProgramSpec)
    except ValueError as oErr:
        oLog.fError("invalid command syntax: %s", oErr)
        return None
    if not aParts:
        oLog.fError("empty program command")
        return None

    oCwd = Path(os.path.abspath(os.getcwd()))
    sEntry = aParts[0]
    aExtraArgs = aParts[1:]

    oTarget = _oResolveProgramTarget(sEntry, oCwd, oLog)
    if oTarget is None:
        return None

    sExt = oTarget.suffix.lower()
    if sExt == ".py":
        sPython = _sResolvePythonInterpreter(oCwd, oVenvPath)
        aExec = [sPython, str(oTarget), *aExtraArgs]
        oLog.fDebug("detected Python runtime: %s", sPython)
    elif sExt in (".sh", ".bash") and not os.access(oTarget, os.X_OK):
        sShell = shutil.which("bash") or "/bin/sh"
        aExec = [sShell, str(oTarget), *aExtraArgs]
        oLog.fDebug("detected shell runtime: %s", sShell)
    else:
        if not os.access(oTarget, os.X_OK):
            oLog.fError("program is not executable: %s (run chmod +x or build first)", oTarget)
            return None
        aExec = [str(oTarget), *aExtraArgs]
        oLog.fDebug("detected native executable: %s", oTarget)

    if oToml is not None and oToml.bHasService and oToml.sServiceWorkingDir:
        oWorkDir = Path(oToml.sServiceWorkingDir)
        if not oWorkDir.is_absolute():
            oWorkDir = oCwd / oWorkDir
        sWorkDir = os.path.abspath(str(oWorkDir))
    else:
        sWorkDir = str(oCwd)

    sDefaultName = oTarget.stem or oTarget.name
    return aExec, sWorkDir, sDefaultName


def sGenerateSystemdUnit(
    sServiceName,
    aExecCmd,
    sWorkingDir,
    sUser="",
    sRestart="always",
    sDescription="",
    tEnvVars=None,
):
    """Render a hardened, valid systemd unit file string."""
    sSafeDesc = _sSanitizeUnitText(sDescription) or f"BTW managed service ({sServiceName})"
    sExecLine = " ".join(_sQuoteSystemdArg(sArg) for sArg in aExecCmd)

    aUnitLines = [
        "[Unit]",
        f"Description={sSafeDesc}",
        "After=network.target",
        "",
        "[Service]",
        "Type=simple",
        f"WorkingDirectory={_sQuoteSystemdArg(sWorkingDir)}",
        f"ExecStart={sExecLine}",
        f"Restart={sRestart}",
    ]
    if sRestart != "no":
        aUnitLines.append("RestartSec=3")

    if sUser:
        aUnitLines.append(f"User={sUser}")

    for sEnvEntry in (tEnvVars or []):
        sCleanEnv = _sSanitizeUnitText(sEnvEntry)
        if sCleanEnv:
            aUnitLines.append(f"Environment={_sQuoteSystemdArg(sCleanEnv)}")

    aUnitLines.extend([
        "StandardOutput=journal",
        "StandardError=journal",
        f"SyslogIdentifier={sServiceName}",
        "",
        "[Install]",
        "WantedBy=multi-user.target",
        "",
    ])
    return "\n".join(aUnitLines)


def _iInstallUnitFile(sUnitText, oDestPath, oLog):
    oParent = oDestPath.parent
    if oParent.is_dir() and os.access(oParent, os.W_OK):
        try:
            oTmp = tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=oParent,
                prefix=".btw_unit_",
                delete=False,
            )
            oTmpPath = Path(oTmp.name)
            try:
                oTmp.write(sUnitText)
                oTmp.flush()
            finally:
                oTmp.close()
            oTmpPath.chmod(0o644)
            os.replace(oTmpPath, oDestPath)
            oLog.fDebug("installed systemd unit: %s", oDestPath)
            return 0
        except OSError as oErr:
            oLog.fError("failed writing systemd unit %s: %s", oDestPath, oErr)
            return 1

    if shutil.which("sudo") is None:
        oLog.fError("cannot write to %s and sudo is not available", oParent)
        return 1

    oTmp = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix="btw_service_",
        suffix=".service",
        delete=False,
    )
    oTmpPath = Path(oTmp.name)
    try:
        oTmp.write(sUnitText)
        oTmp.flush()
    finally:
        oTmp.close()

    try:
        aCmd = ["sudo", "install", "-m", "644", str(oTmpPath), str(oDestPath)]
        oLog.fDebug("installing systemd unit with sudo: %s", " ".join(aCmd))
        oRes = subprocess.run(aCmd)
        return oRes.returncode
    finally:
        if oTmpPath.exists():
            try:
                oTmpPath.unlink()
            except OSError:
                pass


def fAddSystemd(
    sProgramArg,
    oToml,
    oVenvPath,
    oLog,
    sSystemdDir=DEFAULT_SYSTEMD_DIR,
):
    """Generate and install a systemd .service unit for the given program or [service] config."""
    if not _bIsLinuxHost(oLog):
        return 1

    bTomlExists = Path(oToml.sFileConf).is_file()
    bTomlLoaded = oToml.bLoad() if bTomlExists else False
    if bTomlExists and not bTomlLoaded:
        oLog.fError("toml loading failed: %s", oToml.sFileConf)
        return 1

    oLoadedToml = oToml if bTomlLoaded else None

    if sProgramArg == "__FROM_TOML__":
        if oLoadedToml and oLoadedToml.bHasService and oLoadedToml.sServiceCommand:
            sProgramSpec = oLoadedToml.sServiceCommand
        elif oLoadedToml and oLoadedToml.sFile.strip():
            sProgramSpec = oLoadedToml.sFile.strip()
        elif oLoadedToml and oLoadedToml.sOut.strip():
            sProgramSpec = oLoadedToml.sOut.strip()
        else:
            oLog.fError("provide a program path or set [service].command in btw.toml")
            return 1
    else:
        sProgramSpec = sProgramArg.strip()

    tDetected = _tDetectExecAndWorkDir(sProgramSpec, oLoadedToml, oVenvPath, oLog)
    if tDetected is None:
        return 1
    aExecCmd, sWorkDir, sDefaultName = tDetected

    if oLoadedToml and oLoadedToml.bHasService and oLoadedToml.sServiceName:
        sRawName = oLoadedToml.sServiceName
    else:
        sRawName = sDefaultName

    sServiceName = _sNormalizeServiceName(sRawName, oLog)
    if sServiceName is None:
        return 1

    sUser = ""
    sRestart = "always"
    bEnabled = True
    sDescription = ""
    tEnvVars = []

    if oLoadedToml and oLoadedToml.bHasService:
        sUser = oLoadedToml.sServiceUser
        if sUser and not _VALID_USER_RE.match(sUser):
            oLog.fError("invalid [service].user: %s", sUser)
            return 1
        sRestart = oLoadedToml.sServiceRestart
        if sRestart not in _VALID_RESTART_POLICIES:
            oLog.fError("invalid [service].restart policy: %s", sRestart)
            return 1
        bEnabled = oLoadedToml.bServiceEnabled
        sDescription = oLoadedToml.sServiceDescription
        tEnvVars = oLoadedToml.tServiceEnv

    sUnitText = sGenerateSystemdUnit(
        sServiceName=sServiceName,
        aExecCmd=aExecCmd,
        sWorkingDir=sWorkDir,
        sUser=sUser,
        sRestart=sRestart,
        sDescription=sDescription,
        tEnvVars=tEnvVars,
    )

    oDestPath = Path(sSystemdDir) / f"{sServiceName}.service"
    iInstCode = _iInstallUnitFile(sUnitText, oDestPath, oLog)
    if iInstCode != 0:
        return iInstCode

    iReloadCode = _iRunSystemctl(["daemon-reload"], oLog, bNeedRoot=True)
    if iReloadCode != 0:
        return iReloadCode

    sUnitName = f"{sServiceName}.service"
    if bEnabled:
        iEnableCode = _iRunSystemctl(["enable", sUnitName], oLog, bNeedRoot=True)
        if iEnableCode != 0:
            return iEnableCode
        print(f"Installed and enabled {sUnitName} -> {oDestPath}")
    else:
        print(f"Installed {sUnitName} (autostart disabled) -> {oDestPath}")

    return 0


def _sResolveServiceNameForAction(tServiceArgs, oToml, oLog):
    if len(tServiceArgs) >= 2:
        return _sNormalizeServiceName(tServiceArgs[1], oLog)

    if Path(oToml.sFileConf).is_file() and oToml.bLoad():
        if oToml.bHasService and oToml.sServiceName:
            return _sNormalizeServiceName(oToml.sServiceName, oLog)
        if oToml.bHasService and oToml.sServiceCommand:
            try:
                sCmdFirst = shlex.split(oToml.sServiceCommand)[0]
                return _sNormalizeServiceName(Path(sCmdFirst).stem or sCmdFirst, oLog)
            except ValueError:
                pass
        if oToml.sName:
            return _sNormalizeServiceName(oToml.sName, oLog)

    oLog.fError("missing service name: btw service %s <name>", tServiceArgs[0])
    return None


def fServiceCommand(
    tServiceArgs,
    oToml,
    oLog,
    sSystemdDir=DEFAULT_SYSTEMD_DIR,
):
    """Manage a systemd service: start, stop, restart, status, logs, or remove."""
    if not _bIsLinuxHost(oLog):
        return 1

    if not tServiceArgs:
        oLog.fError("missing service action (start, stop, restart, status, logs, remove)")
        return 1

    sAction = tServiceArgs[0]
    sServiceName = _sResolveServiceNameForAction(tServiceArgs, oToml, oLog)
    if sServiceName is None:
        return 1

    sUnitName = f"{sServiceName}.service"
    oUnitPath = Path(sSystemdDir) / sUnitName

    if sAction in ("start", "stop", "restart"):
        return _iRunSystemctl([sAction, sUnitName], oLog, bNeedRoot=True)

    if sAction == "status":
        return _iRunSystemctl(["status", sUnitName, "--no-pager"], oLog, bNeedRoot=False)

    if sAction == "logs":
        if shutil.which("journalctl") is None:
            oLog.fError("journalctl not found in PATH")
            return 1
        aCmd = ["journalctl", "-u", sUnitName, "-n", "50", "--no-pager"]
        oLog.fDebug("running: %s", " ".join(aCmd))
        oRes = subprocess.run(aCmd)
        return oRes.returncode

    if sAction == "remove":
        if shutil.which("systemctl") is None:
            oLog.fError("systemctl not found in PATH (systemd is required)")
            return 1

        # Best-effort stop and disable before removing the unit file
        subprocess.run(
            _aBuildPrivilegedCmd(["systemctl", "stop", sUnitName]),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            _aBuildPrivilegedCmd(["systemctl", "disable", sUnitName]),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        if oUnitPath.exists():
            if os.access(oUnitPath.parent, os.W_OK):
                try:
                    oUnitPath.unlink()
                except OSError as oErr:
                    oLog.fError("failed removing %s: %s", oUnitPath, oErr)
                    return 1
            else:
                if shutil.which("sudo") is None:
                    oLog.fError("cannot remove %s and sudo is not available", oUnitPath)
                    return 1
                oRmRes = subprocess.run(["sudo", "rm", "-f", str(oUnitPath)])
                if oRmRes.returncode != 0:
                    return oRmRes.returncode
            oLog.fDebug("removed systemd unit: %s", oUnitPath)

        iReloadCode = _iRunSystemctl(["daemon-reload"], oLog, bNeedRoot=True)
        if iReloadCode != 0:
            return iReloadCode
        print(f"Removed {sUnitName}")
        return 0

    oLog.fError("unsupported service action: %s", sAction)
    return 1
