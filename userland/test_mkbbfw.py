#!/usr/bin/env python3
"""Check the MAV25 firmware folder mkbbfw.py puts into the boot volume."""
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).with_name("mkbbfw.py")
HASH = "616E6E6962616C65" + "00" * 40
LOADER = Path(__file__).resolve().parents[2] / "hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc"


def make_rootfs(directory, chip="0x001F30E1"):
    rootfs = Path(directory) / "rootfs"
    bbfw = rootfs / "usr/standalone/update/Mav25.Release.bbfw"
    bbfw.parent.mkdir(parents=True)
    with zipfile.ZipFile(bbfw, "w") as z:
        z.writestr("Info.plist", plistlib.dumps({
            "com.apple.EmbeddedSoftwareRestore.Baseband.ChipId": chip,
            "com.apple.EmbeddedSoftwareRestore.Baseband.Version": "1.70.01"}))
        z.writestr("Options.plist", b"")
        z.writestr("xbl_sc.elf", b"\x7fELF" + b"x" * 60)
        z.writestr("qdsp6sw.mbn", b"\x7fELF" + b"y" * 60)
    return rootfs


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


class FirmwareFolderTest(unittest.TestCase):
    def test_default_files_under_the_personalized_root(self):
        with tempfile.TemporaryDirectory() as directory:
            boot = Path(directory) / "boot"
            self.assertEqual(run(make_rootfs(directory), boot).returncode, 0)
            dest = boot / HASH / "usr/local/standalone/firmware/Baseband/Mav25"
            self.assertEqual(sorted(p.name for p in dest.iterdir()), ["Info.plist", "Options.plist", "xbl_sc.elf"])
            self.assertEqual((dest / "xbl_sc.elf").read_bytes(), b"\x7fELF" + b"x" * 60)

    def test_all_files(self):
        with tempfile.TemporaryDirectory() as directory:
            boot = Path(directory) / "boot"
            self.assertEqual(run(make_rootfs(directory), boot, "all").returncode, 0)
            dest = boot / HASH / "usr/local/standalone/firmware/Baseband/Mav25"
            self.assertIn("qdsp6sw.mbn", {p.name for p in dest.iterdir()})

    def test_refuses_another_chip_and_unknown_files(self):
        with tempfile.TemporaryDirectory() as directory:
            boot = Path(directory) / "boot"
            self.assertNotEqual(run(make_rootfs(directory, chip="0x00012345"), boot).returncode, 0)
            self.assertFalse(boot.exists())
        with tempfile.TemporaryDirectory() as directory:
            self.assertNotEqual(run(make_rootfs(directory), Path(directory) / "boot", "nothing.mbn").returncode, 0)

    @unittest.skipUnless(LOADER.is_file(), "the loader source is beside this repository only in the workspace")
    def test_hash_is_the_loaders(self):
        text = LOADER.read_text()
        match = re.search(r"manifest_hash\[48\] = \{([^}]*)\}", text)
        self.assertIsNotNone(match)
        values = bytes(int(v, 0) for v in match.group(1).split(",") if v.strip()).ljust(48, b"\0")
        self.assertEqual(values.hex().upper(), HASH)


if __name__ == "__main__":
    unittest.main()
