"""Resolve candidate declarations against the producing run's frozen case IDs."""
import json

from evidence import require

SCHEMA = 'operator-harness/case-strategies@1'


def plan_ids(store, run):
    ref = run.get('evaluation_plan')
    if not ref:
        return []
    store.verify_ref(ref)
    return [case['id'] for case in json.loads(store.local(ref['path']).read_bytes())['cases']]


def validate_row(row):
    require(isinstance(row, dict) and set(row) <= {'strategies', 'params', 'origins'},
            'expected {strategies: [...], params: {...}}')
    if 'origins' in row:
        ids = row['origins']
        require(isinstance(ids, list) and all(isinstance(i, str) and i.strip() for i in ids)
                and len(set(ids)) == len(ids), 'origins must list distinct candidate IDs')
    names = row.get('strategies')
    require(isinstance(names, list) and names and all(isinstance(n, str) and n.strip() for n in names)
            and len(names) == len(set(names)), 'expected distinct non-empty strategy names')
    require(isinstance(row.get('params', {}), dict), 'strategy params must be an object')


def load(store, manifest):
    store.verify_ref(manifest)
    ref = {k: store.value(manifest, field) for k, field in
           [('path', 'case_strategies'), ('sha256', 'case_strategies_sha256')]}
    store.verify_ref(ref)
    data = json.loads(store.local(ref['path']).read_bytes())
    require(isinstance(data, dict) and data.get('schema') == SCHEMA and isinstance(data.get('cases'), dict),
            'invalid case strategy snapshot')
    for row in data['cases'].values():
        validate_row(row)
    return data['cases']


def resolve(spec, ids, parent_cases):
    require(isinstance(spec, dict) and set(spec) <= {'inherit', 'default', 'cases'}, 'invalid case strategy declaration')
    inherit = spec.get('inherit', False)
    require(type(inherit) is bool and not (inherit and 'default' in spec), 'choose inherit or default')
    overrides = spec.get('cases', {})
    require(isinstance(overrides, dict) and not (set(overrides) - set(ids)), 'unknown case strategy override')
    if 'default' in spec:
        validate_row(spec['default'])
    rows = {}
    for key in ids:
        row = overrides.get(key, parent_cases.get(key) if inherit else spec.get('default'))
        require(row is not None, 'missing strategy assignment for ' + key)
        validate_row(row)
        rows[key] = row
    return {'schema': SCHEMA, 'cases': rows}
