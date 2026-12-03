"""Two-pass, single-file RV32 assembler. Usage: python assembler.py input.s"""
import argparse
import ast
import operator
import re
from dataclasses import dataclass
from pathlib import Path

from isa import bounds, encode, signed32

BASE = 0x10000
IDENT = r'[A-Za-z_.][A-Za-z_.0-9]*'
QUOTED = r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' '''
QUOTED = QUOTED.strip()
WIDTH = {'.byte': 1, '.half': 2, '.word': 4}
PRE = {'TEXT_START': BASE, '_stack_top': 0x40000}
RESERVED = set(PRE) | {'_data_start', '_bss_start', '_bss_end'}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.LShift: operator.lshift, ast.RShift: operator.rshift, ast.BitOr: operator.or_,
       ast.BitAnd: operator.and_, ast.BitXor: operator.xor}


def value(expr, symbols):
    def substitute(match):
        token = match[0]
        if token.startswith("'"):
            char = ast.literal_eval(token)
            if len(char) != 1:
                raise ValueError("문자 상수 길이 오류")
            return str(ord(char))
        if token not in symbols:
            raise ValueError(f"미정의 심볼 {token}")
        return str(symbols[token])

    expr = re.sub(r"'(?:\\.|[^'\\])*'|(?<![\w.])" + IDENT, substitute, expr)

    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return node.value
        if isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub, ast.Invert):
            return {ast.UAdd: operator.pos, ast.USub: operator.neg,
                    ast.Invert: operator.invert}[type(node.op)](visit(node.operand))
        if isinstance(node, ast.BinOp):
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Div):
                return (abs(left) // abs(right)) * (-1 if left * right < 0 else 1)
            if type(node.op) in OPS:
                if isinstance(node.op, (ast.LShift, ast.RShift)):
                    bounds(right, 0, 63)
                return OPS[type(node.op)](left, right)
        raise ValueError("지원하지 않는 수식")
    try:
        return visit(ast.parse(expr, mode='eval').body)
    except (SyntaxError, ZeroDivisionError) as err:
        raise ValueError(f"잘못된 수식 {expr}") from err


@dataclass
class Line:
    number: int
    source: str
    label: str
    op: str
    args: list


def parse(source):
    for number, original in enumerate(source.splitlines(), 1):
        line = re.sub(QUOTED + r'|#.*', lambda m: '' if m[0][0] == '#' else m[0], original).strip()
        if not line:
            continue
        label = ''
        match = re.match('(' + IDENT + r')\s*:\s*', line)
        if match:
            label, line = match[1], line[match.end():]
        parts = line.split(None, 1)
        args = []
        if len(parts) == 2:
            tokens = re.findall(QUOTED + r'''|[^,'"]+|.''', parts[1])
            args = ['']
            for token in tokens:
                if token == ',':
                    args.append('')
                else:
                    args[-1] += token
            args = [a.strip() for a in args]
        yield Line(number, original.strip(), label, parts[0].lower() if parts else '', args)


def strings(line):
    chunks = []
    for arg in line.args:
        if not re.fullmatch(r'"(?:\\.|[^"\\])*"', arg):
            raise ValueError("큰따옴표 문자열 필요")
        chunks.append(ast.literal_eval(arg).encode() + (b'\0' if line.op == '.asciz' else b''))
    return b''.join(chunks)


def assemble(source):
    sections = {name: [] for name in ('.text', '.data', '.bss')}
    section = '.text'
    symbols = PRE.copy()
    kinds = {k: '=' for k in PRE}
    names = RESERVED.copy()
    public = set()
    def define(name):
        if not re.fullmatch(IDENT, name) or name in names:
            raise ValueError(f"중복 또는 잘못된 심볼 {name}")
        names.add(name)

    try:
        for line in parse(source):
            op, args = line.op, line.args
            if line.label:
                define(line.label)
                sections[section].append(Line(line.number, line.source, line.label, '', []))
            if op in sections:
                if args:
                    raise ValueError("영역 지시어 피연산자 오류")
                section = op
            elif op == '.equ':
                name, expr = args
                define(name)
                symbols[name] = value(expr, symbols)
                kinds[name] = '='
            elif op in ('.global', '.globl'):
                name, = args
                public.add(name)
            elif op:
                sections[section].append(Line(line.number, line.source, '', op, args))

        pc = BASE
        records = []
        for section, lines in sections.items():
            if section != '.text':
                pc = (pc + 15) & ~15
                start = '_' + section[1:] + '_start'
                symbols[start], kinds[start] = pc, section[1].upper()
            for line in lines:
                op, args = line.op, line.args
                if line.label:
                    symbols[line.label], kinds[line.label] = pc, section[1].upper()
                    continue
                if section == '.bss' and op not in ('.space', '.align'):
                    raise ValueError(".bss에는 .space와 .align만 허용")
                if op in ('.align', '.space'):
                    expr, = args
                    n = value(expr, symbols)
                    size = -pc % (1 << bounds(n, 0, 31)) if op == '.align' else bounds(n, 0, 0xffffffff)
                elif op in WIDTH or op in ('.ascii', '.asciz'):
                    if not args:
                        raise ValueError("데이터 피연산자 필요")
                    size = WIDTH[op] * len(args) if op in WIDTH else len(strings(line))
                    if op in WIDTH and pc % WIDTH[op]:
                        raise ValueError(f"{op} 주소 정렬 오류")
                elif op.startswith('.') or section != '.text':
                    raise ValueError(f"{section}에서 지원하지 않는 항목 {op}")
                else:
                    if pc % 4:
                        raise ValueError("명령어 주소 정렬 오류")
                    size = 8 if op == 'la' else 4
                    if op == 'li':
                        _, expr = args
                        # Every label and reserved layout address is >= BASE.
                        if re.fullmatch(IDENT, expr) and expr not in symbols:
                            size = 8
                        else:
                            n = signed32(value(expr, symbols))
                            size = 4 if -2048 <= n <= 2047 else 8
                if section != '.bss':
                    records.append((pc, size, line))
                pc += size
            if section == '.data':
                file_end = pc
        symbols['_bss_end'], kinds['_bss_end'] = pc, 'B'
        if public - symbols.keys():
            raise ValueError(f"미정의 공개 심볼 {sorted(public - symbols.keys())}")
        image = bytearray(file_end - BASE)
        listing = []
        for addr, size, line in records:
            op, args = line.op, line.args
            if op in WIDTH:
                width = WIDTH[op]
                mask = (1 << (width * 8)) - 1
                data = bytearray()
                for expr in args:
                    n = bounds(value(expr, symbols), -(mask // 2)-1, mask)
                    data.extend((n & mask).to_bytes(width, 'little'))
            elif op in ('.ascii', '.asciz'):
                data = strings(line)
            elif op in ('.space', '.align'):
                data = bytes(size)
            else:
                words = encode(op, args, addr, lambda s: value(s, symbols), symbols)
                data = b''.join(w.to_bytes(4, 'little') for w in words)
            if len(data) != size:
                raise ValueError("두 패스 사이의 명령 크기 불일치")
            image[addr-BASE:addr-BASE+size] = data
            for i in range(0, size, 4):
                chunk = data[i:i+4]
                listing.append(f"{addr+i:08X}  {int.from_bytes(chunk, 'little'):0{2*len(chunk)}X}  "
                               + (line.source if i == 0 else ''))
        listing.append('\nSYMBOLS')
        for name, addr in sorted(symbols.items(), key=lambda item: (item[1], item[0])):
            listing.append(f"{name:<22} {addr & 0xffffffff:08X} {kinds[name]} {'G' if name in public else ''}")
        return bytes(image), '\n'.join(listing) + '\n'
    except (ValueError, SyntaxError, IndexError) as err:
        raise ValueError(f"{line.number}행 {line.source}\n  {err}") from err


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    options = parser.parse_args()
    path = options.source
    try:
        image, listing = assemble(path.read_text(encoding='utf-8-sig'))
        path.with_suffix('.bin').write_bytes(image)
        path.with_suffix('.lst').write_text(listing, encoding='utf-8')
    except (ValueError, OSError) as err:
        parser.exit(1, f"{path}: {err}\n")
    print(f"{path.name} -> {path.with_suffix('.bin').name} ({len(image)} bytes), {path.with_suffix('.lst').name}")


if __name__ == '__main__':
    main()
