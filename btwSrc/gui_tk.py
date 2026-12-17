from pathlib import Path
from btwSrc.gui_core import aSplitCsv


def bTkAvailable():
    try:
        import tkinter  # noqa: F401
        from tkinter import filedialog, scrolledtext, ttk  # noqa: F401
        return True
    except Exception:
        return False


def iRunTkGui(oController, sStartDir, sAppTitle="btwWindowsGui"):
    import tkinter as tk
    from tkinter import filedialog, scrolledtext, ttk

    if hasattr(tk, "Tk"):
        try:
            import ctypes
            if hasattr(ctypes, "windll"):
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    oRoot = tk.Tk()
    oRoot.title(f"{sAppTitle} — BTW Build System")
    oRoot.geometry("980x720")

    oState = {"project_dir": sStartDir, "raw_toml": ""}
    aCmdButtons = []

    oMain = ttk.Frame(oRoot, padding=10)
    oMain.pack(fill=tk.BOTH, expand=True)

    # 1. Project bar
    oDirRow = ttk.Frame(oMain)
    oDirRow.pack(fill=tk.X, pady=(0, 4))
    ttk.Label(oDirRow, text="Projekt:").pack(side=tk.LEFT, padx=(0, 6))
    oDirVar = tk.StringVar(value=sStartDir)
    oDirEntry = ttk.Entry(oDirRow, textvariable=oDirVar)
    oDirEntry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

    def _vAppendLog(sText):
        oLogText.configure(state=tk.NORMAL)
        oLogText.insert(tk.END, sText)
        oLogText.see(tk.END)
        oLogText.configure(state=tk.DISABLED)

    def _vSetBusy(bBusy):
        sBtnState = tk.DISABLED if bBusy else tk.NORMAL
        for oBtn in aCmdButtons:
            oBtn.configure(state=sBtnState)
        oStopBtn.configure(state=tk.NORMAL if bBusy else tk.DISABLED)

    def _vRefreshProject():
        oState["project_dir"] = oDirVar.get().strip() or oState["project_dir"]
        dInfo = oController.dInspectProject(oState["project_dir"])
        oState["raw_toml"] = dInfo["raw_toml"]

        oTomlText.delete("1.0", tk.END)
        oTomlText.insert("1.0", dInfo["raw_toml"])

        if dInfo["encrypted"]:
            oSummaryVar.set("Status: btw.toml jest ZASZYFROWANY (użyj Decrypt)")
        elif not dInfo["initialized"]:
            oSummaryVar.set("Status: brak .btw/btw.toml — kliknij Init, aby zainicjować projekt")
        elif not dInfo["valid"]:
            oSummaryVar.set("Status: błąd w .btw/btw.toml — sprawdź zakładkę btw.toml (Edytor)")
        else:
            sLangs = ", ".join(dInfo["langs"]) or "brak"
            sOsTag = f" | OS: {dInfo['osName']} ({dInfo['osArch']})" if dInfo["hasOs"] else ""
            oSummaryVar.set(
                f"Projekt: {dInfo['name']} ({dInfo['version']}) | Języki: {sLangs} | Debug: {dInfo['debug']}{sOsTag}"
            )

        dFormVars["name"].set(dInfo["name"] if dInfo["valid"] else "name")
        dFormVars["version"].set(dInfo["version"] if dInfo["valid"] else "0.0.2")
        dFormVars["langs"].set(", ".join(dInfo["langs"]))
        dFormVars["run"].set(dInfo["run"])
        dFormVars["file"].set(dInfo["file"])
        dFormVars["execute"].set(dInfo["execute"])
        dFormVars["flags"].set(", ".join(dInfo["flags"]))
        dFormVars["workDir"].set(dInfo["workDir"])
        dFormVars["files"].set(", ".join(dInfo["files"]))
        dFormVars["include"].set(", ".join(dInfo["include"]))
        dFormVars["out"].set(dInfo["out"])
        dFormVars["os"].set(", ".join(dInfo["os"]))
        dFormVars["arch"].set(", ".join(dInfo["arch"]))
        dFormVars["jobsCount"].set(str(dInfo["jobsCount"]))

        oDebugVar.set(bool(dInfo["debug"]))
        oCrossVar.set(bool(dInfo["crossCompile"]))
        oParallelVar.set(bool(dInfo["jobsParallel"]))

    def _vOnBrowse():
        sChosen = filedialog.askdirectory(initialdir=oDirVar.get().strip() or oState["project_dir"])
        if sChosen:
            oDirVar.set(sChosen)
            _vRefreshProject()

    ttk.Button(oDirRow, text="Wybierz folder...", command=_vOnBrowse).pack(side=tk.LEFT, padx=(0, 6))
    ttk.Button(oDirRow, text="Odśwież", command=_vRefreshProject).pack(side=tk.LEFT)

    oSummaryVar = tk.StringVar(value="")
    ttk.Label(oMain, textvariable=oSummaryVar).pack(fill=tk.X, pady=(0, 6))

    def _vRunCmd(aArgs, dExtraEnv=None):
        oState["project_dir"] = oDirVar.get().strip() or oState["project_dir"]
        if not Path(oState["project_dir"]).is_dir():
            _vAppendLog(f"[error]: Katalog nie istnieje: {oState['project_dir']}\n")
            return
        _vSetBusy(True)
        oStatusVar.set(f"Wykonywanie: btw {' '.join(aArgs)}...")

        def _vOnOut(sLine):
            oRoot.after(0, _vAppendLog, sLine)

        def _vOnDone(iCode):
            def _vFinish():
                _vSetBusy(False)
                oStatusVar.set(f"Zakończono (kod wyjścia: {iCode})")
                _vRefreshProject()
            oRoot.after(0, _vFinish)

        if not oController.bRunCommandAsync(oState["project_dir"], aArgs, _vOnOut, _vOnDone, dExtraEnv=dExtraEnv):
            _vSetBusy(False)

    # 2. Action buttons
    oActionRow = ttk.Frame(oMain)
    oActionRow.pack(fill=tk.X, pady=(0, 6))
    for sLabel, aCmd in (
        ("Init", ["init"]),
        ("Build", ["build"]),
        ("Release", ["release"]),
        ("Run", ["run"]),
        ("Cache", ["cache"]),
        ("Clean", ["clean"]),
        ("Install Build", ["--install-build"]),
    ):
        oBtn = ttk.Button(oActionRow, text=sLabel, command=lambda c=aCmd: _vRunCmd(c))
        oBtn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        aCmdButtons.append(oBtn)

    def _vStopProc():
        if oController.bStopActive():
            _vAppendLog("[gui]: Wysłano sygnał zatrzymania procesu\n")

    oStopBtn = ttk.Button(oActionRow, text="Stop", command=_vStopProc, state=tk.DISABLED)
    oStopBtn.pack(side=tk.LEFT)

    # 3. Pip & Crypt toolbar
    oToolsRow = ttk.Frame(oMain)
    oToolsRow.pack(fill=tk.X, pady=(0, 6))

    ttk.Label(oToolsRow, text="Pip:").pack(side=tk.LEFT, padx=(0, 4))
    oPipVar = tk.StringVar()
    ttk.Entry(oToolsRow, textvariable=oPipVar).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

    def _vOnInstallPip():
        aPkgs = [s for s in oPipVar.get().replace(",", " ").split() if s]
        if not aPkgs:
            _vAppendLog("[error]: Podaj nazwę pakietu pip do instalacji\n")
            return
        _vRunCmd(["--install-pip", *aPkgs])

    oPipBtn = ttk.Button(oToolsRow, text="Install Pip", command=_vOnInstallPip)
    oPipBtn.pack(side=tk.LEFT, padx=(0, 10))
    aCmdButtons.append(oPipBtn)

    ttk.Label(oToolsRow, text="Hasło:").pack(side=tk.LEFT, padx=(0, 4))
    oPwdVar = tk.StringVar()
    ttk.Entry(oToolsRow, textvariable=oPwdVar, show="*").pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

    def _vOnCrypt(sMode):
        sPwd = oPwdVar.get()
        if not sPwd:
            _vAppendLog("[error]: Wpisz hasło przed encrypt/decrypt\n")
            return
        _vRunCmd([sMode], dExtraEnv={"BTW_CRYPT_PASSWORD": sPwd})

    oEncBtn = ttk.Button(oToolsRow, text="Encrypt", command=lambda: _vOnCrypt("encrypt"))
    oEncBtn.pack(side=tk.LEFT, padx=(0, 4))
    aCmdButtons.append(oEncBtn)

    oDecBtn = ttk.Button(oToolsRow, text="Decrypt", command=lambda: _vOnCrypt("decrypt"))
    oDecBtn.pack(side=tk.LEFT)
    aCmdButtons.append(oDecBtn)

    # 4. Paned split: Notebook + Console
    oPaned = ttk.PanedWindow(oMain, orient=tk.VERTICAL)
    oPaned.pack(fill=tk.BOTH, expand=True)

    oNotebook = ttk.Notebook(oPaned)
    oPaned.add(oNotebook, weight=1)

    oFormFrame = ttk.Frame(oNotebook, padding=8)
    oNotebook.add(oFormFrame, text="Konfiguracja")

    dFormVars = {}
    aFieldSpecs = [
        ("name", "Nazwa projektu:", 0, 0),
        ("version", "Wersja:", 0, 2),
        ("langs", "Języki (np. c, asm, py):", 1, 0),
        ("run", "Runtime run (py/c/os):", 1, 2),
        ("file", "Runtime file (main.py):", 2, 0),
        ("execute", "Runtime execute (a.out):", 2, 2),
        ("flags", "Runtime flags:", 3, 0),
        ("workDir", "Build workDir:", 3, 2),
        ("files", "Build files (np. *.c, *.asm):", 4, 0),
        ("include", "Build include:", 4, 2),
        ("out", "Build out:", 5, 0),
        ("os", "Target OS (linux, windows):", 5, 2),
        ("arch", "Target Arch (x86_64):", 6, 0),
        ("jobsCount", "Jobs count (0=auto):", 6, 2),
    ]
    oFormFrame.columnconfigure(1, weight=1)
    oFormFrame.columnconfigure(3, weight=1)
    for sKey, sLbl, iRow, iCol in aFieldSpecs:
        ttk.Label(oFormFrame, text=sLbl).grid(row=iRow, column=iCol, sticky=tk.W, padx=(0, 6), pady=3)
        oVar = tk.StringVar()
        ttk.Entry(oFormFrame, textvariable=oVar).grid(row=iRow, column=iCol + 1, sticky=tk.EW, padx=(0, 12), pady=3)
        dFormVars[sKey] = oVar

    oCheckRow = ttk.Frame(oFormFrame)
    oCheckRow.grid(row=7, column=0, columnspan=4, sticky=tk.EW, pady=(8, 0))
    oDebugVar = tk.BooleanVar()
    oCrossVar = tk.BooleanVar()
    oParallelVar = tk.BooleanVar()
    ttk.Checkbutton(oCheckRow, text="debug = true", variable=oDebugVar).pack(side=tk.LEFT, padx=(0, 12))
    ttk.Checkbutton(oCheckRow, text="crossCompile = true", variable=oCrossVar).pack(side=tk.LEFT, padx=(0, 12))
    ttk.Checkbutton(oCheckRow, text="[jobs] parallel = true", variable=oParallelVar).pack(side=tk.LEFT)

    def _vSaveForm():
        oState["project_dir"] = oDirVar.get().strip() or oState["project_dir"]
        try:
            iJobs = int(dFormVars["jobsCount"].get().strip() or "0")
        except ValueError:
            _vAppendLog("[error]: Jobs count musi być liczbą całkowitą\n")
            return
        dFields = {
            "name": dFormVars["name"].get().strip() or "name",
            "version": dFormVars["version"].get().strip() or "0.0.2",
            "langs": aSplitCsv(dFormVars["langs"].get()),
            "debug": bool(oDebugVar.get()),
            "run": dFormVars["run"].get().strip(),
            "file": dFormVars["file"].get().strip(),
            "execute": dFormVars["execute"].get().strip(),
            "flags": aSplitCsv(dFormVars["flags"].get()),
            "workDir": dFormVars["workDir"].get().strip(),
            "files": aSplitCsv(dFormVars["files"].get()),
            "include": aSplitCsv(dFormVars["include"].get()),
            "out": dFormVars["out"].get().strip(),
            "crossCompile": bool(oCrossVar.get()),
            "os": aSplitCsv(dFormVars["os"].get()),
            "arch": aSplitCsv(dFormVars["arch"].get()),
            "jobsParallel": bool(oParallelVar.get()),
            "jobsCount": iJobs,
        }
        sGenerated = oController.sBuildTomlFromFields(dFields, oState["raw_toml"])
        bOk, sMsg = oController.tSaveRawToml(oState["project_dir"], sGenerated)
        _vAppendLog(f"[gui]: {sMsg}\n")
        oStatusVar.set(sMsg)
        if bOk:
            _vRefreshProject()

    ttk.Button(oCheckRow, text="Zapisz konfigurację do .btw/btw.toml", command=_vSaveForm).pack(side=tk.RIGHT)

    oTomlFrame = ttk.Frame(oNotebook, padding=6)
    oNotebook.add(oTomlFrame, text="btw.toml (Edytor)")
    oTomlText = scrolledtext.ScrolledText(oTomlFrame, height=12, font=("Consolas", 10))
    oTomlText.pack(fill=tk.BOTH, expand=True, pady=(0, 6))

    def _vSaveRaw():
        oState["project_dir"] = oDirVar.get().strip() or oState["project_dir"]
        sText = oTomlText.get("1.0", tk.END)
        bOk, sMsg = oController.tSaveRawToml(oState["project_dir"], sText)
        _vAppendLog(f"[gui]: {sMsg}\n")
        oStatusVar.set(sMsg)
        if bOk:
            _vRefreshProject()

    oTomlBtns = ttk.Frame(oTomlFrame)
    oTomlBtns.pack(fill=tk.X)
    ttk.Button(oTomlBtns, text="Zapisz i sprawdź btw.toml", command=_vSaveRaw).pack(side=tk.LEFT, padx=(0, 6))
    ttk.Button(oTomlBtns, text="Wczytaj ponownie", command=_vRefreshProject).pack(side=tk.LEFT)

    # Console
    oLogFrame = ttk.Frame(oPaned, padding=(0, 6, 0, 0))
    oPaned.add(oLogFrame, weight=1)
    oLogHead = ttk.Frame(oLogFrame)
    oLogHead.pack(fill=tk.X, pady=(0, 4))
    ttk.Label(oLogHead, text="Konsola wyjściowa:").pack(side=tk.LEFT)

    def _vClearLog():
        oLogText.configure(state=tk.NORMAL)
        oLogText.delete("1.0", tk.END)
        oLogText.configure(state=tk.DISABLED)

    ttk.Button(oLogHead, text="Wyczyść", command=_vClearLog).pack(side=tk.RIGHT)
    oLogText = scrolledtext.ScrolledText(oLogFrame, height=12, font=("Consolas", 10), state=tk.DISABLED)
    oLogText.pack(fill=tk.BOTH, expand=True)

    oStatusVar = tk.StringVar(value="Gotowy")
    ttk.Label(oMain, textvariable=oStatusVar).pack(fill=tk.X, pady=(6, 0))

    _vRefreshProject()
    oRoot.mainloop()
    return 0
