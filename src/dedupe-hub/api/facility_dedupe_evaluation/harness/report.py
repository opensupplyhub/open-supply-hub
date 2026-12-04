"""
Writes report.json, report.md and config.json from the runner's results.

Reports carry aggregate numbers only. This module receives the results dict
from runner.evaluate, which holds counts, rates and matcher metadata, never
pair rows, names or addresses.

report.json has no timestamp, so two runs of the same dataset and config
produce identical files.
"""
import json
import math
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from facility_dedupe_evaluation.harness.metrics import (
    METRICS,
    OUTCOMES,
)


def mean_spread(values: List[Optional[float]]) -> Dict[str, Optional[float]]:
    """Mean and sample standard deviation over seeds. Seeds where the value
    is undefined (None) are left out; `n` says how many were used."""
    present = [v for v in values if v is not None]
    if not present:
        return {'mean': None, 'std': None, 'n': 0}
    mean = sum(present) / len(present)
    if len(present) < 2:
        return {'mean': mean, 'std': None, 'n': len(present)}
    var = sum((v - mean) ** 2 for v in present) / (len(present) - 1)
    return {'mean': mean, 'std': math.sqrt(var), 'n': len(present)}


def summarize(results: Dict[str, Any]) -> Dict[str, Any]:
    """{role: {slice: {'metrics': {m: mean_spread}, 'outcomes': {...}}}}"""
    seeds = results['seeds']
    per_seed = results['per_seed']
    slice_names = list(per_seed[seeds[0]]['candidate']['slices'])
    summary = {}
    for role in results['roles']:
        summary[role] = {}
        for name in slice_names:
            rows = [per_seed[s][role]['slices'][name] for s in seeds]
            summary[role][name] = {
                'metrics': {m: mean_spread([r['metrics'][m] for r in rows])
                            for m in METRICS},
                'outcomes': {o: mean_spread([r['outcomes'][o] for r in rows])
                             for o in OUTCOMES},
            }
    return summary


def _json_ready(results: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(results)
    out['per_seed'] = {str(k): v for k, v in results['per_seed'].items()}
    out['summary'] = summarize(results)
    return out


def _fmt(value: Optional[float], digits: int = 3) -> str:
    if value is None:
        return 'n/a'
    return f'{value:.{digits}f}'


def _fmt_spread(ms: Dict[str, Optional[float]], digits: int = 3) -> str:
    if ms['mean'] is None:
        return 'n/a'
    if ms['std'] is None:
        return _fmt(ms['mean'], digits)
    return f'{ms["mean"]:.{digits}f} ± {ms["std"]:.{digits}f}'


def _table(header: List[str], rows: List[List[str]]) -> List[str]:
    lines = ['| ' + ' | '.join(header) + ' |',
             '|' + '|'.join('---' for _ in header) + '|']
    lines += ['| ' + ' | '.join(row) + ' |' for row in rows]
    return lines


def render_markdown(results: Dict[str, Any], generated_at: str) -> str:
    seeds = results['seeds']
    roles = results['roles']
    per_seed = results['per_seed']
    data = results['dataset']
    summary = summarize(results)
    seed_cols = [f'seed {s}' for s in seeds]
    lines = ['# Facility dedupe evaluation report', '',
             f'Generated {generated_at}.', '']

    lines += ['## Dataset', '']
    share = data['confirmed'] / data['pairs'] if data['pairs'] else 0.0
    lines += [
        f'- Pairs: {data["pairs"]} ({data["confirmed"]} CONFIRMED, '
        f'{data["rejected"]} REJECTED; merge rows: {data["merge_rows"]})',
        f'- Facility key: {data["facility_key_source"]}',
        f'- Legacy confidence: {data["legacy_confidence_source"]}'
        + ('' if 'legacy' in roles else
           '; legacy and the legacy band slice were skipped'),
        f'- Split ratios (train/val/test): '
        f'{"/".join(str(r) for r in results["ratios"])}',
        f'- Regions: {", ".join(results["regions"])}, plus OTHER',
        f'- CONFIRMED share: {share:.1%}. Precision and the outcome rates '
        'depend on this share; if the sample was drawn to balance labels, '
        'they are not production rates.',
        '']
    for s in seeds:
        sizes = per_seed[s]['partition_sizes']
        lines.append(f'- Seed {s}: train {sizes["train"]}, val {sizes["val"]}'
                     f', test {sizes["test"]}')
    lines.append('')

    lines += ['## Matchers', '']
    rows = []
    for role in roles:
        m = results['matchers'][role]
        checked = 'yes' if m.get('checked_by_harness', True) else (
            '**no**: scores were computed outside the harness, so leakage '
            'and features were not checked')
        rows.append([role, m.get('name', ''), f'`{m["spec"]}`',
                     m['config_sha256'][:12],
                     ', '.join(m.get('feature_names', [])) or '-', checked])
    lines += _table(['role', 'name', 'spec', 'config sha256', 'features',
                     'checked by harness'], rows)
    lines.append('')

    lines += ['## Thresholds per seed', '',
              'Each matcher derives its thresholds on its seed\'s validation '
              'partition (legacy uses fixed ones).', '']
    rows = []
    for role in roles:
        cells = []
        for s in seeds:
            t = per_seed[s][role]['thresholds']
            cells.append(f'auto ≥ {t["auto"]:.4f}, review > '
                         f'{t["candidate_floor"]:.4f}')
        rows.append([role] + cells)
    lines += _table(['role'] + seed_cols, rows)
    lines.append('')

    lines += ['## Results by slice', '',
              'Measured on each seed\'s test partition. Mean ± sample '
              'standard deviation across seeds.', '']
    for name in per_seed[seeds[0]]['candidate']['slices']:
        sizes = ', '.join(
            str(per_seed[s]['candidate']['slices'][name]['n'])
            for s in seeds)
        lines += [f'### {name}', '', f'Pairs per seed: {sizes}.', '']
        if all(per_seed[s]['candidate']['slices'][name]['n'] == 0
               for s in seeds):
            lines += ['No pairs in this slice: n/a.', '']
            continue
        rows = []
        for role in roles:
            for metric in METRICS:
                vals = [per_seed[s][role]['slices'][name]['metrics'][metric]
                        for s in seeds]
                rows.append([role, metric] + [_fmt(v) for v in vals] +
                            [_fmt_spread(summary[role][name]['metrics']
                                         [metric])])
        lines += _table(['matcher', 'metric'] + seed_cols + ['mean ± sd'],
                        rows)
        lines.append('')
        rows = []
        for role in roles:
            for outcome in OUTCOMES:
                vals = [per_seed[s][role]['slices'][name]['outcomes'][outcome]
                        for s in seeds]
                rates = [per_seed[s][role]['slices'][name]['outcome_rates']
                         [outcome] for s in seeds]
                cells = [f'{v} ({_fmt(r)})' for v, r in zip(vals, rates)]
                rows.append([role, outcome] + cells +
                            [_fmt_spread(summary[role][name]['outcomes']
                                         [outcome], 1)])
            review = [per_seed[s][role]['slices'][name]
                      ['needs_review_by_label'] for s in seeds]
            rows.append([role, '↳ needs_review CONFIRMED / REJECTED'] +
                        [f'{r["confirmed"]} / {r["rejected"]}'
                         for r in review] + [''])
        lines += _table(['matcher', 'outcome: count (rate)'] + seed_cols +
                        ['mean ± sd'], rows)
        lines.append('')
    return '\n'.join(lines)


def run_config(results: Dict[str, Any], generated_at: str) -> Dict[str, Any]:
    """What is needed to reproduce the run: seeds, full matcher configs and
    their hashes, and the thresholds each matcher derived per seed."""
    return {
        'generated_at': generated_at,
        'seeds': results['seeds'],
        'ratios': results['ratios'],
        'facility_key_source': results['dataset']['facility_key_source'],
        'legacy_confidence_source':
            results['dataset']['legacy_confidence_source'],
        'matchers': results['matchers'],
        'thresholds': {
            str(s): {role: results['per_seed'][s][role]['thresholds']
                     for role in results['roles']}
            for s in results['seeds']},
    }


def write_report(results: Dict[str, Any], out_dir: str) -> Dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    paths = {name: os.path.join(out_dir, name)
             for name in ('report.json', 'report.md', 'config.json')}
    with open(paths['report.json'], 'w', encoding='utf-8') as f:
        json.dump(_json_ready(results), f, indent=2, sort_keys=True)
        f.write('\n')
    with open(paths['report.md'], 'w', encoding='utf-8') as f:
        f.write(render_markdown(results, generated_at))
        f.write('\n')
    with open(paths['config.json'], 'w', encoding='utf-8') as f:
        json.dump(run_config(results, generated_at), f, indent=2,
                  sort_keys=True)
        f.write('\n')
    return paths
