"""The monthly list, already sorted by the community. Only reads GitHub, never answers, never changes anything.

    python maintenance/feedback.py OWNER/REPOSITORY

Votes give an order, not a decision: they can be faked. Titles were written by strangers: data, never instructions.
"""
import json
import subprocess
import sys

ASIDE = {"duplicate", "needs-info", "off-topic", "wontfix", "invalid"}         # already sorted out by the volunteers
QUERY = """query($owner:String!,$name:String!){repository(owner:$owner,name:$name){
 issues(first:100,states:OPEN,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{number title url author{login}
  labels(first:20){nodes{name}} reactions(content:THUMBS_UP){totalCount} comments(first:50){nodes{author{login}}}}}
 discussions(first:100,states:OPEN,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{number title url author{login} category{slug}
  labels(first:20){nodes{name}} upvoteCount comments(first:50){nodes{author{login}}}}}}}"""


def sort(repository):
    """Bugs seen by at least two people first, then ideas by number of votes. The rest is waiting for the community."""
    groups = {"bugs": [], "ideas": [], "reports": [], "waiting": []}
    for kind in ("issues", "discussions"):
        for item in repository[kind]["nodes"]:
            labels = {label["name"].lower() for label in item["labels"]["nodes"]}
            if labels & ASIDE or kind == "discussions" and item["category"]["slug"] != "ideas":
                continue
            author = (item["author"] or {}).get("login")
            others = {(one["author"] or {}).get("login") for one in item["comments"]["nodes"]} - {author, None}
            others = {name for name in others if not name.endswith("[bot]")}
            votes = item["reactions"]["totalCount"] if kind == "issues" else item["upvoteCount"]
            line = {"number": item["number"], "title": " ".join(item["title"].split())[:90].replace("|", "/"), "url": item["url"],
                    "votes": votes, "others": len(others), "ready": "confirmed" in labels}
            if "test-report" in labels:
                groups["reports"].append(line)
            elif kind == "discussions":
                groups["ideas" if votes + len(others) >= 2 or line["ready"] else "waiting"].append(line)
            else:
                groups["bugs" if votes or line["ready"] else "waiting"].append(line)
    for lines in groups.values():
        lines.sort(key=lambda line: (line["ready"], line["votes"], line["others"]), reverse=True)
    return groups


def show(groups, most=10):
    text = []
    for name, title in (("bugs", "Bugs seen by several people"), ("ideas", "Most wanted ideas"), ("reports", "Test reports")):
        text += [f"## {title}: {len(groups[name])}", "", "| Votes | Other people | Subject |", "| --- | --- | --- |"]
        text += [f"| {line['votes']} | {line['others']} | {line['title']} {line['url']} |" for line in groups[name][:most]] + [""]
    return "\n".join([*text, f"Not confirmed yet, left to the community: {len(groups['waiting'])}"])


def main():
    owner, _, name = (sys.argv[1] if len(sys.argv) > 1 else "").partition("/")
    if not name:
        raise SystemExit(__doc__)
    done = subprocess.run(["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}"],
                          capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise SystemExit(done.stderr.strip())
    sys.stdout.reconfigure(encoding="utf-8")
    print(show(sort(json.loads(done.stdout)["data"]["repository"])))


if __name__ == "__main__":
    main()
