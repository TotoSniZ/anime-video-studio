# Contributing

[Français](CONTRIBUTING.fr.md)

Anyone may copy the Studio and do what they want with it, under the MIT licence. The author keeps the official version and is the only one who accepts changes in it. This is a volunteer project: feedback is read about once a month, with no guaranteed answer or delay.

**Two ways to help, as you like:** give feedback, without touching anything, or change the project yourself.

**Where to write**

| You have | Where | What moves it forward |
| --- | --- | --- |
| Experience of AI videos, with or without the Studio | [The form "My experience"](https://github.com/TotoSniZ/anime-video-studio/issues/new?template=01-experience.yml), or [FEEDBACK.md](FEEDBACK.md) given to Claude | It is read with the others; 👍 = "same for me" |
| An idea | Discussions, Ideas category | Votes ↑. Search first: a vote is better than a repeat |
| A bug | Issues, "Bug / Problème" | A second person confirms it: 👍 and their computer in a comment |
| A film you tried, or a 🖐 computer of the [roadmap](ROADMAP.md) | Issues, "Test report" | It is counted with the others |
| A finished change: software, guide, translation, roadmap | A Pull Request | Votes 👍: from two people, it enters the ranking |
| A new AI | A card and its tests: [Add an AI](ADD-AN-AI.md) | Someone else tries it on another computer |

Every day a program counts the votes and updates the **public ranking**, in a pinned Issue. Nobody can confirm their own bug. The author reads the confirmed bugs first, then the ideas with the most votes. Votes give an order, not a decision. **You want to help without writing code?** Confirm bugs, point out duplicates, answer questions.

## Change the software, the guide or anything else

You decide how to do it, and you may update everything: software, guide, README, roadmap, translations. You do not need to be a developer: Claude Code can write the change with you.

1. For something big, propose the idea first and wait for votes, so as not to work for nothing.
2. Copy the project ("Fork"), change it, and update the guide **in the same proposal** when the software changes.
3. Open a Pull Request. The community votes 👍 on it and tries it.
4. About once a month, the owner takes the proposals with the most votes, has Claude read them entirely and run the tests, then says yes or no. Spelling and small translations do not need votes.
5. Your name stays on your change, in the history of the project.

A vote opens the door, the review decides: a popular change that is dangerous, or that breaks something, is refused with the reason.

## Translate

English is the base. A translation can be unfinished: what is missing is shown in English.

- **The page:** copy `studio/web/locales/en.json` under the code of your language (`es.json`, `de.json`…), write its name in `language_name`, translate the values and keep the words between `{ }`. It appears by itself in the language list.
- **The guide:** `GUIDE.es.md`, with the same headings as `GUIDE.md`. Write at the top the version you translated.
- Someone else who speaks the language reads it before it is accepted.
- Spoken commands ("pause", "next shot") exist in English and French: `studio/speech.py`. In another language, Claude understands the sentences, but the instant commands remain to be added.

## Rules

- **A test is better than an opinion.** Fill in the "Test report" template in the Issues, without names, addresses, folder paths or keys.
- **One subject per proposal**, small and easy to read.
- Tests passing: `.venv\Scripts\python.exe -m unittest discover -t . -s tests`
- Displayed texts in `en.json` at least. Code, files and JSON fields in English.
- No new dependency and no new Internet address without explaining it.
- Original characters, voices and pictures only.

**No change is ever accepted automatically**, because the Studio runs on people's computers. Report a security problem in private: see [SECURITY.md](SECURITY.md).
