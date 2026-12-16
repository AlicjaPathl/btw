import tomllib

class BtwToml:
    def __init__(self, sFileConf):
        self.sFileConf = sFileConf
        self.dConfig = {}

        self.sName = ""
        self.tLang = []
        self.sVersion = ""

        self.bUseC = False
        self.bUseAsm = False
        self.bUsePy = False

        self.sRun = ""
        self.sFile = ""
        self.tFlags = []

    def bLoad(self):
        try:
            with open(self.sFileConf, "rb") as fFile:
                self.dConfig = tomllib.load(fFile)

            dProject = self.dConfig["projekt"]
            tLang = dProject["lang"]
            if not isinstance(tLang, list) or not all(isinstance(sItem, str) for sItem in tLang):
                return False

            dRuntime = self.dConfig.get("runtime", {})
            if not isinstance(dRuntime, dict):
                return False

            sRun = dRuntime.get("run", "")
            sFile = dRuntime.get("file", "")
            tFlags = dRuntime.get("flags", [])
            if (
                not isinstance(sRun, str)
                or not isinstance(sFile, str)
                or not isinstance(tFlags, list)
                or not all(isinstance(sItem, str) for sItem in tFlags)
            ):
                return False

            self.sName = dProject["name"]
            self.tLang = tLang
            self.sVersion = dProject["version"]

            setLangs = {sItem.strip().lower() for sItem in tLang}
            self.bUseC = "c" in setLangs
            self.bUseAsm = "asm" in setLangs
            self.bUsePy = "py" in setLangs

            self.sRun = sRun
            self.sFile = sFile
            self.tFlags = tFlags

            return True

        except (FileNotFoundError, tomllib.TOMLDecodeError, KeyError, TypeError):
            return False