import argparse


class BtwArgs:
    """CLI argument parser for btw."""

    def __init__(self):
        self.oParser = argparse.ArgumentParser(
            prog="btw",
            description="BTW Build System",
        )

        self.oParser.add_argument(
            "command",
            nargs="?",
            choices=["init", "build", "release", "run", "encrypt", "decrypt"],
            help="BTW command",
        )
        self.oParser.add_argument(
            "--install-pip",
            nargs="+",
            metavar="PACKAGE",
            dest="install_pip",
            help="Install pip package(s) into .btw/venv",
        )
        self.oParser.add_argument(
            "--install-build",
            action="store_true",
            dest="install_build",
            help="Install built binary from build/ into /usr/bin (Linux) or PATH bin (Windows)",
        )

        self.oArgs = self.oParser.parse_args()
        if (
            self.oArgs.command is None
            and not self.oArgs.install_pip
            and not self.oArgs.install_build
        ):
            self.oParser.error(
                "provide a command (init, build, release, run, encrypt, decrypt), --install-pip, or --install-build"
            )

    def sGetCommand(self):
        return self.oArgs.command

    def tGetInstallPip(self):
        return self.oArgs.install_pip or []

    def bGetInstallBuild(self):
        return bool(self.oArgs.install_build)
