import io
import json
import random
import unittest

from accept_neg_check.cli import main
from tests.examples import EXAMPLES


def run(args, field=None):
    out, err = io.StringIO(), io.StringIO()
    code = main(args, out, err, (lambda path: field) if field is not None else None)
    return code, out.getvalue(), err.getvalue()


class Examples(unittest.TestCase):
    def test_sample_blocks(self):
        for name, field, offers, flags, code, expected in EXAMPLES:
            with self.subTest(name=name):
                args = ['--file', 'fixture'] + sum((['--offer', x] for x in offers), []) + flags
                self.assertEqual(run(args, field), (code, expected, ''))

    def test_validation(self):
        for args in ([], ['--header'], ['--header', 'x'], ['--header', 'x', '--file', 'x', '--offer', 'x'],
                     ['--header', '--json'], ['--header', 'x', '--offer', 'x', '--json', '--json']):
            self.assertEqual(run(args), (2, '', 'argv\n'))
        for field in ('x' * 8193, 'x\n', 'x\r', '\0', ',' * 129):
            self.assertEqual(run(['--header', field, '--offer', 'text/html']), (2, '', 'unreadable\n'))
        for offer in ('text', 'text/*', 'text/html;q=1', 'text/html;a=b/c'):
            self.assertEqual(run(['--header', 'text/html', '--offer', offer]), (2, '', 'unreadable\n'))

    def test_gates(self):
        cases = {'*/html;q=abc': 'bad-media-range', 'text/html extra': 'bad-media-range',
                 'text/html;q=abc;level': 'bad-q', 'text/html;q= 0': 'bad-parameter',
                 'text/html;q=0.5;q=abc': 'bad-q', 'text/html;q=0.5;q=0.8': 'bad-parameter',
                 'text/html;a=b/c': 'bad-parameter', 'text/html;label="é"': 'bad-parameter'}
        for field, reason in cases.items():
            with self.subTest(field=field):
                code, out, err = run(['--header', field, '--offer', 'text/html'])
                self.assertEqual((code, err), (1, ''))
                self.assertIn('entry 1 malformed ' + reason + '\n', out)

    def test_json_rejected(self):
        code, out, err = run(['--header', 'application/json; q = 0, */*', '--offer', 'text/html', '--json'])
        data = json.loads(out)
        self.assertEqual((code, err, data['status'], data['entries'][0]['reason']), (1, '', 'rejected', 'bad-parameter'))
        self.assertIsNone(data['offers'][0]['weight'])

    def test_file_handling(self):
        args = ['--file', 'fixture', '--offer', 'text/html']
        for field in ('Accept: text/html\r\n', 'accept:text/html\n'):
            self.assertEqual(run(args, field)[0], 0)
        for field in ('text/html\r', 'text/html\ntext/plain\n', 'x' * 8193):
            self.assertEqual(run(args, field), (2, '', 'unreadable\n'))
        self.assertEqual(run(args, b'\xff'), (2, '', 'unreadable\n'))

    def test_fuzz_short(self):
        rng = random.Random(9110)
        for _ in range(200):
            field = ''.join(chr(rng.randrange(128)) for _ in range(rng.randrange(40)))
            self.assertIn(run(['--header', field, '--offer', 'text/html'])[0], (0, 1, 2))

    def test_parameter_and_matching_cases(self):
        cases = [
            ('text/html ;q=0.8 ', 'text/html', 0, 'entry 1 ok text/html 0.8 none'),
            ('text/html;q="0.5"', 'text/html', 0, 'entry 1 ok text/html 0.5 none'),
            ('text/html;q=0.', 'text/html', 1, 'entry 1 ok text/html 0 none'),
            ('text/plain;format="flowed"', 'text/plain;format=flowed', 0, 'offer text/plain;format=flowed yes 1 text/plain;format=flowed'),
            ('text/html;label="a\\"b"', 'text/html;label="a\\"b"', 0, 'offer text/html;label="a\\"b" yes 1 text/html;label="a\\"b"'),
            ('text/plain;a=1;q=0.5, text/plain;b=2;q=0.5', 'text/plain;a=1;b=2', 0, 'offer text/plain;a=1;b=2 yes 0.5 text/plain;a=1'),
            ('application/json-patch+json', 'application/json', 1, 'diff substring application/json serves-refused'),
            (' , , ', 'text/html', 1, 'status unsettled-empty'),
            ('text/html;q=0.١', 'text/html', 1, 'entry 1 malformed bad-q'),
        ]
        for field, offer, expected_code, line in cases:
            with self.subTest(field=field):
                code, out, err = run(['--header', field, '--offer', offer])
                self.assertEqual((code, err), (expected_code, ''))
                self.assertIn(line + '\n', out)

    def test_argument_and_resource_limits(self):
        for flag in ('--header', '--file', '--offer', '--mode', '--empty'):
            self.assertEqual(run([flag]), (2, '', 'argv\n'))
        for flag, value in (('--header', 'x'), ('--file', 'x'), ('--mode', 'strict'), ('--empty', 'none')):
            self.assertEqual(run([flag, value, flag, value, '--offer', 'text/html']), (2, '', 'argv\n'))
        for args in (['--header', 'x', '--offer', 'text/html', '--mode', 'loose'],
                     ['--header', 'x', '--offer', 'text/html', '--empty', 'maybe'],
                     ['--header', 'x', '--offer', 'text/html', 'word'],
                     ['--nope']):
            self.assertEqual(run(args), (2, '', 'argv\n'))
        args = ['--header', 'text/html'] + ['--offer', 'text/html'] * 33
        self.assertEqual(run(args), (2, '', 'unreadable\n'))
        self.assertEqual(run(['--header', ','.join(['text/html'] * 65), '--offer', 'text/html']), (2, '', 'unreadable\n'))
        self.assertEqual(run(['--header', 'x', '--offer', 'TEXT/html', '--offer', 'text/html']), (2, '', 'unreadable\n'))
        self.assertEqual(run(['--header', 'x', '--offer', 'a/' + 'x' * 255]), (2, '', 'unreadable\n'))

    def test_open_error(self):
        def fail(path):
            raise OSError('missing')
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(['--file', 'missing', '--offer', 'text/html'], out, err, fail), 2)
        self.assertEqual((out.getvalue(), err.getvalue()), ('', 'unreadable\n'))


class ContractTests(unittest.TestCase):
    def assert_error(self, args, reason='argv', field=None):
        self.assertEqual(run(args, field), (2, '', reason + '\n'))

    def assert_lines(self, field, offer, code, *lines):
        result, out, err = run(['--header', field, '--offer', offer])
        self.assertEqual((result, err), (code, ''))
        for line in lines:
            self.assertIn(line + '\n', out)
        return out

    def example(self, name):
        _, field, offers, flags, code, expected = next(e for e in EXAMPLES if e[0] == name)
        args = ['--file', 'fixture'] + sum((['--offer', x] for x in offers), []) + flags
        self.assertEqual(run(args, field), (code, expected, ''))

    def test_file_missing(self):
        def fail(path):
            raise OSError('missing')
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(['--file', 'missing', '--offer', 'text/html'], out, err, fail), 2)
        self.assertEqual((out.getvalue(), err.getvalue()), ('', 'unreadable\n'))

    def test_bad_utf8(self):
        self.assert_error(['--file', 'x', '--offer', 'text/html'], 'unreadable', b'\xff')

    def test_second_line(self):
        for field in ('text/html\ntext/plain', 'text/html\r', 'text/html\n'):
            self.assert_error(['--header', field, '--offer', 'text/html'], 'unreadable')
        for field in ('text/html\r', 'text/html\ntext/plain\n'):
            self.assert_error(['--file', 'x', '--offer', 'text/html'], 'unreadable', field)

    def test_offer_bad_syntax(self):
        for offer in ('text', 'text/html;level', 'teKt/html'):
            self.assert_error(['--header', 'text/html', '--offer', offer], 'unreadable')
        self.assert_lines('teKt/html', 'text/html', 1, 'status rejected', 'entry 1 malformed bad-media-range')

    def test_table5_level_is_0_3(self):
        _, field, offers, flags, _, _ = next(e for e in EXAMPLES if e[0] == 'table5')
        code, out, err = run(['--header', field] + sum((['--offer', o] for o in offers), []) + flags)
        self.assertEqual((code, err), (0, ''))
        line = next(line for line in out.splitlines() if line.startswith('offer text/html;level=3 '))
        self.assertEqual(line, 'offer text/html;level=3 yes 0.3 text/*')
        self.assertNotIn('0.7', line)

    def test_json_clean_html(self):
        code, out, err = run(['--header', 'text/html;q=0, */*', '--offer', 'text/html', '--offer', 'application/json', '--json'])
        self.assertEqual((code, err), (0, ''))
        expected = '''{"empty":"none","entries":[{"index":1,"notes":[],"q":"0","range":"text/html","reason":null,"verdict":"ok"},{"index":2,"notes":[],"q":"1","range":"*/*","reason":null,"verdict":"ok"}],"mode":"strict","offers":[{"acceptable":false,"diff":{"drop-zero":"serves-refused","first-match":null,"substring":"serves-refused"},"models":{"drop-zero":true,"first-match":false,"rfc":false,"substring":true},"offer":"text/html","range":"text/html","weight":"0"},{"acceptable":true,"diff":{"drop-zero":null,"first-match":null,"substring":"refuses-accepted"},"models":{"drop-zero":true,"first-match":true,"rfc":true,"substring":false},"offer":"application/json","range":"*/*","weight":"1"}],"preferred":["application/json"],"status":"ok","tie":false}'''
        self.assertEqual(json.loads(out), json.loads(expected))

    def test_json_rejected(self):
        code, out, err = run(['--header', 'application/json; q = 0, */*', '--offer', 'application/json', '--offer', 'text/html', '--json'])
        self.assertEqual((code, err), (1, ''))
        data = json.loads(out)
        self.assertEqual((data['status'], data['preferred'], data['tie']), ('rejected', [], False))
        self.assertEqual(data['entries'][0], {'index': 1, 'verdict': 'malformed', 'reason': 'bad-parameter', 'range': None, 'q': None, 'notes': []})
        self.assertEqual((data['entries'][1]['verdict'], data['entries'][1]['range'], data['entries'][1]['q']), ('ok', '*/*', '1'))
        for offer in data['offers']:
            self.assertEqual((offer['acceptable'], offer['weight'], offer['range']), (False, None, None))

    def test_accept_prefix(self):
        expected = next(e[5] for e in EXAMPLES if e[0] == 'clean-html-refused')
        args = ['--file', 'fixture', '--offer', 'text/html', '--offer', 'application/json']
        for field in ('Accept: text/html;q=0, */*\n', 'accept:text/html;q=0, */*\n'):
            self.assertEqual(run(args, field), (0, expected, ''))

    def test_crlf_line_ending(self):
        expected = next(e[5] for e in EXAMPLES if e[0] == 'clean-html-refused')
        self.assertEqual(run(['--file', 'fixture', '--offer', 'text/html', '--offer', 'application/json'], 'text/html;q=0, */*\r\n'), (0, expected, ''))

    def test_audio_example(self):
        code, out, err = run(['--header', 'audio/*; q=0.2, audio/basic', '--offer', 'audio/basic', '--offer', 'audio/mpeg'])
        self.assertEqual((code, err), (0, ''))
        self.assertIn('offer audio/basic yes 1 audio/basic\n', out)
        self.assertIn('offer audio/mpeg yes 0.2 audio/*\n', out)

    def test_q_edge_forms(self):
        for value in ('1.000', '1.'):
            self.assert_lines('text/html;q=' + value, 'text/html', 0, 'entry 1 ok text/html 1 none')
        self.assert_lines('text/html;q=0.', 'text/html', 1, 'status ok', 'entry 1 ok text/html 0 none', 'offer text/html no 0 text/html')

    def test_comma_only_empty(self):
        out = self.assert_lines(' , , ', 'text/html', 1, 'status unsettled-empty', 'count 0 1')
        self.assertNotIn('\nentry ', out)

    def test_fuzz_short(self):
        rng = random.Random(9110)
        for _ in range(200):
            field = ''.join(chr(rng.randrange(128)) for _ in range(rng.randrange(40)))
            code, out, err = run(['--header', field, '--offer', 'text/html'])
            self.assertIn(code, (0, 1, 2))
            self.assertNotIn('Traceback', out + err)


def add_error_test(name, args, reason='argv'):
    def test(self):
        self.assert_error(args, reason)
    setattr(ContractTests, 'test_' + name, test)


base = ['--header', 'text/html', '--offer', 'text/html']
for name, args in {
    'missing_source': ['--offer', 'text/html'],
    'both_sources': base + ['--file', 'x'],
    'missing_offer': ['--header', 'text/html'],
    'unknown_flag': base + ['--nope'],
    'bad_mode': base + ['--mode', 'loose'],
    'bad_empty': base + ['--empty', 'maybe'],
    'duplicate_header': base + ['--header', 'text/html'],
    'duplicate_file': ['--file', 'x', '--file', 'x', '--offer', 'text/html'],
    'duplicate_mode': base + ['--mode', 'strict', '--mode', 'strict'],
    'duplicate_empty': base + ['--empty', 'none', '--empty', 'none'],
    'duplicate_json': base + ['--json', '--json'],
    'value_starts_with_dash': ['--header', '--json'],
    'extra_positional': base + ['word'],
}.items():
    add_error_test(name, args)
for flag in ('header', 'file', 'offer', 'mode', 'empty'):
    add_error_test(flag + '_missing_value', ['--' + flag])
for name, args in {
    'nul': ['--header', '\0', '--offer', 'text/html'],
    'too_long': ['--header', 'x' * 8193, '--offer', 'text/html'],
    'too_many_commas': ['--header', ',' * 129, '--offer', 'text/html'],
    'too_many_entries': ['--header', ','.join(['text/html'] * 65), '--offer', 'text/html'],
    'too_many_offers': ['--header', 'text/html'] + ['--offer', 'text/html'] * 33,
    'offer_too_long': ['--header', 'text/html', '--offer', 'a/' + 'x' * 255],
    'offer_wildcard': ['--header', 'text/html', '--offer', 'text/*'],
    'offer_q': ['--header', 'text/html', '--offer', 'text/html;q=1'],
    'duplicate_offer': base + ['--offer', 'TEXT/HTML'],
}.items():
    add_error_test(name, args, 'unreadable')

for index, example in enumerate(EXAMPLES):
    name = example[0]
    def sample_test(self, name=name):
        self.example(name)
    setattr(ContractTests, 'test_' + ('sample_' if index < 14 else '') + name.replace('-', '_'), sample_test)


def add_lines_test(name, cases):
    def test(self):
        for field, offer, code, lines in cases:
            with self.subTest(field=field):
                self.assert_lines(field, offer, code, *lines)
    setattr(ContractTests, 'test_' + name, test)


def bad(field, reason):
    return (field, 'text/html', 1, ('status rejected', 'entry 1 malformed ' + reason))


for name, cases in {
    'substring_inside': [('application/json-patch+json', 'application/json', 1, ('diff substring application/json serves-refused',))],
    'ows_before_q': [('text/html; q=0.8', 'text/html', 0, ('entry 1 ok text/html 0.8 none',)), ('text/html ;q=0.8 ', 'text/html', 0, ('entry 1 ok text/html 0.8 none',))],
    'htab_ows': [('text/html;\tq=0.2', 'text/html', 0, ('entry 1 ok text/html 0.2 none',))],
    'unicode_digit': [bad('text/html;q=0.١', 'bad-q')],
    'trailing_semi': [('text/html;', 'text/html', 0, ('entry 1 ok text/html 1 none',))],
    'quoted_q': [('text/html;q="0.5"', 'text/html', 0, ('entry 1 ok text/html 0.5 none',))],
    'quoted_q_bad': [bad('text/html;q="1.2"', 'bad-q')],
    'space_before_equals': [bad('text/html;q =0, */*', 'bad-parameter'), bad('text/html;q= 0', 'bad-parameter')],
    'charset_case': [('text/plain;charset=UTF-8', 'text/plain;charset=utf-8', 0, ('offer text/plain;charset=utf-8 yes 1 text/plain;charset=utf-8',))],
    'bad_media_range': [bad('*/html', 'bad-media-range')],
    'duplicate_q': [bad('text/html;q=0.5;q=0.8', 'bad-parameter')],
    'second_q_not_qvalue': [bad('text/html;q=0.5;q=abc', 'bad-q')],
    'empty_q': [bad('text/html;q=', 'bad-q')],
    'quoted_token_match': [('text/plain;format="flowed"', 'text/plain;format=flowed', 0, ('entry 1 ok text/plain;format=flowed 1 none', 'offer text/plain;format=flowed yes 1 text/plain;format=flowed'))],
    'same_rank_earlier_wins': [('text/plain;a=1;q=0.5, text/plain;b=2;q=0.5', 'text/plain;a=1;b=2', 0, ('offer text/plain;a=1;b=2 yes 0.5 text/plain;a=1',))],
    'leftover_range': [bad('text/html extra', 'bad-media-range')],
    'missing_equals': [bad('text/html;level', 'bad-parameter'), bad('text/html;q', 'bad-parameter')],
    'empty_param_name': [bad('text/html;=x', 'bad-parameter')],
    'unclosed_quote': [bad('text/html;format="flowed', 'bad-parameter')],
    'repeated_param': [bad('text/html;a=1;a=2', 'bad-parameter')],
    'nonq_empty_value': [bad('text/html;a=', 'bad-parameter'), bad('text/html;a=b/c', 'bad-parameter')],
    'gate_media_before_q': [bad('*/html;q=abc', 'bad-media-range')],
    'non_token_param_name': [bad('text/html;a/b=1', 'bad-parameter'), bad('text/html;a b=1', 'bad-parameter')],
    'param_left_to_right': [bad('text/html;q=abc;level', 'bad-q')],
    'header_no_accept_strip': [bad('Accept: text/html', 'bad-media-range')],
    'quoted_escape': [('text/html;label="a\\"b"', 'text/html;label="a\\"b"', 0, ('entry 1 ok text/html;label="a\\"b" 1 none', 'offer text/html;label="a\\"b" yes 1 text/html;label="a\\"b"'))],
    'quoted_obs_text': [bad('text/html;label="é"', 'bad-parameter')],
}.items():
    add_lines_test(name, cases)
