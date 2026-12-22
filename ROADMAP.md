# What comes next

[Français](ROADMAP.fr.md)

What is missing, in the suggested order. Nothing is promised or dated: the order changes with your feedback. "Done" means really tried.

**Want to help?** The lines with 🖐 only need someone who has the right computer. See [Contributing](CONTRIBUTING.md).

## 1. Work on more computers

| System | State | What is left |
| --- | --- | --- |
| Windows 11 | Done | |
| Linux 🖐 | The automatic tests pass (Ubuntu, with the simulator); never tried by a person | Run `start.sh`, make a film with the simulator, then with ComfyUI; a free voice, since the Windows one does not exist there |
| Mac (Apple chip) 🖐 | Planned in the code, never tried | The same; measure whether local video is usable |
| Android, iPhone | Not possible as a program: Claude Code, FFmpeg and the AIs need a computer | Study a **remote control**: watch and correct from the phone, on the home network. Today the Studio only answers its own computer; opening it needs real security work |

| Graphics card | Pictures, video, enlargement (ComfyUI) | Actor voices (VoxCPM2) |
| --- | --- | --- |
| NVIDIA | Done with an RTX 5080 | Planned, not tried |
| AMD 🖐 | Supported by ComfyUI (on Windows: RX 6000 and newer); not tried with the Studio | The Studio's installation is made for NVIDIA: to be adapted |
| Intel Arc 🖐 | Supported by ComfyUI; not tried with the Studio | To be adapted |
| Apple chip 🖐 | Supported by ComfyUI; not tried with the Studio | To be adapted |
| Another brand | As soon as ComfyUI supports it: the Studio never talks to the card directly | |
| None | Online AIs, or the simulator | Windows voices |

To build:
- Recognise the card and its memory at the first start, then suggest the AIs that fit in it.
- Install ComfyUI from "Tools and budget", in the version that suits the card.
- Recipes for 8 and 12 GB of memory (Wan 2.2 5B, lighter versions).

## 2. Add an AI in a few minutes

Today: a card in `ai/`, and often no code ([Add an AI](ADD-AN-AI.md)). To build:
- **An "Add an AI" button**: drop a ComfyUI workflow, the Studio recognises the fields, writes the card and makes a try.
- **A check of the card** that says plainly what is missing.
- **A comparison**: the same picture and movement with two AIs, side by side, with time and price.
- **A shared list of cards**, each with the computers where it worked (`tested_on`).
- A warning when the price on a card has not been checked for three months.

### Choose your assistant: ChatGPT and others

Today, only **Claude Code** can work behind the page. The goal: each person uses the assistant they already have, such as ChatGPT, Gemini, or a free AI on their own computer.

- The Studio talks to Claude through MCP, an open standard, in one separate file (`studio/bridge_mcp.py`). The start (`studio/launch.py`), the waiting loop (`studio/hooks.py`) and the instructions (`CLAUDE.md`) are still made for Claude Code.
- To build: one card for each assistant, as for picture and video AIs, and a choice in "Tools and budget".
- To check for each one: does it stay listening, may it be used this way with the person's subscription, can it be limited to the Studio tools only, without access to files or commands?
- A new assistant is accepted when it passes the same 30 test phrases as Claude (`tests/phrases.py`), in English and French.

## 3. Improve the workflow

**The current workflow is a starting point, certainly not the best one.** It has never been tested end to end with paid AIs. Every step may be questioned: its order, what is asked of the person, what Claude does alone, the links with the AIs.

Known weak points:

| Link | Today | To improve |
| --- | --- | --- |
| Claude ↔ Higgsfield | By API key, tested against a pretend service only. With the subscription, each clip is created on the site, downloaded and imported by hand | Try it for real; find a simpler way for the subscription, within the rules of the service; keep drafts longer than its 7 days |
| Claude ↔ fal.ai | By API key, tested against a pretend service only | Try it for real, compare quality, time and price with Higgsfield |
| Claude ↔ ComfyUI | Pictures, clips and enlargement really tried on one computer | Easier installation, other cards, faster recipes |
| Claude ↔ the person | Questions, remarks on the paused picture, voice | Fewer questions and clicks, fewer shots to make again |

**You found better?** Share your steps (`my-workflow.json`) and your test report: time, cost, shots made again. You use other tools? [Your experience](https://github.com/TotoSniZ/anime-video-studio/issues/new?template=01-experience.yml) helps just as much.

To build:
- Really try Kling 4.5 with a dialogue, and opening the edit in DaVinci Resolve and Premiere Pro.
- Keep the same face from shot to shot: compare the methods for reference pictures.
- A library of free sound effects, and effects made by a local AI.
- Subtitles in several languages, a colour for each character, a choice of font.
- Several episodes in one project, with the same characters and settings.
- Use a template of steps shared by someone else.
- Night rendering: start all the free clips in the evening, with a summary in the morning.

### Draw directly on a shot 🖐 (we are looking for someone who draws)

Today, you can circle a defect and describe it, or import a picture corrected in your own software (Krita, Photoshop, Clip Studio...). You cannot draw in the Studio.

**This tool must be designed by someone who draws, not only by a developer.** If you do, tell us how you work, even without writing any code: your comments and sketches are enough to begin.

First ideas, to be changed by that person:
- **Layers:** the shot below, the drawing above; show, hide, opacity, order.
- **Tracing paper (onion skin):** see the previous and next pictures through the drawing.
- **Basic tools:** brush with pen pressure, eraser, colour picker, selection, undo, zoom and rotation.
- **From the drawing to the film:** a rough sketch guides the picture AI, which cleans it in the style of the film; or the finished drawing is kept exactly as it is. The clip is then made again from it, with its price shown before if it is paid.
- **Open elsewhere:** send the layers to a drawing program and take them back.
- The original is always kept, as for every version.

## 4. Speak every language 🖐

| Part | English | French | Other languages |
| --- | --- | --- | --- |
| The page | Done, by default | Done | One file each, to be translated |
| The guide and the documents | Done, the reference | Done | To be translated |
| Spoken commands ("pause", "next shot") | Done | Done | To be written |
| Voices and subtitles of the film | Depends on the voice chosen | Depends on the voice chosen | Depends on the voice chosen |

Suggested first: Spanish, Portuguese, German, Japanese, Chinese, Korean. Then languages written from right to left, such as Arabic, which also need the page to be adapted. How to do it: [Translate](CONTRIBUTING.md#translate). To build: a table that shows how much of each translation is done, and which ones are late.

## 5. Check that it is better

A change of the workflow enters the official version if it improves one of these measures without spoiling the others: steps finished without help, the person's time, number of shots made again, cost, mark given to the result. The same small film (7 shots, 19 seconds) is the comparison for each version.

## What will not change

Nothing paid without your click. No usage tracking. No account to create for the Studio. Your projects stay with you, in readable files.
