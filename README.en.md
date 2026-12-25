<p align="center">
  <img src="frontend/public/brand-lockup.png" alt="Video Archive Manager" width="320">
</p>

<p align="center"><a href="README.md">繁體中文</a> ｜ <a href="README.zh-CN.md">简体中文</a> ｜ <b>English</b></p>

# Video Archive Manager (VAM)

VAM is a self-hosted manager for large video and photo collections spread across local drives and a NAS.

It runs in the browser, so it works on a desktop, a phone or a tablet without installing a client on each device.

Tested at:

- **30,000+ videos**
- **730 people**
- **160,000+ photos**
- spread across 8 local drives and a NAS

> VAM manages your own files. It **contains and provides no media**.
>
> The interface is available in **Traditional Chinese, Simplified Chinese and English**; each account picks its own from the account menu at the top right.

<p align="center"><img src="screenshots/en/home.jpg" alt="Home: people grouped into categories, each category with its own card shape" width="900"></p>

<sub>Every screenshot on this page comes from a demo library: the people and photos are fictional and AI-generated.</sub>

---

## Core idea

VAM is organised around **people** (角色).

Each person is a folder that can hold:

- videos and photos
- a profile (`person_info.json`, stored next to the files, so moving the folder moves the data)
- social links and tags
- watch history, favourites, titles and release dates

New downloads land in an **inbox** (待分類) first. Once you have checked them, you file them to a person; watch history, titles and the rest move with the files, so nothing has to be redone.

---

# Features

## Browsing and watching

- **Custom categories**: the home page shows people by category, and each category picks its card shape (round, 16:9, 4:5, 9:16) and whether to use cover art.
- **Sorting and filters**: by name, file size, date added or release date; quick filters for **unwatched** and **favourites**.
- **Library-wide search**: find a video by file name or product code; differences in letter case or hyphenation still match.
- **Contact sheets**: frames from across a video gathered into one image, so you know what is in it without playing it through. You can also pick clip ranges straight from the sheet.
- **Cover art**: understands the Kodi / Jellyfin convention of `<name>-poster.jpg` (portrait) and `<name>-fanart.jpg` (landscape), and picks whichever fits the card's shape.
- **Player**: external subtitles (SRT / ASS / VTT, with bilingual subtitles merged automatically), watch history, notes, manual titles, remembered volume and keyboard shortcuts.

<table>
  <tr>
    <td width="50%"><img src="screenshots/en/character-videos.jpg" alt="A person's videos"></td>
    <td width="50%"><img src="screenshots/en/contact-sheet.jpg" alt="Contact sheet"></td>
  </tr>
  <tr>
    <td align="center">A person's videos: covers, watched and favourite marks, filters and sorting</td>
    <td align="center">Contact sheet: see what is in a video without watching it</td>
  </tr>
</table>

<p align="center"><img src="screenshots/en/player.jpg" alt="Player: edit the title and notes while watching" width="800"></p>

## Photos

- A photo wall for each person, sorted by date, name, file size or **visual similarity** (composition and colour), with an album view as well.
- Thumbnails are generated and cached by the server; the original only loads when you open a photo.
- **On phones**: swipe up and down between photos, pinch to zoom, and a layout rebuilt for touch.

<table>
  <tr>
    <td width="40%"><img src="screenshots/en/character-profile.jpg" alt="A person's profile and photo wall"></td>
    <td width="40%"><img src="screenshots/en/albums.jpg" alt="Albums from subfolders"></td>
    <td width="20%"><img src="screenshots/en/mobile.jpg" alt="On a phone"></td>
  </tr>
  <tr>
    <td align="center">Profile, social links and photo wall</td>
    <td align="center">Subfolders shown as albums</td>
    <td align="center">On a phone</td>
  </tr>
</table>

---

# Organising and filing

- **Inbox workflow**: preview, watch, then file once you are sure; you can move on to the next video while files are still being moved.
- **File a whole folder**: send an entire folder to a person in one step.
- **Managing people**: rename, merge two people's folders, custom tags (usable as filters), social links, profile details, and framing the avatar.
- **NFO**: reads and writes Kodi / Jellyfin / Emby `.nfo` files. Reading only fills empty fields and never overwrites what you have edited.

<p align="center"><img src="screenshots/en/archive.jpg" alt="Inbox: click a video to preview it below, pick a person and file it" width="800"></p>

---

# Duplicate scans

- **Videos**: first by size and hash (identical files), then by duration and frame fingerprints (the same video at a different quality or in another version), with a suggestion of which copy to keep.
- **Images**: finds identical and near-identical photos, including watermarked versions.
- Scans can be stopped part-way and resume by themselves after a server restart; nothing is deleted before you have confirmed a list.

<p align="center"><img src="screenshots/en/duplicates.jpg" alt="Duplicate scan: an identical file, and the same video at a lower quality" width="800"></p>

---

# AI-assisted organising (optional, installed separately)

- **Person detection**: finds photos in a folder with **nobody in them** (landscapes, food, objects) so they are easy to clean up. About 0.07 s per photo on an NVIDIA GPU; it also runs without one, about 5× slower.
- **Face recognition**: analyses faces in inbox videos and suggests who they might be, based on the people you have already set up. Needs an NVIDIA GPU.

If they are not installed, these two features say in the interface which package or model is missing; everything else works as normal. See "AI features" below for installation.

---

# Video tools

Every tool that changes a video **verifies** the result: if verification fails, the original is not deleted.

- **Convert**: for videos a browser cannot play (WMV's VC-1 included), first tries a **remux without re-encoding**, and only re-encodes when that is not enough. For videos on a NAS you can set a local staging folder: files are downloaded and converted there, and the previous one is copied back while the GPU converts the next.
- **Repair**: rescues fragmented MP4s mislabelled as `.ts`, masks corrupted frames, fixes audio dropouts and interrupted recordings, and corrects frame timing that causes stutter.
- **Full decode check**: decodes every frame once to find files that look fine but are broken in the middle.
- **Shrink**: re-encodes to save space, **always to a new file**. You can play the original and the smaller version side by side, in sync, and compare quality before deciding which to keep.
- **Clip**: select several segments and join them into one video. Pick rough ranges on the contact sheet, then fine-tune in the player. Choose "fast" (snaps to keyframes, no quality loss) or "frame-accurate" (re-encodes).

<p align="center"><img src="screenshots/en/clip.jpg" alt="Clipping: pick several segments and join them into one video" width="800"></p>

---

# Filling in metadata

- **Titles and release dates**: looked up by product code in DMM's public catalogue, for the original Japanese title and release date; anything not found there is tried on JAVDatabase.
- **Cover art**: downloads both the portrait front and the landscape sleeve, saved next to the video as `-poster.jpg` / `-fanart.jpg`.
- **Profiles and avatars**: fills in birthday, height and other fields from JAVDatabase; avatar candidates come from the [Gfriends](https://github.com/gfriends/gfriends) collection. Existing values are listed field by field as "current → new", and only the ones you tick are replaced.
- **Import pages you have saved**: Seesaa Wiki, IAFD and AVBase. Parses the list of works, aliases, profile details, and which works were cut from which (compilations, best-ofs).
- **Co-stars**: works out from the data which people have appeared together.

> All sources are public websites. Please follow each site's terms of use. VAM does not bypass any regional restriction or bot protection.

---

# Accounts, permissions and security

- **Permission groups**: the administrator creates groups and ticks exactly which features each can use (filing, deleting, duplicate scans, conversion, clipping, metadata lookups…). Permissions are enforced on the server, not just by hiding buttons.
- **Folder access**: each account can be limited to certain library folders.
- **Two-factor authentication**: TOTP (Google Authenticator and similar) plus backup codes; required for any account that can edit. The QR code is generated locally, and the secret never passes through an outside service.
- **Login protection**: three throttling rules ("account + address", "address", "account") with lockouts that grow longer each time; password strength rules; an IP allowlist.
- **Alerts**: the administrator is told about events such as a successful sign-in from an address never used before, or two-factor being turned off, and can see and sign out any device that is signed in.
- **Remote access**: by default only LAN and VPN addresses are accepted. To connect from outside, put Caddy in front for a proper HTTPS certificate (template in `caddy/Caddyfile.example`).
- **Backups**: the databases are backed up every day to another drive of your choice.
- **Interface language**: Traditional Chinese, Simplified Chinese or English. Each account chooses its own and the choice is stored with the account, so it follows you to another device; the sign-in page uses whatever this browser used last.

<p align="center"><img src="screenshots/en/permissions.jpg" alt="Permission groups: tick which features each group can use" width="800"></p>

---

# Installing and running

VAM is developed and used on **Windows 10 / 11**, and the launch scripts are `.bat` files. **On Windows the easiest way is the installer or the portable package** (section 0 below): nothing else to install. **On Linux hosts and NAS, use Docker** (section 4 below); the full test suite has been run in the Linux container. Installing directly on Linux / macOS has not been tested.

Installation has three layers, and **only the first is required**. A missing optional component never breaks VAM: the feature that needs it says in the interface what is missing.

| Feature | Needs | Layer |
|---|---|---|
| Browsing, playback, filing, managing people, video duplicates, metadata, accounts and permissions | Python, `requirements.txt` | 1. Basic |
| **Clipping, conversion, shrinking, repair, contact sheets, reading video duration** | **FFmpeg** | 1. Basic |
| Web interface (built once) | Node.js | 1. Basic |
| Contact sheet tiling, photo thumbnails, image duplicates, similarity sorting | Pillow | 2. Recommended |
| Frame timing repair | GPAC's `MP4Box` | 2. Optional |
| Face recognition | `requirements-ai.txt`, NVIDIA GPU | 3. AI |
| Person detection | `requirements-ai.txt`, a model file (GPU optional) | 3. AI |

### 0. Windows installer or portable package (easiest)

Download one of these from [GitHub Releases](https://github.com/lawlint312/Video-Archive-Manager/releases):

- **`VAM-<version>-windows-x64-setup.exe`** (about 70 MB): the installer. It installs under your own account, with no
  administrator rights; it adds Start menu and desktop shortcuts, can start VAM in the background when you sign in to
  Windows, and uninstalls from "Add or remove programs".
- **`VAM-<version>-windows-x64.zip`** (about 110 MB): the portable package. Extract it and run; it writes nothing
  anywhere else on the system.

Both contain the same thing: Python, every package (Pillow included), FFmpeg 8 and the built web interface, so
**there is nothing else to install**. Neither file is code-signed, so the first run may show "Windows protected your
PC": click "More info" → "Run anyway".

1. Run the installer; or right-click the zip → "Extract All", somewhere permanent (e.g. `D:\VAM`), and do not run it from inside the zip.
2. Open **Video Archive Manager** from the Start menu (portable: double-click **`start.bat`**); your browser opens **http://localhost:8301/**.
3. On the first start the page asks you to **create the administrator account** (only possible on this computer) and
   shows whether FFmpeg, Pillow and MP4Box are present; then you set up two-factor sign-in.
4. Add your library folders and inbox folder under **Settings → Folders & browsing**.

Accounts, settings and logs are in the `data\` folder inside the program folder.

**Updating**: when there is a new version, the account menu says so. One click in **Settings → Update** downloads it,
checks it against the SHA-256 GitHub publishes, swaps it in and restarts; if the new version does not start within
90 seconds, the previous one is put back. `data\` and installed AI packages are left alone. (Extracting the new zip
over the same folder by hand works too.)

Frame timing repair (optional) also needs GPAC (`winget install GPAC.GPAC`); the AI features install with one click
in **Settings → AI features** (section 3). Sections 1 and 2 below install Python and the rest yourself; the installer
and the portable package do not need them.

### 1. Basic install

Install three programs first (shown here with Windows' winget; downloading from each official site works too):

```bat
winget install Python.Python.3.11
winget install Gyan.FFmpeg
winget install OpenJS.NodeJS.LTS
```

Then **open a new command prompt** and check that `python --version`, `ffmpeg -version` and `node --version` all answer.
FFmpeg must be on the PATH: clipping, conversion and contact sheets are all done by calling it. With an NVIDIA graphics card, conversion switches to GPU encoding by itself; there is nothing to configure.

Download VAM and install the Python packages:

```bat
git clone https://github.com/lawlint312/Video-Archive-Manager.git
cd Video-Archive-Manager
pip install -r backend/requirements.txt
```

Build the web interface. This is needed only once; running VAM afterwards does not use Node:

```bat
cd frontend
npm install
npm run build
cd ..
```

Start it:

```bat
start.bat
```

Your browser opens **http://localhost:8301/**. On the first start the page asks you to create the administrator account
(only possible on this computer; you can also set `set VAM_ADMIN_PASSWORD=…` before starting), then to set up two-factor sign-in. To switch the interface to English, open the account menu at the top right and choose **English** under 語言 (Language). Then add your library folders and inbox folder under **Settings → Folders & browsing**.

### 2. Recommended and optional components

**Recommended**: Pillow, which contact sheets, photo thumbnails, image duplicate scans and similarity sorting all need:

```bat
pip install Pillow
```

**Optional**: frame timing repair needs GPAC's MP4Box:

```bat
winget install GPAC.GPAC
```

Restart VAM afterwards (`stop.bat`, then `start.bat`).

### 3. AI features (optional)

These need far more space and hardware than anything else, so check you want them first:

- about **10 GB** of disk (the GPU build of PyTorch alone is 7.5 GB)
- an **NVIDIA graphics card** (GTX 16 / RTX 20 series or newer) with driver 580 or newer (the packages use CUDA 13); CUDA and cuDNN are installed by pip, nothing separate to install

**With the installer or the portable package**: click "Install AI features" in **Settings → AI features** (administrators).
It checks the graphics card, driver and disk space first, then downloads the packages and the person detection model
(checked against its SHA-256); the full log is in `data\logs\`. When it is done, click "Restart VAM".
`insightface` comes precompiled, so no C++ Build Tools are needed.

**If you installed Python yourself**: the same button works, or run the command below. On Windows, `insightface` has no
prebuilt package and is compiled during installation, so install
[Microsoft C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) first (select "Desktop development with C++").

```bat
pip install -r backend/requirements-ai.txt
```

**Face recognition**: ready once the packages are installed. The first use downloads insightface's `buffalo_l` model (about 300 MB).
Note: that model is licensed **for non-commercial research only**; please check [insightface's license terms](https://github.com/deepinsight/insightface#license) before using it.

**Person detection**: also needs a model file (downloaded for you by Settings → AI features). By hand: download `person_yolov8m-seg.pt` (about 55 MB) from
[Bingsu/adetailer](https://huggingface.co/Bingsu/adetailer/blob/main/person_yolov8m-seg.pt)
on Hugging Face and put it at:

```
data\models\person_yolov8m-seg.pt
```

After restarting VAM, a person's photo tab offers **Detect people** and the **No person** filter.

### 4. Installing with Docker (Linux hosts, NAS)

On a Linux host or a NAS that runs Docker you can use Docker instead, and skip installing Python, FFmpeg and Node. The image
contains FFmpeg 8 (with NVIDIA hardware encoding), MP4Box for frame-timing repair and Pillow, and the web interface is built along with it.

```sh
git clone https://github.com/lawlint312/Video-Archive-Manager.git
cd Video-Archive-Manager
# edit docker-compose.yml first: replace /path/to/... with your library and inbox folders, and set TZ, PUID, PGID
docker compose up -d --build
docker compose logs vam        # the administrator password made on first start is here
```

Open **http://<this host>:8301/** and sign in.

**Adding a folder (library root or inbox — the same three steps each time)**: the container only sees the folders mapped
in `docker-compose.yml`, so add it there first, then in Settings.

1. Add a line under `volumes:` in `docker-compose.yml`: the left of the colon is the folder on the host, the right is its path
   inside the container (your choice, under `/media/`).
   ```yaml
       volumes:
         - D:/VAM:/media/vam               # Windows (Docker Desktop): write forward slashes
         - /mnt/nas/videos:/media/videos   # Linux host, NAS
   ```
2. Run `docker compose up -d` to apply it (the container is recreated; your data is in `./data` and stays).
3. In **Settings → Folders & browsing**, enter the path on the **right of the colon** (`/media/vam`), not `D:\VAM`.
   If you enter the host path, the settings page tells you what to change.

- **File owner**: files VAM writes into your library (filed videos, conversions, `person_info.json`) belong to the account
  given by `PUID` / `PGID`. Set them to the account that owns those files (`id -u` and `id -g` on the host).
- **NAS**: mount it on the host and map it into the container, or let Docker mount it with the CIFS volume example at the bottom of `docker-compose.yml`.
- **NVIDIA GPU**: install the NVIDIA Container Toolkit and uncomment the `deploy:` block in `docker-compose.yml`.
- **AI features**: change `target: base` to `target: ai` (an image of about 12 GB; an NVIDIA GPU is recommended, with the `deploy:` section uncommented).
- **HTTPS**: use your own reverse proxy. If it runs in another container, set `VAM_TRUSTED_PROXIES` (see Environment variables below).
- **Data**: `./data` holds the databases, accounts and face index — back it up. `./cache` is thumbnails and can be deleted at any time.

> **On Windows and Mac, use the regular install above, not Docker Desktop.** Docker Desktop makes every connection appear to come from
> the same internal address, so VAM cannot tell people apart: "LAN only" lets everyone in, and sign-in throttling becomes one shared
> counter for everybody. That is fine on your own network, but do not expose it to the internet.

### Folder layout

```
library root\
├── Person A\                  ← one folder is one person
│   ├── person_info.json      ← profile, tags, links (written when you edit in VAM)
│   ├── video1.mp4
│   ├── video1-poster.jpg     ← optional: cover art
│   └── photo1.jpg
└── Person B\...
```

### Launchers

| File | What it does |
|---|---|
| `start.bat` | Start by hand; only this computer can connect |
| `start-lan.bat` | The same, but open to phones and tablets on the same LAN |
| `start-hidden.vbs` / `start-lan-hidden.vbs` | No window at all; put one in the Startup folder to start with Windows |
| `status.bat` | Whether it is running, where it listens, the latest log lines |
| `stop.bat` | Stop |

More detail in `README-startup.txt` (in Chinese).

### Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `VAM_ADMIN_USER` / `VAM_ADMIN_PASSWORD` | `admin` / random | The administrator created on first start |
| `VAM_HOST` / `VAM_PORT` | `127.0.0.1` / `8301` | Listening address |
| `VAM_DATA_DIR` | `data\` | Databases and logs |
| `VAM_CACHE_DIR` | `cache\thumbs\` | Thumbnail cache (safe to delete at any time; it grows back) |
| `VAM_SESSION_DAYS` | `7` | How many days a sign-in lasts |
| `VAM_TRUSTED_PROXIES` | empty | Reverse proxies to trust besides this machine (for example `172.16.0.0/12`, comma-separated). Only needed when the proxy runs in another Docker container |

### Tests

Every test file runs on its own. Backend tests are in `backend\tests\`, frontend tests in `frontend\tests\`:

```bat
cd backend
python -X utf8 tests\test_security.py
cd ..\frontend
node tests\mount.test.mjs
```

The tests use only temporary folders and the synthetic files in `testdata\`; they never touch your collection.

---

# The problem VAM solves

Once a video and photo collection grows to thousands or tens of thousands of files, the hard part is usually no longer "playing a video" but:

**finding, sorting, identifying, organising, de-duplicating and maintaining the collection over the years.**

VAM brings browsing, managing people, photos, duplicate scans, face recognition, person detection, conversion, shrinking, clipping and metadata imports together in one web application.

> **Managing a large collection stops being tedious file shuffling and becomes an everyday routine you finish in the browser.**

---

## License

Copyright © 2026 lawlint312

Licensed under the [GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0): you may use, modify and distribute it freely; modified versions — including ones run as a network service for others — must publish their source code under the same license.

Developed with the help of Claude Code.
