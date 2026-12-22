# Dip'n'Dive

Right-click any link, web page or YouTube video in Chrome and get a short summary in the side panel. Then ask questions about it, by typing or by voice.

It uses the Claude or ChatGPT plan you already have, through Claude Code or Codex. There is no extra subscription and no API key.

## What you need

1. A Mac, or Windows 10 or 11.
2. Google Chrome.
3. A paid Claude plan (Pro or Max), or a ChatGPT plan that includes Codex. One is enough.

## Install

**Mac.** Open Terminal, paste this line and press Return:

```bash
curl -fsSL https://raw.githubusercontent.com/jeffersonmoss/dip-and-dive/main/install.sh | bash
```

**Windows.** Open PowerShell from the Start menu, paste this line and press Enter:

```powershell
irm https://raw.githubusercontent.com/jeffersonmoss/dip-and-dive/main/install.ps1 | iex
```

It takes a minute or two and needs no administrator password. Then Chrome opens a page with the last three steps: open the extensions page, turn on Developer mode, and load the folder it shows you. A setup page follows, where you sign in to Claude or Codex with one button. If you have neither program yet, the same page installs it for you.

macOS may say that a background item called "python" was added. That is the helper.

## Use

1. **Summarize:** right-click a link, page or video and choose Dip'n'Dive. Or press Alt+W (Option+W on a Mac) and paste a link, or click the pin in the panel for the page you are on.
2. **Ask:** type a question under the summary, or click the microphone.
3. **Playlists:** the two long arrows step through a YouTube playlist.
4. **Look back:** the hourglass opens every summary you have made, with search.
5. **Queue:** right-click a link and choose Queue to save it for later without opening the panel. The forward arrow takes you through what you queued, and each one is summarized when you reach it. Queue is a second small extension, in the `Queue` folder inside `Dip and Dive`; load it the same way as the main one. Chrome puts two items from one extension in a submenu, which is why it is separate.

Your history is also a plain text file, in the `Dip and Dive` folder inside your user folder.

## Update, repair, remove

1. **Update or repair:** run the install line again, then restart Chrome.
2. **Remove:** open the `Dip and Dive` folder in your user folder and double-click `Uninstall Dip and Dive`. Then remove the extension in Chrome. Your history stays.

## What it does on your computer

1. A small helper runs in the background and starts when you log in. Only your own computer can reach it, and only the extension has its key.
2. The helper downloads the page or the video's captions, and hands the text to Claude or Codex with their tools, files and web access switched off.
3. The text goes to Anthropic or OpenAI under your own plan and its terms. Nothing is sent anywhere else.
4. Voice questions use Chrome's built-in speech recognition, which may send the audio to Google.
5. Summaries and page text are kept on your computer. "Save transcripts of videos I watch" is off until you turn it on.
6. The helper updates its YouTube downloader, yt-dlp, about once a week, because YouTube changes often.

## Limits

1. Videos without captions and pages behind a login or paywall cannot be summarized.
2. Chrome may remind you that Developer mode is on. That is expected for an extension that is not in the Chrome Web Store.
3. Summaries can be wrong. Check the source when it matters.

## For developers

1. `helper/` is the Python helper, `extension/` the Chrome extension, `installer/` the steps shared by `install.sh` and `install.ps1`.
2. Running `install.sh` or `install.ps1` from a copy of this folder installs that copy.
3. Tests, from `helper/`: `python -m unittest tests.test_server tests.test_ask tests.test_historylog tests.test_watched tests.test_regressions`. From `extension/`: `npm test`.
4. Dependencies are pinned with hashes. After editing `helper/requirements.in`, run `uv pip compile --universal --python-version 3.13 --generate-hashes requirements.in -o requirements.txt` in `helper/`.

Dip'n'Dive is an independent project. It is not made or endorsed by Anthropic, OpenAI, Google or YouTube.

## License

[MIT](LICENSE). You may use, change and share it.
