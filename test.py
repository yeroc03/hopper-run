"""Tests for hopper-run: python3 test.py

CommandTests is about reading a command. ProcessTests makes some samples, runs ./process on them
as you would by hand, and looks at what landed in the output folder and what was set aside. docker
is a stand-in that runs the commands on this machine, so neither needs Docker. For that reason no
command here deletes with a wildcard, or a folder: a quote gone wrong must not cost you anything.

test_image.py is the other half: every example in the README and in TOOLS.md, in the real image."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import _command
from _command import Problem, fill, match, read

HERE = Path(__file__).resolve().parent
AWKWARD = "Bob's \"$(echo gone wrong)\" `echo gone wrong` letter [1] $HOME; *.txt"

# docker, as far as run uses it. The "container" is a file with its name. A command in it sees only
# the variables it was given with -e, as in a real one, and the job's folder at its own path.
DOCKER = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
words = sys.argv[1:]
state = Path(os.environ["TEST_STATE"])
with open(state / "calls", "a") as log:
    log.write(json.dumps(words) + "\n")

# The real one says this on every call when hopper's user can't read root's home folder.
try:
    open(os.path.join(os.environ.get("DOCKER_CONFIG") or os.path.expanduser("~/.docker"), "config.json"))
except PermissionError as problem:
    print("WARNING: Error loading config file:", problem, file=sys.stderr)
except OSError:
    pass

def options(rest):
    given = {}
    while rest[0].startswith("-"):
        if rest[0] in ("-d", "--rm", "--init", "-f"):
            given[rest[0]], rest = [""], rest[1:]
        else:
            given.setdefault(rest[0], []).append(rest[1])
            rest = rest[2:]
    return given, rest

if words[:2] == ["image", "inspect"]:
    if words[-1] in os.environ.get("TEST_IMAGES", "hopper-run:2026.12").split():
        print("sha256:0123456789abcdef")
    else:
        sys.exit(f"Error: No such image: {words[-1]}")
elif words[0] == "build":
    print("built")
elif words[0] == "run":
    given, rest = options(words[1:])
    for option, value in (("--user", "HOPPER_USER"), ("--label", "HOPPER_LABEL")):
        if given.get(option) != [os.environ[value]]:
            sys.exit(f"docker stand-in: {option} isn't ${value}")
    if f"{os.environ['HOPPER_JOB_DIR']}:{os.environ['HOPPER_JOB_DIR']}" not in given["-v"]:
        sys.exit("docker stand-in: the job folder isn't mounted at its own path")
    if "TEST_START_FAILS" in os.environ:
        sys.exit(os.environ["TEST_START_FAILS"])
    (state / given["--name"][0]).touch()
elif words[0] == "exec":
    given, rest = options(words[1:])
    if not (state / rest[0]).exists():
        sys.exit(f"Error response from daemon: No such container: {rest[0]}")
    if "-u" in given:
        sys.exit(0)                         # as root, in the container: never here
    env = {"PATH": os.environ["PATH"], "TEST_STATE": str(state), "TMPDIR": str(state.parent / "tmp")}
    env.update(pair.split("=", 1) for pair in given.get("-e", []))
    os.chdir(given.get("-w", ["/"])[0])
    os.umask(0)                             # as docker exec may: docker run has 022
    os.execvpe(rest[1], rest[1:], env)
elif words[0] == "inspect":
    sys.exit(0 if (state / words[1]).exists() else "Error: No such object")
elif words[0] == "rm":
    (state / words[-1]).unlink()
'''


class CommandTests(unittest.TestCase):
    def line(self, *words, scripts=()):
        return read(words, lambda name: name in scripts).line

    def refused(self, *words):
        with self.assertRaises(Problem) as problem:
            read(words)
        return str(problem.exception)

    def test_globs_then_the_command(self):
        command = read(["*.json", "Season 1/*.txt", "jq . {file} > {name}"])
        self.assertEqual(command.globs, ["*.json", "Season 1/*.txt"])
        self.assertEqual(command.line, 'jq . "$file" > "$name"')
        self.assertEqual(command.each, "file")

    def test_no_globs_is_every_file(self):
        self.assertEqual(read(["jq . {file} > {name}"]).globs, [])
        self.assertEqual(read(["", "jq . {file} > {name}"]).globs, [])          # an empty field of a form

    def test_a_command_with_a_wildcard_in_it_is_still_the_command(self):
        command = read(["img2pdf {entry}/*.jpg -o {name}.pdf"])
        self.assertEqual((command.globs, command.each), ([], "entry"))
        self.assertEqual(command.line, 'img2pdf "$entry"/*.jpg -o "$name".pdf')

    def test_word_by_word_each_word_is_itself(self):
        self.assertEqual(self.line("*.svg", "rsvg-convert", "-w", "1024", "-o", "{stem}.png", "{file}"),
                         'rsvg-convert -w 1024 -o "$stem".png "$file"')
        self.assertEqual(self.line("pandoc", "--metadata=title=A $5 book; really", "{file}"),
                         "pandoc '--metadata=title=A $5 book; really' \"$file\"")

    def test_a_script_gets_the_file_and_the_folder(self):
        self.assertEqual(self.line("*.pdf", "add-cover", "--fit", "two words", scripts=["add-cover"]),
                         "add-cover \"$file\" \"$outdir\" --fit 'two words'")
        self.assertEqual(self.line("add-cover", "{entry}", scripts=["add-cover"]), 'add-cover "$entry"')

    def test_blanks_in_double_quotes_and_in_none(self):
        self.assertEqual(fill('a "by {stem}, {name}" {suffix}'), ('a "by ${stem}, ${name}" "$suffix"',
                                                                 {"stem", "name", "suffix"}))
        self.assertEqual(fill('x="$(basename "{file}")"')[0], 'x="$(basename "${file}")"')
        self.assertEqual(fill('x="$(basename {file})"')[0], 'x="$(basename "$file")"')
        self.assertEqual(fill('x="`basename {file}` {stem}"')[0], 'x="`basename "$file"` ${stem}"')

    def test_other_braces_are_the_tools(self):
        for text in ("awk '{print $1}' {file}", "jq '{name, id}' {file}", r"sed $'s/\'{name}/x/' {file}",
                     "{ cat {file}; }", r"echo \{file} {file}", "true {file} # {name}'s"):
            line, used = fill(text)
            self.assertEqual(line, text.replace(" {file}", ' "$file"'), text)
            self.assertEqual(used, {"file"}, text)

    def test_blanks_as_the_shell_writes_them(self):
        self.assertEqual(fill('img2pdf "${file%.*}.jpg" -o $stem.pdf'), ('img2pdf "${file%.*}.jpg" -o $stem.pdf',
                                                                       {"file", "stem"}))
        self.assertEqual(fill("echo $filed ${names}")[1], set())

    def test_awkward_names_in_a_real_shell(self):
        for text, printed in (("printf '%s' {file}", AWKWARD), ('printf "%s" "<{file}>"', f"<{AWKWARD}>"),
                              ('x="$(printf "%s" "{file}")"; printf "%s" "$x"', AWKWARD),
                              ('printf "%s" "`printf %s {file}`"', AWKWARD),
                              ('(for i in 1 2; do printf "%s" "$i{file}"; done)', f"1{AWKWARD}2{AWKWARD}")):
            said = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", fill(text)[0]],
                                  env={"PATH": os.environ["PATH"], "file": AWKWARD}, capture_output=True, text=True)
            self.assertEqual((said.stdout, said.stderr), (printed, ""), text)

    def test_what_is_refused_says_what_to_write(self):
        for words, says in (
                ([], "there's no command"),
                (["*.svg"], "no command after *.svg"),
                (["cat *.txt > all.txt"], "was read as a glob"),
                (["jq . x > y"], "never says which file"),
                (["jq"], "jq isn't one of your scripts"),
                (["*.txt", "sort", "{file}", ">", "{name}"], "goes in quotes"),
                (["{printf From", "the", "desk", "{file}} > {name}"], "a quote inside it ended it early"),
                (["grep '{file}' x"], "inside single quotes"),
                (["cp {file} {output}"], "{output} isn't one of run's blanks"),
                (["cp", "{file}", "{parent}/x"], "{parent} isn't one of run's blanks"),
                (["cp {file} {mtime:%Y}/"], "{mtime:%Y} isn't one of run's blanks"),
                (["tar -cf {name}.tar {entry} {file}"], "not both"),
                (["--help", "{file}"], "can't be a command's name")):
            self.assertIn(says, self.refused(*words), words)

    def test_globs_are_hoppers(self):
        for path, glob, matches in (
                ("a.jpg", "*.jpg", True), ("Album/CD1/a.JPG", "*.jpg", True), ("a.jpeg", "*.jpg", False),
                ("Album/CD1/a.jpg", "CD1/*.jpg", True), ("Album/CD1/a.jpg", "Album/*.jpg", False),
                ("a.jpg", "/*.jpg", True), ("Album/a.jpg", "/*.jpg", False), ("x/Sample/b/c", "Sample/**", True),
                ("b.txt", "[ab]*.txt", True), ("c.txt", "[!ab]*.txt", True), ("a[1].txt", "a[[]1].txt", True)):
            self.assertEqual(match(path, glob), matches, (path, glob))

    def test_globs_against_hoppers_own_code(self):
        try:
            from hopper.spec import rules
            rules.match("a", "a")
        except (ImportError, TypeError, AttributeError):
            self.skipTest("hopper isn't installed here, or this Python is older than 3.13")
        paths = ["a", "a.jpg", "A.JPG", "x/a.jpg", "x/y/a.jpg", "Sample", "Sample/a", "x/Sample/y/a", "x/sample.mkv",
                 "[1].txt"]
        globs = ["*", "**", "*.jpg", "/*.jpg", "x/*.jpg", "/x/**", "x/**/a.jpg", "Sample/**", "**/a", "*sample.*", "?",
                 "[ab]*", "[!a]*", "", "/", "x/", "[[]1].txt", "/**/*.jpg"]
        for path in paths:
            for glob in globs:
                self.assertEqual(match(path, glob), rules.match(path, glob), (path, glob))


class ProcessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        # A copy, so a test never empties the .hoppertest you're looking at. A space, on purpose.
        self.processor = shutil.copytree(HERE, self.root / "my processor", ignore=shutil.ignore_patterns(
            ".git", ".hoppertest", "__pycache__"))
        self.job = self.processor / ".hoppertest"
        self.samples, self.output, self.scripts = (self.root / name for name in ("samples", "output", "scripts"))
        self.state = self.root / "docker"
        self.state.mkdir()
        (self.root / "tmp").mkdir()                     # the "container's" /tmp
        docker = self.root / "bin" / "docker"
        docker.parent.mkdir()
        docker.write_text(DOCKER)
        docker.chmod(0o755)

    def sample(self, name, content="x", when=None):
        path = self.samples / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        if when:
            os.utime(path, (when, when))
        return path

    def script(self, name, content, mode=0o755):
        self.scripts.mkdir(exist_ok=True)
        (self.scripts / name).write_text(content)
        (self.scripts / name).chmod(mode)

    def run_process(self, *arguments, exits=0, to="output", **env):
        """./process SAMPLES OUTPUT [arguments]. What it printed is in .stdout and .stderr."""
        self.output = self.root / to
        by_hand = {name: value for name, value in os.environ.items()
                   if not name.startswith(("HOPPER_", "SUDO_", "RUN_"))}
        by_hand.update(PATH=f"{self.root / 'bin'}:{os.environ['PATH']}", TEST_STATE=str(self.state),
                       RUN_SCRIPTS=str(self.scripts), **env)
        result = subprocess.run([self.processor / "process", self.samples, self.output, *arguments],
                                env=by_hand, capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, exits, result.stdout + result.stderr)
        self.assertEqual([path.name for path in self.state.iterdir() if path.name != "calls"], [],
                         "the container was left running")
        self.assertFalse((self.job / "tmp" / "run").exists(), "run left its own files behind")
        return result

    def placed(self):
        """What's in the output folder now: path -> content."""
        return {path.relative_to(self.output).as_posix(): path.read_text()
                for path in sorted(self.output.rglob("*")) if path.is_file()}

    def became(self, result, what):
        """The files the report says became this ("set aside", "consumed"...): path -> the rest of its line."""
        report = result.stdout.split("== what hopper would do", 1)[1].splitlines()
        lines = [line[12:].strip() for line in report if line.startswith("  ") and line[2:12].strip() == what]
        return dict((line.partition(": ")[0], line.partition(": ")[2]) for line in lines)

    def docker_calls(self, command):
        calls = [json.loads(line) for line in (self.state / "calls").read_text().splitlines()]
        return [call for call in calls if call[0] == command]

    # -- each file ------------------------------------------------------------------------------

    def test_each_file_becomes_its_result(self):
        self.sample("a.txt", "one", when=1_000_000_000)
        self.sample("Notes/Old/b.TXT", "two")
        result = self.run_process("*.txt", "tr a-z A-Z < {file} > {stem}.up")
        self.assertEqual(self.placed(), {"a.up": "ONE", "Notes/Old/b.up": "TWO"})
        self.assertEqual(sorted(self.became(result, "consumed")), ["Notes/Old/b.TXT", "a.txt"])
        self.assertEqual((self.output / "a.up").stat().st_mtime, 1_000_000_000)     # the file's own time
        self.assertIn("run: 2 of 2 done", result.stdout)

    def test_files_no_glob_names_are_left_with_the_reason(self):
        self.sample("a.txt")
        self.sample("b.jpg")
        result = self.run_process("*.txt", "*.md", "cat {file} > {name}.new")
        self.assertEqual(self.became(result, "set aside"), {"b.jpg": "not named by run's globs: *.txt *.md"})

    def test_when_no_file_is_named_nothing_is_started(self):
        self.sample("b.jpg")
        self.run_process("*.txt", "cat {file} > {name}.new")
        self.assertFalse((self.state / "calls").exists())

    def test_a_file_it_fails_on_is_left_and_the_rest_carry_on(self):
        for name, content in (("a", "fine"), ("b", "bad"), ("c", "fine")):
            self.sample(name, content)
        result = self.run_process('cat {file} > {name}.new; if grep -q bad {file}; then echo "it is bad"; exit 3; fi')
        self.assertEqual(sorted(self.placed()), ["a.new", "c.new"])
        self.assertEqual(self.became(result, "set aside"), {"b": "the command failed (3): it is bad"})

    def test_the_reason_says_a_files_name_not_the_jobs_folder(self):
        self.sample("Season 1/a.txt")
        result = self.run_process("echo cannot read {file} >&2; exit 3")
        self.assertEqual(self.became(result, "set aside"),
                         {"Season 1/a.txt": "the command failed (3): cannot read Season 1/a.txt"})

    @unittest.skipIf(os.getuid() == 0, "root can read any folder")
    def test_dockers_own_warning_is_never_the_reason(self):
        home = self.root / "home"
        home.mkdir(mode=0)
        self.addCleanup(home.chmod, 0o755)
        self.sample("a.txt")
        result = self.run_process("test -d {file}", HOME=str(home))
        self.assertEqual(self.became(result, "set aside"), {"a.txt": "the command failed (1)"})
        self.assertNotIn("WARNING", result.stdout + result.stderr)

    def test_a_failure_inside_a_pipe_or_a_group_counts(self):
        self.sample("a")
        for line in ("cat {file}.nope | sort > {name}.new", "{ cat {file}.nope; echo fine; } > {name}.new"):
            self.assertIn("a", self.became(self.run_process(line), "set aside"), line)

    def test_made_nothing_or_only_an_empty_file(self):
        self.sample("a", "content")
        self.assertEqual(self.became(self.run_process("echo hm; true {file}"), "set aside"),
                         {"a": "the command made nothing from it: hm"})
        self.assertEqual(self.became(self.run_process(": {file} > {name}.new"), "set aside"),
                         {"a": "the command made only an empty file from it"})

    def test_an_empty_file_may_become_an_empty_file(self):
        self.sample("a", "")
        self.run_process("cat {file} > {name}.new")
        self.assertEqual(self.placed(), {"a.new": ""})

    def test_a_tool_that_works_in_place_loses_nothing_and_says_what_to_add(self):
        self.sample("a", "aaa")
        for line in ("sed -i s/a/b/ {file}", "tr a b < {file} > {file}.new; mv {file}.new {file}", "mv {file} {file}.old"):
            left = self.became(self.run_process(line), "set aside")
            self.assertIn("&& mv {file} .", left["a"], line)
        self.run_process("sed -i s/a/b/ {file} && mv {file} .")
        self.assertEqual(self.placed(), {"a": "baa"})

    def test_mv_places_the_file_itself(self):
        self.sample("Set/a", "aaa")
        result = self.run_process("wc -c < {file} > {name}.size; mv {file} .")     # the original and something new
        self.assertEqual(self.placed(), {"Set/a": "aaa", "Set/a.size": "3\n"})
        self.assertEqual(self.became(result, "consumed"), {})
        self.assertEqual(sorted(self.became(result, "placed")), ["Set/a", "Set/a.size (made by process)"])

    def test_two_files_that_become_one_name(self):
        self.sample("a.jpg", "jpg")
        self.sample("a.png", "png")
        result = self.run_process("cat {file} > {stem}.pdf; echo it went well")
        self.assertEqual(self.placed(), {"a.pdf": "jpg"})
        self.assertEqual(self.became(result, "set aside"), {"a.png": "another file of this job became a.pdf already"})

    def test_awkward_names(self):
        self.sample(f"{AWKWARD}/{AWKWARD}", "safe")
        self.sample("-n", "safe")
        self.run_process('cat {file} > {outdir}/{name}; [[ "{name}" == "$name" ]]')
        self.assertEqual(self.placed(), {f"{AWKWARD}/{AWKWARD}": "safe", "-n": "safe"})

    # -- a file and its partner -------------------------------------------------------------------

    def test_a_partner_is_found_beside_it_and_used_up(self):
        for name in ("Shelf/Dune.pdf", "Shelf/Dune.jpg", "Emma.pdf"):
            self.sample(name, name)
        result = self.run_process("*.pdf", "cat {dir}/{stem}.jpg {file} > {name}; unlink {dir}/{stem}.jpg")
        self.assertEqual(self.placed(), {"Shelf/Dune.pdf": "Shelf/Dune.jpgShelf/Dune.pdf"})
        self.assertEqual(list(self.became(result, "set aside")), ["Emma.pdf"])
        self.assertEqual(sorted(self.became(result, "consumed")), ["Shelf/Dune.jpg", "Shelf/Dune.pdf"])

    def test_a_partner_is_put_back_when_the_command_then_fails(self):
        self.sample("a.pdf")
        self.sample("a.jpg", "cover")
        self.sample("b.pdf")
        result = self.run_process("*.pdf", "unlink {dir}/a.jpg; false {file}")
        self.assertEqual(sorted(self.became(result, "set aside")), ["a.jpg", "a.pdf", "b.pdf"])

    def test_a_partner_used_up_isnt_put_back_by_a_later_failure(self):
        self.sample("a.pdf", "good")
        self.sample("a.jpg", "cover")
        self.sample("b.pdf", "bad")
        result = self.run_process("*.pdf", "grep good {file} > {name}; unlink {dir}/a.jpg")
        self.assertEqual(sorted(self.became(result, "consumed")), ["a.jpg", "a.pdf"])
        self.assertEqual(sorted(self.became(result, "set aside")), ["b.pdf"])

    # -- each arrival ------------------------------------------------------------------------------

    def test_each_arrival_a_folder_or_a_file(self):
        self.sample("Trip 1.0/1.jpg", "1")
        self.sample("Trip 1.0/more/2.jpg", "2")
        self.sample("notes.txt", "n")
        result = self.run_process("find {entry} -type f -printf '%f\\n' | sort > {stem}{suffix}.list")
        self.assertIn("run: for each entry", result.stdout)
        self.assertEqual(self.placed(), {"Trip 1.0.list": "1.jpg\n2.jpg\n", "notes.txt.list": "notes.txt\n"})
        self.assertEqual(sorted(self.became(result, "consumed")), ["Trip 1.0/1.jpg", "Trip 1.0/more/2.jpg", "notes.txt"])

    def test_an_arrival_it_fails_on_is_left_whole(self):
        self.sample("Set/1", "1")
        self.sample("Set/sub/2", "2")
        self.sample("Other/1", "1")
        result = self.run_process("unlink {entry}/1; [[ {name} == Other ]] && echo ok > {name}.done")
        self.assertEqual(self.placed(), {"Other.done": "ok\n"})
        self.assertEqual(self.became(result, "set aside"), {"Set/1": "the command failed (1)",
                                                            "Set/sub/2": "the command failed (1)"})

    def test_globs_name_an_arrival_by_its_own_name(self):
        self.sample("Album A/1.flac")
        self.sample("Other/1.flac")
        result = self.run_process("Album*", "ls {entry} > {name}.txt")
        self.assertEqual(list(self.placed()), ["Album A.txt"])
        self.assertEqual(self.became(result, "set aside"), {"Other/1.flac": "not named by run's globs: Album*"})

    # -- scripts --------------------------------------------------------------------------------------

    def test_a_script_by_its_name(self):
        self.sample("a.txt", "one")
        self.script("shout", '#!/bin/bash\n{ tr a-z A-Z < "$1"; echo "$3"; } > "$2/$(basename "$1")"\n')
        result = self.run_process("shout", "and more")
        self.assertEqual(self.placed(), {"a.txt": "ONEand more\n"})
        self.assertIn(f"run: shout is {self.scripts / 'shout'}, sha256 ", result.stdout)

    def test_a_script_in_a_line_and_one_that_isnt_executable(self):
        self.sample("a.txt", "one")
        self.script("wrap", "#!/bin/sh\nhelper\ncat -\nhelper\n", mode=0o644)
        self.script("helper", "#!/usr/bin/env python3\nprint('--')\n", mode=0o600)
        self.run_process("wrap < {file} > {name}")
        self.assertEqual(self.placed(), {"a.txt": "--\none--\n"})

    def test_a_script_comes_before_a_tool_of_the_same_name(self):
        self.sample("a.txt", "one")
        self.script("sort", "#!/bin/sh\necho mine\n")
        self.run_process("sort {file} > {name}")
        self.assertEqual(self.placed(), {"a.txt": "mine\n"})

    def test_a_script_that_isnt_there(self):
        self.sample("a.txt")
        self.assertIn(f"shuot isn't one of your scripts ({self.scripts})", self.run_process("shuot", exits=1).stderr)

    # -- the toolbox -----------------------------------------------------------------------------------

    def test_one_container_for_the_whole_job(self):
        for name in "abc":
            self.sample(name)
        self.run_process("cat {file} > {name}.new", RUN_CPUS="2")
        (started,) = self.docker_calls("run")
        self.assertIn("hopper-run:2026.12", started)
        self.assertEqual(started[started.index("--cpus") + 1], "2")

    def test_a_home_of_its_own(self):
        """Not the image's /tmp: whatever made the image may have left things there that this user can't
        read. LibreOffice waits for ever when it can't make its settings folder."""
        self.sample("a")
        self.run_process('[ -O "$HOME" ] && ls -A "$HOME" > {name}.has; echo "$HOME" > {name}.home')
        home = Path(self.placed()["a.home"].strip())
        self.assertEqual((home.parent, self.placed()["a.has"]), (self.root / "tmp", ""))

    def test_results_are_no_more_open_than_hoppers_own_files(self):
        self.sample("a")
        umask = os.umask(0o027)
        self.addCleanup(os.umask, umask)
        self.run_process("mkdir sub; cat {file} > sub/{name}")
        self.assertEqual([oct((self.output / name).stat().st_mode & 0o777) for name in ("sub", "sub/a")],
                         ["0o750", "0o640"])

    def test_what_a_command_can_see(self):
        self.sample("a")
        self.run_process("env | cut -d= -f1 | sort > {name}.env; : {file}", SECRET="x", TZ="America/New_York")
        seen = self.placed()["a.env"].split()
        self.assertNotIn("SECRET", seen)
        for name in ("TZ", "HOPPER_JOB", "HOPPER_JOB_DIR", "XDG_CACHE_HOME", "UV_CACHE_DIR", "TMPDIR", "outdir"):
            self.assertIn(name, seen)

    def test_the_cache_stays_from_job_to_job(self):
        self.sample("a")
        self.run_process('cat {file} >> "$XDG_CACHE_HOME/seen"; cat "$XDG_CACHE_HOME/seen" > {name}', to="one")
        self.assertEqual(self.placed(), {"a": "x"})
        self.run_process('cat {file} >> "$XDG_CACHE_HOME/seen"; cat "$XDG_CACHE_HOME/seen" > {name}', to="two")
        self.assertEqual(self.placed(), {"a": "xx"})

    def test_the_image(self):
        self.sample("a")
        command = "cat {file} > {name}.new"
        self.assertIn("building hopper-run:2026.12", self.run_process(command, TEST_IMAGES="").stdout)
        self.assertEqual(len(self.docker_calls("build")), 1)
        self.assertIn("pulling gitea.lan/run:2026.12",
                      self.run_process(command, TEST_IMAGES="", RUN_IMAGE="gitea.lan/run:2026.12").stdout)
        self.assertIn("there's no image mine:1", self.run_process(command, exits=1, RUN_IMAGE="mine:1").stderr)
        self.assertEqual(len(self.docker_calls("build")), 1)

    def test_a_toolbox_that_doesnt_start_says_why(self):
        self.sample("a")
        why = "docker: Error response from daemon: pull access denied for gitea.lan/nope"
        for advice in ("Run 'docker run --help' for more information", "See 'docker run --help'."):     # 28, 27
            said = self.run_process("cat {file} > {name}.new", exits=1, RUN_IMAGE="gitea.lan/nope", TEST_IMAGES="",
                                    TEST_START_FAILS=f"Unable to find image locally\n{why}\n\n{advice}")
            self.assertIn(f"run: the toolbox didn't start: {why}\n", said.stderr)

    def test_a_mistake_in_the_command_stops_the_job_once(self):
        self.sample("a")
        self.sample("b")
        result = self.run_process('echo "{file} > {name}', exits=1)
        self.assertEqual(result.stderr.count("the shell can't read that command"), 1)
        self.assertEqual(sorted(self.became(result, "set aside")), ["a", "b"])

    def test_the_toolbox_going_away_stops_the_job(self):
        self.sample("a")
        self.sample("b")
        result = self.run_process("cat {file} > {name}.new; mv $TEST_STATE/hopper-test-0001-run stopped; false", exits=1)
        self.assertIn("the toolbox stopped", result.stderr)
        self.assertFalse(self.output.exists())


class SameEverywhereTests(unittest.TestCase):
    """What's written in more than one place."""

    def test_the_images_name(self):
        image = "hopper-run:2026.12"
        for name in ("_run.py", "process", "hopper.toml", "README.md", "Dockerfile"):
            self.assertIn(image, (HERE / name).read_text(), name)

    def test_the_readme_has_every_blank(self):
        readme = (HERE / "README.md").read_text()
        for name in _command.BLANKS:
            self.assertIn(f"| `{{{name}}}` |", readme)


if __name__ == "__main__":
    unittest.main()
