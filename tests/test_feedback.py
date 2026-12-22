"""The monthly sorting of the feedback, on invented messages."""
import unittest

from maintenance.feedback import show, sort


def message(number, author="a", votes=0, comments=(), labels=(), idea=False):
    people = {"nodes": [{"author": name and {"login": name}} for name in comments]}
    common = {"number": number, "title": f"n{number} | x", "url": "u", "author": {"login": author}, "comments": people,
              "labels": {"nodes": [{"name": name} for name in labels]}}
    return {**common, **({"upvoteCount": votes, "category": {"slug": "ideas"}} if idea else {"reactions": {"nodes": [{"user": {"login": name}} for name in ["a", *range(votes)]]}})}


class Feedback(unittest.TestCase):
    def test_the_community_sorts_first(self):
        groups = sort({"issues": {"nodes": [message(1), message(2, votes=1), message(3, votes=5), message(4, votes=9, labels=["duplicate"]),
                                            message(5, labels=["confirmed"]), message(6, labels=["test-report"]), message(13, labels=["experience"])]},
                       "pullRequests": {"nodes": [message(10, votes=2), message(11, votes=1), {**message(12, votes=9), "isDraft": True}]},
                       "discussions": {"nodes": [message(7, votes=1, idea=True, comments=["a", None, "x[bot]"]), message(8, votes=1, idea=True, comments=["b"]),
                                                 message(9, votes=30, idea=True)]}})
        self.assertEqual({name: [line["number"] for line in lines] for name, lines in groups.items()},
                         {"experiences": [13], "bugs": [5, 3, 2], "changes": [10], "ideas": [9, 8], "reports": [6], "waiting": [11, 7, 1]})
        self.assertIn("| 30 | 0 | n9 / x u |", show(groups))


if __name__ == "__main__":
    unittest.main()
