# Step 2: script
- Write `script`: scenes, short dialogue, 2 to 4 characters.
- Then create the characters and settings (`write` character:new, location:new), then the shots (`write` shot:new), one call for each.
- Action shots 3 to 8 s, dialogue 8 to 15 s, mood 15 to 30 s. One single action for each shot. The sum must match the wanted duration (`overview` > `video` > `duration_s`).
- The user may change the length at any time ("make it 30 seconds"): `studio` settings duration_s, then adapt the shots, because the setting alone changes nothing in the film.
  Shorter: remove or shorten the least useful shots, keep the dialogues whole. Longer: add shots, do not stretch the existing ones too much. Shots without any clip: do it at once.
  If clips exist, first say which ones would be made again or lost, and the cost if they are paid, then ask with `choices`. To shorten without making clips again: `mix` length_s.
- `framing`, `action`: precise and visual. `camera`: fixed, slow zoom, tracking... `difficulty`, always given, decides which AI animates the shot:
  1 almost still (look, wind, slow camera), 2 one clear gesture or a walk, 3 fight, contact between characters, fast or acrobatic movement,
  crowd, hands or weapon in close-up. Do not put 3 out of caution: these shots may be paid.
- When the shots are written, give the estimate in one sentence (`look` > `cost_estimate`): usual cost, low and high. It is only an indication, say it.
- `prompt`: a description of the picture in English. If the image AI has `prompt_style` "tags", write short English tags separated by commas. `motion_prompt`: the movement, in English.
- Several people in one shot: one line each in `dialogue`, with the name first ("Name: words."). Without a name, `speaker` speaks.
- `sound`: what is heard besides the voices (wind, steps, metal). An AI that makes the sound uses it.
- Dialogue is part of the storyboard: for each shot decide who speaks, or nobody, and write the exact words in `dialogue`. The page shows them on the pictures, and the subtitles
  are made from them. Short sentences: 12 to 15 letters each second at most, and the shot long enough for them.
