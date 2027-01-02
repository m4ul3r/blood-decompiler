"""Independent Ghidra analysis of a mapped ROM. No bloodcomp results enter the project.

Capture the listing before asking SLEIGH to decode other aligned words. The latter
are decoder checks only, never evidence that Ghidra discovered additional code.
"""
import json
from pathlib import Path
import tempfile

# Ghidra's standard 68000 module has 020/030/040 and ColdFire, not a base 68000
# language. The default is a 68040. Pick the earliest classic model explicitly.
LANGUAGE = '68000:BE:32:MC68020'
SCHEMA = 1


def regions(image):
    """Split out the vector bytes as read-only data, not a second code seed."""
    for offset, start, size in image.maps:
        end = start + size
        cuts = [start, end]
        if image.table and start <= image.table[0] < end:
            cuts = sorted({*cuts, *image.table})
        for a, b in zip(cuts, cuts[1:]):
            yield offset + a - start, a, b - a, (a, b) != image.table


def initialize(program, api, image):
    from ghidra.program.model.data import ArrayDataType, DWordDataType
    from jpype import JByte

    space = program.getAddressFactory().getDefaultAddressSpace()
    for index, (offset, start, size, code) in enumerate(regions(image)):
        address = space.getAddress(start)
        block = api.createMemoryBlock(f'bank{index}', address, JByte[:](image.data[offset:offset + size]), False)
        block.setRead(True)
        block.setWrite(False)
        block.setExecute(code)
        if not code:
            api.createData(address, ArrayDataType(DWordDataType.dataType, size // 4, 4))
    for pc in sorted(image.roots):
        api.addEntryPoint(space.getAddress(pc))
    for pc in sorted(image.roots):
        address = space.getAddress(pc)
        api.disassemble(address)
        if program.getListing().getInstructionAt(address) is not None:
            api.createFunction(address, None)


def targets(addresses, space):
    return sorted({int(a.getOffset()) for a in addresses if a.getAddressSpace() == space})


def instruction(insn, space, analyzed):
    flow = insn.getFlowType()
    kind = ''
    if flow.isCall():
        kind = 'call'
    elif flow.isJump():
        kind = 'branch' if flow.isConditional() else 'jump'
    edges = []
    if kind:
        edges = targets(insn.getFlows() if analyzed else insn.getDefaultFlows(), space)
    return [int(insn.getLength()), str(insn.getMnemonicString()), kind, edges]


def extract(program, image):
    from ghidra.app.decompiler import DecompInterface, DecompileOptions
    from ghidra.app.util import PseudoDisassembler
    from ghidra.framework import Application
    from ghidra.program.model.lang import InsufficientBytesException, UnknownContextException, UnknownInstructionException
    from ghidra.util.task import TaskMonitor

    space = program.getAddressFactory().getDefaultAddressSpace()
    listing = {}
    for insn in program.getListing().getInstructions(True):
        addr = insn.getAddress()
        pc = int(addr.getOffset())
        if addr.getAddressSpace() == space and image.available(pc) >= insn.getLength():
            listing[pc] = instruction(insn, space, True)
    functions, failed, switches = [], [], {}
    dec = DecompInterface()
    try:
        options = DecompileOptions()
        options.grabFromProgram(program)
        dec.setOptions(options)
        if not dec.openProgram(program):
            raise ValueError(str(dec.getLastMessage()))
        for f in program.getFunctionManager().getFunctions(True):
            addr = f.getEntryPoint()
            pc = int(addr.getOffset())
            if f.isExternal() or addr.getAddressSpace() != space or not image.available(pc):
                continue
            functions.append(pc)
            result = dec.decompileFunction(f, 30, TaskMonitor.DUMMY)
            high = result.getHighFunction()
            if not result.decompileCompleted() or high is None:
                failed.append(pc)
                continue
            for table in high.getJumpTables():
                at = int(table.getSwitchAddress().getOffset())
                switches.setdefault(at, set()).update(targets(table.getCases(), space))
    finally:
        dec.dispose()
    if not listing or not functions:
        raise ValueError('Ghidra discovered no functions or instructions from the mapped roots')

    # PseudoDisassembler does not modify the listing. Decode all aligned positions,
    # not just the ones the current candidate happens to reach: the saved reference
    # can then be reused unchanged as future builds discover more code.
    pseudo = PseudoDisassembler(program)
    extra = {}
    for _, base, length, code in regions(image):
        if not code:
            continue
        for pc in range(base, base + length - 1, 2):
            if pc in listing:
                continue
            try:
                insn = pseudo.disassemble(space.getAddress(pc))
            except (InsufficientBytesException, UnknownInstructionException, UnknownContextException):
                continue
            if insn is not None and pc + insn.getLength() <= base + length:
                extra[pc] = instruction(insn, space, False)
    return dict(schema=SCHEMA, input=image.layout, language=LANGUAGE, version=str(Application.getApplicationVersion()),
                functions=functions, failed=failed, listing=listing, extra=extra,
                switches={pc: sorted(values) for pc, values in switches.items()})


def capture(image):
    try:
        import pyghidra
    except ImportError as error:
        raise ValueError('--ghidra needs PyGhidra and GHIDRA_INSTALL_DIR, or a saved capture') from error
    if not pyghidra.started():
        pyghidra.start(verbose=False)
    from java.lang import Object
    from ghidra.program.database import ProgramDB
    from ghidra.program.flatapi import FlatProgramAPI
    from ghidra.program.model.lang import LanguageID
    from ghidra.program.util import DefaultLanguageService
    from ghidra.util.task import TaskMonitor

    lang = DefaultLanguageService.getLanguageService().getLanguage(LanguageID(LANGUAGE))
    owner = Object()
    with tempfile.TemporaryDirectory(prefix='bloodcomp-ghidra-') as tmp:
        project = pyghidra.open_project(tmp, 'rom', create=True)
        try:
            program = ProgramDB('rom', lang, lang.getDefaultCompilerSpec(), owner)
            try:
                project.getProjectData().getRootFolder().createFile('rom', program, TaskMonitor.DUMMY)
                with pyghidra.transaction(program, 'Map raw ROM and seed declared entries'):
                    initialize(program, FlatProgramAPI(program), image)
                pyghidra.analyze(program)
                return extract(program, image)
            finally:
                program.release(owner)
        finally:
            project.close()


def _addresses(values):
    return isinstance(values, list) and all(type(pc) is int and 0 <= pc < 2**32 for pc in values)


def _check_capture(data, image):
    if not data['listing'] or not data['functions'] or not data['version']:
        raise ValueError('empty Ghidra capture')
    if not _addresses(data['functions']) or not _addresses(data['failed']) or not set(data['failed']) <= set(data['functions']):
        raise ValueError('invalid Ghidra function list')
    for pc in data['functions']:
        image.check_entry(pc)
    for field in ('listing', 'extra'):
        for pc, (size, name, kind, edges) in data[field].items():
            if (pc % 2 or type(size) is not int or not 0 < size <= image.available(pc) or size % 2
                    or not isinstance(name, str) or not name.strip() or kind not in ('', 'jump', 'branch', 'call')
                    or not _addresses(edges)):
                raise ValueError(f'invalid Ghidra instruction at {pc:#x}')
    if data['listing'].keys() & data['extra'].keys():
        raise ValueError('Ghidra listing and supplemental decodes overlap')
    for pc, targets in data['switches'].items():
        if pc not in data['listing'] or not _addresses(targets):
            raise ValueError(f'invalid Ghidra switch at {pc:#x}')


def reference(image, path):
    if path and path.exists():
        data = json.loads(path.read_bytes())
        if not isinstance(data, dict) or data.get('schema') != SCHEMA or data.get('language') != LANGUAGE or data.get('input') != image.layout:
            raise ValueError(f'{path}: Ghidra capture does not match the ROM, mappings, roots or language')
        try:
            for field in ('listing', 'extra', 'switches'):
                data[field] = {int(pc): row for pc, row in data[field].items()}
            _check_capture(data, image)
        except (AttributeError, KeyError, TypeError) as error:
            raise ValueError(f'{path}: incomplete Ghidra capture') from error
        return data
    data = capture(image)
    _check_capture(data, image)
    if path:
        # Do not overwrite a different experiment, even if two jobs capture at once.
        with Path(path).open('x') as file:
            json.dump(data, file, separators=(',', ':'))
    return data
