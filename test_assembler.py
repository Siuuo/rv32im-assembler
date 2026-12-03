import unittest
from pathlib import Path
from struct import unpack_from

from assembler import assemble
from cpulator_load import wrapper


class AssemblerTests(unittest.TestCase):
    def words(self, source, count):
        return unpack_from(f'<{count}I', assemble(source)[0])

    def test_formats(self):
        src = '''add t0,a0,a1
        srai a0,a1,31
        sw t0,8(sp)
        beq a0,a1,+8
        lui t0,0xff200
        jal x0,-4
        csrrsi zero,mstatus,8
        mret'''
        self.assertEqual(self.words(src, 8), (0x00b502b3, 0x41f5d513, 0x00512423,
            0x00b50463, 0xff2002b7, 0xffdff06f, 0x30046073, 0x30200073))

    def test_hi_lo(self):
        self.assertEqual(self.words('li t0,0x12345fff\nli t0,4096\nli t0,-2048', 5),
                         (0x123462b7, 0xfff28293, 0x12b7, 0x28293, 0x80000293))

    def test_forward_call_and_la(self):
        self.assertEqual(self.words('la t0,L\njal L\nret\nL: ret', 5),
                         (0x297, 0x01028293, 0x008000ef, 0x8067, 0x8067))

    def test_sections(self):
        src = """.data
.align 5
msg: .asciz "#,a"
.word .end
.bss
.align 6
buf: .space 9
.text
.global .end
.end: nop"""
        image, listing = assemble(src)
        self.assertEqual(image, b'\x13'+bytes(31)+b'#,a\0'+bytes.fromhex('00000100'))
        self.assertRegex(listing, r'buf\s+00010040 B')
        self.assertRegex(listing, r'_bss_end\s+00010049 B')
        self.assertRegex(listing, r'\.end\s+00010000 T G')

    def test_bad_source(self):
        for src in ['j missing','li x32,1','addi a0,a0,2048','lw x1,-2049(sp)',
                    'slli a0,a1,32','beq a0,a0,4096','j 1','j 1048576',
                    '.byte 256','.word 4294967296','.bss\n.word 1','.byte 0\n.half 1',
                    'bad: nop\nbad: ret','csrrsi x1,mtvec,32','fence x1','j L,L']:
            with self.subTest(src=src), self.assertRaises(ValueError):
                assemble(src)

    def test_examples(self):
        for src in sorted((Path(__file__).parent/'examples').glob('*.s')):
            image, listing = assemble(src.read_text(encoding='utf8'))
            self.assertEqual(image, src.with_suffix('.bin').read_bytes())
            self.assertEqual(listing, src.with_suffix('.lst').read_text(encoding='utf8'))
            rows = wrapper(image).splitlines()[4:]
            self.assertEqual(bytes(int(x) for r in rows for x in r[6:].split(',')), image)


if __name__ == '__main__':
    unittest.main()
