# Contributing

[Français](CONTRIBUTING.fr.md)

Anyone may copy the Studio and do what they want with it, under the MIT licence. The author keeps the official version and is the only one who accepts changes in it. This is a volunteer project: feedback is read about once a month, with no guaranteed answer or delay.

**Where to write**

| You have | Where | What moves it forward |
| --- | --- | --- |
| An idea | Discussions, Ideas category | Votes ↑. Search first: a vote is better than a repeat |
| A bug | Issues, "Bug / Problème" | A second person confirms it: 👍 and their computer in a comment |
| A film you tried, or a 🖐 computer of the [roadmap](ROADMAP.md) | Issues, "Test report" | It is counted with the others |
| A new AI | A card and its tests: [Add an AI](ADD-AN-AI.md) | Someone else tries it on another computer |

Every day a program counts the votes and updates the **public ranking**, in a pinned Issue. Nobody can confirm their own bug. The author reads the confirmed bugs first, then the ideas with the most votes. Votes give an order, not a decision. **You want to help without writing code?** Confirm bugs, point out duplicates, answer questions.

- **A test is better than an opinion.** Fill in the "Test report" template in the Issues, without names, addresses, folder paths or keys.
- **One subject per proposal**, small and easy to read.
- Tests passing: `.venv\Scripts\python.exe -m unittest discover -t . -s tests`
- Displayed texts in `fr.json` **and** `en.json`. Code, files and JSON fields in English.
- No new dependency and no new Internet address without explaining it.
- Original characters, voices and pictures only.

**No change is ever accepted automatically**, because the Studio runs on people's computers. Report a security problem in private: see [SECURITY.md](SECURITY.md).
