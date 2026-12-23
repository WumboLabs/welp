"""ATT102 regressions: historical pinned replay classification for publication.

Verifies that pinned historical verifier outputs without the newer ``verification``
field are classified from their actual bound replay observations, without
misclassifying manifest-only, failed, incomplete, or invalid results as replay.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support

from welp_next import coding, policy, release_validation


def _historical_patch(campaign, result, section='baseline'):
    key = 'WELP_' + section.upper().replace('-', '_') + '_REPLAY_ROOT'

    def fake_pinned_replay(source, recorded, replay, *, section=None, inputs=None,
                           baseline_replay_root=None):
        return dict(result)

    return (
        patch.object(coding, '_pinned_replay', side_effect=fake_pinned_replay),
        patch.dict(os.environ, {key: str(campaign.parent / 'replay-root')}),
    )


def _historical_check(campaign, result, section='baseline'):
    p1, p2 = _historical_patch(campaign, result, section)
    with p1, p2:
        return release_validation.validate_campaign_section(campaign, section)


def _historical_record(campaign, result, section='baseline'):
    p1, p2 = _historical_patch(campaign, result, section)
    with p1, p2:
        return release_validation.validate_campaign(campaign)


class HistoricalReplayClassification(unittest.TestCase):
    def setUp(self):
        self.work = Path(support.make_workdir('att102-historical'))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.campaign = self.work / 'campaign'
        self.section = self.campaign / 'sections' / 'baseline'
        self.section.mkdir(parents=True)
        (self.section / 'manifest.json').write_text('{}', encoding='utf-8')
        run = {
            'profile': {
                'framework': {'methodology': policy.METHODOLOGY_M4},
                'evidence_kind': 'REAL_MODEL',
                'profile_id': 'p-1',
                'profile_revision': 'a' * 64,
            },
            'execution_provenance': {
                'observed_inventory': {
                    'source': {'snapshot_sha256': 'b' * 64},
                    'fixtures': {'snapshot_sha256': 'c' * 64},
                }
            },
        }
        (self.section / 'run.json').write_text(json.dumps(run), encoding='utf-8')

    def test_supported_historical_verifier_success_without_verification_field(self):
        result = _historical_check(self.campaign, {
            'section': 'baseline', 'present': True, 'verified': True,
            'manifest': 'VERIFIED', 'inventory_identities': 2,
            'units_replayed': 2, 'technical_not_run_verified': [],
            'replay_failures': [],
        })
        self.assertTrue(result['verified'])
        self.assertEqual(result['verification'], 'replay')
        record = _historical_record(self.campaign, {
            'section': 'baseline', 'present': True, 'verified': True,
            'manifest': 'VERIFIED', 'inventory_identities': 2,
            'units_replayed': 2, 'technical_not_run_verified': [],
            'replay_failures': [],
        })
        self.assertTrue(record['all_finalized_sections_verified'])
        self.assertTrue(record['all_finalized_sections_replay_verified'])

    def test_verified_terminal_non_run_geometry_counts_as_complete_replay(self):
        result = _historical_check(self.campaign, {
            'section': 'baseline', 'present': True, 'verified': True,
            'manifest': 'VERIFIED', 'inventory_identities': 2,
            'units_replayed': 1, 'technical_not_run_verified': ['u2'],
            'replay_failures': [],
        })
        self.assertEqual(result['verification'], 'replay')
        self.assertTrue(result['verified'])

    def test_manifest_only_historical_result_is_not_replay_verified(self):
        result = _historical_check(self.campaign, {
            'section': 'baseline', 'present': True, 'verified': True,
            'manifest': 'VERIFIED',
        })
        self.assertEqual(result['verification'], 'manifest_only')
        self.assertTrue(result['verified'])
        record = _historical_record(self.campaign, {
            'section': 'baseline', 'present': True, 'verified': True,
            'manifest': 'VERIFIED',
        })
        self.assertTrue(record['all_finalized_sections_verified'])
        self.assertFalse(record['all_finalized_sections_replay_verified'])

    def test_failed_historical_replay_is_not_replay_verified(self):
        result = _historical_check(self.campaign, {
            'section': 'baseline', 'present': True, 'verified': False,
            'manifest': 'VERIFIED', 'inventory_identities': 2,
            'units_replayed': 1, 'technical_not_run_verified': [],
            'replay_failures': ['u2: outcome reconstruction mismatch'],
        })
        self.assertEqual(result['verification'], 'replay_failed')
        self.assertFalse(result['verified'])
        record = _historical_record(self.campaign, {
            'section': 'baseline', 'present': True, 'verified': False,
            'manifest': 'VERIFIED', 'inventory_identities': 2,
            'units_replayed': 1, 'technical_not_run_verified': [],
            'replay_failures': ['u2: outcome reconstruction mismatch'],
        })
        self.assertFalse(record['all_finalized_sections_replay_verified'])

    def test_incomplete_or_malformed_replay_observations_are_not_replay(self):
        cases = [
            {'verified': True, 'manifest': 'VERIFIED', 'inventory_identities': 2,
             'units_replayed': 1, 'replay_failures': [], 'technical_not_run_verified': []},
            {'verified': True, 'manifest': 'VERIFIED', 'inventory_identities': 2,
             'units_replayed': 1, 'replay_failures': []},  # missing geometry accounting
            {'verified': True, 'manifest': 'VERIFIED', 'inventory_identities': 2,
             'units_replayed': 2},  # replay_failures absent
            {'verified': True, 'manifest': 'VERIFIED', 'inventory_identities': 2,
             'units_replayed': 2, 'replay_failures': [], 'technical_not_run_verified': ['u1', 'u1']},
            {'verified': True, 'manifest': 'VERIFIED', 'inventory_identities': 0,
             'units_replayed': 0, 'replay_failures': [], 'technical_not_run_verified': []},
            {'verified': True, 'manifest': 'VERIFIED', 'inventory_identities': 2,
             'units_replayed': True, 'replay_failures': [], 'technical_not_run_verified': []},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                result = _historical_check(self.campaign, payload)
                self.assertNotEqual(result['verification'], 'replay')
                record = _historical_record(self.campaign, payload)
                self.assertFalse(record['all_finalized_sections_replay_verified'])

    def test_explicit_newer_verifier_manifest_only_is_preserved(self):
        result = _historical_check(self.campaign, {
            'section': 'baseline', 'present': True, 'verified': True,
            'manifest': 'VERIFIED', 'verification': 'manifest_only',
            'inventory_identities': 2, 'units_replayed': 2,
            'technical_not_run_verified': [], 'replay_failures': [],
        })
        self.assertEqual(result['verification'], 'manifest_only')

    def test_invalid_historical_replay_root_fails_closed(self):
        with patch.dict(os.environ, {'WELP_BASELINE_REPLAY_ROOT': str(self.campaign)}):
            with self.assertRaisesRegex(policy.CheckError, 'replay root'):
                release_validation.validate_campaign_section(self.campaign, 'baseline')


if __name__ == '__main__':
    unittest.main()
