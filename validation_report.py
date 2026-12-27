"""Summarize a finished validation run locally. Never send mail."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median
import sys
from validate_documents import ROOT, digest, fingerprint, require, safe_queue


def report(run: Path) -> int:
    queue = safe_queue(run)
    batch = json.loads((run/'summary.json').read_text())
    browser = json.loads((run/'browser.json').read_text())
    results = batch['results']
    require(not batch['pending'] and queue.keys() == results.keys(), 'unfinished_replay')
    require(batch['fingerprint'] == browser['fingerprint'] == fingerprint(), 'stale_replay')
    require(digest((ROOT/'web/dist/index.html').read_bytes()) == browser['bundle'], 'stale_browser')
    ui = {r['edition']:r for r in browser['results']}
    require(len(browser['results']) == len(queue) and ui.keys() == queue.keys(), 'unfinished_browser')
    groups = defaultdict(list)
    counts = Counter()
    notices = []
    rows = []
    for e,rev in queue.items():
        row, check = results[e], ui[e]
        require(row['revision'] == rev and (check.get('revision') == rev or
                (row['status'] == 'failed' and check['status'] == 'blocked')), 'wrong_revision')
        issues = list(row['issues'])
        if check['status'] == 'failed':
            issues.append('browser.'+check['stage'])
        state = row['status'] if check['status'] == 'passed' else 'failed'
        counts[state] += 1
        for issue in issues:
            groups[issue].append(e)
        pages = []
        if row.get('citations',{}).get('unknown_pages'):
            raw = (run/'render'/e/'map.json').read_bytes()
            require(digest(raw)==row['map_sha256'], 'wrong_map')
            mapping = json.loads(raw)
            pages = mapping['unknownPages']
            for item in mapping.get('notices', []):
                label = {'correction': 'Certificate of Correction', 'disclaimer': 'Disclaimer',
                         'post_grant_review': 'Post-Grant Review Certificate'}[item['kind']]
                for page in range(item['page'], item.get('endPage', item['page']) + 1):
                    notices.append(f"- {e} · PDF page {page} · {label} ({item['evidence']})")
        rows.append([e,state,check['status'],row.get('pages'),row.get('sheets'),
                     row.get('citations',{}).get('ranges'),','.join(map(str,pages)),
                     row.get('prepare_ms'),row.get('map_ms'),row.get('warm_ms'),
                     row.get('elapsed_ms'),', '.join(issues),rev])
    with (run/'editions.csv').open('w',newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['edition','overall','browser','pages','sheets','mapped_ranges',
                         'unverified_pages','prepare_ms','map_ms','cached_ms','replay_ms','issues','revision'])
        writer.writerows(rows)
    lines = ['# Offline document validation', '',
             f"{len(queue)} editions · {counts['passed']} passed · {counts['review']} for review · {counts['failed']} failed",
             '', 'Review flags survive a successful browser check. Groups may overlap.', '',
             '## Diagnostic groups','']
    for issue,editions in sorted(groups.items(),key=lambda x:(-len(x[1]),x[0])):
        lines.append(f"- **{issue}** ({len(editions)}) — "+', '.join(editions))
    if notices:
        lines.extend(['', '## Appended notices', '',
                      'These pages remain outside printed citation coverage.', '', *notices])
    lines.extend(['','## Timings','', 'Local worker times in milliseconds, excluding acquisition and browser rendering.',
                  '', '| Step | Editions | Median | Maximum |','|---|---:|---:|---:|'])
    for k in ('prepare_ms','map_ms','warm_ms','elapsed_ms'):
        v=[r[k] for r in results.values() if k in r]
        if v:
            lines.append(f'| {k} | {len(v)} | {median(v):.1f} | {max(v):.1f} |')
    lines.extend(['','## Browser coverage','',
                  f"- {sum(r['status']=='passed' for r in ui.values())} passed rendering checks",
                  f"- {sum(bool(r.get('sheet')) for r in ui.values())} first drawing sheets decoded",
                  f"- {sum(bool(r.get('excerpt')) for r in ui.values())} reviewed citation excerpts matched",
                  '', 'The browser uses frozen responses. Optional drawing recognition and external services are excluded.',
                  'Matching saved outputs cannot establish the correctness of the originals.',
                  '', '[Edition breakdown](editions.csv) · [Replay results](summary.json) · [Browser results](browser.json)'])
    (run/'report.md').write_text('\n'.join(lines)+'\n')
    print(lines[2])
    return int(bool(counts['failed']))


if __name__ == '__main__':
    sys.exit(report(Path(sys.argv[1])))
