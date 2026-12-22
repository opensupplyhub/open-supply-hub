"""
Writes report.html, report.md, report.json and config.json from the runner's
results. report.html and report.md are the same document, built once
(`build_document`) and rendered twice.

Every slice has two sections:
- Pair predictions: each pair graded Automated Success, Human Moderated or
  Automated Mistake, plus the pair-level precision/recall measures.
- Item outcomes: one moderation outcome per item and the item-level shares.
  This section is worded in moderation terms only (ITEM_METRIC_TEXT,
  OUTCOME_TEXT). report.json and the code keep every metric under its
  standard name at both levels; MCC stays out of report.html and report.md.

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
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from facility_dedupe_evaluation.harness.metrics import (
    AUTOMATED_MISTAKE,
    AUTOMATED_SUCCESS,
    GRADES,
    HUMAN_MODERATED,
    ITEM_METRICS,
    METRICS,
    MULTIPLE,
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

GRADE_TEXT = {
    AUTOMATED_SUCCESS: (
        'Automated Success',
        'the score was right without a moderator: a true match (CONFIRMED) '
        'auto-matched, or a non-match (REJECTED) scored at or below the '
        'review threshold'),
    HUMAN_MODERATED: (
        'Human Moderated',
        'scored between the thresholds, so a moderator decides, whatever '
        'the label'),
    AUTOMATED_MISTAKE: (
        'Automated Mistake',
        'the score was the opposite of the label: a true match scored at or '
        'below the review threshold (missed), or a non-match auto-matched'),
}

# (label, how it is computed) for each pair measure the reports show; mcc has
# no entry, so it stays in report.json only.
PAIR_METRIC_TEXT = {
    'auto_precision': (
        'Auto-match precision',
        'CONFIRMED pairs auto-matched ÷ all pairs auto-matched'),
    'auto_recall': (
        'Auto-match recall',
        'CONFIRMED pairs auto-matched ÷ all CONFIRMED pairs'),
    'candidate_recall': (
        'Candidate recall',
        'Of the true-match pairs, what share did the model surface at all, '
        'either auto-matching them or sending them to a moderator: '
        'CONFIRMED pairs auto-matched or sent to review ÷ all CONFIRMED '
        'pairs'),
    'pr_auc': (
        'PR-AUC',
        'area under the precision-recall curve (average precision): how '
        'well the scores rank CONFIRMED pairs ahead of REJECTED ones, '
        'whatever the thresholds (1 is perfect; n/a for matchers that '
        'supply only decisions)'),
}
PAIR_REPORT_METRICS = tuple(m for m in METRICS if m in PAIR_METRIC_TEXT)

# Item measures, in moderation terms only.
ITEM_METRIC_TEXT = {
    'auto_precision': (
        'Correct share of auto-matched items',
        'correct matches ÷ (correct + incorrect matches)'),
    'auto_recall': (
        'Items with a true match auto-matched',
        'correct matches ÷ items with a true match'),
    'candidate_recall': (
        'Items with a true match caught',
        'items with a true match that were correctly matched, sent to '
        'review or had several candidates at or above the auto-match '
        'threshold ÷ items with a true match; every one not caught becomes '
        'a duplicate'),
}

OUTCOME_TEXT = {
    'correct_match': (
        'Correct match',
        'exactly one candidate auto-matched, and it is a true match'),
    'incorrect_match': (
        'Incorrect match',
        'exactly one candidate auto-matched, and it is a non-match'),
    MULTIPLE: (
        'Multiple above threshold',
        'two or more candidates at or above the auto-match threshold, so a '
        'moderator has to choose'),
    NEEDS_REVIEW: (
        'Needs review',
        'no candidate auto-matched, at least one sent to a moderator'),
    'correctly_new': (
        'Correctly new',
        'no candidate matched or sent to review, and none is a true match'),
    'duplicate': (
        'Duplicate',
        'no candidate matched or sent to review, but one is a true match, '
        'so a duplicate facility would be created'),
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
    """{role: {slice: {'pairs': {'metrics', 'grades'},
                       'items': {'metrics', 'outcomes'}}}}, each value a
    mean_spread across seeds."""
    seeds = results['seeds']
    per_seed = results['per_seed']
    slice_names = list(per_seed[seeds[0]]['candidate']['slices'])
    summary = {}
    for role in results['roles']:
        summary[role] = {}
        for name in slice_names:
            rows = [per_seed[s][role]['slices'][name] for s in seeds]
            pairs = [r['pairs'] for r in rows]
            items = [r['items'] for r in rows]
            summary[role][name] = {
                'pairs': {
                    'metrics': {m: mean_spread([p['metrics'][m]
                                                for p in pairs])
                                for m in METRICS},
                    'grades': {g: mean_spread([p['grades'][g]
                                               for p in pairs])
                               for g in GRADES},
                },
                'items': {
                    'metrics': {m: mean_spread([i['metrics'][m]
                                                for i in items])
                                for m in ITEM_METRICS},
                    'outcomes': {o: mean_spread([i['outcomes'][o]
                                                 for i in items])
                                 for o in OUTCOMES},
                },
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
#   ('sub', text)                        a heading inside a slice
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
            f'{n_seeds} seeds. Open "Per seed" below a section to see every '
            'seed.')


def _meaning_table(head: str, text: Dict[str, Tuple[str, str]]) -> Block:
    return _table([head, 'meaning'],
                  [[label, meaning] for label, meaning in text.values()], 99)


def build_document(results: Dict[str, Any],
                   generated_at: str) -> List[Block]:
    """The report, aggregated across seeds, with every seed's values in a
    collapsed "Per seed" block under each section."""
    seeds = results['seeds']
    roles = results['roles']
    per_seed = results['per_seed']
    data = results['dataset']
    seed_cols = [f'seed {s}' for s in seeds]
    doc: List[Block] = [('h1', TITLE), ('p', f'Generated {generated_at}.')]

    share = data['confirmed'] / data['pairs'] if data['pairs'] else 0.0
    items = [
        f'Pairs: {data["pairs"]} ({data["confirmed"]} true matches '
        f'(CONFIRMED), {data["rejected"]} non-matches (REJECTED); merge '
        f'rows: {data["merge_rows"]})',
        f'Items: {data["items"]} (each item is one record with all of its '
        'candidate facilities)',
        f'Facility key: {data["facility_key_source"]}',
        f'Item key: {data["item_key_source"]}',
        'Split ratios (train/val/test): '
        + '/'.join(str(r) for r in results['ratios'])
        + f', on {len(seeds)} seeds: ' + ', '.join(str(s) for s in seeds)
        + '. An item\'s pairs always stay in the same partition.',
        f'Regions: {len(results["regions"])} countries, each reported on '
        'its own',
        f'True-match share of pairs: {share:.1%}. The rates depend on it; '
        'if the sample was drawn to balance labels, they are not production '
        'rates.',
    ]
    sizes = [[str(s)] + [str(per_seed[s]['partition_sizes'][part])
                         for part in ('train', 'val', 'test')]
             for s in seeds]
    doc += [('h2', 'Dataset'), ('ul', items),
            ('details', 'Per seed: partition sizes (pairs)',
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
                  'score at or above the auto-match threshold is matched '
                  'without review; a score above the review threshold goes '
                  'to a moderator; anything else, including no score, '
                  'becomes a new facility.'),
            _table(['role', 'auto-match at or above', 'review above'],
                   aggregate, 1),
            ('details', 'Per seed: thresholds',
             [_table(['role'] + seed_cols, detail, 99)])]

    doc += [('h2', 'How to read the results'),
            ('p', 'Every slice has two sections. Pair predictions grade '
                  'each pair the model scored, on its own:'),
            _meaning_table('grade', GRADE_TEXT),
            _meaning_table('pair measure', PAIR_METRIC_TEXT),
            ('p', 'Item outcomes judge each item once, on all of its '
                  'candidates together, the way moderation does. Every item '
                  'gets exactly one outcome, and the counts add up to the '
                  'items in the slice. An item has a true match when any of '
                  'its candidates is CONFIRMED.'),
            _meaning_table('outcome', OUTCOME_TEXT),
            _meaning_table('item measure', ITEM_METRIC_TEXT)]

    doc += [('h2', 'Results by slice'),
            ('p', 'Measured on each seed\'s test partition. An item is in a '
                  'region by its country and in merge rows when any of its '
                  'pairs is a merge row. ' + _seeds_note(len(seeds)))]
    names = list(per_seed[seeds[0]]['candidate']['slices'])
    regions = [n for n in names if n.startswith(REGION_PREFIX)]
    for name in names:
        if name not in regions:
            doc += _slice_blocks(name, results)
    if regions:
        doc += [
            ('h3', 'Regions'),
            ('p', f'The {MAIN_REGIONS} largest regions are shown to start. '
                  'Use "Choose regions" to pick others to compare side by '
                  'side; the list runs largest first.'),
            ('compare', 'Choose regions', [
                (name[len(REGION_PREFIX):], slice_label(name),
                 i < MAIN_REGIONS,
                 _slice_blocks(name, results, heading=False))
                for i, name in enumerate(regions)])]
    return doc


# A column of a results table: (header, kind, value from one seed's result).
# kind 'count': (count, rate); 'split': (a, b); 'value': a number or None.
Column = Tuple[str, str, Callable[[Dict[str, Any]], Any]]


def _count(key: str, counts: str, rates: str) -> Callable:
    return lambda r: (r[counts][key], r[rates][key])


def _split(field: str, key: str, a: str, b: str) -> Callable:
    return lambda r: (r[field][key][a], r[field][key][b])


def _value(field: str, key: str) -> Callable:
    return lambda r: r[field][key]


def _aggregate_cell(kind: str, values: List[Any]) -> Any:
    if kind == 'count':
        return Stack(_fmt_spread(mean_spread([float(c) for c, _ in values]),
                                 0),
                     _fmt(mean_spread([r for _, r in values])['mean']))
    if kind == 'split':
        return ' / '.join(
            _fmt(mean_spread([float(v[i]) for v in values])['mean'], 0)
            for i in (0, 1))
    return _fmt_spread(mean_spread(values))


def _seed_cell(kind: str, value: Any) -> Any:
    if kind == 'count':
        return Stack(str(value[0]), _fmt(value[1]))
    if kind == 'split':
        return f'{value[0]} / {value[1]}'
    return _fmt(value)


def _results_tables(columns: List[Column], roles, seeds,
                    get: Callable[[int, str], Dict[str, Any]]):
    """(aggregate table, per-seed table): one row per matcher (per seed),
    one column per measure."""
    header = [c[0] for c in columns]
    aggregate = [[role] + [_aggregate_cell(kind, [fn(get(s, role))
                                                  for s in seeds])
                           for _, kind, fn in columns]
                 for role in roles]
    detail = [[role, str(s)] + [_seed_cell(kind, fn(get(s, role)))
                                for _, kind, fn in columns]
              for role in roles for s in seeds]
    return (_table(['matcher'] + header, aggregate, 1),
            _table(['matcher', 'seed'] + header, detail, 2))


def _grade_columns() -> List[Column]:
    columns: List[Column] = []
    for grade in GRADES:
        label = GRADE_TEXT[grade][0]
        columns.append((label, 'count', _count(grade, 'grades',
                                               'grade_rates')))
        columns.append((label.split()[-1] + ': true / non-matches', 'split',
                        _split('grades_by_label', grade, 'confirmed',
                               'rejected')))
    return columns


def _outcome_columns() -> List[Column]:
    columns: List[Column] = []
    for outcome in OUTCOMES:
        columns.append((OUTCOME_TEXT[outcome][0], 'count',
                        _count(outcome, 'outcomes', 'outcome_rates')))
        if outcome in (MULTIPLE, NEEDS_REVIEW):
            short = 'Multiple' if outcome == MULTIPLE else 'Review'
            columns.append((f'{short}: with / without true match', 'split',
                            _split('outcomes_by_true_match', outcome,
                                   'true_match', 'no_true_match')))
    return columns


def _slice_blocks(name: str, results: Dict[str, Any],
                  heading: bool = True) -> List[Block]:
    seeds = results['seeds']
    roles = results['roles']

    def getter(level):
        return lambda seed, role: \
            results['per_seed'][seed][role]['slices'][name][level]

    pairs, items = getter('pairs'), getter('items')
    pair_sizes = [pairs(s, 'candidate')['n'] for s in seeds]
    item_sizes = [items(s, 'candidate')['n'] for s in seeds]
    blocks: List[Block] = [('h3', slice_label(name))] if heading else []
    blocks += [('p', 'Per seed: '
                + _fmt_spread(mean_spread([float(n) for n in item_sizes]), 0)
                + ' items, '
                + _fmt_spread(mean_spread([float(n) for n in pair_sizes]), 0)
                + ' pairs.')]
    if not any(pair_sizes):
        return blocks + [('p', 'Nothing in this slice: n/a.')]

    label = slice_label(name)
    grades, grades_seed = _results_tables(_grade_columns(), roles, seeds,
                                          pairs)
    pair_metrics, pair_metrics_seed = _results_tables(
        [(PAIR_METRIC_TEXT[m][0], 'value', _value('metrics', m))
         for m in PAIR_REPORT_METRICS], roles, seeds, pairs)
    shares, shares_seed = _results_tables(
        [(ITEM_METRIC_TEXT[m][0], 'value', _value('metrics', m))
         for m in ITEM_METRICS], roles, seeds, items)
    outcomes, outcomes_seed = _results_tables(_outcome_columns(), roles,
                                              seeds, items)
    counts = ', '.join(f'{s}: {i} items, {p} pairs'
                       for s, i, p in zip(seeds, item_sizes, pair_sizes))
    return blocks + [
        ('sub', 'Pair predictions'),
        ('p', 'Count of pairs per grade, with the rate (share of the '
              'slice\'s pairs) below it.'),
        grades,
        pair_metrics,
        ('details', f'Per seed: pair predictions, {label}',
         [grades_seed, pair_metrics_seed]),
        ('sub', 'Item outcomes'),
        shares,
        ('p', 'Count of items per outcome, with the rate (share of the '
              'slice\'s items) below it.'),
        outcomes,
        ('details', f'Per seed: item outcomes, {label}',
         [('p', counts + '.'), shares_seed, outcomes_seed]),
    ]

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
        elif kind == 'sub':
            lines += ['#### ' + block[1], '']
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
h5 { font-size: .95rem; margin: 1.2rem 0 .2rem; color: #59636e;
     text-transform: uppercase; letter-spacing: .03em; }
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
        elif kind == 'sub':
            parts.append(f'<h5>{html.escape(block[1])}</h5>')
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
        'item_key_source': results['dataset']['item_key_source'],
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
