/* STM32G030F6: flash 32 KiB, SRAM 8 KiB, no external loader. */
ENTRY(Reset_Handler)
MEMORY {
    FLASH (rx) : ORIGIN = 0x08000000, LENGTH = 32K
    RAM (rwx)  : ORIGIN = 0x20000000, LENGTH = 8K
}
_stack_top = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS {
    .vectors : { KEEP(*(.vectors)) } > FLASH
    .text : {
        *(.text*) *(.rodata*)
        . = ALIGN(4);
    } > FLASH
    .ARM.exidx : { *(.ARM.exidx*) } > FLASH
    .data : {
        . = ALIGN(4); _data_start = .;
        *(.data*)
        . = ALIGN(4); _data_end = .;
    } > RAM AT> FLASH
    _data_source = LOADADDR(.data);
    .bss (NOLOAD) : {
        . = ALIGN(4); _bss_start = .;
        *(.bss*) *(COMMON)
        . = ALIGN(4); _bss_end = .;
    } > RAM
    ASSERT(_bss_end <= _stack_top - 1024, "Need at least 1 KiB of stack")
    ASSERT(SIZEOF(.vectors) == 192, "Unexpected vector size")
}
