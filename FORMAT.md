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

An element is `kind` or `kind:name`: `idea`, `script`, `style`, `music`, `animatic`, `edit`, `finish`, `export`, `character:kaen`, `location:peak`, and for shot 3 `shot:3`, `image:3`, `voice:3`, `clip:3`, `final:3`. Shot numbers never change, even when the order changes.

## `my-workflow.json`: the steps

A copy of `templates/<name>.json`, that each project can change.

| Field | Content |
| --- | --- |
| `questions` | Asked at the beginning, with suggested answers in each language |
| `kinds` | How each kind of element is made: the AI task it uses, and what it depends on |
| `phases` | The order shown on the left. Each phase has `steps`; a step has an `id`, a screen and its elements, and a human check has its list of points to verify |
| `prompts` | Sentences sent to the AIs, with `{description}`, `{action}`, `{style}`... |

Remove a step, move it, or add a check by editing `phases`. The names of the steps are stable: `idea`, `script`, `characters`, `check-story`, `images`, `audio`, `animatic`, `check-animatic`, `clips`, `sorting`, `edit`, `check-draft`, `conversion`, `finishing`, `export`, `check-final`.

## `shots.json`

```json
{ "format": 1, "shots": [ {
  "shot": 3, "duration_s": 3.0, "characters": ["kaen"], "location": "peak",
  "framing": "close-up", "camera": "slow push-in", "action": "Kaen slowly draws his sword", "end_action": "",
  "speaker": "kaen", "dialogue": "The mountain is in no hurry.", "sound": "wind",
  "prompt": "", "motion_prompt": "", "state": "validated"
} ] }
```

The list is in the order of the film. `prompt` and `motion_prompt` are optional: tags for picture AIs that prefer them, and a description of the movement. `state` is written for other programs; the Studio computes it.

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
| `status` | `todo`, `doing`, then the user's decision |

## `state.json`

For each element: its `versions` (`id`, date, `file` or `text`, `ai`, and `inputs`: the exact versions it was made from), the `current` one and the `validated` one. An element must be made again when one of its `inputs` is no longer the current one. `ledger` lists each payment with the announced and the real price.

## The card of an AI: `ai/<id>.json`

| Field | Content |
| --- | --- |
| `format`, `id`, `name` | 1, the file name, and the displayed name in `fr` and `en` |
| `connector` | File in `studio/connectors/` that talks to it |
| `tasks` | Among `image`, `video`, `voice`, `music` |
| `access` | `local` or `online` |
| `lane` | `gpu` (one at a time), `cpu` or `online` (several at once) |
| `inputs` | Among `text`, `references`, `source_image` (retouch), `start_image`, `end_image` |
| `max_references` | Number of reference pictures |
| `duration_s` | Shortest and longest video, in seconds; `whole_seconds: true` if it only knows whole ones |
| `draft`, `draft_days` | It makes a cheap draft that can be converted, and for how long |
| `sound` | The video comes with its own sound |
| `price` | In USD: `per_image`, `draft_per_s`, `final_per_s`, or `per_s`. Empty = free |
| `key` | Name of the access key it needs |
| `checked_on` | Date the price and limits were last checked |
| `recommended` | For a free local AI: chosen by itself if it is ready, highest number first |
| `size_gb`, `link`, `licence`, `install` | Information shown before an installation |

Anything else in a card belongs to its connector.
