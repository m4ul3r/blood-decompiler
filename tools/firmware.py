#!/usr/bin/env python3
"""Measure reachable MC68000 disassembly, not semantics. The ROM is never executed.

Counts decoded PCs, their union of mapped bytes and decoded function entries.
Transfers are branches, jumps and calls, not returns or implicit fallthrough.
Resolution requires a direct target or an exhaustive set of indirect targets,
all at exact decoded PCs. Candidate edges alone are not proof of resolution.
--base checks individual PCs and edges, so gains cannot cancel losses.
--stack assumes all live stack bytes lie in [LOW,HIGH). It never changes
strict resolution, the baseline invocation or the regression gate.
--a5 declares the incoming A5 and coherent A5 RAM at marked writes.
These calls also need --stack and are scored separately.
--word declares a range and stride for reads of one RAM word. Additional
resolutions under these contracts never count toward the stack or A5 scores.
--byte declares the value of each 8-bit read at a bus address. It does
not constrain wider reads, writes, or scores under earlier contracts.
Frame guards describe conditional save/reload paths, not an assumed contract.
Table selector origins identify sources, not bounds on the selector.
--capstone checks lengths and mnemonic names at attempted PCs, not operands.
--ghidra [CAPTURE] independently analyzes the same maps and roots. With a path,
reuse that capture or create it once with PyGhidra and GHIDRA_INSTALL_DIR.
Ghidra's standard processor module uses the MC68020, not an exact 68000 model.
--functions takes a complete reviewed set, never supplied to the disassembler.
Numbers are decimal or 0x-prefixed. Exit: 0 pass, 1 regression or no decoded
instructions, 2 unusable input, tool failure or malformed disassembly.
"""
import argparse
from bisect import bisect_right
from collections import defaultdict, namedtuple
import hashlib
from itertools import chain
import json
from pathlib import Path
import re
import subprocess
import sys


TRANSFERS = ('branch', 'jump', 'call')
FLOWS = TRANSFERS + ('next', 'return', 'trap', 'stop', 'bad')
MAX_SIZE = 10  # MOVE.L with two absolute long addresses
Site = namedtuple('Site', 'size entry flow target mnemonic candidates complete tables conditional barriers '
                          'stack_exclusions a5_guard frame_guard word_guard stack_replay ram_replay')
StackReplay = namedtuple('StackReplay', 'entry depth steps crossings bounds nested')
RamReplay = namedtuple('RamReplay', StackReplay._fields + ('base', 'writes', 'reads', 'visits', 'polls', 'fixed', 'joint',
                                                           'word_reads'))
Poll = namedtuple('Poll', 'pc branch address size zero')
StackCrossing = namedtuple('StackCrossing', 'call callee depth outputs')
A5Guard = namedtuple('A5Guard', 'writes fixed ram')
A5Write = namedtuple('A5Write', 'call offset size base assumed')
FrameGuard = namedtuple('FrameGuard', 'crossings stream definition stop without_bytes')
ReplayStop = namedtuple('ReplayStop', 'pc reason calls polls need following')
NextStop = namedtuple('NextStop', 'pc reason calls offsets checked need')
TrialFinish = namedtuple('TrialFinish', 'steps reached offsets checked')
WordBound = namedtuple('WordBound', 'address maximum stride')
WordRead = namedtuple('WordRead', 'pc address maximum stride')
WordGuard = namedtuple('WordGuard', 'reads exclusions')
ByteValue = namedtuple('ByteValue', 'address value')
ByteRead = namedtuple('ByteRead', 'pc address value')
Table = namedtuple('Table', 'address width targets state_word selector_origins selector_writes transitions')


def number(s):
    if not re.fullmatch(r'(?:0[xX][0-9a-fA-F]+|[0-9]+)', s):
        raise ValueError(f'expected decimal or hex number: {s!r}')
    return int(s, 16 if s.lower().startswith('0x') else 10)


class Image:
    def __init__(self, data, args):
        self.data = data
        maps = [tuple(map(number, m.split(':'))) for m in args.map]
        if any(len(m) != 3 for m in maps):
            raise ValueError('expected --map OFFSET:ADDR:SIZE')
        if not maps:
            maps = [(0, number(args.base_address or '0'), len(data))]
        self.maps = sorted(maps, key=lambda m: m[1])
        end = 0
        for offset, addr, size in self.maps:
            if not size or offset + size > len(data) or addr < end or addr % 2 or addr + size > 2**32:
                raise ValueError(f'invalid or overlapping mapping {offset:#x}:{addr:#x}:{size:#x}')
            end = addr + size
        self.starts = [addr for _, addr, _ in self.maps]
        entries = sorted(set(map(number, args.entry)))
        self.roots = set(entries)
        self.table = None
        self.initial_sp = None
        vectors = None
        if args.vectors is not None:
            addr, *counts = map(number, args.vectors.split(':'))
            count = counts[0] if counts else 256
            if len(counts) > 1 or addr % 2 or not 2 <= count <= 256 or self.available(addr) < count * 4:
                raise ValueError('expected a mapped vector table ADDR[:COUNT], count 2..256')
            vectors = dict(address=hex(addr), count=count)
            self.table = (addr, addr + count * 4)
            offset, base, _ = self.maps[bisect_right(self.starts, addr) - 1]
            start = offset + addr - base
            self.initial_sp = int.from_bytes(data[start:start + 4], 'big')
            for slot in range(1, count):
                pos = start + 4 * slot
                pc = int.from_bytes(data[pos:pos + 4], 'big')
                if slot == 1:
                    self.check_entry(pc)
                elif not pc or pc % 2 or not self.available(pc):
                    continue
                self.roots.add(pc)
        elif not entries:
            entries = [self.starts[0]]
            self.roots.add(self.starts[0])
        for addr in entries:
            self.check_entry(addr)
        self.layout = dict(sha256=hashlib.sha256(data).hexdigest(), size=len(data), arch='m68k',
                           maps=[dict(offset=o, address=hex(a), size=n) for o, a, n in self.maps],
                           entries=list(map(hex, entries)), vectors=vectors, roots=list(map(hex, sorted(self.roots))))

    def available(self, pc):
        i = bisect_right(self.starts, pc) - 1
        if i < 0:
            return 0
        _, addr, size = self.maps[i]
        end = addr + size
        if self.table:
            start, limit = self.table
            if start <= pc < limit:
                return 0
            if pc < start:
                end = min(end, start)
        return max(0, end - pc)

    def check_entry(self, pc):
        if pc % 2 or not self.available(pc):
            raise ValueError(f'odd or unmapped function address: {pc:#x}')

    def code(self, pc):
        offset, addr, _ = self.maps[bisect_right(self.starts, pc) - 1]
        at = offset + pc - addr
        return self.data[at:at + min(MAX_SIZE, self.available(pc))]


def last_alias_end(start, end, high):
    """End of the last 24-bit bus alias of [start,end) starting below HIGH.

    This copy ends latest, so any alias overlaps [LOW,HIGH) iff this end
    exceeds LOW. This also covers wrapped or full-bus intervals.
    """
    period = 1 << 24
    return end + ((high - 1 - start) // period) * period


def stack_bounds(spec, image):
    if spec is None:
        return None
    parts = spec.split(':')
    if len(parts) != 2:
        raise ValueError('expected --stack LOW:HIGH')
    low, high = map(number, parts)
    if low % 2 or high % 2 or high - low < 4 or high > 2**32:
        raise ValueError('expected even --stack bounds, at least 4 bytes, within the 32-bit address space')
    if any(last_alias_end(addr, addr + size, high) > low for _, addr, size in image.maps):
        raise ValueError('--stack must not overlap mapped ROM')
    # SP itself need not be a live byte: an empty descending stack can start at HIGH.
    sp = image.initial_sp
    if sp and sp % 2 == 0 and not low <= sp <= high:
        raise ValueError(f'initial vector SP {sp:#x} outside --stack bounds')
    return low, high


def stack_disjoint(stack, exclusions):
    low, high = stack
    return all(last_alias_end(start, end, high) <= low for start, end in exclusions)


def word_bounds(specs, image, stack=None):
    """Index declarations by bus address but retain the supplied logical addresses."""
    words = {}
    for spec in specs:
        parts = spec.split(':')
        if len(parts) != 3:
            raise ValueError('expected --word ADDRESS:MAX:STRIDE')
        addr, maximum, stride = map(number, parts)
        if addr >= 2**32 or addr % 2 or maximum > 32767 or stride not in (1, 2) or maximum % stride:
            raise ValueError('expected even 32-bit --word address, MAX <= 32767 divisible by STRIDE (1 or 2)')
        bus = addr & 0xffffff
        if bus in words:
            raise ValueError(f'duplicate --word at bus address {bus:#x}')
        if (any(last_alias_end(base, base + size, addr + 2) > addr for _, base, size in image.maps)
                or stack and last_alias_end(addr, addr + 2, stack[1]) > stack[0]):
            raise ValueError('--word must not overlap mapped ROM or --stack')
        words[bus] = WordBound(addr, maximum, stride)
    return words


def byte_values(specs, image, stack=None, words=None):
    """Keep the analyst's logical addresses, matching reads on the physical bus."""
    values = {}
    for spec in specs:
        parts = spec.split(':')
        if len(parts) != 2:
            raise ValueError('expected --byte ADDRESS:VALUE')
        addr, value = map(number, parts)
        if addr >= 2**32 or value > 255:
            raise ValueError('expected 32-bit --byte address and VALUE in 0..255')
        bus = addr & 0xffffff
        if bus in values:
            raise ValueError(f'duplicate --byte at bus address {bus:#x}')
        if (words and (bus & ~1) in words
                or stack and last_alias_end(bus, bus + 1, stack[1]) > stack[0]
                or any(last_alias_end(base, base + size, bus + 1) > bus for _, base, size in image.maps)):
            raise ValueError('--byte must not overlap mapped ROM, --stack or --word')
        values[bus] = ByteValue(addr, value)
    return values


def conditional_floor(image, exclusions):
    """Least legal LOW if HIGH were the reset vector SP, not an observed bound."""
    high = image.initial_sp
    rom = ((addr, addr + size) for _, addr, size in image.maps)
    floor = max(0, max(last_alias_end(start, end, high) for start, end in chain(rom, exclusions)))
    floor += floor % 2
    return hex(floor) if not high % 2 and high - floor >= 4 else None


def mnemonic(text):
    name = text.split(None, 1)[0].lower().split('.', 1)[0]
    return {'dbra': 'dbf', 'bhs': 'bcc', 'blo': 'bcs', 'dbhs': 'dbcc', 'dblo': 'dbcs',
            'shs': 'scc', 'slo': 'scs'}.get(name, name)


def address(s):
    if not isinstance(s, str) or not re.fullmatch(r'0x[0-9a-fA-F]+', s) or int(s, 16) >= 2**32:
        raise ValueError(f'expected 32-bit hex address: {s!r}')
    return int(s, 16)


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate JSON key')
    return obj


def parse_selector_origins(values):
    if not isinstance(values, list) or not values:
        raise ValueError('expected nonempty selector origins')
    origins = []
    for value in values:
        if (not isinstance(value, dict) or value.keys() != {'call', 'offset'}
                or type(value['offset']) is not int or not -2**31 <= value['offset'] < 2**31):
            raise ValueError('expected selector origin call and signed 32-bit offset')
        origin = address(value['call']), value['offset']
        if origins and origin <= origins[-1]:
            raise ValueError('expected sorted, distinct selector origins')
        origins.append(origin)
    return tuple(origins)


def parse_state_writes(values, slots=None):
    """A concrete cell is keyed by (pc, address), a case-relative write by (slot, pc)."""
    if not isinstance(values, list) or not values:
        raise ValueError('expected nonempty state write evidence')
    fields = {'pc', 'value', 'address' if slots is None else 'slot'}
    writes = []
    for item in values:
        if not isinstance(item, dict) or item.keys() != fields:
            raise ValueError('expected state write PC, cell or slot, and value')
        pc, value = address(item['pc']), item['value']
        if value is not None and (type(value) is not int or not 0 <= value <= 65535):
            raise ValueError('expected an unsigned word or null for a state write')
        if slots is None:
            cell = address(item['address'])
            if cell % 2:
                raise ValueError('expected even selector cell address')
            key = pc, cell
        else:
            slot = item['slot']
            if type(slot) is not int or not 0 <= slot < slots:
                raise ValueError('expected a transition slot within the table')
            key = slot, pc
        if writes and key <= writes[-1][:2]:
            raise ValueError('expected sorted, distinct state writes')
        writes.append((*key, value))
    return tuple(writes)


def parse_tables(values, candidates, image):
    if not isinstance(values, list) or not values:
        raise ValueError('expected a nonempty list of tables')
    tables = []
    for value in values:
        if (not isinstance(value, dict)
                or value.keys() - {'state_word', 'selector_origins', 'selector_writes', 'transitions'}
                != {'address', 'width', 'targets'}):
            raise ValueError('expected table address, width and targets')
        start, width, targets = address(value['address']), value['width'], value['targets']
        if tables and start <= tables[-1].address:
            raise ValueError('expected sorted, distinct table addresses')
        if type(width) is not int or width not in (2, 4) or not isinstance(targets, list) or not targets:
            raise ValueError('expected 2- or 4-byte table slots and nonempty targets')
        if start % 2 or image.available(start) < width * len(targets):
            raise ValueError(f'odd or unmapped table at {start:#x}')
        state = value.get('state_word')
        if 'state_word' in value:
            if (width != 2 or not isinstance(state, dict) or state.keys() != {'register', 'offset'}
                    or state['register'] not in ('a0', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7')
                    or type(state['offset']) is not int or not -32768 <= state['offset'] <= 32767):
                raise ValueError('expected a word table state register and signed 16-bit offset')
        origins = ()
        if 'selector_origins' in value:
            if state is None:
                raise ValueError('selector origins require a state word')
            origins = parse_selector_origins(value['selector_origins'])
        if state is None and ('selector_writes' in value or 'transitions' in value):
            raise ValueError('state writes require a state word')
        writes = parse_state_writes(value['selector_writes']) if 'selector_writes' in value else ()
        transitions = parse_state_writes(value['transitions'], len(targets)) if 'transitions' in value else ()
        tables.append(Table(start, width, tuple(map(address, targets)), state, origins, writes, transitions))
    # Different paths to a shared dispatch instruction may use different tables.
    # Candidates have already been checked for alignment and mapping.
    if {to for table in tables for to in table.targets} != set(candidates):
        raise ValueError('union of table targets must match candidates')
    return tuple(tables)


def parse_barriers(values):
    if not isinstance(values, list) or not values:
        raise ValueError('expected a nonempty list of preservation barriers')
    barriers = []
    for value in values:
        if (not isinstance(value, dict) or value.keys() != {'call', 'register'}
                or value['register'] not in ('a0', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6')):
            raise ValueError('expected call address and address register')
        barriers.append((address(value['call']), value['register']))
    if sorted(set(barriers)) != barriers:
        raise ValueError('expected sorted, distinct preservation barriers')
    return tuple(barriers)


def parse_exclusions(values):
    if not isinstance(values, list) or not values:
        raise ValueError('expected a nonempty list of fixed write ranges')
    ranges = []
    for value in values:
        if not isinstance(value, dict) or value.keys() != {'address', 'size'}:
            raise ValueError('expected fixed write address and size')
        start, size = address(value['address']), value['size']
        if (type(size) is not int or size <= 0 or start + size > 2**32
                or ranges and start <= ranges[-1][1]):
            raise ValueError('expected sorted, merged, nonwrapping fixed write ranges')
        ranges.append((start, start + size))
    return tuple(ranges)


def parse_a5_guard(value, a5):
    if (not isinstance(value, dict) or value.keys() - {'ram'} != {'writes', 'fixed'}
            or not isinstance(value['writes'], list) or not value['writes']):
        raise ValueError('expected nonempty A5 writes and a list of fixed writes')
    if 'ram' in value and value['ram'] is not True:
        raise ValueError('expected ram: true for a coherent A5 RAM requirement')
    fixed = () if value['fixed'] == [] else parse_exclusions(value['fixed'])
    writes = []
    for item in value['writes']:
        if not isinstance(item, dict) or item.keys() - {'base', 'assumed'} != {'call', 'offset', 'size'}:
            raise ValueError('expected A5 write call, offset and size')
        call, offset, size = address(item['call']), item['offset'], item['size']
        if type(offset) is not int or not -2**31 <= offset < 2**31 or type(size) is not int or size <= 0:
            raise ValueError('expected a signed 32-bit A5 offset and positive write size')
        base = address(item['base']) if 'base' in item else None
        assumed = 'assumed' in item
        if assumed and (item['assumed'] is not True or a5 is None or base != a5):
            raise ValueError('expected assumed: true only with a base matching --a5')
        if writes:
            prev = writes[-1]
            if call < prev.call or (call == prev.call and offset <= prev.offset + prev.size):
                raise ValueError('expected sorted A5 writes, merged per call')
            if call == prev.call and (base, assumed) != (prev.base, prev.assumed):
                raise ValueError('inconsistent A5 base at the same call')
        writes.append(A5Write(call, offset, size, base, assumed))
    return A5Guard(tuple(writes), fixed, 'ram' in value)


def a5_disjoint(image, stack, guard, a5):
    if stack is None or not stack_disjoint(stack, guard.fixed):
        return False
    if guard.ram and (a5 is None or a5 % 2):
        return False
    for write in guard.writes:
        if write.base is None or ((guard.ram or write.assumed) and write.base != a5):
            return False
        # Wrap the start as a guest address, not the length across a bus boundary.
        start = (write.base + write.offset) & 0xffffffff
        if last_alias_end(start, start + write.size, stack[1]) > stack[0]:
            return False
        if guard.ram and any(last_alias_end(addr, addr + size, start + write.size) > start
                             for _, addr, size in image.maps):
            return False
    return True


def check_word_contract(read, words):
    bound = words.get(read.address & 0xffffff) if words else None
    if not bound or (read.maximum, read.stride) != (bound.maximum, bound.stride):
        raise ValueError(f'word read at {read.pc:#x} disagrees with --word')


def parse_word_reads(items, words):
    if not isinstance(items, list) or not items:
        raise ValueError('expected nonempty word reads')
    reads = []
    for item in items:
        if (not isinstance(item, dict) or item.keys() != {'pc', 'address', 'maximum', 'stride'}
                or type(item['maximum']) is not int or type(item['stride']) is not int):
            raise ValueError('expected word read PC, address, maximum and stride')
        read = WordRead(address(item['pc']), address(item['address']), item['maximum'], item['stride'])
        check_word_contract(read, words)
        if reads and read[:2] <= reads[-1][:2]:
            raise ValueError('expected sorted, distinct word reads')
        reads.append(read)
    return tuple(reads)


def parse_word_guard(value, words, a5, tables):
    if not isinstance(value, dict) or value.keys() != {'reads', 'writes', 'fixed'}:
        raise ValueError('expected nonempty word reads, writes and fixed ranges')
    reads = parse_word_reads(value['reads'], words)
    if not tables:
        exclusions = parse_a5_guard(dict(writes=value['writes'], fixed=value['fixed']), a5)
        return WordGuard(reads, exclusions)
    if (len(tables) != 1 or not tables[0].selector_origins or a5 is None
            or value['writes'] != [] or value['fixed'] != []):
        raise ValueError('indexed word guard requires one state table, origins, --a5 and no exclusions')
    table = tables[0]
    # Origin offsets already include the state load's displacement. The bound
    # may be declared at a mirror, but the listing must name the actual cell.
    cells = {(a5 + offset) & 0xffffffff for _, offset in table.selector_origins}
    if any(r.pc != reads[0].pc for r in reads) or {r.address for r in reads} != cells:
        raise ValueError('expected one selector load covering exactly the A5-relative origins')
    if any(r.maximum > 2 * (len(table.targets) - 1) or r.maximum and r.stride != 2 for r in reads):
        raise ValueError('selector must be an even byte offset within the table')
    for _, cell, known in table.selector_writes:
        if cell not in cells or known is not None and (known % 2 or known > words[cell & 0xffffff].maximum):
            raise ValueError('selector write disagrees with word guard')
    limit = min(r.maximum for r in reads)
    if any(known is not None and (known % 2 or known > limit) for _, _, known in table.transitions):
        raise ValueError('state transition disagrees with word guard')
    return WordGuard(reads, None)


def check_selector_load(image, sites, pc, site):
    """Check MOVE.W (An) or d16(An),Dn; MOVE.W d8(PC,Dn.W),Dm; JSR d8(PC,Dm.W)."""
    table = site.tables[0]
    load = site.word_guard.reads[0].pc
    state = sites[load]
    index = load + state.size
    read = sites.get(index)
    if (state.mnemonic != 'move' or state.size not in (2, 4) or not read or read.flow != 'next'
            or read.mnemonic != 'move' or read.size != 4 or index + 4 != pc or site.size != 4):
        raise ValueError(f'expected consecutive state load, indexed word read and call at {pc:#x}')
    code = image.code(load)
    op = int.from_bytes(code[:2], 'big')
    source = (0x3010 if state.size == 2 else 0x3028) | int(table.state_word['register'][1])
    displacement = int.from_bytes(code[2:state.size], 'big', signed=True)
    if op & 0xf1ff != source or displacement != table.state_word['offset']:
        raise ValueError(f'state load at {load:#x} disagrees with state word')
    selector = (op >> 9) & 7
    dest = (image.code(index)[0] >> 1) & 7
    for at, opcode, reg in ((index, 0x303b | (dest << 9), selector), (pc, 0x4ebb, dest)):
        code = image.code(at)
        base = (at + 2 + int.from_bytes(code[3:4], 'big', signed=True)) & 0xffffffff
        if int.from_bytes(code[:2], 'big') != opcode or code[2] != reg << 4 or base != table.address:
            raise ValueError(f'indexed dispatch at {at:#x} disagrees with state table')


def register_call(image, pc, size):
    op = int.from_bytes(image.code(pc)[:2], 'big')
    return op & 7 != 7 and (op & 0xfff8, size) in ((0x4e90, 2), (0x4ea8, 4))


def parse_replay(value, stack, *, ram=False):
    if stack is None:
        raise ValueError('replay requires --stack')
    fields = {'entry', 'depth', 'steps', 'crossings'}
    if ram:
        fields.update(('base', 'writes', 'reads', 'visits'))
    optional = {'polls', 'fixed', 'joint', 'word_reads'} if ram else set()
    optional.add('nested')
    if (not isinstance(value, dict) or value.keys() - optional != fields
            or not isinstance(value['crossings'], list) or not value['crossings']):
        raise ValueError('expected replay entry, depth, steps, nonempty crossings and matching profile fields')
    depth, steps = value['depth'], value['steps']
    if type(depth) is not int or depth % 2 or not 0 < depth <= stack[1] - stack[0]:
        raise ValueError('expected a positive even replay depth fitting --stack')
    if type(steps) is not int or steps <= 0:
        raise ValueError('expected a positive replay step count')
    crossings = []
    for item in value['crossings']:
        if (not isinstance(item, dict) or item.keys() != {'call', 'callee', 'depth', 'outputs'}
                or not isinstance(item['outputs'], list)):
            raise ValueError('expected replay call, callee, depth and output intervals')
        call, peak = address(item['call']), item['depth']
        if crossings and call <= crossings[-1].call:
            raise ValueError('expected sorted, distinct replay calls')
        if type(peak) is not int or peak % 2 or not 4 <= peak <= depth:
            raise ValueError('expected an even crossing depth covering the return PC within the replay')
        outputs = []
        for span in item['outputs']:
            # Outputs extend above the pre-call SP; the return PC and nested
            # frames extend below it. Both must fit in the root's window.
            if (not isinstance(span, list) or len(span) != 2 or any(type(n) is not int for n in span)
                    or not 0 <= span[0] < span[1] <= depth - peak or outputs and span[0] <= outputs[-1][1]):
                raise ValueError('expected sorted, merged replay outputs within the caller frame')
            outputs.append(tuple(span))
        crossings.append(StackCrossing(call, address(item['callee']), peak, tuple(outputs)))
    nested = []
    if 'nested' in value:
        if not isinstance(value['nested'], list) or not value['nested']:
            raise ValueError('expected nonempty nested register checks')
        for item in value['nested']:
            if not isinstance(item, dict) or item.keys() != {'call', 'callee'}:
                raise ValueError('expected a nested register call and callee')
            call = address(item['call'])
            if nested and call <= nested[-1][0]:
                raise ValueError('expected sorted distinct nested register calls')
            nested.append((call, address(item['callee'])))
    return StackReplay(address(value['entry']), depth, steps, tuple(crossings), stack, tuple(nested))


def check_byte_contract(read, values):
    bound = values.get(read.address) if values else None
    if not bound or read.value != bound.value:
        raise ValueError(f'byte read at {read.pc:#x} disagrees with --byte')


def parse_polls(value):
    if 'polls' not in value:
        return ()
    if not isinstance(value['polls'], list) or not value['polls']:
        raise ValueError('expected nonempty replay polls')
    polls = []
    for item in value['polls']:
        if (not isinstance(item, dict) or item.keys() != {'pc', 'branch', 'address', 'size', 'zero'}
                or type(item['size']) is not int or item['size'] not in (1, 2, 4)
                or type(item['zero']) is not bool):
            raise ValueError('expected poll test PC, branch PC, address, size and exit zero flag')
        poll = Poll(address(item['pc']), address(item['branch']), address(item['address']), item['size'], item['zero'])
        if polls and poll.pc <= polls[-1].pc:
            raise ValueError('expected sorted, distinct poll PCs')
        polls.append(poll)
    return tuple(polls)


def in_a5_window(base, start, end):
    # Translate the bottom of the circular d16(A5) window to zero. A bus
    # wrap must already have been split into two ordinary physical ranges.
    return end <= 1 << 24 and ((start - base + 0x8000) & 0xffffff) + (end - start) <= 0x10000


def check_replay_io(image, stack, a5, words, values, polls, fixed=()):
    # Neither a status test nor a fixed output supplies an ordinary RAM fact.
    if stack is None or a5 is None or a5 % 2:
        raise ValueError('replay I/O requires --stack and an even --a5')

    def check_range(start, end):
        if (end > 1 << 24 or last_alias_end(*stack, end) > start
                or any(last_alias_end(addr, addr + size, end) > start for _, addr, size in image.maps)
                or words and any(addr < end and addr + 2 > start for addr in words)
                or values and any(start <= addr < end for addr in values)):
            raise ValueError('expected physical replay I/O disjoint from ROM, stack, word and byte profiles')

    for start, end in fixed:
        check_range(start, end)
        if last_alias_end(a5 - 0x8000, a5 + 0x8000, end) > start:
            raise ValueError('fixed replay writes must be outside the A5 window')
    for poll in polls:
        start = poll.address
        end = start + poll.size
        check_range(start, end)
        if poll.size > 1 and start % 2 or not in_a5_window(a5, start, end):
            raise ValueError('expected aligned poll inside the A5 window')


def parse_joint(value, steps):
    if (not isinstance(value, dict) or value.keys() != {'definition', 'members'}
            or not isinstance(value['members'], list) or not 2 <= len(value['members']) <= 8):
        raise ValueError('expected a joint loop definition and two to eight members')
    members = []
    for item in value['members']:
        if (not isinstance(item, dict) or item.keys() != {'call', 'visits'}
                or type(item['visits']) is not int or item['visits'] <= 0):
            raise ValueError('joint loop requires a positive visit count at each member')
        at = address(item['call'])
        if members and at <= members[-1][0]:
            raise ValueError('expected sorted, distinct joint calls')
        members.append((at, item['visits']))
    if sum(n for _, n in members) > steps:
        raise ValueError('joint loop visits exceed steps')
    return address(value['definition']), tuple(members)


def parse_ram_replay(value, image, stack, a5, words, values):
    replay = parse_replay(value, stack, ram=True)
    base = address(value['base'])
    if base != a5 or base % 2:
        raise ValueError('RAM replay requires a base matching an even --a5')
    visits = value['visits']
    if type(visits) is not int or not 0 < visits <= replay.steps:
        raise ValueError('expected positive RAM replay visits within the step count')

    writes = parse_exclusions(value['writes'])
    if not stack_disjoint(stack, writes):
        raise ValueError('RAM replay writes overlap --stack')
    for start, end in writes:
        if (not in_a5_window(base, start, end)
                or any(last_alias_end(addr, addr + size, end) > start for _, addr, size in image.maps)):
            raise ValueError('expected physical non-ROM writes in the A5 window')
    if not isinstance(value['reads'], list):
        raise ValueError('expected a list of replay byte reads')
    reads = []
    for item in value['reads']:
        if (not isinstance(item, dict) or item.keys() != {'pc', 'address', 'value'}
                or type(item['value']) is not int or not 0 <= item['value'] <= 255):
            raise ValueError('expected byte read PC, address and value in 0..255')
        read = ByteRead(address(item['pc']), address(item['address']), item['value'])
        if reads and read[:2] <= reads[-1][:2]:
            raise ValueError('expected sorted, distinct byte reads')
        if not in_a5_window(base, read.address, read.address + 1) or any(lo <= read.address < hi for lo, hi in writes):
            raise ValueError('expected physical byte reads in the A5 window disjoint from replay writes')
        check_byte_contract(read, values)
        reads.append(read)
    word_reads = parse_word_reads(value['word_reads'], words) if 'word_reads' in value else ()
    for read in word_reads:
        if (read.maximum or read.address % 2 or not in_a5_window(base, read.address, read.address + 2)
                or any(lo < read.address + 2 and read.address < hi for lo, hi in writes)):
            raise ValueError('expected zero word tests in the A5 window disjoint from replay writes')
    fixed = parse_exclusions(value['fixed']) if 'fixed' in value else ()
    joint = parse_joint(value['joint'], replay.steps) if 'joint' in value else None
    return RamReplay(*replay, base, writes, tuple(reads), visits, parse_polls(value), fixed, joint, word_reads)


def replay_grade(ram):
    return 'byte' if ram.reads else 'word' if ram.word_reads else 'ram'


def check_test_instruction(image, sites, read, base, size):
    """Authenticate TST size and effective address independently of the listing text."""
    site = sites.get(read.pc)
    if not site or site.flow != 'next' or site.mnemonic != 'tst':
        raise ValueError(f'read at {read.pc:#x} is not a decoded test')
    code = image.code(read.pc)
    op = int.from_bytes(code[:2], 'big')
    if op & 0xffc0 != (0x4a00, 0x4a40, 0x4a80)[size >> 1]:
        raise ValueError(f'read at {read.pc:#x} disagrees with the TST size or opcode')
    mode = op & 0x3f
    if (mode, site.size) == (0x15, 2):  # (A5)
        addr = base
    elif (mode, site.size) == (0x2d, 4):  # d16(A5)
        addr = base + int.from_bytes(code[2:4], 'big', signed=True)
    elif (mode, site.size) in ((0x38, 4), (0x39, 6)):  # absolute .W or .L
        addr = int.from_bytes(code[2:site.size], 'big', signed=True)
    else:
        raise ValueError(f'read at {read.pc:#x} is not a supported TST')
    if addr & 0xffffff != read.address:
        raise ValueError(f'read at {read.pc:#x} disagrees with the TST address')


def check_poll(image, sites, poll, base):
    # Only the final sample IF the branch falls through. The backedge can
    # execute indefinitely; its presence is not evidence of termination.
    check_test_instruction(image, sites, poll, base, poll.size)
    test = sites[poll.pc]
    branch = sites.get(poll.branch)
    opcode, name = (0x66, 'bne') if poll.zero else (0x67, 'beq')
    if (poll.branch != poll.pc + test.size or image.available(poll.pc) <= test.size
            or not branch or branch.entry or poll.branch in image.roots
            or branch.flow != 'branch' or branch.target != poll.pc or branch.mnemonic != name):
        raise ValueError(f'expected contiguous poll backedge at {poll.branch:#x}')
    code = image.code(poll.branch)
    size = 2 if code[1] else 4
    offset = int.from_bytes(code[1:2] if size == 2 else code[2:4], 'big', signed=True)
    if (code[0] != opcode or branch.size != size or poll.branch + 2 + offset != poll.pc
            or image.available(poll.branch) <= size or not decoded(sites, poll.branch + size)):
        raise ValueError(f'invalid poll backedge or fallthrough at {poll.branch:#x}')


def check_crossing_instruction(image, pc, site):
    """Check the call form and recompute direct BSR/JSR targets from the image."""
    code = image.code(pc)
    op = int.from_bytes(code[:2], 'big')
    if site.target is None:
        if site.mnemonic == 'jsr' and (register_call(image, pc, site.size)
                or site.complete and site.size == 4 and (op & 0xfff8 == 0x4eb0 or op == 0x4ebb)
                and not code[2] & 7):
            return
    elif op >> 8 == 0x61 and site.mnemonic == 'bsr':
        size = 2 if op & 0xff else 4
        offset = int.from_bytes(code[1:2] if size == 2 else code[2:4], 'big', signed=True)
        if site.size == size and (pc + 2 + offset) & 0xffffffff == site.target:
            return
    elif op in (0x4eb8, 0x4eb9, 0x4eba) and site.mnemonic == 'jsr':
        size = 6 if op == 0x4eb9 else 4
        base = pc + 2 if op == 0x4eba else 0
        offset = int.from_bytes(code[2:size], 'big', signed=True)
        if site.size == size and (base + offset) & 0xffffffff == site.target:
            return
    raise ValueError(f'replay crossing at {pc:#x} disagrees with the call instruction')


def replay_successors(image, at, site):
    if site.flow in ('next', 'call', 'branch') and image.available(at) > site.size:
        yield at + site.size
    if site.flow in ('branch', 'jump'):
        if site.target is not None:
            yield site.target
        elif site.complete:
            yield from site.candidates


def check_replay_paths(image, sites, pc, replay):
    # Follow the caller CFG, not address order or a shared tail's linear owner.
    # A branch may be infeasible, but each listed crossing needs a path from
    # entry to the site that doesn't silently pass through an unlisted call.
    calls = {c.call for c in replay.crossings}
    ram = sites[pc].ram_replay
    reads = {read.pc for read in chain(ram.reads, ram.word_reads, ram.polls)} if ram else None
    predecessors = {replay.entry: []}
    pending = [replay.entry]
    while pending:
        at = pending.pop()
        site = sites[at]
        # RAM replay can continue through the goal to prove later loop
        # visits. Its own target is recomputed, never a proof dependency.
        if site.flow == 'call' and at not in calls and not (ram and at == pc):
            continue
        for to in replay_successors(image, at, site):
            if not decoded(sites, to):
                continue
            if to not in predecessors:
                predecessors[to] = []
                pending.append(to)
            predecessors[to].append(at)
    if ram and ram.joint:
        # Each member undergoes this check. The other calls have to be
        # predecessors in both directions, not just on a common prefix.
        definition, members = ram.joint
        seen, todo = set(), [pc]
        while todo:
            here = todo.pop()
            if here in seen:
                continue
            seen.add(here)
            todo.extend(predecessors.get(here, ()))
        if definition not in seen or any(at not in seen for at, _ in members):
            raise ValueError(f'joint calls at {pc:#x} lack a common loop and reaching definition')
    pending.append(pc)
    loops_through_goal = False
    while pending:
        at = pending.pop()
        calls.discard(at)
        if reads:
            reads.discard(at)
            if at == pc and at not in predecessors:
                loops_through_goal = True
        pending.extend(predecessors.pop(at, ()))
    if calls:
        raise ValueError(f'replay crossing at {min(calls):#x} is not on a reported path to {pc:#x}')
    for at, callee in replay.nested:
        inner = sites.get(at)
        if (not inner or inner.flow != 'call' or inner.complete or inner.candidates != (callee,)
                or inner.target is not None or not register_call(image, at, inner.size)
                or not decoded(sites, callee) or not sites[callee].entry
                or at == pc or any(c.call == at for c in replay.crossings)):
            raise ValueError(f'expected a separate nested register call at {at:#x}')
    if replay.nested:
        reads = (reads or set()) | {at for at, _ in replay.nested}
    if not reads:
        return
    # Only outer calls appear in crossings. A sample may be taken inside
    # one of their callees, including a service routine several calls deep.
    pending.extend(c.callee for c in replay.crossings)
    # Even a single visit can need the goal's return to rule out a
    # structural back edge. Distinct incoming paths alone need no return.
    if loops_through_goal:
        pending.append(sites[pc].candidates[0])
    seen = set()
    while pending and reads:
        at = pending.pop()
        if at in seen or not decoded(sites, at):
            continue
        seen.add(at)
        reads.discard(at)
        site = sites[at]
        pending.extend(replay_successors(image, at, site))
        if site.flow == 'call':
            if site.target is not None:
                pending.append(site.target)
            elif len(site.candidates) == 1:
                pending.append(site.candidates[0])
    if reads:
        raise ValueError(f'replay read or nested call at {min(reads):#x} is not reachable in replay at {pc:#x}')


def check_joint(image, sites, pc, replay):
    """Check a shared witness before removing any intra-proof dependencies."""
    definition, members = replay.joint
    visits = dict(members)
    load = sites.get(definition)
    if pc not in visits or not load or load.flow != 'next' or load.mnemonic != 'lea':
        raise ValueError(f'missing joint member or load at {pc:#x}')
    code = image.code(definition)
    op = int.from_bytes(code[:2], 'big')
    mode = op & 0xf1ff
    if mode not in (0x41f8, 0x41f9, 0x41fa) or load.size != (6 if mode == 0x41f9 else 4):
        raise ValueError(f'expected joint LEA at {definition:#x}')
    base = definition + 2 if mode == 0x41fa else 0
    target = (base + int.from_bytes(code[2:load.size], 'big', signed=True)) & 0xffffffff
    register = op >> 9 & 7
    common = replay._replace(crossings=(), visits=0)
    external = tuple(c for c in replay.crossings if c.call not in visits)
    witnesses = {}
    for at, count in members:
        site = sites.get(at)
        if (not site or site.flow != 'call' or site.target is not None or site.size != 2
                or site.candidates != (target,) or register == 7 or int.from_bytes(image.code(at)[:2], 'big') != 0x4e90 + register):
            raise ValueError(f'joint JSR at {at:#x} does not use the shared LEA')
        peer = site.ram_replay
        if (not peer or peer.visits != count or peer._replace(crossings=(), visits=0) != common
                or tuple(c for c in peer.crossings if c.call not in visits) != external
                or {c.call for c in peer.crossings if c.call in visits} != visits.keys() - {at}):
            raise ValueError(f'inconsistent joint replay at {at:#x}')
        for crossing in peer.crossings:
            if witnesses.setdefault(crossing.call, crossing) != crossing:
                raise ValueError(f'inconsistent joint crossing at {crossing.call:#x}')
    return visits


def check_replay(image, sites, pc, dependencies):
    site = sites[pc]
    ram = site.ram_replay
    replay = ram or site.stack_replay
    if ram:
        for read in ram.reads:
            check_test_instruction(image, sites, read, ram.base, 1)
        for read in ram.word_reads:
            check_test_instruction(image, sites, read, ram.base, 2)
            after = sites.get(read.pc + sites[read.pc].size)
            if after and after.target == read.pc:
                raise ValueError('a polling loop cannot supply a replay word test')
    for at in (replay.entry, site.candidates[0]):
        if not decoded(sites, at) or not sites[at].entry:
            raise ValueError(f'replay at {pc:#x} requires a decoded function at {at:#x}')
    joint = check_joint(image, sites, pc, ram) if ram and ram.joint else ()
    for crossing in replay.crossings:
        call, callee = crossing.call, crossing.callee
        prior = sites.get(call)
        if not prior or prior.flow != 'call' or call == pc:
            raise ValueError(f'replay crossing at {call:#x} is not a prior call')
        if not decoded(sites, callee) or not sites[callee].entry:
            raise ValueError(f'replay crossing callee {callee:#x} is not a decoded function')
        if prior.target != callee and prior.candidates != (callee,):
            raise ValueError(f'replay crossing at {call:#x} does not call only {callee:#x}')
        check_crossing_instruction(image, call, prior)
        if call in joint:
            continue
        if prior.ram_replay and (not ram or prior.ram_replay.reads and not ram.reads
                                 or prior.ram_replay.word_reads and not (ram.word_reads or ram.reads)):
            raise ValueError(f'replay crossing at {call:#x} requires stronger assumptions')
        if prior.stack_replay or prior.ram_replay:
            dependencies[pc].add(call)
        elif (prior.target is None and not prior.complete
              and not (prior.stack_exclusions and stack_disjoint(replay.bounds, prior.stack_exclusions))
              and not (prior.a5_guard and a5_disjoint(image, replay.bounds, prior.a5_guard, ram.base if ram else None))):
            raise ValueError(f'replay crossing at {call:#x} lacks an independent target under this profile')
    check_replay_paths(image, sites, pc, replay)


def check_negative_fill(image, sites, branch, op, need, room, last):
    """The sign is a path fact. Check the distinct local limits against the code."""
    count = need['negative']
    if (not isinstance(count, dict) or count.keys() - {'reread'} != {'min', 'max', 'min_for_room'}
            or any(type(count[k]) is not int for k in ('min', 'max', 'min_for_room'))
            or not -(1 << 31) <= count['min'] < count['max'] < 0
            or count['min_for_room'] != -1 - room or count['min'] >= -1 - room):
        raise ValueError('invalid negative fill interval or inverse limit')
    counter, cursor = int(need['counter'][1]), int(need['cursor'][1])
    store = address(need['store'])
    if op not in (0x5280 + counter, 0x0680 + counter, 0xd0bc | (counter << 9)):
        raise ValueError('expected an increment towards zero')

    def jumps(at, opcode, target):
        site = sites.get(at)
        if not site or site.size not in (2, 4) or site.target != target:
            return False
        code = image.code(at)
        disp = code[1:2] if code[1] else code[2:4]
        return (code[0] == opcode and len(disp) * 2 == site.size
                and at + 2 + int.from_bytes(disp, 'big', signed=True) == target)

    after = branch + sites[branch].size
    if jumps(branch, 0x66, store):
        exit_pc = after
    else:
        exit_pc = sites[branch].target
        if not jumps(branch, 0x67, exit_pc) or not jumps(after, 0x60, store):
            raise ValueError('expected BNE or inverted BEQ back to the fill')
    if 'reread' not in count:
        return
    r = count['reread']
    if not isinstance(r, dict) or r.keys() != {'load', 'reload', 'slot', 'min_to_preserve'}:
        raise ValueError('expected the two loads and the reloaded slot limit')
    load, reload, slot = address(r['load']), address(r['reload']), r['slot']
    if (type(slot) is not int or not last <= slot <= -4 or slot % 2
            or type(r['min_to_preserve']) is not int or r['min_to_preserve'] != -1 - min(slot - last, room)
            or reload != exit_pc or not jumps(load + 4, 0x60, address(need['test']))
            or any(not decoded(sites, at) or sites[at].size != 4 or sites[at].flow != 'next' for at in (load, reload))):
        raise ValueError('invalid reloaded slot, limit or fill entry')
    before, after = image.code(load)[:4], image.code(reload)[:4]
    source = int.from_bytes(before[:2], 'big')
    if (source & 0xfff8 != 0x2028 | (counter << 9) or source & 7 == cursor
            or source & 0xf1ff != int.from_bytes(after[:2], 'big') & 0xf1ff or before[2:] != after[2:]):
        raise ValueError('expected the same stable d16(An) long before and after the fill')


def check_replay_need(image, sites, stop, stack, a5):
    """Authenticate the local condition, not the truth of its missing premise."""
    need = stop.need
    kind = need.get('kind') if isinstance(need, dict) else None
    fields = {
        'argument': {'kind', 'entry', 'slot', 'offset', 'width', 'sp'},
        'padding': {'kind', 'entry', 'test', 'store', 'cursor', 'counter', 'first', 'last', 'room'},
        'record': {'kind', 'test', 'cursor', 'counter', 'first', 'stride', 'width', 'room', 'last_disjoint_skip'},
    }
    if kind == 'padding' and 'if_chunks_intact' in need:
        fields['padding'].add('if_chunks_intact')
    elif kind == 'padding' and 'negative' in need:
        fields['padding'].add('negative')
    if not isinstance(kind, str) or kind not in fields or need.keys() != fields[kind]:
        raise ValueError('expected an argument, padding or record obligation')
    if not decoded(sites, stop.pc):
        raise ValueError('expected a decoded replay obligation site')

    def integer(key, low, high):
        value = need[key]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f'invalid {kind} {key}')
        return value

    if kind != 'record':
        entry = address(need['entry'])
        if not decoded(sites, entry) or not sites[entry].entry:
            raise ValueError('expected the entry of the stopped replay')
    if kind != 'padding' and integer('width', 1, 4) == 3:
        raise ValueError('expected a byte, word or long store')
    if kind == 'argument':
        if integer('slot', 4, 65536) % 2 or integer('sp', -65536, 0) % 2:
            raise ValueError('expected an aligned argument and stack pointer')
        integer('offset', -65536, 65536)
        return

    pc = address(need['test'])
    if (not decoded(sites, pc) or not re.fullmatch(r'a[0-6]', str(need['cursor']))
            or not re.fullmatch(r'd[0-7]', str(need['counter']))):
        raise ValueError('expected a decoded test and cursor/counter register pair')
    cursor, counter = int(need['cursor'][1]), int(need['counter'][1])
    room = integer('room', 0, 65536)
    if kind == 'padding':
        store = address(need['store'])
        first = integer('first', -65536, 65536)
        last = integer('last', first, 65536)
        if (last - first > 512 or room > max(-last, 0) or store + 4 != pc or not decoded(sites, store)
                or sites[store].size != 4 or int.from_bytes(image.code(store)[:2], 'big') != 0x10fc | (cursor << 9)
                or stop.pc != pc + sites[pc].size or sites[stop.pc].flow != 'branch'):
            raise ValueError('invalid stack padding cursor or control flow')
        code = image.code(pc)
        op = int.from_bytes(code[:2], 'big')
        if not (sites[pc].size == 2 and op in (0x5280 + counter, 0x5380 + counter)
                or sites[pc].size == 6 and int.from_bytes(code[2:6], 'big') == 1
                and op in (0x0480 + counter, 0x0680 + counter, 0x90bc | (counter << 9), 0xd0bc | (counter << 9))):
            raise ValueError('expected a long unit update of the padding counter')
        if 'negative' in need:
            check_negative_fill(image, sites, stop.pc, op, need, room, last)
        if 'if_chunks_intact' in need:
            formula = need['if_chunks_intact']
            if not isinstance(formula, dict) or formula.keys() != {'load', 'width', 'chunks', 'max_selected'}:
                raise ValueError('expected the input load and chunk bounds')
            load = address(formula['load'])
            width, chunks, upper = formula['width'], formula['chunks'], formula['max_selected']
            if (not decoded(sites, load) or sites[load].size != 4 or load >= store
                    or int.from_bytes(image.code(load)[:2], 'big') != 0x202e | (counter << 9)
                    or any(type(x) is not int or not 1 <= x <= 127 for x in (width, chunks))
                    or type(upper) is not int or upper != (room // width + chunks) * width - 1):
                raise ValueError('padding input or inverse chunk bound does not match the available room')
        return

    # TST.B (An); BEQ done; ADDQ.W #1,Dn; LEA stride(An),An; BRA test.
    first = address(need['first'])
    stride = integer('stride', 1, 32767)
    branch = sites.get(pc + 2)
    if (a5 is None or a5 % 2 or first > 0xffffff or cursor >= 5 or sites[pc].size != 2
            or int.from_bytes(image.code(pc)[:2], 'big') != 0x4a10 + cursor
            or not branch or branch.flow != 'branch' or image.code(pc + 2)[0] != 0x67):
        raise ValueError('expected a zero-byte search in a RAM replay')
    step = pc + 2 + branch.size
    back = sites.get(step + 6)
    if (not back or back.flow != 'jump' or back.target != pc or branch.target != step + 6 + back.size
            or not decoded(sites, step) or not decoded(sites, step + 2) or image.code(step + 6)[0] != 0x60
            or int.from_bytes(image.code(step)[:2], 'big') != 0x5240 + counter
            or int.from_bytes(image.code(step + 2)[:2], 'big') != 0x41e8 | (cursor << 9) | cursor
            or int.from_bytes(image.code(step + 2)[2:4], 'big') != stride):
        raise ValueError('wrong register, stride or back edge for record search')
    # Nearest excluded byte in the circular d16(A5) window, including
    # mirrored stack and ROM. This is NOT a declaration of object extent.
    available = max(0, 65536 - ((first - a5 + 32768) & 0xffffff))
    for lo, hi in chain([stack], ((a, a + n) for _, a, n in image.maps)):
        available = min(available, 0 if last_alias_end(lo, hi, first + 1) > first else (lo - first) & 0xffffff)
    last = need['last_disjoint_skip']
    expected = (room - need['width']) // stride if room >= need['width'] else None
    if room != available or type(last) is not type(expected) or last != expected:
        raise ValueError('search limit disagrees with RAM, stack, ROM or write width')


def check_trial_bounds(image, sites, checked, a5):
    """Verify the reported operand widths. These are partial observations, not edges."""
    last = -1
    for item in checked:
        if not isinstance(item, dict) or item.keys() != {'kind', 'pc', 'min', 'max'}:
            raise ValueError('expected a trial operation and inclusive bounds')
        at = address(item['pc'])
        low, high = item['min'], item['max']
        if (not decoded(sites, at) or at <= last or type(low) is not int or type(high) is not int
                or not 0 <= low <= high <= 65535):
            raise ValueError('invalid or unordered trial bound')
        last = at
        site = sites[at]
        code = image.code(at)[:site.size]
        word = int.from_bytes(code[:2], 'big')
        if item['kind'] == 'copy_bytes':
            body = at - 2
            if (site.flow != 'branch' or site.target != body or site.size != 4 or word & 0xfff8 != 0x51c8
                    or int.from_bytes(code[2:], 'big', signed=True) != -4 or not decoded(sites, body) or sites[body].size != 2
                    or sites[body].flow != 'next' or image.available(body) <= 2):
                raise ValueError('expected DBF back to a byte copy')
            move = int.from_bytes(image.code(body)[:2], 'big')
            src, dst = move & 7, (move >> 9) & 7
            if move & 0xf1f8 != 0x10d8 or 7 in (src, dst) or src == dst:
                raise ValueError('expected two distinct postincrement copy cursors')
        elif item['kind'] == 'word_index':
            if (a5 is None or a5 % 2 or high > 32767 or site.flow != 'next' or site.size < 4
                    or word & 0xf1c0 != 0x3180 or code[-2] & 0x8f):
                raise ValueError('expected a MOVE.W store with a nonnegative Dn.W index')
        else:
            raise ValueError('unknown trial operation')


def parse_replay_stop(s):
    if (not isinstance(s, dict) or s.keys() - {'polls', 'need', 'if_first_exit', 'if_argument_disjoint'} != {'pc', 'reason', 'calls'}
            or not isinstance(s['reason'], str) or not s['reason'] or not isinstance(s['calls'], list)):
        raise ValueError('expected replay stop PC, reason and call chain')
    need = s.get('need')
    if 'need' in s and not isinstance(need, dict):
        raise ValueError('expected a structured replay obligation')
    following = None
    alternatives = s.keys() & {'if_first_exit', 'if_argument_disjoint'}
    if alternatives:
        argument = bool(need and need.get('kind') == 'argument')
        field = 'if_argument_disjoint' if argument else 'if_first_exit'
        if alternatives != {field} or not need or need.get('kind') not in ('argument', 'padding', 'record'):
            raise ValueError('expected a single alternative matching the unresolved obligation')
        item = s[field]
        finished = isinstance(item, dict) and 'reached' in item
        fields = {'steps', 'reached'} if finished else {'pc', 'reason', 'calls'}
        if argument:
            fields.add('offsets')
        if not isinstance(item, dict) or item.keys() - ({'checked'} if finished else {'checked', 'need'}) != fields:
            raise ValueError('expected a distinct stop or a completed diagnostic replay')
        offsets = item.get('offsets')
        if argument:
            if (not isinstance(offsets, list) or len(offsets) != 2 or any(type(x) is not int for x in offsets)
                    or type(need.get('offset')) is not int or type(need.get('width')) is not int
                    or not -65536 <= offsets[0] <= need['offset'] < need['offset'] + need['width'] <= offsets[1] <= 65540):
                raise ValueError('expected output offsets covering the first argument write')
        checked = item.get('checked', ())
        if 'checked' in item and (not isinstance(checked, list) or not 1 <= len(checked) <= 32):
            raise ValueError('expected a nonempty, bounded trial observation list')
        if finished:
            steps, reached = item['steps'], item['reached']
            if (type(steps) is not int or not 1 <= steps <= 8 * 131072
                    or not isinstance(reached, list) or not 1 <= len(reached) <= min(steps, 8)):
                raise ValueError('expected bounded diagnostic work and reached calls')
            members = tuple(map(address, reached))
            if tuple(sorted(set(members))) != members:
                raise ValueError('expected distinct ordered trial calls')
            following = TrialFinish(steps, members, offsets, checked)
        else:
            other = item.get('need')
            if (not isinstance(item['reason'], str) or not item['reason'] or not isinstance(item['calls'], list)
                    or 'need' in item and (not isinstance(other, dict) or other == need)):
                raise ValueError('expected a separate failure in the diagnostic replay')
            following = NextStop(address(item['pc']), item['reason'], tuple(map(address, item['calls'])), offsets, checked, other)
            if following.pc == address(s['pc']):
                raise ValueError('expected a different stop in the diagnostic replay')
    return ReplayStop(address(s['pc']), s['reason'], tuple(map(address, s['calls'])), parse_polls(s), need, following)


def parse_frame_guard(value):
    if (not isinstance(value, dict) or value.keys() - {'stream', 'definition', 'replay_stop', 'without_bytes'} != {'crossings'}
            or not isinstance(value['crossings'], list) or not value['crossings']):
        raise ValueError('expected nonempty frame guard crossings')
    if 'stream' in value and value['stream'] is not True:
        raise ValueError('expected stream: true for a stream frame guard')
    definition = address(value['definition']) if 'definition' in value else None
    crossings = []
    for item in value['crossings']:
        if (not isinstance(item, dict) or item.keys() != {'call', 'callee', 'register'}
                or item['register'] not in ('a0', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6')):
            raise ValueError('expected frame crossing call, callee and address register')
        crossing = address(item['call']), address(item['callee']), item['register']
        if crossings and crossing <= crossings[-1]:
            raise ValueError('expected sorted, distinct frame crossings')
        crossings.append(crossing)
    stop = parse_replay_stop(value['replay_stop']) if 'replay_stop' in value else None
    other = parse_replay_stop(value['without_bytes']) if 'without_bytes' in value else None
    if other and (not stop or stop.reason != 'no witnessed caller path' or stop.calls or stop.polls or stop.need):
        raise ValueError('a without_bytes stop requires an unwitnessed sampled path')
    return FrameGuard(tuple(crossings), 'stream' in value, definition, stop, other)


def check_frame_guard(image, sites, pc, dependencies, stack, a5):
    site = sites[pc]
    target = site.candidates[0]
    if not decoded(sites, target) or not sites[target].entry:
        raise ValueError(f'frame guard target {target:#x} is not a decoded function')
    definition = site.frame_guard.definition
    if definition is not None and (definition not in sites or sites[definition].flow != 'next'):
        raise ValueError(f'frame definition at {definition:#x} is not a straight-line instruction')
    for stop in (site.frame_guard.stop, site.frame_guard.without_bytes):
        if not stop:
            continue
        trial = stop.following
        if trial:
            check_trial_bounds(image, sites, trial.checked, a5)
        if isinstance(trial, TrialFinish):
            if (pc not in trial.reached or any(not decoded(sites, at) or sites[at].flow != 'call'
                    or sites[at].target is not None or sites[at].candidates != (target,)
                    or sites[at].size != 2 or image.code(at)[:2] != image.code(pc)[:2]
                    or int.from_bytes(image.code(at)[:2], 'big') & 0xfff8 != 0x4e90 for at in trial.reached)):
                raise ValueError('unrelated register call in diagnostic replay')
        for s in (stop, trial):
            if not isinstance(s, (ReplayStop, NextStop)):
                continue
            if s.need is not None:
                check_replay_need(image, sites, s, stack, a5)
            if isinstance(s, NextStop) and not decoded(sites, s.pc):
                raise ValueError('expected a decoded diagnostic replay stop')
            if any(at not in sites or sites[at].flow != 'call' for at in s.calls):
                raise ValueError('replay stop chain contains a non-call')
    for call, callee, _ in site.frame_guard.crossings:
        prior = sites.get(call)
        if not prior or prior.flow != 'call' or prior.tables:
            raise ValueError(f'frame crossing at {call:#x} is not a decoded non-table call')
        if prior.target != callee and prior.candidates != (callee,):
            raise ValueError(f'frame crossing at {call:#x} does not call only {callee:#x}')
        if not decoded(sites, callee) or not sites[callee].entry:
            raise ValueError(f'frame crossing callee {callee:#x} is not a decoded function')
        if prior.frame_guard:
            dependencies[pc].add(call)
        elif prior.target is None and not (prior.complete or prior.stack_exclusions or prior.stack_replay
                                           or prior.ram_replay or prior.a5_guard or prior.word_guard):
            raise ValueError(f'frame crossing at {call:#x} has no independent guard')


def check_guard_cycles(sites, dependencies):
    # Iterative Kosaraju: a long chain of calls must not exhaust Python's stack.
    # An acyclic user of a loop does not itself need a local definition.
    users = defaultdict(list)
    finished, seen = [], set()
    for start in dependencies:
        pending = [(start, False)]
        while pending:
            pc, leaving = pending.pop()
            if leaving:
                finished.append(pc)
            elif pc not in seen:
                seen.add(pc)
                pending.append((pc, True))
                for call in dependencies.get(pc, ()):
                    users[call].append(pc)
                    pending.append((call, False))
    for start in reversed(finished):
        if start not in seen:
            continue
        seen.remove(start)
        component = [start]
        for pc in component:
            for user in users.get(pc, ()):
                if user in seen:
                    seen.remove(user)
                    component.append(user)
        # The producer verifies the reaching loads. Jointly conditional loop
        # crossings cannot bootstrap a target without a witness at each member.
        if len(component) > 1 or start in dependencies.get(start, ()):
            for pc in component:
                if sites[pc].stack_replay:
                    raise ValueError(f'cyclic stack replay at {pc:#x}')
                if sites[pc].ram_replay:
                    raise ValueError(f'cyclic RAM replay at {pc:#x}')
                if sites[pc].frame_guard.definition is None:
                    raise ValueError(f'cyclic frame guard at {pc:#x} lacks a local definition')


def parse(lines, image, stack=None, a5=None, words=None, byte_values=None):
    sites = {}
    table_ranges = set()
    optional = {'candidates', 'complete', 'tables', 'conditional', 'barriers', 'stack_exclusions', 'stack_resolved',
                'stack_replay', 'a5_guard', 'a5_resolved', 'frame_guard', 'word_guard', 'word_resolved',
                'ram_replay', 'ram_resolved', 'byte_resolved'}
    end = 0
    for n, line in enumerate(lines, 1):
        try:
            row = json.loads(line, object_pairs_hook=unique_fields)
            if not isinstance(row, dict) or row.keys() - optional != {
                    'address', 'size', 'entry', 'flow', 'target', 'text'}:
                raise ValueError('expected address, size, entry, flow, target and text')
            pc = address(row['address'])
            size, entry, flow, text = row['size'], row['entry'], row['flow'], row['text']
            target = None if row['target'] is None else address(row['target'])
            left = image.available(pc)
            if not left or pc % 2 or pc < end:
                raise ValueError(f'unmapped, odd, overlapping or unsorted PC {pc:#x}')
            if type(entry) is not bool or flow not in FLOWS or (target is not None and flow not in TRANSFERS):
                raise ValueError('invalid entry, flow or target')
            if type(size) is not int or not 0 < size <= min(left, MAX_SIZE) or not isinstance(text, str):
                raise ValueError('invalid size or text')
            if flow == 'bad':
                if size != min(2, left) or text != '(bad)':
                    raise ValueError('invalid bad instruction')
            elif size % 2 or not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9]*(?:\.[a-zA-Z]+)?(?:[ \t]+[^\r\n]*)?', text):
                raise ValueError('invalid instruction size or mnemonic')
            candidates = ()
            if 'candidates' in row:
                if flow not in ('call', 'jump') or target is not None or not isinstance(row['candidates'], list):
                    raise ValueError('expected candidates only for a register call or jump')
                candidates = tuple(map(address, row['candidates']))
                if not candidates or sorted(set(candidates)) != list(candidates):
                    raise ValueError('expected sorted, distinct candidates')
                for to in candidates:
                    image.check_entry(to)
            if 'complete' in row and (row['complete'] is not True or not candidates):
                raise ValueError('expected complete: true with indirect candidates')
            if 'conditional' in row and (row['conditional'] is not True or flow != 'call' or len(candidates) != 1
                                         or 'complete' in row or 'tables' in row):
                raise ValueError('conditional evidence requires one unproven register call target')
            tables = parse_tables(row['tables'], candidates, image) if 'tables' in row else ()
            for table in tables:
                table_ranges.add((table.address, table.address + table.width * len(table.targets)))
            barriers = ()
            if 'barriers' in row:
                if flow != 'call' or target is not None or 'complete' in row or tables:
                    raise ValueError('barriers require an incomplete register call')
                barriers = parse_barriers(row['barriers'])
            exclusions = ()
            if 'stack_exclusions' in row:
                if flow != 'call' or len(candidates) != 1 or tables or 'complete' in row or 'conditional' in row:
                    raise ValueError('stack exclusions require one unproved register call target')
                exclusions = parse_exclusions(row['stack_exclusions'])
            replay = ram = None
            if 'stack_replay' in row or 'ram_replay' in row:
                if (flow != 'call' or mnemonic(text) != 'jsr' or not register_call(image, pc, size)
                        or len(candidates) != 1 or tables or exclusions or 'complete' in row or 'conditional' in row
                        or 'frame_guard' in row or 'a5_guard' in row or 'word_guard' in row
                        or 'stack_replay' in row and 'ram_replay' in row):
                    raise ValueError('replay requires one register call without other guards')
                if 'ram_replay' in row:
                    ram = parse_ram_replay(row['ram_replay'], image, stack, a5, words, byte_values)
                else:
                    replay = parse_replay(row['stack_replay'], stack)
                    if row.get('stack_resolved') is not True:
                        raise ValueError('expected stack_resolved: true with stack replay')
            if ram:
                flag = replay_grade(ram) + '_resolved'
                if row.get(flag) is not True or row.keys() & {'ram_resolved', 'byte_resolved', 'word_resolved'} != {flag}:
                    raise ValueError(f'expected only {flag}: true with this RAM replay')
            elif 'ram_resolved' in row or 'byte_resolved' in row:
                raise ValueError('ram_resolved and byte_resolved require RAM replay evidence')
            if 'stack_resolved' in row and (row['stack_resolved'] is not True or not (exclusions or replay)):
                raise ValueError('expected stack_resolved: true only with stack exclusions or a replay')
            if exclusions and ('stack_resolved' in row) != (stack is not None and stack_disjoint(stack, exclusions)):
                raise ValueError('stack_resolved disagrees with --stack and fixed write ranges')
            guard = None
            if 'a5_guard' in row:
                if (flow != 'call' or len(candidates) != 1 or tables or 'complete' in row
                        or 'conditional' in row or exclusions):
                    raise ValueError('A5 guard requires one unproved register call target without stack_exclusions')
                guard = parse_a5_guard(row['a5_guard'], a5)
            if 'a5_resolved' in row and (row['a5_resolved'] is not True or not guard):
                raise ValueError('expected a5_resolved: true only with an A5 guard')
            if guard and ('a5_resolved' in row) != a5_disjoint(image, stack, guard, a5):
                raise ValueError('a5_resolved disagrees with the profile and A5 or fixed write ranges')
            frame = None
            if 'frame_guard' in row:
                if flow != 'call' or len(candidates) != 1 or tables or 'complete' in row or exclusions or guard:
                    raise ValueError('frame guard requires one incomplete register call without a stack or A5 guard')
                frame = parse_frame_guard(row['frame_guard'])
                if frame.stop and stack is None:
                    raise ValueError('replay stop requires --stack')
                if frame.without_bytes and (not byte_values or a5 is None or frame.stop.pc != pc or frame.without_bytes.pc == pc):
                    raise ValueError('a without_bytes stop requires an excluded goal and an A5 byte profile')
            word = None
            if 'word_guard' in row:
                if (flow != 'call' or mnemonic(text) != 'jsr' or 'complete' in row or 'conditional' in row
                        or exclusions or guard or frame or not tables and len(candidates) != 1):
                    raise ValueError('word guard requires an incomplete call without other guards')
                if not tables and not register_call(image, pc, size):
                    raise ValueError('expected a register call for non-table word guard')
                word = parse_word_guard(row['word_guard'], words, a5, tables)
            if not ram and 'word_resolved' in row and (row['word_resolved'] is not True or not word):
                raise ValueError('expected word_resolved: true with a word guard or word replay')
            if word and ('word_resolved' in row) != (bool(tables) or a5_disjoint(image, stack, word.exclusions, a5)):
                raise ValueError('word_resolved disagrees with the profile and word guard')
            sites[pc] = Site(size, entry, flow, target, mnemonic(text), candidates, 'complete' in row,
                             tables, 'conditional' in row, barriers, exclusions, guard, frame, word, replay, ram)
            end = pc + size
        except ValueError as e:
            raise ValueError(f'disasm line {n}: {e}') from e
    if not sites:
        raise ValueError('empty disassembly')
    dependencies = defaultdict(set)
    poll_branches = set()
    for pc, site in sites.items():
        ram = site.ram_replay
        proof = ram or (site.frame_guard and (site.frame_guard.without_bytes or site.frame_guard.stop))
        if proof and (proof.polls or ram and ram.fixed):
            check_replay_io(image, stack, a5, words, byte_values, proof.polls, ram.fixed if ram else ())
            for poll in proof.polls:
                check_poll(image, sites, poll, a5)
                poll_branches.add(poll.branch)
        if site.frame_guard:
            check_frame_guard(image, sites, pc, dependencies, stack, a5)
        if site.stack_replay or site.ram_replay:
            check_replay(image, sites, pc, dependencies)
        for table in site.tables:
            for call, _ in table.selector_origins:
                if call not in sites or sites[call].flow != 'call':
                    raise ValueError(f'selector origin at {call:#x} is not a decoded call')
            for at, _, _ in table.selector_writes:
                if not decoded(sites, at):
                    raise ValueError(f'selector write at {at:#x} is not a decoded instruction')
            for _, at, _ in table.transitions:
                if not decoded(sites, at):
                    raise ValueError(f'transition at {at:#x} is not a decoded instruction')
        for at, _ in site.barriers:
            if at not in sites or sites[at].flow != 'call':
                raise ValueError(f'preservation barrier at {at:#x} is not a decoded call')
        writes = site.a5_guard
        if site.word_guard:
            for read in site.word_guard.reads:
                if read.pc not in sites or sites[read.pc].flow != 'next':
                    raise ValueError(f'word read at {read.pc:#x} is not a straight-line instruction')
            if site.tables:
                check_selector_load(image, sites, pc, site)
            writes = site.word_guard.exclusions
        if writes:
            for write in writes.writes:
                if write.call not in sites or sites[write.call].flow != 'call':
                    raise ValueError(f'A5 write at {write.call:#x} is not a decoded call')
    if poll_branches:
        for pc, site in sites.items():
            if site.target in poll_branches or not poll_branches.isdisjoint(site.candidates):
                raise ValueError(f'transfer at {pc:#x} bypasses a poll test')
    if dependencies:
        check_guard_cycles(sites, dependencies)
    if table_ranges:
        # Tables can precede their users. Reject data counted as code, including
        # extension words of an instruction that starts just before a table.
        candidates = {to for site in sites.values() for to in site.candidates}
        for start, limit in sorted(table_ranges):
            for pc in range(start - MAX_SIZE + 2, limit, 2):
                if pc in sites and pc + sites[pc].size > start:
                    raise ValueError(f'disassembly at {pc:#x} overlaps table at {start:#x}')
                if pc >= start and pc in candidates:
                    raise ValueError(f'candidate {pc:#x} inside table at {start:#x}')
    return sites


def run(tool, args, image, stack=None, a5=None, words=None, byte_values=None):
    if tool.samefile(args.file):
        raise ValueError('the disassembler must not be the input file')
    command = [str(tool.absolute()), '--no-cache', '--raw', 'm68k']
    for mapping in args.map:
        command.extend(['--map', mapping])
    if args.base_address is not None:
        command.extend(['--base', args.base_address])
    for entry in args.entry:
        command.extend(['--entry', entry])
    if args.vectors is not None:
        command.extend(['--vectors', args.vectors])
    if stack is not None:
        command.extend(['--stack', args.stack])
    if a5 is not None:
        command.extend(['--a5', args.a5])
    if words:
        for spec in args.word:
            command.extend(['--word', spec])
    if byte_values:
        for spec in args.byte:
            command.extend(['--byte', spec])
    command.extend(['disasm', str(args.file.absolute()), '--json'])
    with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
        try:
            sites = parse(proc.stdout, image, stack, a5, words, byte_values)
        except ValueError as e:
            raise ValueError(f'{tool}: {e}') from e
        if proc.wait():
            raise ValueError(f'{tool}: disasm exited with {proc.returncode}')
    for pc in sorted(image.roots):
        if pc not in sites or (decoded(sites, pc) and not sites[pc].entry):
            raise ValueError(f'{tool}: missing disassembly root at {pc:#x}')
    return sites


def capstone_reference(image, pcs):
    try:
        import capstone as cs
    except ImportError as e:
        raise ValueError('--capstone needs the Python capstone package with M68K support') from e
    ref = {}
    try:
        decoder = cs.Cs(cs.CS_ARCH_M68K, cs.CS_MODE_BIG_ENDIAN | cs.CS_MODE_M68K_000)
        for pc in pcs:
            if pc in ref:
                continue
            code = image.code(pc)
            # Capstone can clip a truncated instruction's length to the buffer.
            # Request the full length but accept only bytes inside this mapping.
            insn = next(decoder.disasm_lite(code.ljust(MAX_SIZE, b'\0'), pc, count=1), None)
            if insn and insn[1] <= len(code) and insn[2] != 'dc.w':
                ref[pc] = (insn[1], mnemonic(insn[2]))
            else:
                ref[pc] = None
    except cs.CsError as e:
        raise ValueError(f'Capstone: {e}') from e
    return ref, cs.__version__


def reviewed_functions(path, image):
    raw = path.read_bytes()
    functions = set()
    for n, line in enumerate(raw.decode().splitlines(), 1):
        value = line.partition('#')[0].strip()
        if value:
            addr = number(value)
            image.check_entry(addr)
            if addr in functions:
                raise ValueError(f'{path}:{n}: duplicate reviewed function {addr:#x}')
            functions.add(addr)
    if not functions:
        raise ValueError(f'{path}: no reviewed functions')
    return functions, hashlib.sha256(raw).hexdigest()


def decoded(sites, pc):
    return pc in sites and sites[pc].flow != 'bad'


def resolved(sites, site):
    if site.target is not None:
        return decoded(sites, site.target)
    return site.complete and all(decoded(sites, to) for to in site.candidates)


def fixed_writes(ranges):
    return [dict(address=hex(lo), size=hi-lo) for lo, hi in ranges]


def a5_evidence(guard):
    evidence = dict(writes=[], fixed=fixed_writes(guard.fixed))
    if guard.ram:
        evidence['ram'] = True
    for w in guard.writes:
        item = dict(call=hex(w.call), offset=w.offset, size=w.size)
        if w.base is not None:
            item['base'] = hex(w.base)
        if w.assumed:
            item['assumed'] = True
        evidence['writes'].append(item)
    return evidence


def word_evidence(bound):
    return dict(address=hex(bound.address), maximum=bound.maximum, stride=bound.stride)


def replay_evidence(replay):
    crossings = [dict(call=hex(call), callee=hex(callee), depth=depth, outputs=list(map(list, outputs)))
                 for call, callee, depth, outputs in replay.crossings]
    result = dict(entry=hex(replay.entry), depth=replay.depth, steps=replay.steps, crossings=crossings)
    if replay.nested:
        result['nested'] = [dict(call=hex(at), callee=hex(to)) for at, to in replay.nested]
    return result


def poll_evidence(polls):
    return [dict(pc=hex(p.pc), branch=hex(p.branch), address=hex(p.address), size=p.size, zero=p.zero)
            for p in polls]


def grouped_obligations(groups):
    return [dict(callee=hex(to), register=reg, count=len(pcs), sites=list(map(hex, sorted(pcs))))
            for (to, reg), pcs in sorted(groups.items(), key=lambda x: (-len(x[1]), x[0]))]


def measure(image, sites, ref, reviewed, stack=None, a5=None, words=None, byte_values=None):
    totals = dict(attempts=len(sites), instructions=0, decoded_bytes=0, mapped_bytes=sum(m[2] for m in image.maps),
                  functions=0, bad=0, bad_bytes=0, direct=0, indirect=0, resolved=0,
                  direct_calls=0, indirect_calls=0, resolved_calls=0, branches=0, jumps=0,
                  resolved_direct=0, resolved_indirect=0, resolved_direct_calls=0, resolved_indirect_calls=0,
                  indirect_with_candidates=0, candidate_edges=0, table_sites=0, conditional_calls=0, stack_guarded_calls=0)
    if ref is not None:
        totals.update(capstone_both=0, capstone_only=0, tool_only=0, neither=0,
                      length_mismatches=0, mnemonic_mismatches=0, agreements=0, agreement_bytes=0)
    groups = {}

    def issue(cause, pc, detail=''):
        if cause not in groups:
            groups[cause] = dict(cause=cause, count=0, examples=[])
        group = groups[cause]
        group['count'] += 1
        if len(group['examples']) < 3:
            group['examples'].append(f'{pc:#x}{detail}')

    functions = []
    indirect = []
    contract_only = []
    replay_sites = []
    replay_steps = replay_depth = replay_crossings = replay_output_bytes = 0
    a5_guarded, a5_stack, a5_profile = [], [], []
    word_guarded, word_only = [], []
    ram_only, byte_only = [], []
    replay_polls, stopped_polls = set(), set()
    poll_replay_sites = poll_stop_sites = 0
    frame_sites, stream_sites = [], []
    obligations = defaultdict(set)
    blocked = defaultdict(set)
    candidates, tables, slots = set(), set(), set()
    for pc, site in sites.items():
        if site.flow == 'bad':
            totals['bad'] += 1
            totals['bad_bytes'] += site.size
            issue('bad opcode ' + image.code(pc)[:site.size].hex(), pc)
        else:
            totals['instructions'] += 1
            totals['decoded_bytes'] += site.size
            if site.entry:
                functions.append(pc)
        if site.flow in TRANSFERS:
            kind = 'indirect' if site.target is None else 'direct'
            totals[kind] += 1
            if site.flow == 'call':
                totals[kind + '_calls'] += 1
            else:
                totals['branches' if site.flow == 'branch' else 'jumps'] += 1
            ok = resolved(sites, site)
            if ok:
                totals['resolved'] += 1
                totals['resolved_' + kind] += 1
                if site.flow == 'call':
                    totals['resolved_calls'] += 1
                    totals['resolved_' + kind + '_calls'] += 1
            if site.target is None:
                evidence = dict(address=hex(pc), flow=site.flow, mnemonic=site.mnemonic,
                                candidates=list(map(hex, site.candidates)), complete=site.complete, resolved=ok)
                indirect.append(evidence)
                if site.conditional:
                    totals['conditional_calls'] += 1
                    evidence['conditional'] = True
                if site.stack_exclusions:
                    totals['stack_guarded_calls'] += 1
                    evidence['stack_exclusions'] = fixed_writes(site.stack_exclusions)
                    if image.initial_sp is not None:
                        evidence['conditional_min_low_if_high_is_vector_sp'] = conditional_floor(image, site.stack_exclusions)
                    if (stack is not None and stack_disjoint(stack, site.stack_exclusions)
                            and decoded(sites, site.candidates[0])):
                        evidence['stack_resolved'] = True
                        contract_only.append(evidence['address'])
                if site.stack_replay:
                    replay = site.stack_replay
                    if replay.bounds != stack:
                        raise ValueError('stack replay must be scored under its original --stack bounds')
                    replay_sites.append(evidence['address'])
                    replay_steps += replay.steps
                    replay_depth = max(replay_depth, replay.depth)
                    replay_crossings += len(replay.crossings)
                    replay_output_bytes += sum(hi - lo for c in replay.crossings for lo, hi in c.outputs)
                    evidence['stack_replay'] = replay_evidence(replay)
                    evidence['stack_resolved'] = True
                if site.ram_replay:
                    replay = site.ram_replay
                    if replay.bounds != stack or replay.base != a5:
                        raise ValueError('RAM replay must be scored under its original --stack and --a5')
                    for read in replay.reads:
                        check_byte_contract(read, byte_values)
                    reads = [dict(pc=hex(r.pc), address=hex(r.address), value=r.value) for r in replay.reads]
                    evidence['ram_replay'] = dict(replay_evidence(replay), base=hex(replay.base),
                                                  writes=fixed_writes(replay.writes), reads=reads, visits=replay.visits)
                    if replay.word_reads:
                        for read in replay.word_reads:
                            check_word_contract(read, words)
                        evidence['ram_replay']['word_reads'] = [dict(pc=hex(r.pc), **word_evidence(r))
                                                                for r in replay.word_reads]
                    if replay.joint:
                        definition, members = replay.joint
                        evidence['ram_replay']['joint'] = dict(definition=hex(definition), members=[
                            dict(call=hex(at), visits=n) for at, n in members])
                    if replay.polls or replay.fixed:
                        check_replay_io(image, stack, a5, words, byte_values, replay.polls, replay.fixed)
                    if replay.fixed:
                        evidence['ram_replay']['fixed'] = fixed_writes(replay.fixed)
                    if replay.polls:
                        evidence['ram_replay']['polls'] = poll_evidence(replay.polls)
                        replay_polls.update(p.pc for p in replay.polls)
                        poll_replay_sites += 1
                    grade = replay_grade(replay)
                    evidence[grade + '_resolved'] = True
                    if grade == 'word':
                        word_guarded.append(evidence['address'])
                    (byte_only if reads else word_only if replay.word_reads else ram_only).append(evidence['address'])
                if site.a5_guard:
                    a5_guarded.append(evidence['address'])
                    evidence['a5_guard'] = a5_evidence(site.a5_guard)
                    if a5_disjoint(image, stack, site.a5_guard, a5) and decoded(sites, site.candidates[0]):
                        evidence['a5_resolved'] = True
                        needs_profile = site.a5_guard.ram or any(w.assumed for w in site.a5_guard.writes)
                        (a5_profile if needs_profile else a5_stack).append(evidence['address'])
                if site.word_guard:
                    word_guarded.append(evidence['address'])
                    exclusions = site.word_guard.exclusions
                    guard = a5_evidence(exclusions) if exclusions else dict(writes=[], fixed=[])
                    guard['reads'] = [dict(pc=hex(r.pc), **word_evidence(r)) for r in site.word_guard.reads]
                    evidence['word_guard'] = guard
                    if (words and (not exclusions or a5_disjoint(image, stack, exclusions, a5))
                            and all(decoded(sites, to) for to in site.candidates)):
                        evidence['word_resolved'] = True
                        word_only.append(evidence['address'])
                if site.frame_guard:
                    frame_sites.append(evidence['address'])
                    frame = dict(crossings=[])
                    if site.frame_guard.stream:
                        stream_sites.append(evidence['address'])
                        frame['stream'] = True
                    if site.frame_guard.definition is not None:
                        frame['definition'] = hex(site.frame_guard.definition)
                    for field, stop in [('replay_stop', site.frame_guard.stop), ('without_bytes', site.frame_guard.without_bytes)]:
                        if stop:
                            frame[field] = dict(pc=hex(stop.pc), reason=stop.reason, calls=list(map(hex, stop.calls)))
                            if stop.need:
                                frame[field]['need'] = stop.need
                            if follow := stop.following:
                                if isinstance(follow, TrialFinish):
                                    extra = dict(steps=follow.steps, reached=list(map(hex, follow.reached)))
                                else:
                                    extra = dict(pc=hex(follow.pc), reason=follow.reason, calls=list(map(hex, follow.calls)))
                                    if follow.need:
                                        extra['need'] = follow.need
                                if follow.checked:
                                    extra['checked'] = follow.checked
                                if follow.offsets is not None:
                                    extra['offsets'] = follow.offsets
                                    frame[field]['if_argument_disjoint'] = extra
                                else:
                                    frame[field]['if_first_exit'] = extra
                            if stop.polls:
                                check_replay_io(image, stack, a5, words, byte_values, stop.polls)
                                frame[field]['polls'] = poll_evidence(stop.polls)
                                stopped_polls.update(p.pc for p in stop.polls)
                                poll_stop_sites += 1
                    for call, callee, reg in site.frame_guard.crossings:
                        frame['crossings'].append(dict(call=hex(call), callee=hex(callee), register=reg))
                        obligations[callee, reg].add(pc)
                    evidence['frame_guard'] = frame
                if site.barriers:
                    evidence['barriers'] = []
                    for at, reg in site.barriers:
                        prior = sites[at]
                        barrier = dict(call=hex(at), register=reg)
                        dest = prior.target
                        if dest is None and prior.complete and len(prior.candidates) == 1:
                            dest = prior.candidates[0]
                        if dest is not None:
                            barrier['callee'] = hex(dest)
                            blocked[dest, reg].add(pc)
                        evidence['barriers'].append(barrier)
                if site.candidates:
                    totals['indirect_with_candidates'] += 1
                    totals['candidate_edges'] += len(site.candidates)
                    candidates.update(site.candidates)
                if site.tables:
                    totals['table_sites'] += 1
                    evidence['tables'] = []
                for start, width, targets, state, origins, writes, transitions in site.tables:
                    table = dict(address=hex(start), width=width, targets=list(map(hex, targets)))
                    if state is not None:
                        table['state_word'] = state
                    if origins:
                        table['selector_origins'] = [dict(call=hex(at), offset=offset) for at, offset in origins]
                    if writes:
                        table['selector_writes'] = [dict(pc=hex(at), address=hex(cell), value=value)
                                                    for at, cell, value in writes]
                    if transitions:
                        table['transitions'] = [dict(slot=slot, pc=hex(at), value=value)
                                                for slot, at, value in transitions]
                    evidence['tables'].append(table)
                    # Shared tables and overlapping suffixes do not multiply slots.
                    tables.add((start, width))
                    slots.update((start + i * width, width) for i in range(len(targets)))
                    issue(f'{site.flow} table ({width}-byte slots)', pc, f' @ {start:#x} x {len(targets)}')
                if not site.candidates:
                    issue(f'indirect {site.flow}: {site.mnemonic}', pc)
                elif site.conditional:
                    issue('call if register preserved', pc, ' -> ' + evidence['candidates'][0])
                elif site.frame_guard:
                    issue('call if live frames are undisturbed', pc, ' -> ' + evidence['candidates'][0])
                elif site.stack_exclusions:
                    issue('call if fixed writes miss stack', pc, ' -> ' + evidence['candidates'][0])
                elif site.stack_replay:
                    issue('call under stack replay', pc, ' -> ' + evidence['candidates'][0])
                elif site.ram_replay:
                    cause = {'byte': 'call under byte contracts', 'word': 'call under word contracts',
                             'ram': 'call under A5 RAM replay'}[replay_grade(site.ram_replay)]
                    issue(cause, pc, ' -> ' + evidence['candidates'][0])
                elif site.a5_guard:
                    issue('call if A5 and fixed writes miss stack', pc, ' -> ' + evidence['candidates'][0])
                elif site.word_guard:
                    issue('call under word contracts', pc, ' -> ' + ', '.join(evidence['candidates'][:3]))
                elif not site.complete:
                    issue(f'indirect {site.flow} with candidates', pc, ' -> ' + ', '.join(evidence['candidates'][:3]))
                elif not ok:
                    missing = next(to for to in site.candidates if not decoded(sites, to))
                    reason = 'bad' if missing in sites else 'unreached'
                    issue(f'indirect {site.flow} to {reason} target', pc, f' -> {missing:#x}')
            elif not ok:
                target = site.target
                reason = ('odd' if target % 2 else 'unmapped' if not image.available(target) else
                          'bad' if target in sites else 'unreached')
                issue(f'{site.flow} to {reason} target', pc, f' -> {target:#x}')
        if ref is not None:
            if ref[pc] is None:
                if site.flow == 'bad':
                    totals['neither'] += 1
                else:
                    totals['tool_only'] += 1
                    issue(f'tool only: {site.mnemonic}', pc)
            elif site.flow == 'bad':
                totals['capstone_only'] += 1
                issue(f'Capstone only: {ref[pc][1]}', pc)
            else:
                size, name = ref[pc]
                totals['capstone_both'] += 1
                if size == site.size and name == site.mnemonic:
                    totals['agreements'] += 1
                    totals['agreement_bytes'] += size
                if size != site.size:
                    totals['length_mismatches'] += 1
                    issue(f'length: {site.mnemonic} {site.size} vs Capstone {size}', pc)
                if name != site.mnemonic:
                    totals['mnemonic_mismatches'] += 1
                    issue(f'mnemonic: {site.mnemonic} vs Capstone {name}', pc)
    totals['functions'] = len(functions)
    totals.update(distinct_candidates=len(candidates), tables=len(tables), table_slots=len(slots))
    totals['stack_resolved_calls'] = len(contract_only)
    totals.update(stack_replay_calls=len(replay_sites), stack_replay_crossings=replay_crossings)
    totals['frame_guarded_calls'] = len(frame_sites)
    totals.update(a5_guarded_calls=len(a5_guarded), a5_stack_resolved_calls=len(a5_stack),
                  a5_profile_resolved_calls=len(a5_profile), a5_resolved_calls=len(a5_stack) + len(a5_profile))
    totals['resolved_indirect_calls_under_stack'] = (totals['resolved_indirect_calls'] + len(contract_only)
                                                     + len(replay_sites) + len(a5_stack))
    combined = totals['resolved_indirect_calls_under_stack'] + len(a5_profile) + len(ram_only)
    if a5 is not None:
        totals['ram_resolved_calls'] = len(ram_only)
        totals['resolved_indirect_calls_under_profile'] = combined
        totals.update(poll_tests=len(replay_polls | stopped_polls),
                      poll_replay_tests=len(replay_polls), poll_replay_sites=poll_replay_sites,
                      poll_stop_tests=len(stopped_polls), poll_stop_sites=poll_stop_sites)
    if words:
        totals['word_resolved_calls'] = len(word_only)
        combined += len(word_only)
        totals['resolved_indirect_calls_under_words'] = combined
    if byte_values:
        totals['byte_resolved_calls'] = len(byte_only)
        totals['resolved_indirect_calls_under_bytes'] = combined + len(byte_only)
    for kind in ('direct', 'indirect'):
        totals['unresolved_' + kind] = totals[kind] - totals['resolved_' + kind]
        totals['unresolved_' + kind + '_calls'] = totals[kind + '_calls'] - totals['resolved_' + kind + '_calls']
    totals['unresolved'] = totals['unresolved_direct'] + totals['unresolved_indirect']
    if reviewed is not None:
        found = set(functions)
        matches = len(found & reviewed)
        totals.update(reviewed=len(reviewed), matched_functions=matches, recall=matches / len(reviewed),
                      precision=matches / len(found) if found else 0)
        for pc in sorted(reviewed - found):
            issue('missed reviewed function', pc)
        for pc in sorted(found - reviewed):
            issue('entry outside reviewed set', pc)
    frame_guards = dict(sites=frame_sites, stream_sites=stream_sites, obligations=grouped_obligations(obligations))
    result = dict(totals=totals, functions=list(map(hex, functions)), indirect=indirect,
                  blockers=grouped_obligations(blocked), frame_guards=frame_guards,
                  groups=sorted(groups.values(), key=lambda g: (-g['count'], g['cause'])))
    if image.initial_sp is not None:
        result['vector_initial_sp'] = hex(image.initial_sp)
    if stack is not None:
        low, high = stack
        result['stack'] = dict(source='--stack', profile=dict(low=hex(low), high=hex(high)), contract_only=contract_only)
        if replay_sites:
            result['stack']['replay'] = dict(sites=replay_sites, crossings=replay_crossings, steps=replay_steps,
                                           max_depth=replay_depth, output_bytes=replay_output_bytes)
    if a5_guarded or a5 is not None:
        result['a5'] = dict(guarded=a5_guarded, stack_only=a5_stack, profile_only=a5_profile)
        if a5 is not None:
            result['a5'].update(source='--a5', profile=hex(a5))
        if ram_only:
            result['a5']['ram_only'] = ram_only
    if words:
        result['words'] = dict(source='--word', profile=[word_evidence(w) for w in words.values()],
                               guarded=word_guarded, contract_only=word_only)
    if byte_values:
        profile = [dict(address=hex(b.address), value=b.value) for b in byte_values.values()]
        result['bytes'] = dict(source='--byte', profile=profile, contract_only=byte_only)
    return result


def covers(sites, pc):
    # Starts are even. A new bad PC can be inside a formerly decoded extension.
    return any(decoded(sites, at) and at + sites[at].size > pc for at in range(pc, pc - MAX_SIZE, -2))


def preserves_guard(before, after):
    # An assumed base cannot replace a proven one, even when the values agree.
    if not after.a5_guard and not after.stack_exclusions:
        return False
    fixed = after.a5_guard.fixed if after.a5_guard else after.stack_exclusions
    if any(not any(lo <= a and b <= hi for lo, hi in before.fixed) for a, b in fixed):
        return False
    if not after.a5_guard:
        return True
    if after.a5_guard.ram and not before.ram:
        return False
    return all(any(old.call == new.call and old.offset <= new.offset and new.offset + new.size <= old.offset + old.size
                   and (old.base is None or old.assumed or (new.base == old.base and not new.assumed))
                   for old in before.writes) for new in after.a5_guard.writes)


def compare(new, old, ref, reviewed):
    losses = defaultdict(list)
    for pc, before in old.items():
        after = new.get(pc)
        if before.flow == 'bad':
            if after is None and not covers(new, pc):
                losses['lost_attempts'].append(hex(pc))
            continue
        if not decoded(new, pc):
            losses['lost_instructions'].append(hex(pc))
        elif after.size != before.size and (ref is None or not ref[pc] or ref[pc][0] != after.size):
            losses['changed_lengths'].append(hex(pc))
        if before.entry and not (decoded(new, pc) and after.entry):
            losses['lost_functions'].append(hex(pc))
        if before.flow in TRANSFERS:
            lost = not after or after.flow != before.flow or (before.target is not None and before.target != after.target)
            if lost:
                losses['lost_transfers'].append(hex(pc))
            elif before.candidates and not set(before.candidates).issubset(after.candidates or (after.target,)):
                losses['lost_candidates'].append(hex(pc))
                lost = True
            elif before.candidates and not before.conditional and after.conditional:
                losses['weaker_evidence'].append(hex(pc))
            elif before.stack_exclusions and not resolved(new, after) and (not after.stack_exclusions or any(
                    not any(lo <= a and b <= hi for lo, hi in before.stack_exclusions)
                    for a, b in after.stack_exclusions)):
                losses['weaker_evidence'].append(hex(pc))
            elif before.a5_guard and not resolved(new, after) and not preserves_guard(before.a5_guard, after):
                losses['weaker_evidence'].append(hex(pc))
            if resolved(old, before) and (lost or not resolved(new, after)):
                losses['lost_resolved'].append(hex(pc))
            if before.tables:
                current = {table.address: table for table in after.tables} if after else {}
                for previous in before.tables:
                    table = current.get(previous.address)
                    if (not table or table.width != previous.width
                            or table.targets[:len(previous.targets)] != previous.targets):
                        losses['lost_tables'].append(hex(pc))
                        break
    for pc, site in new.items():
        if site.flow == 'bad':
            if covers(old, pc):
                losses['new_bad'].append(hex(pc))
            continue
        before = old.get(pc)
        if reviewed is not None and site.entry and pc not in reviewed and not (decoded(old, pc) and before.entry):
            losses['new_false_positives'].append(hex(pc))
        if ref is not None:
            if ref[pc] is None:
                if not decoded(old, pc):
                    losses['new_tool_only'].append(hex(pc))
            else:
                size, name = ref[pc]
                if site.size != size and (not decoded(old, pc) or before.size == size):
                    losses['new_length_mismatches'].append(hex(pc))
                if site.mnemonic != name and (not decoded(old, pc) or before.mnemonic == name):
                    losses['new_mnemonic_mismatches'].append(hex(pc))
    return dict(losses)


def compare_ghidra(sites, ref):
    """Keep independent discovery separate from SLEIGH decoding at a supplied PC."""
    listing, extra = ref['listing'], ref['extra']
    functions = {pc for pc, s in sites.items() if s.entry and s.flow != 'bad'}
    gh_functions = set(ref['functions'])
    ours = {pc for pc, s in sites.items() if s.flow != 'bad'}
    common = ours.intersection(listing)
    totals = dict(functions=len(gh_functions), common_functions=len(gh_functions & functions),
                  decompiled=len(gh_functions) - len(ref['failed']), instructions=len(listing),
                  common_instructions=len(common), listing_matches=0, sleigh_matches=0,
                  sleigh_missing=0, length_mismatches=0, mnemonic_mismatches=0,
                  direct_checked=0, direct_matches=0, direct_target_matches=0,
                  listing_direct_checked=0, listing_direct_matches=0, flow_kind_differences=0,
                  listing_indirect_edges=0, shared_listing_indirect_edges=0, decompiler_extra_cases=0,
                  decompiler_switches=len(ref['switches']), shared_indirect_sites=0,
                  proven_listing_indirect_edges=0, conditional_listing_indirect_edges=0,
                  stack_replay_listing_indirect_edges=0,
                  ram_replay_listing_indirect_edges=0, word_replay_listing_indirect_edges=0, byte_replay_listing_indirect_edges=0,
                  indirect_exact=0, indirect_edges=0, shared_indirect_edges=0, missing_indirect_edges=0)
    details = dict(only_ghidra_functions=sorted(gh_functions - functions),
                   only_tool_functions=sorted(functions - gh_functions),
                   only_ghidra_instructions=sorted(listing.keys() - ours),
                   only_tool_instructions=sorted(ours - listing.keys()))
    result = {k: list(map(hex, values)) for k, values in details.items()}
    differences, transfers, indirect = {}, {}, {}
    for pc, site in sites.items():
        if site.flow == 'bad':
            continue
        row = listing.get(pc) or extra.get(pc)
        if not row:
            totals['sleigh_missing'] += 1
            differences[hex(pc)] = dict(tool=[site.size, site.mnemonic], ghidra=None)
            continue
        size, name, kind, flows = row
        if (size, mnemonic(name)) == (site.size, site.mnemonic):
            totals['sleigh_matches'] += 1
            totals['listing_matches'] += pc in listing
        else:
            totals['length_mismatches'] += size != site.size
            totals['mnemonic_mismatches'] += mnemonic(name) != site.mnemonic
            differences[hex(pc)] = dict(tool=[site.size, site.mnemonic], ghidra=[size, name])
        if site.flow not in TRANSFERS:
            continue
        if site.target is not None:
            totals['direct_checked'] += 1
            totals['listing_direct_checked'] += pc in listing
            totals['direct_target_matches'] += flows == [site.target]
            totals['flow_kind_differences'] += kind != site.flow
            if kind == site.flow and flows == [site.target]:
                totals['direct_matches'] += 1
                totals['listing_direct_matches'] += pc in listing
            else:
                transfers[hex(pc)] = dict(tool=[site.flow, hex(site.target)], ghidra=[kind, list(map(hex, flows))])
            continue
        if pc not in listing:
            continue
        totals['shared_indirect_sites'] += 1
        # A high-level switch can also name a default reached by the bounds
        # check, not by the machine jump. Keep these two observations distinct.
        machine = set(flows)
        cases = set(ref['switches'].get(pc, ()))
        edges = machine | cases
        candidate = set(site.candidates)
        totals['listing_indirect_edges'] += len(machine)
        totals['shared_listing_indirect_edges'] += len(machine & candidate)
        if resolved(sites, site):
            totals['proven_listing_indirect_edges'] += len(machine & candidate)
        elif site.conditional:
            totals['conditional_listing_indirect_edges'] += len(machine & candidate)
        elif site.stack_replay:
            totals['stack_replay_listing_indirect_edges'] += len(machine & candidate)
        elif site.ram_replay:
            kind = replay_grade(site.ram_replay) + '_replay'
            totals[kind + '_listing_indirect_edges'] += len(machine & candidate)
        totals['decompiler_extra_cases'] += len(cases - machine)
        totals['indirect_edges'] += len(edges)
        totals['shared_indirect_edges'] += len(edges & candidate)
        totals['missing_indirect_edges'] += len(edges - candidate)
        totals['indirect_exact'] += bool(edges) and edges == candidate and resolved(sites, site)
        indirect[hex(pc)] = dict(flow=site.flow, ghidra=list(map(hex, sorted(edges))),
                                 listing_targets=list(map(hex, sorted(machine))),
                                 switch_cases=list(map(hex, sorted(cases))), tool=list(map(hex, site.candidates)),
                                 resolved=resolved(sites, site), conditional=site.conditional,
                                 decompiler=pc in ref['switches'])
        if site.stack_replay:
            indirect[hex(pc)]['stack_replay'] = True
        elif site.ram_replay:
            indirect[hex(pc)][replay_grade(site.ram_replay) + '_replay'] = True
    result.update(version=ref['version'], language=ref['language'], totals=totals,
                  decode_differences=differences, direct_differences=transfers, indirect=indirect)
    return result


def ghidra_gates(current, previous, old):
    """A shared reference can reveal changed decoding even when reach is unchanged."""
    losses = {}
    for key in ('decode_differences', 'direct_differences'):
        # A new PC is new evidence, not loss of an old match. Regressions at PCs
        # dropped entirely are caught by the normal per-site gates.
        changed = [pc for pc in current[key] if pc not in previous[key] and decoded(old, int(pc, 16))]
        if changed:
            losses['new_ghidra_' + key] = changed
    return losses


def report(result, metrics):
    totals = result['totals']
    base = result.get('base')

    def count(name):
        now = totals[name]
        if base and now != base['totals'][name]:
            return f"{base['totals'][name]} -> {now}"
        return str(now)

    print(f"Static disassembly: {count('instructions')} instructions, {count('decoded_bytes')} / "
          f"{count('mapped_bytes')} mapped bytes, {count('functions')} function entries, {count('bad')} bad")
    print(f"Transfers: {count('direct')} direct, {count('indirect')} indirect; {count('resolved')} resolved, "
          f"{count('unresolved')} unresolved")
    print(f"Direct: {count('resolved_direct')} resolved, {count('unresolved_direct')} unresolved")
    print(f"Indirect: {count('resolved_indirect')} resolved, {count('unresolved_indirect')} unresolved; "
          f"{count('indirect_with_candidates')} sites with {count('candidate_edges')} candidate edges "
          f"to {count('distinct_candidates')} distinct targets")
    if totals['conditional_calls']:
        print(f"Conditional calls: {count('conditional_calls')} (not counted as resolved)")
    if totals['frame_guarded_calls']:
        print(f"Calls conditional on live-frame noninterference: {count('frame_guarded_calls')} "
              f"({len(result['frame_guards']['stream_sites'])} stream; may overlap conditional calls; not scored)")
    if totals['stack_guarded_calls']:
        print(f"Calls conditional on fixed writes missing the stack: {count('stack_guarded_calls')} (strictly unresolved)")
    if totals['a5_guarded_calls']:
        print(f"Calls guarded by A5 writes: {count('a5_guarded_calls')} (strictly unresolved)")
    if 'vector_initial_sp' in result:
        print(f"Vector slot 0: initial SP {result['vector_initial_sp']} (not a stack bound)")
    if 'stack' in result:
        profile = result['stack']['profile']
        print(f"Assuming live stack bytes in [{profile['low']}, {profile['high']}): "
              f"{totals['stack_resolved_calls']} fixed-only, {totals['stack_replay_calls']} replay and "
              f"{totals['a5_stack_resolved_calls']} proven-A5 additional calls, "
              f"{totals['resolved_indirect_calls_under_stack']}/{totals['indirect_calls']} indirect calls resolved "
              f"under this assumption (not gated)")
    if 'resolved_indirect_calls_under_profile' in totals:
        print(f"Assuming A5={result['a5']['profile']} and coherent RAM at marked writes: "
              f"{totals['a5_profile_resolved_calls']} guarded and {totals['ram_resolved_calls']} RAM replay additional calls, "
              f"{totals['resolved_indirect_calls_under_profile']}/{totals['indirect_calls']} indirect calls resolved "
              f"under the supplied profile (not gated)")
    if 'words' in result:
        print(f"Assuming {len(result['words']['profile'])} word contracts: {totals['word_resolved_calls']} additional calls, "
              f"{totals['resolved_indirect_calls_under_words']}/{totals['indirect_calls']} indirect calls resolved "
              f"under the supplied stack, A5 and word contracts (not gated)")
    if 'bytes' in result:
        count_bytes = len(result['bytes']['profile'])
        print(f"Assuming {count_bytes} byte contract{'s' if count_bytes != 1 else ''}: {totals['byte_resolved_calls']} additional calls, "
              f"{totals['resolved_indirect_calls_under_bytes']}/{totals['indirect_calls']} indirect calls resolved "
              f"under all supplied assumptions (not gated)")
    if result['blockers']:
        print('Unproven preservation at known callees (affected sites): ' + ', '.join(
            f"{b['callee']} {b['register']} ({b['count']})" for b in result['blockers'][:5]))
    print(f"Calls: {count('direct_calls')} direct, {count('indirect_calls')} indirect, {count('resolved_calls')} resolved "
          f"({count('resolved_direct_calls')} direct, {count('resolved_indirect_calls')} indirect)")
    print(f"Tables: {count('tables')} tables, {count('table_slots')} slots, {count('table_sites')} sites")
    if 'agreements' in totals:
        print(f"Capstone: {count('agreements')} length + mnemonic agreements of {count('capstone_both')} both decoded, "
              f"{count('length_mismatches')} length and {count('mnemonic_mismatches')} mnemonic mismatches; "
              f"{count('tool_only')} tool only, {count('capstone_only')} Capstone only, {count('neither')} neither")
    if 'ghidra' in result:
        gh = result['ghidra']
        g = gh['totals']
        print(f"Ghidra {gh['version']} ({gh['language']}), independent discovery: "
              f"{g['common_functions']} shared function starts of {g['functions']}, "
              f"{g['common_instructions']} shared PCs of {g['instructions']}; "
              f"{g['decompiled']} decompiled functions")
        print(f"Ghidra SLEIGH at tool PCs: {g['sleigh_matches']} length + mnemonic matches, "
              f"{g['sleigh_missing']} missing, {g['length_mismatches']} length and "
              f"{g['mnemonic_mismatches']} mnemonic differences; "
              f"{g['direct_target_matches']}/{g['direct_checked']} direct destinations agree, "
              f"{g['flow_kind_differences']} flow-kind differences")
        print(f"Ghidra indirect edges on shared PCs: "
              f"{g['shared_listing_indirect_edges']}/{g['listing_indirect_edges']} listing edges in tool candidate sets; "
              f"{g['proven_listing_indirect_edges']} in resolved sets, "
              f"{g['conditional_listing_indirect_edges']} conditional on preservation, "
              f"{g['stack_replay_listing_indirect_edges']} under stack replay, "
              f"{g['ram_replay_listing_indirect_edges']} under A5 RAM replay, "
              f"{g['word_replay_listing_indirect_edges']} under word replay, "
              f"{g['byte_replay_listing_indirect_edges']} with byte contracts; "
              f"{g['decompiler_extra_cases']} additional decompiler cases")
        for key in ('only_ghidra_functions', 'only_tool_functions', 'decode_differences', 'direct_differences'):
            if gh[key]:
                print(f"  {key}: {len(gh[key])} ({', '.join(list(gh[key])[:3])})")
    if 'reviewed' in totals:
        print(f"Reviewed: {count('matched_functions')} / {count('reviewed')}, precision {count('precision')}, recall {count('recall')}")
    for group in result['groups'][:10]:
        print(f"{group['count']:6}  {group['cause']}: {', '.join(group['examples'])}")
    for name, pcs in result['regressions'].items():
        print(f"{name}: {len(pcs)} ({', '.join(pcs[:3])})")
    print('GATE: ' + ('FAIL: ' + ', '.join(result['failures']) if result['failures'] else 'pass'))
    if metrics:
        for name, value in totals.items():
            print(f'METRIC {name}={value}')
        if 'ghidra' in result:
            for name, value in result['ghidra']['totals'].items():
                print(f'METRIC ghidra_{name}={value}')
        if base:
            print(f"METRIC regressions={len(result['regressions'])}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('tool', type=Path, metavar='TOOL')
    parser.add_argument('file', type=Path, metavar='FILE')
    layout = parser.add_mutually_exclusive_group()
    layout.add_argument('--map', action='append', default=[], metavar='OFFSET:ADDR:SIZE')
    layout.add_argument('--base-address', metavar='ADDR')
    parser.add_argument('--entry', action='append', default=[], metavar='ADDR')
    parser.add_argument('--vectors', metavar='ADDR[:COUNT]')
    parser.add_argument('--stack', metavar='LOW:HIGH', help='assume all live stack bytes in this even, non-ROM interval')
    parser.add_argument('--a5', metavar='ADDRESS', help='assume this 32-bit A5 value and coherent RAM at marked writes')
    parser.add_argument('--word', action='append', default=[], metavar='ADDRESS:MAX:STRIDE',
                        help='assume reads of this RAM word are in 0..MAX in steps of 1 or 2 (repeatable)')
    parser.add_argument('--byte', action='append', default=[], metavar='ADDRESS:VALUE',
                        help='assume each 8-bit read of this RAM byte returns VALUE (0..255, repeatable)')
    parser.add_argument('--base', type=Path, metavar='OLD_TOOL')
    parser.add_argument('--functions', type=Path, metavar='PATH', help='one reviewed address per line, # comments allowed')
    parser.add_argument('--json', type=Path, metavar='PATH')
    parser.add_argument('--metrics', action='store_true')
    parser.add_argument('--capstone', action='store_true')
    parser.add_argument('--ghidra', nargs='?', const='', metavar='CAPTURE',
                        help='analyze in Ghidra; optionally save or reuse a layout-bound reference')
    args = parser.parse_args()
    try:
        capture = Path(args.ghidra) if args.ghidra else None
        if args.json and capture and args.json.resolve() == capture.resolve():
            raise ValueError('--json must not overwrite the Ghidra capture')
        if args.json and args.json.exists() and any(args.json.samefile(p) for p in
                                                    (args.file, args.tool, args.base, args.functions, capture) if p and p.exists()):
            raise ValueError('--json must not overwrite an input')
        image = Image(args.file.read_bytes(), args)
        stack = stack_bounds(args.stack, image)
        a5 = number(args.a5) if args.a5 is not None else None
        if a5 is not None and a5 >= 2**32:
            raise ValueError('expected 32-bit --a5 address')
        words = word_bounds(args.word, image, stack)
        values = byte_values(args.byte, image, stack, words)
        result = dict(input=image.layout, tool=str(args.tool), regressions={})
        ghidra = None
        if args.ghidra is not None:
            from compare import ghidra_rom
            ghidra = ghidra_rom.reference(image, capture)
        reviewed = ref = None
        if args.functions:
            reviewed, result['functions_sha256'] = reviewed_functions(args.functions, image)
        new = run(args.tool, args, image, stack, a5, words, values)
        old = run(args.base, args, image) if args.base else {}
        if args.capstone:
            ref, result['capstone_version'] = capstone_reference(image, chain(new, old))
        result.update(measure(image, new, ref, reviewed, stack, a5, words, values))
        if args.base:
            result['base'] = dict(tool=str(args.base), **measure(image, old, ref, reviewed))
            result['regressions'] = compare(new, old, ref, reviewed)
        if ghidra:
            result['ghidra'] = compare_ghidra(new, ghidra)
            if args.base:
                result['base']['ghidra'] = compare_ghidra(old, ghidra)
                result['regressions'].update(ghidra_gates(result['ghidra'], result['base']['ghidra'], old))
        result['failures'] = list(result['regressions'])
        if not result['totals']['instructions']:
            result['failures'].append('no decoded instructions')
        if args.json:
            args.json.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
        report(result, args.metrics)
        return int(bool(result['failures']))
    except (OSError, ValueError) as e:
        parser.error(str(e))


if __name__ == '__main__':
    sys.exit(main())
