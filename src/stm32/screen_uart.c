// Raw byte bridge between the Klipper host and a serial touchscreen
// (Creality Ender-3 S1 / S1 Pro / S1 Plus DWIN or DACAI screen on USART2).
//
// The host sends bytes with "screen_uart_send" and receives whatever the
// screen transmits through "screen_uart_rx" messages. All protocol logic
// lives on the host (klippy/extras/creality_touchscreen.py).
//
// This file may be distributed under the terms of the GNU GPLv3 license.

#include <string.h> // memcpy
#include "autoconf.h" // CONFIG_MACH_STM32F4
#include "basecmd.h" // oid_alloc
#include "board/armcm_boot.h" // armcm_enable_irq
#include "board/io.h" // readb
#include "board/irq.h" // irq_disable
#include "command.h" // DECL_COMMAND
#include "internal.h" // enable_pclock
#include "sched.h" // DECL_TASK

#if CONFIG_STM32_SERIAL_USART2
#error "Screen UART uses USART2 - pick a different host connection"
#endif

DECL_CONSTANT_STR("RESERVE_PINS_screen_uart", "PA3,PA2");
DECL_CONSTANT("SCREEN_UART_BUFFER", 256);

#define SU_USART  USART2
#define SU_IRQn   USART2_IRQn
#define SU_RX_PIN GPIO('A', 3)
#define SU_TX_PIN GPIO('A', 2)
#define SU_AF     7

#define CR1_FLAGS (USART_CR1_UE | USART_CR1_RE | USART_CR1_TE \
                   | USART_CR1_RXNEIE)

// Ring buffers - 256 entries so uint8_t indexes wrap for free.
static uint8_t rx_buf[256], tx_buf[256];
static volatile uint8_t rx_head, rx_tail, tx_head, tx_tail;
static volatile uint8_t rx_overflow, tx_overflow;

static struct task_wake screen_uart_wake;

struct screen_uart {
    uint8_t oid;
};
static struct screen_uart *su_dev;

void
screen_uart_irq(void)
{
    uint32_t sr = SU_USART->SR;
    if (sr & (USART_SR_RXNE | USART_SR_ORE)) {
        // Reading SR then DR clears ORE
        uint8_t data = SU_USART->DR;
        uint8_t next = rx_head + 1;
        if (next != rx_tail) {
            rx_buf[rx_head] = data;
            rx_head = next;
        } else {
            rx_overflow = 1;
        }
        sched_wake_task(&screen_uart_wake);
    }
    if (sr & USART_SR_TXE && SU_USART->CR1 & USART_CR1_TXEIE) {
        uint8_t tail = tx_tail;
        if (tail == tx_head) {
            SU_USART->CR1 = CR1_FLAGS;
        } else {
            SU_USART->DR = tx_buf[tail];
            tx_tail = tail + 1;
        }
    }
}

static void
screen_uart_hw_init(uint32_t baud)
{
    enable_pclock((uint32_t)SU_USART);
    uint32_t pclk = get_pclock_frequency((uint32_t)SU_USART);
    uint32_t div = DIV_ROUND_CLOSEST(pclk, baud);
    SU_USART->BRR = (((div / 16) << USART_BRR_DIV_Mantissa_Pos)
                     | ((div % 16) << USART_BRR_DIV_Fraction_Pos));
    SU_USART->CR1 = CR1_FLAGS;
    armcm_enable_irq(screen_uart_irq, SU_IRQn, 1);
    gpio_peripheral(SU_RX_PIN, GPIO_FUNCTION(SU_AF), 1);
    gpio_peripheral(SU_TX_PIN, GPIO_FUNCTION(SU_AF), 0);
}

void
command_config_screen_uart(uint32_t *args)
{
    if (su_dev)
        shutdown("Only one screen_uart supported");
    struct screen_uart *su = oid_alloc(args[0], command_config_screen_uart
                                       , sizeof(*su));
    su->oid = args[0];
    su_dev = su;
    screen_uart_hw_init(args[1]);
}
DECL_COMMAND(command_config_screen_uart, "config_screen_uart oid=%c baud=%u");

void
command_screen_uart_send(uint32_t *args)
{
    oid_lookup(args[0], command_config_screen_uart);
    uint_fast8_t len = args[1];
    uint8_t *data = command_decode_ptr(args[2]);

    uint8_t head = tx_head;
    uint8_t used = head - tx_tail;
    if (len > 255 - used) {
        // Host paces its writes, so this should not happen - drop it
        tx_overflow = 1;
        return;
    }
    while (len--) {
        tx_buf[head] = *data++;
        head++;
    }
    tx_head = head;
    SU_USART->CR1 = CR1_FLAGS | USART_CR1_TXEIE;
}
// Allowed after a shutdown so the screen can still show the error page
DECL_COMMAND_FLAGS(command_screen_uart_send, HF_IN_SHUTDOWN,
                   "screen_uart_send oid=%c data=%*s");

void
screen_uart_task(void)
{
    if (!sched_check_wake(&screen_uart_wake) || !su_dev)
        return;
    uint8_t buf[48], count = 0;
    uint8_t tail = rx_tail, head = rx_head;
    while (tail != head && count < sizeof(buf)) {
        buf[count++] = rx_buf[tail];
        tail++;
    }
    rx_tail = tail;
    uint8_t flags = rx_overflow | (tx_overflow << 1);
    rx_overflow = tx_overflow = 0;
    if (count || flags)
        sendf("screen_uart_rx oid=%c flags=%c data=%*s"
              , su_dev->oid, flags, count, buf);
    if (tail != rx_head)
        sched_wake_task(&screen_uart_wake);
}
DECL_TASK(screen_uart_task);
