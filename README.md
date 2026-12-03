# RV32IM 어셈블러

Python 3.10 이상과 표준 라이브러리만 사용한다. 한 개의 어셈블리 소스에서 CPUlator DE10-Lite용 raw 이미지와 주소별 리스팅을 만든다.

```sh
python assembler.py examples/asm_example1.s
python -m unittest -v
```

첫 명령을 실행하면 입력 파일 옆에 `asm_example1.bin`(716바이트)과 `asm_example1.lst`가 생긴다. 리스팅에서 첫 주소 `00010000`, 첫 기계어 `04000137`을 확인할 수 있다. 이어지는 `00010113`과 함께 예제의 `li sp, STACK_TOP`을 구현한다. 이 예제에서 STACK_TOP은 소스가 정의한 0x04000000이다.

| 파일 | 내용 |
|---|---|
| assembler.py | 소스 해석, 심볼 배치, 바이너리·리스팅 출력 |
| isa.py | 가상 명령 확장과 명령어 인코딩 |
| examples/ | 제공된 원본 소스 4개와 각각의 .bin, .lst |
| test_assembler.py | 기계어 기준값, 경계값, 오류, 예제 재현 시험 |
| cpulator_load.py | 이미 만든 .bin의 바이트를 CPUlator 편집기에 옮기는 도구 |
| [동작 원리](docs/design.md) | 두 패스로 라벨 주소를 정하고 명령어를 인코딩하는 과정 |
| [검증 과정·결과와 오류 수정 내역](docs/verification.md) | 예제 4개의 변환·적재·실행 결과와 문제별 수정 및 재확인 |
| [AI 사용 프롬프트](docs/ai.md) | 실제 최초 요청과 재현용 초기 생성·검증 프롬프트 |

## CPUlator에서 실행하기

1. 위 명령으로 예제 1을 어셈블한다.
2. 아래 명령으로 로드용 텍스트를 만든다. 파일을 열어 전체 내용을 복사한다.
3. CPUlator의 RISC-V DE10-Lite 편집기에 붙여 넣고 **Compile and Load (F5)** 를 누른다. Disassembly 창에서 시작 주소 00010000을 확인한 뒤 **Continue (F3)** 를 누른다.
4. 예제 1은 Push buttons의 0번을 눌렀다 떼어 시작·정지하고 1번으로 초기화한다. 예제 2는 0번을 눌렀다 뗀 후 LEDR9가 켜질 때 다시 눌렀다 떼면 UART에 시간이 출력된다.

```sh
python cpulator_load.py examples/asm_example1.bin > load1.s
```

PowerShell에서 출력 파일의 문자 인코딩을 지정하려면 끝의 리디렉션 대신 `| Out-File -Encoding ascii load1.s`를 사용한다. 로드 도구는 파일의 바이트를 그대로 .byte로 나열하고 .org와 _start를 붙인다. CPUlator의 ELF 로더를 이용하면서 직접 생성한 기계어를 같은 주소에서 실행하기 위한 방식이다.

[CPUlator RISC-V DE10-Lite](https://cpulator.01xz.net/?sys=rv32-de10-lite)
