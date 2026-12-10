"""The `refine` workflow: Ideas -> Refining -> Ready for approval, with one comment."""

from tests.loop.conftest import FakeGitHub, N8n, issue

REFINE = "factory-refine"


def test_owner_idea_moves_to_ready_for_approval_with_one_comment(
    github: FakeGitHub, n8n: N8n
) -> None:
    github.seed([issue(1, "Ideas", title="Scenario: the database dump is empty")])

    n8n.execute(REFINE)

    assert github.label_history(1) == [["Refining"], ["Ready for approval"]]
    # Exactly these writes and no others: the issue is not closed, not commented twice.
    assert github.actions(1) == ["labels", "comment", "labels"]
    # The marker is how later workflows tell the factory's comments from the owner's (D017).
    assert github.comments(1)[0].startswith("<!-- factory:refine -->")


def test_several_ideas_are_each_refined_once(github: FakeGitHub, n8n: N8n) -> None:
    github.seed([issue(1, "Ideas"), issue(2, "Ideas"), issue(7, "Ideas")])

    n8n.execute(REFINE)

    for number in (1, 2, 7):
        assert github.label_history(number) == [["Refining"], ["Ready for approval"]]
        assert len(github.comments(number)) == 1, f"issue {number}"


def test_only_the_owners_open_ideas_are_touched(github: FakeGitHub, n8n: N8n) -> None:
    github.seed(
        [
            issue(1, "Ideas"),
            issue(2, "Ideas", author="a-stranger"),
            issue(3, "Approved"),
            issue(4, "Ideas", state="closed"),
            issue(5, "Ideas", pull_request=True),
        ]
    )

    n8n.execute(REFINE)

    assert github.label_history(1) == [["Refining"], ["Ready for approval"]]
    for untouched in (2, 3, 4, 5):
        assert github.label_history(untouched) == [], f"issue {untouched} was relabelled"
        assert github.comments(untouched) == [], f"issue {untouched} got a comment"


def test_nothing_to_do_is_not_an_error(github: FakeGitHub, n8n: N8n) -> None:
    github.seed([issue(3, "Approved")])

    n8n.execute(REFINE)

    assert github.state()["log"] == []
