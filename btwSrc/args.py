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
            choices=[
                "init",
                "build",
                "release",
                "run",
                "encrypt",
                "decrypt",
                "cache",
                "cashe",
                "clean",
                "service",
                "os",
            ],
            help="BTW command",
        )
        self.oParser.add_argument(
            "sub_args",
            nargs="*",
            metavar="ARG",
            help="Subcommand arguments (e.g. 'btw service start app' or 'btw os init [grub|grub64|x86_64|uefi|limine|raw]')",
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
        self.oParser.add_argument(
            "--add-systemd",
            nargs="?",
            const="__FROM_TOML__",
            default=None,
            metavar="PROGRAM",
            dest="add_systemd",
            help="Generate and install a systemd service for PROGRAM (or [service].command)",
        )

        self.oArgs = self.oParser.parse_args()
        if (
            self.oArgs.command is None
            and not self.oArgs.install_pip
            and not self.oArgs.install_build
            and self.oArgs.add_systemd is None
        ):
            self.oParser.error(
                "provide a command (init, build, release, run, encrypt, decrypt, cache, clean, service, os), --install-pip, --install-build, or --add-systemd"
            )

        if self.oArgs.command == "service":
            if not self.oArgs.sub_args:
                self.oParser.error(
                    "service requires an action: start, stop, restart, status, logs, remove"
                )
            if self.oArgs.sub_args[0] not in (
                "start",
                "stop",
                "restart",
                "status",
                "logs",
                "remove",
            ):
                self.oParser.error(
                    f"invalid service action: {self.oArgs.sub_args[0]} (choose from start, stop, restart, status, logs, remove)"
                )
            if len(self.oArgs.sub_args) > 2:
                self.oParser.error(
                    f"unrecognized arguments: {' '.join(self.oArgs.sub_args[2:])}"
                )
        elif self.oArgs.command == "os":
            if not self.oArgs.sub_args:
                self.oParser.error(
                    "os requires an action: init, doctor, image, gdb"
                )
            if self.oArgs.sub_args[0] not in ("init", "doctor", "image", "gdb"):
                self.oParser.error(
                    f"invalid os action: {self.oArgs.sub_args[0]} (choose from init, doctor, image, gdb)"
                )
            if len(self.oArgs.sub_args) > 2:
                self.oParser.error(
                    f"unrecognized arguments: {' '.join(self.oArgs.sub_args[2:])}"
                )
        elif self.oArgs.sub_args:
            self.oParser.error(
                f"unrecognized arguments: {' '.join(self.oArgs.sub_args)}"
            )

    def sGetCommand(self):
        if self.oArgs.command == "cashe":
            return "cache"
        return self.oArgs.command

    def tGetInstallPip(self):
        return self.oArgs.install_pip or []

    def bGetInstallBuild(self):
        return bool(self.oArgs.install_build)

    def sGetAddSystemd(self):
        return self.oArgs.add_systemd

    def tGetServiceArgs(self):
        return self.oArgs.sub_args or []

    def tGetOsArgs(self):
        return self.oArgs.sub_args or []
