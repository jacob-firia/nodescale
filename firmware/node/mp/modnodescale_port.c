// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// nodescale.port: the board on the 40-pin header, through the coprocessor, from Python
// (TheoryOfOps.md 7.4, 5.10).
//
// The board speaks the coprocessor link's conventions over core/uart_rpc frames:
// call(name, args) sends ["name", [id, *args]] and returns the results of
// its reply ["re", [id, status, *results]]; events ["name", [*args]] reach
// on_event(callback) as callback(name, args). The core matches ids and
// times requests out (port_core.h), and the calls wait in the VM task,
// never in AppMain. Arguments and results are CBOR: None, bool, int, float,
// str, bytes, and lists, tuples and dicts of them. The port closes, and
// on_event is forgotten, when the VM restarts.

#include <string.h>

#include "py/gc.h"
#include "py/mperrno.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/stream.h"

#include "app_log.h"
#include "nodescale_int.h"
#include "log_ring.h"
#include "modnodescale.h"
#include "port_core.h"

// The application's on_event callback, or NULL; mp_init() clears it.
MP_REGISTER_ROOT_POINTER(mp_obj_t nodescale_port_on_event);

// How deep lists and dicts nest in an argument or a result.
#define NEST_MAX 4

static uint8_t s_msg[COPROC_LINK_PORT_MAX];
static uint8_t s_reply[COPROC_LINK_PORT_MAX];
static uint8_t s_event[COPROC_LINK_PORT_MAX];
static uint32_t s_callback_errors;

// ------------------------------------------------------------ CBOR

static void encode(QCBOREncodeContext *e, mp_obj_t o, int depth)
{
  if (depth > NEST_MAX) {
    mp_raise_ValueError(MP_ERROR_TEXT("nested too deep"));
  }
  if (o == mp_const_none) {
    QCBOREncode_AddNULL(e);
  } else if (mp_obj_is_bool(o)) {
    QCBOREncode_AddBool(e, mp_obj_is_true(o));
  } else if (mp_obj_is_int(o)) {
    QCBOREncode_AddInt64(e, (int64_t)mp_obj_get_int(o));
  } else if (mp_obj_is_float(o)) {
    QCBOREncode_AddFloat(e, mp_obj_get_float(o));
  } else if (mp_obj_is_str(o)) {
    size_t n;
    const char *s = mp_obj_str_get_data(o, &n);
    QCBOREncode_AddText(e, (UsefulBufC){ s, n });
  } else if (mp_obj_is_type(o, &mp_type_bytes) || mp_obj_is_type(o, &mp_type_bytearray)) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(o, &b, MP_BUFFER_READ);
    QCBOREncode_AddBytes(e, (UsefulBufC){ b.buf, b.len });
  } else if (mp_obj_is_type(o, &mp_type_list) || mp_obj_is_type(o, &mp_type_tuple)) {
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(o, &n, &items);
    QCBOREncode_OpenArray(e);
    for (size_t i = 0; i < n; i++) {
      encode(e, items[i], depth + 1);
    }
    QCBOREncode_CloseArray(e);
  } else if (mp_obj_is_type(o, &mp_type_dict)) {
    mp_map_t *map = mp_obj_dict_get_map(o);
    QCBOREncode_OpenMap(e);
    for (size_t i = 0; i < map->alloc; i++) {
      if (mp_map_slot_is_filled(map, i)) {
        encode(e, map->table[i].key, depth + 1);
        encode(e, map->table[i].value, depth + 1);
      }
    }
    QCBOREncode_CloseMap(e);
  } else {
    mp_raise_TypeError(MP_ERROR_TEXT("not a CBOR type"));
  }
}

// @p item, just read, and what it holds, as a Python object.
static mp_obj_t convert(QCBORDecodeContext *d, const QCBORItem *item, int depth);

// The next item as a Python object.
static mp_obj_t decode(QCBORDecodeContext *d, int depth)
{
  QCBORItem item;
  if (QCBORDecode_GetNext(d, &item) != QCBOR_SUCCESS) {
    mp_raise_ValueError(MP_ERROR_TEXT("a malformed reply"));
  }
  return convert(d, &item, depth);
}

static mp_obj_t convert(QCBORDecodeContext *d, const QCBORItem *item, int depth)
{
  if (depth > NEST_MAX) {
    mp_raise_ValueError(MP_ERROR_TEXT("nested too deep"));
  }
  switch (item->uDataType) {
    case QCBOR_TYPE_INT64:
      return nodescale_int64(item->val.int64);
    case QCBOR_TYPE_UINT64:
      return nodescale_uint64(item->val.uint64);
    case QCBOR_TYPE_FLOAT:
      return mp_obj_new_float(item->val.fnum);
    case QCBOR_TYPE_DOUBLE:
      return mp_obj_new_float((mp_float_t)item->val.dfnum);
    case QCBOR_TYPE_TRUE:
      return mp_const_true;
    case QCBOR_TYPE_FALSE:
      return mp_const_false;
    case QCBOR_TYPE_NULL:
    case QCBOR_TYPE_UNDEF:
      return mp_const_none;
    case QCBOR_TYPE_TEXT_STRING:
      return mp_obj_new_str(item->val.string.ptr, item->val.string.len);
    case QCBOR_TYPE_BYTE_STRING:
      return mp_obj_new_bytes(item->val.string.ptr, item->val.string.len);
    case QCBOR_TYPE_ARRAY: {
      mp_obj_t list = mp_obj_new_list(0, NULL);
      for (uint16_t i = 0; i < item->val.uCount; i++) {
        mp_obj_list_append(list, decode(d, depth + 1));
      }
      return list;
    }
    case QCBOR_TYPE_MAP: {
      // Each of a map's items carries its key as its label.
      mp_obj_t dict = mp_obj_new_dict(item->val.uCount);
      for (uint16_t i = 0; i < item->val.uCount; i++) {
        QCBORItem v;
        if (QCBORDecode_GetNext(d, &v) != QCBOR_SUCCESS) {
          mp_raise_ValueError(MP_ERROR_TEXT("a malformed reply"));
        }
        mp_obj_t key;
        if (v.uLabelType == QCBOR_TYPE_TEXT_STRING) {
          key = mp_obj_new_str(v.label.string.ptr, v.label.string.len);
        } else if (v.uLabelType == QCBOR_TYPE_INT64) {
          key = nodescale_int64(v.label.int64);
        } else {
          mp_raise_ValueError(MP_ERROR_TEXT("a map key nodescale.port does not read"));
        }
        mp_obj_dict_store(dict, key, convert(d, &v, depth + 1));
      }
      return dict;
    }
    default:
      mp_raise_ValueError(MP_ERROR_TEXT("a CBOR type nodescale.port does not read"));
  }
}

// --------------------------------------------------------------- the calls

static void raise_status(const char *name, int status)
{
  switch (status) {
    case COPROC_LINK_OK:
      return;
    case COPROC_LINK_E_TIMEOUT:
      mp_raise_OSError(MP_ETIMEDOUT);
    case COPROC_LINK_E_STATE:
      mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("the port is not open, or the coprocessor is not answering"));
    default:
      mp_raise_msg_varg(&mp_type_OSError, MP_ERROR_TEXT("%s: status %d"), name, status);
  }
}

// open(baud=921600): carry frames on the header UART at baud. It stays open
// across coprocessor resets until close() or the VM restarts.
static mp_obj_t port_open(size_t n_args, const mp_obj_t *args)
{
  mp_int_t baud = n_args > 0 ? mp_obj_get_int(args[0]) : PORT_CORE_DEFAULT_BAUD;
  if (baud < COPROC_LINK_PORT_BAUD_MIN || baud > COPROC_LINK_PORT_BAUD_MAX) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("baud: %d to %d"), COPROC_LINK_PORT_BAUD_MIN,
                      COPROC_LINK_PORT_BAUD_MAX);
  }
  raise_status("open", port_core_vm_open((uint32_t)baud));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(port_open_obj, 0, 1, port_open);

static mp_obj_t port_close(void)
{
  raise_status("close", port_core_vm_close());
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(port_close_obj, port_close);

// call() and call_async()'s arguments: (name, args=(), timeout_ms=1000).
typedef struct {
  mp_obj_t name;
  mp_obj_t args;
  uint32_t timeout_ms;
} call_args_t;

static call_args_t parse_call(size_t n_args, const mp_obj_t *pos, mp_map_t *kw)
{
  enum { ARG_name, ARG_args, ARG_timeout_ms };
  static const mp_arg_t allowed[] = {
    { MP_QSTR_name, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
    { MP_QSTR_args, MP_ARG_OBJ, { .u_obj = mp_const_empty_tuple } },
    { MP_QSTR_timeout_ms, MP_ARG_INT, { .u_int = PORT_CORE_TIMEOUT_MS } },
  };
  mp_arg_val_t a[MP_ARRAY_SIZE(allowed)];
  mp_arg_parse_all(n_args, pos, kw, MP_ARRAY_SIZE(allowed), allowed, a);
  (void)mp_obj_str_get_str(a[ARG_name].u_obj);   // a str, or TypeError
  mp_int_t timeout_ms = a[ARG_timeout_ms].u_int;
  if (timeout_ms < 1 || timeout_ms > PORT_CORE_TIMEOUT_MAX_MS) {
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("timeout_ms: 1 to %d"), PORT_CORE_TIMEOUT_MAX_MS);
  }
  return (call_args_t){ a[ARG_name].u_obj, a[ARG_args].u_obj, (uint32_t)timeout_ms };
}

// The request ["name", [id, *args]], encoded into s_msg.
static UsefulBufC encode_request(const char *name, mp_obj_t args)
{
  size_t n;
  mp_obj_t *items;
  mp_obj_get_array(args, &n, &items);

  int64_t id = port_core_vm_next_id();
  QCBOREncodeContext e;
  QCBOREncode_Init(&e, (UsefulBuf){ s_msg, sizeof s_msg });
  QCBOREncode_OpenArray(&e);
  QCBOREncode_AddSZString(&e, name);
  QCBOREncode_OpenArray(&e);
  QCBOREncode_AddInt64(&e, id);
  for (size_t i = 0; i < n; i++) {
    encode(&e, items[i], 1);
  }
  QCBOREncode_CloseArray(&e);
  QCBOREncode_CloseArray(&e);
  UsefulBufC msg;
  if (QCBOREncode_Finish(&e, &msg) != QCBOR_SUCCESS) {
    mp_raise_ValueError(MP_ERROR_TEXT("the request is too long"));
  }
  return msg;
}

// A reply ["re", [id, status, *results]] in s_reply, read up to its results
// with *d: how many there are, or OSError for a status other than 0.
static size_t open_reply(QCBORDecodeContext *d, const char *name, size_t len)
{
  QCBORDecode_Init(d, (UsefulBufC){ s_reply, len }, QCBOR_DECODE_MODE_NORMAL);
  QCBORItem outer;
  QCBORDecode_EnterArray(d, NULL);
  QCBORDecode_GetNext(d, &outer);   // "re", checked by the core
  QCBORDecode_EnterArray(d, &outer);
  int64_t rid = 0;
  int64_t status = 0;
  QCBORDecode_GetInt64(d, &rid);
  QCBORDecode_GetInt64(d, &status);
  if (QCBORDecode_GetError(d) != QCBOR_SUCCESS || outer.val.uCount < 2) {
    mp_raise_ValueError(MP_ERROR_TEXT("a malformed reply"));
  }
  if (status != 0) {
    raise_status(name, (int)status);
  }
  return outer.val.uCount - 2u;
}

// The same reply's results as a new list.
static mp_obj_t decode_reply(const char *name, size_t len)
{
  QCBORDecodeContext d;
  size_t n = open_reply(&d, name, len);
  mp_obj_t results = mp_obj_new_list(0, NULL);
  for (size_t i = 0; i < n; i++) {
    mp_obj_list_append(results, decode(&d, 1));
  }
  return results;
}

// call()'s round trip, its arguments in pos: the reply's length in s_reply,
// and the request's name in *name.
static size_t send_call(size_t n_args, const mp_obj_t *pos, mp_map_t *kw, const char **name)
{
  call_args_t c = parse_call(n_args, pos, kw);
  *name = mp_obj_str_get_str(c.name);
  UsefulBufC msg = encode_request(*name, c.args);
  size_t len = 0;
  raise_status(*name, port_core_vm_call(msg.ptr, msg.len, c.timeout_ms, s_reply, sizeof s_reply, &len));
  return len;
}

// The item just read, into *slot in place where it fits: an array into a
// list of its length, item by item, and a byte string into a bytearray of
// its length. Anything else replaces *slot, a byte string as a bytearray,
// so the next reply of the same shape fits.
static void fill(QCBORDecodeContext *d, const QCBORItem *item, mp_obj_t *slot, int depth)
{
  if (depth > NEST_MAX) {
    mp_raise_ValueError(MP_ERROR_TEXT("nested too deep"));
  }
  size_t n;
  mp_obj_t *items;
  if (item->uDataType == QCBOR_TYPE_ARRAY && mp_obj_is_type(*slot, &mp_type_list)) {
    mp_obj_list_get(*slot, &n, &items);
    if (n == item->val.uCount) {
      for (size_t i = 0; i < n; i++) {
        QCBORItem v;
        if (QCBORDecode_GetNext(d, &v) != QCBOR_SUCCESS) {
          mp_raise_ValueError(MP_ERROR_TEXT("a malformed reply"));
        }
        fill(d, &v, &items[i], depth + 1);
      }
      return;
    }
  }
  if (item->uDataType == QCBOR_TYPE_BYTE_STRING) {
    if (mp_obj_is_type(*slot, &mp_type_bytearray)) {
      mp_buffer_info_t b;
      mp_get_buffer_raise(*slot, &b, MP_BUFFER_WRITE);
      if (b.len == item->val.string.len) {
        memcpy(b.buf, item->val.string.ptr, b.len);
        return;
      }
    }
    *slot = mp_obj_new_bytearray(item->val.string.len, item->val.string.ptr);
    return;
  }
  *slot = convert(d, item, depth);
}

// call_into(out, name, args=(), timeout_ms=1000): call(), with the reply's
// results decoded into out, a list of as many, in place (fill()): a reply of
// the shape out already has allocates nothing. Returns out. The application's
// steady state calls this way (TheoryOfOps.md 5.8).
static mp_obj_t port_call_into(size_t n_args, const mp_obj_t *pos, mp_map_t *kw)
{
  mp_obj_t out = pos[0];
  if (!mp_obj_is_type(out, &mp_type_list)) {
    mp_raise_TypeError(MP_ERROR_TEXT("out must be a list"));
  }
  const char *name;
  size_t len = send_call(n_args - 1, pos + 1, kw, &name);
  QCBORDecodeContext d;
  size_t n = open_reply(&d, name, len);
  size_t have;
  mp_obj_t *items;
  mp_obj_list_get(out, &have, &items);
  if (have != n) {
    mp_raise_ValueError(MP_ERROR_TEXT("out: not an item a result"));
  }
  for (size_t i = 0; i < n; i++) {
    QCBORItem v;
    if (QCBORDecode_GetNext(&d, &v) != QCBOR_SUCCESS) {
      mp_raise_ValueError(MP_ERROR_TEXT("a malformed reply"));
    }
    fill(&d, &v, &items[i], 1);
  }
  return out;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(port_call_into_obj, 2, port_call_into);

// call(name, args=(), timeout_ms=1000): send request name with args and
// return its reply's results as a list, the VM waiting meanwhile. A status
// other than 0 raises OSError naming it; no reply in time raises
// OSError(ETIMEDOUT).
static mp_obj_t port_call(size_t n_args, const mp_obj_t *pos, mp_map_t *kw)
{
  const char *name;
  size_t len = send_call(n_args, pos, kw, &name);
  return decode_reply(name, len);
}
static MP_DEFINE_CONST_FUN_OBJ_KW(port_call_obj, 1, port_call);

// ------------------------------------------------- requests that do not wait

// A request sent by call_async(): awaiting it gives call()'s results, and the
// VM runs other tasks meanwhile. While its reply is outstanding it is an
// asyncio I/O wait (MP_STREAM_POLL reads ready once it is done); the core
// wakes the VM when the reply lands (port_core.h). Its slot goes back to the
// core when the result is taken, or when the object is collected.
typedef struct {
  mp_obj_base_t base;
  mp_obj_t name;
  uint32_t handle;
  bool held;          // the slot is still this request's
} port_request_t;

static void request_release(port_request_t *self)
{
  if (self->held) {
    self->held = false;
    port_core_vm_forget(self->handle);
  }
}

// The outcome, once done: its results, or the exception call() would raise.
static mp_obj_t request_take(port_request_t *self)
{
  const char *name = mp_obj_str_get_str(self->name);
  size_t len = 0;
  int status = port_core_vm_result(self->handle, s_reply, sizeof s_reply, &len);
  request_release(self);
  raise_status(name, status);
  return decode_reply(name, len);
}

// await: done, the results (StopIteration's value); not yet, an asyncio wait
// for the reply, as a stream's read waits (asyncio/stream.py).
static mp_obj_t request_iternext(mp_obj_t self_in)
{
  port_request_t *self = MP_OBJ_TO_PTR(self_in);
  if (!self->held) {
    mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("the request's result was taken"));
  }
  if (port_core_vm_done(self->handle)) {
    return mp_make_stop_iteration(request_take(self));
  }
  mp_obj_t asyncio = mp_import_name(MP_QSTR_asyncio, mp_const_none, MP_OBJ_NEW_SMALL_INT(0));
  mp_obj_t io_queue = mp_load_attr(mp_load_attr(asyncio, MP_QSTR_core), MP_QSTR__io_queue);
  mp_call_function_1(mp_load_attr(io_queue, MP_QSTR_queue_read), self_in);
  return mp_const_none;
}

static mp_uint_t request_ioctl(mp_obj_t self_in, mp_uint_t request, uintptr_t arg, int *errcode)
{
  port_request_t *self = MP_OBJ_TO_PTR(self_in);
  if (request == MP_STREAM_POLL) {
    // Done, or no longer this request's: either way the waiter must run.
    return (!self->held || port_core_vm_done(self->handle)) ? (arg & MP_STREAM_POLL_RD) : 0;
  }
  *errcode = MP_EINVAL;
  return MP_STREAM_ERROR;
}

// done(): the reply, or the failure, is in.
static mp_obj_t request_done(mp_obj_t self_in)
{
  port_request_t *self = MP_OBJ_TO_PTR(self_in);
  return mp_obj_new_bool(self->held && port_core_vm_done(self->handle));
}
static MP_DEFINE_CONST_FUN_OBJ_1(request_done_obj, request_done);

// result(): the results now, or OSError(EAGAIN) before the reply is in.
// Taken once.
static mp_obj_t request_result(mp_obj_t self_in)
{
  port_request_t *self = MP_OBJ_TO_PTR(self_in);
  if (!self->held) {
    mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("the request's result was taken"));
  }
  if (!port_core_vm_done(self->handle)) {
    mp_raise_OSError(MP_EAGAIN);
  }
  return request_take(self);
}
static MP_DEFINE_CONST_FUN_OBJ_1(request_result_obj, request_result);

static mp_obj_t request_del(mp_obj_t self_in)
{
  request_release(MP_OBJ_TO_PTR(self_in));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(request_del_obj, request_del);

static const mp_rom_map_elem_t request_locals_table[] = {
  { MP_ROM_QSTR(MP_QSTR_done), MP_ROM_PTR(&request_done_obj) },
  { MP_ROM_QSTR(MP_QSTR_result), MP_ROM_PTR(&request_result_obj) },
  { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&request_del_obj) },
};
static MP_DEFINE_CONST_DICT(request_locals, request_locals_table);

static const mp_stream_p_t request_stream_p = {
  .ioctl = request_ioctl,
};

static MP_DEFINE_CONST_OBJ_TYPE(
  port_request_type,
  MP_QSTR_Request,
  MP_TYPE_FLAG_ITER_IS_ITERNEXT,
  iter, request_iternext,
  protocol, &request_stream_p,
  locals_dict, &request_locals
);

// call_async(name, args=(), timeout_ms=1000): send the request and return
// at once; `await` the Request for call()'s results. At most
// PORT_CORE_VM_ASYNC_SLOTS wait at a time: another raises OSError(ENOBUFS).
static mp_obj_t port_call_async(size_t n_args, const mp_obj_t *pos, mp_map_t *kw)
{
  call_args_t c = parse_call(n_args, pos, kw);
  UsefulBufC msg = encode_request(mp_obj_str_get_str(c.name), c.args);
  port_request_t *self = mp_obj_malloc_with_finaliser(port_request_t, &port_request_type);
  self->name = c.name;
  self->held = false;
  int status = port_core_vm_start(msg.ptr, msg.len, c.timeout_ms, &self->handle);
  if (status == COPROC_LINK_E_NO_SPACE) {
    // A request dropped unawaited (a cancelled task) holds its slot until
    // it is collected: collect, and try once more.
    gc_collect();
    status = port_core_vm_start(msg.ptr, msg.len, c.timeout_ms, &self->handle);
  }
  if (status == COPROC_LINK_E_NO_SPACE) {
    mp_raise_OSError(MP_ENOBUFS);
  }
  raise_status(mp_obj_str_get_str(c.name), status);
  self->held = true;
  return MP_OBJ_FROM_PTR(self);
}
static MP_DEFINE_CONST_FUN_OBJ_KW(port_call_async_obj, 1, port_call_async);

// on_event(callback): callback(name, args) for each event the board sends;
// None stops. Events arriving faster than the application takes them are
// dropped (four wait at most).
static mp_obj_t port_on_event(mp_obj_t cb)
{
  if (cb != mp_const_none && !mp_obj_is_callable(cb)) {
    mp_raise_TypeError(MP_ERROR_TEXT("callback must be callable or None"));
  }
  MP_STATE_PORT(nodescale_port_on_event) = cb == mp_const_none ? MP_OBJ_NULL : cb;
  port_core_vm_listen(cb != mp_const_none);
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(port_on_event_obj, port_on_event);

// ------------------------------------------------------------ the VM's side

// Scheduled by modnodescale_port_events(): one event to the callback. An
// exception there is reported and counted, and the application keeps running.
static mp_obj_t port_dispatch(mp_obj_t event)
{
  mp_obj_t cb = MP_STATE_PORT(nodescale_port_on_event);
  if (cb == MP_OBJ_NULL) {
    return mp_const_none;
  }
  size_t n;
  mp_obj_t *items;
  mp_obj_get_array(event, &n, &items);
  nlr_buf_t nlr;
  if (nlr_push(&nlr) == 0) {
    mp_call_function_2(cb, items[0], items[1]);
    nlr_pop();
  } else {
    s_callback_errors++;
    core_log(APP_LOG_LEVEL_ERROR,
             "py: port on_event raised (%lu callback errors since boot); the application keeps running\n",
             (unsigned long)s_callback_errors);
    mp_obj_print_exception(&mp_plat_print, MP_OBJ_FROM_PTR(nlr.ret_val));
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(port_dispatch_obj, port_dispatch);

bool modnodescale_port_events(void)
{
  size_t len;
  while (port_core_take_event(s_event, sizeof s_event, &len)) {
    if (MP_STATE_PORT(nodescale_port_on_event) == MP_OBJ_NULL) {
      continue;
    }
    // ["name", [*args]], as the core checked
    QCBORDecodeContext d;
    QCBORDecode_Init(&d, (UsefulBufC){ s_event, len }, QCBOR_DECODE_MODE_NORMAL);
    QCBORDecode_EnterArray(&d, NULL);
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
      mp_obj_t pair[2];
      pair[0] = decode(&d, 0);
      pair[1] = decode(&d, 0);
      nlr_pop();
      // A full scheduler loses this event, as a slow application does.
      (void)mp_sched_schedule(MP_OBJ_FROM_PTR(&port_dispatch_obj), mp_obj_new_tuple(2, pair));
    } else {
      core_log(APP_LOG_LEVEL_WARNING, "py: port: a malformed event, dropped\n");
    }
  }
  return true;
}

void modnodescale_port_deinit(void)
{
  port_core_release();
}

static const mp_rom_map_elem_t port_globals_table[] = {
  { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_nodescale_dot_port) },
  { MP_ROM_QSTR(MP_QSTR_open), MP_ROM_PTR(&port_open_obj) },
  { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&port_close_obj) },
  { MP_ROM_QSTR(MP_QSTR_call), MP_ROM_PTR(&port_call_obj) },
  { MP_ROM_QSTR(MP_QSTR_call_into), MP_ROM_PTR(&port_call_into_obj) },
  { MP_ROM_QSTR(MP_QSTR_call_async), MP_ROM_PTR(&port_call_async_obj) },
  { MP_ROM_QSTR(MP_QSTR_Request), MP_ROM_PTR(&port_request_type) },
  { MP_ROM_QSTR(MP_QSTR_on_event), MP_ROM_PTR(&port_on_event_obj) },
};
static MP_DEFINE_CONST_DICT(port_globals, port_globals_table);

const mp_obj_module_t nodescale_port_module = {
  .base = { &mp_type_module },
  .globals = (mp_obj_dict_t *)&port_globals,
};
