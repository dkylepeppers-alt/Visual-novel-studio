"""Offline Seedream scene request builder. No credentials, uploads or network calls."""
import argparse
import csv
import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

MODEL = 'bytedance/seedream-5.5/edit'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def fresh(record):
    expiry = datetime.fromisoformat(record['expiresAt'].replace('Z', '+00:00'))
    require(expiry.tzinfo and expiry > datetime.now(timezone.utc), 'Expired or undated record')


def prepare(frame, assets, cache):
    require(frame.get('status') != 'archived'
            and not frame.get('sync_warning'), 'Review frame status and bindings')
    prompt = frame['prompt']
    require(isinstance(prompt, str) and prompt.strip(), 'Missing prompt')
    inputs = frame['inputs']
    slots = list(range(1, len(inputs) + 1))
    require(slots and slots == [i['slot'] for i in inputs], 'Invalid slot order')
    require(sorted(set(map(int, re.findall(r'@image(\d+)', prompt)))) == slots, 'Tag mismatch')
    urls = []
    for item in inputs:
        require(not re.search(r'expression|gaze|eyeline', item['role'], re.I), 'Text-only role')
        sha = assets[item['asset']]['sha256']
        require(re.fullmatch('[0-9a-f]{64}', sha), 'Invalid SHA-256')
        require(sha in cache, 'Missing committed upload for ' + item['asset'])
        entry = cache[sha]
        fresh(entry)
        uri = entry['uri']
        require(re.fullmatch(r'spicy://f/fil_[A-Za-z0-9_-]+', uri) and uri not in urls,
                'Invalid or repeated reference')
        urls.append(uri)
    return dict(model=MODEL, input=dict(prompt=prompt, image_urls=urls,
                                        aspect_ratio='16:9', resolution='3k', output_format='png'))


def bind(body, receipt, ceiling):
    require(receipt['request_sha256'] == digest(body), 'Request changed. Re-quote.')
    quote = receipt['quote']
    fresh(quote)
    price = quote['estimatedCost']
    require(isinstance(price, str) and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', price), 'Invalid quote')
    cap = Decimal(ceiling)
    require(cap.is_finite() and Decimal(price) <= Decimal(quote.get('maxCharge', price)) <= cap,
            'Exceeds authorized maximum or inconsistent quote')
    require(isinstance(quote['quoteId'], str) and quote['quoteId'].strip(), 'Missing quote ID')
    return dict(body, quoteId=quote['quoteId'], expectedCost=price)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('manifest', 'asset_map', 'cache', 'frame'):
        parser.add_argument(field)
    parser.add_argument('--receipt')
    parser.add_argument('--ceiling')
    args = parser.parse_args()
    def read(name):
        return json.loads(Path(name).read_text(encoding='utf-8-sig'))
    frame, = [x for x in read(args.manifest) if x['id'] == args.frame]
    with open(args.asset_map, encoding='utf-8-sig', newline='') as f:
        records = list(csv.DictReader(f))
    assets = {x['id']: x for x in records}
    require(len(assets) == len(records), 'Duplicate asset IDs')
    body = prepare(frame, assets, read(args.cache))
    require(bool(args.receipt) == bool(args.ceiling), 'Supply receipt and ceiling together')
    if args.receipt:
        body = bind(body, read(args.receipt), args.ceiling)
    print(json.dumps(dict(request_sha256=digest(body), body=body), ensure_ascii=False))


if __name__ == '__main__':
    main()
