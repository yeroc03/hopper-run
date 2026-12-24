#!/usr/bin/env python3
"""_run.py: runs one command for every file (or arrival) of a job, in the toolbox.

process starts it as _run.py INPUT OUTPUT [GLOB...] COMMAND. The words after the
two folders are read by _command.py. Then, for each file the globs name, in name
order:

- the command runs in an empty folder of its own, in the toolbox: one container
  for the whole job, which sees the job's folder at its own path;
- it worked, and made something: that goes to OUTPUT, in the subfolder the file
  was in, with the file's modification time. The file is used up (deleted here,
  so hopper records it as consumed), unless the command moved it itself
  (mv {file} .): then it's placed too;
- it failed, made nothing, or made only empty files: what it took from beside
  the file is put back and the file stays, so hopper sets it aside with the
  reason. The others carry on.

An arrival ({entry}) is the same with a top-level folder or file of INPUT.

It exits 0 when every file has been dealt with, however many were left. Anything
wrong with the command itself, or with Docker, stops the job: nothing is placed.
"""
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import _command

IMAGE = "hopper-run:2026.12"                # built from the Dockerfile here when it's missing


class Stop(Exception):
    """The whole job can't go on. The message says why."""


def main(arguments):
    sys.stdout.reconfigure(errors="replace")            # a name that isn't UTF-8 stops nothing
    source, target, words = Path(arguments[0]), Path(arguments[1]), arguments[2:]
    scripts = Scripts(Path(os.environ.get("RUN_SCRIPTS") or "/data/scripts"))
    command = _command.read(words, scripts.has, f"your scripts ({scripts.folder})")
    job = Job(source, target, command)
    print(f"run: for each {command.each}: {command.written}", flush=True)
    if job.things:
        folder = Path(os.environ["TMPDIR"]) / "run"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        quiet_docker()
        try:
            job.hold(folder / "held")
            with Toolbox(scripts.copy(folder / "scripts", command.written), folder / "tmp") as toolbox:
                toolbox.check(command.line)
                for number, thing in enumerate(job.things, 1):
                    say_progress(f"{number} of {len(job.things)}: {thing}")
                    job.do(thing, toolbox, folder / str(number))
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    job.finish()


# -- the job's files ---------------------------------------------------------------------------

class Job:
    """The files of a job, and what becomes of each."""

    def __init__(self, source, target, command):
        self.source, self.target, self.command = source, target, command
        self.files_of = {}                  # thing (a file, or a top-level name) -> its files
        for path in files_under(source):
            file = path.relative_to(source).as_posix()
            thing = file.split("/", 1)[0] if command.each == "entry" else file
            self.files_of.setdefault(thing, []).append(file)
        self.things = [thing for thing in self.files_of if self.named(thing)]
        self.held = {}                      # file -> a second link to it, to put it back with
        self.beside = {}                    # folder -> its files that no command has used up
        for file in self.files():
            self.beside.setdefault(os.path.dirname(file), set()).add(file)
        self.done = 0

    def files(self):
        return [file for files in self.files_of.values() for file in files]

    def named(self, thing):
        return not self.command.globs or any(_command.match(thing, glob) for glob in self.command.globs)

    def hold(self, folder):
        """Link every file a second time: a command that takes one and then fails loses nothing."""
        folder.mkdir()
        for number, file in enumerate(self.files()):
            try:
                os.link(self.source / file, folder / str(number))
                self.held[file] = folder / str(number)
            except OSError:
                return                      # no links here: hopper still has its originals

    def do(self, thing, toolbox, work):
        """Run the command for one thing, and settle what becomes of it."""
        path = self.source / thing
        if not path.exists():
            return                          # another file's command used it up (a cover, by its book)
        arrived = [(self.source / file).stat() for file in self.files_of[thing]]
        before = path.stat()
        work.mkdir()
        folder = path.is_dir()
        code, said = toolbox.run(self.command.line, work, {
            self.command.each: str(path), "name": path.name, "dir": str(path.parent), "outdir": str(work),
            "stem": path.name if folder else path.stem, "suffix": "" if folder else path.suffix})
        said = said.replace(f"{self.source}/", "")[:200]    # the file as its owner knows it
        results = files_under(work)
        inodes = {stat.st_ino for stat in arrived}
        made = [result for result in results if result.stat().st_ino not in inodes]
        if code != 0:
            why = f"the command failed ({code})"
        elif not results and changed(path, before):
            why = ("the command changed it where it is, and put nothing in the results: "
                   "end the command with && mv {file} .")
        elif not results:
            why = "the command made nothing from it"
        elif made == results and any(stat.st_size for stat in arrived) and not any(r.stat().st_size for r in made):
            why = "the command made only an empty file from it"
        else:
            taken = [r for r in results if os.path.lexists(self.place_of(thing, r, work))]
            why = f"another file of this job became {taken[0].relative_to(work)} already" if taken else None
            said = ""                       # the command worked: what it said last isn't why
        if why:
            self.leave(thing, f"{why}: {said}" if said else why)
        else:
            when = max(stat.st_mtime_ns for stat in arrived)
            for result in made:
                os.utime(result, ns=(when, when))
            self.place(thing, results, work)
        shutil.rmtree(work, ignore_errors=True)

    def place_of(self, thing, result, work):
        folder = self.target if self.command.each == "entry" else (self.target / thing).parent
        return folder / result.relative_to(work)

    def place(self, thing, results, work):
        for result in results:
            final = self.place_of(thing, result, work)
            final.parent.mkdir(parents=True, exist_ok=True)
            os.rename(result, final)
        for file in self.files_of[thing]:
            if (self.source / file).exists():
                (self.source / file).unlink()               # used up: it became something new
        for folder in {os.path.dirname(file) for file in self.files_of[thing]}:
            here = set(os.listdir(self.source / folder)) if (self.source / folder).is_dir() else set()
            self.beside[folder] = {file for file in self.beside[folder] if os.path.basename(file) in here}
        self.done += 1

    def leave(self, thing, why):
        """Set a thing aside: put back what its command took or replaced, and say why."""
        for folder in {os.path.dirname(file) for file in self.files_of[thing]}:
            for file in self.beside[folder] & self.held.keys():
                here, held = self.source / file, self.held[file]
                if not os.path.lexists(here) or not os.path.samefile(here, held):
                    here.parent.mkdir(parents=True, exist_ok=True)
                    back = held.with_suffix(".back")
                    os.link(held, back)             # hopper follows a file by its inode, so it has
                    os.replace(back, here)          # to be the same one, not a copy
        print(f"run: left {thing}: {why}", flush=True)
        self.give_reason(thing, why)

    def give_reason(self, thing, why):
        with open(Path(os.environ["HOPPER_JOB_DIR"]) / ".reasons", "a", errors="surrogateescape") as reasons:
            for file in self.files_of[thing]:
                if (self.source / file).exists():
                    reasons.write(f"{escape(file)}\t{escape(why)}\n")

    def finish(self):
        """Say why the files no glob names are left, and how it all went."""
        globs = " ".join(self.command.globs)
        others = [thing for thing in self.files_of if not self.named(thing)]
        for thing in others:
            self.give_reason(thing, f"not named by run's globs: {globs}")
        print(f"run: {self.done} of {len(self.things)} done"
              + (f", {len(others)} not named by {globs}" if others else ""), flush=True)


def changed(path, before):
    """Whether something has happened to a file since before was taken."""
    try:
        now = path.stat()
    except OSError:
        return True
    return ((now.st_ino, now.st_size, now.st_mtime_ns, now.st_ctime_ns)
            != (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns))


# -- your scripts --------------------------------------------------------------------------------

class Scripts:
    """The folder of scripts a command can call by name."""

    def __init__(self, folder):
        self.folder = folder

    def has(self, name):
        return "/" not in name and (self.folder / name).is_file()

    def copy(self, to, written):
        """The job's own copy, so an edit half way through changes nothing. A file with a
        #! line is made executable: one saved from Windows, or over SMB, often isn't."""
        to.mkdir()
        if not self.folder.is_dir():
            return to
        try:
            shutil.copytree(self.folder, to / "copy",
                            ignore=shutil.ignore_patterns(".git", "__pycache__", "@eaDir"))
        except (OSError, shutil.Error) as problem:
            raise Stop(f"can't read your scripts in {self.folder}: {problem}") from None
        to = to / "copy"
        for path in to.iterdir():
            if path.is_file():
                content = path.read_bytes()
                path.chmod(0o755 if content.startswith(b"#!") else 0o644)
                if re.search(rf"(?<![\w./-]){re.escape(path.name)}(?![\w./-])", written):
                    print(f"run: {path.name} is {self.folder / path.name}, "
                          f"sha256 {hashlib.sha256(content).hexdigest()[:16]}", flush=True)
        return to


# -- the toolbox -----------------------------------------------------------------------------------

class Toolbox:
    """One container for the whole job, that runs a line of shell at a time."""

    def __init__(self, scripts, temporary):
        temporary.mkdir()
        self.image = os.environ.get("RUN_IMAGE") or IMAGE
        self.name = f"{os.environ['HOPPER_CONTAINER']}-run"
        self.scripts = scripts
        umask = os.umask(0o022)
        os.umask(umask)                                                  # the only way to read it
        self.umask = f"{umask:04o}"
        self.cache = Path(os.environ["HOPPER_WORKSPACE"]) / "cache"      # stays from job to job
        self.cache.mkdir(parents=True, exist_ok=True)
        self.env = {
            "TMPDIR": str(temporary),
            "XDG_CACHE_HOME": str(self.cache), "UV_CACHE_DIR": str(self.cache / "uv"),
            "UV_PYTHON_INSTALL_DIR": str(self.cache / "uv-python"),
            **{name: os.environ[name] for name in ("TZ", "HOPPER_NAME", "HOPPER_JOB", "HOPPER_JOB_DIR",
                                                   "HOPPER_DRY_RUN") if name in os.environ}}

    def __enter__(self):
        self.find_image()
        job, cpus = os.environ["HOPPER_JOB_DIR"], os.environ.get("RUN_CPUS")
        # tail does nothing until the container is removed; any image has it, whatever its entrypoint.
        started = docker("run", "-d", "--rm", "--init", "--user", os.environ["HOPPER_USER"],
                         "--name", self.name, "--label", os.environ["HOPPER_LABEL"],
                         *(["--cpus", cpus] if cpus else []),
                         "-v", f"{job}:{job}", "-v", f"{self.cache}:{self.cache}",
                         *flags("-e", self.env), "--entrypoint", "tail", self.image, "-f", "/dev/null")
        if started.returncode:
            # docker ends with where its help is, which isn't why
            said = re.sub(r"(?m)^(Run|See) 'docker .*--help'.*$", "", started.stderr)
            raise Stop(f"the toolbox didn't start: {last_line(said)}")
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
        try:
            self.look_inside()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        docker("rm", "-f", self.name)

    def find_image(self):
        """Build the image when it's a local name that isn't there yet. One with a registry
        in its name is pulled by docker run."""
        found = docker("image", "inspect", "--format", "{{.Id}}", self.image)
        if found.returncode == 0:
            print(f"run: in {self.image} ({found.stdout.strip()[:19]})", flush=True)
        elif "no such image" not in found.stderr.lower():
            raise Stop(f"can't use Docker: {last_line(found.stderr)}")
        elif "/" in self.image:
            print(f"run: pulling {self.image}", flush=True)
            say_progress(f"pulling {self.image}")
        elif self.image == IMAGE:
            print(f"run: building {self.image}: the first time only, and it takes a while", flush=True)
            say_progress(f"building {self.image}")
            here = Path(__file__).resolve().parent
            if subprocess.run(["docker", "build", "-t", self.image, str(here)]).returncode:
                raise Stop(f"{self.image} couldn't be built: see the job's log")
        else:
            raise Stop(f"there's no image {self.image} on this machine (one from a registry has a / in its name)")

    def look_inside(self):
        """The image's PATH, with your scripts in front, the best shell it has, and a home folder."""
        said = docker("exec", self.name, "sh", "-c",
                      'echo "$PATH"; mktemp -d || echo /tmp; command -v bash || command -v sh')
        lines = said.stdout.split("\n")
        if said.returncode or len(lines) < 3:
            raise Stop(f"{self.image} has no shell to run a command in: {last_line(said.stderr)}")
        # A new, empty home. The image's /tmp may hold settings from when it was made, which this user
        # can't read, and LibreOffice then waits for ever. It won't start for a user nobody has heard
        # of either, so it's given a name. (No matter if that fails.)
        self.env["HOME"] = lines[1]
        user, group = os.environ["HOPPER_USER"].split(":")
        docker("exec", "-u", "0", self.name, "sh", "-c",
               'grep -q "^[^:]*:[^:]*:$1:" /etc/passwd || echo "hopper:x:$1:$2::$3:/bin/sh" >> /etc/passwd',
               "sh", user, group, self.env["HOME"])
        self.env["PATH"] = f"{self.scripts}:{lines[0]}"
        self.shell = [lines[2], "-e"]
        if docker("exec", self.name, *self.shell, "-o", "pipefail", "-c", ":").returncode == 0:
            self.shell += ["-o", "pipefail"]                    # a failure anywhere in a | b | c

    def check(self, line):
        """Stop at a mistake in the line's syntax, once, rather than at every file."""
        said = docker("exec", self.name, self.shell[0], "-n", "-c", line)
        if said.returncode:
            raise Stop(f"the shell can't read that command: {last_line(said.stderr)}")

    def run(self, line, folder, blanks):
        """Run the line in a folder. (its exit code, the last line it printed)."""
        last = ""
        # docker exec may start with no umask, and what's made would be anyone's to change: use hopper's
        with subprocess.Popen(["docker", "exec", "-w", str(folder), *flags("-e", {**self.env, **blanks}), self.name,
                               "sh", "-c", 'umask "$0"; exec "$@"', self.umask, *self.shell, "-c", line],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
            for said in child.stdout:
                text = said.decode("utf-8", "replace")
                sys.stdout.write(text)
                sys.stdout.flush()
                last = last_line(text) or last
        if child.returncode and docker("inspect", self.name).returncode:
            raise Stop("the toolbox stopped while the command ran (out of memory?)")
        return child.returncode, last


def quiet_docker():
    """hopper runs this as a user who can't read root's home folder, and docker says so at every
    call, among the command's own words. Give it a folder where there's nothing to read."""
    if "DOCKER_CONFIG" not in os.environ:
        try:
            open(os.path.expanduser("~/.docker/config.json")).close()
        except PermissionError:
            os.environ["DOCKER_CONFIG"] = os.environ["TMPDIR"]
        except OSError:
            pass                            # it isn't there: docker says nothing about that


def docker(*words):
    try:
        return subprocess.run(["docker", *words], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise Stop("there's no docker command here") from None


# -- small things ------------------------------------------------------------------------------------

def flags(flag, pairs):
    """-e A=1 -e B=2 ..."""
    return [word for name, value in pairs.items() for word in (flag, f"{name}={value}")]


def files_under(root):
    found = []
    for folder, dirs, names in os.walk(root):
        dirs.sort()
        found += [Path(folder) / name for name in sorted(names)
                  if (Path(folder) / name).is_file() and not (Path(folder) / name).is_symlink()]
    return found


def last_line(text):
    lines = [line.strip() for line in re.split(r"[\r\n]", text) if line.strip()]
    return lines[-1] if lines else ""


def escape(text):
    return text.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n")


def say_progress(text):
    (Path(os.environ["HOPPER_JOB_DIR"]) / ".progress").write_text(text + "\n", errors="replace")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (_command.Problem, Stop) as problem:
        sys.exit(f"run: {problem}")
