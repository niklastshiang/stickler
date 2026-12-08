# The website

`site/` is Stickler's website (SPEC.md "Website"): plain HTML and CSS in English (`site/`) and
German (`site/de/`), for drummers and pianists who are not technical. It goes online at
**https://stickler.tshia.ng** with release 8, the release with the Mac app.

## Look at it locally

```bash
python3 -m http.server -d site 8000      # then open http://localhost:8000
```

`http.server` cannot serve byte ranges, so the video cannot be seeked there, and it shows its
own page instead of `404.html`. GitHub Pages does both.

## Change it

- **Both languages together.** Every page exists as `site/<page>.html` and
  `site/de/<page>.html`; `tests/test_site.py` fails when the two differ in sections (ids),
  pictures, downloads or outside links.
- **Every instrument alike** (SPEC.md "Change 2026-12-08"): a new one gets a card in
  `#instruments` and `#good`, a group in `#needs` and a section on `accuracy.html`, in both
  languages; first add it to `INSTRUMENTS` in `tests/test_site_instruments.py`, which then names
  what is missing.
- **Facts from the repository**, not from memory: numbers from the README's results, sizes from
  the setup texts (`src/stickler_app/setup.py`), times from `docs/requirements.md`.
- **No script but `site/site.js`**, nothing from other servers, no inline styles: the Content
  Security Policy in every page allows only the site itself. The tests check it.
- **Pictures and video** come from the app, recorded with "Reach The Top" by Shane Ivers (CC BY 4.0,
  the free MP3 from [silvermansound.com](https://www.silvermansound.com/free-music/reach-the-top), in
  `data/own/reach-the-top/`, not in git), once light and once dark: the drums, then the piano. The
  piano's results are made first (about 10 minutes), so the recording shows no wait for them. The
  light run also writes the README's `docs/screenshots/overview.gif`:

  ```bash
  song="data/own/reach-the-top/Reach The Top.mp3"
  uv run stickler piano "$song" --out data/own/reach-the-top
  scripts/gtk.sh demo "$song" --video site/images --stills site/images --piano cache --start 35.3
  scripts/gtk.sh demo "$song" --dark --no-gif --video site/images --stills site/images --piano cache --start 35.3
  ```

  The README's and AppStream's stills and the share picture are taken from those:

  ```bash
  cp site/images/sheet.png site/images/piano.png site/images/corrections.png docs/screenshots/
  cp site/images/sheet-dark.png docs/screenshots/dark.png
  magick site/images/sheet.png -resize 1200x -crop 1200x630+0+0 +repage -strip site/images/share.png
  ```

- **The examples**, one song per instrument, both by Shane Ivers (CC BY 4.0, free MP3s from
  [silvermansound.com](https://www.silvermansound.com), in `data/own/`, not in git): "Saline" from its
  beginning for the drums, "Reach The Top" from 35.27 s for the piano. `scripts/site_clip.py` writes 20
  seconds with a click on every hit or a tone on every note, as the app's "Both";
  `scripts/site_story.py` the sheet music beside them and the pictures of "How it works". The shared
  cache saves the piano's separation (about 10 minutes on a laptop) the second time:

  ```bash
  export STICKLER_RESULTS_CACHE=$PWD/cache
  uv run python scripts/site_clip.py drums data/own/saline/Saline.mp3 site/media
  uv run python scripts/site_story.py analyse drums data/own/saline/Saline.mp3
  uv run python scripts/site_clip.py piano "data/own/reach-the-top/Reach The Top.mp3" site/media 35.27
  uv run python scripts/site_story.py analyse piano "data/own/reach-the-top/Reach The Top.mp3" 35.27
  uv run python scripts/site_story.py draw
  ```

  After a new song, the pages' file card, clip names, credit and alt texts change by hand, and the
  `<img>` of each `story/*.svg` takes the SVG's height (the tests name what is missing).
- **The Mac app's pictures** in "A look around" (`site/images/mac-*`) are drawn by the `mac`
  workflow (`WebsiteScreenshotTests`) from the real sheet music of the song's drums and piano, which is
  recorded here once as fixtures; then a run's pictures are fetched with `gh`:

  ```bash
  # both sides of the song; `cache` has the piano after `stickler piano` and saves its 10 minutes
  uv run python scripts/site_mac.py fixture "data/own/reach-the-top/Reach The Top.mp3" cache
  # push to a claude/mac-* branch, wait for the mac workflow, then with its run number:
  uv run python scripts/site_mac.py fetch <run>
  ```

  The workflow lets the test app record the screen (the runner has SIP off), so the window
  server's own picture is taken, with the toolbar's glass and the floating controls.

  The Windows app's pictures (`site/images/win-*`) are taken in the Windows 11 test VM
  (`docs/win-development.md`, "Testing in a Windows VM"), because the `win` workflow's runner
  has stand-in models and no sound device: install the release, put en-US first in the user's
  language list (`Set-WinUserLanguageList en-US,de-DE -Force`), write "Eyesplit", "Saline" and
  "Reach The Top" (the piano too) and take the window at 100 % scaling as `win-empty`,
  `win-analysing` (the first step done, the second running; move the song's results out of
  `cache\results\adtof` and `beat_this` before), `win-sheet` and `win-piano` ("Reach The Top"
  playing at 0:43, as in the other apps' pictures) and `win-corrections`, each also as `-dark`
  (`AppsUseLightTheme` 0, the app restarted). The window's visible frame (`DwmGetWindowAttribute`,
  `DWMWA_EXTENDED_FRAME_BOUNDS`) is sized 1002 × 701 and cut out of the VM's own screen picture
  (`screenshot.sh`) without the outermost pixel at the left, right and bottom: 1000 × 700. The top
  line is the frame's edge, through which the desktop shows; it gets the colours of the line below.
  (`PrintWindow` from a script works as well, but the script takes the focus, and the title bar
  turns grey.) Then:

  ```bash
  uv run python scripts/site_win.py take <folder with the ten win-*.png>
  ```

  Close Stickler first. The recording runs the app on an invisible screen with private
  settings; only that screen's compositor gets a D-Bus session of its own (from
  `dbus-run-session`, or where that is missing, as on Fedora 45, from `dbus-broker` as a
  transient user service that can start nothing). Without either, the window would show on the
  desktop, where it is not redrawn reliably: the pictures come out stale.
- **Check before a commit:** `scripts/check.sh task` runs the site's tests. The accessibility
  check runs in CI; locally:

  ```bash
  curl -sSfLo /tmp/axe.tgz https://registry.npmjs.org/axe-core/-/axe-core-4.14.1.tgz
  tar -xzf /tmp/axe.tgz -C /tmp package/axe.min.js
  uvx --from playwright==1.65.2 playwright install chromium
  uvx --with playwright==1.65.2 python -I scripts/site_axe.py site /tmp/package/axe.min.js
  ```

## How it is published

`.github/workflows/site.yml` runs on every push that touches the site: the tests, then
`scripts/site_release.py` fills the download cards with the newest release's files, then
axe-core checks every page in light and dark, then the result is uploaded as a Pages artifact.
It is **published** only when

- a release from 8 on is published (the release event), or
- someone runs the workflow by hand with **deploy** ticked (Actions › site › Run workflow).

## Setting up the domain (once, by the owner)

From GitHub's documentation ("Managing a custom domain for your GitHub Pages site" and
"Verifying your custom domain for GitHub Pages", read 2026-11-18). Do the steps in this order;
verifying the domain first keeps anyone else from taking it over.

1. **Verify `tshia.ng` in the GitHub account:** GitHub › your picture › Settings › Pages › Add a
   domain › `tshia.ng`. GitHub shows a TXT record; add it at the DNS provider of `tshia.ng`
   (name `_github-pages-challenge-niklastshiang`, the value GitHub shows), wait until it
   resolves, then press Verify. A verified apex covers its subdomains.
2. **Turn Pages on for the repository:** repository › Settings › Pages › Source: **GitHub
   Actions**.
3. **The DNS record:** at the DNS provider, a `CNAME` record `stickler` → `niklastshiang.github.io`
   (without the repository's name). Check it with `dig stickler.tshia.ng +noall +answer`.
4. **The custom domain:** repository › Settings › Pages › Custom domain › `stickler.tshia.ng` ›
   Save. A workflow-published site needs no `CNAME` file.
5. **HTTPS:** once the certificate is there (up to 24 hours), tick **Enforce HTTPS**. If
   `tshia.ng` has a CAA record, it must allow `letsencrypt.org`, or no certificate is issued.
6. **Let a release deploy:** repository › Settings › Environments › `github-pages` ›
   Deployment branches and tags › add the tag rule `v*`. GitHub creates the environment for the
   default branch only, and a release runs on its tag.
7. **Publish:** Actions › site › Run workflow › deploy ✓ (or wait for release 8). A page that
   still holds a placeholder (the author's words or a picture still to come:
   `[The owner…`, `[Bild folgt…`) stops the deploy.

Until the domain works, the site is at `https://niklastshiang.github.io/stickler/` after the
first deploy; its absolute links (canonical, sitemap, Open Graph, the 404 page) point to
`stickler.tshia.ng`, and `404.html` links from the domain's root, so it looks unstyled there;
check the site at its domain.
