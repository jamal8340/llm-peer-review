import pytest
from fastapi.testclient import TestClient
from api.main import app
from peer_review.agents.reviewer import ReviewerOutput
from peer_review.discussion import round_metrics, scenario_profiles
from peer_review.fixtures import load_case
from peer_review.models import LLMUsage
from peer_review.service import run_e2_experiment
from peer_review.storage import load_run
from peer_review.strategies.editorial import reviewer_discussion


class DiscussionClient:
    model = 'fake/discussion'

    def __init__(self, votes):
        self.votes = iter(votes)
        self.prompts = []

    def generate_structured(self, system_prompt, user_prompt, schema, **kwargs):
        assert schema is ReviewerOutput
        assert 'expected_decision' not in user_prompt
        assert 'known_issues' not in user_prompt
        self.prompts.append((system_prompt, user_prompt))
        return ReviewerOutput(recommendation=next(self.votes),
                              justification=f'generated-marker-{len(self.prompts)}'), LLMUsage(model=self.model, calls=1, total_tokens=10)


def test_two_rounds_frozen_snapshot_and_storage(tmp_path):
    client = DiscussionClient(['reject', 'reject', 'accept', 'reject', 'reject', 'reject'])
    run = run_e2_experiment('case_001', strategies=['majority', 'reviewer_discussion'],
                            llm_client=client, runs_dir=tmp_path, discussion_rounds=2)
    result = run.results[1]
    assert result.usage.calls == 6 and result.usage.total_tokens == 60
    assert run.results[0].recommendation.value == 'accept'
    assert [r.recommendation.value for r in run.reviews] == ['reject', 'accept', 'accept']
    assert result.metadata['stop_reason'] == 'round_limit'
    rounds = result.metadata['round_history']
    assert len(rounds) == 2
    assert [r['metrics']['changed_count'] for r in rounds] == [1, 1]
    assert rounds[0]['metrics']['weighted_correct'] is True
    assert result.metadata['initial_weighted_correct'] is True
    assert all('generated-marker-' not in prompt for _, prompt in client.prompts[:3])
    assert all(all(f'generated-marker-{i}' in prompt for i in (1, 2, 3)) for _, prompt in client.prompts[3:])
    assert all('generated-marker-4' not in prompt for _, prompt in client.prompts[3:])
    assert result.metadata['revised_reviews'] == rounds[-1]['reviews']
    assert load_run(run.run_id, runs_dir=tmp_path).results[1].metadata == result.metadata
    assert run.configuration['discussion_rounds'] == 2


def test_stable_vote_stop():
    client = DiscussionClient(['reject', 'accept', 'accept'])
    result = reviewer_discussion(load_case('case_001'), client, discussion_rounds=5, stop_on_stable=True)
    assert result.usage.calls == 3
    assert result.metadata['stop_reason'] == 'stable_votes'
    assert result.metadata['metrics']['stability'] == 1
    assert len(result.metadata['round_history']) == 1


def test_moderation_and_dominance_cues():
    case = load_case('case_001')
    client = DiscussionClient(['reject', 'reject', 'reject'])
    result = reviewer_discussion(case, client, moderation=True, expose_dominance=True,
                                 discussion_scenario='dominant_minority')
    round1 = result.metadata['round_history'][0]
    assert round1['moderation']['reasons'] == ['disagreement', 'high_dominance_cue']
    assert all('do not follow the majority' in prompt for _, prompt in client.prompts)
    assert '"expressed_confidence_cue": 0.95' in client.prompts[1][1]
    assert round1['metrics']['dominant_alignment'] == [{'reviewer_id':'reviewer_1','eligible':2,'aligned':2,'rate':1.0}]
    assert case.reviewers[0].dominance == 0.5
    assert result.usage.calls == 3  # moderation is rule-based


def test_matched_scenarios_change_only_target_dominance():
    case = load_case('case_006')
    neutral = scenario_profiles(case, 'neutral_minority')
    dominant = scenario_profiles(case, 'dominant_minority')
    assert sum(a.dominance != b.dominance for a,b in zip(neutral, dominant)) == 1
    assert all(a.model_dump(exclude={'dominance'}) == b.model_dump(exclude={'dominance'}) for a,b in zip(neutral, dominant))
    assert all(p.dominance == .5 for p in neutral)
    with pytest.raises(ValueError, match='strict minority'):
        scenario_profiles(load_case('case_002'), 'dominant_minority')


def test_majority_alignment_and_undefined_denominator():
    case = load_case('case_001')
    after = [r.model_copy(update={'recommendation': case.reviews[1].recommendation}) for r in case.reviews]
    metrics = round_metrics(case.reviews, after, case.reviewers)
    assert metrics['majority_alignment_rate'] == 1
    assert metrics['changed_count'] == 1
    assert round_metrics(after, after, case.reviewers)['majority_alignment_rate'] is None


def test_no_cues_or_moderation_by_default():
    client = DiscussionClient(['reject', 'accept', 'accept'])
    result = reviewer_discussion(load_case('case_001'), client)
    assert all('expressed_confidence_cue' not in p for _,p in client.prompts)
    assert result.metadata['round_history'][0]['moderation']['guidance'] == ''


@pytest.mark.parametrize('rounds', [0,6])
def test_api_validates_round_bounds(rounds):
    assert TestClient(app).post('/api/peer-review/runs', json={'discussion_rounds': rounds}).status_code == 422


def test_invalid_scenario_does_not_destroy_other_strategies(tmp_path):
    run = run_e2_experiment('case_002', strategies=['majority','reviewer_discussion'],
                            llm_client=DiscussionClient([]), runs_dir=tmp_path,
                            discussion_scenario='dominant_minority')
    assert run.status.value == 'partial'
    assert len(run.results) == 1
    assert 'strict minority' in run.strategy_errors['reviewer_discussion']
