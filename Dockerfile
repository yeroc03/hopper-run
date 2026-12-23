# hopper-run's toolbox: the image its commands run in, with as many tools for
# working on files as are useful. TOOLS.md lists them, and `tools` in the image
# prints that list. process builds this as hopper-run:<date> the first time it's
# missing, or RUN_IMAGE names one from a registry (README.md, "The toolbox").
#
#   docker build -t hopper-run:2026.12 .
#
# Ubuntu, not the Debian hopper's own image is: its tools are newer, and that's
# what these layers were built and tried on.
#
# To add a tool: a package at the end of the last group, a line in TOOLS.md, and
# if it converts something, a line in image/try-tools. The biggest groups come
# first and change least, so a rebuild (and the pull after it) is mostly the end.
#
# Every group is one RUN that cleans up after itself. No heredocs or cache
# mounts: hopper's own docker command has only the classic builder.

ARG BASE=ubuntu:26.04
FROM ${BASE}
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8 LC_ALL=C.UTF-8

# GNU's own ls, sort, date and the rest: this Ubuntu comes with a rewrite of them.
RUN apt-get update \
 && apt-get install -y --no-install-recommends --allow-remove-essential \
      ca-certificates coreutils-from-gnu coreutils-from-uutils- \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

# -- documents: LibreOffice, without its windows, and fonts ------------------------------------
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui \
      fonts-dejavu fonts-liberation fonts-noto-core fonts-noto-color-emoji fontconfig \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

# -- typesetting: Pandoc, and the LaTeX it makes PDFs with --------------------------------------
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      pandoc texlive-latex-recommended texlive-xetex texlive-fonts-recommended lmodern groff \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

# -- books: Calibre ----------------------------------------------------------------------------
RUN apt-get update \
 && apt-get install -y --no-install-recommends calibre \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

# -- video and audio ---------------------------------------------------------------------------
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ffmpeg mediainfo mkvtoolnix atomicparsley \
      flac lame opus-tools vorbis-tools sox libsox-fmt-all wavpack \
      id3v2 mp3gain mp3val loudgain shntool cuetools \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

# -- pictures ----------------------------------------------------------------------------------
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      imagemagick libvips-tools librsvg2-bin inkscape potrace graphviz \
      libimage-exiftool-perl exiv2 exiftran dcraw \
      libheif-examples libheif-plugin-libde265 libheif-plugin-x265 \
      libheif-plugin-aomdec libheif-plugin-aomenc libavif-bin libjxl-tools webp \
      jpegoptim optipng pngquant gifsicle libjpeg-turbo-progs \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

# -- PDFs and scans ----------------------------------------------------------------------------
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      poppler-utils ghostscript qpdf pdftk-java mupdf-tools img2pdf pdfgrep weasyprint \
      ocrmypdf unpaper tesseract-ocr tesseract-ocr-eng tesseract-ocr-osd \
      djvulibre-bin zbar-tools qrencode \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

# -- text, data, archives and the shell: the group that grows ------------------------------------
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      gawk perl bc xxd file tree time patch diffutils findutils rsync parallel moreutils \
      python3 python3-pip python3-venv curl wget gnupg age \
      rename detox convmv uchardet dos2unix recode ripgrep \
      jq yq miller csvkit datamash xmlstarlet libxml2-utils sqlite3 \
      catdoc antiword docx2txt html2text w3m tidy \
      zip unzip 7zip unar xz-utils zstd bzip2 lz4 lzip brotli cpio cabextract par2 \
      rdfind jdupes hashdeep b3sum \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

# -- Python scripts that name their own packages -------------------------------------------------
ARG UV_VERSION=0.14.0
RUN pip install --no-cache-dir --break-system-packages "uv==${UV_VERSION}" && uv --version

# -- what's here, and that it works: every example in TOOLS.md, on real files, as an ordinary user.
# Nothing may stay in /tmp: what's there would be that user's, and no other could read it.
COPY TOOLS.md _command.py /usr/local/share/hopper-run/
COPY image/tools image/try-tools /usr/local/bin/
RUN chmod a+rx /usr/local/bin/tools /usr/local/bin/try-tools \
 && chmod a+r /usr/local/share/hopper-run/* \
 && tools --check \
 && mkdir -m 777 /tmp/home \
 && setpriv --reuid=nobody --regid=nogroup --clear-groups env HOME=/tmp/home try-tools \
 && find /tmp -mindepth 1 -delete

CMD ["tools"]
