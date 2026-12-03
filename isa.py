"""RV32IM + machine CSRs. Each encoder returns one or two 32-bit words."""
import re

ABI = "zero ra sp gp tp t0 t1 t2 s0 s1 a0 a1 a2 a3 a4 a5 a6 a7 s2 s3 s4 s5 s6 s7 s8 s9 s10 s11 t3 t4 t5 t6".split()
REG = {**{f"x{i}": i for i in range(32)}, **dict(zip(ABI, range(32))), "fp": 8}
CSR = dict(zip("mstatus mie mtvec mscratch mepc mcause mtval mip mhartid".split(),
               (0x300, 0x304, 0x305, 0x340, 0x341, 0x342, 0x343, 0x344, 0xf14)))
R = {}
for high, names in [(0, "add sll slt sltu xor srl or and"),
                    (1, "mul mulh mulhsu mulhu div divu rem remu")]:
    R.update({name: (high, i) for i, name in enumerate(names.split())})
R.update(sub=(32, 0), sra=(32, 5))
I = dict(addi=0, slti=2, sltiu=3, xori=4, ori=6, andi=7)
LOAD = dict(lb=0, lh=1, lw=2, lbu=4, lhu=5)
STORE = dict(sb=0, sh=1, sw=2)
BRANCH = dict(beq=0, bne=1, blt=4, bge=5, bltu=6, bgeu=7)
SYSTEM = dict(ecall=0x73, ebreak=0x100073, fence=0x0ff0000f, mret=0x30200073, wfi=0x10500073)
CSR_OP = dict(csrrw=1, csrrs=2, csrrc=3, csrrwi=5, csrrsi=6, csrrci=7)


def bounds(value, low, high):
    if not low <= value <= high:
        raise ValueError(f"값 {value}의 허용 범위는 {low}..{high}")
    return value


def signed32(value):
    bounds(value, -(1 << 31), 0xffffffff)
    return ((value + (1 << 31)) & 0xffffffff) - (1 << 31)


def reg(name):
    if name not in REG:
        raise ValueError(f"잘못된 레지스터 {name}")
    return REG[name]


def itype(opcode, rd, f3, rs1, imm):
    return (imm & 4095) << 20 | rs1 << 15 | f3 << 12 | rd << 7 | opcode


def encode(op, args, pc, value, symbols):
    a = args
    if op in ('li', 'la'):
        rd, expr = a
        n = signed32(value(expr)) if op == 'li' else value(expr) - pc
        if op == 'li' and -2048 <= n <= 2047:
            return [itype(0x13, reg(rd), 0, 0, n)]
        hi = (n + 2048) >> 12
        upper = (hi & 0xfffff) << 12 | reg(rd) << 7 | (0x37 if op == 'li' else 0x17)
        return [upper, itype(0x13, reg(rd), 0, reg(rd), n - (hi << 12))]
    # Templates select original operands by index and insert fixed operands literally.
    aliases = {
        'mv': ('addi', 0, 1, '0'), 'not': ('xori', 0, 1, '-1'),
        'neg': ('sub', 0, 'zero', 1), 'nop': ('addi', 'zero', 'zero', '0'),
        'j': ('jal', 'zero', 0), 'call': ('jal', 'ra', 0),
        'ret': ('jalr', 'zero', '0(ra)'), 'beqz': ('beq', 0, 'zero', 1),
        'bnez': ('bne', 0, 'zero', 1), 'bgtz': ('blt', 'zero', 0, 1),
        'bltz': ('blt', 0, 'zero', 1), 'bgt': ('blt', 1, 0, 2),
        'ble': ('bge', 1, 0, 2), 'bgtu': ('bltu', 1, 0, 2),
        'bleu': ('bgeu', 1, 0, 2), 'csrr': ('csrrs', 0, 1, 'zero'),
        'csrw': ('csrrw', 'zero', 0, 1), 'csrs': ('csrrs', 'zero', 0, 1),
        'csrsi': ('csrrsi', 'zero', 0, 1), 'csrci': ('csrrci', 'zero', 0, 1)}
    if op in aliases:
        op, *template = aliases[op]
        if len(a) != sum(isinstance(x, int) for x in template):
            raise ValueError("가상 명령 피연산자 개수 오류")
        a = [a[x] if isinstance(x, int) else x for x in template]
    elif op == 'jr':
        rs, = a
        op, a = 'jalr', ['zero', f'0({rs})']
    elif op == 'jal' and len(a) == 1:
        a = ['ra', *a]

    if op in R:
        rd, rs, rt = map(reg, a)
        f7, f3 = R[op]
        word = f7 << 25 | rt << 20 | rs << 15 | f3 << 12 | rd << 7 | 0x33
    elif op in I or op in ('srai', 'srli', 'slli'):
        rd, rs, imm = a
        if op in I:
            f3, n = I[op], bounds(value(imm), -2048, 2047)
        else:
            f3 = 1 if op == 'slli' else 5
            n = bounds(value(imm), 0, 31) | (0x400 if op == 'srai' else 0)
        word = itype(0x13, reg(rd), f3, reg(rs), n)
    elif op in LOAD or op in STORE or op == 'jalr':
        operand, address = a
        match = re.fullmatch(r'(.*)\(\s*(\w+)\s*\)', address)
        if not match:
            raise ValueError(f"메모리 주소 형식 오류 {address}")
        rs = reg(match[2])
        n = bounds(value(match[1].strip() or '0'), -2048, 2047) & 4095
        rt = reg(operand)
        if op in STORE:
            word = (n >> 5) << 25 | rt << 20 | rs << 15 | STORE[op] << 12 | (n & 31) << 7 | 0x23
        else:
            word = itype(0x67 if op == 'jalr' else 3, rt, LOAD.get(op, 0), rs, n)
    elif op in BRANCH or op == 'jal':
        if op == 'jal':
            rd, target = a
            bits = 21
        else:
            rs, rt, target = a
            bits = 13
        n = value(target) - (pc if target in symbols else 0)
        bounds(n, -(1 << (bits-1)), (1 << (bits-1))-2)
        if n % 2:
            raise ValueError("분기·점프 거리는 짝수여야 함")
        if op == 'jal':
            word = ((n >> 20 & 1) << 31 | (n >> 1 & 1023) << 21 | (n >> 11 & 1) << 20
                    | (n & 0xff000) | reg(rd) << 7 | 0x6f)
        else:
            word = ((n >> 12 & 1) << 31 | (n >> 5 & 63) << 25 | reg(rt) << 20 | reg(rs) << 15
                    | BRANCH[op] << 12 | (n >> 1 & 15) << 8 | (n >> 11 & 1) << 7 | 0x63)
    elif op in ('lui', 'auipc'):
        rd, imm = a
        n = bounds(value(imm), -524288, 1048575)
        word = (n & 0xfffff) << 12 | reg(rd) << 7 | (0x37 if op == 'lui' else 0x17)
    elif op in CSR_OP:
        rd, csr, src = a
        addr = CSR[csr] if csr in CSR else bounds(value(csr), 0, 4095)
        rs = bounds(value(src), 0, 31) if op.endswith('i') else reg(src)
        word = itype(0x73, reg(rd), CSR_OP[op], rs, addr)
    elif op in SYSTEM and not a:
        word = SYSTEM[op]
    else:
        raise ValueError(f"지원하지 않는 명령 또는 잘못된 피연산자 {op}")
    return [word]
