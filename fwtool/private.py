"""The one private folder for backups, write sessions and records: ~/monitor-backups/<label>/ unless told otherwise.

    flash/      whole reads of the flash chip          sessions/   one folder per write: backup, target, journal
    eeprom/     reads of the settings memory           records/    ledger.json, which steps were seen working
    settings/   settings noted before a change

What is in it belongs to one monitor: keys, serial number, factory calibration. So the folder is made for its owner
only, and refused inside a git repository, inside a copy of this project, and in a folder that a cloud service copies,
where that can be told. The label is a name you choose, never the serial number. Standard library only.
"""

import os
import re
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

ENV = "MONITOR_BACKUPS_DIR"
DEFAULT = "~/monitor-backups"
PROJECT = Path(__file__).resolve().parents[1]
LABEL = re.compile(r"[a-z0-9-]{1,32}")
KINDS = ("flash", "eeprom", "settings", "sessions", "records")
README = """\
This folder holds backups and records of one monitor. KEEP IT PRIVATE.

The files hold the monitor's serial number, its factory calibration and its keys. Do not share them, do not
upload them, do not put them in a git repository. Keep a second copy on another disk you own: some of this
data exists nowhere else.
"""

# Folder names that cloud services use. A name is a hint, not a proof: a folder set up another way is not noticed.
_CLOUD = re.compile(r"(?i)^(dropbox( \(.*\))?|onedrive( ?- ?.*)?|google ?drive|googledrive.*|my drive|icloud ?drive|icloud~?.*|"
                    r"nextcloud|owncloud|pcloud( ?drive)?|megasync|mega|box|box ?sync|box-box|sync\.com|synologydrive|"
                    r"proton ?drive.*|seafile|tresorit.*|jottacloud|yandex\.?disk|creative cloud files.*)$")
_CLOUD_MARKS = (".dropbox", ".dropbox.cache", ".stfolder", ".sync", ".owncloudsync.log", ".nextcloudsync.log")


class PlaceRefused(Exception):
    """The folder, or the label, will not do. Nothing was written."""


def check_label(label: str | None) -> str:
    if not label:
        raise PlaceRefused("give the monitor a label of your own with --unit, for example --unit desk-dell")
    if not LABEL.fullmatch(label):
        raise PlaceRefused("the label may hold small letters, digits and '-', at most 32")
    if re.search(r"[0-9]{6,}|[0-9a-f]{8,}|serial|mac|edid|\bsn\b|imei|uuid", label):  # as ledger.validate
        raise PlaceRefused("the label looks like a serial number or an id: choose a plain name")
    return label


def _is_project(folder: Path) -> bool:
    """A copy of this project without git, such as an unpacked ZIP file."""
    return (folder / "mstarfw" / "src" / "mstarfw").is_dir() and (folder / "fwtool").is_dir()


def _icloud_desktop(home: Path) -> list[Path]:
    """Desktop and Documents, when macOS keeps them in iCloud."""
    cloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    return [home / name for name in ("Desktop", "Documents") if (cloud / name).exists()]


def place_problem(path: Path, home: Path | None = None) -> str | None:
    """Why private files may not go to `path` (existing or not), or None."""
    home = home or Path.home()
    p = Path(path).expanduser().resolve()
    chain = (p, *p.parents)
    for folder in chain:
        if (folder / ".git").exists():
            return f"{p} is inside the git repository {folder}"
        if folder == PROJECT or _is_project(folder):
            return f"{p} is inside a copy of this project ({folder})"
    library = (home / "Library").resolve()
    for cloud in (library / "Mobile Documents", library / "CloudStorage", *(d.resolve() for d in _icloud_desktop(home))):
        if cloud in chain:
            return f"{p} is in a folder that is copied to a cloud service ({cloud})"
    for folder in chain:
        if _CLOUD.match(folder.name) or any((folder / mark).exists() for mark in _CLOUD_MARKS):
            return f"{p} is in a folder that looks copied to a cloud service ({folder})"
    return None


def check_place(path: Path) -> Path:
    if reason := place_problem(path):
        raise PlaceRefused(f"private files may not go there: {reason}")
    return Path(path).expanduser().resolve()


def _me() -> set[int]:
    """The user, and the one who called sudo: reading over HDMI needs root, and the files are still for the caller."""
    ids = {os.getuid()}
    if os.getuid() == 0 and os.environ.get("SUDO_UID", "").isdigit():
        ids.add(int(os.environ["SUDO_UID"]))
    return ids


def _hand_over(path: Path) -> None:
    """What root makes for the caller of sudo belongs to the caller."""
    if os.name == "posix" and os.getuid() == 0:
        uid, gid = (os.environ.get(n, "") for n in ("SUDO_UID", "SUDO_GID"))
        if uid.isdigit() and gid.isdigit():
            os.chown(path, int(uid), int(gid))


def make(folder: Path) -> Path:
    """`folder` and what is missing above it, readable by this user only. An existing folder is checked too."""
    folder = check_place(folder)
    missing = [f for f in (folder, *folder.parents) if not f.exists()]
    for f in reversed(missing):
        f.mkdir(mode=0o700)
        f.chmod(0o700)  # mkdir's mode is cut by the umask
        _hand_over(f)
    if os.name == "posix":
        info = folder.stat()
        if info.st_uid not in _me():
            raise PlaceRefused(f"{folder} belongs to another user")
        if stat.S_IMODE(info.st_mode) & 0o077:
            raise PlaceRefused(f"{folder} can be read by other users of this computer. If it is yours: chmod 700 "
                               f"'{folder}' (a disk that cannot keep files private will not do)")
    return folder


def open_new(path: Path) -> BinaryIO:
    """A new file for this user only. Never over an existing one."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    _hand_over(path)
    return os.fdopen(fd, "wb")


def write_new(path: Path, data: bytes) -> None:
    with open_new(path) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def base(option: Path | str | None = None, env: dict[str, str] | None = None) -> Path:
    """Where all monitors' folders are: the option, else the environment variable, else the default."""
    env = os.environ if env is None else env
    if chosen := (option or env.get(ENV)):
        return check_place(Path(chosen))
    if env.get("PYTEST_CURRENT_TEST"):
        raise PlaceRefused(f"the default folder is refused under pytest; set {ENV}")
    return check_place(Path(DEFAULT))


@dataclass(frozen=True)
class Folder:
    """One monitor's folder. Reading its paths creates nothing."""

    root: Path

    @property
    def label(self) -> str:
        return self.root.name

    def kind(self, name: str) -> Path:
        if name not in KINDS:
            raise ValueError(name)
        return self.root / name

    @property
    def records(self) -> Path:
        return self.root / "records"

    @property
    def sessions(self) -> Path:
        return self.root / "sessions"

    def create(self, name: str) -> Path:
        """Make the folder and its part `name`."""
        make(self.root)
        if not (self.root / "README.txt").exists():
            write_new(self.root / "README.txt", README.encode())
        return make(self.kind(name))


def of(label: str | None, option: Path | str | None = None, env: dict[str, str] | None = None) -> Folder:
    label = check_label(label)
    root = base(option, env) / label
    if root.is_symlink():
        raise PlaceRefused(f"{root} is a link: give the real folder")
    return Folder(root)


def copy_records(source: Path, folder: Folder) -> list[Path]:
    """Copy an existing record folder (ledger.json) into `folder`. The source is only read. Returns the new files."""
    from . import ledger  # here: ledger.py imports pydantic through journal.py

    source = Path(source).expanduser().resolve()
    file = source if source.is_file() else source / ledger.FILE_NAME
    if not file.is_file():
        raise PlaceRefused(f"no {ledger.FILE_NAME} in {source}")
    found = ledger.read(file)
    units = [u["label"] for u in found.units]
    if folder.label not in units:
        raise PlaceRefused(f"those records are for {', '.join(units) or 'no monitor'}, not for {folder.label!r}: "
                           "use the same label")
    if len(units) > 1:
        raise PlaceRefused(f"those records are for more than one monitor ({', '.join(units)}): split them by hand first")
    target = folder.records / ledger.FILE_NAME
    if target.exists():
        raise PlaceRefused(f"{target} exists already and is not replaced")
    folder.create("records")
    write_new(target, file.read_bytes())
    if target.read_bytes() != file.read_bytes():
        raise PlaceRefused(f"the copy {target} does not read back")
    return [target]


def free_bytes(folder: Path) -> int:
    while not folder.exists():
        folder = folder.parent
    return shutil.disk_usage(folder).free
