from pathlib import Path
from btwSrc.gui_core import aSplitCsv


def bGtkAvailable():
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk  # noqa: F401
        return True
    except Exception:
        return False


def iRunGtkGui(oController, sStartDir, sAppTitle="btwLinuxGui"):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk, Pango

    class _BtwGtkWindow(Gtk.Window):
        def __init__(self):
            super().__init__(title=f"{sAppTitle} — BTW Build System")
            self.set_default_size(980, 720)
            self.set_border_width(10)
            self.sProjectDir = sStartDir
            self.sLastRawToml = ""

            oRootBox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            self.add(oRootBox)

            # 1. Project path row
            oDirBox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            oRootBox.pack_start(oDirBox, False, False, 0)
            oDirBox.pack_start(Gtk.Label(label="Projekt:"), False, False, 0)

            self.oDirEntry = Gtk.Entry()
            self.oDirEntry.set_text(self.sProjectDir)
            oDirBox.pack_start(self.oDirEntry, True, True, 0)

            oBrowseBtn = Gtk.Button(label="Wybierz folder...")
            oBrowseBtn.connect("clicked", self._vOnBrowse)
            oDirBox.pack_start(oBrowseBtn, False, False, 0)

            oRefreshBtn = Gtk.Button(label="Odśwież")
            oRefreshBtn.connect("clicked", lambda _w: self._vRefreshProject())
            oDirBox.pack_start(oRefreshBtn, False, False, 0)

            self.oSummaryLabel = Gtk.Label(xalign=0.0)
            oRootBox.pack_start(self.oSummaryLabel, False, False, 0)

            # 2. Primary action buttons
            oActionRow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            oRootBox.pack_start(oActionRow, False, False, 0)
            self.aCmdButtons = []
            for sLabel, aCmd in (
                ("Init", ["init"]),
                ("Build", ["build"]),
                ("Release", ["release"]),
                ("Run", ["run"]),
                ("Cache", ["cache"]),
                ("Clean", ["clean"]),
                ("Install Build", ["--install-build"]),
            ):
                oBtn = Gtk.Button(label=sLabel)
                oBtn.connect("clicked", lambda _w, c=aCmd: self._vRunCmd(c))
                oActionRow.pack_start(oBtn, True, True, 0)
                self.aCmdButtons.append(oBtn)

            self.oStopBtn = Gtk.Button(label="Stop")
            self.oStopBtn.set_sensitive(False)
            self.oStopBtn.connect("clicked", lambda _w: self._vStopProc())
            oActionRow.pack_start(self.oStopBtn, False, False, 0)

            # 3. Pip & Crypt toolbar
            oToolsRow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            oRootBox.pack_start(oToolsRow, False, False, 0)

            oToolsRow.pack_start(Gtk.Label(label="Pip:"), False, False, 0)
            self.oPipEntry = Gtk.Entry()
            self.oPipEntry.set_placeholder_text("np. PyQt6 requests")
            oToolsRow.pack_start(self.oPipEntry, True, True, 0)
            oPipBtn = Gtk.Button(label="Install Pip")
            oPipBtn.connect("clicked", self._vOnInstallPip)
            oToolsRow.pack_start(oPipBtn, False, False, 0)
            self.aCmdButtons.append(oPipBtn)

            oToolsRow.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 4)

            oToolsRow.pack_start(Gtk.Label(label="Hasło:"), False, False, 0)
            self.oPwdEntry = Gtk.Entry()
            self.oPwdEntry.set_visibility(False)
            self.oPwdEntry.set_placeholder_text("Hasło encrypt/decrypt")
            oToolsRow.pack_start(self.oPwdEntry, True, True, 0)

            oEncBtn = Gtk.Button(label="Encrypt")
            oEncBtn.connect("clicked", lambda _w: self._vOnCrypt("encrypt"))
            oToolsRow.pack_start(oEncBtn, False, False, 0)
            self.aCmdButtons.append(oEncBtn)

            oDecBtn = Gtk.Button(label="Decrypt")
            oDecBtn.connect("clicked", lambda _w: self._vOnCrypt("decrypt"))
            oToolsRow.pack_start(oDecBtn, False, False, 0)
            self.aCmdButtons.append(oDecBtn)

            # 4. Paned split: Notebook (Quick Config / Raw TOML) + Live Console
            oPaned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
            oPaned.set_position(330)
            oRootBox.pack_start(oPaned, True, True, 0)

            oNotebook = Gtk.Notebook()
            oPaned.pack1(oNotebook, True, False)

            # Tab 1: Quick Config
            oFormScroll = Gtk.ScrolledWindow()
            oFormBox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            oFormBox.set_border_width(8)
            oFormScroll.add(oFormBox)

            oGrid = Gtk.Grid(column_spacing=8, row_spacing=6)
            oFormBox.pack_start(oGrid, False, False, 0)

            self.dFormEntries = {}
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
            for sKey, sLbl, iRow, iCol in aFieldSpecs:
                oGrid.attach(Gtk.Label(label=sLbl, xalign=0.0), iCol, iRow, 1, 1)
                oEntry = Gtk.Entry()
                oEntry.set_hexpand(True)
                oGrid.attach(oEntry, iCol + 1, iRow, 1, 1)
                self.dFormEntries[sKey] = oEntry

            oCheckRow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            oFormBox.pack_start(oCheckRow, False, False, 4)
            self.oDebugCheck = Gtk.CheckButton(label="debug = true")
            self.oCrossCheck = Gtk.CheckButton(label="crossCompile = true")
            self.oParallelCheck = Gtk.CheckButton(label="[jobs] parallel = true")
            oCheckRow.pack_start(self.oDebugCheck, False, False, 0)
            oCheckRow.pack_start(self.oCrossCheck, False, False, 0)
            oCheckRow.pack_start(self.oParallelCheck, False, False, 0)

            oApplyBtn = Gtk.Button(label="Zapisz konfigurację do .btw/btw.toml")
            oApplyBtn.connect("clicked", lambda _w: self._vSaveForm())
            oCheckRow.pack_end(oApplyBtn, False, False, 0)

            oNotebook.append_page(oFormScroll, Gtk.Label(label="Konfiguracja"))

            # Tab 2: Raw btw.toml editor
            oTomlBox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            oTomlBox.set_border_width(6)
            oTomlScroll = Gtk.ScrolledWindow()
            self.oTomlView = Gtk.TextView()
            self.oTomlView.modify_font(Pango.FontDescription("monospace 10"))
            self.oTomlBuf = self.oTomlView.get_buffer()
            oTomlScroll.add(self.oTomlView)
            oTomlBox.pack_start(oTomlScroll, True, True, 0)

            oTomlBtns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            oSaveRawBtn = Gtk.Button(label="Zapisz i sprawdź btw.toml")
            oSaveRawBtn.connect("clicked", lambda _w: self._vSaveRaw())
            oReloadRawBtn = Gtk.Button(label="Wczytaj ponownie")
            oReloadRawBtn.connect("clicked", lambda _w: self._vRefreshProject())
            oTomlBtns.pack_start(oSaveRawBtn, False, False, 0)
            oTomlBtns.pack_start(oReloadRawBtn, False, False, 0)
            oTomlBox.pack_start(oTomlBtns, False, False, 0)

            oNotebook.append_page(oTomlBox, Gtk.Label(label="btw.toml (Edytor)"))

            # Console
            oLogBox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            oLogHead = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            oLogHead.pack_start(Gtk.Label(label="Konsola wyjściowa:", xalign=0.0), True, True, 0)
            oClearBtn = Gtk.Button(label="Wyczyść")
            oClearBtn.connect("clicked", lambda _w: self.oLogBuf.set_text(""))
            oLogHead.pack_end(oClearBtn, False, False, 0)
            oLogBox.pack_start(oLogHead, False, False, 0)

            oLogScroll = Gtk.ScrolledWindow()
            self.oLogView = Gtk.TextView()
            self.oLogView.set_editable(False)
            self.oLogView.modify_font(Pango.FontDescription("monospace 10"))
            self.oLogBuf = self.oLogView.get_buffer()
            oLogScroll.add(self.oLogView)
            oLogBox.pack_start(oLogScroll, True, True, 0)
            oPaned.pack2(oLogBox, True, False)

            self.oStatusLabel = Gtk.Label(label="Gotowy", xalign=0.0)
            oRootBox.pack_start(self.oStatusLabel, False, False, 0)

            self._vRefreshProject()

        def _vAppendLog(self, sText):
            oEnd = self.oLogBuf.get_end_iter()
            self.oLogBuf.insert(oEnd, sText)
            oMark = self.oLogBuf.create_mark(None, self.oLogBuf.get_end_iter(), False)
            self.oLogView.scroll_mark_onscreen(oMark)

        def _vSetBusy(self, bBusy):
            for oBtn in self.aCmdButtons:
                oBtn.set_sensitive(not bBusy)
            self.oStopBtn.set_sensitive(bBusy)

        def _vOnBrowse(self, _w):
            oDialog = Gtk.FileChooserDialog(
                title="Wybierz katalog projektu BTW",
                parent=self,
                action=Gtk.FileChooserAction.SELECT_FOLDER,
            )
            oDialog.add_buttons(
                Gtk.STOCK_CANCEL,
                Gtk.ResponseType.CANCEL,
                Gtk.STOCK_OPEN,
                Gtk.ResponseType.OK,
            )
            oDialog.set_current_folder(self.oDirEntry.get_text().strip() or self.sProjectDir)
            if oDialog.run() == Gtk.ResponseType.OK:
                self.oDirEntry.set_text(oDialog.get_filename())
                self._vRefreshProject()
            oDialog.destroy()

        def _vRefreshProject(self):
            self.sProjectDir = self.oDirEntry.get_text().strip() or self.sProjectDir
            dInfo = oController.dInspectProject(self.sProjectDir)
            self.sLastRawToml = dInfo["raw_toml"]
            self.oTomlBuf.set_text(dInfo["raw_toml"])

            if dInfo["encrypted"]:
                self.oSummaryLabel.set_text("Status: btw.toml jest ZASZYFROWANY (użyj Decrypt)")
            elif not dInfo["initialized"]:
                self.oSummaryLabel.set_text("Status: brak .btw/btw.toml — kliknij Init, aby zainicjować projekt")
            elif not dInfo["valid"]:
                self.oSummaryLabel.set_text("Status: błąd w .btw/btw.toml — sprawdź zakładkę Edytor")
            else:
                sLangs = ", ".join(dInfo["langs"]) or "brak"
                sOsTag = f" | OS: {dInfo['osName']} ({dInfo['osArch']})" if dInfo["hasOs"] else ""
                self.oSummaryLabel.set_text(
                    f"Projekt: {dInfo['name']} ({dInfo['version']}) | Języki: {sLangs} | Debug: {dInfo['debug']}{sOsTag}"
                )

            self.dFormEntries["name"].set_text(dInfo["name"] if dInfo["valid"] else "name")
            self.dFormEntries["version"].set_text(dInfo["version"] if dInfo["valid"] else "0.0.4")
            self.dFormEntries["langs"].set_text(", ".join(dInfo["langs"]))
            self.dFormEntries["run"].set_text(dInfo["run"])
            self.dFormEntries["file"].set_text(dInfo["file"])
            self.dFormEntries["execute"].set_text(dInfo["execute"])
            self.dFormEntries["flags"].set_text(", ".join(dInfo["flags"]))
            self.dFormEntries["workDir"].set_text(dInfo["workDir"])
            self.dFormEntries["files"].set_text(", ".join(dInfo["files"]))
            self.dFormEntries["include"].set_text(", ".join(dInfo["include"]))
            self.dFormEntries["out"].set_text(dInfo["out"])
            self.dFormEntries["os"].set_text(", ".join(dInfo["os"]))
            self.dFormEntries["arch"].set_text(", ".join(dInfo["arch"]))
            self.dFormEntries["jobsCount"].set_text(str(dInfo["jobsCount"]))

            self.oDebugCheck.set_active(bool(dInfo["debug"]))
            self.oCrossCheck.set_active(bool(dInfo["crossCompile"]))
            self.oParallelCheck.set_active(bool(dInfo["jobsParallel"]))

        def _vSaveForm(self):
            self.sProjectDir = self.oDirEntry.get_text().strip() or self.sProjectDir
            try:
                iJobs = int(self.dFormEntries["jobsCount"].get_text().strip() or "0")
            except ValueError:
                self._vAppendLog("[error]: Jobs count musi być liczbą całkowitą\n")
                return

            dFields = {
                "name": self.dFormEntries["name"].get_text().strip() or "name",
                "version": self.dFormEntries["version"].get_text().strip() or "0.0.4",
                "langs": aSplitCsv(self.dFormEntries["langs"].get_text()),
                "debug": self.oDebugCheck.get_active(),
                "run": self.dFormEntries["run"].get_text().strip(),
                "file": self.dFormEntries["file"].get_text().strip(),
                "execute": self.dFormEntries["execute"].get_text().strip(),
                "flags": aSplitCsv(self.dFormEntries["flags"].get_text()),
                "workDir": self.dFormEntries["workDir"].get_text().strip(),
                "files": aSplitCsv(self.dFormEntries["files"].get_text()),
                "include": aSplitCsv(self.dFormEntries["include"].get_text()),
                "out": self.dFormEntries["out"].get_text().strip(),
                "crossCompile": self.oCrossCheck.get_active(),
                "os": aSplitCsv(self.dFormEntries["os"].get_text()),
                "arch": aSplitCsv(self.dFormEntries["arch"].get_text()),
                "jobsParallel": self.oParallelCheck.get_active(),
                "jobsCount": iJobs,
            }
            sGenerated = oController.sBuildTomlFromFields(dFields, self.sLastRawToml)
            bOk, sMsg = oController.tSaveRawToml(self.sProjectDir, sGenerated)
            self._vAppendLog(f"[gui]: {sMsg}\n")
            self.oStatusLabel.set_text(sMsg)
            if bOk:
                self._vRefreshProject()

        def _vSaveRaw(self):
            self.sProjectDir = self.oDirEntry.get_text().strip() or self.sProjectDir
            oStart, oEnd = self.oTomlBuf.get_bounds()
            sText = self.oTomlBuf.get_text(oStart, oEnd, True)
            bOk, sMsg = oController.tSaveRawToml(self.sProjectDir, sText)
            self._vAppendLog(f"[gui]: {sMsg}\n")
            self.oStatusLabel.set_text(sMsg)
            if bOk:
                self._vRefreshProject()

        def _vRunCmd(self, aArgs, dExtraEnv=None):
            self.sProjectDir = self.oDirEntry.get_text().strip() or self.sProjectDir
            if not Path(self.sProjectDir).is_dir():
                self._vAppendLog(f"[error]: Katalog nie istnieje: {self.sProjectDir}\n")
                return
            self._vSetBusy(True)
            self.oStatusLabel.set_text(f"Wykonywanie: btw {' '.join(aArgs)}...")

            def _vOnOut(sLine):
                GLib.idle_add(self._vAppendLog, sLine)

            def _vOnDone(iCode):
                def _vFinish():
                    self._vSetBusy(False)
                    self.oStatusLabel.set_text(f"Zakończono (kod wyjścia: {iCode})")
                    self._vRefreshProject()
                    return False
                GLib.idle_add(_vFinish)

            if not oController.bRunCommandAsync(self.sProjectDir, aArgs, _vOnOut, _vOnDone, dExtraEnv=dExtraEnv):
                self._vSetBusy(False)

        def _vStopProc(self):
            if oController.bStopActive():
                self._vAppendLog("[gui]: Wysłano sygnał zatrzymania procesu\n")

        def _vOnInstallPip(self, _w):
            aPkgs = [s for s in self.oPipEntry.get_text().replace(",", " ").split() if s]
            if not aPkgs:
                self._vAppendLog("[error]: Podaj nazwę pakietu pip do instalacji\n")
                return
            self._vRunCmd(["--install-pip", *aPkgs])

        def _vOnCrypt(self, sMode):
            sPwd = self.oPwdEntry.get_text()
            if not sPwd:
                self._vAppendLog("[error]: Wpisz hasło w polu Hasło przed encrypt/decrypt\n")
                return
            self._vRunCmd([sMode], dExtraEnv={"BTW_CRYPT_PASSWORD": sPwd})

    oWin = _BtwGtkWindow()
    oWin.connect("destroy", Gtk.main_quit)
    oWin.show_all()
    Gtk.main()
    return 0
