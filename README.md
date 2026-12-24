# TagGUI Plus

<img src='images/icon.png' alt='TagGUI Plus icon' width='128'>

TagGUI Plus is a cross-platform desktop app for quickly adding and editing image
tags and captions. It is aimed at people building image datasets for
generative AI models, and it focuses on getting through a folder of images
fast with a keyboard-friendly workflow, autocomplete, and built-in automatic
captioning.

<p align='center'>
  <img src='images/TagGUI_Main_Window.png' alt='TagGUI Plus Main Window'>
</p>

> **About this fork**
>
> This is a personal fork of [jhc13/taggui](https://github.com/jhc13/taggui).
> Everything beyond the original app by **jhc13** was **entirely "vibe coded"
> with GitHub Copilot** for my own personal use. I'm sharing it in case others
> find it useful, but because of how it was built there are **no guarantees**
> that this fork will be maintained or updated regularly, and there may be
> rough edges. Use it at your own discretion.

## Contents

- [Features](#features)
- [Installation](#installation)
- [Uninstalling / removing](#uninstalling--removing)
- [Getting started](#getting-started)
- [The panes](#the-panes)
- [Tagging variant images](#tagging-variant-images)
- [The tools](#the-tools)
- [Automatic captioning](#automatic-captioning)
- [Advanced syntax reference](#advanced-syntax-reference)
- [Controls and context menus](#controls-and-context-menus)

## Features

- **Fast, keyboard-friendly tagging** — move through a folder and add, edit,
  reorder, and delete tags without reaching for the mouse.
- **Tag autocomplete** built from your own local tag library, so suggestions
  follow you across every folder.
- **Tag Library** with categories (custom names and colors), aliases, and
  implications for consistent, structured tagging.
- **Natural language mode** — store freeform prompt text alongside tags in the
  same caption file.
- **Variant / group tagging** — select several near-identical images to preview
  them in a **synchronized zoom grid** and edit their shared **Common** tags and
  per-image **Differences** together.
- **Automatic captioning and tagging** using a range of local vision models,
  including **Qwen3-VL** caption models and the **PixAI** tagger
  (**v0.9** and **v1.0**).
- **Batch tag operations** — find and replace, sort, shuffle, reverse, and
  reorder tags across many images at once.
- **Advanced filtering** for both images and tags, with prefixes, wildcards,
  numeric comparisons, and `AND` / `OR` / `NOT` logic.
- **Completion tracking** — mark images as done to keep your place, with an
  optional check icon on finished thumbnails.
- **Integrated token counter** for estimating caption length.
- **Directory analytics**, **duplicate image detection**, **tag-balanced
  validation sets**, and **booru wiki lookups** built in.
- **Import / export settings** and full **keyboard-shortcut customization**.

## Installation

> This fork does not publish prebuilt releases, so you install it by running it
> from source. The steps below are written to be followed even if you have
> never used Python or PowerShell before.

### 1. Install Python

Install **Python 3.12** (recommended; 3.11 also works) from
[python.org](https://www.python.org/downloads/).

> **Important — avoid the newest Python.** Use **Python 3.12** (or 3.11). Do
> **not** use Python 3.13 or newer (3.14, etc.). The pinned libraries only
> publish prebuilt packages for 3.12/3.11, so a newer Python causes errors like
> `Could not find a version that satisfies the requirement ...` during the
> install step below. On Linux distributions that ship a very new Python by
> default (for example Arch Linux), install a 3.12 package explicitly and create
> the virtual environment with it — for example `python3.12 -m venv venv`.

- **On Windows:** during installation, tick the box that says **"Add Python to
  PATH"** before clicking Install. This lets you run `python` from any
  terminal.

### 2. Get the code

Download this repository to your computer. The simplest way is:

1. Click the green **Code** button at the top of the GitHub page.
2. Choose **Download ZIP**.
3. Extract the ZIP somewhere you want to keep the app (for example your
   Documents folder).

(If you are comfortable with Git you can instead `git clone` the repository.)

### 3. Set up a virtual environment and install dependencies

A "virtual environment" is a private folder that holds this app's Python
libraries so they don't interfere with anything else on your computer. TagGUI Plus's
launcher automatically uses one named `venv` or `.venv` if it sits next to
`start.py`.

**On Windows**, open **PowerShell**, then run these commands one at a time.
Replace the path in the first command with wherever you extracted the app:

```powershell
# 1. Go into the app folder (change this path to match your computer)
cd "C:\Users\YourName\Documents\taggui"

# 2. Create a virtual environment named "venv"
python -m venv venv

# 3. Activate it (your prompt will now start with "(venv)")
.\venv\Scripts\Activate.ps1

# 4. Install all the required libraries (this can take a while and downloads
#    several gigabytes the first time)
pip install -r requirements.txt
```

> If step 3 fails with a message about scripts being disabled, run
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, answer `Y`, then
> try the activate command again.

**On macOS / Linux**, open a terminal and run:

```bash
cd /path/to/taggui
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

> On Linux, replace `python3` with `python3.12` if your system's default
> `python3` is newer than 3.12 (see the Python version note above).

> **Optional — FlashAttention on Linux:** FlashAttention is an optional speed-up
> for a couple of the vision models (Florence-2, Phi-3-Vision). It is **not**
> required — TagGUI Plus runs without it. On Windows the correct wheel is
> installed automatically by the command above. On Linux there is no ready-made
> package, so installing it means compiling from source, which needs the NVIDIA
> CUDA toolkit (the `nvcc` compiler). If you have an NVIDIA GPU and want the
> extra speed, install it **after** the command above (so `torch` is already
> present) with:
>
> ```bash
> pip install -r requirements-flash-attn.txt --no-build-isolation
> ```
>
> The `--no-build-isolation` flag is required — without it the build fails with
> `No module named 'torch'`.

### 4. Run the app

From the app folder, run:

```powershell
python start.py
```

`start.py` automatically finds and uses the `venv` you created, so you don't
have to activate it every time. **On Windows you can also just double-click
`start.bat`**, which does the same thing.

> **GPU note:** Automatic captioning runs much faster on a compatible NVIDIA
> GPU, but CPU generation also works. On Linux you may also need to install the
> system package `libxcb-cursor0`
> (see [this Stack Overflow answer](https://stackoverflow.com/a/75941575)).
>
> **Tagger GPU acceleration:** On Windows the ONNX taggers (WD / PixAI) can also
> run on the GPU via **DirectML** (any DirectX 12 GPU) — set **`Device`** to
> `GPU if available` in the auto-captioning panel. If you are upgrading an
> existing install, re-run `pip install -r requirements.txt` (with your `venv`
> activated) so the DirectML runtime replaces the old CPU-only one. CPU tagging
> keeps working either way.

## Uninstalling / removing

TagGUI Plus stores some data **outside** its own folder, so deleting the app folder
by itself does not remove everything. Your caption `.txt` files always live
next to your images and are never touched by uninstalling.

> [!TIP]
> **Planning to reinstall later?** Export your settings first
> (**`File` → `Export Settings…`**) and keep the exported file
> somewhere safe. Removing app data clears your saved preferences, Tag Library,
> and other settings, so exporting first lets you import everything back after
> you reinstall instead of setting it all up again from scratch.

### The easy way (recommended)

Use the built-in cleanup tool: **`File` → `Settings` → `Remove App Data…`**.
Tick what you want to delete — caches and settings are selected by default, and
downloaded models are optional and off by default. TagGUI Plus deletes the selected
items and then **closes immediately** so nothing gets written back. Afterwards,
delete the app folder yourself (the app can't delete its own folder while it's
running).

For safety, the tool will not delete a models or Hugging Face folder that is (or
contains) your user folder, a system folder, the app folder, or your current
image folder. Such a folder is shown greyed out with the reason; if you really
want it gone, delete only the model files inside it by hand. Settings backups
made by **Reset to Defaults** live in the cache folder, so removing the caches
also removes those backups.

Validation set "never pick" marks are saved in hidden `.taggui_validation.json`
files next to your images, not with the app. If the loaded folder (or any of
its subfolders) has any, the tool shows an extra, unticked option to delete
them. Load each dataset folder in turn to clear its marks.

You can also clear just the thumbnail cache from
**`Settings` → `Clear Thumbnail Cache`**.

### What gets stored where

<details>
<summary>Full list of data locations (click to expand)</summary>

| What it is | Windows | macOS | Linux |
| --- | --- | --- | --- |
| App settings (preferences, autocomplete/local tags, categories, hidden models, etc.) | Registry key `HKEY_CURRENT_USER\Software\taggui\taggui` | `~/Library/Preferences/com.taggui.taggui.plist` | `~/.config/taggui/taggui.conf` |
| Thumbnail cache | `%LOCALAPPDATA%\taggui\thumbnails` | `~/Library/Caches/taggui/thumbnails` | `~/.cache/taggui/thumbnails` |
| Scan caches (`dimension_cache.json`, `caption_cache.json`, `completion_cache.json`) | `%LOCALAPPDATA%\taggui` | `~/Library/Caches/taggui` | `~/.cache/taggui` |
| Settings backups made by Reset to Defaults (`settings-backup-*.json`) | `%LOCALAPPDATA%\taggui` | `~/Library/Caches/taggui` | `~/.cache/taggui` |
| Danbooru wiki browser profile (Cloudflare/login cookies and a small cache) | `%APPDATA%\taggui\taggui\QtWebEngine\taggui-danbooru` and `%LOCALAPPDATA%\taggui\taggui\cache\QtWebEngine\taggui-danbooru` | A `QtWebEngine/taggui-danbooru` folder under `~/Library/Application Support/taggui` and under `~/Library/Caches/taggui` | A `QtWebEngine/taggui-danbooru` folder under `~/.local/share/taggui` and under `~/.cache/taggui` |
| Saved Danbooru/Gelbooru API keys and LM Studio API token (only if you added them) | Windows Credential Manager, generic credentials containing `TagGUI Plus` | Keychain, service `TagGUI Plus` | Secret Service keyring, service `TagGUI Plus` |
| Downloaded captioning models (often several GB) | Your configured models directory, or the Hugging Face cache `%USERPROFILE%\.cache\huggingface` (or wherever `HF_HUB_CACHE` / `HF_HOME` points) | Your models directory, or `~/.cache/huggingface` | Your models directory, or `~/.cache/huggingface` |
| Validation set "never pick" marks | Hidden `.taggui_validation.json` in each image folder that has marks | Same | Same |

</details>

<details>
<summary>Removing the leftover data by hand (click to expand)</summary>

**Windows** (run in PowerShell, one line at a time):

```powershell
# Thumbnail cache and scan caches
Remove-Item -Recurse -Force "$env:LOCALAPPDATA\taggui"

# Danbooru wiki browser profile (saved cookies)
Remove-Item -Recurse -Force "$env:APPDATA\taggui"

# Saved settings (stored in the Windows Registry, not a file)
Remove-Item -Recurse -Force "HKCU:\Software\taggui"

# Downloaded models in the shared Hugging Face cache.
# Only run this if no other tool on your system uses Hugging Face models,
# since this cache is shared. If you set a custom models directory in
# Settings instead, delete that folder rather than this one.
Remove-Item -Recurse -Force "$env:USERPROFILE\.cache\huggingface"
```

**macOS / Linux** (run in a terminal):

```bash
# Caches (thumbnails + scan caches)
rm -rf ~/.cache/taggui          # Linux
rm -rf ~/Library/Caches/taggui  # macOS

# Danbooru wiki browser profile (saved cookies)
rm -rf ~/.local/share/taggui                       # Linux
rm -rf ~/Library/Application\ Support/taggui       # macOS

# Saved settings
rm -f ~/.config/taggui/taggui.conf                     # Linux
rm -f ~/Library/Preferences/com.taggui.taggui.plist    # macOS

# Downloaded models in the shared Hugging Face cache (see the warning above)
rm -rf ~/.cache/huggingface
```

</details>

Finally, delete the TagGUI Plus app folder itself.

## Getting started

### Loading a directory

Click **`Load Directory`** in the center of the window (or **`File` → `Load
Directory`**) and pick the folder that contains your images. TagGUI Plus shows every
image in that folder (and its subfolders) as a scrollable list of thumbnails.

> [!NOTE]
> **Background thumbnail caching.** Unlike the original TagGUI, this version
> builds thumbnails for a directory *in the background* as soon as it loads,
> instead of only when an image scrolls into view. It saves those thumbnails to
> disk so the work only happens once. This means the **first time** you load a
> large directory it may feel a little slower while the cache fills in (this
> happens quietly in the background and won't block you from working), but
> **every load after that is fast** because the thumbnails are already stored.
> You can turn this off or clear the cache under
> **`File` → `Settings` → Thumbnail cache** if you prefer.

> [!NOTE]
> **Automatic refresh on refocus.** When you switch back to TagGUI Plus after
> changing files elsewhere — for example editing an image in an external image
> editor — it automatically detects what changed on disk and updates the
> affected thumbnails, captions, and file list for you. This refresh is
> **incremental**: it only re-reads the specific files that actually changed
> rather than reloading and re-scanning the entire directory every time, so it
> stays fast even for very large folders. You don't need to manually reload the
> directory; just click back into the TagGUI Plus window and the changes appear.

<p align='center'>
  <img src='images/TagGUI_Load_Directory_Button.png' alt='TagGUI Plus Load Directory Button'>
</p>

### How tags and natural language are stored

TagGUI Plus reads and writes a plain-text `.txt` file next to each image, with the
**same name** as the image (for example `cat.png` → `cat.txt`). You never edit
these files directly — TagGUI Plus saves your changes automatically as you work.

Each caption file has two parts:

- **Tags** — the first line, a list of short terms separated by your tag
  separator (a comma by default). This is what most tag-based training tools
  expect.
- **Natural language** — any text *after the first line break*. This is
  freeform prompt text and is optional.

So a caption file might look like this:

```
1girl, red dress, smiling, outdoors
A young woman in a red dress smiles while standing in a sunny garden.
```

Autocomplete suggestions are a separate thing: they are stored **locally by
TagGUI Plus** (not in the caption files), so the tags you use build up a personal
library that follows you across every folder. You manage that library in the
**Tag Library** (see below).

### Adding tags and natural language

- **Add a tag:** type it into the **`Add Tag`** box in the Image Tags pane and
  press `Enter`. Press `Ctrl`+`Enter` to accept the first autocomplete
  suggestion.
- **Add a tag to many images at once:** select multiple images in the list
  first, then add the tag.
- **Add natural language:** turn on **`Natural language mode`** in the Image
  Tags pane and type into the text box.

<p align='center'>
  <img src='images/TagGUI_Add_Tag.png' alt='TagGUI Plus Add Tag'>
</p>

## The panes

TagGUI Plus's window is made of dockable **panes** around a central image preview.
You can show or hide each one from the **`View`** menu, and drag them to
rearrange or float them.

### Images pane

The scrollable list of thumbnails for the loaded folder.

- **`Filter Images` box** at the top narrows the list using the
  [image filter syntax](#image-filtering-syntax) (tags, names, paths, counts,
  and logic).
- **Sort** the list by path, name, modified/created date, file size,
  resolution, tag count, token count, or natural-language length.
- Thumbnails can show a **resolution badge**, a green **completion check**, and
  an **`[NL]`** marker for images that have natural language text. Tags shown
  under a thumbnail are colored by their category.
- Select multiple images with `Ctrl`/`Shift`+click to edit or caption them as a
  batch.
- **Use images outside the app:** right-click → **`Copy Image to Clipboard`**
  (`Ctrl`+`Shift`+`I`) copies the current image itself, ready to paste into a
  chat or image editor. You can also **drag** thumbnails out of the list into a
  file upload field or folder; dragging always copies the files and never moves
  them out of your dataset.

<p align='center'>
  <img src='images/TagGUI_Images_Pane.png' alt='TagGUI Plus Images Pane'>
</p>

### Image preview (center)

The large view of the currently selected image.

- **Zoom** with the mouse wheel or `Ctrl`+`+` / `Ctrl`+`-`.
- **Pan** a zoomed image by dragging, or with `Alt`+arrow keys.
- **Reset** the view by double-clicking or pressing `Ctrl`+`0`.
- **Right-click** the image to copy it to the clipboard.
- Select **multiple images** to switch the preview into a **synchronized grid**:
  zooming, panning, and resetting apply to every cell at once. The current image
  is outlined in blue; press `Left` / `Right` to move through the selection. See
  [Tagging variant images](#tagging-variant-images).

### Image Tags pane

Where you edit the current image's caption.

- **`Add Tag` box** with autocomplete for adding tags.
- **Tag list** below it — double-click to rename, drag to reorder, `Delete` to
  remove. Right-click for options like copying, looking a tag up on a wiki, or
  assigning it to a category.
- **`Natural language mode`** button toggles the pane between the tag list and a
  freeform text editor for the natural-language part of the caption.
- A **token counter** shows the caption length and turns red when it passes the
  token limit. A green **`Complete`** label appears when the image is marked as
  complete.
- With **multiple images selected**, the pane groups their tags into **`Common`**
  and **`Differences`** (each with a `k/N` badge) and adds a **`Current image
  only`** toggle for where new tags go — see
  [Tagging variant images](#tagging-variant-images).

<p align='center'>
  <img src='images/TagGUI_Tag_Mode.png' alt='TagGUI Plus Tag Mode' style='width: 42%; margin-right: 40px;'>
  <img src='images/TagGUI_Natural_Language_Mode.png' alt='TagGUI Plus Natural Language Mode' style='width: 42%;'>
</p>

### All Tags pane

A live list of **every tag used** across the loaded folder, with how many times
each is used.

- **`Search Tags` box** filters the list with the
  [tag filter syntax](#tag-filtering-syntax) (name, category, count, length,
  wildcards, logic).
- **Click action** toggles what selecting a tag does: **filter the image list**
  for that tag, or **add the tag** to the selected images.
- When filtering by several tags at once, choose **`AND`** or **`OR`** logic.
- **Sort** by frequency, name, or category, ascending or descending.
- Right-click a tag to copy it, look it up on a wiki, assign/clear its category,
  or rename/delete every instance of it.

<p align='center'>
  <img src='images/TagGUI_All_Tags_Pane.png' alt='TagGUI Plus All Tags Pane'>
</p>

### Auto-Captioner pane

Configures and runs [automatic captioning](#automatic-captioning). It holds the
model selector, prompt box, destination and position options, and the
**`Start Auto-Captioning`** button, plus a progress bar and console output while
it runs.

## Tagging variant images

Many datasets contain **sets of near-identical images** — the same base picture
with small differences (a changed expression, color, or accessory). TagGUI Plus
has a dedicated workflow for tagging these together instead of one at a time.

When you **select two or more images** (with the feature enabled in
**`Settings`**, which it is by default), two things change:

- **Synchronized grid preview** — the center preview shows every selected image
  in a grid that shares a single zoom and pan, so you can line up the same detail
  across all of them at once. The **current** image has a **blue outline**; use
  `Left` / `Right` to move the current image through the selection without
  changing what is selected.
  If the selection has more images than fit on one page, the label at the
  bottom-left of the preview shows the page (for example **Page 2/3**), with
  **◀** / **▶** buttons to jump to the previous or next page.
- **Grouped Image Tags pane** — the pane shows a single combined tag list, but
  each tag now carries a **`k/N` badge** for how many of the selected images
  have it:
  - **`Common`** tags are on **every** selected image (the badge reads `N/N`).
  - **`Differences`** tags are on **some but not all** of them (`k/N`, with `k`
    below `N`). Selecting a Differences tag **dims the grid images that don't
    have it**, so the ones that do stand out. Hover an image to brighten it
    briefly, or — for keyboard use — **hold `Ctrl`** to brighten the current
    image while you decide whether to add the tag to it.

A **`Current image only`** toggle at the top of the pane controls where the
`Add Tag` box adds tags:

- **off** (default) — tags go to **all selected images**.
- **on** (the button highlights) — tags go to just the **current**
  (blue-outlined) image, so you can adjust one variant without touching the rest.

You can also **right-click any tag** to *Add to* / *Remove from* **all selected**
or **the current image**, applying a single tag to either scope without changing
the toggle.

The grouped list behaves like the normal tag list:
double-click to rename, `Delete` to remove, copy the selected tags, look a tag up
on a wiki, or assign it to a category. Tags keep a **stable position** as you
edit, so removing a tag from one image only updates its `k/N` count instead of
reshuffling the list. Newly added tags go to the end, renamed tags stay in place
(renaming a tag to one that's on only some of the images moves that tag into the
renamed tag's place),
and undo/redo puts tags back exactly where they were. Positions are remembered
while you change the selection, as long as the new grid shares at least one
image with the previous grid (single-image selections in between don't count);
selecting a grid with no images in common, or loading a folder, starts a fresh
order. At the bottom of the pane, the **`X common` /
`Y differences` counts** double as **filters**: click one to show only those
tags, and click it again to show everything. Choosing `differences` also turns
the `Current image only` toggle on and `common` turns it off, so the Add Tag
scope matches what you're looking at.

> [!NOTE]
> You can turn this off (and always keep the single-image view) with
> **`Settings` → Images pane → `Group tags & show grid when multiple images are
> selected`**. The **`Max grid cells for multi-image preview`** setting caps how
> many images are drawn in the grid at once (one page), for performance.

## The tools

Most tools live in the **`Tools`** and **`Edit`** menus.

### Tag Library

**`Tools` → `Tag Library…`** (`Ctrl`+`L`). Your personal, structured tag
vocabulary — the source of autocomplete and category coloring.

- **Tags tab:** add, rename, remove, and search tags; assign each a category.
  Import and export tags (CSV / Excel), or download starter templates.
- **Categories tab:** create categories with custom names and colors.
- **Aliases tab:** map alternate spellings to a canonical tag.
- **Implications tab:** when you add one tag, related tags can be added
  automatically (controlled by a setting).
- **Profiles tab:** build named sets of tag mappings (`original tag` →
  `replacement`). Apply a profile to swap every matching tag across the loaded
  directory in one step, or revert it to change those tags back — handy for
  switching a folder between different tag vocabularies or naming conventions.
  All mappings apply at once (so swapping two tags works), and a mapping with
  an **empty replacement removes** that tag.

<p align='center'>
  <img src='images/TagGUI_Tag_Library.png' alt='TagGUI Plus Tag Library'>
</p>

### Find and Replace

**`Edit` → `Find and Replace…`** (`Ctrl`+`R`). Batch-replace text in tags and
captions.

- **Scope:** all images, the images shown by the current filter, or the
  selected images.
- **`Whole tags only`** matches complete tags as units (leave the replace box
  empty to *delete* matching tags, or fill it to *rename* them).
- Otherwise text is found and replaced **inside each tag**. Only find text that
  contains your tag separator (a comma by default) can match across neighbouring tags.
  A replacement containing the separator splits into separate tags.
- **`Use regex for find text`** enables regular-expression patterns.
- The button shows a live count of how many instances will change.

### Batch Reorder Tags

**`Edit` → `Batch Reorder Tags…`** (`Ctrl`+`B`). Reorder tags across many
images in one action. The **Scope** option picks all images, the images shown
by the current filter, or the selected images; the default-reorder shortcut
below uses the same scope.

- Sort **alphabetically** (ignoring upper/lower case), by **frequency**, or by
  **category order**.
- **Reverse** or **shuffle** the tag order.
- **Move specific tags to the front** (comma-separated).
- Optionally **keep the first tag fixed** during any operation.
- For category sorting, drag the categories into the priority order you want.

You can pick a **default** reorder in Settings so it's preselected here and can
be triggered directly with the **`Apply Default Batch Reorder`** shortcut.

### Find Duplicates

**`Tools` → `Find Duplicates…`**. Detects identical and near-identical images
using perceptual hashing and shows each group side by side.

- A **strictness slider** controls how similar images must be to count as
  duplicates (0 = visually identical, higher = more lenient).
- For each group you tick **Keep** on any number of images; the rest can be
  sent to the **Recycle Bin/Trash**, **moved to a folder**, or **tagged as
  `duplicate`** for later review. Ticking **Keep** again unkeeps an image.
  Each group's title shows how many of its images are kept, and its **Keep
  all** and **Keep none** buttons tick or clear every image at once. Images
  that aren't kept are dimmed (like images without the focused tag in the
  grid view) until you point at them.
- A group that keeps **none** of its images has **all** of them deleted,
  moved or tagged; deleting or moving asks for confirmation with a warning
  first. Use **Keep all** to leave a group untouched.
- **Keep in each group** picks one kept image automatically: *Largest
  resolution*, *Largest file*, *Newest (created date)*, *Oldest (created
  date)*, *Newest (modified date)*, *Oldest (modified date)* or *Most tags*.
  Both dates are shown on every image. Copying a file gives the copy a new
  created date but keeps the original's modified date. **Apply to all
  groups** replaces any picks you made by hand, and asks first if any group
  keeps more than one image or none.
- Each image shows its tag count and whether it has a natural language
  prompt (**Prompt** or *No prompt*). Click the tag count or **Prompt** to
  read them.
- **Copy the tags of the other images to the kept images** adds any tags each
  kept image is missing (at the end of its tag list) before the others are
  deleted, moved or tagged.
- Each image is labelled with how it relates to the kept image it most closely
  matches: **Identical file** means byte-for-byte the same file; **Looks
  identical** or **Differs by N** compare a 256-bit visual fingerprint, where N
  is how many of those bits differ (lower = more alike).
- Mouse-wheel scrolling over a group's row scrolls the results list; use
  `Shift`+wheel (or sideways scrolling on a touchpad) to scroll along the row.
- **Click a thumbnail** to open the group in a larger viewer:
  - Zoom with the mouse wheel, `+`/`-` or the main window's zoom keys
    (`Ctrl`+`+`, `Ctrl`+`-`), drag to pan, and press `0`/`Ctrl`+`0` or
    double-click to reset the zoom. The zoom level is kept when moving between
    images, so you can compare the same detail, and each image appears only
    once it is fully loaded (no blurry preview first), so even small
    differences stand out at fit-to-window zoom.
  - `←`/`→` move between the group's images, `G` toggles a grid of the whole
    group (in the grid, images that aren't kept are dimmed except the current
    one and the one under the mouse; double-click or `Enter` opens an image;
    if the grid is zoomed, the first double-click only resets the zoom), `K`
    (or the **Keep this image** button) keeps or unkeeps the shown image,
    `Enter` keeps it, `F11` toggles full screen and `Esc` leaves full screen
    or closes the viewer. The controls stay on screen; their text size and
    transparency follow the overlay settings in **Settings → Images pane**.
    A kept image shows a green check mark next to **Keeping this image**,
    matching the green **Keep** check boxes in the results list. The image on show stays undimmed in the
    results list.

> [!WARNING]
> The strictness slider is **very sensitive to variant sets** — groups of images
> made up of a base image plus one or more alternate versions (edits, recolors,
> minor touch-ups, etc.). Even a slightly lenient setting can flag these
> intentional variants as duplicates. If your dataset contains a lot of variant
> sets, it's strongly recommended to keep the strictness **very strict**, or
> simply leave it on **exact / identical only (0)**, to avoid grouping images you
> meant to keep separate.

<p align='center'>
  <img src='images/TagGUI_Find_Duplicates.png' alt='TagGUI Plus Find Duplicates'>
</p>

### Directory Analytics

**`Tools` → `Directory Analytics…`** (available once a folder is loaded). A
read-only report on the loaded folder — nothing is changed. Tabs cover an
**overview** (counts, size, formats), **resolution** stats, **captions & tags**
coverage (including images missing a caption file), **housekeeping** (orphaned
caption files and other non-image files), and a **per-subfolder** breakdown you
can sort by clicking a column header. Each folder's figures include its
subfolders; the **Direct** column counts only the images saved in that folder
itself. Results can be exported to CSV or
Markdown; listed paths are shown relative to the loaded folder.

The window can stay open while you work. After the first scan it widens to show
the whole per-subfolder table (up to 90% of the screen width; beyond that the
table scrolls sideways). Click a listed image to select it in
the Images pane (an image hidden by the current filter can't be selected — clear
the filter first), or a listed non-image file to show it in your file manager.
The report isn't updated automatically; press **Rescan** after making changes.
Common system files (`Thumbs.db`, `desktop.ini`, `.DS_Store`) are not counted
as non-image files.

<p align='center'>
  <img src='images/TagGUI_Directory_Analytics.png' alt='TagGUI Plus Directory Analytics'>
</p>

### Create Validation Set

**`Tools` → `Create Validation Set…`** (available once a folder is loaded).
Sets aside a share of a folder's images as a **validation set** for LoRA or
fine-tuning, and moves them (with their caption files) into a subfolder.

- **Folder** — the folder to take images from, listed with its image count. It
  starts on the folder of the current image. Tick **Include subfolders** to
  also use the images in its subfolders.
- **Validation share** — the percentage to set aside (rounded up, so 10% of 41
  images is 5). Images already in the validation subfolder count toward it, so
  running the tool again only tops the set up.
- **Subfolder name** — where the picks go, inside the chosen folder
  (`Validation_Set` by default). Folders with this name are never used as a
  source.
- **Keep variants together** — near-identical variants of an image are picked
  (or skipped) together, so no near-copy ends up on both sides of the split.
  **Exact / identical only** groups only byte-identical copies and is quick,
  because it doesn't need to open the images. **Strict**, **Medium** and
  **Loose** also catch edited variants, but the first check of a folder reads
  every image (the results are shared with Find Duplicates, so later checks are
  quick). **Off** skips the check entirely. Images already in the validation
  subfolder are checked too: any variant of one of them is picked
  automatically so it joins it, even if that goes over the share. If such a
  variant is marked "never pick" or dropped, the status line says it will
  stay in training.

Click **Pick Images**. Images are chosen so that each tag appears in the
validation set about as often as in the whole folder, and the line below shows
how many of the tags that are common enough to expect in a set this size are
covered. Click **Missed Tags** to list the ones that are missed. Picks have a
green outline, images already set aside a dashed blue one. Review the picks and:

- **Drop Pick** — leave the selected picks out; replacements are picked
  automatically.
- **Never Pick** / **Allow** — permanently keep the selected images out of
  every validation set (for example your best training images). The marks are
  saved in a hidden `.taggui_validation.json` file in the image's folder, so
  they travel with the dataset. To clear them all, set Show to "Never pick",
  select everything and click **Allow**, or use the
  "never pick" option in **Settings → Remove App Data…**.
- **Re-roll** — pick a fresh random set.
- **Return to Folder** — move the selected images already set aside (and their
  captions) back out of the validation subfolder into the folder it is in.

Double-click a thumbnail to open the image. **Move** and **Return to Folder**
ask for confirmation, move the images and captions (completion marks move with
them), and reload the folder.

### Danbooru / Gelbooru Wiki

**`Tools` → `Danbooru Wiki…`** (`Ctrl`+`D`) and
**`Tools` → `Gelbooru Wiki…`** (`Ctrl`+`G`), also available by right-clicking a
tag. These look up a tag's meaning on the Danbooru or Gelbooru wikis so you can
learn what a tag means and see related tags, then add it to your Tag Library, to
the selected images, or — in the [grid view](#tagging-variant-images) — to just
the current image.

**Both wikis are off by default.** They show content from third-party sites,
which may include NSFW material. To turn one on, open **`Settings` →
`Danbooru Wiki`** (or **`Gelbooru Wiki`**), tick **Enable Danbooru Wiki** (or
**Enable Gelbooru Wiki**), and choose **Enable** in the warning that appears.
While a wiki is off, its menu items, right-click entries and shortcut are hidden.
This switch is not included in settings exports, so importing settings never
turns a wiki on.

The **Danbooru Wiki** in particular does more than a plain tag lookup:

- **Wiki lookup:** read a tag's description and see its related and aliased
  tags.
- **Tag groups:** browse Danbooru's curated tag-group pages, which collect
  related tags together by theme — a handy way to discover tags you might not
  have thought to search for.
- **Post search:** view example posts for a tag directly inside the dialog. This
  is meant to give you **extra visual context for what a tag actually
  represents**, not to serve as a replacement for browsing posts on the Danbooru
  site itself — it's a quick reference, not a full booru browser.

You reach tag groups and post search through the **search bar** using simple
prefixes:

- To search a **tag group**, type `tag group:` followed by the group name — for
  example `tag group: hair` (the space after the colon is optional). Typing
  just `tag group:` on its own suggests
  matching groups via autocomplete, but for a **complete list** it's better to
  look up the **`tag groups`** wiki page itself (type `tag groups` into the
  search bar with no prefix), which lists every tag group in its table of
  contents.
- Danbooru's other special pages work the same way: `help:`, `howto:`,
  `about:`, `api:` and `pool group:` (e.g. `help: pixiv`). The search bar and
  page heading always show them with a space after the colon. If such a page
  doesn't exist you get a "not found" message rather than a posts search.
- To search **posts** for a tag, type `posts:` followed by the tag — for example
  `posts: no humans`. Separate several tags with commas to find posts that have
  all of them, e.g. `posts: dog, cat`. Danbooru limits how many tags you can
  search at once; signing in (below) raises that limit. Without `posts:`, a
  search that has no wiki page (including several comma-separated tags) shows
  the matching posts instead. Whichever way a posts search starts, the search
  bar shows it as `posts: …`.
- To look up **only** a wiki page, type `wiki:` first (e.g. `wiki: cats`). If
  there's no such page you get a "not found" message instead of posts.
- On a post's page, the image fits the window's width (never enlarged past the
  size the site provides). **View full size** (or clicking the image) opens the
  original image in a zoomable window, and **Download original** saves it
  (the save dialog starts in the folder you last used). Videos offer only the
  download.
- The full-size window opens fitted to the window, but a small image is never
  enlarged past its actual size. The current zoom percentage is shown next to
  the buttons at the top. **Double-click** switches between fit and 100%
  (actual size); **`1`** jumps to 100%, **`0`** fits to the window, and
  **`+`** / **`-`** or the mouse wheel zoom (pausing at exactly 100% on the
  way). While it's open, it follows along: viewing another post in the wiki
  shows that post's image in the full-size window too.
- The **Left** / **Right** arrow keys go to the previous / next page of a posts
  search, or the previous / next post on a post's page. While typing in the
  search bar, the arrow keys move the text cursor as usual.
- Typing anything without a prefix does a normal wiki lookup for that tag.

**Signing in to Danbooru (optional):** in **`Settings` → `Danbooru Wiki`**,
enter your Danbooru user name and an API key (create one at
[danbooru.donmai.us/api_keys](https://danbooru.donmai.us/api_keys)), then press
**Save and Test**. The wiki then uses your account's limits. For safety:

- Give the key only read permissions (`posts`, `wiki_pages`, `tags`,
  `tag_aliases`, `tag_implications`, `media_assets`, `autocomplete` and
  `users:profile`), or leave the permissions empty to allow everything.
- The key is kept in your system password store (Windows Credential Manager,
  macOS Keychain, or the Secret Service keyring on Linux), never in TagGUI's
  settings or settings exports, and is only sent to `danbooru.donmai.us` over
  HTTPS. It is never shown again after saving.
- **Remove** in Settings (or **Remove app data**) deletes it from this computer.
  To revoke the key completely, also delete it on the Danbooru API keys page.

The **Gelbooru Wiki** works the same way, apart from tag groups (Gelbooru
doesn't have them):

- Tags are **coloured by type** (artist, character, copyright, metadata, …) in
  the wiki, post pages and autocomplete, and a wiki page shows example posts.
- **Post search** uses the same `posts:` prefix, e.g. `posts: dog, cat`.
  Gelbooru has no limit on how many tags you can combine. Looking up a tag
  (or several comma-separated tags) that has no wiki page shows its posts
  instead, and the `wiki:` prefix works here too.
- Post pages offer the same **View full size** and **Download original**
  buttons.

**Gelbooru account (optional):** in **`Settings` → `Gelbooru Wiki`**, enter
your numeric user ID and API key — the easiest way is to copy the whole API
access line from your
[Gelbooru account options page](https://gelbooru.com/index.php?page=account&s=options)
(it looks like `&api_key=…&user_id=…`) and paste it into the API key box, which
fills in both — then press **Save and Test**. With a key, TagGUI Plus uses
Gelbooru's API, which is faster and more reliable; without one it reads the
normal web pages. The key is stored and removed in the same safe way as the
Danbooru key above, and is only sent to `gelbooru.com` over HTTPS.

> [!NOTE]
> You can add **any legitimate Danbooru tag** to your Tag Library or images, even
> one that doesn't have a wiki page yet. Tags that aren't real Danbooru tags
> (for example a misspelling) stay disabled so you don't accidentally add a typo.

> [!NOTE]
> These wiki tools depend on Danbooru's and Gelbooru's **external websites and
> APIs**. If those sites change how their data is served (or restrict access),
> the lookups may stop working until TagGUI Plus is updated to match. In other words,
> this feature relies on services outside of TagGUI Plus's control and could break
> unexpectedly.

> ⚠️ **NSFW warning:** Danbooru and Gelbooru are adult (NSFW) image board sites.
> Because these tools query those sites directly, **the wiki lookups in TagGUI Plus
> are NSFW** — search results and related content can be explicit. Use them with
> that in mind.

### Settings

**`File` → `Settings…`** (`Ctrl`+`Alt`+`S`) collects all preferences.

<details>
<summary>Overview of the available settings (click to expand)</summary>

- **Global:** font size, light/dark theme, and a button to customize keyboard
  shortcuts.
- **Images pane:** list text size, which file types to show, thumbnail width,
  the resolution badge (and its size/transparency), the completion check icon,
  max preview zoom, auto-focusing the Add Tag box when you type, and the
  **variant grid view** (group tags and show a synchronized grid when multiple
  images are selected, plus its max cell count — see
  [Tagging variant images](#tagging-variant-images)), and the text size and
  background transparency of the overlays drawn on images (the grid page bar,
  the focus mode bar and the Find Duplicates large viewer). **Note:**
  setting the **max preview zoom** very high can cause performance issues when
  zoomed in on large images. TagGUI Plus mitigates this — for example it
  automatically switches to faster (lower-quality) rendering above 10x zoom and
  sharpens the image once you stop zooming — but it's still recommended to keep
  this value on the lower side.
- **Thumbnail cache:** max cache size, background caching, and a button to clear
  the cache. If you work with **very large directories**, consider raising the
  max cache size so more thumbnails stay cached on disk instead of being evicted
  and regenerated later.
- **Image Tags pane:** the tag separator character, whether to add a space after
  it, autocomplete on/off, the token limit, and the default batch-reorder
  operation.
- **Auto-Captioner:** a custom models directory, per-model visibility (hide
  models you don't use), and the
  [LM Studio connection](#using-models-from-lm-studio).
- **Tag Library:** default keep/remove behavior, default category for new tags,
  whether to prompt for a category, and how implications are auto-applied. **Tip:**
  if you'd rather ignore the Tag Library and have an experience closer to the
  original TagGUI, set **Default choice: keep or remove from Tag Library** to
  **Remove**, set **Default category for new tags** to **No category**, and
  **uncheck** both **Ask whether to keep or remove from Tag Library** and **Ask
  before assigning category to new tags**.
- **External tools:** the image editor executable used by "Open Image in
  Configured Editor".
- **Footer:** `Remove App Data…` and `Reset to Defaults`.

</details>

**Reset to Defaults** first saves a backup of all your settings (the message
tells you where) and then resets everything **except your Tag Library**, which
is kept. To undo a reset, import the backup with **`File` → `Import
Settings…`**.

You can also **export** and **import** your settings (**`File` → `Export
Settings…`** and **`File` → `Import Settings…`**), choosing which parts
(general preferences, keyboard shortcuts, auto-captioner settings, window
layout, Tag Library, completed image marks) to include. Before anything
changes, a preview shows what the file contains. Notes:

- Importing the **Tag Library** *replaces* your current one (use the Tag
  Library dialog's own Import if you want to merge instead). A file with no
  tags never empties your library — that part is skipped.
- **Completed image marks** belong to a particular set of images; they only
  apply to images that match the exported ones.
- Invalid or out-of-range values in the file are skipped. If the file can't be
  read properly, nothing is changed.

## Automatic captioning

Beyond manual tagging, TagGUI Plus can generate captions or tags for your images
locally using vision models.

<p align='center'>
  <img src='images/TagGUI_Auto-Captioner_Pane.png' alt='TagGUI Plus Auto Captioner'>
</p>

**To use it:** select the images you want in the Images pane, choose a model in
the Auto-Captioner pane, then click **`Start Auto-Captioning`**. The first use
of a model downloads and loads it (this can take a few minutes and several GB);
later runs are much faster. If you keep previously downloaded models in a local
folder, set that folder in **`Settings`** to include them in the model list.
Generated output can go to the **tag list** or the **natural language** section
of the caption.

When you start captioning with **more than one image selected**, a dialog lets
you choose to caption **all selected images** or **only the current image**
(handy in the [grid view](#tagging-variant-images) when you only want to redo one
variant), and whether to **show an alert when it finishes**. Captioning a single
image runs immediately without this prompt.

Tags the captioner **adds** to an image are flagged with a small **amber dot** in
the tag list, so you can review what changed at a glance. Each image remembers
its dots, even after you switch to other images, until the tag is selected (or
you close the app). That includes the cursor landing on it after an edit, such
as deleting the tag above it; the captioner's own changes never count. In
the grid view a tag shows a dot if any selected image has
it flagged, and selecting it there clears the dot for all of them. Renaming a
flagged tag keeps the dot; deleting it removes the dot. To start a review pass
on any images, select them and press `Ctrl`+`U` to flag all their tags (except
the tags currently selected in the tag list); `Ctrl`+`Shift`+`U` clears the
dots.

You can keep working while captioning runs, but **Undo/Redo are unavailable**
until it finishes, and loading another folder asks you to cancel or wait first.
Closing the app cancels the run.

### Supported models

TagGUI Plus supports two kinds of models:

- **Caption models** produce natural-language descriptions: **Florence-2**,
  **JoyCaption**, **Moondream**, **Phi-3-Vision**, **Kosmos-2**,
  **LLaVA / LLaVA-Next / LLaVA-Llama-3**, and the **Qwen-VL** family —
  including **Qwen2-VL**, **Qwen2.5-VL**, and **Qwen3-VL** (with both
  `Instruct` and `Thinking` variants).
- **Tagger models** produce booru-style tags: the **WD (Waifu Diffusion)
  Tagger** family and the **PixAI Tagger** — including **PixAI v0.9**
  (`deepghs/pixai-tagger-v0.9-onnx`) and **PixAI v1.0**
  (`Mexes/pixai-tagger-v1.0-onnx-fp32-fp16-int8`). The v1.0 repository ships
  FP32, FP16, and INT8 weights; the **Precision** setting picks which to use
  (default **FP32** for the best accuracy).

> Qwen3-VL requires a recent Transformers version, which the pinned
> `requirements.txt` already provides.

You can also caption with any image-capable model you run in **LM Studio** —
see the next section.

### Using models from LM Studio

[LM Studio](https://lmstudio.ai/) (including **LM Studio Bionic**) is a
separate app that runs downloaded models, including **GGUF** files that
TagGUI Plus can't load itself. Once its **Local API server** is turned on,
TagGUI Plus can send each image and your prompt to it and use the answer as
the caption. Nothing extra needs to be installed in TagGUI Plus.

**Setting it up**

1. In LM Studio, download a model **that can read images** (it is labelled
   *Vision*). For GGUF models, the image-reading part is a separate
   `mmproj` file that LM Studio downloads along with the model.
2. Open LM Studio's **Local API server** page and switch the server **on**.
   Note the address it shows (usually `http://127.0.0.1:1234`).
3. In TagGUI Plus, open **`Settings`** and, in the **Auto-Captioner Panel**
   section:
   - tick **Use models running in LM Studio's "Local API server"**;
   - check that **LM Studio server address** matches the address from step 2;
   - leave **LM Studio API token** empty unless LM Studio's server is set to
     require an API token. If it is, paste the token and click **`Save
     Token`**. Like the wiki API keys, the token is kept in your system
     password store (Windows Credential Manager on Windows), not in TagGUI
     Plus's settings, so it is never included in exported settings.
     **`Remove Token`** deletes it;
   - click **`Test Connection`**. It lists the image-capable models LM
     Studio offers, or explains what's wrong.
4. Close Settings. The **Model** dropdown in the Auto-Captioner pane now starts
   with entries named **`LM Studio: <model name>`**. The list is refreshed
   every time you open the dropdown, so models you download later appear too.

**How it behaves**

- You don't need to load the model in LM Studio first; it loads automatically
  on the first caption (the progress is shown in the Auto-Captioner console).
  The model's load settings (context length, GPU offload, etc.) are the ones
  you chose in LM Studio.
- **Ignore LM Studio's system prompt:** LM Studio normally adds the system
  prompt you set for the model in LM Studio. Tick this box (shown only for
  `LM Studio:` models) to caption without it, so only TagGUI Plus's Prompt is
  used.
- The **Prompt**, **Start caption with**, **Destination**, **Maximum tokens**,
  **Use sampling**, **Temperature**, **Top-k**, **Top-p** and **Repetition
  penalty** settings are sent to LM Studio. Settings that only apply to models
  TagGUI Plus runs itself (Device, Load in 4-bit, Number of beams, etc.) are
  hidden. With **Use sampling** off, the temperature sent is 0, giving the
  most predictable captions.
- **Thinking:** for models that can "think" before answering, a **Thinking**
  dropdown appears with the settings LM Studio allows for that model (for
  example Off and On, or Off, Low, Medium and High). It starts at **Off**, as
  thinking makes every caption much slower, and is remembered per model.
  Thinking can make descriptions more careful and accurate. It counts towards
  **Maximum tokens**, so raise that to at least 2000 (up to 16384) in the
  advanced settings, or the model may run out of tokens before writing the
  caption.
- When captioning starts, the console shows the model's precision as reported
  by LM Studio (for example `Q4_K_M, 4-bit`). Higher-precision versions (such
  as Q8) describe images more accurately but need more memory; download and
  choose them in LM Studio.
- Images are sent at their full size as lossless PNGs (rotated to match their
  orientation tag); the model scales them to the resolution it supports.
- **Graphics card memory:** LM Studio and TagGUI Plus share your graphics
  card, so TagGUI Plus frees its own loaded model before captioning with LM
  Studio. If the option **Unload LM Studio's models when no longer needed** is
  ticked (it is by default),
  switching back to a built-in model such as PixAI Tagger first unloads LM
  Studio's models, and so does closing TagGUI Plus. This only happens if TagGUI
  Plus captioned with LM Studio since it was opened, and it unloads every model
  loaded in LM Studio, including ones you loaded yourself. The **`Unload
  model`** button also unloads LM Studio's models when an `LM Studio:` model is
  selected or was used.
- **Cancelling** stops LM Studio straight away, even partway through a
  caption.
- **If LM Studio is closed or stops responding:** captioning stops with a
  message, and captions already written are kept. If LM Studio was closed,
  TagGUI Plus stops trying to unload its models, since closing LM Studio
  already frees them. When closing TagGUI Plus, it waits at most a few seconds
  for an unresponsive LM Studio.

### Captioning options

<details>
<summary>Prompt, destination, and generation options (click to expand)</summary>

- **`Prompt`** — instructions for the model. You can insert per-image
  information with template variables: `{tags}` (the image's tags), `{name}`
  (file name without extension), and `{directory}` / `{folder}` (containing
  folder name). Example: `Describe the image using these tags: {tags}`.
- **`Start caption with`** — text every generated caption begins with.
- **`Destination`** — send output to **`Tags`** or **`Natural language`** (saved
  per model).
- **`Tag position`** / **`Natural language position`** — where generated text is
  inserted relative to existing content.
- **`Remove tag separators in caption`** — strip commas from generated captions
  before adding them as tags.
- **`Discourage from caption`** — comma-separated words/phrases to avoid (e.g.
  `appears,seems,possibly`). Not guaranteed due to tokenization.
- **`Include in caption`** — comma-separated words/phrases that should appear;
  use `|` to let the model pick one from a group (e.g.
  `cat,orange|white|black`).
- Standard generation parameters (beams, sampling, temperature, top-k/top-p,
  repetition penalty, token limits, etc.) are also available and follow the
  [Hugging Face generation docs](https://huggingface.co/docs/transformers/main/en/main_classes/text_generation#transformers.GenerationConfig).

</details>

<details>
<summary>Tagger options and tag-filter rules (WD / PixAI taggers)</summary>

Tagger models add extra options: **show probabilities**, a **minimum
probability** threshold, a **maximum number of tags**, a **`Precision`**
selector (see below), and **`Tag filters`**.

**Precision (PixAI v1.0)** — the **`Precision`** dropdown appears for taggers
that publish multiple weight files (currently PixAI Tagger v1.0) and chooses
which to load:

- **FP32** (default) — full precision, best accuracy, largest download
  (~1.9 GB) and highest memory use.
- **FP16** — half precision, meant for the GPU. On the GPU it is smaller and
  faster with essentially the same tags; on the CPU it is *slower* than FP32
  (CPUs have no native FP16 math), so use it with the GPU.
- **INT8** — 8-bit quantized, the smallest and a good fast option on the CPU;
  its tags differ very slightly from FP32.

**Device (CPU / GPU)** — the **`Device`** dropdown also applies to the taggers.
Choosing **`GPU if available`** runs tagging on the GPU when a GPU-capable ONNX
Runtime is installed, and automatically falls back to the CPU otherwise. On
Windows the pinned `requirements.txt` installs the **DirectML** build of ONNX
Runtime, which enables any DirectX 12 GPU (NVIDIA, AMD, or Intel) while keeping
full CPU support; other platforms use the CPU build. A sensible pairing is
**GPU + FP16** or **CPU + FP32/INT8**.

**`Tag filters`** are comma-separated rules to exclude or rewrite generated
tags. Each comma-separated item is one rule.

- `solo` — remove the exact tag `solo`
- `1girl:person` — replace the exact tag `1girl` with `person`
- `red*` — remove tags starting with `red` (on word boundaries)
- `*hair:wig` — replace a trailing `hair` phrase with `wig`
- `*hair*:wig` — replace `hair` anywhere inside a tag

**Exclude rules**

| Rule | Effect | Example matches | Example non-matches |
| --- | --- | --- | --- |
| `phrase` | Remove only the exact tag | `hair` | `black hair`, `facial-hair` |
| `phrase*` | Remove tags that start with the phrase | `red`, `red eyes`, `red+vehicle` | `orange red`, `redirect` |
| `*phrase` | Remove tags that end with the phrase | `hair`, `black hair`, `facial-hair` | `hair style`, `chair` |
| `*phrase*` | Remove tags containing the phrase | `hop scotch`, `my hop`, `my-hop-tag` | `hope` |

**Replace rules**

| Rule | Effect | Example output |
| --- | --- | --- |
| `source:target` | Replace the exact tag | `hair → wig` |
| `source*:target` | Replace the matching prefix phrase | `red eyes → blue eyes` |
| `*source:target` | Replace the matching suffix phrase | `black hair → black wig` |
| `*source*:target` | Replace the matching internal phrase | `big hair style → big wig style` |

Word boundaries are any non-alphanumeric character (spaces, `+`, `-`, etc.).
Exact rules run before wildcard rules, and replace rules run before exclude
rules. To use a literal comma or colon, wrap **that whole side** in double
quotes. Quote the **target** for a colon in the replacement (e.g.
`smile:":)"`), or quote the **source** when the tag itself contains a colon
(e.g. `"rating:e":explicit`). If a replacement contains commas, it is inserted
as multiple tags.

</details>

## Advanced syntax reference

Both the image filter and the tag filters support prefixes, wildcards, and
logical operators. The full details live in the collapsible sections below.

### Image filtering syntax

Click a tag in the **All Tags** pane to filter for it, or type a filter in the
**`Filter Images`** box for more control.

<details>
<summary>Full image filter syntax (click to expand)</summary>

**Text prefixes**

- `tag:` — images that have the term as a tag (`tag:cat`)
- `caption:` — the term appears anywhere in the caption string
- `nl:` — natural language content or presence (`nl:true`, `nl:false`,
  `nl:"red coat"`)
- `complete:` — completion state (`complete:true`, `complete:false`)
- `name:` — the term appears in the file name
- `path:` — the term appears in the full file path
- `category:` — the image has a tag in a category whose name contains the term
  (`category:character`); `category:none` or `category:uncategorized` finds
  images with a tag that has no category
- No prefix — matches the caption **or** file path

Matching ignores upper/lower case.

**Numeric prefixes** (operators `=`/`==`, `!=`, `<`, `>`, `<=`, `>=`)

- `tags:` — number of tags (`tags:=13`, `tags:!=7`)
- `chars:` — characters in the caption (`chars:<100`, `chars:>=30`)
- `tokens:` — tokens in the caption (`tokens:>75`, `tokens:<=50`)

**Spaces and quotes** — wrap terms containing spaces in quotes:
`tag:"orange cat"`. Escape inner quotes with `\`, or mix quote types:
`tag:'orange "cat"'`.

**Wildcards** — `*` matches any number of characters, `?` matches one.
`tag:*cat` matches `orange cat`, `large cat`, and `cat`.

**Combining filters** — `NOT`, `AND`, `OR` (lowercase works too). Precedence is
`NOT` > `AND` > `OR`; use parentheses to change it, e.g.
`tag:cat AND (tag:orange OR tag:white)`.

</details>

### Tag filtering syntax

The **`Search Tags`** box in the All Tags pane and the **`Filter Tag Library`**
box in the Tag Library use the same style of syntax, applied to each tag.

<details>
<summary>Full tag filter syntax (click to expand)</summary>

**Text prefixes**

- `tag:` — tags whose name matches the term (wildcards allowed):
  `tag:*hair` matches `long hair`, `short hair`
- `category:` — tags in a category whose name contains the term
  (`category:Character`); use `category:none` or `category:uncategorized` for
  tags with no category
- No prefix — matches tags whose name contains the term

**Numeric prefixes** (operators `=`/`==`, `!=`, `<`, `>`, `<=`, `>=`)

- `count:` — how many times a tag is used (All Tags pane only): `count:>10`
- `length:` — number of characters in the tag name: `length:<=3`

Spaces/quotes, wildcards, and `NOT` / `AND` / `OR` work the same as in the image
filter. Example: `category:"Character" AND NOT tag:*_hair`.

</details>

### Marking images as complete

As you tag, you can mark images as **complete** to track your progress. This
marker is stored separately by TagGUI Plus (in `completion_cache.json`) and is
**never written to your caption files**, so it never becomes part of your
dataset. It persists across sessions and folder changes.

- Mark/unmark with **`Ctrl`+`K`** / **`Ctrl`+`Shift`+`K`**, or via the
  right-click menu. Both can be undone with **Undo** (`Ctrl`+`Z`).
- Completed images show a green check in the thumbnail corner (toggle it in
  Settings).
- Press **`Ctrl`+`Shift`+`J`** to jump to the first incomplete image, or filter
  with `complete:false`.

## Controls and context menus

Keyboard shortcuts are fully customizable in **`Settings` → `Keyboard
shortcuts`**; the defaults are listed below.

### Global

| Action | Shortcut |
| --- | --- |
| Load / Reload Directory | `Ctrl`+`Alt`+`L` / `F5` |
| Settings | `Ctrl`+`Alt`+`S` |
| Exit | `Ctrl`+`W` |
| Undo / Redo | `Ctrl`+`Z` / `Ctrl`+`Y` |
| Find and Replace | `Ctrl`+`R` |
| Batch Reorder Tags | `Ctrl`+`B` |
| Tag Library | `Ctrl`+`L` |
| Danbooru / Gelbooru Wiki | `Ctrl`+`D` / `Ctrl`+`G` |
| Previous / next image | `Ctrl`+`Up` / `Ctrl`+`Down` |
| Jump to first untagged / incomplete image | `Ctrl`+`J` / `Ctrl`+`Shift`+`J` |
| Toggle `Natural language mode` / `Current image only` (mode button) | `Ctrl`+`Space` |
| Focus mode (also in the `View` menu): full screen showing only the image preview, with a bottom-right control bar (◀ / ▶ previous / next image — within a multi-image selection they move through the selected images like `Left` / `Right`, turning grid pages as needed, without losing the selection — the image count (within a selection, e.g. `Image 1 / 4` for a grid of 4), and an `Auto-Caption` button that turns into `Cancel Captioning` with progress while a run is going, filling up like a progress bar when captioning several images; captioning errors pop up because the console is hidden), and the Image Tags pane; `Esc` also exits, and `Alt+F` / `Alt+S` exit before focusing their box; `Alt+C` outlines the `Auto-Caption` button; after starting auto-captioning with `Alt+C`, `Enter`, focus returns to where it was (e.g. the selected tag); leaving focus mode also keeps focus where it was | `F11` |

### Focus shortcuts

| Focus | Shortcut |
| --- | --- |
| `Filter Images` box | `Alt`+`F` or `Ctrl`+`F` |
| `Add Tag` box | `Alt`+`A` |
| Image Tags list | `Alt`+`I` |
| `Search Tags` box | `Alt`+`S` |
| `Start Auto-Captioning` button | `Alt`+`C` |

### Images pane

- Zoom preview: mouse wheel or `Ctrl`+`+` / `Ctrl`+`-`; pan: drag or
  `Alt`+arrows; reset: double-click or `Ctrl`+`0`
- First / last image: `Home` / `End`
- Select multiple: `Ctrl`/`Shift`+click; Select all: `Ctrl`+`A`; Invert:
  `Ctrl`+`I`
- Switch between selected images without changing the selection: `Left` /
  `Right`
- Mark complete / incomplete: `Ctrl`+`K` / `Ctrl`+`Shift`+`K`
- Add / clear amber "unviewed" dots on the tags of the selected images (see
  [Automatic captioning](#automatic-captioning)): `Ctrl`+`U` /
  `Ctrl`+`Shift`+`U`
- Copy the current image to the clipboard: `Ctrl`+`Shift`+`I`; drag thumbnails
  out to copy the files elsewhere
- **Right-click menu:** copy tags/caption/name/path/image, paste tags, open image or
  caption file, open in your configured editor, rename the image file, move or
  copy images to another folder, delete images, mark complete/incomplete, and
  mark tags as unviewed / clear unviewed tag markers.
  When several images are selected, the open/rename actions target the **current**
  (highlighted) image.

### Image Tags pane

- Add a tag: type in `Add Tag` and press `Enter`; accept first suggestion:
  `Ctrl`+`Enter`
- Add a tag to multiple images: select them first, then add the tag
- Rename a tag: double-click or `F2`; delete: `Delete`; reorder: drag and drop
- **Right-click a tag:** copy it, view it on the Danbooru/Gelbooru wiki, or
  assign/clear its category.
- With **multiple images selected**, tags are grouped into `Common` and
  `Differences` (each with a `k/N` badge), and the `Current image only` toggle
  sends new tags to all selected images or only the current one — see
  [Tagging variant images](#tagging-variant-images).

### All Tags pane

- Select a tag to filter images for it, or click to add it to selected images
  (depending on the click-action setting)
- Rename every instance: double-click or `F2`; delete every instance: `Delete`
- **Right-click a tag:** copy, wiki lookup, assign/clear category.

---

Original app by [jhc13](https://github.com/jhc13/taggui). This fork's additional
changes were vibe coded with GitHub Copilot and are shared as-is.
