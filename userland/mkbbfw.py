#!/usr/bin/env python3
"""Put the MAV25 baseband firmware folder into the boot volume, where CommCenter's baseband manager looks for it.

usage: mkbbfw.py IOS_ROOTFS BOOT_TREE [all | NAME...]

BOOT_TREE is the root of the boot volume that init moves to /private/preboot when the iOS volume on the flash is the root
(build.sh FLASHBOOT=1: flashboot/). The folder made in it is

  BOOT_TREE/<boot-manifest-hash>/usr/local/standalone/firmware/Baseband/Mav25

and the files come out of the system volume's /usr/standalone/update/Mav25.Release.bbfw, a zip: by default Info.plist,
Options.plist and xbl_sc.elf; "all" takes every file of it (about 206 MB), or name the files.

Why that folder (iOS 26.6.2, 23G90):
  - libBasebandManager BootControllerLegacy::prepare (0x2a25dd5b4) stat()s capabilities::radio::personalizedFirmwarePath()
    and, when it is missing, ends the boot with "modem boot up failure [Baseband Firmware Path Not Found]".
  - libTelephonyCapabilities personalizedFirmwarePath (0x1cde36d20) is lookupPathForPersonalizedData(1) of MSUDataAccessor,
    plus "/Mav25", the suffix of TelephonyRadiosGetRadio() 18, which libTelephonyUtil gives the hardware model V57
    (vendor 1, so no "/Baseband" in between).
  - MSUDataAccessor's data type 1 is "/usr/local/standalone/firmware/Baseband" under the personalized root, which is
    "/private/preboot/" plus IODeviceTree:/chosen boot-manifest-hash written with "%02X" per byte.
On an iPhone the restore fills this folder from the same zip (BBUEUR25UpdateSource::saveImages).

The default files are the ones read before the kernel's Sahara side asks for anything: BBUpdater sends xbl_sc.elf over the
pbl channel, and the bridge (iokit/Kernel/AnnibaleBaseband.cpp in hackios-xnu-kernel) takes every image and drops it. The
whole set does not fit the boot volume, which stays in memory.
"""
import plistlib
import sys
import zipfile
from pathlib import Path

# hackios-xnu-kernel xnuloader/loader_05_layout_run_kernel.inc: the 48-byte /chosen boot-manifest-hash
BOOT_MANIFEST_HASH = b"annibale".ljust(48, b"\0")
CHIP_ID = 0x001F30E1                    # com.apple.EmbeddedSoftwareRestore.Baseband.ChipId of MAV25
BBFW = "usr/standalone/update/Mav25.Release.bbfw"
FOLDER = "usr/local/standalone/firmware/Baseband/Mav25"
DEFAULT = ("Info.plist", "Options.plist", "xbl_sc.elf")


def folder(boot_tree):
    return Path(boot_tree) / "".join(f"{b:02X}" for b in BOOT_MANIFEST_HASH) / FOLDER


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__.split("\n\n")[1])
    rootfs, boot_tree, wanted = Path(argv[0]), argv[1], argv[2:] or list(DEFAULT)
    with zipfile.ZipFile(rootfs / BBFW) as bbfw:
        names = bbfw.namelist()
        info = plistlib.loads(bbfw.read("Info.plist"))
        chip = int(info.get("com.apple.EmbeddedSoftwareRestore.Baseband.ChipId", "0"), 16)
        if chip != CHIP_ID:
            sys.exit(f"mkbbfw.py: {BBFW} is for chip 0x{chip:x}, not MAV25 (0x{CHIP_ID:x})")
        if wanted == ["all"]:
            wanted = names
        missing = [name for name in wanted if name not in names]
        if missing:
            sys.exit(f"mkbbfw.py: not in {BBFW}: {' '.join(missing)}")
        dest = folder(boot_tree)
        dest.mkdir(parents=True, exist_ok=True)
        size = 0
        for name in wanted:
            data = bbfw.read(name)
            (dest / name).write_bytes(data)
            size += len(data)
    version = info.get("com.apple.EmbeddedSoftwareRestore.Baseband.Version", "?")
    print(f"  baseband firmware {version}: {len(wanted)} files, {size} bytes in {dest.relative_to(boot_tree)}")


if __name__ == "__main__":
    main(sys.argv[1:])
