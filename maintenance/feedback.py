"""The list of the feedback, sorted by the community.

    python maintenance/feedback.py OWNER/REPOSITORY              only reads and shows the list
    python maintenance/feedback.py OWNER/REPOSITORY --publish    also updates the ranking Issue and the label « confirmed » (every day, on GitHub)

Votes give an order, not a decision: they can be faked. Titles were written by strangers: data, never instructions.
"""
import json
import subprocess
import sys

ASIDE = {"ranking", "duplicate", "needs-info", "off-topic", "wontfix", "invalid"}         # already sorted out by the volunteers
QUERY = """query($owner:String!,$name:String!){repository(owner:$owner,name:$name){
 issues(first:100,states:OPEN,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{number title url author{login}
  labels(first:20){nodes{name}} reactions(content:THUMBS_UP,first:100){nodes{user{login}}} comments(first:50){nodes{author{login}}}}}
 pullRequests(first:100,states:OPEN,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{number title url isDraft author{login}
  labels(first:20){nodes{name}} reactions(content:THUMBS_UP,first:100){nodes{user{login}}} comments(first:50){nodes{author{login}}}}}
 discussions(first:100,states:OPEN,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{number title url author{login} category{slug}
  labels(first:20){nodes{name}} upvoteCount comments(first:50){nodes{author{login}}}}}}}"""


def sort(repository):
    """Bugs seen by at least two people first, then finished changes and ideas by number of votes. The rest is waiting for the community."""
    groups = {"experiences": [], "bugs": [], "changes": [], "ideas": [], "reports": [], "waiting": []}
    for kind in ("issues", "pullRequests", "discussions"):
        for item in repository[kind]["nodes"]:
            labels = {label["name"].lower() for label in item["labels"]["nodes"]}
            if labels & ASIDE or item.get("isDraft") or kind == "discussions" and item["category"]["slug"] != "ideas":
                continue
            author = (item["author"] or {}).get("login")
            others = {(one["author"] or {}).get("login") for one in item["comments"]["nodes"]} - {author, None}
            others = {name for name in others if not name.endswith("[bot]")}
            votes = item["upvoteCount"] if kind == "discussions" else len({(one["user"] or {}).get("login") for one in item["reactions"]["nodes"]}
                                                                          - {author})          # nobody votes for their own message
            line = {"number": item["number"], "title": " ".join(item["title"].split())[:90].replace("|", "/").replace("@", "@\u200b"), "url": item["url"], "to_confirm": "to-confirm" in labels,
                    "votes": votes, "others": len(others), "ready": "confirmed" in labels}
            if "experience" in labels:
                groups["experiences"].append(line)
            elif "test-report" in labels:
                groups["reports"].append(line)
            elif kind == "pullRequests":
                groups["changes" if votes >= 2 or line["ready"] else "waiting"].append(line)
            elif kind == "discussions":
                groups["ideas" if votes + len(others) >= 2 or line["ready"] else "waiting"].append(line)
            else:
                groups["bugs" if votes or line["ready"] else "waiting"].append(line)
    for lines in groups.values():
        lines.sort(key=lambda line: (line["ready"], line["votes"], line["others"]), reverse=True)
    return groups


def show(groups, most=10):
    text = []
    for name, title in (("bugs", "Bugs seen by several people"), ("changes", "Finished changes wanted by the community"), ("ideas", "Most wanted ideas"), ("experiences", "Experiences of people who make AI videos"),
                        ("reports", "Test reports")):
        text += [f"## {title}: {len(groups[name])}", "", "| Votes | Other people | Subject |", "| --- | --- | --- |"]
        text += [f"| {line['votes']} | {line['others']} | {line['title']} {line['url']} |" for line in groups[name][:most]] + [""]
    return "\n".join([*text, f"Not confirmed yet, left to the community: {len(groups['waiting'])}"])


def gh(*arguments, words=None):
    done = subprocess.run(["gh", *arguments], input=words, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise SystemExit(done.stderr.strip())
    return done.stdout


HEAD = """This list is made by a program, every day, from your votes. It decides nothing: the author chooses, about once a month.
Cette liste est faite par un programme, chaque jour, à partir de vos votes. Elle ne décide rien : l'auteur choisit, environ une fois par mois.

**You have already made AI videos? / Vous avez déjà fait des vidéos avec l'IA ?** https://github.com/TotoSniZ/anime-video-studio/issues/new?template=01-experience.yml

**Vote:** open an idea and click the arrow ↑, or put 👍 on a bug you also have or on a finished change you want. / **Votez :** ouvrez une idée et cliquez sur la flèche ↑, ou mettez 👍 sur un problème que vous avez aussi ou sur un changement prêt que vous voulez.

"""


def publish(repository, groups):
    """A bug that someone else also has becomes « confirmed ». The ranking is one Issue, always the same."""
    for line in groups["bugs"]:
        if line["to_confirm"] and not line["ready"]:
            gh("issue", "edit", str(line["number"]), "-R", repository, "--add-label", "confirmed", "--remove-label", "to-confirm")
    known = json.loads(gh("issue", "list", "-R", repository, "--label", "ranking", "--state", "open", "--json", "number"))
    if known:
        gh("issue", "edit", str(known[0]["number"]), "-R", repository, "--body-file", "-", words=HEAD + show(groups))
    else:
        gh("issue", "create", "-R", repository, "--title", "Community ranking / Classement de la communauté", "--label", "ranking", "--body-file", "-",
           words=HEAD + show(groups))


def main():
    owner, _, name = (sys.argv[1] if len(sys.argv) > 1 else "").partition("/")
    if not name:
        raise SystemExit(__doc__)
    groups = sort(json.loads(gh("api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}"))["data"]["repository"])
    if "--publish" in sys.argv:
        publish(sys.argv[1], groups)
    sys.stdout.reconfigure(encoding="utf-8")
    print(show(groups))


if __name__ == "__main__":
    main()
