"""Tests for hopper-run in the real toolbox: sudo python3 test_image.py

Every example in the README, in TOOLS.md and in examples/, run by ./process in a real container, on
the files image/try-tools makes. It needs Docker and the image (built from the Dockerfile the first
time, or RUN_IMAGE), and takes a few minutes. test.py is the quick half."""
import importlib.machinery
import importlib.util
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _run

if os.getuid() == 0 and "SUDO_UID" not in os.environ:       # never as root, who can read and do too much
    os.environ.update(SUDO_UID="1026", SUDO_GID="100")
HERE = Path(__file__).resolve().parent
IMAGE = os.environ.get("RUN_IMAGE") or _run.IMAGE


def tools():
    loader = importlib.machinery.SourceFileLoader("tools", str(HERE / "image" / "tools"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("tools", loader))
    loader.exec_module(module)
    return module


def written_for_hop(path):
    """What's in every @name = @run(...) of a file."""
    return re.findall(r"^\s*@\w+\s*=\s*@run\((.*)\)\s*(?://.*)?$", path.read_text(), re.M)


class ImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.root)
        cls.root.chmod(0o755)                                               # sudo's user goes in too
        cls.processor = shutil.copytree(HERE, cls.root / "run", ignore=shutil.ignore_patterns(".git", ".hoppertest", "__pycache__"))
        cls.samples = cls.root / "samples"
        cls.samples.mkdir()
        # as root, with a home of its own, then given to whoever runs this: LibreOffice needs a user it knows
        user = f"{os.environ.get('SUDO_UID', os.getuid())}:{os.environ.get('SUDO_GID', os.getgid())}"
        subprocess.run(["docker", "run", "--rm", "-v", f"{cls.samples}:/samples", IMAGE, "sh", "-c",
                        'mkdir /tmp/s && try-tools --samples /tmp/s && cp -r /tmp/s/. /samples && chown -R "$0" /samples',
                        user], check=True)
        cls.folders = cls.root / "folders"                                  # what {entry} is for
        for path in cls.samples.iterdir():
            if path.is_dir():
                shutil.copytree(path, cls.folders / path.name)
        # a book and its cover, as the README's partner needs them, and one without
        shutil.copy(cls.samples / "pages.pdf", cls.samples / "photo.pdf")

    def run_process(self, *words, samples=None, **env):
        out = self.root / "out"
        shutil.rmtree(out, ignore_errors=True)
        done = subprocess.run([self.processor / "process", samples or self.samples, out, *words], capture_output=True, text=True,
                              env={**os.environ, "RUN_SCRIPTS": str(HERE / "examples" / "scripts"), **env})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        placed = {path.relative_to(out).as_posix(): path for path in sorted(out.rglob("*")) if path.is_file()}
        return done.stdout, placed

    def try_all(self, examples, may_leave=()):
        may_leave = (*may_leave, "another file of this job became")         # clip.mov and clip.mp4 -> clip.mkv
        self.assertTrue(examples)
        for example in examples:
            with self.subTest(example):
                words = shlex.split(example)
                said, placed = self.run_process(*words, samples=self.folders if "{entry}" in words[-1] else None)
                left = [line for line in said.splitlines() if line.startswith("run: left")
                        and not any(name in line for name in may_leave)]
                self.assertEqual(left, [], said)
                self.assertTrue(placed, said)
                self.assertTrue(any(path.stat().st_size for path in placed.values()), said)

    def test_the_tools(self):
        self.try_all([example for *_, example in tools().rows((HERE / "TOOLS.md").read_text()) if example])

    def test_the_readme(self):
        self.try_all([line for line in written_for_hop(HERE / "README.md") if "plain-name" not in line],
                     may_leave=("scan.pdf", "pages.pdf"))                   # books with no cover

    def test_the_stacks(self):
        for path in sorted((HERE / "examples").glob("*.hop")):
            if path.stem != "pictures":
                self.try_all(written_for_hop(path), may_leave=("scan.pdf", "pages.pdf"))

    def test_the_pictures_stack(self):
        """Its commands name no kind: move, in front of them, sends each one its own."""
        to_jpg, to_png, upright = written_for_hop(HERE / "examples" / "pictures.hop")
        self.try_all([f"*.heic {to_jpg}", f"*.svg {to_png}", f"*.jpg {upright}"])

    def test_add_cover(self):
        said, placed = self.run_process("*.pdf", "add-cover")
        self.assertEqual(list(placed), ["photo.pdf"])
        self.assertIn("run: left scan.pdf: the command failed (1): no cover: put a .jpg or .png", said)
        info = subprocess.run(["docker", "run", "--rm", "-v", f"{placed['photo.pdf']}:/a.pdf:ro", IMAGE,
                               "pdfinfo", "-l", "9", "/a.pdf"], capture_output=True, text=True).stdout
        sizes = re.findall(r"Page +\d+ size: +(.*)", info)
        self.assertEqual((len(sizes), len(set(sizes))), (3, 1), info)       # the cover, as big as the two pages

    def test_a_script_with_packages(self):
        songs = self.root / "songs"
        songs.mkdir()
        (songs / "beyoncé - déjà vu.MP3").write_text("la")
        said, placed = self.run_process("*.mp3", "plain-name", samples=songs)
        if "failed to fetch" in said.lower() or "error sending request" in said.lower():
            self.skipTest("no way to PyPI from a container here")
        self.assertEqual(list(placed), ["Beyonce - Deja Vu.mp3"], said)
        self.assertIn("(was beyoncé - déjà vu.MP3)", said)                    # moved: the same file to hopper

    def test_the_image_has_nothing_in_tmp(self):
        said = subprocess.run(["docker", "run", "--rm", IMAGE, "find", "/tmp", "-mindepth", "1"], capture_output=True, text=True)
        self.assertEqual((said.returncode, said.stdout), (0, ""))

    def test_whose_files_and_where(self):
        user = [int(os.environ.get(name, default)) for name, default in (("SUDO_UID", os.getuid()), ("SUDO_GID", os.getgid()))]
        _, placed = self.run_process("*.json", "{ id -un; cat {file}; } > {name}; touch new")
        self.assertEqual((placed["new"].stat().st_uid, placed["new"].stat().st_gid), tuple(user))
        self.assertEqual(oct(placed["new"].stat().st_mode & 0o022), "0o0", "anyone can write to it")
        self.assertEqual(subprocess.run(["docker", "ps", "-q", "--filter", "label=hopper.job=test/test-0001"],
                                        capture_output=True, text=True).stdout, "", "a container was left")


if __name__ == "__main__":
    unittest.main()
