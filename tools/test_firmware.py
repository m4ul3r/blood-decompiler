"""Exercise static coverage with synthetic M68000 banks and controlled JSON Lines."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

import firmware as fw
from compare import ghidra_rom


def image(data, *maps):
    return fw.Image(bytes.fromhex(data), SimpleNamespace(map=maps, entry=[], vectors=None, base_address=None))


def row(pc, flow='next', text='nop', size=2, target=None, entry=False):
    return dict(address=hex(pc), flow=flow, text=text, size=size, entry=entry,
                target=hex(target) if target is not None else None)


def parse(rom, *rows):
    return fw.parse(map(json.dumps, rows), rom)


class Coverage(unittest.TestCase):
    def test_banks_mirrors_bad_and_unresolved_edges(self):
        rom = image('4e75 aa 6100 000e 4e90 6006 6708 4e75',
                    '3:0x10:12', '0:0x20:3', '0:0x30:2')
        sites = parse(rom, row(0x10, 'call', 'bsr.w $20', 4, 0x20, True),
                      row(0x14, 'call', 'jsr (a0)'), row(0x16, 'jump', 'bra.b $1e', target=0x1e),
                      row(0x18, 'branch', 'beq.b $22', target=0x22, entry=True),
                      row(0x1a, 'return', 'rts'), row(0x20, 'return', 'rts', entry=True),
                      row(0x22, 'bad', '(bad)', 1, entry=True), row(0x30, 'return', 'rts', entry=True))
        result = fw.measure(rom, sites, None, {0x10, 0x20, 0x1a})
        totals = result['totals']
        self.assertEqual(result['functions'], ['0x10', '0x18', '0x20', '0x30'])
        self.assertEqual(totals['recall'], 2 / 3)
        self.assertEqual(totals['precision'], 1 / 2)
        self.assertEqual((totals['mapped_bytes'], totals['decoded_bytes'], totals['bad_bytes']), (17, 16, 1))
        self.assertEqual((totals['direct'], totals['indirect'], totals['resolved'], totals['unresolved']), (3, 1, 1, 3))
        self.assertEqual((totals['direct_calls'], totals['indirect_calls'], totals['resolved_calls']), (1, 1, 1))
        issues = {g['cause']: g['examples'] for g in result['groups']}
        self.assertEqual(issues['bad opcode aa'], ['0x22'])
        self.assertEqual(issues['jump to unmapped target'], ['0x16 -> 0x1e'])
        self.assertEqual(issues['branch to bad target'], ['0x18 -> 0x22'])

    def test_no_credit_for_transfers_to_instruction_interiors_or_odd_pcs(self):
        rom = image('6100 0000 6601 4e75')
        sites = parse(rom, row(0, 'call', 'bsr.w $2', 4, 2, True),
                      row(4, 'branch', 'bne.b $7', target=7), row(6, 'return', 'rts'))
        result = fw.measure(rom, sites, None, None)
        self.assertEqual(result['totals']['resolved'], 0)
        self.assertEqual(result['totals']['unresolved_direct'], 2)

    def test_conditional_calls_never_count_as_resolved_or_replace_stronger_evidence(self):
        rom = image('4e92 4e75')
        site = dict(row(0, 'call', 'jsr (a2)', entry=True), candidates=['0x2'])
        end = row(2, 'return', 'rts', entry=True)
        current = parse(rom, dict(site, conditional=True), end)
        measured = fw.measure(rom, current, None, None)
        self.assertEqual(measured['totals']['conditional_calls'], 1)
        self.assertEqual(measured['totals']['resolved_indirect_calls'], 0)
        self.assertTrue(measured['indirect'][0]['conditional'])
        reference = dict(version='example', language=ghidra_rom.LANGUAGE, functions=[0, 2], failed=[],
                         listing={0: [2, 'jsr', 'call', [2]], 2: [2, 'rts', '', []]}, extra={}, switches={})
        edges = fw.compare_ghidra(current, reference)['totals']
        self.assertEqual(edges['conditional_listing_indirect_edges'], 1)
        self.assertEqual(edges['proven_listing_indirect_edges'], 0)
        self.assertEqual(fw.compare(current, parse(rom, site, end), None, None), {'weaker_evidence': ['0x0']})
        for bad in [dict(site, complete=True), dict(site, flow='jump'), dict(site, candidates=[])]:
            with self.assertRaises(ValueError):
                parse(rom, dict(bad, conditional=True), end)

    def test_call_barriers_are_obligations_not_proofs_or_indirect_edges(self):
        rom = image('6104 6102 4e92 4e75')
        first = row(0, 'call', 'bsr.b $6', target=6, entry=True)
        second = row(2, 'call', 'bsr.b $6', target=6)
        end = row(6, 'return', 'rts', entry=True)
        calls = [dict(call=hex(pc), register='a2') for pc in (0, 2)]
        site = dict(row(4, 'call', 'jsr (a2)'), barriers=calls)
        result = fw.measure(rom, parse(rom, first, second, site, end), None, None)
        self.assertEqual(result['blockers'], [dict(callee='0x6', register='a2', count=1, sites=['0x4'])])
        self.assertEqual(result['totals']['resolved_indirect_calls'], 0)
        self.assertEqual(result['totals']['candidate_edges'], 0)
        for bad in [[], calls[::-1], [calls[0]] * 2, [dict(call='0x6', register='a2')],
                    [dict(call='0x0', register='a7')]]:
            with self.assertRaises(ValueError):
                parse(rom, first, second, dict(site, barriers=bad), end)

    def test_frame_guard_rejects_malformed_or_unfounded_crossings(self):
        # bsr.s $6; jsr (a2); rts; rts; dc.w -2
        rom = image('6104 4e92 4e75 4e75 fffe')
        first = row(0, 'call', 'bsr.b $6', target=6, entry=True)
        call = dict(row(2, 'call', 'jsr (a2)'), candidates=['0x4'])
        end, callee = [row(pc, 'return', 'rts', entry=True) for pc in (4, 6)]
        crossing = dict(call='0x0', callee='0x6', register='a2')
        guard = dict(crossings=[crossing])
        valid = dict(call, frame_guard=guard)
        table = dict(address='0x8', width=2, targets=['0x4'])
        fixed = [dict(address='0x100', size=2)]
        a5 = dict(writes=[dict(call='0x0', offset=-4, size=2)], fixed=[])
        sites = parse(rom, first, valid, end, callee)
        for stronger in [dict(call, stack_exclusions=fixed), dict(call, a5_guard=a5)]:
            before = parse(rom, first, stronger, end, callee)
            self.assertEqual(fw.compare(sites, before, None, None), {'weaker_evidence': ['0x2']})
        invalid = [dict(valid, complete=True), dict(valid, flow='jump'), dict(valid, candidates=['0x4', '0x6']),
                   dict(valid, stack_exclusions=fixed), dict(valid, a5_guard=a5), dict(valid, tables=[table]),
                   dict(row(2, 'call', 'bsr.b $6', target=6), frame_guard=guard)]
        guards = [None, [], {}, dict(guard, extra=1), dict(stream=True)]
        guards.extend(dict(guard, stream=v) for v in [False, None, 1, 'true'])
        guards.extend(dict(guard, definition=v) for v in ['0x0', '0x2', '0x4', '0x8', 0, None])
        guards.extend(dict(crossings=v) for v in [
            None, {}, [], [None], [{}], [dict(crossing, extra=1)], [crossing, dict(crossing, call='0x00')],
            [crossing, dict(crossing, register='a1')], [dict(crossing, call='0x4')], [dict(crossing, call='0x8')],
            [dict(crossing, call=0)], [dict(crossing, callee='0x4')], [dict(crossing, callee='0x100000000')]])
        guards.extend(dict(crossings=[dict(crossing, register=v)]) for v in ['a7', 'd0', 'A2', 2, None])
        invalid.extend(dict(call, frame_guard=v) for v in guards)
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(rom, first, bad, end, callee)
        prior = dict(row(0, 'call', 'jsr (a0)', entry=True), candidates=['0x6'])
        for bad in [prior, dict(prior, conditional=True), dict(prior, candidates=['0x4'], complete=True),
                    dict(prior, candidates=['0x4', '0x6'], complete=True),
                    dict(prior, tables=[dict(table, targets=['0x6'])], complete=True)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(rom, bad, valid, end, callee)
        for tail in [[end], [end, dict(callee, entry=False)], [end, row(6, 'bad', '(bad)', entry=True)],
                     [callee], [dict(end, entry=False), callee]]:
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                parse(rom, first, valid, *tail)

    def test_stopped_replay_keeps_the_actual_call_chain_but_earns_no_credit(self):
        rom = image('6104 4e92 4e75 4250 4e75')
        stop = dict(pc='0x6', reason='unknown store', calls=['0x0'])
        frame = dict(crossings=[dict(call='0x0', callee='0x6', register='a2')])
        stack = (0x100, 0x200)

        def check(s, bounds=stack):
            rows = [row(0, 'call', 'bsr.b $6', target=6, entry=True),
                    dict(row(2, 'call', 'jsr (a2)'), candidates=['0x4'], frame_guard=dict(frame, replay_stop=s)),
                    row(4, 'return', 'rts', entry=True), row(6, text='clr.w (a0)', entry=True), row(8, 'return', 'rts')]
            return fw.parse(map(json.dumps, rows), rom, bounds)

        result = fw.measure(rom, check(stop), None, None, stack)
        self.assertEqual(result['indirect'][0]['frame_guard']['replay_stop'], stop)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_stack'], 0)
        for bad in [None, dict(stop, calls=['0x6']), dict(stop, pc=None), dict(stop, reason=''), dict(stop, calls=None)]:
            with self.assertRaises(ValueError):
                check(bad)
        with self.assertRaises(ValueError):
            check(stop, None)

    def test_excluded_byte_path_reports_the_unsampled_blocker_but_never_scores_it(self):
        rom = image('4a15 6604 6106 4e92 4e75 4e71 4250 4e75')
        stop = dict(pc='0x6', reason='no witnessed caller path', calls=[])
        other = dict(pc='0xc', reason='unknown store', calls=['0x4'])
        guard = dict(crossings=[dict(call='0x4', callee='0xc', register='a2')],
                     replay_stop=stop, without_bytes=other)
        stack = (0x100, 0x200)
        values = fw.byte_values(['128:1'], rom, stack, None)

        def check(frame, samples=values):
            rows = [row(0, text='tst.b (a5)', entry=True), row(2, 'branch', 'bne.b $8', target=8),
                    row(4, 'call', 'bsr.b $c', target=12),
                    dict(row(6, 'call', 'jsr (a2)'), candidates=['0x8'], frame_guard=frame),
                    row(8, 'return', 'rts', entry=True), row(12, text='clr.w (a0)', entry=True), row(14, 'return', 'rts')]
            return fw.parse(map(json.dumps, rows), rom, stack, 128, None, samples)

        result = fw.measure(rom, check(guard), None, None, stack, 128, None, values)
        self.assertEqual(result['indirect'][0]['frame_guard'], guard)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_bytes'], 0)
        for bad in [dict(guard, replay_stop=other), dict(guard, without_bytes=dict(other, calls=['0xc'])),
                    dict(guard, without_bytes=stop), dict(guard, replay_stop=dict(stop, pc='0x4'))]:
            with self.assertRaises(ValueError):
                check(bad)
        with self.assertRaises(ValueError):
            check(guard, None)

    def test_missing_record_bound_checks_the_probe_and_physical_limit_without_scoring_the_exit(self):
        rom = image('6104 4e92 4e75 4a11 6708 5246 43e9 0006 60f4 4211 4210 4e75')
        stack = (0x1000100, 0x1000200)
        need = dict(kind='record', test='0x6', cursor='a1', counter='d6', stride=6,
                    first='0xe0', width=1, room=32, last_disjoint_skip=5)
        follow = dict(pc='0x14', reason='another writer', calls=['0x0'])

        def check(bound, following=follow, base=0x80):
            stop = dict(pc='0x12', reason='no known terminator', calls=['0x0'], need=bound, if_first_exit=following)
            guard = dict(crossings=[dict(call='0x0', callee='0x6', register='a2')], replay_stop=stop)
            rows = [row(0, 'call', 'bsr.b $6', target=6, entry=True),
                    dict(row(2, 'call', 'jsr (a2)'), candidates=['0x4'], frame_guard=guard),
                    row(4, 'return', 'rts', entry=True), row(6, text='tst.b (a1)', entry=True),
                    row(8, 'branch', 'beq.b $12', target=18), row(10, text='addq.w #1,d6'),
                    row(12, text='lea 6(a1),a1', size=4), row(16, 'jump', 'bra.b $6', target=6),
                    row(18, text='clr.b (a1)'), row(20, text='clr.b (a0)'), row(22, 'return', 'rts')]
            return fw.parse(map(json.dumps, rows), rom, stack, base)

        result = fw.measure(rom, check(need), None, None, stack, 0x80)
        stop = result['indirect'][0]['frame_guard']['replay_stop']
        self.assertEqual((stop['need'], stop['if_first_exit']), (need, follow))
        self.assertEqual(result['totals']['resolved_indirect_calls_under_profile'], 0)
        finished = dict(steps=33, reached=['0x2'])
        result = fw.measure(rom, check(need, finished), None, None, stack, 0x80)
        self.assertEqual(result['indirect'][0]['frame_guard']['replay_stop']['if_first_exit'], finished)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_profile'], 0)
        for bad in [dict(finished, reached=xs) for xs in [[], ['0x0'], ['0x2', '0x4'], ['0x2', '0x2']]] + [
                dict(finished, steps=True), dict(finished, steps=0), dict(finished, pc='0x2'),
                dict(finished, steps=2**21), dict(finished, resolved=True)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(need, bad)
        for bad in [dict(need, test='0x8'), dict(need, cursor='a2'), dict(need, counter='d5'),
                    dict(need, stride=5), dict(need, width=True), dict(need, room=33),
                    dict(need, last_disjoint_skip=6), dict(need, first='0x10000e0'), dict(need, complete=True)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(bad)
        for bad in [dict(follow, calls=['0x4']), dict(follow, pc='0x12'), dict(follow, pc='0x13'),
                    dict(follow, need=need), dict(follow, resolved=True)]:
            with self.assertRaises(ValueError):
                check(need, bad)
        with self.assertRaises(ValueError):
            check(need, base=None)

    def test_trial_observations_use_actual_copy_and_index_widths_not_the_listing_text(self):
        # A byte-copy DBF; a word store through D2.W; another store through D2.L.
        rom = image('10d9 51c9 fffc 3180 2000 3180 2800 4e75')
        rows = [row(0, text='move.b (a1)+,(a0)+', entry=True), row(2, 'branch', 'dbf d1,$0', 4, 0),
                row(6, text='move.w d0,0(a0,d2.w)', size=4), row(10, text='move.w d0,0(a0,d2.w)', size=4),
                row(14, 'return', 'rts')]
        sites = parse(rom, *rows)
        copy = dict(kind='copy_bytes', pc='0x2', min=1, max=6)
        index = dict(kind='word_index', pc='0x6', min=0, max=4)
        fw.check_trial_bounds(rom, sites, [copy, index], 0x2000)
        for bad in [[index, copy], [copy, copy], [dict(copy, max=65536)], [dict(index, max=32768)],
                    [dict(index, pc='0xa')], [dict(index, pc='0x2')], [dict(copy, pc='0x6')],
                    [dict(copy, min=-1)], [dict(index, max=True)], [dict(copy, resolved=True)]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                fw.check_trial_bounds(rom, sites, bad, 0x2000)
        with self.assertRaises(ValueError):
            fw.check_trial_bounds(image('10d8 51c9 fffc 3180 2000 3180 2800 4e75'), sites, [copy], 0x2000)
        with self.assertRaises(ValueError):
            fw.check_trial_bounds(rom, sites, [index], None)

    def test_local_padding_room_and_incoming_pointer_are_distinct_non_scoring_obligations(self):
        rom = image('6104 4e92 4e75 6004 12fc 0030 5382 6cf8 4210 4e75')
        stack = (0x100, 0x200)
        pad = dict(kind='padding', entry='0x0', store='0x8', test='0xc', counter='d2',
                   cursor='a1', first=-12, last=-10, room=6)
        arg = dict(kind='argument', entry='0x0', slot=4, offset=-2, width=1, sp=-12)

        def check(need):
            stop = dict(pc='0xe' if need['kind'] == 'padding' else '0x10', reason='unknown', calls=['0x0'], need=need)
            guard = dict(crossings=[dict(call='0x0', callee='0x6', register='a2')], replay_stop=stop)
            rows = [row(0, 'call', 'bsr.b $6', target=6, entry=True),
                    dict(row(2, 'call', 'jsr (a2)'), candidates=['0x4'], frame_guard=guard),
                    row(4, 'return', 'rts', entry=True), row(6, 'jump', 'bra.b $c', target=12, entry=True),
                    row(8, text='move.b #48,(a1)+', size=4), row(12, text='subq.l #1,d2'),
                    row(14, 'branch', 'bge.b $8', target=8), row(16, text='clr.b (a0)'), row(18, 'return', 'rts')]
            return fw.parse(map(json.dumps, rows), rom, stack)

        for condition in pad, arg:
            result = fw.measure(rom, check(condition), None, None, stack)
            self.assertEqual(result['indirect'][0]['frame_guard']['replay_stop']['need'], condition)
            self.assertEqual(result['totals']['resolved_indirect_calls_under_stack'], 0)
        for bad in [dict(pad, counter='d3'), dict(pad, cursor='a0'), dict(pad, room=11),
                    dict(pad, first=-9), dict(pad, store='0x6'), dict(arg, entry='0x2'),
                    dict(arg, offset=False), dict(arg, slot=2), dict(arg, sp=-7), dict(arg, width=3)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(bad)

    def test_argument_diagnostic_covers_its_original_write_and_never_proves_a_target(self):
        rom = image('6104 4e92 4e75 3140 fffe 4214 4e75')
        need = dict(kind='argument', entry='0x0', slot=4, offset=-2, width=2, sp=-8)
        follow = dict(pc='0xa', reason='unknown destination', calls=['0x0'], offsets=[-2, 3])
        stack = (0x100, 0x200)

        def check(**other):
            stop = dict(pc='0x6', reason='argument', calls=['0x0'], need=need, **other)
            guard = dict(crossings=[dict(call='0x0', callee='0x6', register='a2')], replay_stop=stop)
            rows = [row(0, 'call', 'bsr.b $6', target=6, entry=True),
                    dict(row(2, 'call', 'jsr (a2)'), candidates=['0x4'], frame_guard=guard),
                    row(4, 'return', 'rts', entry=True), row(6, text='move.w d0,-2(a0)', size=4, entry=True),
                    row(10, text='clr.b (a4)'), row(12, 'return', 'rts')]
            return fw.parse(map(json.dumps, rows), rom, stack)

        result = fw.measure(rom, check(if_argument_disjoint=follow), None, None, stack)
        self.assertEqual(result['indirect'][0]['frame_guard']['replay_stop']['if_argument_disjoint'], follow)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_stack'], 0)
        for bad in [dict(follow, offsets=x) for x in (None, [], [-1, 0], [-2, -1], [-2, True], [-65537, 3])] + [
                dict(follow, pc='0x6'), dict(follow, pc='0x8'), dict(follow, calls=['0xa']), dict(follow, complete=True)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(if_argument_disjoint=bad)
        with self.assertRaises(ValueError):
            check(if_first_exit=follow)
        with self.assertRaises(ValueError):
            check(if_argument_disjoint=follow, if_first_exit=follow)

    def test_a_negative_count_preserves_its_reload_only_up_to_the_nearer_boundary(self):
        # A disjoint-output question reaches MOVE.L -8(A6),D2;
        # BRA test; MOVE.B #48,(A1)+; ADDQ.L #1,D2; BNE store; reload D0.
        rom = image('6104 4e92 4e75 4210 242e fff8 6004 12fc 0030 5282 66f8 202e fff8 4e75')
        need = dict(kind='argument', entry='0x0', slot=4, offset=0, width=1, sp=-24)
        reload = dict(load='0x8', reload='0x16', slot=-12, min_to_preserve=-7)
        span = dict(min=-(1 << 31), max=-1, min_for_room=-15, reread=reload)
        pad = dict(kind='padding', entry='0x0', store='0xe', test='0x12', counter='d2',
                   cursor='a1', first=-20, last=-18, room=14, negative=span)
        stack = (256, 512)

        def check(bound, code=rom):
            later = dict(pc='0x14', reason='need a lower bound', calls=['0x0'], offsets=[0, 1], need=bound)
            stop = dict(pc='0x6', reason='argument', calls=['0x0'], need=need, if_argument_disjoint=later)
            guard = dict(crossings=[dict(call='0x0', callee='0x6', register='a2')], replay_stop=stop)
            rows = [row(0, 'call', 'bsr.b $6', target=6, entry=True),
                    dict(row(2, 'call', 'jsr (a2)'), candidates=['0x4'], frame_guard=guard),
                    row(4, 'return', 'rts', entry=True), row(6, text='clr.b (a0)', entry=True),
                    row(8, text='move.l -8(a6),d2', size=4), row(12, 'jump', 'bra.b $12', target=18),
                    row(14, text='move.b #48,(a1)+', size=4), row(18, text='addq.l #1,d2'),
                    row(20, 'branch', 'bne.b $e', target=14), row(22, text='move.l -8(a6),d0', size=4),
                    row(26, 'return', 'rts')]
            return fw.parse(map(json.dumps, rows), code, stack)

        result = fw.measure(rom, check(pad), None, None, stack)
        actual = result['indirect'][0]['frame_guard']['replay_stop']['if_argument_disjoint']
        self.assertEqual(actual['need'], pad)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_stack'], 0)
        for bad in [dict(span, min=-15), dict(span, max=0), dict(span, max=False),
                    dict(span, min_for_room=-14), dict(span, min=-(1 << 31) - 1)] + [
                dict(span, reread=dict(reload, **change)) for change in
                [dict(min_to_preserve=-8), dict(slot=-11), dict(load='0x6'), dict(reload='0x8')]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(dict(pad, negative=bad))
        for old, new in [('5282', '5382'), ('66f8', '67f8'), ('202efff8', '202efffc'), ('242e', '342e')]:
            with self.subTest(op=new), self.assertRaises(ValueError):
                check(pad, image(rom.data.hex().replace(old, new)))

    def test_conditional_input_limit_is_the_last_count_before_the_next_chunk(self):
        # A selected slot load and a signed fill, width five and four chunks.
        rom = image('242e fff8 6004 12fc 0030 5382 6cf8 4e75')
        rows = [row(0, text='move.l -8(a6),d2', entry=True, size=4), row(4, 'jump', 'bra.b $a', target=10),
                row(6, text='move.b #48,(a1)+', size=4), row(10, text='subq.l #1,d2'),
                row(12, 'branch', 'bge.b $6', target=6), row(14, 'return', 'rts')]
        sites = parse(rom, *rows)
        chunks = dict(load='0x0', width=5, chunks=4, max_selected=24)
        need = dict(kind='padding', entry='0x0', store='0x6', test='0xa', cursor='a1', counter='d2',
                    first=-10, last=-8, room=6, if_chunks_intact=chunks)
        stop = fw.parse_replay_stop(dict(pc='0xc', reason='unbounded input', calls=[], need=need))
        fw.check_replay_need(rom, sites, stop, (256, 512), None)
        for change in [dict(width=0), dict(chunks=True), dict(load='0x6'), dict(max_selected=25), dict(max_selected=23)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                wrong = dict(need, if_chunks_intact=dict(chunks, **change))
                fw.check_replay_need(rom, sites, stop._replace(need=wrong), (256, 512), None)

    def test_frame_guard_cycles_need_local_definitions_at_every_member(self):
        # lea $12(pc),a2; lea $14(pc),a3; loop: jsr (a2); jsr (a3); bne.s loop; jsr (a2); rts; rts; rts
        rom = image('45fa 0010 47fa 000e 4e92 4e93 66fa 4e92 4e75 4e75 4e75')
        loads = [row(0, text='lea $12(pc),a2', size=4, entry=True), row(4, text='lea $14(pc),a3', size=4)]
        a = dict(row(8, 'call', 'jsr (a2)'), candidates=['0x12'])
        b = dict(row(10, 'call', 'jsr (a3)'), candidates=['0x14'])
        over_a = dict(crossings=[dict(call='0x8', callee='0x12', register='a3')])
        over_b = dict(crossings=[dict(call='0xa', callee='0x14', register='a2')])
        tail = [row(12, 'branch', 'bne.b $8', target=8),
                dict(row(14, 'call', 'jsr (a2)'), candidates=['0x12'], frame_guard=over_b),
                row(16, 'return', 'rts'), row(18, 'return', 'rts', entry=True), row(20, 'return', 'rts', entry=True)]
        left, right = dict(over_b, definition='0x0'), dict(over_a, definition='0x4')
        loop = dict(crossings=[dict(call='0x8', callee='0x12', register='a2')])

        def cycle(first, second):
            return parse(rom, *loads, dict(a, frame_guard=first), dict(b, frame_guard=second), *tail)

        for first, second in [(over_b, over_a), (left, over_a), (over_b, right), (loop, right)]:
            with self.subTest(first=first, second=second), self.assertRaisesRegex(ValueError, 'local definition'):
                cycle(first, second)
        for first, second in [(left, right), (dict(loop, definition='0x0'), over_a)]:
            result = fw.measure(rom, cycle(first, second), None, None)
            self.assertEqual([s['frame_guard'] for s in result['indirect']], [first, second, over_b])
            self.assertEqual(result['totals']['frame_guarded_calls'], 3)
            self.assertEqual(result['totals']['resolved_indirect_calls'], 0)

    def test_fixed_writes_are_conditions_not_stack_bounds_or_resolved_edges(self):
        rom = image('4e92 4e75')
        fixed = dict(address='0x1000', size=2)
        call = dict(row(0, 'call', 'jsr (a2)', entry=True), candidates=['0x2'])
        end = row(2, 'return', 'rts', entry=True)
        old = parse(rom, dict(call, stack_exclusions=[fixed]), end)
        report = fw.measure(rom, old, None, None)
        self.assertEqual(report['indirect'][0]['stack_exclusions'], [fixed])
        self.assertEqual(report['totals']['stack_guarded_calls'], 1)
        self.assertEqual(report['totals']['resolved'], 0)
        for size in [1, 3]:
            new = parse(rom, dict(call, stack_exclusions=[dict(fixed, size=size)]), end)
            self.assertEqual(fw.compare(new, old, None, None), {} if size == 1 else {'weaker_evidence': ['0x0']})
        self.assertEqual(fw.compare(parse(rom, dict(call, complete=True), end), old, None, None), {})
        for bad in [[], [dict(fixed, size=0)], [fixed, fixed], [dict(fixed, address='0xffffffff')]]:
            with self.assertRaises(ValueError):
                parse(rom, dict(call, stack_exclusions=bad), end)
        with self.assertRaises(ValueError):
            parse(rom, dict(call, complete=True, stack_exclusions=[fixed]), end)

    def test_stack_bounds_are_even_half_open_ram_intervals(self):
        rom = image('4e71 4e75', '0:4:2', '2:10:2')
        for spec, expected in [('0:4', (0, 4)), ('6:0xa', (6, 10)), ('0xfffffffc:4294967296', (2**32 - 4, 2**32))]:
            self.assertEqual(fw.stack_bounds(spec, rom), expected)
        for spec in ['', '0', '0:4:8', ':4', '-4:0', '0:+4', '0:0x', '0:5', '13:18', '16:16', '14:16',
                     '16:12', '0:6', '4:10', '8:14', '0:20', '12:0x100000002']:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                fw.stack_bounds(spec, rom)

    def test_stack_checks_bus_aliases_and_wrap_but_sp_uses_guest_addresses(self):
        rom = image('4e71 4e75', '0:0x1fffffe:4')
        for spec in ('0:4', '0xfffffc:0x1000000', '0x2fffffe:0x3000002', '4:0x1000004'):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                fw.stack_bounds(spec, rom)
        self.assertEqual(fw.stack_bounds('2:6', rom), (2, 6))
        self.assertEqual(fw.stack_bounds('0xfffffa:0xfffffe', rom), (0xfffffa, 0xfffffe))
        stack = (0xfffffe, 0x1000002)
        for write in [(0, 1), (0xffffff, 0x1000000), (0x2000001, 0x2000003), (4, 0x1000004)]:
            self.assertFalse(fw.stack_disjoint(stack, [write]))
        self.assertTrue(fw.stack_disjoint(stack, [(2, 3), (0xfffffffc, 0xfffffffe)]))
        args = SimpleNamespace(map=[], entry=[], vectors='0:2', base_address=None)
        rom = fw.Image(bytes.fromhex('01000200 00000008 4e75'), args)
        with self.assertRaisesRegex(ValueError, 'initial vector SP'):
            fw.stack_bounds('0x100:0x200', rom)
        self.assertEqual(fw.conditional_floor(rom, [(0x181, 0x183)]), '0x1000184')

    def test_vector_sp_is_a_pointer_not_a_live_byte(self):
        args = SimpleNamespace(map=[], entry=[], vectors='0:2', base_address=None)
        for sp in (0, 0xff, 0x100, 0x102, 0x104, 0xffffffff):
            rom = fw.Image(sp.to_bytes(4, 'big') + bytes.fromhex('00000008 4e75'), args)
            self.assertEqual(fw.stack_bounds('0x100:0x104', rom), (0x100, 0x104))
        for sp in (0xfe, 0x106):
            rom = fw.Image(sp.to_bytes(4, 'big') + bytes.fromhex('00000008 4e75'), args)
            with self.subTest(sp=sp), self.assertRaisesRegex(ValueError, 'initial vector SP'):
                fw.stack_bounds('0x100:0x104', rom)

    def test_stack_flag_requires_every_write_to_miss_the_contract(self):
        rom = image('4e92 4e75')
        stack = (0x1000, 0x1010)
        site = dict(row(0, 'call', 'jsr (a2)', entry=True), candidates=['0x2'])
        left = dict(address='0xffe', size=2)
        right = dict(address='0x1010', size=1)
        guarded = dict(site, stack_exclusions=[left, right])
        valid = dict(guarded, stack_resolved=True)
        end = row(2, 'return', 'rts', entry=True)

        def profiled(call, tail=end):
            sites = fw.parse(map(json.dumps, [call, tail]), rom, stack)
            return fw.measure(rom, sites, None, None, stack)

        self.assertEqual(profiled(valid)['stack']['contract_only'], ['0x0'])
        self.assertEqual(profiled(valid, row(2, 'bad', '(bad)'))['totals']['stack_resolved_calls'], 0)
        for writes in [[dict(left, size=3), right], [left, dict(address='0x100f', size=2)],
                       [dict(address='0x1000', size=1)], [dict(left, size=20)]]:
            blocked = dict(guarded, stack_exclusions=writes)
            with self.subTest(writes=writes):
                self.assertEqual(profiled(blocked)['stack']['contract_only'], [])
                with self.assertRaises(ValueError):
                    profiled(dict(blocked, stack_resolved=True))
        with self.assertRaises(ValueError):
            parse(rom, valid, end)
        invalid = [guarded, dict(site, stack_resolved=True), dict(valid, complete=True),
                   dict(valid, conditional=True), dict(valid, candidates=['0x0', '0x2']), dict(valid, flow='jump')]
        invalid.extend(dict(guarded, stack_resolved=v) for v in [False, None, 1, 'true'])
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                profiled(bad)

    def test_stack_replay_validates_bounds_and_merged_outputs(self):
        rom = image('518f 6104 4e91 4e75 4e75')
        head = [row(0, text='subq.l #8,a7', entry=True), row(2, 'call', 'bsr.b $8', target=8)]
        call = dict(row(4, 'call', 'jsr (a1)'), candidates=['0x6'])
        tail = [row(at, 'return', 'rts', entry=True) for at in (6, 8)]
        stack = (0x100, 0x10c)
        crossing = dict(call='0x2', callee='0x8', depth=4, outputs=[[0, 1], [2, 8]])
        replay = dict(entry='0x0', depth=12, steps=5, crossings=[crossing])
        valid = dict(call, stack_replay=replay, stack_resolved=True)

        def check(site, bounds=stack):
            return fw.parse(map(json.dumps, [*head, site, *tail]), rom, bounds)

        sites = check(valid)
        result = fw.measure(rom, sites, None, None, stack)
        self.assertEqual(result['indirect'][0]['stack_replay'], replay)
        self.assertEqual(result['stack']['replay']['output_bytes'], 7)
        for bounds in (None, (0x100, 0x10a)):
            with self.assertRaises(ValueError):
                check(valid, bounds)
        with self.assertRaises(ValueError):
            fw.measure(rom, sites, None, None, (0x200, 0x20c))
        fixed = [dict(address='0x80', size=2)]
        a5 = dict(writes=[dict(call='0x2', offset=0, size=2)], fixed=[])
        frame = dict(crossings=[dict(call='0x2', callee='0x8', register='a1')])
        invalid = [dict(call, stack_replay=replay), dict(valid, complete=True), dict(valid, conditional=True),
                   dict(valid, flow='jump'), dict(valid, text='nop'), dict(valid, candidates=['0x6', '0x8']),
                   dict(valid, stack_exclusions=fixed), dict(valid, frame_guard=frame), dict(valid, a5_guard=a5),
                   dict(valid, word_guard=dict(a5, reads=[])), dict(valid, a5_resolved=True)]
        invalid.extend(dict(valid, stack_resolved=v) for v in (False, 1, None, 'true'))
        proofs = [None, [], {}, dict(replay, extra=True)]
        proofs.extend({k: v for k, v in replay.items() if k != key} for key in replay)
        proofs.extend(dict(replay, depth=v) for v in (False, 0, -2, 2, 11, 13, 14, 12.0))
        proofs.extend(dict(replay, steps=v) for v in (True, None, -1, 0, 1.0, '1'))
        proofs.extend(dict(replay, crossings=v) for v in [None, {}, [], [None], [{}], [dict(crossing, extra=0)],
                      [crossing, dict(crossing, call='0x02', outputs=[])]])
        bad = [{k: v for k, v in crossing.items() if k != key} for key in crossing]
        bad.extend(dict(crossing, depth=v, outputs=[]) for v in (True, -4, 0, 2, 5, 14, 4.0))
        bad.extend(dict(crossing, outputs=v) for v in [
            None, {}, [None], [1, 2], [[]], [[1]], [[1, 2, 3]], [[False, 2]], [[1, 2.0]], [[-1, 1]],
            [[0, 0]], [[2, 1]], [[0, 9]], [[0, 2], [2, 4]], [[0, 2], [1, 3]], [[4, 5], [0, 2]]])
        proofs.extend(dict(replay, crossings=[c]) for c in bad)
        invalid.extend(dict(valid, stack_replay=v) for v in proofs)
        for site in invalid:
            with self.subTest(site=site), self.assertRaises(ValueError):
                check(site)

    def test_stack_replay_requires_decoded_calls_and_matching_callees(self):
        rom = image('6106 4e92 4e75 4e75 4e75 4e71')
        start = row(0, 'call', 'bsr.b $8', target=8, entry=True)
        end, other, callee = [row(at, 'return', 'rts', entry=True) for at in (4, 6, 8)]
        crossing = dict(call='0x0', callee='0x8', depth=4, outputs=[])
        replay = dict(entry='0x0', depth=4, steps=3, crossings=[crossing])

        def check(first=start, proof=replay, tail=(end, other, callee), data=rom):
            site = dict(row(2, 'call', 'jsr (a2)'), candidates=['0x4'], stack_replay=proof, stack_resolved=True)
            return fw.parse(map(json.dumps, [first, site, *tail]), data, (0x100, 0x104))

        self.assertFalse(fw.resolved(check(), check()[2]))
        for first in (dict(start, entry=False), row(0, entry=True), row(0, 'bad', '(bad)', entry=True)):
            with self.subTest(first=first), self.assertRaises(ValueError):
                check(first)
        for tail in [(other, callee), (end, other), (dict(end, entry=False), other, callee),
                     (end, other, dict(callee, entry=False)), (end, other, row(8, 'bad', '(bad)', entry=True))]:
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                check(tail=tail)
        for entry in (0, '0x2', '0x4', '0x9', '0xa'):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                check(proof=dict(replay, entry=entry))
        for change in [dict(call=0), dict(call='0x4'), dict(call='0xa'), dict(call='0x2', callee='0x4'),
                       dict(callee='0x6'), dict(callee='0xa')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(proof=dict(replay, crossings=[dict(crossing, **change)]))
        # Even mutually consistent metadata cannot change the actual BSR target.
        with self.assertRaises(ValueError):
            check(dict(start, target='0x6'), dict(replay, crossings=[dict(crossing, callee='0x6')]))
        for head in ('4e71 4e92', '6106 4e71', '6106 4e97', '6106 4ea8'):
            with self.subTest(head=head), self.assertRaises(ValueError):
                check(data=image(head + ' 4e75 4e75 4e75 4e71'))

    def test_stack_replay_reaches_shared_tails_through_reported_calls(self):
        # The two arms from $c join at $2, one by jumping backwards. The
        # replay may have eliminated either arm, but cannot invent a third.
        rom = image('610e 4e92 4e75 6108 6106 60f6 67f2 60f8 4e75')
        prefix = row(0, 'call', 'bsr.b $10', target=16)
        tail = [row(4, 'return', 'rts'), row(6, 'call', 'bsr.b $10', target=16, entry=True),
                row(8, 'call', 'bsr.b $10', target=16), row(10, 'jump', 'bra.b $2', target=2),
                row(12, 'branch', 'beq.b $0', target=0, entry=True), row(14, 'jump', 'bra.b $8', target=8),
                row(16, 'return', 'rts', entry=True)]

        def check(*calls):
            crossings = [dict(call=hex(at), callee='0x10', depth=4, outputs=[]) for at in calls]
            replay = dict(entry='0xc', depth=4, steps=12, crossings=crossings)
            site = dict(row(2, 'call', 'jsr (a2)'), candidates=['0x10'], stack_replay=replay, stack_resolved=True)
            sites = fw.parse(map(json.dumps, [prefix, site, *tail]), rom, (0x100, 0x104))
            return fw.measure(rom, sites, None, None, (0x100, 0x104))['indirect'][0]

        for calls in [(0,), (8,), (0, 8)]:
            self.assertTrue(check(*calls)['stack_resolved'])
        for calls in [(8, 0), (0, 6, 8), (0, 8, 8)]:
            with self.subTest(calls=calls), self.assertRaises(ValueError):
                check(*calls)

    def test_stack_replay_dependencies_require_stack_only_proofs(self):
        rom = image('3010 6108 4e90 4e91 4e92 4e75 4e75')
        head = [row(0, text='move.w (a0),d0', entry=True), row(2, 'call', 'bsr.b $c', target=12)]
        calls = [dict(row(4 + 2*i, 'call', f'jsr (a{i})'), candidates=['0xc']) for i in range(3)]
        tail = [row(10, 'return', 'rts'), row(12, 'return', 'rts', entry=True)]
        stack = (0x100, 0x110)
        words = fw.word_bounds(['0x40:4:1'], rom, stack)
        crossings = [dict(call=hex(at), callee='0xc', depth=4, outputs=[]) for at in (2, 4)]
        replay = dict(entry='0x0', depth=4, steps=6, crossings=crossings)
        frame = dict(crossings=[dict(call='0x6', callee='0xc', register='a2')])
        final = dict(calls[2], frame_guard=frame)

        def check(first, proof=replay):
            second = dict(calls[1], stack_resolved=True, stack_replay=proof)
            return fw.parse(map(json.dumps, [*head, first, second, final, *tail]), rom, stack, 32, words)

        fixed = [dict(address='0x110', size=2)]
        write = dict(call='0x2', offset=0, size=2, base='0x20')
        known = dict(writes=[write], fixed=[])
        first = calls[0]
        for valid in [dict(first, complete=True), dict(first, stack_exclusions=fixed, stack_resolved=True),
                      dict(first, a5_guard=known, a5_resolved=True),
                      dict(first, stack_replay=dict(replay, crossings=crossings[:1]), stack_resolved=True)]:
            result = fw.measure(rom, check(valid), None, None, stack, 32, words)
            self.assertEqual(result['totals']['resolved_indirect_calls_under_stack'], 2)
            self.assertEqual(result['totals']['frame_guarded_calls'], 1)
        for subset in (crossings[:1], crossings[1:]):
            with self.assertRaises(ValueError):
                check(dict(first, complete=True), dict(replay, crossings=subset))
        word = dict(known, reads=[dict(pc='0x0', address='0x40', maximum=4, stride=1)])
        weak = [first, dict(first, conditional=True), dict(first, candidates=['0x0', '0xc'], complete=True),
                dict(first, frame_guard=dict(crossings=[dict(call='0x2', callee='0xc', register='a0')])),
                dict(first, stack_exclusions=[dict(address='0x1000100', size=1)]),
                dict(first, a5_guard=dict(known, writes=[dict(write, assumed=True)]), a5_resolved=True),
                dict(first, a5_guard=dict(known, ram=True), a5_resolved=True),
                dict(first, word_guard=word, word_resolved=True)]
        for prior in weak:
            with self.subTest(prior=prior), self.assertRaises(ValueError):
                check(prior)

    def test_stack_replay_rejects_mutually_dependent_calls(self):
        rom = image('6704 4e90 4e71 4e91 66f8 4e75 4e75')

        def call(pc, other):
            crossing = dict(call=hex(other), callee='0xc', depth=4, outputs=[])
            replay = dict(entry='0x0', depth=4, steps=7, crossings=[crossing])
            return dict(row(pc, 'call', 'jsr (a0)' if pc == 2 else 'jsr (a1)'), candidates=['0xc'],
                        stack_resolved=True, stack_replay=replay)

        rows = [row(0, 'branch', 'beq.b $6', target=6, entry=True), call(2, 6), row(4), call(6, 2),
                row(8, 'branch', 'bne.b $2', target=2), row(10, 'return', 'rts'), row(12, 'return', 'rts', entry=True)]
        with self.assertRaisesRegex(ValueError, 'cyclic stack replay'):
            fw.parse(map(json.dumps, rows), rom, (0x100, 0x104))

    def test_replay_word_tests_keep_their_width_disjoint_bytes_and_grade(self):
        rom = image('4a6d 0008 4a15 6104 4e92 4e75 4e75')
        stack = (0x100, 0x110)
        words = fw.word_bounds(['0x1000088:0:2'], rom, stack)
        values = fw.byte_values(['0x80:1'], rom, stack, words)
        read = dict(pc='0x0', address='0x88', maximum=0, stride=2)
        proof = dict(entry='0x0', steps=8, depth=4, base='0x80', visits=1, reads=[], word_reads=[read],
                     writes=[dict(address='0x90', size=1)], crossings=[dict(call='0x6', callee='0xc', depth=4, outputs=[])])

        def check(r=proof, grade='word_resolved', bounds=words, code=rom):
            rows = [row(0, text='tst.w 8(a5)', size=4, entry=True), row(4, text='tst.b (a5)'),
                    row(6, 'call', 'bsr.b $c', target=12),
                    dict(row(8, 'call', 'jsr (a2)'), candidates=['0xa'], ram_replay=r, **{grade: True}),
                    row(10, 'return', 'rts', entry=True), row(12, 'return', 'rts', entry=True)]
            return fw.parse(map(json.dumps, rows), code, stack, 128, bounds, values)

        result = fw.measure(rom, check(), None, None, stack, 128, words, values)
        self.assertEqual(result['indirect'][0]['ram_replay'], proof)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_profile'], 0)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_words'], 1)
        both = dict(proof, reads=[dict(pc='0x4', address='0x80', value=1)])
        sites = check(both, 'byte_resolved')
        scores = fw.measure(rom, sites, None, None, stack, 128, words, values)['totals']
        self.assertEqual(scores['resolved_indirect_calls_under_words'], 0)
        self.assertEqual(scores['resolved_indirect_calls_under_bytes'], 1)
        with self.assertRaises(ValueError):
            fw.measure(rom, sites, None, None, stack, 128, None, values)
        for bad in [dict(grade='ram_resolved'), dict(r=both), dict(bounds=None),
                    dict(code=image('4a2d 0008 4a15 6104 4e92 4e75 4e75')),
                    dict(r=dict(proof, word_reads=[dict(read, maximum=2)]),
                         bounds=fw.word_bounds(['0x88:2:2'], rom, stack)),
                    *(dict(r=dict(proof, writes=[dict(address=hex(a), size=1)])) for a in (0x88, 0x89))]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(**bad)

    def test_ram_replay_checks_circular_window_samples_and_original_instruction(self):
        # Caller tests d16(A5); its callee tests (A5), abs.W and abs.L.
        data = '4a2d fffe 6104 4e90 4e75 4a15 4a38 ffff 4a39 ff00 0082 4e75 4a15'
        rom = image(data)
        head = [row(0, text='tst.b -2(a5)', size=4, entry=True), row(4, 'call', 'bsr.b $a', target=10)]
        call = dict(row(6, 'call', 'jsr (a0)'), candidates=['0x8'])
        tail = [row(8, 'return', 'rts', entry=True), row(10, text='tst.b (a5)', entry=True),
                row(12, text='tst.b $ffff.w', size=4), row(16, text='tst.b $ff000082.l', size=6),
                row(22, 'return', 'rts'), row(24, text='tst.b (a5)', entry=True)]
        stack, a5 = (0x1000100, 0x1000110), 0xff000080
        values = fw.byte_values(['0x7e:255', '0x1000080:0', '0xffffffff:1', '0x82:2', '0x8080:3'], rom, stack)
        reads = [dict(pc=hex(pc), address=hex(addr), value=v) for pc, addr, v in
                 [(0, 0x7e, 255), (10, 0x80, 0), (12, 0xffffff, 1), (16, 0x82, 2)]]
        writes = [dict(address='0x807f', size=1), dict(address='0xff8080', size=2)]
        crossing = dict(call='0x4', callee='0xa', depth=4, outputs=[[0, 2]])
        common = dict(entry='0x0', steps=10, depth=6, crossings=[crossing])
        proof = dict(common, base=hex(a5), visits=1, writes=writes, reads=reads)
        valid = dict(call, ram_replay=proof, byte_resolved=True)

        def check(site=valid, bounds=stack, base=a5, samples=values, code=rom, suffix=tail):
            return fw.parse(map(json.dumps, [*head, site, *suffix]), code, bounds, base, byte_values=samples)

        sites = check()
        result = fw.measure(rom, sites, None, None, stack, a5, byte_values=values)
        self.assertEqual(result['indirect'][0]['ram_replay'], proof)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_profile'], 0)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_bytes'], 1)
        self.assertNotIn('resolved_indirect_calls_under_words', result['totals'])
        for bounds, base, samples in [(None, a5, values), ((0x100, 0x104), a5, values), (stack, None, values),
                                      (stack, 0x80, values), (stack, a5, None), (stack, a5, {0x7e: values[0x7e]})]:
            with self.subTest(bounds=bounds, base=base, samples=samples):
                with self.assertRaises(ValueError):
                    check(bounds=bounds, base=base, samples=samples)
                with self.assertRaises(ValueError):
                    fw.measure(rom, sites, None, None, bounds, base, byte_values=samples)
        # Use the RAM-only grade for an odd base test so the TST cannot
        # mask a missing alignment check.
        ram = dict(proof, reads=[], writes=[dict(address='0x90', size=2)])
        marked = dict(call, ram_replay=ram, ram_resolved=True)
        self.assertTrue(check(marked, samples=None)[6].ram_replay)
        with self.assertRaises(ValueError):
            check(dict(marked, ram_replay=dict(ram, base='0x81')), base=0x81)
        invalid = [dict(call, ram_resolved=True), dict(call, byte_resolved=True), dict(call, ram_replay=ram),
                   dict(call, ram_replay=proof), dict(valid, ram_resolved=True), dict(marked, byte_resolved=True),
                   dict(valid, ram_replay=ram), dict(marked, ram_replay=proof), dict(valid, stack_resolved=True),
                   dict(valid, flow='jump'), dict(valid, candidates=['0x8', '0xa']), dict(valid, complete=True),
                   dict(valid, conditional=True), dict(valid, stack_replay=common, stack_resolved=True),
                   dict(valid, stack_exclusions=writes, stack_resolved=True), dict(valid, word_guard={}),
                   dict(valid, frame_guard={}), dict(valid, a5_guard={})]
        for v in [None, False, 1, 'yes']:
            invalid.extend([dict(valid, byte_resolved=v), dict(marked, ram_resolved=v)])
        proofs = [None, {}, dict(proof, extra=True), dict(proof, entry='0x8'), dict(proof, base='0x80'),
                  dict(proof, crossings=[]), dict(proof, crossings=[dict(crossing, call='0x6', callee='0x8')]),
                  dict(proof, crossings=[dict(crossing, outputs=[[0, 3]])])]
        proofs.extend({k: v for k, v in proof.items() if k != key} for key in proof)
        proofs.extend(dict(proof, visits=v) for v in (None, True, 0, -1, 1.0, 11))
        proofs.extend(dict(proof, writes=v) for v in [None, [], writes[::-1], [writes[0], writes[0]],
                      [writes[1], dict(address='0xff8082', size=1)]])
        proofs.extend(dict(proof, writes=[dict(address=addr, size=n)]) for addr, n in [
            ('0x1000084', 1), ('0xffffff', 2), ('0xff807f', 2), ('0x807f', 2), ('0x100', 1), ('0xff', 2),
            ('0x19', 1), ('0x7d', 2), ('0x80', 1), ('0x81', 2), ('0x90', True)])
        proofs.extend(dict(proof, reads=v) for v in [None, {}, [None], [reads[0], reads[0]], reads[::-1]])
        proofs.extend(dict(proof, reads=[v]) for v in [dict(reads[0], value=254), dict(reads[0], value=255.0),
                      dict(reads[2], value=True), dict(reads[1], address='0x1000080'), dict(reads[0], extra=True),
                      dict(reads[1], pc='0x4'), dict(reads[1], pc='0x8'), dict(reads[1], pc='0x18'),
                      dict(reads[1], pc='0x1a'), dict(reads[0], address='0x8080', value=3)])
        invalid.extend(dict(valid, ram_replay=p) for p in proofs)
        for site in invalid:
            with self.subTest(site=site), self.assertRaises(ValueError):
                check(site)
        for field, other in [('4a2d', '4a6d'), ('4a2d', '4a2c'), ('fffe', '0002'), ('4a15', '4a55'),
                             ('ffff', 'fffe'), ('0082', '0080'), ('6104', '6102'), ('4e90', '4e97')]:
            with self.subTest(other=other), self.assertRaises(ValueError):
                check(code=image(data.replace(field, other, 1)))
        with self.assertRaises(ValueError):
            check(suffix=[dict(tail[0], entry=False), *tail[1:]])

    def test_replay_polls_validate_nested_tests_and_keep_stops_separate(self):
        # BSR into another BSR. Both caller sites cite the same four tests;
        # one replay succeeds and the other stops. A fifth test is detached.
        data = ('6104 4e90 4e91 6102 4e75 4a55 66fc 4a2d ffff 6700 fffa '
                '4ab8 fffc 66fa 4a79 ff00 0082 67f8 4a38 0070 4e75 4a55 66fc 4e75 60da')
        rom = image(data)
        stack, a5 = (0x1000100, 0x1000110), 0xff000080
        polls = [dict(pc=hex(pc), branch=hex(branch), address=hex(addr), size=size, zero=zero)
                 for pc, branch, addr, size, zero in [(10, 12, 128, 2, True), (14, 18, 127, 1, False),
                                                      (22, 26, 0xfffffc, 4, True), (28, 34, 130, 2, False)]]
        crossing = dict(call='0x0', callee='0x6', depth=8, outputs=[])
        # A preceding write is not a sample of the status at normal exit.
        proof = dict(entry='0x0', depth=8, steps=16, crossings=[crossing], visits=1, base=hex(a5),
                     writes=[dict(address='0x80', size=2)], reads=[], polls=polls)
        stop = dict(pc='0x24', reason='unknown read', calls=['0x0', '0x6'], polls=polls)
        frame = dict(crossings=[dict(call='0x0', callee='0x6', register='a1')])
        tail = [row(6, 'call', 'bsr.b $a', target=10, entry=True), row(8, 'return', 'rts', entry=True),
                row(10, text='tst.w (a5)', entry=True), row(12, 'branch', 'bne.b $a', target=10),
                row(14, text='tst.b -1(a5)', size=4), row(18, 'branch', 'beq.w $e', 4, 14),
                row(22, text='tst.l $fffc.w', size=4), row(26, 'branch', 'bne.b $16', target=22),
                row(28, text='tst.w $ff000082.l', size=6), row(34, 'branch', 'beq.b $1c', target=28),
                row(36, text='tst.b $70.w', size=4), row(40, 'return', 'rts'),
                row(42, text='tst.w (a5)', entry=True), row(44, 'branch', 'bne.b $2a', target=42),
                row(46, 'return', 'rts')]

        def check(ram=proof, stopped=stop, code=rom, suffix=tail, bounds=stack, base=a5, words=None, values=None):
            goal = dict(row(2, 'call', 'jsr (a0)'), candidates=['0x8'])
            if ram is not None:
                goal['ram_replay'] = ram
                goal['byte_resolved' if ram['reads'] else 'ram_resolved'] = True
            rows = [row(0, 'call', 'bsr.b $6', target=6, entry=True), goal,
                    dict(row(4, 'call', 'jsr (a1)'), candidates=['0x8'], frame_guard=dict(frame, replay_stop=stopped)),
                    *suffix]
            return fw.parse(map(json.dumps, rows), code, bounds, base, words, values)

        sites = check()
        result = fw.measure(rom, sites, None, None, stack, a5)
        self.assertEqual(result['indirect'][0]['ram_replay'], proof)
        self.assertEqual(result['indirect'][1]['frame_guard']['replay_stop'], stop)
        totals = result['totals']
        self.assertEqual((totals['poll_tests'], totals['poll_replay_tests'], totals['poll_stop_tests']), (4, 4, 4))
        self.assertEqual((totals['poll_replay_sites'], totals['poll_stop_sites']), (1, 1))
        self.assertEqual(totals['resolved_indirect_calls_under_stack'], 0)
        self.assertEqual(totals['resolved_indirect_calls_under_profile'], 1)
        values = fw.byte_values(['0x1000070:0'], rom, stack)
        sampled = dict(proof, reads=[dict(pc='0x24', address='0x70', value=0)])
        totals = fw.measure(rom, check(sampled, values=values), None, None, stack, a5, byte_values=values)['totals']
        self.assertEqual(totals['resolved_indirect_calls_under_profile'], 0)
        self.assertEqual(totals['resolved_indirect_calls_under_bytes'], 1)
        totals = fw.measure(rom, check(None), None, None, stack, a5, byte_values=values)['totals']
        self.assertEqual(totals['resolved_indirect_calls_under_bytes'], 0)
        self.assertEqual((totals['poll_replay_sites'], totals['poll_stop_sites']), (0, 1))
        with self.assertRaisesRegex(ValueError, 'not reachable'):
            check(dict(proof, polls=[dict(polls[0], pc='0x2a', branch='0x2c')]))
        for key in ('bounds', 'base'):
            with self.assertRaises(ValueError):
                check(None, **{key: None})
        with self.assertRaises(ValueError):
            check(None, base=a5 + 1)
        with self.assertRaises(ValueError):
            check(None, dict(stop, fixed=[dict(address='0x9000', size=2)]))
        p = polls[0]
        malformed = [None, {}, [], [None], [{}], [p, p], polls[::-1], [dict(p, extra=0)]]
        malformed.extend([{k: v for k, v in p.items() if k != key}] for key in p)
        malformed.extend([dict(p, **change)] for change in [
            dict(pc=10), dict(pc='0x0'), dict(branch='0xe'), dict(address='0x1000080'), dict(address='0x82'),
            dict(size=1), dict(size=2.0), dict(size=3), dict(zero=1), dict(zero=False)])
        for bad in malformed:
            with self.subTest(polls=bad):
                with self.assertRaises(ValueError):
                    check(dict(proof, polls=bad))
                with self.assertRaises(ValueError):
                    check(None, dict(stop, polls=bad))
        for old, new in [('4a55', '4a54'), ('4a55', '4a95'), ('66fc', '67fc'), ('66fc', '66fa'),
                         ('ffff', '0001'), ('6700', '6600'), ('fffa', 'fff8'), ('fffc', 'fffa'), ('0082', '0084')]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                check(code=image(data.replace(old, new, 1)))
        for change in [dict(entry=True), dict(flow='jump'), dict(text='beq.b $a'), dict(target='0xc')]:
            with self.assertRaises(ValueError):
                check(suffix=[*tail[:3], dict(tail[3], **change), *tail[4:]])
        for other in [row(48, 'jump', 'bra.b $c', target=12), dict(row(48, 'jump', 'jmp (a0)'), candidates=['0xc'])]:
            with self.assertRaises(ValueError):
                check(suffix=[*tail, other])
        with self.assertRaises(ValueError):
            check(None, suffix=[r for r in tail if r['address'] != '0x24'])
        with self.assertRaises(ValueError):
            check(None, code=image(data, '0:0:50', '0:0x2000082:2'))
        with self.assertRaises(ValueError):
            check(None, bounds=(0x2000080, 0x2000090))
        for profiles in [dict(words=fw.word_bounds(['0x1fffffe:2:2'], rom, stack)),
                         dict(values=fw.byte_values(['0x1000083:1'], rom, stack))]:
            with self.assertRaises(ValueError):
                check(**profiles)
            with self.assertRaises(ValueError):
                check(None, **profiles)
        for addr in (0x81, 0x807e, 0x8080, 0xfffffe):
            # Match the instruction as well: alignment, window edge and
            # bus-end checks must not depend on an address mismatch.
            code = image(data.replace('4a79 ff00 0082', f'4ab9 {addr:08x}'))
            with self.subTest(addr=addr), self.assertRaises(ValueError):
                check(None, dict(stop, polls=[dict(polls[3], address=hex(addr), size=4)]), code=code)

    def test_ram_replay_fixed_outputs_are_physical_and_outside_the_whole_window(self):
        rom = image('6102 4e90 4e75', '0:0x1000040:6')
        stack = (0x2000100, 0x2000110)
        first = row(0x1000040, 'call', 'bsr.b $1000044', target=0x1000044, entry=True)
        last = row(0x1000044, 'return', 'rts', entry=True)
        crossing = dict(call=first['address'], callee=last['address'], depth=4, outputs=[])
        words = fw.word_bounds(['0x1000200:2:2'], rom, stack)
        values = fw.byte_values(['0x3000300:1'], rom, stack, words)

        def span(addr, size=1):
            return dict(address=hex(addr), size=size)

        def check(fixed, a5=0xff018000, writes=None):
            proof = dict(entry=first['address'], depth=4, steps=3, crossings=[crossing], base=hex(a5),
                         visits=1, writes=[span(a5 & 0xffffff)] if writes is None else writes, reads=[], fixed=fixed)
            call = dict(row(0x1000042, 'call', 'jsr (a0)'), candidates=[last['address']],
                        ram_replay=proof, ram_resolved=True)
            return fw.parse(map(json.dumps, [first, call, last]), rom, stack, a5, words, values)

        fixed = [span(0), span(0xffff), span(0x20000), span(0xfffffe, 2)]
        result = fw.measure(rom, check(fixed), None, None, stack, 0xff018000, words, values)
        self.assertEqual(result['indirect'][0]['ram_replay']['fixed'], fixed)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_profile'], 1)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_stack'], 0)
        with self.assertRaises(ValueError):
            check(fixed, writes=[])
        for bad in [None, {}, [], [None], fixed[::-1], [span(0), span(0)], [span(0), span(1)],
                    [span(0x1000000)], [span(0xffffff, 2)], [span(0x3f, 2)], [span(0xff, 2)],
                    [span(0x201)], [span(0x2ff, 2)], [span(0xffff, 2)], [span(0x1ffff, 2)],
                    [span(0xfffe, 0x10004)], [span(0x10000)], [span(0x1ffff)]]:
            with self.subTest(fixed=bad), self.assertRaises(ValueError):
                check(bad)
        # The circular complement is [0x8080, 0xff8080).
        self.assertTrue(check([span(0x8080), span(0xff807f)], 0x80)[0x1000042].ram_replay.fixed)
        for bad in [span(0x807f), span(0xff807f, 2), span(0xffffff), span(0)]:
            with self.subTest(fixed=bad), self.assertRaises(ValueError):
                check([bad], 0x80)

    def test_ram_replay_bus_wrap_must_be_split_and_avoid_rom_mirrors(self):
        rom = image('6102 4e90 4e75', '0:0x1000040:6')
        first = row(0x1000040, 'call', 'bsr.b $1000044', target=0x1000044, entry=True)
        last = row(0x1000044, 'return', 'rts', entry=True)
        crossing = dict(call=first['address'], callee=last['address'], depth=4, outputs=[])

        def check(*ranges):
            proof = dict(entry=first['address'], depth=4, steps=3, crossings=[crossing], base='0x0',
                         visits=1, writes=[dict(address=hex(a), size=n) for a, n in ranges], reads=[])
            call = dict(row(0x1000042, 'call', 'jsr (a0)'), candidates=[last['address']],
                        ram_replay=proof, ram_resolved=True)
            return fw.parse(map(json.dumps, [first, call, last]), rom, (0x100, 0x110), 0)

        sites = check((0, 2), (0xfffffe, 2))
        self.assertEqual(sites[0x1000042].ram_replay.writes, ((0, 2), (0xfffffe, 0x1000000)))
        for span in [(0xfffffe, 4), (0x3f, 2), (0x45, 1), (0xff7fff, 1), (0x8000, 1)]:
            with self.subTest(span=span), self.assertRaises(ValueError):
                check(span)

    def test_ram_loop_visits_allow_later_crossings_not_circular_proofs_or_stronger_grades(self):
        rom = image('4a15 3010 6108 4e90 4e91 66fa 4e75 4e75')
        head = [row(0, text='tst.b (a5)', entry=True), row(2, text='move.w (a0),d0'),
                row(4, 'call', 'bsr.b $e', target=14)]
        tail = [row(10, 'branch', 'bne.b $6', target=6), row(12, 'return', 'rts'), row(14, 'return', 'rts', entry=True)]
        goal, later = [dict(row(pc, 'call', f'jsr (a{n})'), candidates=['0xe']) for n, pc in enumerate((6, 8))]
        stack = (0x100, 0x110)
        words = fw.word_bounds(['64:2:2'], rom, stack)
        values = fw.byte_values(['128:0'], rom, stack, words)
        reads = [dict(pc='0x0', address='0x80', value=0)]
        crossings = [dict(call=hex(pc), callee='0xe', depth=4, outputs=[]) for pc in (4, 6, 8)]
        common = dict(entry='0x0', depth=4, steps=15, crossings=crossings[:2])
        ram = dict(common, base='0x80', writes=[dict(address='0x90', size=1)], reads=[], visits=2)
        loop = dict(ram, crossings=crossings[::2])
        first = dict(goal, ram_resolved=True, ram_replay=loop)
        second = dict(later, ram_resolved=True, ram_replay=ram)

        def check(left, right):
            return fw.parse(map(json.dumps, [*head, left, right, *tail]), rom, stack, 128, words, values)

        write = dict(call='0x4', base='0x80', assumed=True, offset=16, size=1)
        guard = dict(writes=[write], fixed=[], ram=True)
        for prior in [dict(later, complete=True), dict(later, a5_guard=guard, a5_resolved=True),
                      dict(later, stack_exclusions=ram['writes'], stack_resolved=True)]:
            sites = check(first, prior)
            self.assertEqual(sites[6].ram_replay.visits, 2)
        with self.assertRaisesRegex(ValueError, 'cyclic RAM replay'):
            check(first, second)
        word = dict(writes=[write], fixed=[], reads=[dict(pc='0x2', address='0x40', maximum=2, stride=2)])
        for prior in [later, dict(later, conditional=True), dict(later, word_guard=word, word_resolved=True),
                      dict(later, a5_guard=dict(guard, writes=[dict(write, offset=128)])),
                      dict(later, candidates=['0x0', '0xe'], complete=True)]:
            with self.subTest(prior=prior), self.assertRaises(ValueError):
                check(first, prior)
        sampled = dict(goal, ram_replay=dict(loop, crossings=crossings[:1], reads=reads), byte_resolved=True)
        with self.assertRaises(ValueError):
            check(sampled, second)
        with self.assertRaises(ValueError):
            check(dict(first, ram_replay=dict(loop, crossings=crossings[:1])),
                  dict(later, stack_replay=common, stack_resolved=True))
        sites = check(sampled, dict(later, ram_replay=dict(ram, reads=reads), byte_resolved=True))
        totals = fw.measure(rom, sites, None, None, stack, 128, words, values)['totals']
        self.assertEqual(totals['resolved_indirect_calls_under_words'], 0)
        self.assertEqual(totals['resolved_indirect_calls_under_bytes'], 2)

    def test_joint_loop_needs_one_matching_witness_and_mutually_reachable_members(self):
        # LEA 10(PC),A2; JSR (A2); JSR (A2); BNE first; RTS; RTS.
        rom = image('45fa 000a 4e92 4e92 66fa 4e75 4e75')
        joint = dict(definition='0x0', members=[dict(call=hex(a), visits=2) for a in (4, 6)])
        base = dict(entry='0x0', depth=4, steps=15, base='0x80', writes=[dict(address='0x90', size=1)],
                    reads=[], visits=2, joint=joint)

        def call(at, other):
            crossing = dict(call=hex(other), callee='0xc', depth=4, outputs=[])
            return dict(row(at, 'call', 'jsr (a2)'), candidates=['0xc'], ram_resolved=True,
                        ram_replay=dict(base, crossings=[crossing]))

        def check(second, data=rom, back=4):
            rows = [row(0, text='lea 10(pc),a2', size=4, entry=True), call(4, 6), second,
                    row(8, 'branch', 'bne.b', target=back), row(10, 'return', 'rts'), row(12, 'return', 'rts', entry=True)]
            return fw.parse(map(json.dumps, rows), data, (0x100, 0x110), 128)

        second = call(6, 4)
        self.assertEqual(check(second)[4].ram_replay.joint, (0, ((4, 2), (6, 2))))
        for bad in [dict(visits=1), dict(steps=16), dict(joint=dict(joint, definition='0x4')),
                    dict(joint=dict(joint, members=[dict(call='0x4', visits=0), joint['members'][1]]))]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(dict(second, ram_replay=dict(second['ram_replay'], **bad)))
        for data in ['45fa 0008 4e92 4e92 66fa 4e75 4e75', '45fa 000a 4e92 4e93 66fa 4e75 4e75']:
            with self.assertRaisesRegex(ValueError, 'shared LEA'):
                check(second, image(data))
        with self.assertRaisesRegex(ValueError, 'common loop'):
            check(second, image('45fa 000a 4e92 4e92 66fc 4e75 4e75'), 6)

    def test_only_the_enclosing_call_gets_credit_for_a_nested_operand_check(self):
        # BSR $6; JSR (A0); RTS. Inner JSR (A1) is reached only via BSR;
        # there is a second, unconnected JSR (A1) later in the image.
        rom = image('6104 4e90 4e75 4e91 4e75 4e75 4e91 4e75')
        stack = (0x100, 0x120)

        def check(calls):
            proof = dict(entry='0x0', depth=8, steps=6, nested=calls,
                         crossings=[dict(call='0x0', callee='0x6', depth=8, outputs=[])])
            rows = [row(0, 'call', 'bsr.b $6', target=6, entry=True),
                    dict(row(2, 'call', 'jsr (a0)'), stack_resolved=True, candidates=['0xa'], stack_replay=proof),
                    row(4, 'return', 'rts'), dict(row(6, 'call', 'jsr (a1)', entry=True), candidates=['0xa']),
                    row(8, 'return', 'rts'), row(10, 'return', 'rts', entry=True),
                    dict(row(12, 'call', 'jsr (a1)', entry=True), candidates=['0xa']), row(14, 'return', 'rts')]
            return fw.parse(map(json.dumps, rows), rom, stack)

        nest = dict(call='0x6', callee='0xa')
        result = fw.measure(rom, check([nest]), None, None, stack)
        self.assertEqual(result['indirect'][0]['stack_replay']['nested'], [nest])
        self.assertEqual(result['totals']['resolved_indirect_calls_under_stack'], 1)
        self.assertFalse(result['indirect'][1]['resolved'])
        for bad in [[], [nest, nest], [dict(nest, callee='0x6')], [dict(nest, call='0x2')],
                    [dict(nest, call='0xc')], [dict(nest, call='0x0')]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(bad)

    def test_goal_return_can_sample_a_nested_callee_only_on_a_loop(self):
        # BSR $8; JSR (A0); BNE $2. The goal calls a service at $e.
        proof = dict(entry='0x0', base='0x80', steps=12, depth=8, visits=1,
                     crossings=[dict(call='0x0', callee='0x8', depth=4, outputs=[])],
                     writes=[dict(address='0x90', size=1)], reads=[dict(pc='0xe', address='0x80', value=0)])

        def check(loop):
            rom = image('6106 4e90 ' + ('66fc' if loop else '4e71') + ' 4e75 4e75 6102 4e75 4a15 4e75')
            rows = [row(0, 'call', 'bsr.b $8', target=8, entry=True),
                    dict(row(2, 'call', 'jsr (a0)'), candidates=['0xa'], ram_replay=proof, byte_resolved=True),
                    row(4, 'branch', 'bne.b $2', target=2) if loop else row(4),
                    row(6, 'return', 'rts'), row(8, 'return', 'rts', entry=True),
                    row(10, 'call', 'bsr.b $e', target=14, entry=True), row(12, 'return', 'rts'),
                    row(14, text='tst.b (a5)', entry=True), row(16, 'return', 'rts')]
            return fw.parse(map(json.dumps, rows), rom, (256, 272), 128, byte_values=fw.byte_values(['128:0'], rom))

        self.assertEqual(check(True)[2].ram_replay.reads[0].pc, 14)
        with self.assertRaisesRegex(ValueError, 'not reachable'):
            check(False)

    def test_a5_guard_schema_and_call_provenance(self):
        rom = image('6102 4e92 4e75 fffe')
        first, end = row(0, 'call', 'bsr.b $4', target=4, entry=True), row(4, 'return', 'rts')
        site = dict(row(2, 'call', 'jsr (a2)'), candidates=['0x4'])
        w = dict(call='0x0', offset=-3, size=2)
        fixed = dict(address='0x100', size=1)
        guard = dict(writes=[w], fixed=[])
        valid = dict(site, a5_guard=guard)
        table = dict(address='0x6', width=2, targets=['0x4'])
        invalid = [dict(site, a5_resolved=True), dict(valid, flow='jump'), dict(valid, candidates=[]),
                   dict(valid, candidates=['0x0', '0x4']), dict(valid, stack_exclusions=[fixed]),
                   dict(valid, conditional=True), dict(valid, complete=True), dict(valid, tables=[table]),
                   dict(valid, target='0x4'), dict(valid, stack_resolved=True)]
        invalid.extend(dict(valid, a5_resolved=v) for v in [False, 1, None, 'true'])
        guards = [None, {}, [], dict(writes=[w]), dict(fixed=[]), dict(guard, extra=1)]
        guards.extend(dict(guard, ram=v) for v in [False, 1, None, 'true'])
        guards.extend(dict(guard, fixed=v) for v in [None, {}, [fixed, fixed], [dict(fixed, size=0)],
                                                     [fixed, dict(fixed, address='0x101')]])
        guards.extend(dict(guard, writes=v) for v in [[], None, {}, [w, w], [w, dict(w, offset=-1)],
                                                      [w, dict(w, offset=-2)], [w, dict(w, offset=-5)],
                                                      [dict(w, call='0x2'), w], [w, dict(w, offset=0, base='0x1')]])
        writes = [None, {}, dict(w, extra=1), dict(w, assumed=True), dict(w, assumed=True, base='0x1')]
        writes.extend(dict(w, assumed=v, base='0x0') for v in [False, 1, None, 'true'])
        writes.extend(dict(w, call=v) for v in ['0x4', '0x6', 0, None, '0x100000000'])
        writes.extend(dict(w, offset=v) for v in [-2**31-1, 2**31, True, 0.0, '0'])
        writes.extend(dict(w, size=v) for v in [0, -1, True, 1.0, '2'])
        writes.extend(dict(w, base=v) for v in ['0x100000000', '0', None, 0])
        guards.extend(dict(guard, writes=[v]) for v in writes)
        invalid.extend(dict(site, a5_guard=v) for v in guards)
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                fw.parse(map(json.dumps, [first, bad, end]), rom, a5=0)
        with self.assertRaises(ValueError):
            parse(rom, first, dict(site, a5_guard=dict(writes=[dict(w, base='0x0', assumed=True)], fixed=[])), end)
        limits = dict(writes=[dict(w, offset=-2**31), dict(w, offset=2**31-1)], fixed=[])
        sites = parse(rom, first, dict(site, a5_guard=limits), end)
        self.assertEqual(fw.measure(rom, sites, None, None)['indirect'][0]['a5_guard'], limits)

    def test_a5_flag_checks_all_bases_bus_aliases_wrap_and_fixed_writes(self):
        rom = image('6104 6102 4e92 4e75', '0:0x100:8')
        calls = [row(pc, 'call', 'bsr.b $106', target=0x106) for pc in (0x100, 0x102)]
        site = dict(row(0x104, 'call', 'jsr (a2)'), candidates=['0x106'])
        end = row(0x106, 'return', 'rts')
        stack = (0, 4)
        left = dict(call='0x100', offset=-2, size=2, base='0x0')
        right = dict(call='0x102', offset=5, size=1, base='0xffffffff')
        fixed = dict(address='0xfffffffe', size=2)

        def check(expected, writes, fixed_writes=(), bounds=stack, a5=None, tail=end, **flags):
            guard = dict(writes=writes, fixed=list(fixed_writes), **flags)
            call = dict(site, a5_guard=guard)
            marked = dict(call, a5_resolved=True)
            with self.assertRaisesRegex(ValueError, 'a5_resolved'):
                fw.parse(map(json.dumps, [*calls, call if expected else marked, tail]), rom, bounds, a5)
            rows = [*calls, marked if expected else call, tail]
            report = fw.measure(rom, fw.parse(map(json.dumps, rows), rom, bounds, a5), None, None, bounds, a5)
            self.assertEqual(report['indirect'][0]['a5_guard'], guard)
            self.assertEqual(report['totals']['a5_resolved_calls'], int(expected and tail is end))
            self.assertEqual(report['totals']['resolved_indirect_calls'], 0)
            return report

        check(True, [left, right], [fixed])
        check(True, [left, right], tail=row(0x106, 'bad', '(bad)'))
        check(False, [left, right], [dict(address='0xff000003', size=1)])
        check(False, [dict(left, size=3), right])
        check(False, [left, dict(right, offset=4)])
        check(False, [dict(left, base='0x1000002')])
        check(False, [dict(left, size=1 << 24)])
        check(False, [left], bounds=None)
        unknown = dict(call='0x102', offset=4, size=1)
        check(False, [left, unknown], a5=0)
        check(False, [left], ram=True)
        check(False, [left, right], ram=True, a5=0)
        check(False, [left, unknown], ram=True, a5=0)
        odd = dict(left, base='0x11')
        check(True, [odd], a5=17)
        check(False, [odd], a5=17, ram=True)
        for offset in (0xff, 0x100, 0x1000107):
            write = dict(left, offset=offset)
            check(True, [write], a5=0)
            check(False, [write], a5=0, ram=True)
        check(True, [dict(left, offset=0xfe), dict(left, offset=0x108)], a5=0, ram=True)
        check(False, [dict(left, assumed=True)], bounds=None, a5=0)
        for flags in [dict(ram=True), {}]:
            report = check(True, [left], a5=0, **flags)
            self.assertEqual(report['totals']['resolved_indirect_calls_under_stack'], int(not flags))
            self.assertEqual(report['totals']['resolved_indirect_calls_under_profile'], 1)
        report = check(True, [left, dict(unknown, assumed=True, base='0x0')], a5=0)
        self.assertEqual(report['a5']['profile_only'], ['0x104'])
        self.assertEqual(report['totals']['resolved_indirect_calls_under_stack'], 0)

    def test_previous_a5_guard_must_not_gain_obligations_or_lose_a_known_base(self):
        rom = image('6102 4e92 4e75')
        first, end = row(0, 'call', 'bsr.b $4', target=4), row(4, 'return', 'rts')
        call = dict(row(2, 'call', 'jsr (a2)'), candidates=['0x4'])
        write = dict(call='0x0', offset=-4, size=4, base='0x1')
        guard = dict(writes=[write], fixed=[dict(address='0x40', size=4)])
        old = parse(rom, first, dict(call, a5_guard=guard), end)
        for change in [dict(guard, ram=True), dict(guard, fixed=[dict(address='0x40', size=5)]),
                       dict(guard, writes=[dict(write, size=5)]), dict(guard, writes=[dict(write, base='0x2')]),
                       dict(guard, writes=[dict(call='0x0', offset=-4, size=4)])]:
            new = parse(rom, first, dict(call, a5_guard=change), end)
            self.assertEqual(fw.compare(new, old, None, None), {'weaker_evidence': ['0x2']})
        self.assertEqual(fw.compare(parse(rom, first, call, end), old, None, None), {'weaker_evidence': ['0x2']})
        for change in [dict(complete=True), dict(stack_exclusions=guard['fixed']),
                       dict(a5_guard=dict(writes=[dict(write, offset=-3, size=2)], fixed=[]))]:
            self.assertEqual(fw.compare(parse(rom, first, dict(call, **change), end), old, None, None), {})

    def test_word_contract_validates_address_bus_and_range(self):
        rom = image('4e71 4e75', '0:0xfffffe:4')
        stack = (0x100, 0x200)
        bounds = fw.word_bounds(['2:32767:1', '0x10000fe:0x7ffe:2', '512:0:1'], rom, stack)
        self.assertEqual(bounds[254], (0x10000fe, 32766, 2))
        for specs in [['2:0:2', '0x1000002:0:2'], ['2:2:2', '2:2:1'], ['0x1000000:0:1'], ['0xfffffffe:2:2'],
                      ['0x1000100:2:2'], ['0x1fe:2:2'], ['0x100000000:0:1'], ['3:4:1'], ['-2:0:1'],
                      ['2:4'], ['2:4:1:2'], ['2:32768:2'], ['2:-2:2'], ['2:3:2'], ['2:4:0'], ['2:6:3']]:
            with self.subTest(specs=specs), self.assertRaises(ValueError):
                fw.word_bounds(specs, rom, stack)

    def test_byte_contract_checks_both_word_lanes_rom_and_stack_on_the_bus(self):
        rom = image('4e71 4e75', '0:0xfffffe:4')
        stack = (0xff000100, 0xff000200)
        words = fw.word_bounds(['0x1000020:2:1'], rom, stack)
        values = fw.byte_values(['0xff000002:0', '0x1f:0xff', '34:255', '255:1', '512:2'], rom, stack, words)
        self.assertEqual(values[2], (0xff000002, 0))
        self.assertEqual(values[31], (31, 255))
        for specs in [['2:0', '0x1000002:0'], ['3:1', '3:2'], ['0x1000001:0'], ['0xffffffff:2'],
                      ['0x1000100:2'], ['0x1ff:2'], ['32:0'], ['0xff000021:1'], ['0x100000000:0'],
                      ['2:256'], ['3:-1'], ['-1:0'], ['2:'], [':1'], ['2'], ['2:4:1'], ['2:+1'], [' 2:0']]:
            with self.subTest(specs=specs), self.assertRaises(ValueError):
                fw.byte_values(specs, rom, stack, words)

    def test_register_word_guard_needs_matching_reads_and_all_writes_disjoint(self):
        rom = image('3010 6102 4e92 4e75')
        first = [row(0, text='move.w (a0),d0'), row(2, 'call', 'bsr.b $6', target=6)]
        end = row(6, 'return', 'rts', entry=True)
        call = dict(row(4, 'call', 'jsr (a2)'), candidates=['0x6'])
        stack = (0x100, 0x200)
        words = fw.word_bounds(['0x1000020:4:1', '0x30:0:2'], rom, stack)
        read = dict(pc='0x0', address='0x20', maximum=4, stride=1)
        second = dict(read, address='0x30', maximum=0, stride=2)
        write = dict(call='0x2', offset=-2, size=2, base='0x1000100')
        fixed = dict(address='0x200', size=4)
        guard = dict(reads=[read, second], writes=[write], fixed=[fixed])
        guarded = dict(call, word_guard=guard)
        marked = dict(guarded, word_resolved=True)

        def check(site, bounds=words, window=stack, tail=end):
            sites = fw.parse(map(json.dumps, [*first, site, tail]), rom, window, words=bounds)
            return fw.measure(rom, sites, None, None, window, words=bounds)

        result = check(marked)
        self.assertEqual(result['indirect'][0]['word_guard'], guard)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_words'], 1)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_stack'], 0)
        self.assertNotIn('resolved_indirect_calls_under_profile', result['totals'])
        self.assertEqual(check(marked, tail=row(6, 'bad', '(bad)'))['totals']['word_resolved_calls'], 0)
        self.assertEqual(check(guarded, window=None)['totals']['word_resolved_calls'], 0)
        with self.assertRaises(ValueError):
            check(marked, bounds=None)
        for change in [dict(writes=[dict(write, size=3)]), dict(fixed=[dict(fixed, address='0x1ff')]),
                       dict(writes=[dict(call='0x2', offset=-2, size=2)])]:
            site = dict(guarded, word_guard=dict(guard, **change))
            self.assertEqual(check(site)['words']['contract_only'], [])
            with self.assertRaisesRegex(ValueError, 'word_resolved'):
                check(dict(site, word_resolved=True))
        invalid = [guarded, dict(call, word_resolved=True), dict(marked, complete=True), dict(marked, flow='jump'),
                   dict(marked, conditional=True), dict(marked, candidates=['0x0', '0x6']),
                   dict(marked, a5_guard=dict(writes=[write], fixed=[]), a5_resolved=True),
                   dict(marked, stack_exclusions=[fixed], stack_resolved=True),
                   dict(marked, frame_guard=dict(crossings=[dict(call='0x2', callee='0x6', register='a2')]))]
        invalid.extend(dict(guarded, word_resolved=v) for v in [None, False, 1, 'true'])
        guards = [None, {}, dict(guard, ram=True), dict(guard, writes=[]), dict(guard, fixed=None),
                  dict(guard, writes=[dict(write, call='0x0')])]
        guards.extend(dict(guard, reads=v) for v in [None, [], {}, [None], [second, read],
                                                      [read, dict(read, address='0x020')]])
        guards.extend(dict(guard, reads=[v]) for v in [dict(read, extra=True), dict(read, address='0x22'),
                      dict(read, maximum=2), dict(read, maximum=4.0), dict(read, stride=True), dict(read, stride=2),
                      dict(read, pc='0x2'), dict(read, pc='0x6'), dict(read, pc='0x8')])
        invalid.extend(dict(marked, word_guard=v) for v in guards)
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(bad)

    def test_vector_sp_yields_only_a_conditional_even_floor(self):
        data = bytes.fromhex('4e71 00000200 00000108 4e92 4e75')
        rom = fw.Image(data, SimpleNamespace(map=['2:0x100:12'], entry=[], vectors='0x100:2', base_address=None))
        site = dict(row(0x108, 'call', 'jsr (a2)', entry=True), candidates=['0x10a'])
        for start, expected in [(0x180, '0x182'), (0x1fc, None), (0x1ff, None), (0x200, '0x10c')]:
            writes = [dict(address=hex(start), size=1), dict(address='0x300', size=4)]
            sites = parse(rom, dict(site, stack_exclusions=writes), row(0x10a, 'return', 'rts'))
            report = fw.measure(rom, sites, None, None)
            self.assertEqual(report['vector_initial_sp'], '0x200')
            self.assertEqual(report['indirect'][0]['conditional_min_low_if_high_is_vector_sp'], expected)
            self.assertNotIn('stack', report)
            self.assertEqual(report['totals']['resolved_indirect_calls_under_stack'], 0)

    def test_candidate_edges_do_not_count_as_proven_transfers(self):
        rom = image('4e90 4e75 4e75')
        call = row(0, 'call', 'jsr (a0)', entry=True)
        tail = [row(2, 'return', 'rts'), row(4, 'return', 'rts', entry=True)]
        old = parse(rom, dict(call, candidates=['0x4']), *tail)
        totals = fw.measure(rom, old, None, None)['totals']
        self.assertEqual((totals['candidate_edges'], totals['indirect_with_candidates']), (1, 1))
        self.assertEqual((totals['resolved'], totals['unresolved']), (0, 1))
        self.assertEqual(fw.compare(parse(rom, call, *tail), old, None, None), {'lost_candidates': ['0x0']})
        for bad in [['0x3'], ['0x8'], ['0x4', '0x4'], []]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(rom, dict(call, candidates=bad), *tail)

    def test_indirect_tables_share_slots_but_resolve_per_site(self):
        rom = image('4e90 4ed0 6102 4e75 4e75 00000008 00000006 00000008')
        table = dict(address='0xa', width=4, targets=['0x8', '0x6', '0x8'])
        edges = dict(candidates=['0x6', '0x8'], tables=[table])
        sites = parse(rom, dict(row(0, 'call', 'jsr (a0)', entry=True), **edges, complete=True),
                      dict(row(2, 'jump', 'jmp (a0)'), **edges),
                      row(4, 'call', 'bsr.b $8', target=8), row(6, 'return', 'rts'), row(8, 'return', 'rts'))
        result = fw.measure(rom, sites, None, None)
        totals = result['totals']
        self.assertEqual((totals['tables'], totals['table_slots'], totals['table_sites']), (1, 3, 2))
        self.assertEqual((totals['candidate_edges'], totals['distinct_candidates']), (4, 2))
        self.assertEqual((totals['resolved'], totals['resolved_direct'], totals['resolved_indirect']), (2, 1, 1))
        self.assertEqual((totals['unresolved'], totals['unresolved_direct'], totals['unresolved_indirect']), (1, 0, 1))
        self.assertEqual((totals['resolved_calls'], totals['resolved_indirect_calls']), (2, 1))
        self.assertEqual(result['indirect'], [
            dict(address='0x0', flow='call', mnemonic='jsr', **edges, complete=True, resolved=True),
            dict(address='0x2', flow='jump', mnemonic='jmp', **edges, complete=False, resolved=False)])

    def test_shared_dispatch_uses_union_of_multiple_tables(self):
        rom = image('4ed0 4e75 4e75 fffc fffc 00000004')
        first = dict(address='0x6', width=2, targets=['0x2', '0x2'])
        second = dict(address='0xa', width=4, targets=['0x4'])
        jump = dict(row(0, 'jump', 'jmp (a0)', entry=True), candidates=['0x2', '0x4'], complete=True)
        tail = [row(2, 'return', 'rts'), row(4, 'return', 'rts')]
        sites = parse(rom, dict(jump, tables=[first, second]), *tail)
        result = fw.measure(rom, sites, None, None)
        totals = result['totals']
        self.assertEqual((totals['tables'], totals['table_slots'], totals['table_sites']), (2, 3, 1))
        self.assertEqual((totals['resolved_indirect'], totals['candidate_edges']), (1, 2))
        self.assertEqual(result['indirect'][0]['tables'], [first, second])
        one = parse(rom, dict(jump, candidates=['0x4'], tables=[second]), *tail)
        self.assertEqual(fw.compare(sites, one, None, None), {})
        losses = fw.compare(one, sites, None, None)
        self.assertEqual(losses, {'lost_tables': ['0x0'], 'lost_candidates': ['0x0'], 'lost_resolved': ['0x0']})
        for tables in [[first], [second, first], [first, first, second], [first, second, second]]:
            with self.subTest(tables=tables), self.assertRaises(ValueError):
                parse(rom, dict(jump, tables=tables), *tail)
        with self.assertRaises(ValueError):
            parse(rom, dict(jump, tables=[first, second]), *tail, row(12))

    def test_state_word_is_optional_per_word_table_only(self):
        rom = image('4ed0 4e75 fffe fffe')
        jump = dict(row(0, 'jump', 'jmp (a0)', entry=True), candidates=['0x2'])
        table = dict(address='0x4', width=2, targets=['0x2'])
        other = dict(table, address='0x6')
        for reg, offset in [('a0', -32768), ('a2', 0), ('a7', 32767)]:
            tables = [dict(table, state_word=dict(register=reg, offset=offset)), other]
            sites = parse(rom, dict(jump, tables=tables), row(2, 'return', 'rts'))
            self.assertEqual(fw.measure(rom, sites, None, None)['indirect'][0]['tables'], tables)
        state = dict(register='a2', offset=0)
        invalid = [None, {}, [], dict(register='a2'), dict(state, extra=0)]
        invalid.extend(dict(state, register=v) for v in ['a8', 'd0', 'A0', None, 2])
        invalid.extend(dict(state, offset=v) for v in [-32769, 32768, True, 0.0, '0'])
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(rom, dict(jump, tables=[dict(table, state_word=bad)]))
        with self.assertRaises(ValueError):
            parse(rom, dict(jump, tables=[dict(table, width=4, state_word=state)]))
        with self.assertRaises(ValueError):
            parse(rom, dict(jump, tables=[table], state_word=state))

    def test_selector_origins_identify_calls_but_do_not_bound_state_word(self):
        # jmp (a0); bsr.s $12; ...; jsr (a1); rts; dc.w -2
        rom = image('4ed0 610e' + ' 4e71' * 6 + ' 4e91 4e75 fffe')
        jump = dict(row(0, 'jump', 'jmp (a0)', entry=True), candidates=['0x12'])
        tail = [row(2, 'call', 'bsr.b $12', target=18), row(16, 'call', 'jsr (a1)'),
                row(18, 'return', 'rts', entry=True)]
        table = dict(address='0x14', width=2, targets=['0x12'])
        state = dict(table, state_word=dict(register='a1', offset=-2))
        first = dict(call='0x2', offset=-2**31)
        second = dict(first, offset=2**31-1)
        last = dict(call='0x10', offset=-4)
        origins = [first, second, last]
        annotated = dict(state, selector_origins=origins)
        sites = parse(rom, dict(jump, tables=[annotated]), *tail)
        result = fw.measure(rom, sites, None, None)
        self.assertEqual(result['indirect'][0]['tables'], [annotated])
        self.assertFalse(result['indirect'][0]['resolved'])
        before = parse(rom, dict(jump, tables=[state], complete=True), *tail)
        self.assertEqual(fw.compare(sites, before, None, None), {'lost_resolved': ['0x0']})
        with self.assertRaises(ValueError):
            parse(rom, dict(jump, tables=[dict(table, selector_origins=origins)]), *tail)
        invalid = [None, {}, [], [None], [{}], [dict(first, extra=1)], [first, dict(first, call='0x02')],
                   [last, first], [second, first]]
        invalid.extend([dict(first, call=v)] for v in [2, '0x0', '0x4', '0x12', '0x100000000'])
        invalid.extend([dict(first, offset=v)] for v in [-2**31 - 1, 2**31, True, 0.0, '0'])
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(rom, dict(jump, tables=[dict(state, selector_origins=bad)]), *tail)

    def test_state_writes_are_unscored_and_must_reference_decoded_instructions(self):
        rom = image('4ed0 4e71 4e71 4e75 fffe fffe')
        jump = dict(row(0, 'jump', 'jmp (a0)'), candidates=['0x6'])
        tail = [row(2), row(4), row(6, 'return', 'rts')]
        table = dict(address='0x8', width=2, targets=['0x6', '0x6'])
        write = dict(pc='0x2', address='0x200', value=None)
        case = dict(slot=1, pc='0x4', value=65535)
        state = dict(table, state_word=dict(register='a0', offset=2),
                     selector_writes=[write, dict(write, address='0x202', value=17)],
                     transitions=[dict(case, slot=0, value=None), case])
        sites = parse(rom, dict(jump, tables=[state]), *tail)
        report = fw.measure(rom, sites, None, None)
        self.assertEqual(report['indirect'][0]['tables'], [state])
        self.assertFalse(report['indirect'][0]['resolved'])
        self.assertNotIn('words', report)
        for field, item in [('selector_writes', write), ('transitions', case)]:
            with self.assertRaises(ValueError):
                parse(rom, dict(jump, tables=[dict(table, **{field: [item]})]), *tail)
            invalid = [None, [], {}, [None], [dict(item, extra=1)], [item, item], state[field][::-1],
                       [dict(item, pc='0x8')], [dict(item, pc='0x3')]]
            invalid.extend([dict(item, value=v)] for v in [True, -1, 65536, 0.0, '7'])
            if field == 'transitions':
                invalid.extend([dict(item, slot=v)] for v in [-1, 2, True, 1.0, '0'])
            else:
                invalid.extend([dict(item, address=v)] for v in ['0x1', '0x100000000', 2])
            for bad in invalid:
                with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                    parse(rom, dict(jump, tables=[dict(state, **{field: bad})]), *tail)

    def test_indexed_word_guard_checks_load_chain_origins_and_slot_bounds(self):
        # Two calls to MOVE.W -2(a2),d0; MOVE.W $16(pc,d0.w),d1; JSR $16(pc,d1.w).
        code = '6104 6102 4e75 302a fffe 323b 000a 4ebb 1006 4e71 4e75 0006 0008 0008 4e75 4e75'
        head = [row(pc, 'call', 'bsr.b $6', target=6) for pc in (0, 2)]
        head += [row(4, 'return', 'rts'), row(6, text='move.w -2(a2),d0', size=4, entry=True),
                 row(10, text='move.w $16(pc,d0.w),d1', size=4)]
        tail = [row(18), row(20, 'return', 'rts'), row(28, 'return', 'rts'), row(30, 'return', 'rts')]
        table = dict(address='0x16', width=2, targets=['0x1c', '0x1e', '0x1e'],
                     state_word=dict(register='a2', offset=-2),
                     selector_origins=[dict(call='0x0', offset=-66), dict(call='0x2', offset=2)],
                     selector_writes=[dict(pc='0x12', address='0xfffffffe', value=4)],
                     transitions=[dict(slot=2, pc='0x12', value=None)])
        call = dict(row(14, 'call', 'jsr $16(pc,d1.w)', size=4), candidates=['0x1c', '0x1e'], tables=[table])
        first = dict(pc='0x6', address='0x42', maximum=0, stride=1)
        second = dict(pc='0x6', address='0xfffffffe', maximum=4, stride=2)
        guard = dict(reads=[first, second], writes=[], fixed=[])
        marked = dict(call, word_guard=guard, word_resolved=True)

        def check(site, a5=64, rom_code=code, prefix=head, suffix=tail, spec='0xfffffe:4:2'):
            rom = image(rom_code)
            words = fw.word_bounds(['0xaa000042:0:1', spec], rom)
            sites = fw.parse(map(json.dumps, [*prefix, site, *suffix]), rom, a5=a5, words=words)
            return fw.measure(rom, sites, None, None, a5=a5, words=words)

        result = check(marked)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_words'], 1)
        self.assertEqual(result['totals']['resolved_indirect_calls_under_profile'], 0)
        self.assertEqual(result['totals']['resolved_indirect_calls'], 0)
        self.assertEqual(result['indirect'][0]['word_guard'], guard)
        self.assertEqual(result['indirect'][0]['tables'], [table])
        self.assertEqual(check(marked, suffix=tail[:-1])['totals']['word_resolved_calls'], 0)
        self.assertEqual(check(call)['totals']['word_resolved_calls'], 0)
        invalid = [dict(marked, flow='jump'), dict(marked, complete=True), dict(call, word_guard=guard),
                   dict(marked, word_guard=dict(guard, fixed=[dict(address='0x100', size=1)])),
                   dict(marked, word_guard=dict(guard, writes=[dict(call='0x0', offset=1, size=2)]))]
        invalid.extend(dict(marked, word_guard=dict(guard, reads=reads)) for reads in [
            [first], [dict(first, address='0xaa000042'), second], [first, dict(second, pc='0xa')],
            [dict(first, pc='0x12'), dict(second, pc='0x12')]])
        invalid.extend(dict(marked, tables=[dict(table, **change)]) for change in [
            dict(state_word=dict(register='a2', offset=0)), dict(selector_origins=[dict(call='0x0', offset=0)]),
            dict(selector_writes=[dict(table['selector_writes'][0], value=1)]),
            dict(transitions=[dict(table['transitions'][0], value=6)])])
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(bad)
        for a5 in [None, 0x1000040]:
            with self.assertRaises(ValueError):
                check(marked, a5=a5)
        for maximum, stride in [(4, 1), (6, 2)]:
            reads = [first, dict(second, maximum=maximum, stride=stride)]
            with self.assertRaises(ValueError):
                check(dict(marked, word_guard=dict(guard, reads=reads)), spec=f'0xfffffe:{maximum}:{stride}')
        for op, wrong in [('302a', '3029'), ('323b', '303b'), ('000a', '100a'), ('4ebb', '4efb'), ('1006', '1008')]:
            with self.subTest(op=op), self.assertRaises(ValueError):
                check(marked, rom_code=code.replace(op, wrong))
        with self.assertRaises(ValueError):
            check(marked, prefix=head[:-1])

    def test_complete_requires_every_candidate_to_be_decoded(self):
        rom = image('4e90 4e75 303c 0000 ffff 4e75')
        tail = [row(2, 'return', 'rts'), row(4, size=4, text='move.w #0,d0'), row(8, 'bad', '(bad)')]
        call = dict(row(0, 'call', 'jsr (a0)', entry=True), candidates=['0x2'], complete=True)
        good = parse(rom, call, *tail)
        self.assertEqual(fw.measure(rom, good, None, None)['totals']['resolved_indirect'], 1)
        for to in ('0x6', '0x8', '0xa'):
            with self.subTest(to=to):
                sites = parse(rom, dict(call, candidates=['0x2', to]), *tail)
                result = fw.measure(rom, sites, None, None)
                self.assertEqual(result['totals']['resolved_calls'], 0)
                self.assertEqual(result['totals']['unresolved_indirect_calls'], 1)
                self.assertFalse(result['indirect'][0]['resolved'])
                self.assertEqual(fw.compare(sites, good, None, None), {'lost_resolved': ['0x0']})

    def test_earlier_table_slots_and_resolution_cannot_be_lost(self):
        rom = image('4ed0 4e75 4e75 fffc fffe fffc fffe')
        table = dict(address='0x6', width=2, targets=['0x2', '0x4', '0x2'])
        jump = dict(row(0, 'jump', 'jmp (a0)', entry=True), candidates=['0x2', '0x4'])
        tail = [row(2, 'return', 'rts'), row(4, 'return', 'rts')]
        old = parse(rom, dict(jump, complete=True, tables=[table]), *tail)
        saved = parse(rom, jump, *tail)
        self.assertEqual(fw.compare(old, saved, None, None), {})
        self.assertEqual(fw.compare(saved, old, None, None), {'lost_tables': ['0x0'], 'lost_resolved': ['0x0']})
        for targets in [['0x2', '0x4'], ['0x4', '0x2', '0x2']]:
            new = parse(rom, dict(jump, complete=True, tables=[dict(table, targets=targets)]), *tail)
            self.assertEqual(fw.compare(new, old, None, None), {'lost_tables': ['0x0']})
        extended = dict(table, targets=table['targets'] + ['0x4'])
        self.assertEqual(fw.compare(parse(rom, dict(jump, complete=True, tables=[extended]), *tail), old, None, None), {})

    def test_reject_invalid_proof_and_table_metadata(self):
        rom = image('4e90 4e75 fffe fffe 4e75', '0:0:8', '8:8:2')
        call = row(0, 'call', 'jsr (a0)', entry=True)
        candidate = dict(call, candidates=['0x2'])
        table = dict(address='0x4', width=2, targets=['0x2', '0x2'])
        invalid = [dict(call, complete=True), dict(call, tables=[table]), dict(candidate, table=table),
                   dict(candidate, candidates=['0x8', '0x2']), dict(candidate, flow='branch', complete=True),
                   dict(candidate, target='0x2', tables=[table])]
        invalid.extend(dict(candidate, complete=value) for value in [False, 1, None, 'true'])
        invalid.extend(dict(candidate, tables=value) for value in [None, [], table])
        invalid.extend(dict(candidate, tables=[value]) for value in [
            None, [], {}, dict(table, extra=1), dict(table, width=2.0), dict(table, width=1),
            dict(table, address='0x3'), dict(table, address='0x6'), dict(table, address='0x10'),
            dict(table, targets=[]), dict(table, targets='0x2'), dict(table, targets=[2]),
            dict(table, targets=['0x8']), dict(table, targets=['0x2', '0x8'])])
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(rom, bad)

    def test_table_data_cannot_be_counted_as_instructions_or_destinations(self):
        rom = image('303c 0000 0000 4ed0 4e75')
        table = dict(address='0x2', width=2, targets=['0x8', '0x8'])
        jump = dict(row(6, 'jump', 'jmp (a0)'), candidates=['0x8'], complete=True, tables=[table])
        for bad in [row(0, size=4, text='move.w #0,d0'), row(2), row(4, 'bad', '(bad)'),
                    dict(row(0, 'call', 'jsr (a0)'), candidates=['0x4'])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(rom, bad, jump, row(8, 'return', 'rts'))

    def test_per_pc_losses_even_when_totals_improve(self):
        rom = image('6102 4e75 4e75 4e75 4e75')
        old = parse(rom, row(0, 'call', 'bsr.b $4', target=4, entry=True), row(2, 'return', 'rts'),
                    row(4, 'return', 'rts', entry=True))
        new = parse(rom, row(0, 'call', 'bsr.b $6', target=6, entry=True), row(4, 'return', 'rts'),
                    row(6, 'return', 'rts', entry=True), row(8, 'return', 'rts', entry=True))
        losses = fw.compare(new, old, None, {0, 4, 8})
        self.assertEqual(losses['lost_functions'], ['0x4'])
        self.assertEqual(losses['lost_instructions'], ['0x2'])
        self.assertEqual(losses['lost_transfers'], ['0x0'])
        self.assertEqual(losses['lost_resolved'], ['0x0'])
        self.assertEqual(losses['new_false_positives'], ['0x6'])

    def test_new_gap_in_extension_but_not_in_newly_reached_code(self):
        rom = image('303c 1234 4e75 ffff')
        old = parse(rom, row(0, text='move.w #$1234,d0', size=4, entry=True))
        new = parse(rom, row(0, entry=True), row(2, 'bad', '(bad)'), row(6, 'bad', '(bad)'))
        self.assertEqual(fw.compare(new, old, None, None)['new_bad'], ['0x2'])
        extended = parse(rom, row(0, text='move.w #$1234,d0', size=4, entry=True), row(6, 'bad', '(bad)'))
        self.assertEqual(fw.compare(extended, old, None, None), {})
        self.assertEqual(fw.compare(old, extended, None, None)['lost_attempts'], ['0x6'])

    def test_reject_invalid_json_and_cross_bank_lengths(self):
        rom = image('4e71 4e75', '0:0:2', '2:2:2')
        for rows in [[], [row(0), row(0)], [row(2), row(0)], [row(0, size=4)], [row(0, size=True)],
                     [row(1)], [row(4)], [row(0, entry=1)], [row(0, 'unknown')], [row(0, target=0)],
                     [row(0, 'bad', '(bad)', 1)], [row(0, text='')], [{}], [dict(row(0), address=0)]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                parse(rom, *rows)
        for line in ['header', '', json.dumps(row(0)).replace('{', '{"size":2,')]:
            with self.subTest(line=line), self.assertRaises(ValueError):
                fw.parse([line], rom)

    def test_vector_roots_and_disassembly_exclude_the_table(self):
        # An extension starting at 0 cannot consume the table at 2. SP is not a root.
        data = bytes.fromhex('4eb9 00000000 00000012 00000014 ffffffff 4e75 4e73')
        args = SimpleNamespace(map=[], entry=[], vectors='2:4', base_address=None)
        rom = fw.Image(data, args)
        self.assertEqual(rom.roots, {18, 20})
        self.assertEqual(rom.code(0), bytes.fromhex('4eb9'))
        for rows in [[row(2)], [row(0, size=4)], [row(18, size=4), row(20)]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                parse(rom, *rows)
        for vectors in ['1:2', '2:6', '2:4:3']:
            args.vectors = vectors
            with self.subTest(vectors=vectors), self.assertRaises(ValueError):
                fw.Image(data, args)

    def test_ghidra_regions_preserve_vectors_and_file_offsets(self):
        data = bytes.fromhex('4e71 00000300 00000200 4e75 4e73')
        rom = fw.Image(data, SimpleNamespace(map=['0:0x100:12', '12:0x200:2'],
                                             entry=[], vectors='0x102:2', base_address=None))
        self.assertEqual(list(ghidra_rom.regions(rom)),
                         [(0, 256, 2, True), (2, 258, 8, False), (10, 266, 2, True), (12, 512, 2, True)])
        self.assertEqual(rom.roots, {512})

    def test_ghidra_discovery_is_distinct_from_decoding_at_a_supplied_pc(self):
        rom = image('6102 4e75 4ed0 4e75')
        sites = parse(rom, row(0, 'call', 'bsr.b $4', target=4, entry=True),
                      row(2, 'return', 'rts'), dict(row(4, 'jump', 'jmp (a0)', entry=True),
                                                  candidates=['0x2', '0x6'], complete=True),
                      row(6, 'return', 'rts'))
        ref = dict(version='example', language=ghidra_rom.LANGUAGE, functions=[0, 6], failed=[6],
                   listing={0: [2, 'bsr.b', 'call', [4]], 4: [2, 'jmp', 'jump', [2]], 6: [2, 'rts', '', []]},
                   extra={2: [2, 'RTS', '', []]}, switches={4: [6, 2]})
        result = fw.compare_ghidra(sites, ref)
        counts = result['totals']
        self.assertEqual((counts['common_instructions'], counts['sleigh_matches']), (3, 4))
        self.assertEqual((counts['shared_indirect_edges'], counts['indirect_exact']), (2, 1))
        self.assertEqual((counts['listing_indirect_edges'], counts['decompiler_extra_cases']), (1, 1))
        self.assertEqual(counts['proven_listing_indirect_edges'], 1)
        self.assertEqual(result['indirect']['0x4']['listing_targets'], ['0x2'])
        self.assertEqual(result['indirect']['0x4']['switch_cases'], ['0x2', '0x6'])
        classified = dict(sites)
        classified[0] = sites[0]._replace(flow='jump')
        kinds = fw.compare_ghidra(classified, ref)['totals']
        self.assertEqual((kinds['direct_target_matches'], kinds['flow_kind_differences'], kinds['direct_matches']), (1, 1, 0))
        self.assertEqual(result['only_tool_functions'], ['0x4'])
        self.assertEqual(result['only_ghidra_functions'], ['0x6'])
        self.assertEqual(result['only_tool_instructions'], ['0x2'])
        wrong = dict(sites)
        wrong[0] = sites[0]._replace(target=2)
        wrong[2] = sites[2]._replace(mnemonic='rte')
        new = fw.compare_ghidra(wrong, ref)
        self.assertEqual(fw.ghidra_gates(new, result, sites),
                         {'new_ghidra_decode_differences': ['0x2'], 'new_ghidra_direct_differences': ['0x0']})

    @unittest.skipUnless(importlib.util.find_spec('capstone'), 'needs Python capstone')
    def test_68000_reference_at_attempts_only_with_aliases_and_truncated_bank(self):
        rom = image('4eb9 51c8 fffe 4e75 4e71', '0:0x20:2', '2:0x100:8')
        sites = parse(rom, row(0x20, 'bad', '(bad)'), row(0x100, 'branch', 'DBF D0,$100', 4, 0x100, True),
                      row(0x104, 'return', 'rts'))
        ref, _ = fw.capstone_reference(rom, sites)
        self.assertEqual(ref, {0x20: None, 0x100: (4, 'dbf'), 0x104: (2, 'rts')})
        totals = fw.measure(rom, sites, ref, None)['totals']
        self.assertEqual((totals['agreements'], totals['neither']), (2, 1))
        self.assertEqual(totals['agreement_bytes'], 6)
        wrong = parse(rom, row(0x20, 'bad', '(bad)'), row(0x100, 'branch', 'dbra d0,$100', 2, 0x100, True),
                      row(0x104, 'return', 'rte'))
        self.assertEqual(fw.compare(wrong, sites, ref, None)['new_mnemonic_mismatches'], ['0x104'])
        self.assertEqual(fw.compare(wrong, sites, ref, None)['new_length_mismatches'], ['0x100'])
        self.assertEqual(fw.compare(sites, wrong, ref, None), {})


class Harness(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.rom = self.root / 'input rom'
        self.rom.write_bytes(bytes.fromhex('4e71 4e75'))
        self.report = self.root / 'report.json'

    def tool(self, name, rows, status=0, stack=None, a5=None, words=(), byte_values=()):
        script = self.root / name
        # Simulate an old tool rejecting unknown flags, or a new tool requiring the requested profile.
        check = ''
        for flag, value in [('--stack', stack), ('--a5', a5), *(('--word', spec) for spec in words or [None]),
                            *(('--byte', spec) for spec in byte_values or [None])]:
            check += (f'case " $* " in *" {flag} "*) exit 2;; esac\n' if value is None else
                      f'case " $* " in *" {flag} {value} "*) ;; *) exit 2;; esac\n')
        script.write_text('#!/bin/sh\n' + check + 'cat <<\'LINES\'\n' + ''.join(json.dumps(r) + '\n' for r in rows)
                          + f'LINES\nexit {status}\n')
        script.chmod(0o755)
        return script

    def invoke(self, tool, *args):
        return subprocess.run([sys.executable, fw.__file__, tool, self.rom, '--json', self.report, *args],
                              capture_output=True, text=True)

    def test_baseline_loss_fails_and_identical_input_passes(self):
        rows = [row(0x100, entry=True), row(0x102, 'return', 'rts')]
        old = self.tool('old', rows)
        new = self.tool('new', [rows[0], row(0x102, 'bad', '(bad)')])
        reviewed = self.root / 'functions'
        reviewed.write_text('256 # start\n')
        args = ['--base', old, '--base-address', '0x100', '--functions', reviewed, '--metrics']
        done = self.invoke(new, *args)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn('METRIC decoded_bytes=2\n', done.stdout)
        result = json.loads(self.report.read_text())
        self.assertEqual(result['input']['sha256'], hashlib.sha256(self.rom.read_bytes()).hexdigest())
        self.assertEqual(result['input']['maps'], [dict(address='0x100', size=4, offset=0)])
        self.assertEqual(result['regressions']['new_bad'], ['0x102'])
        self.assertEqual(result['base']['totals']['instructions'], 2)
        same = self.invoke(old, *args)
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertEqual(json.loads(self.report.read_text())['regressions'], {})

    def test_indirect_metrics_and_evidence_against_saved_schema(self):
        self.rom.write_bytes(bytes.fromhex('4ed0 4e75 fffe fffe'))
        jump = dict(row(0, 'jump', 'jmp (a0)', entry=True), candidates=['0x2'])
        table = dict(address='0x4', width=2, targets=['0x2', '0x2'])
        tail = row(2, 'return', 'rts')
        old = self.tool('old', [jump, tail])
        new = self.tool('new', [dict(jump, complete=True, tables=[table]), tail])
        done = self.invoke(new, '--base', old, '--metrics')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('Indirect: 0 -> 1 resolved, 1 -> 0 unresolved', done.stdout)
        for metric in ('resolved_indirect=1', 'unresolved_indirect=0', 'resolved_direct=0', 'tables=1',
                       'table_slots=2', 'table_sites=1', 'distinct_candidates=1'):
            self.assertIn(f'METRIC {metric}\n', done.stdout)
        result = json.loads(self.report.read_text())
        self.assertEqual(result['indirect'][0]['tables'], [table])
        self.assertFalse(result['base']['indirect'][0]['complete'])
        self.assertEqual(self.invoke(old, '--base', new).returncode, 1)
        self.assertEqual(json.loads(self.report.read_text())['regressions'],
                         {'lost_resolved': ['0x0'], 'lost_tables': ['0x0']})

    def test_only_current_tool_uses_stack_and_gate_remains_strict(self):
        self.rom.write_bytes(bytes.fromhex('4e92 4e93 4e75'))
        call = dict(row(0, 'call', 'jsr (a2)', entry=True), candidates=['0x4'])
        guarded = dict(call, stack_exclusions=[dict(address='0xffe', size=2)])
        tail = [dict(row(2, 'call', 'jsr (a3)'), candidates=['0x4'], complete=True), row(4, 'return', 'rts')]
        old = self.tool('old', [guarded, *tail])
        new = self.tool('new', [dict(guarded, stack_resolved=True), *tail], stack='0x1000:8192')
        args = ['--stack', '0x1000:8192', '--metrics']
        done = self.invoke(new, '--base', old, *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        for metric in ('stack_resolved_calls=1', 'resolved_indirect_calls_under_stack=2',
                       'resolved_indirect_calls=1', 'resolved=1', 'unresolved=1'):
            self.assertIn(f'METRIC {metric}\n', done.stdout)
        result = json.loads(self.report.read_text())
        self.assertEqual(result['stack'], dict(source='--stack', profile=dict(low='0x1000', high='0x2000'),
                                               contract_only=['0x0']))
        self.assertNotIn('stack', result['base'])
        self.assertEqual(result['base']['totals']['stack_resolved_calls'], 0)
        self.assertEqual(result['indirect'][0], dict(result['base']['indirect'][0], stack_resolved=True))
        self.assertFalse(result['indirect'][0]['resolved'])
        proven = self.tool('proven', [dict(call, complete=True), *tail])
        self.assertEqual(self.invoke(new, '--base', proven, *args).returncode, 1)
        self.assertEqual(json.loads(self.report.read_text())['regressions'], {'lost_resolved': ['0x0']})

    def test_stack_replay_profiles_keep_base_and_ghidra_strict(self):
        data = '518f 4eb9 0000 0010 4e90 4ea9 0002 4e75 4e75'
        self.rom.write_bytes(bytes.fromhex(data))
        head = [row(0, text='subq.l #8,a7', entry=True), row(2, 'call', 'jsr $10.l', size=6, target=16)]
        tail = [row(14, 'return', 'rts'), row(16, 'return', 'rts', entry=True)]
        calls = [dict(row(8, 'call', 'jsr (a0)'), candidates=['0x10']),
                 dict(row(10, 'call', 'jsr 2(a1)', size=4), candidates=['0x10'])]
        frames = [dict(crossings=[dict(call=hex(at), callee='0x10', register=reg)]) for at, reg in [(2, 'a0'), (8, 'a1')]]
        old = self.tool('old', [*head, *(dict(c, conditional=True, frame_guard=f) for c, f in zip(calls, frames)), *tail])
        strict = self.tool('strict', [*head, *(dict(c, complete=True) for c in calls), *tail])
        first = dict(call='0x2', callee='0x10', depth=4, outputs=[[0, 1], [4, 7]])
        second = dict(call='0x8', callee='0x10', depth=4, outputs=[])
        proofs = [dict(entry='0x0', depth=12, steps=13, crossings=[first]),
                  dict(entry='0x0', depth=12, steps=20, crossings=[first, second])]
        current = [*head, *(dict(c, stack_replay=p, stack_resolved=True) for c, p in zip(calls, proofs)), *tail]
        capture = self.root / 'replay.json'
        listing = {0: [2, 'subq.l', '', []], 2: [6, 'jsr', 'call', [16]], 8: [2, 'jsr', 'call', [16]],
                   10: [4, 'jsr', 'call', []], 14: [2, 'rts', '', []], 16: [2, 'rts', '', []]}
        capture.write_text(json.dumps(dict(input=image(data).layout, schema=ghidra_rom.SCHEMA,
                                          language=ghidra_rom.LANGUAGE, version='fixture', functions=[0, 16],
                                          failed=[], listing=listing, extra={}, switches={10: [16]})))
        stack = '0x100:0x10c'
        tool = self.tool('new', current, stack=stack, a5='32', words=['64:2:2'])
        args = ['--stack', stack, '--a5', '32', '--word', '64:2:2', '--ghidra', capture, '--metrics']
        done = self.invoke(tool, '--base', old, *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        for metric in ['stack_replay_calls=2', 'stack_replay_crossings=3', 'resolved_indirect_calls=0',
                       'stack_resolved_calls=0', 'resolved_indirect_calls_under_stack=2',
                       'resolved_indirect_calls_under_profile=2', 'resolved_indirect_calls_under_words=2',
                       'ghidra_stack_replay_listing_indirect_edges=1', 'ghidra_proven_listing_indirect_edges=0']:
            self.assertIn(f'METRIC {metric}\n', done.stdout)
        result = json.loads(self.report.read_text())
        self.assertEqual(result['stack']['replay'], dict(sites=['0x8', '0xa'], max_depth=12, steps=33,
                                                        crossings=3, output_bytes=8))
        self.assertEqual([site['stack_replay'] for site in result['indirect']], proofs)
        self.assertTrue(all(site['stack_resolved'] and not site['resolved'] for site in result['indirect']))
        self.assertEqual(result['ghidra']['totals']['indirect_exact'], 0)
        self.assertTrue(result['ghidra']['indirect']['0x8']['stack_replay'])
        self.assertEqual(result['base']['totals']['stack_replay_calls'], 0)
        self.assertNotIn('stack', result['base'])
        self.assertEqual(self.invoke(tool, '--base', strict, *args).returncode, 1)
        self.assertEqual(json.loads(self.report.read_text())['regressions'], {'lost_resolved': ['0x8', '0xa']})

    def test_a5_profiles_only_current_tool_and_tallies_each_site_once(self):
        self.rom.write_bytes(bytes.fromhex('4e90 4e91 4e92 4e93 4e94 4e75'))
        calls = [dict(row(i * 2, 'call', f'jsr (a{i})', entry=i == 0), candidates=['0xa']) for i in range(5)]
        end = row(10, 'return', 'rts')
        fixed = [dict(address='0x40', size=4)]
        w = dict(call='0x0', offset=-1, size=1)
        known = dict(writes=[dict(w, base='0x20')], fixed=[])
        unknown = dict(writes=[dict(w, call='0x2')], fixed=fixed)
        calls[0].update(complete=True)
        calls[1].update(stack_exclusions=fixed)
        calls[2].update(a5_guard=known)
        calls[3].update(a5_guard=unknown)
        calls[4].update(a5_guard=dict(known, ram=True))
        old = self.tool('old', [*calls, end])
        proven = self.tool('proven', [*calls[:3], dict(row(6, 'call', 'jsr (a3)'), candidates=['0xa'], complete=True),
                                      calls[4], end])
        stack = '0x100:512'
        calls[1].update(stack_resolved=True)
        calls[2].update(a5_resolved=True)
        stack_tool = self.tool('stack', [*calls, end], stack=stack)
        done = self.invoke(stack_tool, '--base', old, '--stack', stack)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(self.report.read_text())
        self.assertEqual(result['totals']['resolved_indirect_calls_under_stack'], 3)
        self.assertNotIn('resolved_indirect_calls_under_profile', result['totals'])
        calls[3].update(a5_guard=dict(unknown, writes=[dict(unknown['writes'][0], base='0x20', assumed=True)]),
                        a5_resolved=True)
        calls[4].update(a5_resolved=True)
        new = self.tool('new', [*calls, end], stack=stack, a5='32')
        done = self.invoke(new, '--base', old, '--stack', stack, '--a5', '32', '--metrics')
        self.assertEqual(done.returncode, 0, done.stderr)
        for metric in ['stack_resolved_calls=1', 'a5_guarded_calls=3', 'a5_resolved_calls=3',
                       'a5_stack_resolved_calls=1', 'a5_profile_resolved_calls=2',
                       'resolved_indirect_calls_under_stack=3', 'resolved_indirect_calls_under_profile=5',
                       'resolved_indirect_calls=1', 'unresolved_indirect_calls=4']:
            self.assertIn(f'METRIC {metric}\n', done.stdout)
        result = json.loads(self.report.read_text())
        self.assertEqual(result['a5'], dict(source='--a5', profile='0x20', guarded=['0x4', '0x6', '0x8'],
                                            stack_only=['0x4'], profile_only=['0x6', '0x8']))
        self.assertEqual(result['stack']['contract_only'], ['0x2'])
        self.assertNotIn('profile', result['base']['a5'])
        for key in ['resolved', 'resolved_indirect_calls', 'unresolved', 'candidate_edges', 'instructions']:
            self.assertEqual(result['totals'][key], result['base']['totals'][key])
        done = self.invoke(new, '--base', proven, '--stack', stack, '--a5', '32')
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(json.loads(self.report.read_text())['regressions'], {'lost_resolved': ['0x6']})

    def test_frame_guards_group_sites_without_credit_under_any_profile(self):
        # bsr.s $10; jsr (a0)..(a4); rts; nop; rts
        self.rom.write_bytes(bytes.fromhex('610e 4e90 4e91 4e92 4e93 4e94 4e75 4e71 4e75'))
        calls = [row(0, 'call', 'bsr.b $10', target=16, entry=True)]
        calls.extend(dict(row(2 + 2*i, 'call', f'jsr (a{i})'), candidates=['0x10']) for i in range(5))
        calls[1].update(complete=True)
        calls[2].update(stack_exclusions=[dict(address='0x40', size=2)])
        calls[3].update(a5_guard=dict(writes=[dict(call='0x0', offset=2, size=2, base='0x20')], fixed=[], ram=True))
        calls[4].update(conditional=True, barriers=[dict(call='0x0', register='a0')])
        tail = [row(12, 'return', 'rts'), row(16, 'return', 'rts', entry=True)]
        old = self.tool('old', [*calls, *tail])
        strict = self.tool('strict', [*calls[:5], dict(calls[5], complete=True), *tail])
        crossing = dict(call='0x0', callee='0x10', register='a0')
        first = dict(crossings=[crossing, dict(crossing, register='a6'),
                                *(dict(crossing, call=hex(at)) for at in (2, 4, 6))])
        second = dict(crossings=[dict(crossing, call='0x8')], stream=True)
        calls[2].update(stack_resolved=True)
        calls[3].update(a5_resolved=True)
        calls[4].update(frame_guard=first)
        calls[5].update(frame_guard=second)
        new = self.tool('new', [*calls, *tail], stack='0x100:512', a5='32')
        args = ['--stack', '0x100:512', '--a5', '32', '--metrics']
        done = self.invoke(new, '--base', old, *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('METRIC frame_guarded_calls=2\n', done.stdout)
        self.assertIn('1 stream', done.stdout)
        result = json.loads(self.report.read_text())
        guarded = ['0x8', '0xa']
        self.assertEqual(result['frame_guards'], dict(sites=guarded, stream_sites=['0xa'], obligations=[
            dict(callee='0x10', register='a0', count=2, sites=guarded),
            dict(callee='0x10', register='a6', count=1, sites=['0x8'])]))
        self.assertEqual(result['blockers'], result['base']['blockers'])
        self.assertEqual([s['frame_guard'] for s in result['indirect'][-2:]], [first, second])
        totals = result['totals']
        self.assertEqual(totals['conditional_calls'], 1)
        self.assertEqual(totals['resolved_indirect_calls'], 1)
        self.assertEqual(totals['resolved_indirect_calls_under_stack'], 2)
        self.assertEqual(totals['resolved_indirect_calls_under_profile'], 3)
        self.assertEqual(totals['candidate_edges'], 5)
        self.assertEqual(self.invoke(new, '--base', strict, *args).returncode, 1)
        self.assertEqual(json.loads(self.report.read_text())['regressions'], {'lost_resolved': ['0xa']})

    def test_word_contracts_only_to_current_tool_and_do_not_replace_earlier_scores(self):
        self.rom.write_bytes(bytes.fromhex('3010 6108 4e91 4e92 4e93 4e94 4e75'))
        head = [row(0, text='move.w (a0),d0', entry=True), row(2, 'call', 'bsr.b $c', target=12)]
        calls = [dict(row(pc, 'call', f'jsr (a{(pc-2)//2})'), candidates=['0xc']) for pc in (4, 6, 8, 10)]
        end = row(12, 'return', 'rts', entry=True)
        write = dict(call='0x2', offset=-2, size=2)
        crossing = dict(call='0x2', callee='0xc', register='a2')
        frame = dict(crossings=[crossing])
        calls[0].update(complete=True)
        calls[1].update(a5_guard=dict(writes=[write], fixed=[]))
        calls[2].update(conditional=True, frame_guard=frame)
        calls[3].update(frame_guard=dict(crossings=[dict(crossing, call='0x8')]))
        old = self.tool('old', [*head, *calls, end])
        profile = dict(writes=[dict(write, base='0x20', assumed=True)], fixed=[])
        guard = dict(profile, reads=[dict(pc='0x0', address='0x40', maximum=4, stride=1)])
        calls[1].update(a5_guard=profile, a5_resolved=True)
        calls[2] = dict(row(8, 'call', 'jsr (a3)'), candidates=['0xc'], word_guard=guard, word_resolved=True)
        specs = ['0xff000040:4:1', '128:2:2']
        new = self.tool('new', [*head, *calls, end], stack='0x100:512', a5='32', words=specs)
        args = ['--stack', '0x100:512', '--a5', '32', '--word', specs[0], '--word', specs[1], '--metrics']
        done = self.invoke(new, '--base', old, *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        for metric in ['resolved_indirect_calls=1', 'resolved_indirect_calls_under_stack=1',
                       'resolved_indirect_calls_under_profile=2', 'word_resolved_calls=1',
                       'resolved_indirect_calls_under_words=3']:
            self.assertIn(f'METRIC {metric}\n', done.stdout)
        result = json.loads(self.report.read_text())
        contracts = [dict(address='0xff000040', maximum=4, stride=1), dict(address='0x80', maximum=2, stride=2)]
        self.assertEqual(result['words'], dict(source='--word', profile=contracts, guarded=['0x8'], contract_only=['0x8']))
        self.assertNotIn('words', result['base'])
        self.assertNotIn('resolved_indirect_calls_under_words', result['base']['totals'])
        self.assertEqual(result['base']['indirect'][2]['frame_guard'], frame)
        self.assertEqual(result['indirect'][2]['word_guard'], guard)
        self.assertTrue(result['indirect'][2]['word_resolved'])
        self.assertFalse(result['indirect'][2]['resolved'])
        strict = self.tool('strict', [*head, calls[0], dict(row(6, 'call', 'jsr (a2)'), candidates=['0xc']),
                                     dict(row(8, 'call', 'jsr (a3)'), candidates=['0xc'], complete=True), calls[3], end])
        self.assertEqual(self.invoke(new, '--base', strict, *args).returncode, 1)
        self.assertEqual(json.loads(self.report.read_text())['regressions'], {'lost_resolved': ['0x8']})

    def test_byte_contract_alone_implies_no_other_profile(self):
        rows = [row(0, entry=True), row(2, 'return', 'rts')]
        tool = self.tool('new', rows, byte_values=['0xffffffff:255'])
        done = self.invoke(tool, '--byte', '0xffffffff:255', '--base', self.tool('old', rows))
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(self.report.read_text())
        self.assertEqual(result['bytes']['profile'], [dict(address='0xffffffff', value=255)])
        self.assertEqual(result['totals']['resolved_indirect_calls_under_bytes'], 0)
        for key in ('stack', 'a5', 'words'):
            self.assertNotIn(key, result)
        self.assertNotIn('bytes', result['base'])
        for args, error in [(('--byte',), 'argument --byte'), (('--byte', '4:256'), 'VALUE in 0..255'),
                            (('--byte', '4:0', '--word', '4:0:1'), '--byte must not overlap'),
                            (('--word', '4:0:1', '--byte', '5:0'), '--byte must not overlap')]:
            with self.subTest(args=args):
                done = self.invoke(tool, *args)
                self.assertEqual(done.returncode, 2)
                self.assertIn(error, done.stderr)

    def test_ram_and_byte_replay_compose_without_leaking_into_strict_or_listing_evidence(self):
        data = '3010 610e 4e90 4e91 4e92 4a15 4e93 4e94 4e75 4e75'
        self.rom.write_bytes(bytes.fromhex(data))
        head = [row(0, text='move.w (a0),d0', entry=True), row(2, 'call', 'bsr.b $12', target=18)]
        calls = [dict(row(pc, 'call', f'jsr (a{n})'), candidates=['0x12']) for n, pc in enumerate((4, 6, 8, 12, 14))]
        calls[0].update(complete=True)

        def rows(c):
            return [*head, *c[:3], row(10, text='tst.b (a5)'), *c[3:], row(16, 'return', 'rts'),
                    row(18, 'return', 'rts', entry=True)]

        old = self.tool('old', rows(calls))
        strict = self.tool('strict', rows([*calls[:2], dict(calls[2], complete=True),
                                          dict(calls[3], complete=True), calls[4]]))
        more = self.tool('more', rows([*calls[:3], dict(calls[3], candidates=['0x0', '0x12']), calls[4]]))
        crossings = [dict(call=hex(pc), callee='0x12', depth=4, outputs=[]) for pc in (2, 4, 6, 8)]
        replay = dict(entry='0x0', depth=4, steps=8, crossings=crossings[:2])
        ram = dict(replay, steps=10, crossings=crossings[:3], base='0x80', writes=[dict(address='0x90', size=1)],
                   reads=[], visits=1)
        sampled = dict(ram, steps=15, crossings=crossings, reads=[dict(pc='0xa', address='0x80', value=255)])
        guard = dict(writes=[dict(call='0x2', base='0x80', assumed=True, offset=16, size=1)], fixed=[],
                     reads=[dict(pc='0x0', address='0x40', maximum=2, stride=2)])
        calls[1].update(stack_replay=replay, stack_resolved=True)
        calls[2].update(ram_replay=ram, ram_resolved=True)
        calls[3].update(ram_replay=sampled, byte_resolved=True)
        calls[4].update(word_guard=guard, word_resolved=True)
        specs = ['0xff000080:0xff', '0x81:0']
        tool = self.tool('new', rows(calls), stack='256:512', a5='128', words=['64:2:2'], byte_values=specs)
        args = ['--stack', '256:512', '--a5', '128', '--byte', specs[0], '--word', '64:2:2',
                '--byte', specs[1], '--metrics']
        done = self.invoke(tool, '--base', old, *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        for metric in ['resolved_indirect_calls=1', 'resolved_indirect_calls_under_stack=2',
                       'resolved_indirect_calls_under_profile=3', 'resolved_indirect_calls_under_words=4',
                       'resolved_indirect_calls_under_bytes=5', 'ram_resolved_calls=1', 'byte_resolved_calls=1']:
            self.assertIn(f'METRIC {metric}\n', done.stdout)
        result = json.loads(self.report.read_text())
        self.assertEqual(result['bytes']['contract_only'], ['0xc'])
        self.assertEqual(result['a5']['ram_only'], ['0x8'])
        self.assertNotIn('resolved_indirect_calls_under_bytes', result['base']['totals'])
        for key in ('resolved', 'unresolved', 'resolved_indirect_calls', 'candidate_edges', 'functions', 'instructions'):
            self.assertEqual(result['totals'][key], result['base']['totals'][key])
        for site, proof, flag in zip(result['indirect'][2:4], [ram, sampled], ['ram_resolved', 'byte_resolved']):
            self.assertEqual(site['ram_replay'], proof)
            self.assertTrue(site[flag])
            self.assertFalse(site['resolved'] or site['complete'])
        rom = image(data)
        sites = fw.parse(map(json.dumps, rows(calls)), rom, (256, 512), 128,
                         fw.word_bounds(['64:2:2'], rom), fw.byte_values(specs, rom))
        ref = dict(listing={8: [2, 'jsr', 'call', [18]], 12: [2, 'jsr', 'call', [18]]}, extra={}, functions=[],
                   failed=[], switches={8: [0]}, version='fixture', language=ghidra_rom.LANGUAGE)
        totals = fw.compare_ghidra(sites, ref)['totals']
        self.assertEqual(totals['ram_replay_listing_indirect_edges'], 1)
        self.assertEqual(totals['byte_replay_listing_indirect_edges'], 1)
        for key in ('indirect_exact', 'proven_listing_indirect_edges', 'stack_replay_listing_indirect_edges'):
            self.assertEqual(totals[key], 0)
        for base, losses in [(strict, {'lost_resolved': ['0x8', '0xc']}), (more, {'lost_candidates': ['0xc']})]:
            done = self.invoke(tool, '--base', base, *args)
            self.assertEqual(done.returncode, 1, done.stderr)
            self.assertEqual(json.loads(self.report.read_text())['regressions'], losses)

    def test_a5_accepts_only_unsigned_guest_addresses_and_does_not_imply_stack(self):
        rows = [row(0, entry=True), row(2, 'return', 'rts')]
        for spec in ['0', '0x0', '0xffffffff', '4294967295']:
            tool = self.tool('tool', rows, a5=spec)
            done = self.invoke(tool, '--a5', spec)
            self.assertEqual(done.returncode, 0, done.stderr)
            result = json.loads(self.report.read_text())
            self.assertEqual(result['a5']['profile'], hex(int(spec, 0)))
            self.assertNotIn('stack', result)
        for spec in ['', '-1', '0x', '+1', '0x100000000', '4294967296', '1:2', ' 1']:
            with self.subTest(spec=spec):
                self.assertEqual(self.invoke(self.tool('bad', rows, a5=spec), '--a5', spec).returncode, 2)

    def test_cached_ghidra_reference_cannot_be_reused_for_different_roots_or_bytes(self):
        tool = self.tool('tool', [row(0, entry=True), row(2, 'return', 'rts')])
        path = self.root / 'capture.json'
        path.write_text(json.dumps(dict(input=image('4e71 4e75').layout, schema=ghidra_rom.SCHEMA,
                                        language=ghidra_rom.LANGUAGE, version='fixture', functions=[0], failed=[],
                                        listing={0: [2, 'nop', '', []], 2: [2, 'rts', '', []]}, extra={}, switches={})))
        args = ['--ghidra', path, '--metrics']
        result = self.invoke(tool, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('METRIC ghidra_sleigh_matches=2', result.stdout)
        profiled = self.tool('profiled', [row(0, entry=True), row(2, 'return', 'rts')], stack='4:8', a5='0x0')
        reused = self.invoke(profiled, *args, '--stack', '4:8', '--a5', '0x0')
        self.assertEqual(reused.returncode, 0, reused.stderr)
        self.assertEqual(json.loads(self.report.read_text())['input'], json.loads(path.read_text())['input'])
        self.assertEqual(self.invoke(tool, *args, '--entry', '2').returncode, 2)
        self.assertEqual(self.invoke(tool, *args, '--base-address', '16').returncode, 2)
        self.rom.write_bytes(bytes.fromhex('4e75 4e71'))
        self.assertEqual(self.invoke(tool, *args).returncode, 2)
        self.rom.write_bytes(bytes.fromhex('4e71 4e75'))
        damaged = json.loads(path.read_text())
        damaged['extra'] = damaged['listing']
        path.write_text(json.dumps(damaged))
        self.assertEqual(self.invoke(tool, *args).returncode, 2)

    def test_empty_partial_failed_and_undecodable_are_not_passing_runs(self):
        old = self.tool('failed', [row(0, entry=True)], 3)
        new = self.tool('new', [row(0, entry=True)])
        self.assertEqual(self.invoke(new, '--base', old).returncode, 2)
        self.assertEqual(self.invoke(self.tool('empty', [])).returncode, 2)
        self.assertFalse(self.report.exists())
        self.assertEqual(self.invoke(new, '--entry', '2').returncode, 2)
        self.assertEqual(self.invoke(self.tool('bad', [row(0, 'bad', '(bad)')])).returncode, 1)


if __name__ == '__main__':
    unittest.main()
