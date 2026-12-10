// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale.safe: outputs the core keeps safe, and keepalives it times
// (TheoryOfOps.md 5.12). The mechanism is the core's (safe_out.c); this is
// its Python face.
//
//   from nodescale import safe
//   off = safe.SPIFrame(board.MB1_CS, b"\x08\x12\x20")        # the expander's disable bit set
//   en = safe.Output(board.MB1_PWM, safe=0, freq=20000, frames=(off,))
//   en.drive(65535, 500)             # energised for 500 ms unless driven again
//   en.pulse(150)                    # a pulse, timed by the core
//   en.ramp(0, 1000, 1500)           # a soft stop; safe at 0
//   safe.settle_ms(1500)             # the core waits this long after parking, before a reset
//
// An Output is a declaration the core keeps in NV and applies at boot; the
// object is only a handle to it, released at a soft restart like any other,
// and constructing it again with the same arguments writes nothing.

#include <errno.h>
#include <string.h>

#include "py/runtime.h"
#include "py/mperrno.h"

#include "machine_port.h"
#include "modnodescale.h"
#include "safe_out.h"

// ----------------------------------------------------------------- frames

typedef struct {
  mp_obj_base_t base;
  safe_frame_t f;
} safe_frame_obj_t;

static const mp_obj_type_t safe_spi_frame_type;
static const mp_obj_type_t safe_i2c_frame_type;

static void frame_data(safe_frame_t *f, mp_obj_t data)
{
  mp_buffer_info_t buf;
  mp_get_buffer_raise(data, &buf, MP_BUFFER_READ);
  if (buf.len == 0 || buf.len > SAFE_FRAME_LEN) {
    mp_raise_ValueError(MP_ERROR_TEXT("data: 1 to 8 bytes"));
  }
  f->len = (uint8_t)buf.len;
  memcpy(f->data, buf.buf, buf.len);
}

// SPIFrame(cs, data, *, baudrate=1000000, polarity=0, phase=0)
static mp_obj_t spi_frame_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *all_args)
{
  enum { ARG_cs, ARG_data, ARG_baudrate, ARG_polarity, ARG_phase };
  static const mp_arg_t allowed_args[] = {
    { MP_QSTR_cs, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
    { MP_QSTR_data, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
    { MP_QSTR_baudrate, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 1000000 } },
    { MP_QSTR_polarity, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 0 } },
    { MP_QSTR_phase, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 0 } },
  };
  mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
  mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);
  safe_frame_obj_t *self = mp_obj_malloc(safe_frame_obj_t, type);
  memset(&self->f, 0, sizeof self->f);
  self->f.bus = SAFE_BUS_SPI;
  self->f.dev = (uint8_t)machine_pin_lookup(args[ARG_cs].u_obj)->index;
  if (args[ARG_baudrate].u_int <= 0) {
    mp_raise_ValueError(MP_ERROR_TEXT("baudrate"));
  }
  self->f.rate = (uint32_t)args[ARG_baudrate].u_int;
  self->f.mode = (uint8_t)((args[ARG_polarity].u_int ? 2 : 0) | (args[ARG_phase].u_int ? 1 : 0));
  frame_data(&self->f, args[ARG_data].u_obj);
  return MP_OBJ_FROM_PTR(self);
}

// I2CFrame(addr, data, *, freq=100000)
static mp_obj_t i2c_frame_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *all_args)
{
  enum { ARG_addr, ARG_data, ARG_freq };
  static const mp_arg_t allowed_args[] = {
    { MP_QSTR_addr, MP_ARG_REQUIRED | MP_ARG_INT, { .u_int = 0 } },
    { MP_QSTR_data, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
    { MP_QSTR_freq, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 100000 } },
  };
  mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
  mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);
  if (args[ARG_addr].u_int < 0 || args[ARG_addr].u_int > 0x7F) {
    mp_raise_ValueError(MP_ERROR_TEXT("addr: 7 bits"));
  }
  if (args[ARG_freq].u_int <= 0 || args[ARG_freq].u_int > 400000) {
    mp_raise_ValueError(MP_ERROR_TEXT("freq"));
  }
  safe_frame_obj_t *self = mp_obj_malloc(safe_frame_obj_t, type);
  memset(&self->f, 0, sizeof self->f);
  self->f.bus = SAFE_BUS_I2C;
  self->f.dev = (uint8_t)args[ARG_addr].u_int;
  self->f.rate = (uint32_t)args[ARG_freq].u_int;
  frame_data(&self->f, args[ARG_data].u_obj);
  return MP_OBJ_FROM_PTR(self);
}

static void frame_print(const mp_print_t *print, mp_obj_t self_in, mp_print_kind_t kind)
{
  (void)kind;
  const safe_frame_obj_t *self = MP_OBJ_TO_PTR(self_in);
  if (self->f.bus == SAFE_BUS_SPI) {
    mp_printf(print, "SPIFrame(%q, b'", machine_pin_by_index(self->f.dev)->name);
  } else {
    mp_printf(print, "I2CFrame(0x%02x, b'", self->f.dev);
  }
  for (unsigned int i = 0; i < self->f.len; i++) {
    mp_printf(print, "\\x%02x", self->f.data[i]);
  }
  mp_print_str(print, "')");
}

static MP_DEFINE_CONST_OBJ_TYPE(
  safe_spi_frame_type, MP_QSTR_SPIFrame, MP_TYPE_FLAG_NONE,
  make_new, spi_frame_make_new,
  print, frame_print
);

static MP_DEFINE_CONST_OBJ_TYPE(
  safe_i2c_frame_type, MP_QSTR_I2CFrame, MP_TYPE_FLAG_NONE,
  make_new, i2c_frame_make_new,
  print, frame_print
);

// Up to SAFE_FRAMES_MAX frames from a tuple or list; @p spi_only for a keepalive.
static unsigned int frames_from(mp_obj_t seq, safe_frame_t *out, bool spi_only)
{
  size_t n;
  mp_obj_t *items;
  mp_obj_get_array(seq, &n, &items);
  if (n > SAFE_FRAMES_MAX) {
    mp_raise_ValueError(MP_ERROR_TEXT("frames: two at most"));
  }
  for (size_t i = 0; i < n; i++) {
    if (!mp_obj_is_type(items[i], &safe_spi_frame_type) && (spi_only || !mp_obj_is_type(items[i], &safe_i2c_frame_type))) {
      mp_raise_TypeError(spi_only ? MP_ERROR_TEXT("frames: SPIFrame") : MP_ERROR_TEXT("frames: SPIFrame or I2CFrame"));
    }
    out[i] = ((safe_frame_obj_t *)MP_OBJ_TO_PTR(items[i]))->f;
  }
  return (unsigned int)n;
}

// A pin a live machine object or capture drives cannot become the core's: it
// would route over the safe level. Release it first.
static uint8_t free_pin(mp_obj_t pin_obj)
{
  mp_hal_pin_obj_t pin = machine_pin_lookup(pin_obj);
  const char *user = machine_port_pin_user(pin->index);
  if (user != NULL) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("%q is in use by %s: deinit() it first"), pin->name,
                      user);
  }
  return (uint8_t)pin->index;
}

static void raise_errno(int r)
{
  if (r == -EBUSY) {
    mp_raise_OSError(MP_EBUSY);   // a reset is under way
  }
  if (r == -ENOSPC) {
    mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("no room: four safe outputs (three PWM), two keepalives"));
  }
  mp_raise_ValueError(MP_ERROR_TEXT("not a safe output or keepalive the core can make"));
}

// ----------------------------------------------------------------- Output

typedef struct {
  mp_obj_base_t base;
  int handle;
  uint8_t pin;
} safe_output_obj_t;

static safe_output_obj_t *output_self(mp_obj_t self_in)
{
  safe_output_obj_t *self = MP_OBJ_TO_PTR(self_in);
  const safe_decl_t *d = safe_out_decl(self->handle);
  if (d == NULL || d->pin != self->pin) {
    mp_raise_OSError(MP_EPERM);   // forget(), or safe clear at the console
  }
  return self;
}

// Output(pin, *, safe=0, freq=0, frames=())
static mp_obj_t output_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *all_args)
{
  enum { ARG_pin, ARG_safe, ARG_freq, ARG_frames };
  static const mp_arg_t allowed_args[] = {
    { MP_QSTR_pin, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
    { MP_QSTR_safe, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 0 } },
    { MP_QSTR_freq, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 0 } },
    { MP_QSTR_frames, MP_ARG_KW_ONLY | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_PTR(&mp_const_empty_tuple_obj) } },
  };
  mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
  mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);
  safe_decl_t d;
  memset(&d, 0, sizeof d);
  d.pin = free_pin(args[ARG_pin].u_obj);
  if (args[ARG_safe].u_int != 0 && args[ARG_safe].u_int != 1) {
    mp_raise_ValueError(MP_ERROR_TEXT("safe: 0 or 1"));
  }
  d.safe = (uint8_t)args[ARG_safe].u_int;
  if (args[ARG_freq].u_int < 0) {
    mp_raise_ValueError(MP_ERROR_TEXT("freq"));
  }
  d.freq = (uint32_t)args[ARG_freq].u_int;
  d.nframes = (uint8_t)frames_from(args[ARG_frames].u_obj, d.frames, false);
  int h = safe_out_declare(&d);
  if (h < 0) {
    raise_errno(h);
  }
  safe_output_obj_t *self = mp_obj_malloc(safe_output_obj_t, type);
  self->handle = h;
  self->pin = d.pin;
  return MP_OBJ_FROM_PTR(self);
}

static uint16_t duty_arg(mp_obj_t v)
{
  mp_int_t duty = mp_obj_get_int(v);
  return (uint16_t)(duty < 0 ? 0 : duty > 65535 ? 65535 : duty);
}

static void check(int r)
{
  if (r == -EBUSY) {
    mp_raise_OSError(MP_EBUSY);   // a reset is under way: the outputs stay safe
  }
  if (r != 0) {
    mp_raise_ValueError(MP_ERROR_TEXT("out of range for this output"));
  }
}

// drive(value, lease_ms): energised at value (a duty, 0 to 65535; for a level
// output anything above 0) until lease_ms from now unless driven again; 0 is
// safe now.
static mp_obj_t output_drive(mp_obj_t self_in, mp_obj_t value, mp_obj_t lease_ms)
{
  safe_output_obj_t *self = output_self(self_in);
  check(safe_out_drive(self->handle, duty_arg(value), (uint32_t)mp_obj_get_int(lease_ms)));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(output_drive_obj, output_drive);

// pulse(ms, value=65535): energised for exactly ms, then safe.
static mp_obj_t output_pulse(size_t n_args, const mp_obj_t *args)
{
  safe_output_obj_t *self = output_self(args[0]);
  uint16_t duty = n_args > 2 ? duty_arg(args[2]) : 0xFFFFu;
  check(safe_out_pulse(self->handle, duty, (uint32_t)mp_obj_get_int(args[1])));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(output_pulse_obj, 2, 3, output_pulse);

// ramp(to, over_ms, lease_ms): a PWM output's duty to `to` over over_ms, safe
// at the end of a ramp to 0.
static mp_obj_t output_ramp(size_t n_args, const mp_obj_t *args)
{
  (void)n_args;
  safe_output_obj_t *self = output_self(args[0]);
  check(safe_out_ramp(self->handle, duty_arg(args[1]), (uint32_t)mp_obj_get_int(args[2]),
                      (uint32_t)mp_obj_get_int(args[3])));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(output_ramp_obj, 4, 4, output_ramp);

static mp_obj_t output_safe(mp_obj_t self_in)
{
  safe_out_make_safe(output_self(self_in)->handle);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(output_safe_obj, output_safe);

static mp_obj_t output_value(mp_obj_t self_in)
{
  safe_status_t st;
  safe_out_status(output_self(self_in)->handle, &st);
  return MP_OBJ_NEW_SMALL_INT(st.duty);
}
static MP_DEFINE_CONST_FUN_OBJ_1(output_value_obj, output_value);

static mp_obj_t output_stats(mp_obj_t self_in)
{
  safe_status_t st;
  safe_out_status(output_self(self_in)->handle, &st);
  static const qstr states[] = { MP_QSTR_safe, MP_QSTR_on, MP_QSTR_pulse, MP_QSTR_ramp };
  mp_obj_t d = mp_obj_new_dict(6);
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_state), MP_OBJ_NEW_QSTR(states[st.state]));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_left_ms), mp_obj_new_int_from_uint(st.left_ms));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_expired), mp_obj_new_int_from_uint(st.expired));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_frames_sent), mp_obj_new_int_from_uint(st.frames_sent));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_frames_failed), mp_obj_new_int_from_uint(st.frames_failed));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_frames_pending), mp_obj_new_bool(st.frames_pending));
  return d;
}
static MP_DEFINE_CONST_FUN_OBJ_1(output_stats_obj, output_stats);

static mp_obj_t output_forget(mp_obj_t self_in)
{
  safe_output_obj_t *self = output_self(self_in);
  safe_out_forget(self->pin);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(output_forget_obj, output_forget);

static void output_print(const mp_print_t *print, mp_obj_t self_in, mp_print_kind_t kind)
{
  (void)kind;
  safe_output_obj_t *self = MP_OBJ_TO_PTR(self_in);
  const safe_decl_t *d = safe_out_decl(self->handle);
  if (d == NULL || d->pin != self->pin) {
    mp_printf(print, "Output(%q, forgotten)", machine_pin_by_index(self->pin)->name);
    return;
  }
  safe_status_t st;
  safe_out_status(self->handle, &st);
  mp_printf(print, "Output(%q, safe=%u, freq=%u, frames=%u, duty=%u)", machine_pin_by_index(d->pin)->name, d->safe,
            (unsigned)d->freq, d->nframes, st.duty);
}

static const mp_rom_map_elem_t output_locals_table[] = {
  { MP_ROM_QSTR(MP_QSTR_drive), MP_ROM_PTR(&output_drive_obj) },
  { MP_ROM_QSTR(MP_QSTR_pulse), MP_ROM_PTR(&output_pulse_obj) },
  { MP_ROM_QSTR(MP_QSTR_ramp), MP_ROM_PTR(&output_ramp_obj) },
  { MP_ROM_QSTR(MP_QSTR_safe), MP_ROM_PTR(&output_safe_obj) },
  { MP_ROM_QSTR(MP_QSTR_value), MP_ROM_PTR(&output_value_obj) },
  { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&output_stats_obj) },
  { MP_ROM_QSTR(MP_QSTR_forget), MP_ROM_PTR(&output_forget_obj) },
};
static MP_DEFINE_CONST_DICT(output_locals, output_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
  safe_output_type, MP_QSTR_Output, MP_TYPE_FLAG_NONE,
  make_new, output_make_new,
  print, output_print,
  locals_dict, &output_locals
);

// -------------------------------------------------------------- Keepalive

typedef struct {
  mp_obj_base_t base;
  int handle;
} safe_ka_obj_t;

static safe_ka_obj_t *ka_self(mp_obj_t self_in)
{
  safe_ka_obj_t *self = MP_OBJ_TO_PTR(self_in);
  if (self->handle < 0) {
    mp_raise_OSError(MP_EPERM);   // stop()
  }
  return self;
}

// Keepalive(period_ms, *, pin=None, frames=(), lease_ms=1000)
static mp_obj_t ka_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *all_args)
{
  enum { ARG_period_ms, ARG_pin, ARG_frames, ARG_lease_ms };
  static const mp_arg_t allowed_args[] = {
    { MP_QSTR_period_ms, MP_ARG_REQUIRED | MP_ARG_INT, { .u_int = 0 } },
    { MP_QSTR_pin, MP_ARG_KW_ONLY | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
    { MP_QSTR_frames, MP_ARG_KW_ONLY | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_PTR(&mp_const_empty_tuple_obj) } },
    { MP_QSTR_lease_ms, MP_ARG_KW_ONLY | MP_ARG_INT, { .u_int = 1000 } },
  };
  mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
  mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);
  safe_frame_t frames[SAFE_FRAMES_MAX];
  unsigned int n = frames_from(args[ARG_frames].u_obj, frames, true);
  int pin = args[ARG_pin].u_obj == mp_const_none ? -1 : (int)free_pin(args[ARG_pin].u_obj);
  if ((pin < 0) == (n == 0)) {
    mp_raise_ValueError(MP_ERROR_TEXT("a pin or frames, one of the two"));
  }
  if (args[ARG_period_ms].u_int <= 0 || args[ARG_lease_ms].u_int <= 0) {
    mp_raise_ValueError(MP_ERROR_TEXT("period_ms, lease_ms"));
  }
  int h = safe_ka_start((uint32_t)args[ARG_period_ms].u_int, pin, frames, n, (uint32_t)args[ARG_lease_ms].u_int);
  if (h < 0) {
    raise_errno(h);
  }
  safe_ka_obj_t *self = mp_obj_malloc(safe_ka_obj_t, type);
  self->handle = h;
  return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t ka_renew(mp_obj_t self_in)
{
  safe_ka_renew(ka_self(self_in)->handle);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ka_renew_obj, ka_renew);

// frames(*frames): the frames to alternate from the next kick.
static mp_obj_t ka_frames(size_t n_args, const mp_obj_t *args)
{
  safe_ka_obj_t *self = ka_self(args[0]);
  mp_obj_t seq = mp_obj_new_tuple(n_args - 1, args + 1);
  safe_frame_t frames[SAFE_FRAMES_MAX];
  unsigned int n = frames_from(seq, frames, true);
  if (safe_ka_set_frames(self->handle, frames, n) != 0) {
    mp_raise_ValueError(MP_ERROR_TEXT("frames: one or two SPIFrame, for a keepalive that sends frames"));
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(ka_frames_obj, 2, 1 + SAFE_FRAMES_MAX, ka_frames);

static mp_obj_t ka_reply(mp_obj_t self_in)
{
  safe_ka_status_t st;
  safe_ka_status(ka_self(self_in)->handle, &st);
  return mp_obj_new_bytes(st.reply, st.reply_len);
}
static MP_DEFINE_CONST_FUN_OBJ_1(ka_reply_obj, ka_reply);

static mp_obj_t ka_stats(mp_obj_t self_in)
{
  safe_ka_status_t st;
  safe_ka_status(ka_self(self_in)->handle, &st);
  mp_obj_t d = mp_obj_new_dict(4);
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_active), mp_obj_new_bool(st.active));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_sent), mp_obj_new_int_from_uint(st.sent));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_late), mp_obj_new_int_from_uint(st.late));
  mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(MP_QSTR_missed), mp_obj_new_int_from_uint(st.missed));
  return d;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ka_stats_obj, ka_stats);

static mp_obj_t ka_stop(mp_obj_t self_in)
{
  safe_ka_obj_t *self = MP_OBJ_TO_PTR(self_in);
  if (self->handle >= 0) {
    safe_ka_stop(self->handle);
    self->handle = -1;
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ka_stop_obj, ka_stop);

static const mp_rom_map_elem_t ka_locals_table[] = {
  { MP_ROM_QSTR(MP_QSTR_renew), MP_ROM_PTR(&ka_renew_obj) },
  { MP_ROM_QSTR(MP_QSTR_frames), MP_ROM_PTR(&ka_frames_obj) },
  { MP_ROM_QSTR(MP_QSTR_reply), MP_ROM_PTR(&ka_reply_obj) },
  { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&ka_stats_obj) },
  { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&ka_stop_obj) },
};
static MP_DEFINE_CONST_DICT(ka_locals, ka_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
  safe_ka_type, MP_QSTR_Keepalive, MP_TYPE_FLAG_NONE,
  make_new, ka_make_new,
  locals_dict, &ka_locals
);

// ------------------------------------------------------------ the module

// settle_ms(): the settle time; settle_ms(ms) sets it (kept in NV).
static mp_obj_t safe_settle_ms(size_t n_args, const mp_obj_t *args)
{
  if (n_args > 0) {
    mp_int_t ms = mp_obj_get_int(args[0]);
    if (ms < 0 || ms > SAFE_SETTLE_MAX_MS) {
      mp_raise_ValueError(MP_ERROR_TEXT("settle_ms: 0 to 5000"));
    }
    safe_out_set_settle_ms((uint16_t)ms);
  }
  return MP_OBJ_NEW_SMALL_INT(safe_out_settle_ms());
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(safe_settle_ms_obj, 0, 1, safe_settle_ms);

// chip_selects(*pins): the application's other chip selects on the SPI bus.
static mp_obj_t safe_chip_selects(size_t n_args, const mp_obj_t *args)
{
  uint32_t mask = 0;
  for (size_t i = 0; i < n_args; i++) {
    mask |= 1u << machine_pin_lookup(args[i])->index;
  }
  safe_out_set_chip_selects(mask);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR(safe_chip_selects_obj, 0, safe_chip_selects);

// forget(pin): the safe output on pin, made safe and no longer declared.
static mp_obj_t safe_forget(mp_obj_t pin)
{
  safe_out_forget(machine_pin_lookup(pin)->index);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(safe_forget_obj, safe_forget);

static const mp_rom_map_elem_t safe_globals_table[] = {
  { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_safe) },
  { MP_ROM_QSTR(MP_QSTR_Output), MP_ROM_PTR(&safe_output_type) },
  { MP_ROM_QSTR(MP_QSTR_SPIFrame), MP_ROM_PTR(&safe_spi_frame_type) },
  { MP_ROM_QSTR(MP_QSTR_I2CFrame), MP_ROM_PTR(&safe_i2c_frame_type) },
  { MP_ROM_QSTR(MP_QSTR_Keepalive), MP_ROM_PTR(&safe_ka_type) },
  { MP_ROM_QSTR(MP_QSTR_settle_ms), MP_ROM_PTR(&safe_settle_ms_obj) },
  { MP_ROM_QSTR(MP_QSTR_chip_selects), MP_ROM_PTR(&safe_chip_selects_obj) },
  { MP_ROM_QSTR(MP_QSTR_forget), MP_ROM_PTR(&safe_forget_obj) },
};
static MP_DEFINE_CONST_DICT(safe_globals, safe_globals_table);

const mp_obj_module_t nodescale_safe_module = {
  .base = { &mp_type_module },
  .globals = (mp_obj_dict_t *)&safe_globals,
};
