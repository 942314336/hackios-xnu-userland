#!/usr/bin/env python3
"""Check the MAV25 firmware folder mkbbfw.py puts into the boot volume."""
import importlib.util
import os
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
FOLDER = Path(HASH) / "usr/local/standalone/firmware/Baseband/Mav25"
LOADER = Path(__file__).resolve().parents[2] / "hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc"
spec = importlib.util.spec_from_file_location("mkbbfw", SCRIPT)
mkbbfw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mkbbfw)


def make_rootfs(directory, chip="0x001F30E1", drop=()):
    rootfs = Path(directory) / "rootfs"
    bbfw = rootfs / "usr/standalone/update/Mav25.Release.bbfw"
    bbfw.parent.mkdir(parents=True)
    with zipfile.ZipFile(bbfw, "w") as z:
        z.writestr("Info.plist", plistlib.dumps({
            "com.apple.EmbeddedSoftwareRestore.Baseband.ChipId": chip,
            "com.apple.EmbeddedSoftwareRestore.Baseband.Version": "1.70.01"}))
        z.writestr("Options.plist", b"")
        for name in mkbbfw.IMAGES + ("restorexbl_sc.elf", "pt.mbn"):
            if name not in drop:
                z.writestr(name, b"\x7fELF" + name.encode())
    return rootfs


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


class FirmwareFolderTest(unittest.TestCase):
    def test_plists_as_files_and_images_as_links_into_the_data_volume(self):
        with tempfile.TemporaryDirectory() as directory:
            boot = Path(directory) / "boot"
            self.assertEqual(run(make_rootfs(directory), boot).returncode, 0)
            dest = boot / FOLDER
            self.assertEqual({p.name for p in dest.iterdir()}, set(mkbbfw.PLISTS + mkbbfw.IMAGES))
            self.assertFalse((dest / "Info.plist").is_symlink())
            self.assertEqual(os.readlink(dest / "qdsp6sw.mbn"), "/private/var/annibale/baseband/Mav25/qdsp6sw.mbn")

    def test_out_extracts_the_images_and_copy_puts_them_in_place(self):
        with tempfile.TemporaryDirectory() as directory:
            rootfs, boot, out = make_rootfs(directory), Path(directory) / "boot", Path(directory) / "out"
            self.assertEqual(run(rootfs, boot, "--out", out, "--link", "/elsewhere").returncode, 0)
            self.assertEqual(sorted(p.name for p in out.iterdir()), sorted(mkbbfw.IMAGES))
            self.assertEqual(os.readlink(boot / FOLDER / "tz.mbn"), "/elsewhere/tz.mbn")
            self.assertEqual(run(rootfs, boot, "--copy").returncode, 0)
            self.assertEqual((boot / FOLDER / "tz.mbn").read_bytes(), b"\x7fELFtz.mbn")

    def test_refuses_another_chip_and_an_incomplete_firmware(self):
        with tempfile.TemporaryDirectory() as directory:
            boot = Path(directory) / "boot"
            self.assertNotEqual(run(make_rootfs(directory, chip="0x00012345"), boot).returncode, 0)
            self.assertFalse(boot.exists())
        with tempfile.TemporaryDirectory() as directory:
            result = run(make_rootfs(directory, drop=("shrm.elf",)), Path(directory) / "boot")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("shrm.elf", result.stderr)

    @unittest.skipUnless(LOADER.is_file(), "the loader source is beside this repository only in the workspace")
    def test_hash_is_the_loaders(self):
        match = re.search(r"manifest_hash\[48\] = \{([^}]*)\}", LOADER.read_text())
        self.assertIsNotNone(match)
        values = bytes(int(v, 0) for v in match.group(1).split(",") if v.strip()).ljust(48, b"\0")
        self.assertEqual(values.hex().upper(), HASH)


if __name__ == "__main__":
    unittest.main()
