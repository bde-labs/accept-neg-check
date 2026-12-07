"""Command line interface for inspecting one Accept field."""
import json
import re
import sys

TOKEN = r"[A-Za-z0-9!#$%&'*+.^_`|~-]+"
TOKEN_RE = re.compile(TOKEN + r"\Z")
MEDIA_RE = re.compile(r"(" + TOKEN + r")/(" + TOKEN + r")\Z")
Q_RE = re.compile(r"(?:0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)\Z")
READERS = ("first-match", "drop-zero", "substring")


def split_quoted(text, separator):
    parts = []
    start = 0
    quoted = False
    escaped = False
    for i, char in enumerate(text):
        if escaped:
            escaped = False
        elif quoted and char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif char == separator and not quoted:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def decode_value(value):
    if not value.startswith('"'):
        if '"' in value:
            raise ValueError("bad-parameter")
        return value, False
    result = []
    i = 1
    while i < len(value):
        char = value[i]
        if char == '"':
            if i != len(value) - 1:
                raise ValueError("bad-parameter")
            return ''.join(result), True
        if char == "\\":
            i += 1
            if i == len(value) or not (value[i] in "\t " or 33 <= ord(value[i]) <= 126):
                raise ValueError("bad-parameter")
            result.append(value[i])
        elif char in "\t " or char == '!' or 35 <= ord(char) <= 91 or 93 <= ord(char) <= 126:
            result.append(char)
        else:
            raise ValueError("bad-parameter")
        i += 1
    raise ValueError("bad-parameter")


def canonical(media, params):
    result = media
    for name, value in sorted(params.items()):
        if not TOKEN_RE.fullmatch(value):
            value = '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
        result += ';' + name + '=' + value
    return result


def parse(text, offer=False):
    slots = split_quoted(text, ';')
    media = slots[0].strip(' \t')
    match = MEDIA_RE.fullmatch(media)
    if not match or (match.group(1) == '*' and match.group(2) != '*'):
        raise ValueError('bad-media-range')
    media = media.lower()
    typ, sub = (part.lower() for part in match.groups())
    if offer and ('*' in (typ, sub)):
        raise ValueError('bad-media-range')
    params = {}
    weight = 1000
    seen_q = False
    note = False
    for slot in slots[1:]:
        slot = slot.strip(' \t')
        if not slot:
            continue
        if '=' not in slot:
            raise ValueError('bad-parameter')
        name, value = slot.split('=', 1)
        if not TOKEN_RE.fullmatch(name) or (value and value[0] in ' \t'):
            raise ValueError('bad-parameter')
        name = name.lower()
        decoded, quoted = decode_value(value)
        if name == 'q':
            if not Q_RE.fullmatch(decoded):
                raise ValueError('bad-q')
            if seen_q or offer:
                raise ValueError('bad-parameter')
            seen_q = True
            whole, _, fraction = decoded.partition('.')
            weight = int(whole) * 1000 + int((fraction + '000')[:3])
        else:
            if name in params or (not quoted and not TOKEN_RE.fullmatch(decoded)):
                raise ValueError('bad-parameter')
            if seen_q:
                note = True
            params[name] = decoded.lower() if name == 'charset' else decoded
    return {'type': typ, 'sub': sub, 'params': params, 'weight': weight,
            'canonical': canonical(media, params), 'note': note}


def qtext(value):
    if value == 1000:
        return '1'
    if value == 0:
        return '0'
    return ('0.%03d' % value).rstrip('0')


def matches(entry, offer):
    return ((entry['type'] == '*' or entry['type'] == offer['type']) and
            (entry['sub'] == '*' or entry['sub'] == offer['sub']) and
            all(offer['params'].get(k) == v for k, v in entry['params'].items()))


def report(field, offers, mode, empty):
    pieces = [s.strip(' \t') for s in split_quoted(field, ',') if s.strip(' \t')]
    if len(pieces) > 64:
        raise ValueError('unreadable')
    entries, valid = [], []
    for index, piece in enumerate(pieces, 1):
        try:
            parsed = parse(piece)
            parsed['index'] = index
            valid.append(parsed)
            entries.append({'index': index, 'verdict': 'ok', 'reason': None,
                            'range': parsed['canonical'], 'q': qtext(parsed['weight']),
                            'notes': ['q-not-last'] if parsed['note'] else []})
        except ValueError as error:
            entries.append({'index': index, 'verdict': 'malformed', 'reason': str(error),
                            'range': None, 'q': None, 'notes': []})
    malformed = len(valid) != len(entries)
    status = 'unsettled-empty' if not entries else ('rejected' if malformed and mode == 'strict' else 'ok')
    results = []
    for offer in offers:
        matching = [e for e in valid if matches(e, offer)]
        def rank(e):
            cls = 1 if e['type'] == '*' else 2 if e['sub'] == '*' else 3
            return (cls, len(e['params']), -e['weight'], -e['index'])
        winner = max(matching, key=rank) if matching and status != 'rejected' else None
        weight = winner['weight'] if winner else None
        selected = winner['canonical'] if winner else None
        if not entries and empty == 'any':
            weight, selected = 1000, '*/*'
        acceptable = weight is not None and weight > 0
        first = bool(matching and matching[0]['weight'] > 0)
        drop = any(e['weight'] > 0 for e in matching)
        substring = (offer['type'] + '/' + offer['sub']) in field.translate(
            str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'))
        models = {'rfc': acceptable, 'first-match': first, 'drop-zero': drop, 'substring': substring}
        diffs = {name: (None if models[name] == acceptable else
                         'serves-refused' if models[name] else 'refuses-accepted') for name in READERS}
        results.append({'offer': offer['canonical'], 'acceptable': acceptable,
                        'weight': qtext(weight) if weight is not None else None,
                        'range': selected, 'models': models, 'diff': diffs, '_weight': weight})
    best = max((o['_weight'] for o in results if o['acceptable']), default=None)
    preferred = sorted(o['offer'] for o in results if o['acceptable'] and o['_weight'] == best)
    for o in results:
        del o['_weight']
    return {'status': status, 'mode': mode, 'empty': empty, 'entries': entries,
            'offers': results, 'preferred': preferred, 'tie': len(preferred) > 1}


def text_report(data):
    lines = ['status ' + data['status'], 'mode ' + data['mode'], 'empty ' + data['empty'],
             'count %d %d' % (len(data['entries']), len(data['offers']))]
    for entry in data['entries']:
        if entry['verdict'] == 'ok':
            lines.append('entry %d ok %s %s %s' % (entry['index'], entry['range'], entry['q'],
                         ','.join(entry['notes']) or 'none'))
        else:
            lines.append('entry %d malformed %s' % (entry['index'], entry['reason']))
    for offer in data['offers']:
        lines.append('offer %s %s %s %s' % (offer['offer'], 'yes' if offer['acceptable'] else 'no',
                     offer['weight'] or 'none', offer['range'] or 'none'))
    lines.append('preferred ' + (' '.join(data['preferred']) or 'none'))
    lines.append('tie ' + ('yes' if data['tie'] else 'no'))
    for offer in data['offers']:
        for reader in ('rfc',) + READERS:
            lines.append('model %s %s %s' % (reader, offer['offer'], 'yes' if offer['models'][reader] else 'no'))
    for reader in READERS:
        diffs = [o for o in data['offers'] if o['diff'][reader]]
        if not diffs:
            lines.append('diff %s none' % reader)
        for offer in diffs:
            lines.append('diff %s %s %s' % (reader, offer['offer'], offer['diff'][reader]))
    return '\n'.join(lines) + '\n'


def default_opener(path):
    with open(path, 'rb') as source:
        return source.read(8193)


def main(argv=None, stdout=None, stderr=None, opener=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    opener = default_opener if opener is None else opener
    flags, offers = {}, []
    try:
        i = 0
        while i < len(argv):
            flag = argv[i]
            if flag not in ('--header', '--file', '--offer', '--mode', '--empty', '--json') or (flag != '--offer' and flag in flags):
                raise ValueError('argv')
            if flag == '--json':
                flags[flag] = True
                i += 1
                continue
            if i + 1 == len(argv) or argv[i + 1].startswith('--'):
                raise ValueError('argv')
            if flag == '--offer':
                offers.append(argv[i + 1])
            else:
                flags[flag] = argv[i + 1]
            i += 2
        if ('--header' in flags) == ('--file' in flags) or not offers or flags.get('--mode', 'strict') not in ('strict', 'lenient') or flags.get('--empty', 'none') not in ('any', 'none'):
            raise ValueError('argv')
        field = flags.get('--header') if '--header' in flags else opener(flags['--file'])
        if isinstance(field, bytes):
            if len(field) > 8192:
                raise ValueError('unreadable')
            field = field.decode('utf-8')
        if len(field.encode('utf-8')) > 8192:
            raise ValueError('unreadable')
        if '--file' in flags:
            if field.endswith('\r\n'):
                field = field[:-2]
            elif field.endswith('\n'):
                field = field[:-1]
            if field[:7].lower() == 'accept:':
                field = field[7:].lstrip(' \t')
        if len(field.encode('utf-8')) > 8192 or any(c in field for c in '\0\r\n') or field.count(',') > 128 or len(offers) > 32:
            raise ValueError('unreadable')
        parsed_offers = []
        for offer in offers:
            if len(offer.encode('utf-8')) > 256:
                raise ValueError('unreadable')
            try:
                parsed = parse(offer, True)
            except ValueError:
                raise ValueError('unreadable')
            if any(c in offer for c in '\0\r\n') or any(o['canonical'] == parsed['canonical'] for o in parsed_offers):
                raise ValueError('unreadable')
            parsed_offers.append(parsed)
        data = report(field, parsed_offers, flags.get('--mode', 'strict'), flags.get('--empty', 'none'))
        stdout.write((json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=True) + '\n') if '--json' in flags else text_report(data))
        return 0 if data['status'] != 'rejected' and any(o['acceptable'] for o in data['offers']) and all(e['verdict'] == 'ok' for e in data['entries']) else 1
    except (OSError, UnicodeError, RecursionError):
        stderr.write('unreadable\n')
        return 2
    except ValueError as error:
        stderr.write(('argv' if str(error) == 'argv' else 'unreadable') + '\n')
        return 2
