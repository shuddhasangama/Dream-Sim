"""Local PowerShell runner for the two Profile Lookup checks. No app writes."""
import argparse
import json
from pathlib import Path
import sys

# Also support running the standalone script from inside tools/gridlines.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.gridlines.local import RESULTS, hidden, local_path
from gridlines import Client, Config, OPERATIONS
from gridlines.client import BASE, LIMIT, summarize

COMMANDS = {'footprint': 'digital_footprint', 'name-match': 'name_match'}
EXAMPLES = {'digital_footprint': {'mobile_number': '9000000000'},
            'name_match': {'string_1': 'Sample Person', 'string_2': 'Sample P'}}


def inputs(operation):
    if operation == 'name_match':
        return {'string_1': hidden('First name to compare (hidden): '),
                'string_2': hidden('Second name to compare (hidden): ')}
    return {'mobile_number': hidden('Indian mobile number (hidden): '),
            'email': hidden('Optional email, Enter to skip (hidden): '),
            'name': hidden('Optional name, Enter to skip (hidden): ')}


def save_response(evidence):
    target = RESULTS / ('profile-' + evidence['receipt_id'] + '.json')
    local_path(RESULTS, target)
    RESULTS.mkdir(mode=0o700, parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8') as output:
        json.dump(evidence, output, ensure_ascii=False, indent=2)
    print('Private response saved:', target)


def inspect(file):
    with file.open('rb') as source:
        raw = source.read(5 * LIMIT + 1)
    if len(raw) > 5 * LIMIT:
        raise ValueError('File too large.')
    doc = json.loads(raw)
    if not isinstance(doc, dict):
        raise ValueError('Expected a JSON object.')
    if 'provider_response' in doc:
        response = doc['provider_response']
        if not isinstance(response, dict) or doc.get('operation') not in OPERATIONS:
            raise ValueError('Invalid profile receipt.')
        return summarize(doc['operation'], response.get('http_status'), response.get('json'))
    for operation, adapter in OPERATIONS.items():
        if doc.get('path') == adapter.PATH:
            return summarize(operation, doc.get('status'), doc)
    raise ValueError('Unrecognised Gridlines sample. Use one of the two Profile Lookup files.')


def show(result):
    print(json.dumps(result, indent=2))
    return result['outcome'] in ('comparison_received', 'footprint_received')


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    for name in (*COMMANDS, 'both'):
        help_text = 'GL10038 then GL10046' if name == 'both' else OPERATIONS[COMMANDS[name]].CODE
        sub = subs.add_parser(name, help=help_text)
        sub.add_argument('--send', action='store_true', help='Send one POST per selected API')
        sub.add_argument('--save-response', action='store_true', help='Save sensitive response JSON locally')
    subs.add_parser('inspect', help='Read a local receipt or sample offline').add_argument('file', type=Path)
    args = parser.parse_args(argv)
    if args.command == 'inspect':
        print('Offline inspection only. This does not verify an API credential or a person.')
        return 0 if show(inspect(args.file)) else 2

    if args.save_response and not args.send:
        parser.error('--save-response requires --send')
    both = args.command == 'both'
    operations = ('digital_footprint', 'name_match') if both else (COMMANDS[args.command],)
    for op in operations:
        adapter = OPERATIONS[op]
        print(adapter.CODE, 'POST', BASE + adapter.PATH)
        if not args.send:
            fields = sorted([*adapter.payload(EXAMPLES[op]), 'consent'])
            print('Offline preview. Required fields:', ', '.join(fields))
    if not args.send:
        print('Nothing sent or saved. Add --send to test.')
        return 0

    print('Use only the Gridlines TEST credential. The host also accepts production keys.')
    print(f'{len(operations)} request(s) may use credits. No automatic retries.')
    print('Inputs are hidden. Use only your own or explicitly consented test data.')
    if args.save_response:
        local_path(RESULTS, RESULTS / 'profile.json')
        print('Each private response will be stored as plaintext JSON in the local results folder.')
    else:
        print('Summary only. Full responses will not be saved.')
    # Validate every input before spending any credits. Never reuse a name from another check.
    requests = {}
    for op in operations:
        print(OPERATIONS[op].CODE, op.replace('_', ' ').title())
        values = inputs(op)
        OPERATIONS[op].payload(values)
        requests[op] = values
    confirmation = 'BOTH' if both else OPERATIONS[operations[0]].CODE
    prompt = 'Confirm informed consent for ' + ('both checks' if both else 'this check')
    if input(prompt + ' and send by typing ' + confirmation + ': ').strip() != confirmation:
        print('Cancelled. No request sent.')
        return 1
    client = Client(Config(hidden('Gridlines test API key (hidden): ')))
    failed = []
    for op, values in requests.items():
        print('Running', OPERATIONS[op].CODE, flush=True)
        try:
            result = client.execute(op, values, consent_confirmed=True,
                                    evidence_sink=save_response if args.save_response else None)
        except RuntimeError as exc:
            print(str(exc))
            failed.append(OPERATIONS[op].CODE)
            continue
        if not show(result):
            failed.append(OPERATIONS[op].CODE)
    if failed:
        print('Review before retrying:', ', '.join(failed))
        print('Check Gridlines logs first. Do not repeat successful requests.')
        return 2
    print(f'Responses received for {len(operations)} of {len(operations)} checks.')
    return 0


def main(argv=None):
    try:
        sys.exit(run(argv))
    except (KeyboardInterrupt, EOFError):
        sys.exit('Stopped. If you had submitted, check Gridlines before repeating.')
    except (ValueError, RuntimeError) as exc:
        sys.exit(str(exc))
    except (OSError, RecursionError):
        sys.exit('Could not read the local file or console.')


if __name__ == '__main__':
    main()
