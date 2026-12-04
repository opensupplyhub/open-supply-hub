"""
Writes report.html, report.md, report.json and config.json from the runner's
results.

report.html and report.md read in moderation terms (correct and incorrect
matches, pairs sent to review, correctly new pairs, duplicates) rather than
precision and recall; METRIC_TEXT gives each metric's label, and a metric
without one (mcc) stays out of them. The code and report.json keep every
metric under its standard name. report.html and report.md
are the same document, built once (`build_document`) and rendered twice.

Reports carry aggregate numbers only. This module receives the results dict
from runner.evaluate, which holds counts, rates and matcher metadata, never
pair rows, names or addresses.

report.json has no timestamp, so two runs of the same dataset and config
produce identical files.
"""
import html
import json
import math
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from facility_dedupe_evaluation.harness.metrics import (
    METRICS,
    NEEDS_REVIEW,
    OUTCOMES,
)
from facility_dedupe_evaluation.harness.slices import (
    MERGE,
    OVERALL,
    REGION_PREFIX,
)

TITLE = 'Facility dedupe evaluation report'

# Regions are ordered by pair count; this many of the largest start selected
# in the HTML region comparison.
MAIN_REGIONS = 3

# (label, how it is computed) for each metric the reports show, in order.
METRIC_TEXT = {
    'auto_precision': (
        'Correct share of auto-matches',
        'correct matches ÷ (correct + incorrect matches)'),
    'auto_recall': (
        'True matches auto-matched',
        'correct matches ÷ all true matches (CONFIRMED pairs)'),
    'candidate_recall': (
        'True matches caught',
        '(correct matches + true matches sent to review) ÷ all true '
        'matches; every true match not caught becomes a duplicate'),
    'pr_auc': (
        'Score ranking quality',
        'how well the scores put true matches ahead of non-matches, '
        'whatever the thresholds: for each true match, the correct share '
        'among pairs scored at least as high, averaged (1 is perfect; n/a '
        'for matchers that supply only decisions)'),
}

# The metrics report.html and report.md show; report.json has all of METRICS.
REPORT_METRICS = tuple(m for m in METRICS if m in METRIC_TEXT)

OUTCOME_TEXT = {
    'correct_match': ('Correct match', 'a true match, auto-matched'),
    'incorrect_match': ('Incorrect match', 'a non-match, auto-matched'),
    'needs_review': ('Needs review', 'sent to a moderator'),
    'correctly_new': ('Correctly new',
                      'a non-match, neither matched nor sent to review'),
    'duplicate': ('Duplicate',
                  'a true match, neither matched nor sent to review, so a '
                  'duplicate facility would be created'),
}

# ---------------------------------------------------------------- numbers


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


def slice_label(name: str) -> str:
    if name == OVERALL:
        return 'Overall'
    if name == MERGE:
        return 'Merge rows'
    if name.startswith(REGION_PREFIX):
        return 'Region ' + name[len(REGION_PREFIX):]
    return name

# --------------------------------------------------------------- document
#
# A document is a list of blocks:
#   ('h1' | 'h2' | 'h3', text)
#   ('p', text)
#   ('ul', [text, ...])
#   ('table', header, rows, first_numeric_column)
#   ('details', summary, [block, ...])   collapsed until opened (HTML)
#   ('compare', legend, [(key, label, selected, [block, ...]), ...])
#       cards shown side by side, each switched on or off by a checkbox
#       (HTML); one section after another in Markdown
# Text is plain; Code and Strong mark the few inline styles.


class Code(str):
    pass


class Strong(str):
    pass


class Stack(tuple):
    """A value with a secondary one: on a second, smaller line in HTML,
    in brackets in Markdown."""

    def __new__(cls, main: str, sub: str):
        return super().__new__(cls, (main, sub))


Block = Tuple[Any, ...]


def _table(header: Sequence[str], rows: List[List[str]],
           first_numeric: int) -> Block:
    return ('table', list(header), rows, first_numeric)


def _seeds_note(n_seeds: int) -> str:
    return (f'Each value is the mean ± sample standard deviation across the '
            f'{n_seeds} seeds. Open "Per seed" below a table to see every '
            'seed.')


def build_document(results: Dict[str, Any],
                   generated_at: str) -> List[Block]:
    """The report, aggregated across seeds, with every seed's values in a
    collapsed "Per seed" block under each aggregate."""
    seeds = results['seeds']
    roles = results['roles']
    per_seed = results['per_seed']
    data = results['dataset']
    summary = summarize(results)
    seed_cols = [f'seed {s}' for s in seeds]
    doc: List[Block] = [('h1', TITLE), ('p', f'Generated {generated_at}.')]

    share = data['confirmed'] / data['pairs'] if data['pairs'] else 0.0
    items = [
        f'Pairs: {data["pairs"]} ({data["confirmed"]} true matches '
        f'(CONFIRMED), {data["rejected"]} non-matches (REJECTED); merge '
        f'rows: {data["merge_rows"]})',
        f'Facility key: {data["facility_key_source"]}',
        'Split ratios (train/val/test): '
        + '/'.join(str(r) for r in results['ratios'])
        + f', on {len(seeds)} seeds: ' + ', '.join(str(s) for s in seeds),
        f'Regions: {len(results["regions"])} countries, each reported on '
        'its own',
        f'True-match share: {share:.1%}. The correct share of auto-matches '
        'and the outcome rates depend on it; if the sample was drawn to '
        'balance labels, they are not production rates.',
    ]
    sizes = [[str(s)] + [str(per_seed[s]['partition_sizes'][part])
                         for part in ('train', 'val', 'test')]
             for s in seeds]
    doc += [('h2', 'Dataset'), ('ul', items),
            ('details', 'Per seed: partition sizes',
             [_table(['seed', 'train', 'val', 'test'], sizes, 1)])]

    rows = []
    for role in roles:
        m = results['matchers'][role]
        checked = 'yes' if m.get('checked_by_harness', True) else Strong(
            'no: scores were computed outside the harness, so leakage and '
            'features were not checked')
        rows.append([role, m.get('name', ''), Code(m['spec']),
                     Code(m['config_sha256'][:12]),
                     ', '.join(m.get('feature_names', [])) or '-', checked])
    doc += [('h2', 'Matchers'),
            _table(['role', 'name', 'spec', 'config sha256', 'features',
                    'checked by harness'], rows, 99)]

    aggregate, detail = [], []
    for role in roles:
        thr = [per_seed[s][role]['thresholds'] for s in seeds]
        aggregate.append(
            [role]
            + [_fmt_spread(mean_spread([t[k] for t in thr]), 4)
               for k in ('auto', 'candidate_floor')])
        detail.append([role] + [
            f'auto-match at ≥ {t["auto"]:.4f}, review above '
            f'{t["candidate_floor"]:.4f}' for t in thr])
    doc += [('h2', 'Thresholds'),
            ('p', 'Each matcher derives its thresholds on its seed\'s '
                  'validation partition, or uses fixed production ones. A '
                  'score at '
                  'or above the auto-match threshold is matched without '
                  'review; a score above the review threshold goes to a '
                  'moderator; anything else, including no score, becomes a '
                  'new facility.'),
            _table(['role', 'auto-match at or above', 'review above'],
                   aggregate, 1),
            ('details', 'Per seed: thresholds',
             [_table(['role'] + seed_cols, detail, 99)])]

    doc += [('h2', 'How to read the results'),
            _table(['measure', 'meaning'],
                   [[label, meaning]
                    for label, meaning in METRIC_TEXT.values()], 99),
            ('p', 'Each pair gets exactly one outcome, and the counts add up '
                  'to the slice size:'),
            _table(['outcome', 'meaning'],
                   [[label, meaning]
                    for label, meaning in OUTCOME_TEXT.values()], 99)]

    doc += [('h2', 'Results by slice'),
            ('p', 'Measured on each seed\'s test partition. '
             + _seeds_note(len(seeds)))]
    names = list(per_seed[seeds[0]]['candidate']['slices'])
    regions = [n for n in names if n.startswith(REGION_PREFIX)]
    for name in names:
        if name not in regions:
            doc += _slice_blocks(name, results, summary)
    if regions:
        doc += [
            ('h3', 'Regions'),
            ('p', f'The {MAIN_REGIONS} largest regions are shown to start. '
                  'Use "Choose regions" to pick others to compare side by '
                  'side; the list runs largest first.'),
            ('compare', 'Choose regions', [
                (name[len(REGION_PREFIX):], slice_label(name),
                 i < MAIN_REGIONS,
                 _slice_blocks(name, results, summary, heading=False))
                for i, name in enumerate(regions)])]
    return doc


def _slice_blocks(name: str, results: Dict[str, Any],
                  summary: Dict[str, Any],
                  heading: bool = True) -> List[Block]:
    seeds = results['seeds']
    roles = results['roles']

    def at(seed, role):
        return results['per_seed'][seed][role]['slices'][name]

    sizes = [at(s, 'candidate')['n'] for s in seeds]
    blocks: List[Block] = [('h3', slice_label(name))] if heading else []
    blocks += [
        ('p', 'Pairs per seed: '
         + _fmt_spread(mean_spread([float(n) for n in sizes]), 0) + '.')]
    if not any(sizes):
        return blocks + [('p', 'No pairs in this slice: n/a.')]

    # One row per matcher; one column per measure or outcome. Needs review
    # is followed by its split into true matches and non-matches.
    review_split = 'Review: true / non-matches'
    outcome_cols = []
    for outcome in OUTCOMES:
        outcome_cols.append(OUTCOME_TEXT[outcome][0])
        if outcome == NEEDS_REVIEW:
            outcome_cols.append(review_split)

    def outcome_cells(role, seed=None):
        cells = []
        for outcome in OUTCOMES:
            if seed is None:
                count = _fmt_spread(summary[role][name]['outcomes'][outcome],
                                    0)
                rate = _fmt(mean_spread(
                    [at(s, role)['outcome_rates'][outcome]
                     for s in seeds])['mean'])
            else:
                count = str(at(seed, role)['outcomes'][outcome])
                rate = _fmt(at(seed, role)['outcome_rates'][outcome])
            cells.append(Stack(count, rate))
            if outcome == NEEDS_REVIEW:
                if seed is None:
                    by_label = [at(s, role)['needs_review_by_label']
                                for s in seeds]
                    cells.append(' / '.join(
                        _fmt(mean_spread([float(b[k]) for b in by_label])
                             ['mean'], 0)
                        for k in ('confirmed', 'rejected')))
                else:
                    b = at(seed, role)['needs_review_by_label']
                    cells.append(f'{b["confirmed"]} / {b["rejected"]}')
        return cells

    metric_cols = [METRIC_TEXT[m][0] for m in REPORT_METRICS]
    metric_rows = [[role] + [_fmt_spread(summary[role][name]['metrics'][m])
                             for m in REPORT_METRICS]
                   for role in roles]
    outcome_rows = [[role] + outcome_cells(role) for role in roles]
    seed_metric_rows = [[role, str(s)]
                        + [_fmt(at(s, role)['metrics'][m])
                           for m in REPORT_METRICS]
                        for role in roles for s in seeds]
    seed_outcome_rows = [[role, str(s)] + outcome_cells(role, s)
                         for role in roles for s in seeds]

    return blocks + [
        _table(['matcher'] + metric_cols, metric_rows, 1),
        ('p', 'Outcomes: count of pairs, with the rate (share of the '
              'slice) below it.'),
        _table(['matcher'] + outcome_cols, outcome_rows, 1),
        ('details', f'Per seed: {slice_label(name)}', [
            ('p', 'Pairs per seed: '
             + ', '.join(f'{s}: {n}' for s, n in zip(seeds, sizes)) + '.'),
            _table(['matcher', 'seed'] + metric_cols, seed_metric_rows, 2),
            _table(['matcher', 'seed'] + outcome_cols, seed_outcome_rows,
                   2)])]

# -------------------------------------------------------------- renderers


def _md_inline(text: str) -> str:
    return str(text).replace('|', '\\|')


def _md_cell(value: Any) -> str:
    if isinstance(value, Stack):
        return f'{_md_inline(value[0])} ({_md_inline(value[1])})'
    if isinstance(value, Code):
        return f'`{value}`'
    if isinstance(value, Strong):
        return f'**{_md_inline(value)}**'
    return _md_inline(value)


def render_markdown_document(doc: List[Block]) -> str:
    return '\n'.join(_md_lines(doc))


def _md_lines(doc: List[Block]) -> List[str]:
    lines: List[str] = []
    for block in doc:
        kind = block[0]
        if kind in ('h1', 'h2', 'h3'):
            lines += ['#' * int(kind[1]) + ' ' + block[1], '']
        elif kind == 'p':
            lines += [block[1], '']
        elif kind == 'ul':
            lines += [f'- {item}' for item in block[1]] + ['']
        elif kind == 'table':
            header, rows = block[1], block[2]
            lines.append('| ' + ' | '.join(header) + ' |')
            lines.append('|' + '|'.join('---' for _ in header) + '|')
            lines += ['| ' + ' | '.join(_md_cell(c) for c in row) + ' |'
                      for row in rows]
            lines.append('')
        elif kind == 'details':
            # Markdown has no collapsed block: show the detail in place.
            lines += [f'**{block[1]}**', '']
            lines += _md_lines(block[2])
        elif kind == 'compare':
            # Nor checkboxes: every card becomes its own section.
            for _, label, _, blocks in block[2]:
                lines += [f'### {label}', '']
                lines += _md_lines(blocks)
    return lines


_CSS = """
body { font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
       color: #1f2328; margin: 2rem auto; max-width: 120rem;
       padding: 0 1.5rem; }
h1 { font-size: 1.6rem; margin-bottom: .25rem; }
h2 { font-size: 1.25rem; margin-top: 2.5rem; border-bottom: 1px solid #d0d7de;
     padding-bottom: .3rem; }
h3 { font-size: 1.05rem; margin-top: 2rem; }
table { border-collapse: collapse; margin: .75rem 0 1.25rem; }
th, td { border: 1px solid #d0d7de; padding: .3rem .6rem;
         vertical-align: top; text-align: left; }
th { background: #f6f8fa; font-weight: 600; }
tbody tr:nth-child(even) { background: #fafbfc; }
td.num { text-align: right; font-variant-numeric: tabular-nums;
         white-space: nowrap; }
code { font: 13px ui-monospace, SFMono-Regular, Menlo, monospace;
       background: #f6f8fa; padding: 0 .2rem; border-radius: 3px; }
details { margin: -.5rem 0 1.25rem; }
summary { cursor: pointer; color: #0969da; font-size: .9rem; }
details[open] summary { margin-bottom: .25rem; }
details table { font-size: .9rem; }
p, ul { max-width: 72rem; }
.sub { color: #59636e; font-size: .85em; }
.picker { position: relative; display: inline-block;
          margin: .25rem 0 1rem; }
.picker summary { list-style: none; color: #1f2328; font-size: .95rem;
                  border: 1px solid #d0d7de; border-radius: 6px;
                  background: #f6f8fa; padding: .35rem .8rem; }
.picker summary::-webkit-details-marker { display: none; }
.picker summary::after { content: " \\25BE"; }
.picker[open] summary::after { content: " \\25B4"; }
.picker-panel { position: absolute; z-index: 10; margin-top: .3rem;
                width: min(40rem, 90vw); max-height: 22rem;
                overflow-y: auto; background: #fff;
                border: 1px solid #d0d7de; border-radius: 6px;
                box-shadow: 0 8px 24px rgba(140, 149, 159, .25);
                padding: .6rem .8rem; display: grid; gap: .2rem .8rem;
                grid-template-columns: repeat(auto-fill, minmax(5rem, 1fr)); }
.picker-panel label { cursor: pointer; white-space: nowrap; }
.cards { display: grid; gap: 1rem;
         grid-template-columns: repeat(auto-fill, minmax(36rem, 1fr)); }
.card { border: 1px solid #d0d7de; border-radius: 6px;
        padding: 0 .9rem .3rem; overflow-x: auto; }
.card h4 { font-size: 1rem; margin: .7rem 0 .2rem; }
.card table { font-size: .85rem; width: 100%; }
@media print { body { margin: 0; max-width: none; } }
""".strip()


def _html_cell(value: Any) -> str:
    if isinstance(value, Stack):
        return (f'{html.escape(value[0])}<br>'
                f'<span class="sub">{html.escape(value[1])}</span>')
    text = html.escape(str(value))
    if isinstance(value, Code):
        return f'<code>{text}</code>'
    if isinstance(value, Strong):
        return f'<strong>{text}</strong>'
    return text


def render_html_document(doc: List[Block]) -> str:
    title = next((b[1] for b in doc if b[0] == 'h1'), TITLE)
    css: List[str] = [_CSS]
    body = _html_parts(doc, css)
    parts = ['<!DOCTYPE html>', '<html lang="en">', '<head>',
             '<meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, '
             'initial-scale=1">',
             f'<title>{html.escape(title)}</title>',
             '<style>\n' + '\n'.join(css) + '\n</style>', '</head>',
             '<body>']
    parts += body
    parts += ['</body>', '</html>']
    return '\n'.join(parts)


def _html_id(key: str) -> str:
    return re.sub(r'[^A-Za-z0-9_-]', '_', key)


def _html_parts(doc: List[Block], css: List[str]) -> List[str]:
    """Renders blocks; blocks that need their own CSS rules (the region
    comparison) append them to `css`, which goes in the page head."""
    parts: List[str] = []
    for block in doc:
        kind = block[0]
        if kind in ('h1', 'h2', 'h3'):
            parts.append(f'<{kind}>{html.escape(block[1])}</{kind}>')
        elif kind == 'p':
            parts.append(f'<p>{html.escape(block[1])}</p>')
        elif kind == 'ul':
            parts.append('<ul>' + ''.join(
                f'<li>{html.escape(item)}</li>' for item in block[1])
                + '</ul>')
        elif kind == 'table':
            header, rows, first_numeric = block[1], block[2], block[3]
            parts.append('<table>')
            parts.append('<thead><tr>' + ''.join(
                f'<th>{html.escape(h)}</th>' for h in header)
                + '</tr></thead>')
            parts.append('<tbody>')
            for row in rows:
                cells = []
                for i, value in enumerate(row):
                    cls = ' class="num"' if i >= first_numeric else ''
                    cells.append(f'<td{cls}>{_html_cell(value)}</td>')
                parts.append('<tr>' + ''.join(cells) + '</tr>')
            parts.append('</tbody></table>')
        elif kind == 'details':
            parts.append('<details>')
            parts.append(f'<summary>{html.escape(block[1])}</summary>')
            parts += _html_parts(block[2], css)
            parts.append('</details>')
        elif kind == 'compare':
            parts += _html_compare(block[1], block[2], css)
    return parts


def _html_compare(legend: str, items, css: List[str]) -> List[str]:
    """A dropdown of checkboxes and the cards they switch. The dropdown is
    closed until opened, so the options stay out of the way while reading.
    No script: a card hides when its box is unchecked, through :has(). A
    browser without :has() shows every card."""
    parts = ['<div class="compare">', '<details class="picker">',
             f'<summary>{html.escape(legend)}</summary>',
             '<div class="picker-panel">']
    for key, label, selected, _ in items:
        ident = _html_id(key)
        checked = ' checked' if selected else ''
        parts.append(f'<label title="{html.escape(label)}"><input '
                     f'type="checkbox" id="pick-{ident}"{checked}> '
                     f'{html.escape(key)}</label>')
        css.append(f'.compare:has(#pick-{ident}:not(:checked)) '
                   f'#card-{ident} {{ display: none; }}')
    parts += ['</div>', '</details>', '<div class="cards">']
    for key, label, _, blocks in items:
        parts.append(f'<section class="card" id="card-{_html_id(key)}">')
        parts.append(f'<h4>{html.escape(label)}</h4>')
        parts += _html_parts(blocks, css)
        parts.append('</section>')
    parts += ['</div>', '</div>']
    return parts


def render_markdown(results: Dict[str, Any], generated_at: str) -> str:
    return render_markdown_document(build_document(results, generated_at))


def render_html(results: Dict[str, Any], generated_at: str) -> str:
    return render_html_document(build_document(results, generated_at))

# ------------------------------------------------------------------ files


def run_config(results: Dict[str, Any], generated_at: str) -> Dict[str, Any]:
    """What is needed to reproduce the run: seeds, full matcher configs and
    their hashes, and the thresholds each matcher derived per seed."""
    return {
        'generated_at': generated_at,
        'seeds': results['seeds'],
        'ratios': results['ratios'],
        'facility_key_source': results['dataset']['facility_key_source'],
        'matchers': results['matchers'],
        'thresholds': {
            str(s): {role: results['per_seed'][s][role]['thresholds']
                     for role in results['roles']}
            for s in results['seeds']},
    }


def write_report(results: Dict[str, Any], out_dir: str) -> Dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    doc = build_document(results, generated_at)
    contents = {
        'report.html': render_html_document(doc),
        'report.md': render_markdown_document(doc),
        'report.json': json.dumps(_json_ready(results), indent=2,
                                  sort_keys=True),
        'config.json': json.dumps(run_config(results, generated_at),
                                  indent=2, sort_keys=True),
    }
    paths = {}
    for name, text in contents.items():
        paths[name] = os.path.join(out_dir, name)
        with open(paths[name], 'w', encoding='utf-8') as f:
            f.write(text)
            f.write('\n')
    return paths
