/* WishBoard STM32G030F6P6TR bring-up. Compile-time options come from the
 * verified board manifest. HSI16 after power-on reset. No RTOS or heap.
 * Register definitions: STM32G030xx CMSIS device header and ST RM0454.
 */
#include <stdint.h>
#include <stdbool.h>
#include "wishboard_config.h"

#define REG32(p) (*(volatile uint32_t *)(uintptr_t)(p))
#define BIT(b) (1u << (b))
#define RCC_IOPENR REG32(0x40021034u)
#define RCC_APBENR1 REG32(0x4002103Cu)
#define GPIOA 0x50000000u
#define GPIOB 0x50000400u
#define MODER(p) REG32((p)+0u)
#define OTYPER(p) REG32((p)+4u)
#define BSRR(p) REG32((p)+0x18u)
#define AFRL(p) REG32((p)+0x20u)
#define UART 0x40004400u
#define UART_CR1 REG32(UART)
#define UART_BRR REG32(UART+0x0Cu)
#define UART_ISR REG32(UART+0x1Cu)
#define UART_TDR REG32(UART+0x28u)
#define I2C 0x40005400u
#define I_CR1 REG32(I2C)
#define I_CR2 REG32(I2C+0x04u)
#define I_TIMING REG32(I2C+0x10u)
#define I_ISR REG32(I2C+0x18u)
#define I_ICR REG32(I2C+0x1Cu)
#define I_RX REG32(I2C+0x24u)
#define I_TX REG32(I2C+0x28u)
#define TXIS BIT(1)
#define RXNE BIT(2)
#define NACKF BIT(4)
#define STOPF BIT(5)
#define TC BIT(6)
#define BUSY BIT(15)
#define ERRORS (NACKF | BIT(8) | BIT(9) | BIT(10) | BIT(12))
#define START BIT(13)
#define READ BIT(10)
#define AUTOEND BIT(25)
#define SYST_CSR REG32(0xE000E010u)
#define SYST_LOAD REG32(0xE000E014u)
#define SYST_VAL REG32(0xE000E018u)
#define TICK BIT(16)
#define F_CPU 16000000u

extern uint32_t _stack_top, _data_source, _data_start, _data_end, _bss_start, _bss_end;
void Reset_Handler(void) __attribute__((noreturn));
static void trap(void) { for (;;) __asm volatile ("wfi"); }
__attribute__((used, section(".vectors")))
const uintptr_t vectors[48] = {
    [0] = (uintptr_t)&_stack_top, [1] = (uintptr_t)Reset_Handler,
    [2 ... 47] = (uintptr_t)trap
};

/* SysTick is polled. Clear stale COUNTFLAG first. One extra tick covers
 * arbitrary phase at entry. Event waits are bounded even if SCL is held low. */
static void delay_ms(uint32_t ms) {
    (void)SYST_CSR;
    ++ms;
    while (ms) if (SYST_CSR & TICK) --ms;
}
static bool wait_event(uint32_t mask, bool set) {
    uint32_t remaining = 12;
    (void)SYST_CSR;
    while (remaining) {
        uint32_t state = I_ISR;
        if (state & ERRORS) return false;
        if (((state & mask) != 0u) == set) return true;
        if (SYST_CSR & TICK) --remaining;
    }
    return false;
}
static void bus_init(void) {
    I_CR1 = 0;
    (void)I_CR1;
    (void)I_CR1;
    (void)I_CR1;
    /* Standard-mode, PCLK=16 MHz. 250 ns per tPRESC, SCLH=19,
     * SCLL=21 ticks before rise/fall and synchronisation. */
    I_TIMING = 0x30621214u;
    I_CR1 = 1;
}
static void pins_init(void) {
    RCC_IOPENR |= BIT(0) | BIT(1);
    RCC_APBENR1 |= BIT(17) | BIT(21);
    (void)RCC_APBENR1;
    /* PA2 TX and PA3 RX use AF1. Do not reconfigure the SWD pins. */
    AFRL(GPIOA) = (AFRL(GPIOA) & ~0xFF00u) | 0x1100u;
    MODER(GPIOA) = (MODER(GPIOA) & ~0xF0u) | 0xA0u;
    /* PB6 SCL, PB7 SDA. PB3/4/5/8 share package pins, stay analog. */
    OTYPER(GPIOB) |= BIT(6) | BIT(7);
    AFRL(GPIOB) = (AFRL(GPIOB) & ~0xFF000000u) | 0x66000000u;
    MODER(GPIOB) = (MODER(GPIOB) & ~0xF000u) | 0xA000u;
#if WB_LED
    BSRR(GPIOA) = BIT(20);
    MODER(GPIOA) = (MODER(GPIOA) & ~(3u<<8)) | BIT(8);
#endif
    UART_CR1 = 0;
    UART_BRR = (F_CPU + WB_BAUD/2u) / WB_BAUD;
    UART_CR1 = BIT(0) | BIT(3); /* UE, TE. RX kept available, no receive ISR. */
    SYST_LOAD = F_CPU/1000u - 1u;
    SYST_VAL = 0;
    SYST_CSR = BIT(0) | BIT(2);
    bus_init();
}
static void serial(const char *message) {
    while (*message) {
        uint32_t guard = 200000;
        while (!(UART_ISR & BIT(7))) if (--guard == 0) return;
        UART_TDR = (uint8_t)*message++;
    }
}
static void number(int32_t value) {
    char buf[12];
    unsigned n = sizeof buf - 1u;
    buf[n] = '\0';
    uint32_t v = (uint32_t)value;
    if (value < 0) v = 0u - v;
    do {
        buf[--n] = (char)('0' + v%10u);
        v /= 10u;
    } while (v);
    if (value < 0) buf[--n] = '-';
    serial(&buf[n]);
}

/* Single write, direct read, or repeated START command/read. */
static bool transfer(uint8_t addr, const uint8_t *tx, uint8_t w, uint8_t *rx, uint8_t r) {
    const uint32_t target = (uint32_t)addr << 1;
    I_ICR = ERRORS | STOPF;
    if (!wait_event(BUSY,false)) goto failed;
    if (w) {
        I_CR2 = target | ((uint32_t)w << 16) | START | (r ? 0u : AUTOEND);
        for (uint8_t i=0; i<w; ++i) {
            if (!wait_event(TXIS,true)) goto failed;
            I_TX = tx[i];
        }
        if (r && !wait_event(TC,true)) goto failed;
    }
    if (r) {
        I_CR2 = target | READ | ((uint32_t)r << 16) | START | AUTOEND;
        for (uint8_t i=0; i<r; ++i) {
            if (!wait_event(RXNE,true)) goto failed;
            rx[i] = (uint8_t)I_RX;
        }
    }
    if (!wait_event(STOPF,true)) goto failed;
    I_ICR = STOPF;
    return true;
failed:
    I_ICR = ERRORS | STOPF;
    bus_init();
    return false;
}

#if WB_AHT
static uint8_t aht_crc(const uint8_t *p) {
    uint8_t crc = 0xff;
    for (unsigned i=0; i<6; ++i) {
        crc ^= p[i];
        for (unsigned bit=0; bit<8; ++bit)
            crc = (uint8_t)((crc<<1) ^ ((crc & 0x80u) ? 0x31u : 0u));
    }
    return crc;
}
static void air(void) {
    static const uint8_t cmd[] = {0xAC,0x33,0x00};
    uint8_t status, raw[7];
    /* A direct read puts 0x71 (address + R) on the bus. */
    if (!transfer(WB_AHT_ADDR,0,0,&status,1)) goto io_error;
    if (status & 0x80u) { serial("AHT20 BUSY\r\n"); return; }
    if ((status & 0x18u) != 0x18u) { serial("AHT20 CAL_REQUIRED\r\n"); return; }
    delay_ms(10);
    if (!transfer(WB_AHT_ADDR,cmd,3,0,0)) goto io_error;
    delay_ms(85);
    for (unsigned attempt=0; attempt<5; ++attempt) {
        if (!transfer(WB_AHT_ADDR,0,0,raw,7)) goto io_error;
        if (!(raw[0] & 0x80u)) {
            if (aht_crc(raw) != raw[6]) { serial("AHT20 CRC_ERROR\r\n"); return; }
            if ((raw[0] & 0x18u) != 0x18u) { serial("AHT20 CAL_REQUIRED\r\n"); return; }
            const uint32_t h = ((uint32_t)raw[1]<<12) | ((uint32_t)raw[2]<<4) | (raw[3]>>4);
            const uint32_t t = ((uint32_t)(raw[3]&15u)<<16) | ((uint32_t)raw[4]<<8) | raw[5];
            serial("AHT20 T_centiC=");
            number((int32_t)((t*20000ull+524288u)>>20)-5000);
            serial(" RH_centiPct=");
            number((int32_t)((h*10000ull+524288u)>>20));
            serial("\r\n");
            return;
        }
        delay_ms(10);
    }
    serial("AHT20 BUSY\r\n");
    return;
io_error:
    serial("AHT20 I2C_ERROR\r\n");
}
#endif

#if WB_VEML
static void light(void) {
    static const uint8_t setup[] = {0x00,0x00,0x00}; /* gain x1, 100 ms, awake */
    static const uint8_t channel = 0x04;
    uint8_t buf[2];
    if (!transfer(WB_VEML_ADDR,setup,3,0,0)) goto io_error;
    delay_ms(150);
    if (!transfer(WB_VEML_ADDR,&channel,1,buf,2)) goto io_error;
    serial("VEML7700 ALS_raw=");
    number((int32_t)buf[0] | ((int32_t)buf[1]<<8));
    serial(" gain=1 it_ms=100\r\n");
    return;
io_error:
    serial("VEML7700 I2C_ERROR\r\n");
}
#endif

void Reset_Handler(void) {
    uint32_t *src = &_data_source;
    for (uint32_t *p=&_data_start; p<&_data_end;) *p++ = *src++;
    for (uint32_t *p=&_bss_start; p<&_bss_end;) *p++ = 0;
    pins_init();
    serial("WishBoard G030 " WB_TAG "\r\n");
    delay_ms(120);
    for (;;) {
#if WB_LED
        BSRR(GPIOA) = BIT(4);
#endif
#if WB_AHT
        air();
#endif
#if WB_VEML
        light();
#endif
#if WB_LED
        BSRR(GPIOA) = BIT(20);
#endif
        delay_ms(2000);
    }
}
