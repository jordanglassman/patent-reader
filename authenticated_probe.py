"""Disabled ODP entry point. No credentials are requested."""
import json
import time
from pathlib import Path

from xml_probe import API, CASES, associated, request


def run(output, key):
    log = output/'requests.jsonl'
    results = {}
    for case in [*CASES, 'APPXML', 'PTGRXML']:
        try:
            if case in CASES:
                associated(case, key, output)
                result = 'verified XML' if (output/f'{case}.xml').exists() else 'no XML'
            else:
                data = request(f'{API}/datasets/products/{case}', key, log)
                result = 'JSON received' if data and isinstance(json.loads(data), dict) else 'no metadata'
        except Exception as exc:
            # Suppress upstream error details that may include signed URLs.
            result = type(exc).__name__
        event = json.loads(log.read_text().splitlines()[-1]) if log.exists() else {}
        status = event.get('status', 'request error')
        print(case, status, result, flush=True)
        results[case] = [status, result]
        if status in (401, 403, 429):
            break
        time.sleep(.5)
    (output/'summary.json').write_text(json.dumps(results, indent=2))


if __name__ == '__main__':
    raise SystemExit('Live ODP access is disabled. No credentials requested.')
