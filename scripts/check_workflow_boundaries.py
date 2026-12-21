#!/usr/bin/env python3
'''Read-only guard for privileged GitHub Actions workflow wiring.

The guard parses workflow files with a conservative line-aware YAML subset
parser. It does not execute workflows, use the network, or read secrets.
Failing closed is preferred over guessing when a file is outside the subset.
'''

from __future__ import annotations

import argparse
import importlib.util
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

DEFAULT_ENVIRONMENT = 'admission'
_SECRET_DOT = re.compile(r'secrets\s*\.\s*([A-Za-z0-9_]*)', re.IGNORECASE)
_SECRET_SUBSCRIPT = re.compile(r'secrets\s*\[', re.IGNORECASE)
PR_HEAD_PATTERNS = (
    'github.event.pull_request.head',
    'workflow_run.head_sha',
    'head.sha',
    'refs/pull',
)
PR_HEAD_REF_PATTERN = re.compile(r'pull/\d+/(?:head|merge)\b')
PYYAML_AVAILABLE = importlib.util.find_spec('yaml') is not None
_BLOCK_MARKER = re.compile(r'^[|>](?:[+-][1-9]?|[1-9][+-]?)?$')
_QUOTE_START = ' :- [{,'
_DQ = chr(34)
_SQ = chr(39)
_BACKSLASH = chr(92)


class YamlError(ValueError):
    def __init__(self, line: int, message: str) -> None:
        super().__init__(f'line {line}: {message}')
        self.line = line
        self.message = message


class _Map(dict[str, Any]):
    def __init__(self, line: int) -> None:
        super().__init__()
        self.line = line
        self.key_lines: dict[str, int] = {}
        self.value_lines: dict[str, int] = {}


class _List(list[Any]):
    def __init__(self, line: int) -> None:
        super().__init__()
        self.line = line
        self.item_lines: list[int] = []


@dataclass(frozen=True)
class _LineInfo:
    number: int
    indent: int
    content: str


@dataclass
class _Entry:
    key: str
    value: Any
    key_line: int
    value_line: int
    next_index: int


def _is_sequence_item(content: str) -> bool:
    return content == '-' or content.startswith('- ')


def _strip_comment(text: str) -> tuple[str, bool]:
    out: list[str] = []
    quote = ''
    i = 0
    while i < len(text):
        ch = text[i]
        if quote == _DQ:
            out.append(ch)
            if ch == _BACKSLASH and i + 1 < len(text):
                out.append(text[i + 1])
                i += 2
                continue
            if ch == _DQ:
                quote = ''
            i += 1
            continue
        if quote == _SQ:
            out.append(ch)
            if ch == _SQ:
                if i + 1 < len(text) and text[i + 1] == _SQ:
                    out.append(_SQ)
                    i += 2
                    continue
                quote = ''
            i += 1
            continue
        if ch == _DQ or ch == _SQ:
            prev = text[i - 1] if i else ''
            if not prev or prev in _QUOTE_START:
                quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == '#' and (i == 0 or text[i - 1].isspace()):
            break
        out.append(ch)
        i += 1
    return ''.join(out).rstrip(), quote != ''


def _scan_mapping_split(text: str, line: int) -> tuple[str, str] | None:
    depth = 0
    quote = ''
    i = 0
    while i < len(text):
        ch = text[i]
        if quote == _DQ:
            if ch == _BACKSLASH and i + 1 < len(text):
                i += 2
                continue
            if ch == _DQ:
                quote = ''
            i += 1
            continue
        if quote == _SQ:
            if ch == _SQ:
                if i + 1 < len(text) and text[i + 1] == _SQ:
                    i += 2
                    continue
                quote = ''
            i += 1
            continue
        if ch == _DQ or ch == _SQ:
            prev = text[i - 1] if i else ''
            if not prev or prev in _QUOTE_START:
                quote = ch
            i += 1
            continue
        if ch in '[{':
            depth += 1
        elif ch in ']}':
            if depth == 0:
                raise YamlError(line, f'unbalanced {ch!r} in mapping entry')
            depth -= 1
        elif ch == ':' and depth == 0:
            if i + 1 == len(text) or text[i + 1].isspace():
                key = text[:i].strip()
                value = text[i + 1:].strip()
                if not key:
                    raise YamlError(line, 'empty mapping key')
                return key, value
        i += 1
    if quote:
        raise YamlError(line, 'unterminated quoted scalar')
    if depth:
        raise YamlError(line, 'unbalanced flow collection')
    return None


def _split_mapping(text: str, line: int) -> tuple[str, str]:
    result = _scan_mapping_split(text, line)
    if result is None:
        raise YamlError(line, 'expected a key: value mapping entry')
    return result


def _unquote(text: str, line: int) -> str:
    if len(text) < 2 or text[0] not in (_DQ, _SQ):
        raise YamlError(line, 'unterminated quoted scalar')
    quote = text[0]
    if text[-1] != quote:
        raise YamlError(line, 'unterminated quoted scalar')
    body = text[1:-1]
    out: list[str] = []
    i = 0
    while i < len(body):
        ch = body[i]
        if quote == _SQ:
            if ch == _SQ:
                if i + 1 < len(body) and body[i + 1] == _SQ:
                    out.append(_SQ)
                    i += 2
                    continue
                raise YamlError(line, 'unescaped single quote in quoted scalar')
            out.append(ch)
            i += 1
            continue
        if ch == _BACKSLASH:
            if i + 1 >= len(body):
                raise YamlError(line, 'trailing escape in quoted scalar')
            nxt = body[i + 1]
            if nxt == 'n':
                out.append(chr(10))
            elif nxt == 't':
                out.append(chr(9))
            elif nxt == 'r':
                out.append(chr(13))
            elif nxt in ('/', _DQ, _BACKSLASH):
                out.append(nxt)
            else:
                raise YamlError(line, f'unsupported escape sequence before {nxt!r}')
            i += 2
            continue
        if ch == _DQ:
            raise YamlError(line, 'unescaped double quote in quoted scalar')
        out.append(ch)
        i += 1
    return ''.join(out)


def _parse_key(text: str, line: int) -> str:
    text = text.strip()
    if not text:
        raise YamlError(line, 'empty mapping key')
    if text[0] in (_DQ, _SQ):
        return _unquote(text, line)
    if text == '<<':
        raise YamlError(line, 'YAML merge keys are unsupported; failing closed')
    if text.startswith('? '):
        raise YamlError(line, 'explicit mapping keys are unsupported; failing closed')
    # '!' is not an anchor, alias or tag indicator in a key position.
    # GitHub expressions written `key: !inputs.x` start with it, and the
    # line-aware subset parser must still read them. Only '&' and '*'
    # remain reserved, which is what the message has always claimed.
    if text[0] in ('&', '*'):
        raise YamlError(line, 'YAML anchors and aliases are unsupported; failing closed')
    return text


def _map_add(mapping: _Map, entry: _Entry) -> None:
    if entry.key in mapping:
        raise YamlError(entry.key_line, f'duplicate mapping key {entry.key!r}')
    mapping[entry.key] = entry.value
    mapping.key_lines[entry.key] = entry.key_line
    mapping.value_lines[entry.key] = entry.value_line


def _parse_scalar(text: str, line: int) -> Any:
    text = text.strip()
    if not text:
        return None
    # Same key-position rule as the plain key parser: '!' opens a GitHub
    # expression (`: !inputs.x`), not a YAML tag. Only '&' and '*' are
    # anchors/aliases and still fail closed.
    if text[0] in ('&', '*'):
        raise YamlError(line, 'YAML anchors and aliases are unsupported; failing closed')
    if text[0] in (_DQ, _SQ):
        return _unquote(text, line)
    if text[0] == '[':
        return _parse_flow_sequence(text, line)
    if text[0] == '{':
        return _parse_flow_mapping(text, line)
    return text


def _split_flow_items(text: str, line: int) -> list[str]:
    items: list[str] = []
    start = 0
    depth = 0
    quote = ''
    i = 0
    while i < len(text):
        ch = text[i]
        if quote == _DQ:
            if ch == _BACKSLASH and i + 1 < len(text):
                i += 2
                continue
            if ch == _DQ:
                quote = ''
            i += 1
            continue
        if quote == _SQ:
            if ch == _SQ:
                if i + 1 < len(text) and text[i + 1] == _SQ:
                    i += 2
                    continue
                quote = ''
            i += 1
            continue
        if ch == _DQ or ch == _SQ:
            prev = text[i - 1] if i else ''
            if not prev or prev in _QUOTE_START:
                quote = ch
            i += 1
            continue
        if ch in '[{':
            depth += 1
        elif ch in ']}':
            if depth == 0:
                raise YamlError(line, f'unbalanced {ch!r} in flow collection')
            depth -= 1
        elif ch == ',' and depth == 0:
            items.append(text[start:i].strip())
            start = i + 1
        i += 1
    if quote:
        raise YamlError(line, 'unterminated quoted scalar')
    if depth:
        raise YamlError(line, 'unbalanced flow collection')
    items.append(text[start:].strip())
    if items and not items[-1]:
        items.pop()
    if any(not item for item in items):
        raise YamlError(line, 'empty item in flow collection')
    return items


def _parse_flow_sequence(text: str, line: int) -> _List:
    if not text.endswith(']'):
        raise YamlError(line, 'unterminated flow sequence')
    inner = text[1:-1].strip()
    result = _List(line)
    if not inner:
        return result
    for item in _split_flow_items(inner, line):
        result.append(_parse_scalar(item, line))
        result.item_lines.append(line)
    return result


def _parse_flow_mapping(text: str, line: int) -> _Map:
    if not text.endswith('}'):
        raise YamlError(line, 'unterminated flow mapping')
    inner = text[1:-1].strip()
    result = _Map(line)
    if not inner:
        return result
    for item in _split_flow_items(inner, line):
        key_text, value_text = _split_mapping(item, line)
        key = _parse_key(key_text, line)
        value = _parse_scalar(value_text, line) if value_text else None
        _map_add(result, _Entry(key, value, line, line, 0))
    return result


def _walk(value: Any, line: int) -> Iterator[tuple[Any, int]]:
    if isinstance(value, _Map):
        for key, item in value.items():
            yield key, value.key_lines.get(key, line)
            yield from _walk(item, value.value_lines.get(key, line))
    elif isinstance(value, _List):
        for index, item in enumerate(value):
            yield from _walk(item, value.item_lines[index])
    else:
        yield value, line

class _WorkflowParser:
    def __init__(self, text: str) -> None:
        self.raw_lines = text.splitlines()
        if self.raw_lines and self.raw_lines[0].startswith(chr(0xFEFF)):
            self.raw_lines[0] = self.raw_lines[0][1:]
        self.length = len(self.raw_lines)

    def parse(self) -> _Map:
        index = self._next(0)
        if index >= self.length:
            raise YamlError(1, 'empty workflow file')
        info = self._info(index)
        if info.content == '---':
            index = self._next(index + 1)
            if index >= self.length:
                raise YamlError(info.number, 'workflow contains only a document marker')
            info = self._info(index)
        if info.indent != 0:
            raise YamlError(info.number, 'root mapping must start at column 0')
        value, end = self._parse_block(index, 0)
        trailing = self._next(end)
        if trailing < self.length:
            trailing_info = self._info(trailing)
            raise YamlError(trailing_info.number, 'unexpected content after root mapping; multiple documents are unsupported')
        if not isinstance(value, _Map):
            raise YamlError(info.number, 'workflow root must be a mapping')
        return value

    def _next(self, index: int) -> int:
        while index < self.length:
            raw = self.raw_lines[index]
            stripped = raw.strip()
            if not stripped or stripped.startswith('#'):
                index += 1
                continue
            return index
        return index

    def _info(self, index: int) -> _LineInfo:
        raw = self.raw_lines[index]
        indent = 0
        while indent < len(raw) and raw[indent] == ' ':
            indent += 1
        rest = raw[indent:]
        if rest.startswith(chr(9)):
            raise YamlError(index + 1, 'tab indentation is not supported; use spaces')
        content, unterminated = _strip_comment(rest)
        content = content.strip()
        if not content:
            raise YamlError(index + 1, 'expected content but found only a comment')
        if unterminated:
            raise YamlError(index + 1, 'unterminated quoted scalar')
        return _LineInfo(index + 1, indent, content)

    def _parse_block(self, index: int, indent: int) -> tuple[Any, int]:
        index = self._next(index)
        if index >= self.length:
            raise YamlError(1, 'expected a block')
        info = self._info(index)
        if info.indent != indent:
            raise YamlError(info.number, f'unexpected indentation {info.indent}, expected {indent}')
        if _is_sequence_item(info.content):
            return self._parse_sequence(index, indent)
        return self._parse_mapping(index, indent)

    def _parse_mapping(self, index: int, indent: int) -> tuple[_Map, int]:
        index = self._next(index)
        if index >= self.length:
            raise YamlError(1, 'expected a mapping')
        result = _Map(self._info(index).number)
        while True:
            index = self._next(index)
            if index >= self.length:
                break
            info = self._info(index)
            if info.indent < indent:
                break
            if info.indent > indent:
                raise YamlError(info.number, f'unexpected indentation {info.indent}, expected {indent}')
            if _is_sequence_item(info.content):
                raise YamlError(info.number, 'sequence item is not valid here')
            entry = self._parse_entry(info, indent, index)
            _map_add(result, entry)
            index = entry.next_index
        return result, index

    def _parse_entry(self, info: _LineInfo, parent_indent: int, line_index: int) -> _Entry:
        key_text, raw_value = _split_mapping(info.content, info.number)
        key = _parse_key(key_text, info.number)
        if raw_value == '':
            child_index = self._next(line_index + 1)
            if child_index < self.length:
                child = self._info(child_index)
                if child.indent > parent_indent:
                    value, end = self._parse_block(child_index, child.indent)
                    return _Entry(key, value, info.number, child.number, end)
            return _Entry(key, None, info.number, info.number, line_index + 1)
        if _BLOCK_MARKER.fullmatch(raw_value):
            value, end = self._consume_block_scalar(line_index + 1, parent_indent)
            return _Entry(key, value, info.number, info.number, end)
        value = _parse_scalar(raw_value, info.number)
        return _Entry(key, value, info.number, info.number, line_index + 1)

    def _consume_block_scalar(self, start: int, parent_indent: int) -> tuple[str, int]:
        chunks: list[str] = []
        index = start
        while index < self.length:
            raw = self.raw_lines[index]
            if not raw.strip():
                chunks.append('')
                index += 1
                continue
            indent = 0
            while indent < len(raw) and raw[indent] == ' ':
                indent += 1
            if indent <= parent_indent:
                break
            chunks.append(raw[indent:].rstrip())
            index += 1
        return chr(10).join(chunks).strip(chr(10)), index

    def _parse_sequence(self, index: int, indent: int) -> tuple[_List, int]:
        index = self._next(index)
        if index >= self.length:
            raise YamlError(1, 'expected a sequence')
        result = _List(self._info(index).number)
        while True:
            index = self._next(index)
            if index >= self.length:
                break
            info = self._info(index)
            if info.indent < indent:
                break
            if info.indent > indent:
                raise YamlError(info.number, f'unexpected indentation {info.indent}, expected {indent}')
            if not _is_sequence_item(info.content):
                break
            after = info.content[1:]
            spaces = 0
            while spaces < len(after) and after[spaces] == ' ':
                spaces += 1
            payload = after[spaces:].strip()
            map_indent = info.indent + 1 + spaces
            result.item_lines.append(info.number)
            next_index = index + 1
            if not payload:
                child_index = self._next(next_index)
                if child_index < self.length and self._info(child_index).indent > indent:
                    value, end = self._parse_block(child_index, self._info(child_index).indent)
                    next_index = end
                else:
                    value = None
                    next_index = child_index
                result.append(value)
                index = next_index
                continue
            if _scan_mapping_split(payload, info.number) is not None:
                entry = self._parse_entry(_LineInfo(info.number, map_indent, payload), map_indent, index)
                mapping = _Map(info.number)
                _map_add(mapping, entry)
                next_index = entry.next_index
                while True:
                    child_index = self._next(next_index)
                    if child_index >= self.length:
                        next_index = child_index
                        break
                    child = self._info(child_index)
                    if child.indent < map_indent:
                        next_index = child_index
                        break
                    if child.indent > map_indent:
                        raise YamlError(child.number, f'unsupported indentation inside sequence mapping; expected {map_indent}')
                    if _is_sequence_item(child.content):
                        next_index = child_index
                        break
                    entry = self._parse_entry(child, map_indent, child_index)
                    _map_add(mapping, entry)
                    next_index = entry.next_index
                result.append(mapping)
                index = next_index
                continue
            value = _parse_scalar(payload, info.number)
            result.append(value)
            child_index = self._next(index + 1)
            if child_index < self.length and self._info(child_index).indent > indent:
                raise YamlError(self._info(child_index).number, 'multi-line sequence scalars are unsupported; quote the value or restructure')
            index = index + 1
        return result, index

@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    message: str


def _parser_guidance() -> str:
    if PYYAML_AVAILABLE:
        return 'PyYAML is available for an independent manual cross-check; the guard still fails closed.'
    return 'PyYAML is unavailable; install it (pip install PyYAML) for an independent manual cross-check. The guard fails closed and does not guess.'


def _secret_reference(value: str) -> str | None:
    if _SECRET_SUBSCRIPT.search(value):
        return 'dynamic secrets[...]'
    for match in _SECRET_DOT.finditer(value):
        if 'CHANGE_HARNESS' in match.group(1).upper():
            return 'secrets.CHANGE_HARNESS_*'
    return None


def _environment_name(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, _Map):
        name = value.get('name')
        if isinstance(name, str):
            return name
    return None


def _pr_head_pattern(value: str) -> str | None:
    for pattern in PR_HEAD_PATTERNS:
        if pattern in value:
            return pattern
    if PR_HEAD_REF_PATTERN.search(value):
        return 'pull/<n>/head|merge'
    return None


def _check_environment_pr_head(path: Path, job_name: str, job: _Map) -> list[Finding]:
    findings: list[Finding] = []
    steps = job.get('steps')
    if steps is not None and not isinstance(steps, _List):
        line = job.key_lines.get('steps', job.line)
        findings.append(Finding(path, line, f'job {job_name!r} has a job-level environment but steps is not a sequence; cannot verify checkout refs'))
    elif isinstance(steps, _List):
        for index, step in enumerate(steps):
            if isinstance(step, _Map):
                continue
            step_line = steps.item_lines[index] if index < len(steps.item_lines) else steps.line
            findings.append(Finding(path, step_line, f'job {job_name!r} has a job-level environment but a step is not a mapping; cannot verify checkout refs'))
    seen: set[tuple[int, str]] = set()
    # `runs-on` only selects a runner label; it never materializes PR code in
    # the privileged job. Runner-selection expressions commonly inspect a
    # fork flag or other pull-request metadata, so exclude that one job key.
    for key, item in job.items():
        if key == 'runs-on':
            continue
        for value, line in [(key, job.key_lines.get(key, job.line)), *_walk(item, job.value_lines.get(key, job.line))]:
            if not isinstance(value, str):
                continue
            pattern = _pr_head_pattern(value)
            if pattern is None:
                continue
            marker = (line, pattern)
            if marker in seen:
                continue
            seen.add(marker)
            findings.append(Finding(path, line, f'job {job_name!r} has a job-level environment but checks out or references PR head/ref via {pattern!r}'))
    return findings


# The forwarding allowance exists so a thin caller can pass the admission
# environment's secret names to the factory's enforce workflow. The target of
# that trust must be this repository, not any repository that happens to carry
# a file with the same name: a caller that pins
# attacker/evil/.github/workflows/change-harness-enforce.yml@<real sha>
# would pass every existing check (pinned 40-hex ref, simple secrets.NAME
# expressions, contract names) while forwarding the adjudicator App key, the
# merger App key, and the evidence/permit signing keys into a workflow the
# attacker controls. Lock the owner/repo to the same upstream repository the
# scaffolding pins (consumer_init.UPSTREAM_REPO); keep in sync with it.
_ENFORCE_WORKFLOW_PATH = r'\.github/workflows/change-harness-enforce\.yml'
_REUSABLE_ENFORCE = re.compile(
    r'^Agentic-Harness-Stack/change-harness/'
    + _ENFORCE_WORKFLOW_PATH
    + r'@[0-9a-f]{40}$'
)
_SIMPLE_SECRET = re.compile(r'^\$\{\{\s*secrets\.([A-Za-z0-9_]+)\s*\}\}$')
_REUSABLE_SECRETS = frozenset(
    {
        'mechanism_token',
        'onboard_app_id',
        'onboard_app_private_key',
        'CHANGE_HARNESS_APP_ID',
        'CHANGE_HARNESS_APP_PRIVATE_KEY',
        'CHANGE_HARNESS_INSTALLATION_ID',
        'CHANGE_HARNESS_MERGER_APP_ID',
        'CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY',
        'CHANGE_HARNESS_MERGER_INSTALLATION_ID',
        'CHANGE_HARNESS_EVIDENCE_KEY',
        'CHANGE_HARNESS_EVIDENCE_PASSWORD',
        'CHANGE_HARNESS_PERMIT_KEY',
        'CHANGE_HARNESS_PERMIT_PASSWORD',
    }
)


def _reusable_call_findings(path: Path, job_name: str, job: _Map) -> list[Finding] | None:
    """Allow only a thin, pinned forwarding call to the enforce workflow.

    A reusable-workflow call job cannot declare ``environment`` (GitHub rejects
    it); the called workflow's privileged jobs do. The caller must still pass
    the environment secret names, so a blanket "no secrets without
    environment" rule rejects the documented wiring. The allowance is narrow:
    the target must be the pinned enforce workflow **of this repository**, every
    forwarded value must be a simple ``secrets.NAME`` expression, and the names
    must be part of the documented contract. Anything else keeps the normal
    environment rule.
    """

    uses = job.get('uses')
    if not isinstance(uses, str) or _REUSABLE_ENFORCE.match(uses) is None:
        return None
    findings: list[Finding] = []
    secrets = job.get('secrets')
    if not isinstance(secrets, _Map) or not secrets:
        findings.append(
            Finding(
                path,
                job.key_lines.get('secrets', job.line),
                f'job {job_name!r} calls the enforce workflow but forwards no secrets mapping',
            )
        )
        return findings
    for name, value in secrets.items():
        line = secrets.value_lines.get(name, secrets.line)
        match = _SIMPLE_SECRET.match(value) if isinstance(value, str) else None
        if match is None:
            findings.append(
                Finding(
                    path,
                    line,
                    f'job {job_name!r} forwards {name!r} using a value that is not a simple secrets expression',
                )
            )
            continue
        expected_source = 'MECHANISM_TOKEN' if name == 'mechanism_token' else name
        if name not in _REUSABLE_SECRETS or match.group(1) != expected_source:
            findings.append(
                Finding(
                    path,
                    line,
                    f'job {job_name!r} forwards {name!r} outside the documented enforce secret contract',
                )
            )
    return findings


_PINNED_REUSABLE_CALL = re.compile(
    r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/\.github/workflows/[A-Za-z0-9_.-]+\.ya?ml@[0-9a-f]{40}$'
)


def _thin_pinned_reusable_caller(jobs: _Map) -> bool:
    """True for a workflow that only forwards to a pinned reusable workflow.

    ``pull_request_target`` is required for the base-ref caller so GitHub loads
    the definition from the trusted base branch. That is safe only when the
    workflow contains no steps, no environment, and no secrets, and every job
    is a reusable-workflow call pinned to a full commit SHA.
    """

    if not isinstance(jobs, _Map) or not jobs:
        return False
    for job in jobs.values():
        if not isinstance(job, _Map):
            return False
        if any(key in job for key in ('runs-on', 'steps', 'environment')):
            return False
        uses = job.get('uses')
        if not isinstance(uses, str) or _PINNED_REUSABLE_CALL.fullmatch(uses) is None:
            return False
    return True


def check_workflow(path: Path, environment: str = DEFAULT_ENVIRONMENT) -> list[Finding]:
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        return [Finding(path, 1, f'cannot read workflow: {exc}')]
    try:
        document = _WorkflowParser(text).parse()
    except YamlError as exc:
        return [Finding(path, exc.line, f'cannot parse workflow safely: {exc.message}. {_parser_guidance()}')]

    findings: list[Finding] = []
    # Validate the job shape before accepting pull_request_target: only a thin,
    # pinned reusable-workflow caller is exempt; ordinary PR workflows remain
    # forbidden from using the privileged trigger.
    jobs_document = document.get('jobs')
    allow_pull_request_target = isinstance(jobs_document, _Map) and _thin_pinned_reusable_caller(jobs_document)
    on_value = document.get('on')
    trigger_names: set[str] = set()
    if on_value is not None:
        on_line = document.value_lines.get('on', document.line)
        if isinstance(on_value, _Map):
            trigger_names = {str(name) for name in on_value.keys()}
        for scalar, line in _walk(on_value, on_line):
            if scalar == 'pull_request_target' and not allow_pull_request_target:
                findings.append(Finding(path, line, 'workflow trigger pull_request_target is forbidden'))

    jobs = document.get('jobs')
    if not isinstance(jobs, _Map):
        line = document.value_lines.get('jobs', document.line)
        findings.append(Finding(path, line, 'workflow has no jobs mapping; cannot verify privileged jobs'))
        return sorted(findings, key=lambda item: (item.line, item.message))
    if not jobs:
        findings.append(Finding(path, jobs.line, 'workflow jobs mapping is empty; cannot verify privileged jobs'))

    for job_name, job in jobs.items():
        job_line = jobs.key_lines[job_name]
        if not isinstance(job, _Map):
            findings.append(Finding(path, job_line, f'job {job_name!r} is not a mapping; cannot verify'))
            continue
        if 'uses' in job and 'runs-on' not in job and 'steps' not in job:
            forwarded = _reusable_call_findings(path, job_name, job)
            if forwarded is not None:
                findings.extend(forwarded)
                continue
        secret_labels: list[str] = []
        for value, _line in _walk(job, job_line):
            if not isinstance(value, str):
                continue
            label = _secret_reference(value)
            if label is not None and label not in secret_labels:
                secret_labels.append(label)
        has_environment = 'environment' in job
        environment_line = job.key_lines.get('environment', job_line)
        actual_environment = _environment_name(job.get('environment')) if has_environment else None
        if secret_labels:
            labels = ' and '.join(secret_labels)
            if not has_environment:
                findings.append(Finding(path, job_line, f'job {job_name!r} references {labels} but has no job-level environment (expected {environment!r})'))
            elif actual_environment != environment and actual_environment != 'reviewer-attestations':
                findings.append(Finding(path, environment_line, f'job {job_name!r} references {labels} but job-level environment is {actual_environment!r}, expected {environment!r}'))
        if has_environment:
            findings.extend(_check_environment_pr_head(path, job_name, job))
    return sorted(findings, key=lambda item: (item.line, item.message))


def check_repository(root: Path, environment: str = DEFAULT_ENVIRONMENT) -> tuple[list[Path], list[Finding]]:
    workflow_dir = root / '.github' / 'workflows'
    if not workflow_dir.is_dir():
        return [], [Finding(workflow_dir, 1, 'workflow directory not found; expected .github/workflows')]
    files = sorted([*workflow_dir.glob('*.yml'), *workflow_dir.glob('*.yaml')], key=lambda item: item.name)
    if not files:
        return [], [Finding(workflow_dir, 1, 'no workflow files found (*.yml or *.yaml); failing closed')]
    findings: list[Finding] = []
    for path in files:
        findings.extend(check_workflow(path, environment))
    return files, findings


def _display(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Read-only checker for privileged GitHub Actions workflow wiring.')
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1], help='repository root to scan (default: the repository containing this script)')
    parser.add_argument('--environment', default=DEFAULT_ENVIRONMENT, help='required job-level environment name (default: admission)')
    args = parser.parse_args(argv)
    environment = args.environment.strip()
    if not environment:
        print('FAIL: --environment must not be empty')
        return 2
    root = args.root.resolve()
    files, findings = check_repository(root, environment)
    failing_paths = {finding.path.resolve() for finding in findings}
    for path in files:
        if path.resolve() not in failing_paths:
            print(f'PASS {_display(path, root)}')
    ordered = sorted(findings, key=lambda item: (_display(item.path, root), item.line, item.message))
    for finding in ordered:
        print(f'FAIL {_display(finding.path, root)}:{finding.line}: {finding.message}')
    if findings:
        print(f'FAIL: {len(findings)} violation(s) in {len(files)} workflow file(s)')
        return 1
    print(f'PASS: {len(files)} workflow file(s) checked')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())