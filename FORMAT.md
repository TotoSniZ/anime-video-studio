# File formats, version 1

Every file of the Studio is readable text (JSON or Markdown, UTF-8) and carries `"format": 1`. A later version must still open a project written in an earlier format. Unknown fields are ignored, never an error. File names, fields and values are in English in every language.

## A project folder

```
projects/duel-at-the-summit/
  my-workflow.json            the steps of this project
  state.json                  versions, validations, budget and spending
  idea.md  script.md  style.md
  characters/kaen/            sheet.md, kaen-v1.png, kaen-v2.png
  locations/peak/             sheet.md, peak-v1.png
  episodes/01/
    shots.json  corrections.json
    images/  audio/  clips/  final/  edit/       image-03-v2.png, voice-03-v1.wav...
```

A version is never overwritten: a new one gets the next number. Copying the folder copies the whole project.

## Element names

An element is `kind` or `kind:name`: `idea`, `script`, `style`, `music`, `animatic`, `edit`, `finish`, `export`, `handoff`, `character:kaen`, `location:peak`, and for shot 3 `shot:3`, `image:3`, `voice:3`, `clip:3`, `final:3`. Shot numbers never change, even when the order changes.

## `my-workflow.json`: the steps

The `workflow` part of a template, copied in each project, that can change it.

```json
{ "format": 1,
  "phases": [ { "id": "story", "steps": [
    { "id": "script", "screen": "script", "elements": ["script", "shot"] },
    { "id": "check-story", "screen": "check", "check": true, "elements": ["idea", "style", "script", "shot", "character", "location"] } ] } ],
  "elements": {
    "image": { "per": "shot", "task": "image", "needs": ["shot#visual", "characters", "location", "style"] },
    "clip":  { "per": "shot", "task": "video", "needs": ["image", "shot#motion"], "gates": ["characters", "location", "animatic"] } } }
```

| Field | Content |
| --- | --- |
| `phases` | The order shown on the left. A step has a stable `id`, a `screen` and its `elements`. `check: true` is a human check |
| `elements` | How each kind of element is made: `per` `shot` or `name`, the AI `task`, and what it `needs`: a change there means making it again |
| `needs` | `shot#visual`, `shot#dialogue`, `shot#motion` and `shots#timing` are parts of a shot: changing a line does not change the picture |
| `mix` in `needs` | The settings of the edit. `revision: 2` in the file: the project knows them; an older file gets them when it is opened |
| `gates` | What must also be validated before a paid creation, besides everything in `needs` |

Remove a step, move it, or add a check by editing `phases`. The names of the steps are stable: `idea`, `script`, `characters`, `check-story`, `images`, `audio`, `animatic`, `check-animatic`, `clips`, `sorting`, `edit`, `check-draft`, `conversion`, `finishing`, `export`, `check-final`.

## A template: `templates/<id>.json`

`name`, `video` (`ratio`, `duration_s`), `style`, `questions` with suggested answers, `checks` (what to look at), each in `fr` and `en`; `prompts` (sentences sent to the AIs, with `{description}`, `{action}`, `{style}`...); and `workflow`, as above. A new file here is a new kind of project: nothing else to change.

## `shots.json`

```json
{ "format": 1, "shots": [ {
  "shot": 3, "duration_s": 3.0, "characters": ["kaen"], "location": "peak",
  "framing": "close-up", "camera": "slow push-in", "action": "Kaen slowly draws his sword", "end_action": "",
  "speaker": "kaen", "dialogue": "The mountain is in no hurry.", "sound": "wind",
  "prompt": "", "motion_prompt": "", "state": "validated"
} ] }
```

The list is in the order of the film. `dialogue` may hold several lines, one for each reply; `Kaen: Come.` names who speaks, otherwise it is `speaker`. `prompt` and `motion_prompt` are optional: tags for picture AIs that prefer them, and a description of the movement. `state` is written for other programs; the Studio computes it.

`video` in `state.json` holds `ratio`, `duration_s` (wanted length of the film) and `duration_chosen` (the user set it).

## The editing folder: `episodes/01/renders/handoff-v1/`

`film.xml` (Final Cut Pro 7 XML, read by DaVinci Resolve and Premiere Pro), `media/` (one ProRes file for each shot with its unused part, one WAV for each voice, sound and for the music), `subtitles.srt`, `subtitles.ass` (white letters, black edge) and `READ-ME.txt`. `media/subtitles.mov` holds the same subtitles on a transparent background, already on their own track.

## `corrections.json`

```json
{ "format": 1, "corrections": [ {
  "id": 1, "shot": 3, "timecode": "00:00:06.500", "color": "orange",
  "area": [[0.41, 0.52], [0.47, 0.5], [0.49, 0.57]],
  "text": "The hand has six fingers", "source": "voice",
  "scope": "shot", "stage": "edit", "fix": "auto", "status": "todo"
} ] }
```

| Field | Values |
| --- | --- |
| `timecode` | Position in the film when the remark was made |
| `area` | Points of the drawn circle, from 0 to 1, from the top left corner; empty if nothing was circled |
| `source` | `text` or `voice` |
| `scope` | `moment`, `shot` or `episode` |
| `stage` | Film watched: `animatic`, `edit` or `finish` |
| `fix` | What to make again: `auto`, `image`, `clip`, `voice` or `edit` |
| `status` | `todo`, `doing`, `to_check` (compare before and after), then `done` or `refused` |

## `state.json`

For each element: its `versions` (`id`, date, `file` or `text`, `ai`, and `inputs`: the exact versions it was made from), the `current` one and the `validated` one. An element must be made again when one of its `inputs` is no longer the current one. `video_ai` holds the AI chosen for some shots only (`{"3": "wan-2.2"}`); the other shots follow the settings. `forecast` keeps the estimate made before the first payment of each shot. `mix` holds the settings of the edit, only where they differ from the usual: `shots` (`start_s` cut at the beginning, `length_s`, `join`: `cut`, `dissolve` or `black`, `clip_volume`, `voice_volume`, `speech`: `auto`, `clip` or `voice`), `sounds` (added effects: `shot`, `at_s`, `volume`, `file`) and `music_volume`. `ledger` lists each payment with the announced and the real price.

## The card of an AI: `ai/<id>.json`

| Field | Content |
| --- | --- |
| `format`, `id`, `name` | 1, the file name, and the displayed name in `fr` and `en` |
| `connector` | File in `studio/connectors/` that talks to it |
| `tasks` | Among `image`, `video`, `voice`, `music`, and `upscale`, which enlarges the free clips and is used as soon as it is installed |
| `access` | `local` or `online` |
| `lane` | `gpu` (one at a time), `cpu` or `online` (several at once) |
| `inputs` | Among `text`, `references`, `source_image` (retouch), `start_image`, `end_image` |
| `max_references` | Number of reference pictures |
| `duration_s` | Shortest and longest video, in seconds; `whole_seconds: true` if it only knows whole ones |
| `render_time` | For a slow AI on this computer: `minutes` needed for `clip_s` seconds of video, and `on`, the graphics card of the example |
| `draft`, `draft_days` | It makes a cheap draft that can be converted, and for how long |
| `sound`, `speaks` | The video comes with its own sound; it also says the dialogue, lips included, when the lines are in the request |
| `price` | In USD: `per_image`, `draft_per_s`, `final_per_s`, or `per_s`. Empty = free |
| `key` | Name of the access key it needs |
| `checked_on` | Date the price and limits were last checked |
| `tested_on` | Computers where a real try worked: system, graphics card, memory |
| `recommended` | For a free local AI: chosen by itself if it is ready, highest number first |
| `size_gb`, `link`, `licence`, `install` | Information shown before an installation |

Anything else in a card belongs to its connector.
