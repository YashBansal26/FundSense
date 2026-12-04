from eval.run_eval import cited_refs


def test_cited_refs_single_list_and_range():
    assert cited_refs("Objective [1].") == {1}
    assert cited_refs("Exit load [1, 2, 3] and lock-in [5].") == {1, 2, 3, 5}
    assert cited_refs("See [2-4] and [7–8].") == {2, 3, 4, 7, 8}
    assert cited_refs("No citations here [x].") == set()


def test_fixed_insufficient_message_is_not_a_hallucination():
    from eval.run_eval import INSUFFICIENT, score
    item = {"id": "adv-x", "type": "adversarial", "question": "What is the expense ratio of a fund that does not exist?"}
    res = {"answer": INSUFFICIENT, "tool_outputs": [], "refusal_type": None}
    assert score(item, res, False, None)["hallucinated"] is False
