"""Invoke from the source workspace: python -m welp_next <command>."""
import argparse
import json
from pathlib import Path
import sys

from . import calibration, capability, diagnostic, m3, policy, preflight, reporting, runner, store


def _with_guidance(value):
    """Attach the derived advisory capability profile to any value carrying
    the m3.decisions envelope. Pure extension; absent decisions stay absent."""
    if isinstance(value, dict) and isinstance(value.get('advancement'), dict):
        value['capability_guidance'] = capability.guidance(value['advancement'])
    return value


def parser():
    cli = argparse.ArgumentParser(prog='welp', description='WELP Model and offline Agentic evaluation CLI')
    commands = cli.add_subparsers(dest='command', required=True)
    for name in ('plan', 'run', 'status', 'resume', 'report', 'validate'):
        sub = commands.add_parser(name)
        sub.add_argument('--json', action='store_true', help='compact machine-readable JSON')
        if name == 'validate':
            target = sub.add_mutually_exclusive_group(required=True)
            target.add_argument('--campaign', action='append', type=Path,
                                help='finalized campaign directory; repeat for historical release aggregation')
            target.add_argument('--qualification', type=Path,
                                help='operator-reviewed Core release qualification record (offline)')
        if name in ('plan', 'run'):
            sub.add_argument('--profile', required=True, type=Path)
            # Default is profile-specific: M1 -> reliability, M2 -> baseline.
            # A part that contradicts the profile pin is rejected, never silently
            # narrowed (M2 + --part reliability) or widened (M1 + --part baseline).
            sub.add_argument('--part', choices=list(runner.PARTS), default=None)
        elif name in ('status', 'resume', 'report'):
            sub.add_argument('--campaign', required=True, type=Path)
        if name == 'resume':
            sub.add_argument('--profile', type=Path, help='current compatible deployment conditions')
        if name in ('plan', 'run', 'resume'):
            sub.add_argument('--methodology', default=None,
                             choices=['helicopterbench/3', 'coding-advanced/2',
                                      'tool-use-advanced/1', 'tool-use-advanced/2'],
                             help='select an explicit section methodology: '
                                  'helicopterbench/3 (helicopterbench section), '
                                  'coding-advanced/2 (coding section), or '
                                  'tool-use-advanced/1 or tool-use-advanced/2 (advanced-tool-use section)')
        if name in ('run', 'resume'):
            sub.add_argument('--prepare', action='store_true', help='arm the next calibration preparation clock; no generation')
        sub.add_argument('--section', choices=['baseline', 'diagnostic', 'calibration',
                                              'coding', 'advanced-reasoning',
                                              'advanced-long-context',
                                              'advanced-tool-use', 'helicopterbench',
                                              'runtime-performance',
                                              *m3.SECTIONS],
                         default=None if name in ('status', 'report', 'validate') else 'baseline')
        if name in ('plan', 'run'):
            sub.add_argument('--agentic-config', type=Path,
                             help='explicit per-task SOFTWARE_TEST configuration; no live model execution')
            sub.add_argument('--calibration-config', type=Path, help='fixed non-scored calibration pair and budget version')
        if name in ('plan', 'status', 'report'):
            sub.add_argument('--advancement-inputs', type=Path,
                             help='versioned witness, scheduling and exploratory inputs; caller rules/approval/prerequisites rejected')
        if name in ('plan', 'run', 'status', 'resume', 'report'):
            sub.add_argument('--scored', action='store_true',
                             help='campaign-gated authentic scored Agentic route (agentic/3); '
                                  'inactive without the recorded campaign activation')
        if name == 'report':
            sub.add_argument('--reviews', type=Path, default=None,
                             help='optional recorded review records for section finalization')
    heli_review_cli = commands.add_parser(
        'heli-review',
        description='HelicopterBench /3 independent human playtesting '
                    'review (local self-contained surface; never alters '
                    'finalized automated evidence)')
    heli_review_cli.add_argument('--campaign', required=True, type=Path)
    heli_review_cli.add_argument('action',
                                 choices=('status', 'prepare', 'play', 'import',
                                          'reconcile'))
    heli_review_cli.add_argument('--review', type=Path, default=None,
                                 help='saved reviewer file for import')
    heli_review_cli.add_argument('--reconciliation', type=Path, default=None,
                                 help='reconciliation record file to append')
    heli_review_cli.add_argument('--browser', default=None,
                                 help='browser binary for the play session')
    heli_review_cli.add_argument('--timeout', type=float, default=3600.0,
                                 help='hard wall-clock bound for the play session')
    heli_review_cli.add_argument('--headless', action='store_true',
                                 help='SOFTWARE_TEST launch check without a display')
    heli_review_cli.add_argument('--json', action='store_true',
                                 help='compact machine-readable JSON')
    profile_cli = commands.add_parser(
        'profile',
        description='Concise operator deployment profile authoring (freeze)')
    profile_sub = profile_cli.add_subparsers(dest='profile_action', required=True)
    freeze_cli = profile_sub.add_parser(
        'freeze',
        description='Emit a complete, schema-valid frozen deployment profile from a concise operator spec')
    freeze_cli.add_argument('spec', type=Path, help='concise operator spec JSON')
    freeze_cli.add_argument('-o', '--output', type=Path, default=None,
                            help='write frozen profile JSON to this path (default: print to stdout)')
    freeze_cli.add_argument('--probe-endpoint', action='store_true',
                            help='optionally query /models and echo_path on the declared endpoint to fill unpinned runtime fields')
    hosted_cli = commands.add_parser(
        'hosted',
        description='Prospective WELP Hosted API (hosted-baseline/1) evaluation CLI')
    hosted_sub = hosted_cli.add_subparsers(dest='hosted_action', required=True)
    h_freeze = hosted_sub.add_parser('freeze', description='Freeze and validate a hosted deployment profile')
    h_freeze.add_argument('spec', type=Path)
    h_freeze.add_argument('-o', '--output', type=Path, default=None)
    h_freeze.add_argument('--json', action='store_true')
    for hname in ('plan', 'qualify', 'run'):
        hsub = hosted_sub.add_parser(hname)
        hsub.add_argument('--profile', required=True, type=Path)
        hsub.add_argument('--json', action='store_true')
        if hname == 'qualify':
            hsub.add_argument('--with-tools', action='store_true', default=None,
                              help='explicitly run hosted-tool-correlation/1 probes')
    for hname in ('status', 'resume', 'report', 'validate', 'unresolved'):
        hsub = hosted_sub.add_parser(hname)
        hsub.add_argument('--campaign', required=True, type=Path)
        hsub.add_argument('--json', action='store_true')
        if hname == 'report':
            hsub.add_argument('--reviews', type=Path, default=None)
    hosted_adv_choices = (
        'hosted-advanced-coding',
        'hosted-advanced-reasoning',
        'hosted-advanced-long-context',
    )
    hosted_all_choices = ('hosted-baseline',) + hosted_adv_choices
    h_exp = hosted_sub.add_parser(
        'export',
        description='Generate a verified Hosted public-safe derivative (held by default; PUBLICATION_READY only with full bound authority)')
    h_exp.add_argument('--campaign', required=True, type=Path)
    h_exp.add_argument('--section', default='hosted-baseline', choices=hosted_all_choices)
    h_exp.add_argument('--source-baseline', type=Path, default=None)
    h_exp.add_argument('--source-acceptance', type=Path, default=None)
    h_exp.add_argument('--source-review-source', type=Path, default=None)
    h_exp.add_argument('--combined-spec', type=Path, default=None,
                       help='optional JSON spec selecting combined multi-section Hosted baseline + Advanced sections')
    h_exp.add_argument('--combined-disclosure', type=Path, default=None)
    h_exp.add_argument('--combined-authorization-source', type=Path, default=None)
    h_exp.add_argument('--combined-rights-record', type=Path, default=None)
    h_exp.add_argument('--acceptance', type=Path, default=None)
    h_exp.add_argument('--review-source', type=Path, default=None)
    h_exp.add_argument('--disclosure', type=Path, default=None)
    h_exp.add_argument('--authorization-source', type=Path, default=None)
    h_exp.add_argument('--rights-record', type=Path, default=None)
    h_exp.add_argument('--hold-authority-record', type=Path, default=None)
    h_exp.add_argument('--scope-json', type=Path, default=None)
    h_exp.add_argument('--supplemental-json', type=Path, default=None)
    h_exp.add_argument('-o', '--output', type=Path, default=None)
    h_exp.add_argument('--json', action='store_true')
    h_disp = hosted_sub.add_parser(
        'disposition',
        description='Inspect six-axis Hosted scientific acceptance and publication disposition')
    h_disp.add_argument('--campaign', required=True, type=Path)
    h_disp.add_argument('--acceptance', type=Path, default=None)
    h_disp.add_argument('--review-source', type=Path, default=None)
    h_disp.add_argument('--disclosure', type=Path, default=None)
    h_disp.add_argument('--authorization-source', type=Path, default=None)
    h_disp.add_argument('--rights-record', type=Path, default=None)
    h_disp.add_argument('--supplemental-json', type=Path, default=None)
    h_disp.add_argument('--json', action='store_true')
    h_aprep = hosted_sub.add_parser(
        'accept-prepare',
        description='Prepare an evidence-bound welp-hosted-scientific-acceptance/1 receipt draft')
    h_aprep.add_argument('--campaign', required=True, type=Path)
    h_aprep.add_argument('--section', default='hosted-baseline', choices=hosted_all_choices)
    h_aprep.add_argument('--source-baseline', type=Path, default=None)
    h_aprep.add_argument('--source-acceptance', type=Path, default=None)
    h_aprep.add_argument('--source-review-source', type=Path, default=None)
    h_aprep.add_argument('--reviewed-at', required=True)
    h_aprep.add_argument('--basis', required=True)
    h_aprep.add_argument('--review-source', required=True, type=Path)
    h_aprep.add_argument('--limitation', action='append', default=[])
    h_aprep.add_argument('-o', '--output', type=Path, default=None)
    h_aprep.add_argument('--json', action='store_true')
    h_aval = hosted_sub.add_parser(
        'accept-validate',
        description='Independently validate a Hosted scientific acceptance receipt against replayed evidence')
    h_aval.add_argument('--campaign', required=True, type=Path)
    h_aval.add_argument('--section', default='hosted-baseline', choices=hosted_all_choices)
    h_aval.add_argument('--source-baseline', type=Path, default=None)
    h_aval.add_argument('--source-acceptance', type=Path, default=None)
    h_aval.add_argument('--source-review-source', type=Path, default=None)
    h_aval.add_argument('--acceptance', required=True, type=Path)
    h_aval.add_argument('--review-source', required=True, type=Path)
    h_aval.add_argument('--json', action='store_true')
    h_dprep = hosted_sub.add_parser(
        'disclosure-prepare',
        description='Prepare an inspectable held Hosted preview and disclosure draft bound to exact derivative_content_sha256')
    h_dprep.add_argument('--campaign', required=True, type=Path)
    h_dprep.add_argument('--section', default='hosted-baseline', choices=hosted_all_choices)
    h_dprep.add_argument('--combined-spec', type=Path, default=None,
                         help='optional JSON spec for combined multi-section disclosure preview preparation')
    h_dprep.add_argument('--source-baseline', type=Path, default=None)
    h_dprep.add_argument('--source-acceptance', type=Path, default=None)
    h_dprep.add_argument('--source-review-source', type=Path, default=None)
    h_dprep.add_argument('--acceptance', type=Path, default=None)
    h_dprep.add_argument('--review-source', type=Path, default=None)
    h_dprep.add_argument('--rights-record', required=True, type=Path)
    h_dprep.add_argument('--rights-review-json', required=True, type=Path)
    h_dprep.add_argument('--original-hold-json', required=True, type=Path)
    h_dprep.add_argument('--scope-json', type=Path, default=None)
    h_dprep.add_argument('--supplemental-json', type=Path, default=None)
    h_dprep.add_argument('--authorized-at', default=None)
    h_dprep.add_argument('--authorization-basis', default=None)
    h_dprep.add_argument('--authorization-source', type=Path, default=None)
    h_dprep.add_argument('--preview-out', type=Path, default=None)
    h_dprep.add_argument('--draft-out', type=Path, default=None)
    h_dprep.add_argument('--json', action='store_true')
    h_dval = hosted_sub.add_parser(
        'disclosure-validate',
        description='Independently validate a Hosted disclosure authorization chain')
    h_dval.add_argument('--campaign', required=True, type=Path)
    h_dval.add_argument('--section', default='hosted-baseline', choices=hosted_all_choices)
    h_dval.add_argument('--combined-spec', type=Path, default=None,
                        help='optional JSON spec for combined multi-section disclosure validation')
    h_dval.add_argument('--source-baseline', type=Path, default=None)
    h_dval.add_argument('--source-acceptance', type=Path, default=None)
    h_dval.add_argument('--source-review-source', type=Path, default=None)
    h_dval.add_argument('--acceptance', type=Path, default=None)
    h_dval.add_argument('--review-source', type=Path, default=None)
    h_dval.add_argument('--disclosure', required=True, type=Path)
    h_dval.add_argument('--authorization-source', required=True, type=Path)
    h_dval.add_argument('--rights-record', required=True, type=Path)
    h_dval.add_argument('--hold-authority-record', type=Path, default=None)
    h_dval.add_argument('--scope-json', type=Path, default=None)
    h_dval.add_argument('--supplemental-json', type=Path, default=None)
    h_dval.add_argument('--json', action='store_true')
    h_vder = hosted_sub.add_parser(
        'verify-derivative',
        description='Independently verify a saved Hosted derivative against replayed evidence')
    h_vder.add_argument('--campaign', required=True, type=Path)
    h_vder.add_argument('--section', default='hosted-baseline', choices=hosted_all_choices)
    h_vder.add_argument('--source-baseline', type=Path, default=None)
    h_vder.add_argument('--source-acceptance', type=Path, default=None)
    h_vder.add_argument('--source-review-source', type=Path, default=None)
    h_vder.add_argument('--combined-spec', type=Path, default=None,
                        help='optional JSON spec matching combined multi-section Hosted verification')
    h_vder.add_argument('--combined-disclosure', type=Path, default=None)
    h_vder.add_argument('--combined-authorization-source', type=Path, default=None)
    h_vder.add_argument('--combined-rights-record', type=Path, default=None)
    h_vder.add_argument('--derivative', required=True, type=Path)
    h_vder.add_argument('--acceptance', type=Path, default=None)
    h_vder.add_argument('--review-source', type=Path, default=None)
    h_vder.add_argument('--disclosure', type=Path, default=None)
    h_vder.add_argument('--authorization-source', type=Path, default=None)
    h_vder.add_argument('--rights-record', type=Path, default=None)
    h_vder.add_argument('--hold-authority-record', type=Path, default=None)
    h_vder.add_argument('--scope-json', type=Path, default=None)
    h_vder.add_argument('--supplemental-json', type=Path, default=None)
    h_vder.add_argument('--json', action='store_true')
    for haname in ('advanced-plan', 'advanced-run'):
        hasub = hosted_sub.add_parser(haname, description=f'Hosted Advanced {haname.split("-")[1]} (coding, reasoning, long-context)')
        hasub.add_argument('--profile', required=True, type=Path)
        hasub.add_argument('--source-baseline', required=True, type=Path)
        hasub.add_argument('--section', default='hosted-advanced-coding', choices=hosted_adv_choices)
        hasub.add_argument('--source-acceptance', type=Path, default=None)
        hasub.add_argument('--source-review-source', type=Path, default=None)
        hasub.add_argument('--json', action='store_true')
    h_psuite = hosted_sub.add_parser('advanced-plan-suite', description='Consolidated offline multi-section Hosted Advanced suite planner')
    h_psuite.add_argument('--suite-spec', required=True, type=Path)
    h_psuite.add_argument('--source-baseline', required=True, type=Path)
    h_psuite.add_argument('--source-acceptance', type=Path, default=None)
    h_psuite.add_argument('--source-review-source', type=Path, default=None)
    h_psuite.add_argument('--with-continuity-probe', action='store_true')
    h_psuite.add_argument('--json', action='store_true')
    h_arex = hosted_sub.add_parser('advanced-review-export', description='Export anonymous blinded 15-case v2 review packets for a Hosted Advanced section')
    h_arex.add_argument('--campaign', required=True, type=Path)
    h_arex.add_argument('--section', required=True, choices=hosted_adv_choices)
    h_arex.add_argument('-o', '--output', required=True, type=Path)
    h_arex.add_argument('--json', action='store_true')
    for haname in ('advanced-resume', 'advanced-status', 'advanced-report', 'advanced-validate'):
        hasub = hosted_sub.add_parser(haname, description=f'Hosted Advanced {haname.split("-")[1]}')
        hasub.add_argument('--campaign', required=True, type=Path)
        hasub.add_argument('--section', default='hosted-advanced-coding', choices=hosted_adv_choices)
        if haname == 'advanced-report':
            hasub.add_argument('--reviews', type=Path, default=None)
        if haname in ('advanced-resume', 'advanced-validate'):
            hasub.add_argument('--source-baseline', required=(haname == 'advanced-resume'), type=Path, default=None)
            hasub.add_argument('--source-acceptance', type=Path, default=None)
            hasub.add_argument('--source-review-source', type=Path, default=None)
        hasub.add_argument('--json', action='store_true')
    h_rec = hosted_sub.add_parser('reconcile', description='Reconcile an unresolved hosted reservation')
    h_rec.add_argument('--campaign', required=True, type=Path)
    h_rec.add_argument('--reservation-id', required=True)
    h_rec.add_argument('--reconciled-by', required=True)
    h_rec.add_argument('--note', required=True)
    h_rec.add_argument('--confirmed-usd', default=None)
    h_rec.add_argument('--usage-json', type=Path, default=None)
    h_rec.add_argument('--zero-charge', action='store_true')
    h_rec.add_argument('--json', action='store_true')
    h_bal = hosted_sub.add_parser('observe-balance', description='Record externally observed provider credit balance')
    h_bal.add_argument('--campaign', required=True, type=Path)
    h_bal.add_argument('--balance-usd', required=True)
    h_bal.add_argument('--observed-by', required=True)
    h_bal.add_argument('--note', required=True)
    h_bal.add_argument('--json', action='store_true')
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        methodology_section = {'helicopterbench/3': 'helicopterbench',
                               'coding-advanced/2': 'coding',
                               'tool-use-advanced/1': 'advanced-tool-use',
                               'tool-use-advanced/2': 'advanced-tool-use'}
        if getattr(args, 'methodology', None) and getattr(args, 'section', None) != \
                methodology_section[args.methodology]:
            raise policy.CheckError(
                f'methodology.scope: --methodology {args.methodology} is valid '
                f'only with --section {methodology_section[args.methodology]}')
        if args.command == 'heli-review':
            from . import heli_review
            value = heli_review.cli(args)
            print(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             indent=None if args.json else 2))
            return 0
        if args.command == 'profile':
            from . import profile_author
            value = profile_author.cli(args)
            print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))
            return 0
        if args.command == 'hosted':
            from . import hosted_policy, hosted_publication, hosted_qualify, hosted_runner
            act = args.hosted_action
            if act == 'freeze':
                prof, meta = hosted_policy.freeze_hosted_profile(store.read_json(args.spec))
                if args.output is not None:
                    store.put_json(args.output, prof)
                    value = {**meta, 'written': str(args.output)}
                else:
                    value = prof
            elif act == 'plan':
                value = hosted_runner.plan_hosted(store.read_json(args.profile))
            elif act == 'qualify':
                value = hosted_qualify.qualify_hosted_provider(
                    store.read_json(args.profile),
                    run_tool_correlation=args.with_tools,
                )
            elif act == 'run':
                value = hosted_runner.run_hosted(store.read_json(args.profile))
            elif act == 'status':
                value = hosted_runner.status_hosted(args.campaign)
            elif act == 'resume':
                value = hosted_runner.resume_hosted(args.campaign)
            elif act == 'report':
                value = hosted_runner.report_hosted(args.campaign, reviews=args.reviews)
            elif act == 'validate':
                value = hosted_runner.validate_hosted_campaign(args.campaign)
            elif act == 'export':
                if args.combined_spec is not None:
                    cspec = store.read_json(args.combined_spec)
                    adv_specs = []
                    for item in (cspec.get('advanced_sections') or []):
                        entry = dict(item)
                        if entry.get('acceptance_path'):
                            entry['acceptance'] = store.read_json(Path(entry['acceptance_path']))
                        if entry.get('disclosure_path'):
                            entry['disclosure'] = store.read_json(Path(entry['disclosure_path']))
                        adv_specs.append(entry)
                    c_disc = (
                        store.read_json(args.combined_disclosure)
                        if args.combined_disclosure is not None
                        else (store.read_json(Path(cspec['combined_disclosure_path'])) if cspec.get('combined_disclosure_path') else None)
                    )
                    c_asrc = args.combined_authorization_source or (
                        Path(cspec['combined_authorization_source']) if cspec.get('combined_authorization_source') else None
                    )
                    c_rrec = args.combined_rights_record or (
                        Path(cspec['combined_rights_record']) if cspec.get('combined_rights_record') else None
                    )
                    value = hosted_publication.export_hosted_combined_derivative(
                        args.campaign,
                        include_baseline=bool(cspec.get('include_baseline', True)),
                        baseline_acceptance=store.read_json(args.acceptance) if args.acceptance is not None else None,
                        baseline_review_source=args.review_source,
                        baseline_disclosure=store.read_json(args.disclosure) if args.disclosure is not None else None,
                        baseline_authorization_source=args.authorization_source,
                        baseline_rights_record=args.rights_record,
                        baseline_hold_authority_record=args.hold_authority_record,
                        baseline_scope=store.read_json(args.scope_json) if args.scope_json is not None else None,
                        supplemental_evidence=store.read_json(args.supplemental_json) if args.supplemental_json is not None else None,
                        advanced_sections=adv_specs,
                        combined_disclosure=c_disc,
                        combined_authorization_source=c_asrc,
                        combined_rights_record=c_rrec,
                        destination=args.output,
                    )
                elif args.section != 'hosted-baseline':
                    value = hosted_publication.export_hosted_advanced_derivative(
                        args.campaign,
                        section=args.section,
                        acceptance=store.read_json(args.acceptance) if args.acceptance is not None else None,
                        review_source=args.review_source,
                        disclosure=store.read_json(args.disclosure) if args.disclosure is not None else None,
                        authorization_source=args.authorization_source,
                        rights_record=args.rights_record,
                        hold_authority_record=args.hold_authority_record,
                        disclosure_scope=store.read_json(args.scope_json) if args.scope_json is not None else None,
                        destination=args.output,
                        source_baseline_campaign=args.source_baseline,
                        source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                        source_review_source=args.source_review_source,
                    )
                else:
                    value = hosted_publication.export_hosted_derivative(
                        args.campaign,
                        acceptance=store.read_json(args.acceptance) if args.acceptance is not None else None,
                        review_source=args.review_source,
                        disclosure=store.read_json(args.disclosure) if args.disclosure is not None else None,
                        authorization_source=args.authorization_source,
                        rights_record=args.rights_record,
                        hold_authority_record=args.hold_authority_record,
                        disclosure_scope=store.read_json(args.scope_json) if args.scope_json is not None else None,
                        supplemental_evidence=store.read_json(args.supplemental_json) if args.supplemental_json is not None else None,
                        destination=args.output,
                    )
            elif act == 'disposition':
                value = hosted_publication.inspect_hosted_disposition(
                    args.campaign,
                    acceptance=store.read_json(args.acceptance) if args.acceptance is not None else None,
                    review_source=args.review_source,
                    disclosure=store.read_json(args.disclosure) if args.disclosure is not None else None,
                    authorization_source=args.authorization_source,
                    rights_record=args.rights_record,
                    supplemental_evidence=store.read_json(args.supplemental_json) if args.supplemental_json is not None else None,
                )
            elif act == 'accept-prepare':
                if args.section != 'hosted-baseline':
                    value = hosted_publication.prepare_hosted_advanced_acceptance_receipt(
                        args.campaign,
                        section=args.section,
                        reviewed_at=args.reviewed_at,
                        basis=args.basis,
                        review_source=args.review_source,
                        limitations=args.limitation,
                        source_baseline_campaign=args.source_baseline,
                        source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                        source_review_source=args.source_review_source,
                    )
                else:
                    value = hosted_publication.prepare_hosted_acceptance_receipt(
                        args.campaign,
                        reviewed_at=args.reviewed_at,
                        basis=args.basis,
                        review_source=args.review_source,
                        limitations=args.limitation,
                    )
                if args.output is not None:
                    dest = args.output.resolve()
                    if dest.is_relative_to(args.campaign.resolve()):
                        raise policy.CheckError('hosted.acceptance.output: receipt must be written outside campaign_root')
                    store.put_json(args.output, value)
                    value = {
                        'written': str(args.output),
                        'schema': value['schema'],
                        'campaign_id': value['campaign_id'],
                        'acceptance_receipt_sha256': policy.digest(value),
                    }
            elif act == 'accept-validate':
                if args.section != 'hosted-baseline':
                    value = hosted_publication.validate_hosted_advanced_acceptance(
                        args.campaign,
                        store.read_json(args.acceptance),
                        args.review_source,
                        section=args.section,
                        source_baseline_campaign=args.source_baseline,
                        source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                        source_review_source=args.source_review_source,
                    )
                else:
                    value = hosted_publication.validate_hosted_acceptance(
                        args.campaign,
                        store.read_json(args.acceptance),
                        args.review_source,
                    )
            elif act == 'disclosure-prepare':
                if args.combined_spec is not None:
                    cspec = store.read_json(args.combined_spec)
                    adv_specs = []
                    for item in (cspec.get('advanced_sections') or []):
                        entry = dict(item)
                        if entry.get('acceptance_path'):
                            entry['acceptance'] = store.read_json(Path(entry['acceptance_path']))
                        adv_specs.append(entry)
                    value = hosted_publication.prepare_hosted_combined_disclosure_preview(
                        args.campaign,
                        include_baseline=bool(cspec.get('include_baseline', True)),
                        baseline_acceptance=store.read_json(args.acceptance) if args.acceptance is not None else None,
                        baseline_review_source=args.review_source,
                        baseline_scope=store.read_json(args.scope_json) if args.scope_json is not None else None,
                        supplemental_evidence=store.read_json(args.supplemental_json) if args.supplemental_json is not None else None,
                        advanced_sections=adv_specs,
                        rights_record=args.rights_record,
                        rights_review=store.read_json(args.rights_review_json),
                        original_hold=store.read_json(args.original_hold_json),
                        authorized_at=args.authorized_at,
                        authorization_basis=args.authorization_basis,
                        authorization_source=args.authorization_source,
                        preview_out=args.preview_out,
                        draft_out=args.draft_out,
                    )
                elif args.section != 'hosted-baseline':
                    if args.acceptance is None or args.review_source is None:
                        raise policy.CheckError('hosted.disclosure_prepare: --acceptance and --review-source required')
                    value = hosted_publication.prepare_hosted_advanced_disclosure_preview(
                        args.campaign,
                        section=args.section,
                        acceptance=store.read_json(args.acceptance),
                        review_source=args.review_source,
                        rights_record=args.rights_record,
                        rights_review=store.read_json(args.rights_review_json),
                        original_hold=store.read_json(args.original_hold_json),
                        disclosure_scope=store.read_json(args.scope_json) if args.scope_json is not None else None,
                        authorized_at=args.authorized_at,
                        authorization_basis=args.authorization_basis,
                        authorization_source=args.authorization_source,
                        preview_out=args.preview_out,
                        draft_out=args.draft_out,
                        source_baseline_campaign=args.source_baseline,
                        source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                        source_review_source=args.source_review_source,
                    )
                else:
                    if args.acceptance is None or args.review_source is None:
                        raise policy.CheckError('hosted.disclosure_prepare: --acceptance and --review-source required')
                    value = hosted_publication.prepare_hosted_disclosure_preview(
                        args.campaign,
                        acceptance=store.read_json(args.acceptance),
                        review_source=args.review_source,
                        rights_record=args.rights_record,
                        rights_review=store.read_json(args.rights_review_json),
                        original_hold=store.read_json(args.original_hold_json),
                        disclosure_scope=store.read_json(args.scope_json) if args.scope_json is not None else None,
                        supplemental_evidence=store.read_json(args.supplemental_json) if args.supplemental_json is not None else None,
                        authorized_at=args.authorized_at,
                        authorization_basis=args.authorization_basis,
                        authorization_source=args.authorization_source,
                        preview_out=args.preview_out,
                        draft_out=args.draft_out,
                    )
            elif act == 'disclosure-validate':
                if args.combined_spec is not None:
                    cspec = store.read_json(args.combined_spec)
                    adv_specs = []
                    for item in (cspec.get('advanced_sections') or []):
                        entry = dict(item)
                        if entry.get('acceptance_path'):
                            entry['acceptance'] = store.read_json(Path(entry['acceptance_path']))
                        adv_specs.append(entry)
                    value = hosted_publication.validate_hosted_combined_disclosure(
                        args.campaign,
                        include_baseline=bool(cspec.get('include_baseline', True)),
                        baseline_acceptance=store.read_json(args.acceptance) if args.acceptance is not None else None,
                        baseline_review_source=args.review_source,
                        baseline_scope=store.read_json(args.scope_json) if args.scope_json is not None else None,
                        supplemental_evidence=store.read_json(args.supplemental_json) if args.supplemental_json is not None else None,
                        advanced_sections=adv_specs,
                        combined_disclosure=store.read_json(args.disclosure),
                        combined_authorization_source=args.authorization_source,
                        combined_rights_record=args.rights_record,
                    )
                elif args.section != 'hosted-baseline':
                    if args.acceptance is None or args.review_source is None:
                        raise policy.CheckError('hosted.disclosure_validate: --acceptance and --review-source required')
                    value = hosted_publication.validate_hosted_advanced_disclosure(
                        args.campaign,
                        store.read_json(args.acceptance),
                        args.review_source,
                        store.read_json(args.disclosure),
                        args.authorization_source,
                        args.rights_record,
                        section=args.section,
                        hold_authority_record=args.hold_authority_record,
                        source_baseline_campaign=args.source_baseline,
                        source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                        source_review_source=args.source_review_source,
                    )
                else:
                    if args.acceptance is None or args.review_source is None:
                        raise policy.CheckError('hosted.disclosure_validate: --acceptance and --review-source required')
                    value = hosted_publication.validate_hosted_disclosure(
                        args.campaign,
                        store.read_json(args.acceptance),
                        args.review_source,
                        store.read_json(args.disclosure),
                        args.authorization_source,
                        args.rights_record,
                        hold_authority_record=args.hold_authority_record,
                        supplemental_evidence=store.read_json(args.supplemental_json) if args.supplemental_json is not None else None,
                    )
            elif act == 'verify-derivative':
                if args.combined_spec is not None:
                    cspec = store.read_json(args.combined_spec)
                    adv_specs = []
                    for item in (cspec.get('advanced_sections') or []):
                        entry = dict(item)
                        if entry.get('acceptance_path'):
                            entry['acceptance'] = store.read_json(Path(entry['acceptance_path']))
                        if entry.get('disclosure_path'):
                            entry['disclosure'] = store.read_json(Path(entry['disclosure_path']))
                        adv_specs.append(entry)
                    c_disc = (
                        store.read_json(args.combined_disclosure)
                        if args.combined_disclosure is not None
                        else (store.read_json(Path(cspec['combined_disclosure_path'])) if cspec.get('combined_disclosure_path') else None)
                    )
                    c_asrc = args.combined_authorization_source or (
                        Path(cspec['combined_authorization_source']) if cspec.get('combined_authorization_source') else None
                    )
                    c_rrec = args.combined_rights_record or (
                        Path(cspec['combined_rights_record']) if cspec.get('combined_rights_record') else None
                    )
                    value = hosted_publication.verify_hosted_combined_derivative(
                        args.campaign,
                        args.derivative,
                        include_baseline=bool(cspec.get('include_baseline', True)),
                        baseline_acceptance=store.read_json(args.acceptance) if args.acceptance is not None else None,
                        baseline_review_source=args.review_source,
                        baseline_disclosure=store.read_json(args.disclosure) if args.disclosure is not None else None,
                        baseline_authorization_source=args.authorization_source,
                        baseline_rights_record=args.rights_record,
                        baseline_hold_authority_record=args.hold_authority_record,
                        baseline_scope=store.read_json(args.scope_json) if getattr(args, 'scope_json', None) is not None else None,
                        supplemental_evidence=store.read_json(args.supplemental_json) if args.supplemental_json is not None else None,
                        advanced_sections=adv_specs,
                        combined_disclosure=c_disc,
                        combined_authorization_source=c_asrc,
                        combined_rights_record=c_rrec,
                    )
                elif args.section != 'hosted-baseline':
                    value = hosted_publication.verify_hosted_advanced_derivative(
                        args.campaign,
                        args.derivative,
                        section=args.section,
                        acceptance=store.read_json(args.acceptance) if args.acceptance is not None else None,
                        review_source=args.review_source,
                        disclosure=store.read_json(args.disclosure) if args.disclosure is not None else None,
                        authorization_source=args.authorization_source,
                        rights_record=args.rights_record,
                        source_baseline_campaign=args.source_baseline,
                        source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                        source_review_source=args.source_review_source,
                    )
                else:
                    value = hosted_publication.verify_hosted_derivative(
                        args.campaign,
                        args.derivative,
                        acceptance=store.read_json(args.acceptance) if args.acceptance is not None else None,
                        review_source=args.review_source,
                        disclosure=store.read_json(args.disclosure) if args.disclosure is not None else None,
                        authorization_source=args.authorization_source,
                        rights_record=args.rights_record,
                        hold_authority_record=args.hold_authority_record,
                        supplemental_evidence=store.read_json(args.supplemental_json) if args.supplemental_json is not None else None,
                    )
            elif act == 'advanced-plan':
                from . import hosted_advanced
                value = hosted_advanced.plan_hosted_advanced(
                    store.read_json(args.profile),
                    section=args.section,
                    source_baseline_campaign=args.source_baseline,
                    source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                    source_review_source=args.source_review_source,
                )
            elif act == 'advanced-run':
                from . import hosted_advanced
                value = hosted_advanced.run_hosted_advanced(
                    store.read_json(args.profile),
                    section=args.section,
                    source_baseline_campaign=args.source_baseline,
                    source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                    source_review_source=args.source_review_source,
                )
            elif act == 'advanced-resume':
                from . import hosted_advanced
                value = hosted_advanced.resume_hosted_advanced(
                    args.campaign,
                    section=args.section,
                    source_baseline_campaign=args.source_baseline,
                    source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                    source_review_source=args.source_review_source,
                )
            elif act == 'advanced-status':
                from . import hosted_advanced
                value = hosted_advanced.status_hosted_advanced(args.campaign, section=args.section)
            elif act == 'advanced-plan-suite':
                from . import hosted_advanced
                sspec = store.read_json(args.suite_spec)
                sec_profs = {sec: store.read_json(Path(ppath)) for sec, ppath in (sspec.get('sections') or {}).items()}
                value = hosted_advanced.plan_hosted_advanced_suite(
                    sec_profs,
                    source_baseline_campaign=args.source_baseline,
                    source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                    source_review_source=args.source_review_source,
                    include_shared_continuity_probe=bool(args.with_continuity_probe or sspec.get('include_shared_continuity_probe')),
                )
            elif act == 'advanced-review-export':
                from . import hosted_advanced
                value = hosted_advanced.export_hosted_advanced_reviews(
                    args.campaign, args.output, section=args.section
                )
            elif act == 'advanced-report':
                from . import hosted_advanced
                value = hosted_advanced.report_hosted_advanced(
                    args.campaign, section=args.section, reviews=args.reviews
                )
            elif act == 'advanced-validate':
                from . import hosted_advanced
                value = hosted_advanced.validate_hosted_advanced(
                    args.campaign,
                    section=args.section,
                    source_baseline_campaign=args.source_baseline,
                    source_acceptance=store.read_json(args.source_acceptance) if args.source_acceptance is not None else None,
                    source_review_source=args.source_review_source,
                )
            elif act == 'unresolved':
                value = hosted_runner.unresolved_hosted(args.campaign)
            elif act == 'reconcile':
                usage_obj = store.read_json(args.usage_json) if args.usage_json is not None else None
                value = hosted_runner.reconcile_hosted(
                    args.campaign,
                    reservation_id=args.reservation_id,
                    reconciled_by=args.reconciled_by,
                    note=args.note,
                    provider_confirmed_usd=args.confirmed_usd,
                    usage=usage_obj,
                    zero_charge=bool(args.zero_charge),
                )
            elif act == 'observe-balance':
                value = hosted_runner.observe_hosted_balance(
                    args.campaign,
                    observed_balance_usd=args.balance_usd,
                    observed_by=args.observed_by,
                    note=args.note,
                )
            else:
                raise policy.CheckError(f'hosted.action: unsupported action {act!r}')
            print(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             indent=None if getattr(args, 'json', False) else 2))
            if act in ('validate', 'accept-validate', 'disclosure-validate', 'verify-derivative', 'advanced-validate'):
                return 0 if value.get('verified') else 2
            return 130 if act in ('run', 'resume', 'advanced-run', 'advanced-resume') and value.get('state') == 'INTERRUPTED' else 0
        if args.command == 'validate':
            from . import release_validation
            if args.section is not None:
                if args.qualification is not None or len(args.campaign) != 1:
                    raise policy.CheckError('validation.section: select exactly one campaign')
                value = release_validation.validate_campaign_section(args.campaign[0], args.section)
                print(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                 indent=None if args.json else 2))
                return 0 if value['verified'] else 2
            if args.qualification is not None:
                value = release_validation.core_release_readiness(args.qualification)
                print(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                 indent=None if args.json else 2))
                return 0 if value['ready'] else 2
            value = release_validation.release_readiness(
                args.campaign) if len(args.campaign) > 1 else \
                release_validation.validate_campaign(args.campaign[0])
            print(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             indent=None if args.json else 2))
            records = value.get('validated_campaigns', [value])
            return 0 if all(r['all_finalized_sections_verified'] for r in records) else 2
        if getattr(args, 'scored', False):
            from . import scored
            if args.section not in m3.SECTIONS:
                raise policy.CheckError('scored.section: scored route serves the Agentic sections')
            if (getattr(args, 'part', None) or getattr(args, 'agentic_config', None)
                    or getattr(args, 'calibration_config', None)
                    or getattr(args, 'advancement_inputs', None)
                    or getattr(args, 'reviews', None)):
                raise policy.CheckError('scored.scope: no Model, offline, calibration, advancement or review inputs')
            if args.command in ('plan', 'run'):
                profile = preflight.load_profile(args.profile)
                config = store.read_json(
                    Path(args.profile).with_name('scored-agentic-config.json'))
                value = (scored.plan(profile, args.section, config) if args.command == 'plan'
                         else scored.run(profile, args.section, config))
            elif args.command == 'status':
                value = scored.status(args.campaign, args.section)
            elif args.command == 'resume':
                value = scored.resume(args.campaign, args.section,
                                      preflight.load_profile(args.profile) if args.profile else None)
            else:
                value = scored.report_section(args.campaign, args.section)
            print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=None if args.json else 2))
            return 130 if args.command in ('run', 'resume') and value.get('state') == 'INTERRUPTED' else 0
        if args.section in ('coding', 'advanced-reasoning', 'advanced-long-context',
                            'advanced-tool-use', 'helicopterbench',
                            'runtime-performance'):
            if args.section == 'coding':
                from . import coding as section
                scope = 'coding.scope'
            elif args.section == 'advanced-reasoning':
                from . import advanced_reasoning as section
                scope = 'reasoning.scope'
            elif args.section == 'advanced-long-context':
                from . import long_context as section
                scope = 'long_context.scope'
            elif args.section == 'advanced-tool-use':
                from . import advanced_tool_use as section
                scope = 'tool_use.scope'
            elif args.section == 'runtime-performance':
                from . import runtime_performance as section
                scope = 'runtime_performance.scope'
            else:
                from . import helicopterbench as section
                scope = 'helicopterbench.scope'
            if (getattr(args, 'part', None) or getattr(args, 'agentic_config', None)
                    or getattr(args, 'calibration_config', None)
                    or getattr(args, 'advancement_inputs', None)
                    or getattr(args, 'reviews', None)
                    or getattr(args, 'scored', False)):
                raise policy.CheckError(f'{scope}: no offline, calibration, advancement or review inputs')
            selection = ({'methodology': args.methodology}
                         if getattr(args, 'methodology', None) else None)
            core_advanced = args.section in policy.ADVANCED_GATE_SECTIONS.values()
            if args.command == 'plan':
                value = section.plan(preflight.load_profile(
                    args.profile, core_baseline=core_advanced, section=args.section), selection)
            elif args.command == 'run':
                value = section.run(preflight.load_profile(
                    args.profile, core_baseline=core_advanced, section=args.section), selection)
            elif args.command == 'status':
                value = section.status(args.campaign)
            elif args.command == 'resume':
                profile = (preflight.load_profile(args.profile, core_baseline=core_advanced,
                                                  section=args.section) if args.profile else None)
                if args.section in ('helicopterbench', 'coding', 'advanced-tool-use'):
                    value = section.resume(args.campaign, profile, selection)
                else:
                    value = section.resume(args.campaign, profile)
            else:
                value = section.report_section(args.campaign)
            print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=None if args.json else 2))
            return 130 if args.command in ('run', 'resume') and value.get('state') == 'INTERRUPTED' else 0
        if args.section == 'calibration':
            if (getattr(args, 'part', None) or getattr(args, 'agentic_config', None) or
                    getattr(args, 'advancement_inputs', None) or getattr(args, 'reviews', None) or
                    getattr(args, 'scored', False)):
                raise policy.CheckError('calibration.scope: no Model, readiness, advancement or review inputs')
            if args.command in ('plan', 'run'):
                if args.calibration_config is None:
                    raise policy.CheckError('calibration.config: --calibration-config required')
                profile = preflight.load_profile(args.profile)
                config = store.read_json(args.calibration_config)
                value = calibration.plan(profile, config) if args.command == 'plan' else calibration.run(profile, config, prepare=args.prepare)
            elif args.command == 'status':
                value = calibration.status(args.campaign)
            elif args.command == 'resume':
                profile = preflight.load_profile(args.profile) if args.profile else None
                value = calibration.resume(args.campaign, profile, prepare=args.prepare)
            else:
                value = calibration.report(args.campaign)
            print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=None if args.json else 2))
            return 130 if args.command in ('run','resume') and value.get('state') == 'INTERRUPTED' else 0
        if getattr(args, 'calibration_config', None) or getattr(args, 'prepare', False):
            raise policy.CheckError('calibration.scope: calibration options require --section calibration')
        if args.section == 'diagnostic':
            if (getattr(args, 'part', None) or getattr(args, 'agentic_config', None) or
                    getattr(args, 'advancement_inputs', None) or getattr(args, 'reviews', None) or
                    getattr(args, 'scored', False)):
                raise policy.CheckError('diagnostic.scope: no Model, Agentic, advancement or review inputs')
            if args.command in ('plan', 'run'):
                profile = preflight.load_profile(args.profile)
                value = diagnostic.plan(profile) if args.command == 'plan' else diagnostic.run(profile)
            elif args.command == 'status':
                value = diagnostic.status(args.campaign)
            elif args.command == 'resume':
                value = diagnostic.resume(args.campaign, preflight.load_profile(args.profile) if args.profile else None)
            else:
                value = diagnostic.report(args.campaign)
        elif args.command in ('plan', 'run'):
            profile = preflight.load_profile(args.profile, core_baseline=True) \
                if args.section not in m3.SECTIONS else preflight.load_profile(args.profile)
            if args.section in m3.SECTIONS:
                if args.agentic_config is None or args.part is not None:
                    raise policy.CheckError('agentic.config: --agentic-config required; --part is Model-only')
                config = store.read_json(args.agentic_config)
                value = (m3.plan(profile, args.section, config) if args.command == 'plan'
                         else m3.run(profile, args.section, config))
            else:
                if args.agentic_config:
                    raise policy.CheckError('agentic.config: select an Agentic section')
                value = (runner.plan(profile, args.part) if args.command == 'plan'
                         else runner.run(profile, args.part))
            if args.command == 'plan' and args.advancement_inputs:
                value['advancement'] = m3.decisions(profile['campaign_root'],
                    store.read_json(args.advancement_inputs))
                value = _with_guidance(value)
        elif args.command == 'status':
            if args.section in m3.SECTIONS:
                target = m3.section_path(args.campaign, args.section)
                if (target / 'manifest.json').exists():
                    reporting.verify_manifest(target)
                value = m3.status(args.campaign, args.section)
            else:
                if (store.section_path(args.campaign) / 'manifest.json').exists():
                    reporting.verify_manifest(store.section_path(args.campaign))
                value = runner.status(args.campaign)
                if args.advancement_inputs:
                    value['advancement'] = m3.decisions(args.campaign,
                        store.read_json(args.advancement_inputs))
                    value = _with_guidance(value)
        elif args.command == 'resume':
            if args.section in m3.SECTIONS:
                value = m3.resume(args.campaign, args.section, preflight.load_profile(args.profile) if args.profile else None)
            else:
                profile = (preflight.load_profile(args.profile, core_baseline=True) if args.profile else
                           store.read_json(store.section_path(args.campaign) / 'profile.json'))
                if Path(profile['campaign_root']).resolve() != args.campaign.resolve():
                    raise policy.CheckError('recovery.campaign_root: wrong campaign')
                value = runner.run(profile)
        else:
            if args.reviews and args.section in m3.SECTIONS:
                raise policy.CheckError('agentic.reviews: these fixtures use deterministic independent checks')
            value = (m3.report_section(args.campaign, args.section) if args.section in m3.SECTIONS
                     else reporting.report_section(args.campaign, reviews=args.reviews)
                     if args.section else reporting.report_campaign(args.campaign))
            if args.advancement_inputs:
                value['advancement'] = m3.decisions(args.campaign,
                    store.read_json(args.advancement_inputs), persist=True)
                value = _with_guidance(value)
        print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=None if args.json else 2))
        return 130 if args.command in ('run', 'resume') and value.get('state') == 'INTERRUPTED' else 0
    except (policy.CheckError, OSError) as exc:
        print(json.dumps({'disposition': 'BLOCKED', 'check': str(exc)}, sort_keys=True))
        return 2
    except KeyboardInterrupt:
        print(json.dumps({'disposition': 'INTERRUPTED', 'reason': 'SIGINT before measurement'}))
        return 130


if __name__ == '__main__':
    sys.exit(main())
