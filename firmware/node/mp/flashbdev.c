// The LittleFS block device on internal flash (TheoryOfOps.md 6.1): module
// _flashbdev, class Flash, mounted at / by the frozen _boot.py.
//
// From silabs_flash.c in an earlier MicroPython port for these parts (MIT,
// Copyright (c) 2020-2021 Damien P. George, (c) 2026 Firia Inc). Blocks are the 8 KB erase pages, numbered down
// from the image slot so the file system can grow toward the core
// (fs_layout.h, which also does the erasing and programming); reads are a
// memcpy from the memory-mapped window.

#include <string.h>

#include "py/mperrno.h"
#include "py/runtime.h"
#include "extmod/vfs.h"

#include "em_msc.h"

#include "app_area.h"
#include "flash_layout.h"
#include "fs_layout.h"

typedef struct {
  mp_obj_base_t base;
} flash_obj_t;

static const mp_obj_type_t flash_type;
static const flash_obj_t s_flash = { { &flash_type } };

static void check(bool ok)
{
  if (!ok) {
    mp_raise_OSError(MP_EIO);
  }
}

// Block @p block, from @p offset: the bytes left in it, after checking it is
// the file system's.
static uint32_t block_room(uint32_t block, uint32_t offset)
{
  if (block >= fs_layout_blocks() || offset >= LAYOUT_PAGE_SIZE) {
    mp_raise_OSError(MP_EIO);
  }
  return LAYOUT_PAGE_SIZE - offset;
}

static mp_obj_t flash_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args)
{
  (void)type;
  (void)args;
  mp_arg_check_num(n_args, n_kw, 0, 0, false);
  MSC_Init();
  return MP_OBJ_FROM_PTR(&s_flash);
}

static mp_obj_t flash_readblocks(size_t n_args, const mp_obj_t *args)
{
  uint32_t block = mp_obj_get_int(args[1]);
  uint32_t offset = n_args == 4 ? mp_obj_get_int(args[3]) : 0;
  mp_buffer_info_t buf;
  mp_get_buffer_raise(args[2], &buf, MP_BUFFER_WRITE);
  // Consecutive blocks are not consecutive in flash: one at a time.
  uint8_t *dst = buf.buf;
  for (size_t left = buf.len; left > 0; block++, offset = 0) {
    uint32_t room = block_room(block, offset);
    uint32_t n = left < room ? left : room;
    memcpy(dst, (const void *)(fs_layout_block_addr(block) + offset), n);
    dst += n;
    left -= n;
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(flash_readblocks_obj, 3, 4, flash_readblocks);

// writeblocks(block, buf) erases then programs whole blocks; writeblocks(block,
// buf, offset) programs within an erased block (the extended interface).
static mp_obj_t flash_writeblocks(size_t n_args, const mp_obj_t *args)
{
  uint32_t block = mp_obj_get_int(args[1]);
  mp_buffer_info_t buf;
  mp_get_buffer_raise(args[2], &buf, MP_BUFFER_READ);
  if (n_args == 4) {
    uint32_t offset = mp_obj_get_int(args[3]);
    check(buf.len <= block_room(block, offset) && fs_layout_prog(block, offset, buf.buf, buf.len));
    return mp_const_none;
  }
  const uint8_t *src = buf.buf;
  for (size_t left = buf.len; left > 0; block++) {
    uint32_t n = left < block_room(block, 0) ? left : LAYOUT_PAGE_SIZE;
    check(fs_layout_erase(block) && fs_layout_prog(block, 0, src, n));
    src += n;
    left -= n;
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(flash_writeblocks_obj, 3, 4, flash_writeblocks);

static mp_obj_t flash_ioctl(mp_obj_t self, mp_obj_t cmd_in, mp_obj_t arg_in)
{
  (void)self;
  switch (mp_obj_get_int(cmd_in)) {
    case MP_BLOCKDEV_IOCTL_INIT:
    case MP_BLOCKDEV_IOCTL_DEINIT:
    case MP_BLOCKDEV_IOCTL_SYNC:
      return MP_OBJ_NEW_SMALL_INT(0);
    case MP_BLOCKDEV_IOCTL_BLOCK_COUNT:
      return MP_OBJ_NEW_SMALL_INT(fs_layout_blocks());
    case MP_BLOCKDEV_IOCTL_BLOCK_SIZE:
      return MP_OBJ_NEW_SMALL_INT(LAYOUT_PAGE_SIZE);
    case MP_BLOCKDEV_IOCTL_BLOCK_ERASE: {
      uint32_t block = mp_obj_get_int(arg_in);
      (void)block_room(block, 0);
      return MP_OBJ_NEW_SMALL_INT(fs_layout_erase(block) ? 0 : -MP_EIO);
    }
    default:
      return mp_const_none;
  }
}
static MP_DEFINE_CONST_FUN_OBJ_3(flash_ioctl_obj, flash_ioctl);

static const mp_rom_map_elem_t flash_locals_table[] = {
  { MP_ROM_QSTR(MP_QSTR_readblocks), MP_ROM_PTR(&flash_readblocks_obj) },
  { MP_ROM_QSTR(MP_QSTR_writeblocks), MP_ROM_PTR(&flash_writeblocks_obj) },
  { MP_ROM_QSTR(MP_QSTR_ioctl), MP_ROM_PTR(&flash_ioctl_obj) },
};
static MP_DEFINE_CONST_DICT(flash_locals, flash_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
  flash_type,
  MP_QSTR_Flash,
  MP_TYPE_FLAG_NONE,
  make_new, flash_make_new,
  locals_dict, &flash_locals
  );

// format_reason(): why _boot.py must format the file system before mounting
// it (a core update moved its end the wrong way), or None; once per boot.
static mp_obj_t flashbdev_format_reason(void)
{
  const char *why = fs_layout_take_format_reason();
  return why != NULL ? mp_obj_new_str(why, strlen(why)) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(flashbdev_format_reason_obj, flashbdev_format_reason);

// blank(): the file system was never made (its superblocks are erased), so
// making it is not a format.
static mp_obj_t flashbdev_blank(void)
{
  return mp_obj_new_bool(fs_layout_blank());
}
static MP_DEFINE_CONST_FUN_OBJ_0(flashbdev_blank_obj, flashbdev_blank);

// formatted(why): _boot.py formatted the file system; counted and reported.
static mp_obj_t flashbdev_formatted(mp_obj_t why_in)
{
  fs_layout_formatted(mp_obj_str_get_str(why_in));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(flashbdev_formatted_obj, flashbdev_formatted);

// The application's area at the slot's top (app_area.h): area() is
// (image bytes, copy bytes), 0 for none; running(flag): the image is what the
// application about to run imports from, so nothing writes it until the next
// start; place(size, copy) makes room for a new image of size bytes at the top,
// copying the running one below it first when copy is true; restore() is the
// rollback, the copy back to the top; drop(which) forgets the image (0) or the
// copy (1); done() ends an install. place() and restore() return
// app_area_result_t: 0 done, 1 done with no copy kept, 2 no room, 3 busy, 4
// a flash error, 5 no room to keep the running image as the copy.
static mp_obj_t flashbdev_area(void)
{
  uint32_t addr;
  mp_obj_t t[2] = { mp_obj_new_int_from_uint(app_area_segment(0, &addr)),
                    mp_obj_new_int_from_uint(app_area_segment(1, &addr)) };
  return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(flashbdev_area_obj, flashbdev_area);

static mp_obj_t flashbdev_running(mp_obj_t flag_in)
{
  app_area_running(mp_obj_is_true(flag_in));
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(flashbdev_running_obj, flashbdev_running);

static mp_obj_t flashbdev_place(mp_obj_t size_in, mp_obj_t copy_in)
{
  mp_int_t size = mp_obj_get_int(size_in);
  if (size <= 0) {
    mp_raise_ValueError(NULL);
  }
  return MP_OBJ_NEW_SMALL_INT(app_area_place((uint32_t)size, mp_obj_is_true(copy_in)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(flashbdev_place_obj, flashbdev_place);

// fits(size, copy): what place() would answer as to room, writing nothing.
static mp_obj_t flashbdev_fits(mp_obj_t size_in, mp_obj_t copy_in)
{
  return MP_OBJ_NEW_SMALL_INT(app_area_fits((uint32_t)mp_obj_get_int(size_in), mp_obj_is_true(copy_in)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(flashbdev_fits_obj, flashbdev_fits);

static mp_obj_t flashbdev_restore(void)
{
  return MP_OBJ_NEW_SMALL_INT(app_area_restore());
}
static MP_DEFINE_CONST_FUN_OBJ_0(flashbdev_restore_obj, flashbdev_restore);

static mp_obj_t flashbdev_drop(mp_obj_t which_in)
{
  if (mp_obj_get_int(which_in) == 0) {
    app_area_drop_image();
  } else {
    app_area_drop_copy();
  }
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(flashbdev_drop_obj, flashbdev_drop);

static mp_obj_t flashbdev_done(void)
{
  app_area_done();
  return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(flashbdev_done_obj, flashbdev_done);

static const mp_rom_map_elem_t flashbdev_globals_table[] = {
  { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__flashbdev) },
  { MP_ROM_QSTR(MP_QSTR_format_reason), MP_ROM_PTR(&flashbdev_format_reason_obj) },
  { MP_ROM_QSTR(MP_QSTR_blank), MP_ROM_PTR(&flashbdev_blank_obj) },
  { MP_ROM_QSTR(MP_QSTR_formatted), MP_ROM_PTR(&flashbdev_formatted_obj) },
  { MP_ROM_QSTR(MP_QSTR_area), MP_ROM_PTR(&flashbdev_area_obj) },
  { MP_ROM_QSTR(MP_QSTR_running), MP_ROM_PTR(&flashbdev_running_obj) },
  { MP_ROM_QSTR(MP_QSTR_place), MP_ROM_PTR(&flashbdev_place_obj) },
  { MP_ROM_QSTR(MP_QSTR_fits), MP_ROM_PTR(&flashbdev_fits_obj) },
  { MP_ROM_QSTR(MP_QSTR_restore), MP_ROM_PTR(&flashbdev_restore_obj) },
  { MP_ROM_QSTR(MP_QSTR_drop), MP_ROM_PTR(&flashbdev_drop_obj) },
  { MP_ROM_QSTR(MP_QSTR_done), MP_ROM_PTR(&flashbdev_done_obj) },
  { MP_ROM_QSTR(MP_QSTR_Flash), MP_ROM_PTR(&flash_type) },
};
static MP_DEFINE_CONST_DICT(flashbdev_globals, flashbdev_globals_table);

const mp_obj_module_t mp_module_flashbdev = {
  .base = { &mp_type_module },
  .globals = (mp_obj_dict_t *)&flashbdev_globals,
};

MP_REGISTER_MODULE(MP_QSTR__flashbdev, mp_module_flashbdev);

// vfs.rom_ioctl (extmod/vfs.h): the application's area as ROMFS segments 0
// (the image, which _boot.py mounts at /apps/app and _install.py writes) and
// 1 (the rollback copy, read only). Each reads as a memoryview of its flash,
// empty when there is none. Writes go only to the image, between place() and
// done(), and never while it runs.
mp_obj_t mp_vfs_rom_ioctl(size_t n_args, const mp_obj_t *args)
{
  mp_int_t cmd = mp_obj_get_int(args[0]);
  if (cmd == MP_VFS_ROM_IOCTL_GET_NUMBER_OF_SEGMENTS) {
    return MP_OBJ_NEW_SMALL_INT(2);
  }
  mp_int_t seg = n_args > 1 ? mp_obj_get_int(args[1]) : -1;
  if (seg < 0 || seg > 1) {
    return MP_OBJ_NEW_SMALL_INT(-MP_EINVAL);
  }
  if (cmd == MP_VFS_ROM_IOCTL_GET_SEGMENT) {
    uint32_t addr;
    uint32_t len = app_area_segment((uint32_t)seg, &addr);
    return mp_obj_new_memoryview('B', len, (void *)addr);
  }
  if (cmd == MP_VFS_ROM_IOCTL_GET_MIN_PREPARE) {
    return MP_OBJ_NEW_SMALL_INT(LAYOUT_PAGE_SIZE);
  }
  if (seg != 0) {
    return MP_OBJ_NEW_SMALL_INT(-MP_EPERM);
  }
  bool ok;
  switch (cmd) {
    case MP_VFS_ROM_IOCTL_WRITE_PREPARE: {
      // (3, 0, len) or (3, 0, offset, len): the pages across it erased.
      if (n_args < 3) {
        return MP_OBJ_NEW_SMALL_INT(-MP_EINVAL);
      }
      mp_int_t offset = n_args > 3 ? mp_obj_get_int(args[2]) : 0;
      mp_int_t len = mp_obj_get_int(args[n_args > 3 ? 3 : 2]);
      len = (len + LAYOUT_PAGE_SIZE - 1) / LAYOUT_PAGE_SIZE * LAYOUT_PAGE_SIZE;
      ok = offset >= 0 && len >= 0 && app_area_erase(offset, len);
      return MP_OBJ_NEW_SMALL_INT(ok ? 4 : -MP_EIO);   // the least write: a word
    }
    case MP_VFS_ROM_IOCTL_WRITE: {
      if (n_args < 4) {
        return MP_OBJ_NEW_SMALL_INT(-MP_EINVAL);
      }
      mp_buffer_info_t b;
      mp_get_buffer_raise(args[3], &b, MP_BUFFER_READ);
      mp_int_t offset = mp_obj_get_int(args[2]);
      ok = offset >= 0 && app_area_prog(offset, b.buf, b.len);
      return MP_OBJ_NEW_SMALL_INT(ok ? 0 : -MP_EIO);
    }
    case MP_VFS_ROM_IOCTL_WRITE_COMPLETE:
      return MP_OBJ_NEW_SMALL_INT(0);
    default:
      return MP_OBJ_NEW_SMALL_INT(-MP_EINVAL);
  }
}
