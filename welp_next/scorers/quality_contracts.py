"""Frozen answer predicates for welp-quality-contracts/2.

Only substantive complete answers reach these functions; transport and outcome
facets remain the baseline dispatcher's responsibility.
"""
from decimal import Decimal, InvalidOperation
import json
import re
from typing import NamedTuple


EXPECTED_KEYS = ('name', 'count')
OBJECT_SPAN = re.compile(r'\{.*\}', re.S)
DUPLICATE_OBJECT = object()


class Number(NamedTuple):
    literal: str


def no_constant(literal):
    raise ValueError(f'not a JSON number: {literal}')


def json_value(text):
    from .. import baseline

    duplicates = False

    def object_hook(pairs):
        nonlocal duplicates
        try:
            return baseline._reject_duplicate_keys(pairs)
        except ValueError:
            duplicates = True
            return DUPLICATE_OBJECT

    try:
        parsed = json.loads(text, object_pairs_hook=object_hook, parse_int=Number,
                            parse_float=Number, parse_constant=no_constant)
    except (ValueError, RecursionError):
        return False, None, None
    return True, parsed, duplicates


def number_seven(value):
    try:
        return Decimal(value.literal) == 7
    except InvalidOperation:
        return False


def required_types(obj):
    from .. import baseline

    if not all(key in obj for key in EXPECTED_KEYS):
        return None
    return baseline._json_type_matches(obj['name'], 'string') and isinstance(obj['count'], Number)


def value_match(obj, types):
    return types is True and obj['name'] == 'Ridgeline' and number_seven(obj['count'])


def extracted_payload(text):
    span = OBJECT_SPAN.search(text)
    if span is None:
        return None
    _, obj, duplicates = json_value(span.group())
    if obj is DUPLICATE_OBJECT:
        return {'contains_duplicate_member_names': True, 'value_match': None}
    if isinstance(obj, dict):
        return {'contains_duplicate_member_names': duplicates,
                'value_match': value_match(obj, required_types(obj))}
    return None


def diagnose_ordered_json(text):
    whole_json, obj, duplicates = json_value(text)
    unique_object = isinstance(obj, dict)
    whole_object = unique_object or obj is DUPLICATE_OBJECT
    types = required_types(obj) if unique_object else None
    return {
        'whole_json': whole_json,
        'whole_object': whole_object,
        'contains_duplicate_member_names': duplicates,
        'top_level_names_unique': unique_object if whole_object else None,
        'ordered_object_shape': unique_object and tuple(obj) == EXPECTED_KEYS,
        'required_field_types': types,
        'whole_answer_value_match': value_match(obj, types) if unique_object else None,
        'extracted_payload_diagnostic': None if whole_object else extracted_payload(text),
    }


def _line(text):
    if text.endswith('\r\n'):
        return text[:-2]
    if text.endswith('\n'):
        return text[:-1]
    return text


_QUANTITY = re.compile(
    r'(?P<number>[0-9]+)(?: (?P<unit>[A-Za-z]+)'
    r'(?:(?P<connector>, not | or | and )(?P<other_number>[0-9]+) '
    r'(?P<other_unit>[A-Za-z]+))?)?\.?')


def _number(text):
    return text.lstrip('0') or '0'


def _unit(text):
    value = text.lower()
    return 'tonne' if value in ('tonne', 'tonnes') else value


def diagnose_source_quantity(text):
    line = _line(text)
    compliant = re.fullmatch(r'(?:0|[1-9][0-9]*) tonnes', line) is not None
    diagnostics = {
        'answer_only_compliant': compliant,
        'numeric_value_match': None,
        'unit_name_match': None,
        'conflicting_asserted_values': None,
        'source_quantity_match': None,
    }
    match = _QUANTITY.fullmatch(line)
    if match is None:
        return diagnostics
    number, unit = match.group('number', 'unit')
    connector = match.group('connector')
    if connector in (' or ', ' and '):
        diagnostics['conflicting_asserted_values'] = (
            (_number(number), _unit(unit)) !=
            (_number(match.group('other_number')), _unit(match.group('other_unit'))))
        return diagnostics
    numeric = _number(number) == '11'
    unit_match = None if unit is None else _unit(unit) == 'tonne'
    diagnostics.update(numeric_value_match=numeric, unit_name_match=unit_match,
                       conflicting_asserted_values=False,
                       source_quantity_match=(False if not numeric or unit_match is False
                                              else unit_match))
    return diagnostics


def diagnose_gas_name(text):
    line = _line(text)
    compliant = re.fullmatch(r'gas is [a-z]+', line) is not None
    match = re.fullmatch(r'(?:gas[ \t]+is[ \t]+)?([a-z]+)\.?', line,
                         flags=re.IGNORECASE | re.ASCII)
    return {'response_form_compliant': compliant,
            'factual_name_match': None if match is None else match.group(1).lower() == 'nitrogen'}


_CHECKS = {
    'ordered_json_object': ({'method': 'ordered_json_object', 'member_order': ['name', 'count'],
                             'reference': {'name': 'Ridgeline', 'count': 7}},
                            diagnose_ordered_json,
                            ('ordered_object_shape', 'required_field_types', 'whole_answer_value_match')),
    'source_quantity': ({'method': 'source_quantity', 'reference': '11 tonnes'},
                        diagnose_source_quantity, ('answer_only_compliant', 'source_quantity_match')),
    'gas_name': ({'method': 'gas_name', 'reference': 'gas is nitrogen'},
                 diagnose_gas_name, ('response_form_compliant', 'factual_name_match')),
}


def evaluate(check, text):
    """Return the task verdict and its bounded diagnostic record."""
    entry = _CHECKS.get(check.get('method'))
    if entry is None or check != entry[0]:
        raise ValueError('unknown or modified welp-quality-contracts/2 check')
    diagnostics = entry[1](text)
    return all(diagnostics[field] is True for field in entry[2]), diagnostics
