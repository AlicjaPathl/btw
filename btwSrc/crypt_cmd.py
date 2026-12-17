import getpass
import glob
import os
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

_MAGIC = b"BTWCRYPT"
_VERSION = b"\x01"
_SALT_LEN = 16
_NONCE_LEN = 12
_TAG_LEN = 16
_HEADER_LEN = len(_MAGIC) + len(_VERSION) + _SALT_LEN + _NONCE_LEN
_ENV_PASSWORD_VAR = "BTW_CRYPT_PASSWORD"


def _tImportCrypto():
    try:
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        return AESGCM, Scrypt, InvalidTag
    except ImportError:
        return None


def _bDeriveKey(Scrypt, sPassword, bSalt):
    oKdf = Scrypt(salt=bSalt, length=32, n=2**14, r=8, p=1)
    return oKdf.derive(sPassword.encode("utf-8"))


def bEncryptBytes(bPlaintext, sPassword):
    """Encrypt bytes using AES-256-GCM with a Scrypt-derived key."""
    tCrypto = _tImportCrypto()
    if tCrypto is None:
        raise RuntimeError("cryptography package is required for AES-256-GCM")
    AESGCM, Scrypt, _ = tCrypto

    bSalt = os.urandom(_SALT_LEN)
    bNonce = os.urandom(_NONCE_LEN)
    bAad = _MAGIC + _VERSION + bSalt
    bKey = _bDeriveKey(Scrypt, sPassword, bSalt)
    bCipher = AESGCM(bKey).encrypt(bNonce, bPlaintext, bAad)
    return _MAGIC + _VERSION + bSalt + bNonce + bCipher


def bDecryptBytes(bData, sPassword):
    """Decrypt and authenticate BTWCRYPT bytes using AES-256-GCM."""
    tCrypto = _tImportCrypto()
    if tCrypto is None:
        raise RuntimeError("cryptography package is required for AES-256-GCM")
    AESGCM, Scrypt, _ = tCrypto

    if len(bData) < _HEADER_LEN + _TAG_LEN:
        raise ValueError("corrupted or truncated encrypted data")
    if not bData.startswith(_MAGIC):
        raise ValueError("file is not encrypted with BTWCRYPT format")
    if bData[len(_MAGIC) : len(_MAGIC) + 1] != _VERSION:
        raise ValueError("unsupported BTWCRYPT format version")

    iSaltStart = len(_MAGIC) + len(_VERSION)
    iNonceStart = iSaltStart + _SALT_LEN
    iCipherStart = iNonceStart + _NONCE_LEN

    bSalt = bData[iSaltStart:iNonceStart]
    bNonce = bData[iNonceStart:iCipherStart]
    bCipher = bData[iCipherStart:]
    bAad = _MAGIC + _VERSION + bSalt
    bKey = _bDeriveKey(Scrypt, sPassword, bSalt)
    return AESGCM(bKey).decrypt(bNonce, bCipher, bAad)


def _bIsEncryptedFile(oFilePath):
    try:
        with open(oFilePath, "rb") as fFile:
            return fFile.read(len(_MAGIC)) == _MAGIC
    except OSError:
        return False


def _sResolvePassword(sPassword, bConfirm, oLog):
    if sPassword is not None:
        if not sPassword:
            oLog.fError("encryption password cannot be empty")
            return None
        return sPassword

    sEnv = os.environ.get(_ENV_PASSWORD_VAR)
    if sEnv is not None:
        if not sEnv:
            oLog.fError("%s cannot be empty", _ENV_PASSWORD_VAR)
            return None
        return sEnv

    if not sys.stdin.isatty():
        oLog.fError("no TTY for password prompt (set %s)", _ENV_PASSWORD_VAR)
        return None

    sFirst = getpass.getpass("Password: ")
    if not sFirst:
        oLog.fError("encryption password cannot be empty")
        return None

    if bConfirm:
        sSecond = getpass.getpass("Confirm password: ")
        if sFirst != sSecond:
            oLog.fError("passwords do not match")
            return None

    return sFirst


def _tCollectTargets(oProjectRoot, oToml, oLog):
    oRoot = Path(oProjectRoot).resolve()
    setTargets = set()

    for sEntry in oToml.tCryptFiles:
        sClean = sEntry.strip()
        if not sClean:
            oLog.fError("empty path entry in [crypt].files")
            return None

        oEntryPath = Path(sClean)
        if oEntryPath.is_absolute():
            oLog.fError("absolute path not allowed in [crypt].files: %s", sClean)
            return None

        if glob.has_magic(sClean):
            if ".." in oEntryPath.parts:
                oLog.fError("path escapes project root in [crypt].files: %s", sClean)
                return None
            aMatches = sorted(
                oItem
                for oItem in oRoot.glob(sClean)
                if not oItem.is_symlink()
            )
            if not aMatches:
                oLog.fError("wildcard pattern in [crypt].files matched nothing: %s", sClean)
                return None
            for oMatch in aMatches:
                oMatchResolved = oMatch.resolve()
                if not oMatchResolved.is_relative_to(oRoot) or oMatchResolved == oRoot:
                    oLog.fError("path escapes project root in [crypt].files: %s", sClean)
                    return None
                if oMatch.is_file():
                    setTargets.add(oMatchResolved)
                elif oMatch.is_dir():
                    for oItem in oMatch.rglob("*"):
                        if oItem.is_symlink() or not oItem.is_file():
                            continue
                        oItemResolved = oItem.resolve()
                        if oItemResolved.is_relative_to(oRoot):
                            setTargets.add(oItemResolved)
            continue

        oCandidate = oRoot / oEntryPath
        if oCandidate.is_symlink():
            oLog.fError("symlink target not allowed in [crypt].files: %s", sClean)
            return None

        oResolved = oCandidate.resolve()
        if not oResolved.is_relative_to(oRoot) or oResolved == oRoot:
            oLog.fError("path escapes project root in [crypt].files: %s", sClean)
            return None

        if not oCandidate.exists():
            oLog.fError("path in [crypt].files does not exist: %s", sClean)
            return None

        if oCandidate.is_file():
            setTargets.add(oResolved)
        elif oCandidate.is_dir():
            for oItem in oCandidate.rglob("*"):
                if oItem.is_symlink() or not oItem.is_file():
                    continue
                oItemResolved = oItem.resolve()
                if oItemResolved.is_relative_to(oRoot):
                    setTargets.add(oItemResolved)

    if oToml.bCryptBtwFolder:
        oBtwDir = oRoot / ".btw"
        if oBtwDir.is_dir():
            for oItem in oBtwDir.rglob("*"):
                if oItem.is_symlink() or not oItem.is_file():
                    continue
                oItemResolved = oItem.resolve()
                if oItemResolved.is_relative_to(oRoot):
                    setTargets.add(oItemResolved)

    if not setTargets:
        oLog.fError("no files resolved from [crypt] configuration")
        return None

    return sorted(setTargets)


def _vCleanupStaged(aStaged):
    for oTmpPath, _ in aStaged:
        if oTmpPath.exists():
            try:
                oTmpPath.unlink()
            except OSError:
                pass


def _oStageWrite(oTargetPath, bContent):
    """Write transformed bytes to a temp file in the target directory without keeping buffers in RAM."""
    oTmp = tempfile.NamedTemporaryFile(
        dir=oTargetPath.parent,
        prefix=".btw_crypt_",
        delete=False,
    )
    oTmpPath = Path(oTmp.name)
    try:
        oTmp.write(bContent)
        oTmp.flush()
        os.fsync(oTmp.fileno())
    except BaseException:
        oTmp.close()
        if oTmpPath.exists():
            try:
                oTmpPath.unlink()
            except OSError:
                pass
        raise
    oTmp.close()
    shutil.copymode(oTargetPath, oTmpPath)
    return oTmpPath


def _bCommitStaged(aStaged, oLog):
    """Atomically replace all targets once every staged file has succeeded."""
    try:
        for oTmpPath, oTargetPath in aStaged:
            os.replace(oTmpPath, oTargetPath)
        return True
    except OSError as oErr:
        oLog.fError("atomic file replace failed: %s", oErr)
        _vCleanupStaged(aStaged)
        return False


def fEncrypt(oToml, oLog, sProjectRoot=".", sPassword=None):
    """Encrypt files configured in [crypt] using AES-256-GCM."""
    tCrypto = _tImportCrypto()
    if tCrypto is None:
        oLog.fError("cryptography package is required (not installed in current Python)")
        return 1

    oRoot = Path(sProjectRoot).resolve()
    oConfPath = Path(oToml.sFileConf)
    if not oConfPath.is_absolute():
        oConfPath = oRoot / oConfPath

    if oConfPath.exists() and _bIsEncryptedFile(oConfPath):
        oLog.fError("btw.toml is already encrypted — run 'btw decrypt' first")
        return 1

    if not oToml.bLoad():
        oLog.fError("toml loading failed")
        return 1

    if not oToml.bHasCrypt:
        oLog.fError("missing [crypt] section in btw.toml")
        return 1

    tTargets = _tCollectTargets(oRoot, oToml, oLog)
    if tTargets is None:
        return 1

    for oTarget in tTargets:
        if _bIsEncryptedFile(oTarget):
            oLog.fError("file is already encrypted: %s", oTarget.relative_to(oRoot))
            return 1

    sResolvedPwd = _sResolvePassword(sPassword, bConfirm=True, oLog=oLog)
    if sResolvedPwd is None:
        return 1

    aStaged = []
    try:
        for oTarget in tTargets:
            bEnc = bEncryptBytes(oTarget.read_bytes(), sResolvedPwd)
            oTmpPath = _oStageWrite(oTarget, bEnc)
            aStaged.append((oTmpPath, oTarget))
    except OSError as oErr:
        oLog.fError("failed staging encrypted file: %s", oErr)
        _vCleanupStaged(aStaged)
        return 1

    if not _bCommitStaged(aStaged, oLog):
        return 1

    oLog.fDebug("encrypted %d file(s)", len(aStaged))
    return 0


def fDecrypt(oToml, oLog, sProjectRoot=".", sPassword=None):
    """Decrypt files configured in [crypt] after verifying AES-256-GCM integrity."""
    tCrypto = _tImportCrypto()
    if tCrypto is None:
        oLog.fError("cryptography package is required (not installed in current Python)")
        return 1
    _, _, InvalidTag = tCrypto

    oRoot = Path(sProjectRoot).resolve()
    oConfPath = Path(oToml.sFileConf)
    if not oConfPath.is_absolute():
        oConfPath = oRoot / oConfPath

    if not oConfPath.exists():
        oLog.fError("btw.toml not found: %s", oConfPath)
        return 1

    sResolvedPwd = None
    if _bIsEncryptedFile(oConfPath):
        sResolvedPwd = _sResolvePassword(sPassword, bConfirm=False, oLog=oLog)
        if sResolvedPwd is None:
            return 1
        try:
            bConfPlain = bDecryptBytes(oConfPath.read_bytes(), sResolvedPwd)
            dConfig = tomllib.loads(bConfPlain.decode("utf-8"))
        except InvalidTag:
            oLog.fError("decryption failed: invalid password or corrupted btw.toml")
            return 1
        except (ValueError, UnicodeDecodeError, tomllib.TOMLDecodeError, OSError) as oErr:
            oLog.fError("failed to decrypt btw.toml: %s", oErr)
            return 1

        if not oToml.bLoadFromDict(dConfig):
            oLog.fError("decrypted btw.toml has invalid configuration")
            return 1
        oLog.bDebug = oToml.bDebug
    else:
        if not oToml.bLoad():
            oLog.fError("toml loading failed")
            return 1

    if not oToml.bHasCrypt:
        oLog.fError("missing [crypt] section in btw.toml")
        return 1

    tTargets = _tCollectTargets(oRoot, oToml, oLog)
    if tTargets is None:
        return 1

    if sResolvedPwd is None:
        sResolvedPwd = _sResolvePassword(sPassword, bConfirm=False, oLog=oLog)
        if sResolvedPwd is None:
            return 1

    aStaged = []
    for oTarget in tTargets:
        try:
            bPlain = bDecryptBytes(oTarget.read_bytes(), sResolvedPwd)
            oTmpPath = _oStageWrite(oTarget, bPlain)
            aStaged.append((oTmpPath, oTarget))
        except InvalidTag:
            oLog.fError(
                "decryption failed (wrong password or corrupted data): %s",
                oTarget.relative_to(oRoot),
            )
            _vCleanupStaged(aStaged)
            return 1
        except (ValueError, OSError) as oErr:
            oLog.fError(
                "decryption failed for %s: %s",
                oTarget.relative_to(oRoot),
                oErr,
            )
            _vCleanupStaged(aStaged)
            return 1

    if not _bCommitStaged(aStaged, oLog):
        return 1

    oLog.fDebug("decrypted %d file(s)", len(aStaged))
    return 0
