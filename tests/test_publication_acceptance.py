"""Evidence-bound scientific acceptance, independent of model score."""
import copy
import shutil
import unittest

from welp_next import policy, publication
import support


class ScientificAcceptance(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('publication-acceptance')
        self.addCleanup(lambda: shutil.rmtree(self.work))
        self.source = self.work / 'decision.txt'
        self.source.write_text('SOFTWARE_TEST human-decision source fixture; not a real acceptance.')
        self.export = {
            'campaign': 'synthetic-review-fixture',
            'disposition': 'NOT_FOR_PUBLICATION',
            'reason': 'Existing campaign visibility retained; export does not authorize publication.',
            'welp_sections': [{'section': 'coding', 'evidence_kind': 'REAL_MODEL',
                              'manifest_sha256': 'a' * 64,
                              'units': [{'outcome': 'FAIL', 'execution': 'COMPLETED'},
                                        {'outcome': 'NOT_EVALUABLE', 'reason': 'BUDGET_LIMITED'}]}]}
        self.receipt = {
            'schema': 'welp-scientific-acceptance/1', 'decision': 'HUMAN_ACCEPTED',
            'campaign_id': self.export['campaign'], 'reviewed_at': '2026-11-11',
            'basis': 'Synthetic decision used only for software validation.',
            'review_source_sha256': policy.file_sha(self.source),
            'section_manifests': {'coding': 'a' * 64}}

    def test_negative_and_budget_limited_findings_survive_acceptance(self):
        original = copy.deepcopy(self.export)
        result = publication.accepted_export(self.export, self.receipt, self.source)
        self.assertEqual(result['disposition'], 'WEBSITE_READY')
        self.assertEqual(result['welp_sections'], original['welp_sections'])
        self.assertEqual(self.export, original)
        self.assertEqual(result['scientific_acceptance']['section_manifests'], {'coding': 'a' * 64})

    def test_unaccepted_misattributed_or_changed_evidence_is_rejected(self):
        changes = [
            {'decision': 'PENDING_HUMAN_REVIEW'}, {'campaign_id': 'another-campaign'},
            {'section_manifests': {'coding': 'b' * 64}},
            {'section_manifests': {}}, {'review_source_sha256': '0' * 64}]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(policy.CheckError):
                publication.accepted_export(self.export, dict(self.receipt, **change), self.source)
        self.source.write_text('Changed decision source')
        with self.assertRaises(policy.CheckError):
            publication.accepted_export(self.export, self.receipt, self.source)

    def test_invalid_coverage_and_explicit_holds_stop_publication(self):
        for update in ({'disposition': 'WEBSITE_BLOCKED'},
                       {'reason': 'Private content unresolved'}):
            with self.subTest(update=update), self.assertRaises(policy.CheckError):
                publication.accepted_export(dict(self.export, **update), self.receipt, self.source)
        invalid = copy.deepcopy(self.export)
        invalid['welp_sections'][0]['units'][0]['outcome'] = 'INVALID'
        with self.assertRaises(policy.CheckError):
            publication.accepted_export(invalid, self.receipt, self.source)

    def test_software_evidence_and_private_review_basis_cannot_publish(self):
        synthetic = copy.deepcopy(self.export)
        synthetic['welp_sections'][0]['evidence_kind'] = 'SOFTWARE_TEST'
        with self.assertRaises(policy.CheckError):
            publication.accepted_export(synthetic, self.receipt, self.source)
        receipt = dict(self.receipt, basis='Reviewer material at /home/private/review')
        with self.assertRaises(policy.CheckError):
            publication.accepted_export(self.export, receipt, self.source)

    def test_direct_acceptance_never_trusts_fabricated_core_provenance(self):
        for method in (policy.METHODOLOGY_M3, policy.METHODOLOGY_M4):
            for marker in ('section', 'snapshot', 'profile'):
                export = copy.deepcopy(self.export)
                if marker == 'section':
                    export['welp_sections'][0].update(
                        methodology=method, fixture_sha256='f' * 64,
                        implementation_sha256={'source': 'a' * 64, 'fixtures': 'b' * 64})
                elif marker == 'snapshot':
                    export['welp'] = {'snapshot': method}
                else:
                    export['profile_conditions'] = [{'framework': {'methodology': method}}]
                with self.subTest(method=method, marker=marker), self.assertRaisesRegex(
                        policy.CheckError, 'original replay-verified ordinary'):
                    publication.accepted_export(export, self.receipt, self.source)

    def test_verified_core_does_not_waive_capability_exclusions_or_invalidity(self):
        for method in (policy.METHODOLOGY_M3, policy.METHODOLOGY_M4):
            for defect in ('exclusion', 'invalid'):
                export, receipt = self.scoped_campaign()
                baseline = export['welp_sections'][1]
                baseline['methodology'] = method
                if defect == 'exclusion':
                    baseline['coverage']['categories']['instruction_following']['excluded'] = {
                        'missing-capability': 'UNSUPPORTED'}
                else:
                    baseline['units'][0].update(outcome='INVALID', execution='INVALID')
                with self.subTest(method=method, defect=defect), self.assertRaises(policy.CheckError):
                    publication._accepted_export(export, receipt, self.source,
                                                 verified_ordinary_core=True)

    def helicopter_v3(self):
        export = copy.deepcopy(self.export)
        section = export['welp_sections'][0]
        section.update(section='helicopterbench', methodology='helicopterbench/3',
                       objective_benchmark={'final_score': 25, 'mechanical_max': 100},
                       human_benchmark_review={
                           'state': 'FINALIZED', 'final_points': 86,
                           'human_review_sha256': 'c' * 64,
                           'unresolved_items': [], 'open_disputes': []})
        receipt = dict(self.receipt, section_manifests={'helicopterbench': 'a' * 64},
                       helicopterbench_human_review_sha256='c' * 64)
        return export, receipt

    def test_v3_acceptance_binds_human_review_without_replacing_automation(self):
        export, receipt = self.helicopter_v3()
        result = publication.accepted_export(export, receipt, self.source)
        section, = result['welp_sections']
        self.assertEqual(section['objective_benchmark']['final_score'], 25)
        self.assertEqual(section['human_benchmark_review']['final_points'], 86)
        self.assertEqual(result['scientific_acceptance']['helicopterbench_human_review_sha256'],
                         'c' * 64)
        self.assertEqual(export['disposition'], 'NOT_FOR_PUBLICATION')
        with self.assertRaisesRegex(policy.CheckError, 'exact reconciled human review'):
            publication.accepted_export(export, dict(receipt,
                helicopterbench_human_review_sha256='d' * 64), self.source)

    def test_v3_missing_unanswered_disputed_or_nonfinal_review_cannot_publish(self):
        for update in ({'state': 'DRAFT'}, {'final_points': None},
                       {'unresolved_items': ['input_causes_ascent']},
                       {'open_disputes': ['score_accrues']},
                       {'human_review_sha256': None}):
            export, receipt = self.helicopter_v3()
            export['welp_sections'][0]['human_benchmark_review'].update(update)
            with self.subTest(update=update), self.assertRaises(policy.CheckError):
                publication.accepted_export(export, receipt, self.source)
        export, receipt = self.helicopter_v3()
        del export['welp_sections'][0]['human_benchmark_review']
        with self.assertRaisesRegex(policy.CheckError, 'human review'):
            publication.accepted_export(export, receipt, self.source)

    def test_v3_no_submission_has_no_invented_human_or_gameplay_score(self):
        export, receipt = self.helicopter_v3()
        section = export['welp_sections'][0]
        section['objective_benchmark'] = {
            'final_score': None, 'mechanical_points': None, 'categories': None,
            'generation_outcome': 'NOT_EVALUABLE', 'generation_reason': 'BUDGET_LIMITED'}
        section['human_benchmark_review'] = {
            'state': 'NOT_APPLICABLE_NO_SUBMISSION', 'artifact_sha256': None,
            'final_points': None}
        receipt.pop('helicopterbench_human_review_sha256')
        accepted = publication.accepted_export(export, receipt, self.source)
        self.assertIsNone(accepted['welp_sections'][0]['objective_benchmark']['final_score'])
        self.assertIsNone(accepted['welp_sections'][0]['human_benchmark_review']['final_points'])
        self.assertNotIn('helicopterbench_human_review_sha256', accepted['scientific_acceptance'])
        section['human_benchmark_review']['artifact_sha256'] = 'd' * 64
        with self.assertRaisesRegex(policy.CheckError, 'conceal a scored game'):
            publication.accepted_export(export, receipt, self.source)

    def scoped_campaign(self):
        export, receipt = self.helicopter_v3()
        helicopter = export['welp_sections'][0]
        helicopter['human_benchmark_review'].update(
            state='DISPUTED', final_points=None, open_disputes=['score_accrues'])
        baseline = {
            'section': 'baseline', 'evidence_kind': 'REAL_MODEL',
            'manifest_sha256': 'b' * 64, 'coverage_requirement': 'full',
            'coverage': {'status': 'COMPLETE', 'categories': {
                'instruction_following': {'missing': [], 'excluded': {},
                                          'indeterminate': 0}}},
            'units': [{'unit_id': 'negative', 'outcome': 'FAIL', 'execution': 'VALID'}]}
        export['welp_sections'].append(baseline)
        receipt['section_manifests'] = {'baseline': 'b' * 64}
        receipt.pop('helicopterbench_human_review_sha256')
        receipt['excluded_sections'] = {'helicopterbench': {
            'manifest_sha256': 'a' * 64, 'status': 'DEFERRED_BY_OWNER',
            'reason': 'Owner defers the disputed experimental benchmark from this review.'}}
        return export, receipt

    def test_owner_deferred_dispute_does_not_gate_independent_findings(self):
        export, receipt = self.scoped_campaign()
        original = copy.deepcopy(export)
        result = publication.accepted_export(export, receipt, self.source)
        self.assertEqual(result['disposition'], 'WEBSITE_READY')
        self.assertEqual(result['acceptance_scope'], 'SELECTED_SECTIONS_ONLY')
        baseline, = result['welp_sections']
        self.assertEqual(baseline['units'][0]['outcome'], 'FAIL')
        excluded, = result['excluded_sections']
        self.assertEqual(excluded['section'], 'helicopterbench')
        self.assertFalse(excluded['accepted'])
        self.assertEqual(excluded['manifest_sha256'], 'a' * 64)
        self.assertNotIn('objective_benchmark', excluded)
        self.assertNotIn('human_benchmark_review', excluded)
        self.assertEqual(export, original)

    def test_scoped_review_cannot_silently_omit_or_invent_sections(self):
        for change in (
                {'excluded_sections': {}},
                {'section_manifests': {'invented': 'b' * 64}},
                {'section_manifests': {'baseline': 'c' * 64}},
                {'excluded_sections': {'helicopterbench': {
                    'manifest_sha256': 'c' * 64, 'status': 'DEFERRED_BY_OWNER',
                    'reason': 'Owner defers'}}},
                {'excluded_sections': {'helicopterbench': {
                    'manifest_sha256': 'a' * 64, 'status': 'NOT_RUN',
                    'reason': 'Owner defers'}}}):
            export, receipt = self.scoped_campaign()
            with self.subTest(change=change), self.assertRaises(policy.CheckError):
                publication.accepted_export(export, dict(receipt, **change), self.source)

    def test_mandatory_sections_cannot_be_dropped_to_hide_findings(self):
        for name in ('baseline', 'runtime-performance'):
            export, receipt = self.scoped_campaign()
            export['welp_sections'][0]['section'] = 'coding'
            export['welp_sections'][1]['section'] = name
            receipt['section_manifests'] = {'coding': 'a' * 64}
            receipt['excluded_sections'] = {name: {
                'manifest_sha256': 'b' * 64, 'status': 'DEFERRED_BY_OWNER',
                'reason': 'Hide an unwanted negative'}}
            with self.subTest(section=name), self.assertRaisesRegex(
                    policy.CheckError, 'mandatory'):
                publication.accepted_export(export, receipt, self.source)

    def test_incomplete_invalid_and_unresolved_baseline_still_block(self):
        for change in ({'missing': ['required-task']},
                       {'excluded': {'required-task': 'INTEGRATION_BLOCKED'}},
                       {'indeterminate': 1}):
            export, receipt = self.scoped_campaign()
            export['welp_sections'][1]['coverage']['categories']['instruction_following'].update(change)
            with self.subTest(change=change), self.assertRaises(policy.CheckError):
                publication.accepted_export(export, receipt, self.source)
        export, receipt = self.scoped_campaign()
        export['welp_sections'][1]['units'][0].update(outcome='INVALID', execution='INVALID')
        with self.assertRaisesRegex(policy.CheckError, 'INVALID'):
            publication.accepted_export(export, receipt, self.source)

    def test_scoped_review_preserves_budget_findings_and_publication_holds(self):
        export, receipt = self.scoped_campaign()
        baseline = export['welp_sections'][1]
        baseline['coverage']['status'] = 'COMPLETE_WITH_DOCUMENTED_LIMITATIONS'
        baseline['units'].append({'outcome': 'NOT_EVALUABLE', 'reason': 'BUDGET_LIMITED'})
        accepted = publication.accepted_export(export, receipt, self.source)
        self.assertEqual(accepted['welp_sections'][0]['units'][1]['reason'], 'BUDGET_LIMITED')
        for change in ({'disposition': 'WEBSITE_BLOCKED'}, {'reason': 'Explicit private hold'}):
            with self.subTest(change=change), self.assertRaises(policy.CheckError):
                publication.accepted_export(dict(export, **change), receipt, self.source)
        receipt['decision'] = 'PENDING_HUMAN_REVIEW'
        with self.assertRaisesRegex(policy.CheckError, 'unresolved scientific review'):
            publication.accepted_export(export, receipt, self.source)

    def test_scoring_erratum_must_be_resolved_and_explicitly_reviewed(self):
        export, receipt = self.scoped_campaign()
        baseline = export['welp_sections'][1]
        baseline['units'][0]['unit_id'] = 'Q02'
        baseline['unresolved_scoring_errata'] = ['Q02']
        with self.assertRaisesRegex(policy.CheckError, 'unresolved baseline scoring'):
            publication.accepted_export(export, receipt, self.source)
        del baseline['unresolved_scoring_errata']
        baseline['scoring_errata'] = {'Q02': {
            'original_outcome': 'FAIL', 'source_oracle_outcome': 'PASS',
            'erratum_sha256': 'c' * 64}}
        for stale in (receipt, dict(receipt, scoring_errata_sha256={'Q02': 'd' * 64})):
            with self.assertRaisesRegex(policy.CheckError, 'exact baseline scoring errata'):
                publication.accepted_export(export, stale, self.source)
        receipt['scoring_errata_sha256'] = {'Q02': 'c' * 64}
        result = publication.accepted_export(export, receipt, self.source)
        self.assertEqual(result['welp_sections'], [baseline])
        self.assertEqual(result['scientific_acceptance']['scoring_errata_sha256'],
                         {'Q02': 'c' * 64})

    def test_exclusion_cannot_smuggle_private_content(self):
        export, receipt = self.scoped_campaign()
        receipt['excluded_sections']['helicopterbench']['reason'] = 'Decision at /home/private/review'
        with self.assertRaisesRegex(policy.CheckError, 'private'):
            publication.accepted_export(export, receipt, self.source)

    def documented_campaign(self):
        # The immutable Ministral campaign separately exercises full
        # reconstruction. This fixture tests the gate on replayed records.
        export, receipt = self.scoped_campaign()
        baseline = export['welp_sections'][1]
        outcomes = {
            'correct': policy.derive_outcome('VALID', 'COMPLETE', 'SCORED_PASS', 'NONE'),
            'wrong': policy.derive_outcome('VALID', 'COMPLETE', 'SCORED_FAIL', 'NONE'),
            'limited': policy.derive_outcome('VALID', 'INCOMPLETE', 'NOT_SCOREABLE', 'BUDGET'),
            'unscorable-one': policy.derive_outcome('VALID', 'INCOMPLETE', 'NOT_SCOREABLE', 'NONE'),
            'unscorable-two': policy.derive_outcome('VALID', 'INCOMPLETE', 'NOT_SCOREABLE', 'NONE'),
        }
        for uid in ('perf-short', 'perf-substantial'):
            outcomes[uid] = outcomes['correct'].copy()
        technical = {'missing': [], 'excluded': {}, 'indeterminate': 0}
        baseline['coverage'] = {'status': 'COMPLETE_WITH_DOCUMENTED_LIMITATIONS', 'categories': {
            'instruction_following': dict(
                technical, applicable=5, measured=5, scored=2, **{'pass': 1, 'fail': 1},
                budget_limited=1, indeterminate=2,
                unscored=['limited', 'unscorable-one', 'unscorable-two']),
            'performance': dict(technical, applicable=2, measured=2),
        }}
        attempts = {}
        for uid, score in outcomes.items():
            path = self.work / uid
            path.mkdir()
            (path / 'generation-01-intent.json').touch()
            attempts[uid] = [dict(score, finalized=True, path=str(path))]
        baseline['units'] = publication._unit_rows({'unit_ids': list(outcomes)}, attempts, outcomes)
        self.source.write_text(
            'The indeterminate Core outcome was unscorable-one, with an unscorable answer.\n'
            '- `unscorable-two`: `NOT_EVALUABLE / UNSCORABLE_ANSWER`\n')
        receipt.update(basis='Accepted with both unscorable outcomes retained.',
                       review_source_sha256=policy.file_sha(self.source))
        return export, receipt, attempts, outcomes

    def test_documented_limitations_preserve_exact_outcomes_and_denominators(self):
        export, receipt, attempts, outcomes = self.documented_campaign()
        result = publication._accepted_export(export, receipt, self.source, (attempts, outcomes))
        self.assertEqual(result['disposition'], 'WEBSITE_READY')
        self.assertEqual(result['welp_sections'][0], export['welp_sections'][1])
        self.assertIn('5 applicable, 2 definitively scored; 1 PASS, 1 FAIL, 1 BUDGET_LIMITED, '
                      '2 indeterminate (UNSCORABLE_ANSWER).',
                      ' '.join(result['quality']['key_guardrails']))
        with self.assertRaisesRegex(policy.CheckError, 'canonical baseline replay'):
            publication.accepted_export(export, receipt, self.source)

    def test_documented_limitations_reject_unreconciled_or_unqualified_execution(self):
        export, receipt, attempts, outcomes = self.documented_campaign()

        def accept(e=export, u=attempts, r=outcomes):
            return publication._accepted_export(e, receipt, self.source, (u, r))

        uid = 'unscorable-one'
        with self.assertRaisesRegex(policy.CheckError, 'finalized measurement'):
            accept(r={k: v for k, v in outcomes.items() if k != uid})
        for history in ([], attempts[uid] + [{'finalized': False}],
                        [dict(attempts[uid][0], path=str(self.work / 'undispatched'))]):
            with self.subTest(history=history), self.assertRaisesRegex(policy.CheckError, 'dispatched attempt'):
                accept(u=dict(attempts, **{uid: history}))
        for delta in ({'reason': 'RUBRIC_INDETERMINATE'}, {'execution': 'INVALID'},
                      {'limits': 'BUDGET'}, {'limits': 'HOST'}, {'scoring': 'SCORED_PASS'},
                      {'reason': 'BUDGET_LIMITED', 'limits': 'BUDGET'}):
            with self.subTest(delta=delta), self.assertRaises(policy.CheckError):
                accept(r=dict(outcomes, **{uid: dict(outcomes[uid], **delta)}))
        for delta in ({'missing': [uid]}, {'excluded': {uid: 'UNSUPPORTED'}},
                      {'scored': 3}, {'indeterminate': 1}, {'indeterminate': 0}):
            mutated = copy.deepcopy(export)
            mutated['welp_sections'][1]['coverage']['categories']['instruction_following'].update(delta)
            with self.subTest(delta=delta), self.assertRaises(policy.CheckError):
                accept(e=mutated)
        for state in ('INTERRUPTED', 'PARTIALLY_COMPLETE'):
            mutated = copy.deepcopy(export)
            mutated['welp_sections'][1]['coverage']['status'] = state
            with self.subTest(state=state), self.assertRaises(policy.CheckError):
                accept(e=mutated)
        performance_missing = copy.deepcopy(export)
        performance_missing['welp_sections'][1]['coverage']['categories']['performance']['measured'] = 1
        with self.assertRaisesRegex(policy.CheckError, 'mandatory measurements'):
            accept(e=performance_missing)
        export['welp_sections'][1]['unresolved_scoring_errata'] = [uid]
        with self.assertRaisesRegex(policy.CheckError, 'scoring discrepancy'):
            accept()

    def test_documented_limitations_require_bound_owner_acknowledgment_and_clear_visibility(self):
        export, receipt, attempts, outcomes = self.documented_campaign()

        def accept(e=export, r=receipt):
            return publication._accepted_export(e, r, self.source, (attempts, outcomes))

        for change in ({'basis': 'Generic decision only.'}, {'decision': 'PENDING_HUMAN_REVIEW'},
                       {'campaign_id': 'other'}, {'review_source_sha256': '0' * 64},
                       {'section_manifests': dict(receipt['section_manifests'], baseline='f' * 64)}):
            with self.subTest(change=change), self.assertRaises(policy.CheckError):
                accept(r=dict(receipt, **change))
        for hold in ({'disposition': 'WEBSITE_BLOCKED'}, {'reason': 'Explicit licensing hold'}):
            with self.subTest(hold=hold), self.assertRaises(policy.CheckError):
                accept(e=dict(export, **hold))
        for decision in ('Accepted, even with an unscorable answer.',
                         'unscorable-one: UNSCORABLE_ANSWER\nunscorable-other: UNSCORABLE_ANSWER',
                         'unscorable-one: UNSCORABLE_ANSWER\nunscorable-two: not UNSCORABLE_ANSWER'):
            self.source.write_text(decision)
            with self.subTest(decision=decision), self.assertRaisesRegex(policy.CheckError, 'original owner decision'):
                accept(r=dict(receipt, review_source_sha256=policy.file_sha(self.source)))

    def partial_campaign(self):
        export = copy.deepcopy(self.export)
        export['welp_sections'][0].update(section='advanced-reasoning',
                                          methodology='reasoning-advanced/1')
        gaps = {'short': ['repeat-1:generation_throughput', 'repeat-1:ttft']}
        baseline = {
            'section': 'baseline', 'evidence_kind': 'REAL_MODEL',
            'profile_id': 'fixture-profile', 'profile_revision': 'e' * 64,
            'manifest_sha256': 'b' * 64, 'coverage_requirement': 'full',
            'coverage': {'status': 'PARTIALLY_COMPLETE', 'categories': {
                'instruction_following': {'planned': 2, 'applicable': 2, 'measured': 2,
                                          'missing': [], 'excluded': {}, 'indeterminate': 0},
                'performance': {'planned': 2, 'applicable': 2, 'measured': 1,
                                'missing': ['short'], 'excluded': {}, 'indeterminate': 0,
                                'measurement_gaps': gaps}}},
        }
        baseline['units'] = [
            dict(policy.derive_outcome('VALID', completion, scoring, limits),
                 unit_id=uid, attempted=True)
            for uid, completion, scoring, limits in (
                ('negative', 'COMPLETE', 'SCORED_FAIL', 'NONE'),
                ('limited', 'INCOMPLETE', 'NOT_SCOREABLE', 'BUDGET'),
                ('short', 'INCOMPLETE', 'NOT_SCOREABLE', 'BUDGET'),
                ('substantial', 'COMPLETE', 'SCORED_PASS', 'NONE'),
            )]
        export['welp_sections'].append(baseline)
        receipt = dict(self.receipt, section_manifests={
            'baseline': 'b' * 64, 'advanced-reasoning': 'a' * 64})
        receipt['partial_coverage'] = {
            'status': 'PARTIALLY_COMPLETE', 'profile_id': 'fixture-profile',
            'profile_revision': 'e' * 64, 'measurement_gaps': copy.deepcopy(gaps),
            'unavailable_because': {'short': 'The fixed deadline elapsed without a usable response.'},
            'supported_conclusions': 'Retain the negative and budget-limited Core findings.',
            'unsupported_conclusions': 'Short-workload throughput and TTFT were not established.',
        }
        self.source.write_bytes(policy.canonical({
            'decision': receipt['decision'], 'campaign_id': receipt['campaign_id'],
            'basis': receipt['basis'], 'section_manifests': receipt['section_manifests'],
            'partial_coverage': receipt['partial_coverage'],
        }))
        receipt['review_source_sha256'] = policy.file_sha(self.source)
        return export, receipt

    def test_partial_needs_explicit_decision_and_does_not_change_coverage_or_scope(self):
        export, receipt = self.partial_campaign()
        original = copy.deepcopy(export)
        generic = dict(receipt)
        del generic['partial_coverage']
        with self.assertRaisesRegex(policy.CheckError, 'explicit partial_coverage'):
            publication.accepted_export(export, generic, self.source)
        result = publication.accepted_export(export, receipt, self.source)
        self.assertEqual(result['disposition'], 'WEBSITE_READY')
        self.assertEqual(result['scientific_acceptance'], receipt)
        self.assertEqual(result['welp_sections'], original['welp_sections'])
        specialist, baseline = result['welp_sections']
        self.assertEqual(specialist['methodology'], 'reasoning-advanced/1')
        self.assertEqual(specialist['manifest_sha256'], 'a' * 64)
        self.assertEqual(baseline['coverage']['status'], 'PARTIALLY_COMPLETE')
        self.assertEqual(baseline['coverage']['categories']['performance']['measured'], 1)
        self.assertEqual(baseline['units'][1]['reason'], 'BUDGET_LIMITED')
        self.assertEqual(export, original)

    def test_partial_rejects_wrong_manifest_profile_status_or_unavailable_metrics(self):
        export, receipt = self.partial_campaign()
        with self.assertRaisesRegex(policy.CheckError, 'exact finalized sections'):
            publication.accepted_export(export, dict(receipt, section_manifests={
                'baseline': 'c' * 64, 'advanced-reasoning': 'a' * 64}), self.source)
        for change in (
                {'status': 'COMPLETE'}, {'profile_id': 'another-profile'},
                {'profile_revision': 'f' * 64},
                {'measurement_gaps': {'short': ['repeat-1:ttft']}},
                {'unavailable_because': {}}, {'supported_conclusions': ' '},
                {'unsupported_conclusions': ''}):
            review = dict(receipt['partial_coverage'], **change)
            with self.subTest(change=change), self.assertRaises(policy.CheckError):
                publication.accepted_export(export, dict(receipt, partial_coverage=review), self.source)
        complete, prior = self.scoped_campaign()
        prior['review_source_sha256'] = policy.file_sha(self.source)
        with self.assertRaisesRegex(policy.CheckError, 'only for an eligible PARTIALLY_COMPLETE'):
            publication.accepted_export(complete, dict(
                prior, partial_coverage=receipt['partial_coverage']), self.source)

    def test_partial_cannot_waive_missing_evidence_exclusions_or_unresolved_review(self):
        for change in ({'missing': ['negative']}, {'excluded': {'negative': 'UNSUPPORTED'}},
                       {'indeterminate': 1}):
            export, receipt = self.partial_campaign()
            export['welp_sections'][1]['coverage']['categories']['instruction_following'].update(change)
            with self.subTest(change=change), self.assertRaisesRegex(policy.CheckError, 'resolved capability'):
                publication.accepted_export(export, receipt, self.source)
        for missing_evidence in ('original_timing_observations', 'required_repetitions'):
            export, receipt = self.partial_campaign()
            gaps = {'short': [missing_evidence]}
            export['welp_sections'][1]['coverage']['categories']['performance']['measurement_gaps'] = gaps
            receipt['partial_coverage']['measurement_gaps'] = gaps
            with self.subTest(gap=missing_evidence), self.assertRaisesRegex(policy.CheckError, 'missing performance evidence'):
                publication.accepted_export(export, receipt, self.source)
        for change in ({'attempted': False}, {'execution': 'INVALID'}, {'outcome': 'INVALID'}):
            export, receipt = self.partial_campaign()
            export['welp_sections'][1]['units'][2].update(change)
            with self.subTest(change=change), self.assertRaises(policy.CheckError):
                publication.accepted_export(export, receipt, self.source)
        export, receipt = self.partial_campaign()
        export['welp_sections'][1]['unresolved_scoring_errata'] = ['negative']
        with self.assertRaisesRegex(policy.CheckError, 'unresolved baseline scoring'):
            publication.accepted_export(export, receipt, self.source)

    def test_partial_cannot_clear_owner_license_or_privacy_holds(self):
        export, receipt = self.partial_campaign()
        for change in ({'disposition': 'WEBSITE_BLOCKED'},
                       {'reason': 'Publisher license restricts benchmark publication'},
                       {'reason': 'Owner holds this event'}):
            with self.subTest(change=change), self.assertRaises(policy.CheckError):
                publication.accepted_export(dict(export, **change), receipt, self.source)
        with self.assertRaisesRegex(policy.CheckError, 'unresolved scientific review'):
            publication.accepted_export(export, dict(
                receipt, decision='PENDING_HUMAN_REVIEW'), self.source)
        receipt['partial_coverage']['unavailable_because']['short'] = 'See /home/private/review.'
        with self.assertRaisesRegex(policy.CheckError, 'private'):
            publication.accepted_export(export, receipt, self.source)

    def test_public_measurements_do_not_plot_unavailable_values_as_zero(self):
        export, receipt = self.partial_campaign()
        baseline = export['welp_sections'][1]
        performance = [
            {'unit_id': 'short', 'category': 'performance', 'sample': 1,
             'elapsed_seconds': 180.0, 'timings': {
                 'latency_seconds': 180.0, 'ttft_seconds': 'UNKNOWN',
                 'native_timings': None, 'usage': None, 'cache_state': 'UNKNOWN',
                 'tokens_per_second': {'prompt': 'UNKNOWN', 'generation': 0.0}}},
            {'unit_id': 'substantial', 'category': 'performance', 'sample': 1,
             'elapsed_seconds': 1.2, 'timings': {
                 'latency_seconds': 1.2, 'ttft_seconds': 0.2, 'usage': {'prompt_tokens': 501},
                 'cache_state': {'cache_n': 0}, 'tokens_per_second': {'generation': 81.0}}},
        ]
        baseline['performance_observations'] = publication._public_performance_observations(
            {'coverage': baseline['coverage'], 'performance': performance})
        result = publication.accepted_export(export, receipt, self.source)
        short, substantial = result['welp_sections'][1]['performance_observations']
        self.assertIsNone(short['timings']['tokens_per_second']['generation'])
        self.assertIsNone(short['timings']['ttft_seconds'])
        self.assertIsNone(short['timings']['usage'])
        self.assertIsNone(short['timings']['cache_state'])
        self.assertEqual(short['elapsed_seconds'], 180.0)
        self.assertEqual(substantial['timings'], performance[1]['timings'])
        self.assertEqual(performance[0]['timings']['cache_state'], 'UNKNOWN')
        self.assertEqual(performance[0]['timings']['tokens_per_second']['generation'], 0.0)

    def prose_decision(self, receipt):
        review = receipt['partial_coverage']
        return (
            f"I accept the exact partial evaluation, {review['status']}.\n"
            f"Profile revision: {review['profile_revision']}\n"
            + ''.join(f"{name}: {digest}\n" for name, digest in receipt['section_manifests'].items())
            + "Preserve the short-workload unavailable timing metrics; the fixed deadline elapsed. "
            "Retain the negative and budget-limited findings, not a throughput or TTFT claim."
        )

    def test_explicit_prose_decision_preserves_receipt_and_original_bytes(self):
        export, receipt = self.partial_campaign()
        original = copy.deepcopy(export)
        prose = self.prose_decision(receipt)
        self.source.write_text(prose)
        receipt['review_source_sha256'] = policy.file_sha(self.source)
        result = publication.accepted_export(export, receipt, self.source)
        self.assertEqual(result['scientific_acceptance'], receipt)
        self.assertEqual(result['welp_sections'], original['welp_sections'])
        self.assertEqual(export, original)
        self.assertEqual(self.source.read_text(), prose)
        self.assertEqual(result['disposition'], 'WEBSITE_READY')

    def test_prose_rejects_unlinked_generic_and_mismatched_scope(self):
        export, receipt = self.partial_campaign()
        prose = self.prose_decision(receipt)
        for source in ('Approved.', '', prose.replace('b' * 64, 'c' * 64),
                       prose.replace('e' * 64, 'f' * 64),
                       prose.replace('PARTIALLY_COMPLETE', 'COMPLETE'), '{' + prose):
            self.source.write_text(source)
            receipt['review_source_sha256'] = policy.file_sha(self.source)
            with self.subTest(source=source), self.assertRaises(policy.CheckError):
                publication.accepted_export(export, receipt, self.source)
        self.source.write_text(prose)
        receipt['review_source_sha256'] = '0' * 64
        with self.assertRaisesRegex(policy.CheckError, 'decision source mismatch'):
            publication.accepted_export(export, receipt, self.source)

    def test_linked_prose_reply_requires_exact_original_review_context(self):
        export, receipt = self.partial_campaign()
        context = self.work / 'reviewed-report.txt'
        context.write_text(self.prose_decision(receipt))
        self.source.write_text('Approved, including the documented limitations.')
        receipt['review_source_sha256'] = policy.file_sha(self.source)
        receipt['review_context_sha256'] = policy.file_sha(context)
        result = publication.accepted_export(export, receipt, self.source, review_context=context)
        self.assertEqual(result['scientific_acceptance'], receipt)
        self.assertEqual(result['welp_sections'], export['welp_sections'])
        with self.assertRaisesRegex(policy.CheckError, 'supplied together'):
            publication.accepted_export(export, receipt, self.source)
        context.write_text('Changed report')
        with self.assertRaisesRegex(policy.CheckError, 'context mismatch'):
            publication.accepted_export(export, receipt, self.source, review_context=context)
        receipt['review_context_sha256'] = policy.file_sha(context)
        with self.assertRaisesRegex(policy.CheckError, 'does not bind the exact partial scope'):
            publication.accepted_export(export, receipt, self.source, review_context=context)
        self.assertEqual(self.source.read_text(), 'Approved, including the documented limitations.')

    def test_structured_decision_cannot_use_context_to_bypass_exact_match(self):
        export, receipt = self.partial_campaign()
        context = self.work / 'reviewed-report.txt'
        context.write_text(self.prose_decision(receipt))
        receipt['review_context_sha256'] = policy.file_sha(context)
        with self.assertRaisesRegex(policy.CheckError, 'structured owner decisions'):
            publication.accepted_export(export, receipt, self.source, review_context=context)

    def test_generic_decision_source_cannot_be_reused_for_partial_acceptance(self):
        export, receipt = self.partial_campaign()
        original_decision = {k: v for k, v in receipt.items() if k not in (
            'schema', 'reviewed_at', 'review_source_sha256', 'partial_coverage')}
        self.source.write_bytes(policy.canonical(original_decision))
        receipt['review_source_sha256'] = policy.file_sha(self.source)
        with self.assertRaisesRegex(policy.CheckError, 'does not explicitly authorize'):
            publication.accepted_export(export, receipt, self.source)


if __name__ == '__main__':
    unittest.main()
