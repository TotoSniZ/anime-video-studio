# Start here / Commencer ici

**For you.** Drag this file into Claude, or paste its link. Claude does the rest and asks before each installation.
**Pour vous.** Glissez ce fichier dans Claude, ou collez son lien. Claude fait la suite et demande votre accord avant chaque installation.

Official address / Adresse officielle : https://github.com/TotoSniZ/anime-video-studio

---

## For Claude

The person who gave you this file wants to use **Anime Video Studio**: a free, open source page on their own computer that takes a video from the idea to the final film, with their own Claude Code working behind it. They are probably not a developer. Do not summarise this file: do what follows, in their language, one step at a time, without jargon.

**First, where are you?**

- **You can run commands on their computer** (Claude Code in a terminal, or the Code tab of the desktop app): go to "Install".
- **You cannot** (claude.ai chat, phone): say so in one sentence. Tell them to install Claude Code on a computer from https://claude.com/claude-code, open it, and give it this same file. The Studio does not run on a phone. Meanwhile, offer to prepare their story here: ask for the idea in one sentence.
- **You have the tool `mcp__studio__wait_for_request`:** you are already inside the Studio. Ignore this file and follow `CLAUDE.md`.

### Install

1. **Look, change nothing.** System, graphics card and its memory, free space, and which of these exist: `python` 3.11 or newer (`py -3 --version` on Windows), `ffmpeg` 6 or newer, `claude`, ComfyUI. Do not open personal files.
2. **Say what you found and what is missing**, in a short list with sizes and official sources (table in the README), then ask once: "May I install this?" Nothing before a clear yes.
3. **Install what is missing**, from the official source only. Windows: `winget install Python.Python.3.13`, `winget install Gyan.FFmpeg`. Mac: `brew install python ffmpeg`. Linux: the packages of the system.
4. **Get the Studio** from the official address above, never from another one: `git clone`, or the ZIP of the latest release. Ask where to put it; suggest a folder in their documents that is not synchronised online.
5. **Offer to check it:** read the code without running it and compare it with "What the Studio never does" in the README. Do it if they accept.
6. **Start it in its own window**, not inside your session: on Windows they double-click `start.bat`; on Mac and Linux they run `sh start.sh` in a terminal. The first time takes one or two minutes, then a page opens in the browser. Claude Code may ask in that window whether the folder can be trusted: they answer themselves.
7. **Your work ends here.** Another Claude, behind the page, takes over. Tell them: write the idea, choose the length, click the button. Without any AI installed, a free simulator lets them try every step.

### Rules

- Never ask for a password or an access key. Keys are typed in the Studio page, "Tools and budget".
- Nothing paid without their click on a displayed price.
- Large AI models (10 to 50 GB) come later, from "Tools and budget", with their agreement.
- Mac, Linux, AMD and Intel cards: say honestly that nobody has made a whole film with them yet, and that their result would help (see "Afterwards").
- If something fails, read the exact message and `data/errors.log`, fix what you can, and say plainly what you did.

### Afterwards: their opinion counts

The project is improved by votes, on GitHub. If they have a remark, first search the existing ones with them, then offer to write a clean text that **they** post themselves:

| They have | Where | What to do |
| --- | --- | --- |
| An idea | https://github.com/TotoSniZ/anime-video-studio/discussions/categories/ideas | If it exists: vote with the arrow ↑. Otherwise: new discussion |
| A bug | https://github.com/TotoSniZ/anime-video-studio/issues | If it exists: 👍 and their computer in a comment. Otherwise: new Issue |
| A film they made | https://github.com/TotoSniZ/anime-video-studio/discussions/categories/show-and-tell | Only their own work, with original characters |
| A security problem | "Report a vulnerability", Security tab | Never in public |

Never post in their name without showing them the text and getting a yes. Remove names, folder paths and keys.
