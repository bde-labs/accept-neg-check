# accept-neg-check

Show which Accept range sets each offer weight, and where other readers disagree.

![Checks](https://github.com/bde-labs/accept-neg-check/actions/workflows/checks.yml/badge.svg) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen) ![MIT](https://img.shields.io/badge/license-MIT-blue)

## Quickstart

Run directly with `uvx --from git+https://github.com/bde-labs/accept-neg-check accept-neg-check`, or install with `pipx install git+https://github.com/bde-labs/accept-neg-check`. From a checkout, use `python3 -B -m accept_neg_check`.

```sh
python3 -B -m accept_neg_check --file samples/clean-html-refused.txt --offer text/html --offer application/json
```

```text
status ok
mode strict
empty none
count 2 2
entry 1 ok text/html 0 none
entry 2 ok */* 1 none
offer text/html no 0 text/html
offer application/json yes 1 */*
preferred application/json
tie no
model rfc text/html no
model first-match text/html no
model drop-zero text/html yes
model substring text/html yes
model rfc application/json yes
model first-match application/json yes
model drop-zero application/json yes
model substring application/json no
diff first-match none
diff drop-zero text/html serves-refused
diff substring text/html serves-refused
diff substring application/json refuses-accepted
```

## What it checks

The tool's match rule chooses the most specific matching range, then the range with the most matching parameters, then the lowest weight and earliest entry. Weight 0 means not acceptable. It compares the result with first-match, drop-zero, and substring readers. Use `--json` for JSON output and `--mode lenient` to ignore malformed entries when matching.

In the RFC example, `text/html;level=3` has weight 0.3 because erratum 7138 corrected the published 0.7. `--empty none` is the default because RFC 9110 defines no empty-Accept rule; use `--empty any` to explore the alternative.

## Scope and non-goals

This tool reads one saved field and concrete offers without network access. It does not negotiate other Accept fields, fetch content, handle caches, or build response bodies. The readers are small models, not implementations of other libraries.

## Contributing

Issues, fixtures, and pull requests are welcome. Run `bash check` before submitting changes.

Report bugs and request features at https://github.com/bde-labs/accept-neg-check/issues. Ask questions and share ideas at https://github.com/bde-labs/accept-neg-check/discussions.
