/*******************************************************************************
 * @file
 * @brief Core application logic.
 *
 * The SDK's ot-rcp sample (openthread_app/ot-ncp/ot/app.c), altered for the
 * wp2 HAT: app_init() also sets the 2.4 GHz antenna switch (see
 * rcp_antenna_init()), and the factory diagnostics take `diag antenna`, which
 * chooses it and keeps the choice. Nothing else differs.
 *******************************************************************************
 * # License
 * <b>Copyright 2024 Silicon Laboratories Inc. www.silabs.com</b>
 *******************************************************************************
 *
 * SPDX-License-Identifier: Zlib
 *
 * The licensor of this software is Silicon Laboratories Inc.
 *
 * This software is provided 'as-is', without any express or implied
 * warranty. In no event will the authors be held liable for any damages
 * arising from the use of this software.
 *
 * Permission is granted to anyone to use this software for any purpose,
 * including commercial applications, and to alter it and redistribute it
 * freely, subject to the following restrictions:
 *
 * 1. The origin of this software must not be misrepresented; you must not
 *    claim that you wrote the original software. If you use this software
 *    in a product, an acknowledgment in the product documentation would be
 *    appreciated but is not required.
 * 2. Altered source versions must be plainly marked as such, and must not be
 *    misrepresented as being the original software.
 * 3. This notice may not be removed or altered from any source distribution.
 *
 ******************************************************************************/

#include <assert.h>
#include <stdarg.h>
#include <string.h>
#include <openthread-core-config.h>
#include <openthread/config.h>

#include <openthread/diag.h>
#include <openthread/ncp.h>
#include <openthread/tasklet.h>
#include <openthread/platform/diag.h>

#include "app.h"
#include "openthread-system.h"
#include "sl_gpio.h"

#include "reset_util.h"

#include "sl_component_catalog.h"
#include "sl_memory_manager.h"
#include "nvm3_default.h"

#if SL_OPENTHREAD_ENABLE_HOST_WAKE_GPIO
#include "sl_gpio.h"
sl_gpio_t host_wakeup_gpio;
#endif

/**
 * This function initializes the NCP app.
 *
 * @param[in]  aInstance  The OpenThread instance structure.
 *
 */
extern void otAppNcpInit(otInstance *aInstance);

static otInstance *sInstance = NULL;

void sl_ot_create_instance(void)
{
    sInstance = otInstanceInitSingle();
    assert(sInstance);
}

void sl_ot_ncp_init(void)
{
    otAppNcpInit(sInstance);
}

/******************************************************************************
 * Application Init.
 *****************************************************************************/
OT_TOOL_WEAK void sl_host_wakeup_init(void)
{
#if SL_OPENTHREAD_ENABLE_HOST_WAKE_GPIO
    host_wakeup_gpio.port = (uint8_t)SL_OPENTHREAD_HOST_WAKEUP_GPIO_PORT;
    host_wakeup_gpio.pin  = (uint8_t)SL_OPENTHREAD_HOST_WAKEUP_GPIO_PIN;
    sl_gpio_set_pin_mode(&host_wakeup_gpio, SL_GPIO_MODE_PUSH_PULL, 0);
#endif
}

/* The antenna switch (U3, SKY13370) level that selects the on-board
 * F-antenna (ANT1); the other throw is the J6 U.FL. wp2_mg24_app drives the
 * same switch on the same pin. */
#ifndef RCP_ANTENNA_ONBOARD_LEVEL
#define RCP_ANTENNA_ONBOARD_LEVEL 1
#endif

/* The antenna switch's control pin: PA00 (ports/wp2/WP2Hardware.md §1a). */
static const sl_gpio_t sAntennaPin = {.port = SL_GPIO_PORT_A, .pin = 0};

/* The antenna in use, as wp2_mg24_app's `coproc antenna` numbers its ports. */
#define RCP_ANTENNA_INTERNAL 0
#define RCP_ANTENNA_EXTERNAL 1

/* The choice, kept in NVM3 so the RCP's own resets (a reset from the host, ot-daemon
 * recovering a crashed RCP) keep it. A key in NVM3's application range, clear
 * of OpenThread's and the bootloader's. */
#define RCP_NVM3_KEY_ANTENNA 0x0A001U

static uint8_t sAntenna = RCP_ANTENNA_INTERNAL;

static void rcp_antenna_select(uint8_t aAntenna)
{
    bool level = (aAntenna == RCP_ANTENNA_INTERNAL) ? RCP_ANTENNA_ONBOARD_LEVEL : !RCP_ANTENNA_ONBOARD_LEVEL;

    (void)sl_gpio_set_pin_mode(&sAntennaPin, SL_GPIO_MODE_PUSH_PULL, level);
    sAntenna = aAntenna;
}

/* The stored antenna, else the on-board one: before the radio starts. */
static void rcp_antenna_init(void)
{
    uint8_t stored = RCP_ANTENNA_INTERNAL;

    if (nvm3_readData(nvm3_defaultHandle, RCP_NVM3_KEY_ANTENNA, &stored, sizeof(stored)) != SL_STATUS_OK ||
        stored > RCP_ANTENNA_EXTERNAL)
    {
        stored = RCP_ANTENNA_INTERNAL;
    }
    rcp_antenna_select(stored);
}

/* `diag antenna [internal|external]` (`ot-ctl diag antenna ...` on the Pi, in
 * diagnostics mode). The SDK's platform commands (efr32/diag.c) are a fixed
 * table, and OpenThread calls them from the object that defines its weak
 * default, out of the linker's reach; so the link wraps the command line
 * itself as the Spinel layer hands it over (-Wl,--wrap in the CMake project)
 * and takes `antenna` before passing the rest on. The output callback is
 * wrapped too, to answer through it. deploy/openthread/entrypoint.sh sets the
 * antenna the radio file names. */
otError __real_otDiagProcessCmdLine(otInstance *aInstance, const char *aString);
void    __real_otPlatDiagSetOutputCallback(otInstance *aInstance, otPlatDiagOutputCallback aCallback, void *aContext);

static otPlatDiagOutputCallback sDiagOutput;
static void                    *sDiagOutputContext;

void __wrap_otPlatDiagSetOutputCallback(otInstance *aInstance, otPlatDiagOutputCallback aCallback, void *aContext)
{
    sDiagOutput        = aCallback;
    sDiagOutputContext = aContext;
    __real_otPlatDiagSetOutputCallback(aInstance, aCallback, aContext);
}

static void rcp_diag_output(const char *aFormat, ...)
{
    va_list args;

    va_start(args, aFormat);
    if (sDiagOutput != NULL)
    {
        sDiagOutput(aFormat, args, sDiagOutputContext);
    }
    va_end(args);
}

static otError rcp_diag_antenna(uint8_t aArgsLength, char *aArgs[])
{
    uint8_t antenna;

    if (aArgsLength == 0)
    {
        rcp_diag_output("%s\r\n", sAntenna == RCP_ANTENNA_INTERNAL ? "internal" : "external");
        return OT_ERROR_NONE;
    }
    if (aArgsLength != 1)
    {
        return OT_ERROR_INVALID_ARGS;
    }
    if (strcmp(aArgs[0], "internal") == 0)
    {
        antenna = RCP_ANTENNA_INTERNAL;
    }
    else if (strcmp(aArgs[0], "external") == 0)
    {
        antenna = RCP_ANTENNA_EXTERNAL;
    }
    else
    {
        return OT_ERROR_INVALID_ARGS;
    }

    rcp_antenna_select(antenna);
    if (nvm3_writeData(nvm3_defaultHandle, RCP_NVM3_KEY_ANTENNA, &antenna, sizeof(antenna)) != SL_STATUS_OK)
    {
        rcp_diag_output("antenna %s, not stored\r\n", aArgs[0]);
        return OT_ERROR_FAILED;
    }
    rcp_diag_output("antenna %s\r\n", aArgs[0]);
    return OT_ERROR_NONE;
}

otError __wrap_otDiagProcessCmdLine(otInstance *aInstance, const char *aString)
{
    char  line[48];
    char *args[3];
    char *next;
    uint8_t count = 0;

    while (*aString == ' ')
    {
        aString++;
    }
    if (strncmp(aString, "antenna", 7) != 0 || (aString[7] != '\0' && aString[7] != ' ') ||
        strlen(aString) >= sizeof(line))
    {
        return __real_otDiagProcessCmdLine(aInstance, aString);
    }

    strcpy(line, aString);
    for (char *arg = strtok_r(line, " \r\n", &next); arg != NULL && count < 3; arg = strtok_r(NULL, " \r\n", &next))
    {
        args[count++] = arg;
    }
    return rcp_diag_antenna(count - 1, &args[1]);
}

void app_init(void)
{
    OT_SETUP_RESET_JUMP(argv);
    rcp_antenna_init();
    sl_host_wakeup_init();
}

/******************************************************************************
 * Application Process Action.
 *****************************************************************************/
void app_process_action(void)
{
    otTaskletsProcess(sInstance);
    otSysProcessDrivers(sInstance);
}

/******************************************************************************
 * Application Exit.
 *****************************************************************************/
void app_exit(void)
{
    otInstanceFinalize(sInstance);
    // TO DO : pseudo reset?
}
