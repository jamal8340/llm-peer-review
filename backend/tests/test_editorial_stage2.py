import pytest
from fastapi.testclient import TestClient
from api.main import app
from peer_review.agents.editor import EditorOutput
from peer_review.agents.reviewer import ReviewerOutput
from peer_review.fixtures import load_case
from peer_review.models import LLMUsage, ReviewerSelection
from peer_review.service import run_e2_experiment
from peer_review.strategies.reviewer_selection import reviewer_pool, select_reviewers, topic_score
from peer_review.strategies.editorial import adaptive_editorial


class ScriptedClient:
    model = 'fake/stage2'

    def __init__(self, editor_votes=()):
        self.editor_votes = iter(editor_votes)
        self.prompts = []

    def generate_structured(self, system_prompt, user_prompt, schema, **kwargs):
        self.prompts.append((system_prompt, user_prompt))
        assert 'expected_decision' not in user_prompt
        assert 'known_issues' not in user_prompt
        if schema is EditorOutput:
            out = EditorOutput(recommendation=next(self.editor_votes), score=.4, justification='editor evidence')
        else:
            assert schema is ReviewerOutput
            out = ReviewerOutput(recommendation='reject', justification='review evidence')
        return out, LLMUsage(model=self.model, calls=1, total_tokens=10)


@pytest.mark.parametrize('method', ['random', 'expertise', 'complementary'])
def test_selection_unique_and_reproducible(method):
    paper = load_case('case_001').paper
    pool = reviewer_pool()
    a, trace = select_reviewers(paper, pool, ReviewerSelection(method), 3, 42)
    b, _ = select_reviewers(paper, list(reversed(pool)), ReviewerSelection(method), 3, 42)
    assert a == b
    assert len({p.id for p in a}) == 3
    assert len(trace) == 3
    if method == 'expertise':
        assert topic_score(a[0], paper) == max(topic_score(p, paper) for p in pool)
    if method == 'complementary':
        assert all(max(p.topic_expertise.get(t, 0) for p in a) >= .9 for t in paper.topics)


def test_pool_selection_run(tmp_path):
    run = run_e2_experiment('case_001', 'llm', ['majority'], ScriptedClient(),
                            runs_dir=tmp_path, reviewer_selection='expertise', reviewer_count=4)
    assert len(run.reviewers) == len(run.reviews) == 4
    assert run.review_usage.calls == 4
    assert len(run.configuration['candidate_pool']) == 8
    assert len(run.configuration['selection_trace']) == 4


def test_fixture_selection_rejected(tmp_path):
    with pytest.raises(ValueError, match='requires LLM'):
        run_e2_experiment('case_001', reviewer_selection='random', runs_dir=tmp_path)


def test_dual_editor_additional_review_and_override(tmp_path):
    client = ScriptedClient(['needs_additional_review', 'accept', 'reject'])
    run = run_e2_experiment('case_001', 'fixture', ['majority', 'adaptive_editorial'],
                            client, runs_dir=tmp_path, dual_editor=True)
    r4 = run.results[1]
    assert r4.recommendation.value == 'reject'
    assert r4.metadata['mode'] == 'dual_editor'
    assert len(r4.metadata['extra_reviews']) == 1
    assert r4.metadata['ae_history'][-1]['recommendation'] == 'accept'
    assert len(run.reviews) == 3  # frozen input untouched
    assert run.results[0].recommendation.value == 'accept'
    assert r4.usage.calls == 4
    assert run.usage.total_tokens == 40
    assert 'Associate Editor' in client.prompts[0][0]
    assert 'Editor-in-Chief' in client.prompts[-1][0]


def test_no_extra_when_budget_zero():
    result = adaptive_editorial(load_case('case_001'), ScriptedClient(['needs_additional_review', 'needs_additional_review']), dual_editor=True, max_extra_reviews=0)
    assert result.recommendation.value == 'needs_additional_review'
    assert result.usage.calls == 2
    assert result.metadata['extra_reviews'] == []


def test_dual_editor_unanimous_fast_path():
    result = adaptive_editorial(load_case('case_002'), ScriptedClient(), dual_editor=True)
    assert result.metadata['mode'] == 'fast_path'
    assert result.usage.calls == 0


def test_api_rejects_pool_fixture():
    response = TestClient(app).post('/api/peer-review/runs', json={'reviewer_selection':'random'})
    assert response.status_code == 400
