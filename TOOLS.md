# What's in the toolbox

Every tool worth knowing in run's image, and what it's for. The examples are what
you write after `run`. The first one, in a `.hop` and in a compose file:

```
@to_pdf = @run(*.docx *.xlsx *.pptx soffice --headless --convert-to pdf {file})

HOPPER_PROCESS: ${PROCESSORS}/run.git@v1.0 *.docx *.xlsx *.pptx soffice --headless --convert-to pdf {file}
```

All of them are run on real files each time the image is built, and the build
fails if one doesn't work. They're starting points: each tool's own `--help` has
the rest, and `sudo docker run --rm hopper-run:2026.12 COMMAND --help` shows it.

`sudo docker run --rm hopper-run:2026.12 tools` prints this list with the version of each.

- [Documents and books](#documents-and-books)
- [PDFs and scans](#pdfs-and-scans)
- [Pictures](#pictures)
- [Video](#video)
- [Audio](#audio)
- [Data](#data)
- [Text](#text)
- [Archives](#archives)
- [Hashes and duplicates](#hashes-and-duplicates)
- [For your scripts](#for-your-scripts)

## Documents and books

| Tool | What it does | Example |
|---|---|---|
| `soffice` | LibreOffice without its windows: Word, Excel, PowerPoint and OpenDocument to PDF, or to each other | `*.docx *.xlsx *.pptx soffice --headless --convert-to pdf {file}` |
| `pandoc` | Markdown, HTML, Word, EPUB, LaTeX and many more, each to any other | `*.md pandoc -s {file} -o {stem}.docx` |
| `pdflatex`, `xelatex` | LaTeX to PDF. Pandoc uses it when you ask for a PDF | `*.md pandoc {file} -o {stem}.pdf` |
| `ebook-convert` | Calibre's converter: MOBI, AZW3, EPUB, PDF, DOCX ... | `*.mobi *.azw3 ebook-convert {file} {stem}.epub` |
| `ebook-meta` | reads and sets a book's title, author, cover | `*.epub 'ebook-meta {file} > {stem}.txt'` |
| `ebook-polish` | tidies an EPUB or AZW3 without converting it: smaller pictures, a new cover | `*.epub ebook-polish --smarten-punctuation {file} {name}` |
| `catdoc`, `xls2csv`, `catppt` | the text of old Word, Excel and PowerPoint files | `*.doc 'catdoc {file} > {stem}.txt'` |
| `antiword` | the text of old Word files, laid out | |
| `docx2txt` | the text of a Word file | `*.docx docx2txt {file} {stem}.txt` |
| `groff` | man pages and troff to PDF, HTML or text | |
| `fc-list` | the fonts there are: DejaVu, Liberation, Noto, and colour emoji | |

## PDFs and scans

| Tool | What it does | Example |
|---|---|---|
| `ocrmypdf` | makes a scan searchable, and turns, straightens and cleans its pages | `*.pdf ocrmypdf --rotate-pages --deskew --skip-text {file} {name}` |
| `tesseract` | the text in a picture (English; another language is one more package) | `*.png tesseract {file} {stem}` |
| `pdftotext` | a PDF's text, laid out as on the page | `*.pdf pdftotext -layout {file} {stem}.txt` |
| `pdftoppm` | a PDF's pages as pictures, one file each | `*.pdf pdftoppm -r 150 -png {file} {stem}` |
| `pdfimages` | the pictures inside a PDF, as they are | |
| `pdfinfo`, `pdffonts` | its pages, size, title; the fonts it uses | |
| `pdfunite`, `pdfseparate` | joins PDFs; splits one into pages | `*.pdf pdfseparate {file} {stem}-%03d.pdf` |
| `qpdf` | takes PDFs apart and puts them together without touching the pages: pick, join, turn, unlock, repair. With `--warning-exit-0` a harmless warning isn't a failure | `*.pdf qpdf --warning-exit-0 --rotate=+90 {file} {name}` |
| `gs` | Ghostscript: makes a big PDF small, PostScript to PDF | `*.pdf gs -q -dNOPAUSE -dBATCH -sDEVICE=pdfwrite -dPDFSETTINGS=/ebook -sOutputFile={name} {file}` |
| `pdftk` | fills in forms, stamps and watermarks | |
| `mutool` | MuPDF: draws, cleans and takes apart PDFs, XPS and EPUBs | |
| `pdfgrep` | looks for text in PDFs | |
| `img2pdf` | pictures into a PDF, exactly as they are | `'img2pdf {entry}/*.jpg -o {name}.pdf'` |
| `weasyprint` | a web page (HTML and CSS) to PDF | `*.html weasyprint {file} {stem}.pdf` |
| `unpaper` | cleans up scanned pages: dark edges, specks, crooked text | |
| `ddjvu`, `djvutxt` | DjVu to PDF or pictures; its text | |
| `zbarimg` | reads bar codes and QR codes in a picture | |
| `qrencode` | makes a QR code | `*.txt qrencode -r {file} -o {stem}.png` |

## Pictures

| Tool | What it does | Example |
|---|---|---|
| `magick` | ImageMagick: nearly any picture to nearly any other, resized, cropped, written on | `*.jpg *.png magick {file} -auto-orient -resize '1600x1600>' {name}` |
| `heif-convert` | an iPhone's HEIC to JPG or PNG | `*.heic heif-convert -q 90 {file} {stem}.jpg` |
| `heif-enc` | JPG or PNG to HEIC or AVIF | |
| `rsvg-convert` | SVG to PNG or PDF, quickly | `*.svg rsvg-convert -w 1024 -o {stem}.png {file}` |
| `inkscape` | SVG drawn as Inkscape does, for the ones rsvg-convert gets wrong | `*.svg inkscape {file} -w 1024 -o {stem}.png` |
| `potrace` | a black and white bitmap to SVG | |
| `dot` | Graphviz: a graph written as text to a drawing | `*.dot dot -Tsvg {file} -o {stem}.svg` |
| `exiftool` | reads and changes a picture's data: dates, places, cameras. Also video, PDF and much else | `*.jpg exiftool -gps:all= -o . {file}` |
| | ... and files pictures by the date they were taken | `*.jpg exiftool -o . '-FileName<DateTimeOriginal' -d %Y/%m/%%f.%%e {file}` |
| `exiftran` | turns a JPG the way the camera was held, losing nothing | `*.jpg exiftran -a -o {name} {file}` |
| `exiv2` | reads and changes a picture's data, quicker than exiftool | |
| `jpegoptim` | makes a JPG smaller, losing nothing unless you say how much | `*.jpg 'jpegoptim -q {file} && mv {file} .'` |
| `jpegtran` | turns, crops and rewrites a JPG, losing nothing | `*.jpg 'jpegtran -copy all -progressive {file} > {name}'` |
| `pngquant` | makes a PNG much smaller, with 256 colours | `*.png pngquant --output {name} {file}` |
| `optipng` | makes a PNG a little smaller, losing nothing | `*.png optipng -quiet -out {name} {file}` |
| `gifsicle` | makes a GIF smaller; its frames, size and speed | `*.gif gifsicle -O3 {file} -o {name}` |
| `cwebp`, `dwebp` | to WebP and back | `*.png cwebp -q 80 {file} -o {stem}.webp` |
| `avifenc`, `avifdec` | to AVIF and back | `*.png avifenc {file} {stem}.avif` |
| `cjxl`, `djxl` | to JPEG XL and back. A JPG comes back bit for bit | `*.jpg cjxl {file} {stem}.jxl` |
| `vips`, `vipsthumbnail` | libvips: like ImageMagick, for very big pictures | |
| `dcraw` | a camera's raw file to something else can read | |

## Video

| Tool | What it does | Example |
|---|---|---|
| `ffmpeg` | nearly any video or sound to nearly any other: AV1, H.265, H.264, Opus, AAC ... | `*.mov *.mp4 ffmpeg -i {file} -c:v libsvtav1 -crf 32 -preset 6 -c:a copy {stem}.mkv` |
| | ... or only its sound | `*.mp4 ffmpeg -i {file} -vn -c:a copy {stem}.m4a` |
| | ... or one frame, as a picture | `*.mp4 ffmpeg -ss 1 -i {file} -frames:v 1 {stem}.jpg` |
| `ffprobe` | what's in a video, as text or JSON | `*.mp4 'ffprobe -v error -of json -show_format -show_streams {file} > {stem}.json'` |
| `mediainfo` | what's in a video, to read | `*.mkv 'mediainfo {file} > {stem}.txt'` |
| `mkvmerge` | makes an MKV of tracks, or drops some, without encoding again | `*.mkv mkvmerge -o {name} --audio-tracks eng --subtitle-tracks eng {file}` |
| `mkvextract` | takes tracks, subtitles and chapters out of an MKV | |
| `mkvpropedit` | changes an MKV's title and flags where it is | `*.mkv 'mkvpropedit {file} --set "title={stem}" && mv {file} .'` |
| `AtomicParsley` | an MP4's title, cover and other tags | |

## Audio

| Tool | What it does | Example |
|---|---|---|
| `flac` | to FLAC and back; checks one is whole | `*.flac 'flac -ts {file} && mv {file} .'` |
| `metaflac` | a FLAC's tags and cover | |
| `opusenc`, `opusdec` | to Opus and back | `*.flac opusenc --bitrate 128 {file} {stem}.opus` |
| `lame` | to MP3 | `*.wav lame --quiet -V2 {file} {stem}.mp3` |
| `oggenc`, `oggdec` | to Ogg Vorbis and back | `*.wav oggenc -Q -q 5 {file} -o {stem}.ogg` |
| `wavpack`, `wvunpack` | to WavPack and back | |
| `sox` | cuts, joins, resamples and evens out sound | `*.wav sox {file} {name} norm -1` |
| `loudgain` | works out ReplayGain, so songs play equally loud, and writes it in the tags | `*.flac 'loudgain -q -s e {file} && mv {file} .'` |
| `mp3gain` | the same for MP3, by changing the volume itself | |
| `mp3val` | checks an MP3, and mends it | |
| `id3v2` | an MP3's tags | |
| `shnsplit`, `cuetag` | splits an album in one file by its cue sheet, and tags the pieces | |

## Data

| Tool | What it does | Example |
|---|---|---|
| `jq` | JSON: picks, reshapes, tidies | `*.json 'jq . {file} > {name}'` |
| `yq`, `tomlq` | jq for YAML and TOML | `*.yaml 'yq . {file} > {stem}.json'` |
| `mlr` | Miller: CSV, TSV and JSON, sorted, summed and turned into each other | `*.csv 'mlr --icsv --ojson cat {file} > {stem}.json'` |
| `in2csv` | csvkit: Excel to CSV | `*.xlsx 'in2csv {file} > {stem}.csv'` |
| `csvcut`, `csvgrep`, `csvjoin`, `csvstat` | csvkit: a CSV's columns, rows, joins and sums | `*.csv 'csvstat {file} > {stem}.txt'` |
| `sqlite3` | a CSV into a database, and SQL on it | `*.csv 'sqlite3 {stem}.db ".mode csv" ".import \"{file}\" data"'` |
| `datamash` | sums, means and counts of a table's columns | |
| `xmllint` | tidies and checks XML | `*.xml 'xmllint --format {file} > {name}'` |
| `xmlstarlet` | picks and changes parts of XML | |

## Text

| Tool | What it does | Example |
|---|---|---|
| `gawk` | awk | `*.csv 'gawk -F, "{ print \$1 }" {file} > {stem}.txt'` |
| `sed` | changes lines as they go by | `*.txt 'sed "s/colour/color/g" {file} > {name}'` |
| `grep`, `rg` | the lines that match, or don't | `*.txt 'grep -v "^#" {file} > {name}'` |
| `sort`, `uniq`, `cut`, `tr`, `wc` | GNU's own | `*.txt 'sort -u {file} > {name}'` |
| `iconv`, `recode` | from one character set to another | `*.txt 'iconv -f latin1 -t utf-8 {file} > {name}'` |
| `uchardet` | guesses which character set a file is in | |
| `dos2unix`, `unix2dos` | Windows's line ends to Unix's and back | `*.txt dos2unix -n {file} {name}` |
| `html2text`, `w3m` | a web page as text | `*.html 'w3m -dump {file} > {stem}.txt'` |
| `tidy` | mends HTML | |
| `rename`, `detox`, `convmv` | file names: changed by a pattern, made plain, moved to UTF-8 | |

## Archives

| Tool | What it does | Example |
|---|---|---|
| `tar` | a folder in one file | `'tar -czf {name}.tar.gz -C "$(dirname {entry})" -- {name}'` |
| `7z` | 7-Zip: makes 7z, zip and more, and opens nearly anything | `'7z a -bso0 {name}.7z {entry}'` |
| | ... a folder of pictures as a comic book | `'7z a -bso0 -tzip {name}.cbz {entry}/*.jpg'` |
| `zip`, `unzip` | zip | |
| `unar`, `lsar` | opens rar, zip, 7z and many old kinds, each into a folder; lists them | `*.zip *.7z unar -q {file}` |
| `gzip`, `bzip2`, `xz`, `zstd`, `lz4`, `lzip`, `brotli` | make one file smaller, from quickest to smallest | `*.csv *.json zstd -q -19 {file} -o {name}.zst` |
| `cabextract`, `cpio` | Windows's cab files; cpio | |
| `par2` | spare data to mend a damaged file with | |

## Hashes and duplicates

| Tool | What it does | Example |
|---|---|---|
| `b3sum`, `sha256sum` | a file's hash. BLAKE3 is much quicker | `*.zip 'b3sum --no-names {file} > {name}.b3; mv {file} .'` |
| `hashdeep` | the hashes of a whole folder, to check it against later | |
| `rdfind`, `jdupes` | find files with the same content | |

## For your scripts

| Tool | What it does | Example |
|---|---|---|
| `bash`, `perl`, `python3` | what most scripts are written in | |
| `uv` | runs a Python script with the packages it names in its first lines | |
| `parallel` | one command on many things at once | |
| `sponge`, `chronic`, `ts` | moreutils: writes a file back over itself; silence unless it fails; time stamps | |
| `file` | what kind of file it is, whatever its name says | |
| `xxd`, `bc`, `tree`, `diff`, `patch`, `time` | bytes, sums, a folder drawn, differences | |
| `rsync`, `curl`, `wget` | copies, from here or the internet | |
| `gpg`, `age` | encrypt a file | |
