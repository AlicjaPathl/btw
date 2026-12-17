from pathlib import Path
from btwSrc.venv_utils import bCreateVenv


def _vCreateToml(sConfigFile, oLog):
    sToml = """[projekt]
name = "name"
lang = []
version = "0.0.1v"
debug = true

[runtime]
run = ""
file = ""
execute = ""
flags = []

[build]
workDir = "src/"
files = []
include = "include/"
out = "a.out"
crossCompile = true
arch = ["x86_64"]
os = ["windows", "linux"]

[jobs]
parallel = true
count = 0
"""
    Path(sConfigFile).write_text(sToml, encoding="utf-8")
    oLog.fDebug("btw.toml created")


def fInit(oConfigDir, sConfigFile, oObjDir, oVenvPath, oToml, oLog):
    """Initialize .btw workspace, oFiles/, btw.toml, and .btw/venv."""
    oConfigPath = Path(oConfigDir)
    if not oConfigPath.is_dir():
        oConfigPath.mkdir(parents=True)
        oLog.fDebug("folder initialized")

    if not Path(oObjDir).is_dir():
        Path(oObjDir).mkdir(parents=True, exist_ok=True)
        oLog.fDebug("oFiles folder initialized")

    if not Path(sConfigFile).exists():
        _vCreateToml(sConfigFile, oLog)
        oLog.fDebug("toml initialized")

    bCreateVenv(oConfigDir, oVenvPath, oLog)

    if oToml.bLoad():
        oLog.fDebug("toml Loaded")
        oLog.fDebug("toml name %s", oToml.sName)
        oLog.fDebug("toml lang %s", oToml.tLang)
        oLog.fDebug(
            "uses C: %s, asm: %s, py: %s",
            oToml.bUseC,
            oToml.bUseAsm,
            oToml.bUsePy,
        )
        oLog.fDebug(
            "runtime -> run: %s, file: %s, execute: %s, flags: %s",
            oToml.sRun,
            oToml.sFile,
            oToml.sExecute,
            oToml.tFlags,
        )
        oLog.fDebug(
            "build -> crossCompile: %s, os: %s, arch: %s, out: %s",
            oToml.bCrossCompile,
            oToml.tOs,
            oToml.tArch,
            oToml.sOut,
        )
    else:
        oLog.fDebug("toml loading failed")
