# hopper-run

A hopper processor: runs one command, or one script of yours, on every file.

```
@to_png = @run(*.svg rsvg-convert -w 1024 -o {stem}.png {file})

home.svg  ->  home.png
```

It comes with a toolbox, an image with more than a hundred tools for files in it: ffmpeg,
ImageMagick, LibreOffice, Pandoc, Calibre, OCRmyPDF, jq ... [TOOLS.md](TOOLS.md)
lists them, most with an example. So any of them is a processor, with nothing to
write but its command. hopper does the rest: it never overwrites, sets aside
what fails, with the reason, and keeps the history.

```
process        the executable hopper runs: process INPUT OUTPUT [GLOB...] COMMAND
_command.py    reads the globs and the command, and fills in the blanks
_run.py        runs it for each file, in one container for the job
Dockerfile     the toolbox
TOOLS.md       what's in it
image/         two commands of its own: tools (the list), try-tools (tries every example)
examples/      four stacks to copy, and two scripts
test.py        the tests: python3 test.py. They need no Docker
test_image.py  every example here and in TOOLS.md, in the real image
_simulate.sh   plays hopper when you run process by hand (hopper-processor-template's, as it is)
hopper.toml    what it says about itself, for hopper and hopper-yard's form
```

## Using it

In a `.hop`:

```
stack icons
env   stack.env

$pictures = /volume1/pictures
$svg      = $pictures(_svg)
$png      = $pictures(png)

@run    = run:v1.0
@to_png = @run(*.svg rsvg-convert -w 1024 -o {stem}.png {file})

#icons  = (@to_png +delete +notify)

$svg > #icons > $png
```

In a compose file, the same line follows the processor's address:

```yaml
HOPPER_PROCESS: >-
  ${PROCESSORS}/run.git@v1.0
  *.svg rsvg-convert -w 1024 -o {stem}.png {file}
```

The hopper needs Docker's socket.

Whole stacks to copy and change:

| | |
|---|---|
| [kindle.hop](examples/kindle.hop) | Kindle books become EPUBs. The simplest there is: one command, one hopper |
| [pictures.hop](examples/pictures.hop) | anything dropped in one folder: iPhone photos become JPEGs, drawings become PNGs, sideways photos are turned |
| [albums.hop](examples/albums.hop) | each folder of scanned pages becomes one searchable PDF, in two steps |
| [covers.hop](examples/covers.hop) | a book and its cover become one PDF, with a script |

## What you write

```
[GLOB...] COMMAND
```

**The globs** say which files the command is for: `*.svg`, or several,
`*.mkv *.mp4`. They mean what they do in `move` and `cleanup`: a name in any
folder, whatever its case. A file none of them names is set aside. With no globs,
the command is for every file.

**The command** is run once for each file, with these filled in:

| Blank | Is | For `Trip/IMG 1.jpg` |
|---|---|---|
| `{file}` | the file, with its whole path | `.../Trip/IMG 1.jpg` |
| `{name}` | its name | `IMG 1.jpg` |
| `{stem}` | its name without the extension | `IMG 1` |
| `{suffix}` | the extension, with its dot | `.jpg` |
| `{dir}` | the folder it's in, for finding a file beside it | `.../Trip` |
| `{outdir}` | where the result goes. The command starts there, so a plain name lands in it | |
| `{entry}` | instead of `{file}`: a top-level folder, or file, [as it arrived](#each-file-or-each-arrival) | |

**What the command leaves in the folder it starts in is the result.** It goes
to the output folder, in the subfolder the file came from, with the file's own
date. One file may become several.

## When it needs quotes

A command given word by word, as above, needs none: each word is passed on just
as it is. Put **the whole command in single quotes** when it uses the shell: `>`,
`|`, `;`, `&&`, `$( )`, a wildcard. It's then one line of bash.

```
@pretty = @run(*.json 'jq . {file} > {name}')
@header = @run(*.txt '{ printf "From the desk of Corey Campbell\n"; cat {file}; } > {name}')
@words  = @run(*.pdf 'pdftotext {file} - | tr -s " \n" "\n" | sort -u > {stem}.txt')
```

- **Don't quote a blank.** `{file}` is already safe, whatever the file is called:
  spaces, quotes, `$`, anything. Inside double quotes it works too:
  `"by {stem}"`. Inside single quotes nothing is filled in, as in the shell, so
  jq's `'{name}'` stays jq's.
- **Use double quotes inside**, since single ones would end the command.
- **In a compose file a `$` is written `$$`.** hop does that for you.
- **Every part has to work.** A failure anywhere in a pipe or a group fails the
  file (`bash -e -o pipefail`). `grep` finding nothing counts as one.
- **Some tools fail for a mere warning.** `mkvmerge` and `7z` exit with 1 for one,
  `qpdf` with 3 unless you give it `--warning-exit-0`. If a good result is set aside,
  say which exit is fine:

  ```
  @remux = @run(*.mp4 *.mov 'mkvmerge -q -o {stem}.mkv {file} || [ $? = 1 ]')
  ```

Keep it to one line. Longer than that is [a script](#your-own-scripts), and a
step you'd want to look at, or run again by itself, is another hopper.

## What becomes of each file

| The command | The file |
|---|---|
| works, and leaves a result | is used up: the result is placed, and the original isn't |
| moves it into the results (`mv {file} .`) | is placed too |
| fails | is set aside as it arrived, with the last thing the command said |
| works, but leaves nothing, or only an empty file | is set aside, with that as the reason |

One bad file never stops the others. Nothing leaves your input folder unless the
hopper has the `delete` step.

`mv {file} .` is worth remembering. It's how you

```
// keep the original beside what's made from it
@both   = @run(*.heic 'heif-convert {file} {stem}.jpg && mv {file} .')

// check files: the good ones go on, the bad ones are set aside
@check  = @run(*.flac 'flac -ts {file} && mv {file} .')

// use a tool that changes a file where it is
@louder = @run(*.flac 'loudgain -q -s e {file} && mv {file} .')
```

If you forget it with a tool like the last one, the file is set aside unharmed,
and the reason says what to add. (`gzip`, `bzip2` and `xz` won't touch a file that
way at all: `gzip -c {file} > {name}.gz`.)

## Each file, or each arrival

With `{entry}` instead of `{file}`, the command is run once for each top-level
folder or file that arrived: an album, a comic, a scan. `{name}` is then the
folder's name, and globs name the folder.

```
@to_pdf  = @run('img2pdf {entry}/*.jpg -o {name}.pdf')
@to_cbz  = @run('7z a -bso0 -tzip {name}.cbz {entry}/*.jpg')
@archive = @run('tar -czf {name}.tar.gz -C "$(dirname {entry})" -- {name}')

Holiday 2024/  ->  Holiday 2024.pdf
```

hopper never splits a top-level folder over two jobs, so it's always whole.

## Your own scripts

Put a script in the hopper's data folder, in `scripts`, and call it by its name:

```
/volume1/docker/hopper/books/cover/data/scripts/add-cover

@cover = @run(*.pdf add-cover)
@names = @run(*.mp3 plain-name)
```

- **It's given the file and the folder for results**, then anything you write after
  its name: `add-cover FILE OUTDIR --fit`. If you write a blank yourself, it's
  given exactly what you wrote.
- **Any language**, with a `#!` line. It needn't be executable.
- **It can use every tool in the toolbox**, and the other scripts, by name. In a
  quoted command it's a tool like any other: `'add-title < {file} > {name}'`. A
  script comes before a tool with the same name.
- **A Python script can name its own packages**, and [uv](https://docs.astral.sh/uv/guides/scripts/)
  fetches them the first time: see [plain-name](examples/scripts/plain-name).
- **Each job runs its own copy**, so an edit never changes a job half way through.
  The job's log has the script's sha256.
- **`$XDG_CACHE_HOME`** is a folder that stays from job to job.

**Keep the originals somewhere safe.** A hopper's data folder goes when its stack
is destroyed, and isn't in git. Better still, keep them beside the stack's file
and mount them:

```yaml
environment:
  RUN_SCRIPTS: /config/scripts
volumes:
  - /volume1/docker/hopper-yard/stacks/books/cover:/config:ro      # scripts/ is in here
```

A script sees only its job's files, and none of the stack's variables, so it has no
passwords. One that needs a password, tests, or a version of its own should be
[a processor](https://github.com/yeroc03/hopper-processor-template).

## A file and its partner

The command can look beside its file. This puts a picture in front of the book
of the same name:

```
@cover1 = @run(*.pdf 'img2pdf {dir}/{stem}.jpg -o /tmp/c.pdf; qpdf --warning-exit-0 {file} --pages /tmp/c.pdf {file} -- {name}; rm {dir}/{stem}.jpg')
```

Deleting the picture says it was used up, so it isn't set aside. If the command
fails after that, it's put back. [add-cover](examples/scripts/add-cover) is the
same as a script: it also fits the picture to the book's pages, and says when
there isn't one.

Both have to be in the same job, so they have to arrive together. One folder for
the two is surest.

## The toolbox

Everything runs in one image, `hopper-run:2026.12`: 3.7 GB, or 1.5 GB to pull from a
registry, most of it LibreOffice, Calibre, LaTeX and Inkscape. One container is
started for each job, whatever the number of files, and is gone when the job is.

**Built where it runs**, unless you say otherwise: the first job that finds it
missing builds it, which takes ten minutes or more and needs the internet. That
counts towards the job's time limit (two hours), and several hoppers that miss it at
the same moment each build it, so do it first if you can:

```bash
sudo docker build -t hopper-run:2026.12 /path/to/hopper-run
```

**Or built once, by Gitea**, for amd64 and arm64, and pulled from its registry.
[.gitea/workflows/image.yml](.gitea/workflows/image.yml) does it, and says what to set
up. Then, in the stack's env file:

```
RUN_IMAGE=gitea.lan:3000/hopper-processor/run:2026.12
```

**One date pins every tool**, so a new image can change what all your commands
make. That's why the default names a date, never `latest`, and why the build tries
every example in TOOLS.md and stops if one fails.

**Another image** will do for one hopper, as long as it has a shell, whatever it
starts by itself: a newer ffmpeg from `lscr.io/linuxserver/ffmpeg`, say. Your
scripts work in it too.

**To add a tool**: its package at the end of the Dockerfile's last group, a line in
TOOLS.md, and a new date (`test.py` says where it's written). An example in TOOLS.md
is its test.

## Settings

| Variable | Default | |
|---|---|---|
| `RUN_IMAGE` | `hopper-run:2026.12` | the image commands run in. A name with a `/` in it is pulled |
| `RUN_SCRIPTS` | `/data/scripts` | the folder with your scripts, as the hopper's container sees it |
| `RUN_CPUS` | all | how many CPU cores the commands may use, such as `2` |

For long work (encoding), give the hopper `HOPPER_PROCESS_TIMEOUT_MINUTES: 0`, and
`HOPPER_MAX_FILES: 1` so that a restart does one file again, not all of them.

## By hand

Try a command on a few samples before it goes into a hopper:

```bash
sudo ./process ~/samples ~/out '*.svg' rsvg-convert -w 1024 -o {stem}.png {file}
sudo RUN_SCRIPTS=examples/scripts ./process ~/samples ~/out '*.pdf' add-cover
```

Quote the globs here, or your shell fills them in first. The samples are copied,
never changed. What it finishes ends up in the output folder, never over a file
that's there, and you're told what became of each:

```
== what hopper would do
  placed      home.png (made by process)
  set aside   broken.svg: the command failed (1): Error reading SVG broken.svg: XML parse error ...
  consumed    home.svg: process deleted it
```

It runs in a job folder like hopper's, `.hoppertest` beside `process`, which stays
until the next run for you to look at. `sudo` is for Docker: the command still runs
as you, and the files are yours.

`python3 test.py` runs the tests. `sudo python3 test_image.py` tries every example in
the real image, which takes a few minutes.

## Installing

hopper fetches it. Keep it as `run` in your Gitea's `hopper-processor`
organization, and name it by its address, pinned to a tag you've tried:

```yaml
HOPPER_PROCESS: ${PROCESSORS}/run.git@v1.0 *.svg rsvg-convert -w 1024 -o {stem}.png {file}
```

`PROCESSORS` is the organization's address, in the stack's env file. To upgrade,
change the tag and recreate the hopper: a job already running keeps the copy it
started with. Needs hopper 0.8.0 or later.
