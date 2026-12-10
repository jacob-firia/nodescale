// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// SHA-256 against FIPS 180-4's vectors, and the bundle parser against a bundle
// the builder made (firmware/python/tools/bundle.py, argv[1]), against headers
// made here to break each rule, and against the signed-bundle vectors every
// parser shares (shared/bundle/vectors, argv[2]): the node's whole check of
// each, structure, hash and signature (bundle_sig.c), reaches vectors.txt's
// verdict for this build, dev or secure.

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "ota/bundle.h"
#include "ota/bundle_sig.h"
#include "ota/sha256.h"
#include "qcbor/qcbor_encode.h"

static void hex(const uint8_t *d, size_t n, char *out)
{
  for (size_t i = 0; i < n; i++) {
    snprintf(out + 2 * i, 3, "%02x", d[i]);
  }
}

static void check_sha(const void *msg, size_t len, size_t chunk, const char *want)
{
  sha256_ctx_t c;
  uint8_t d[SHA256_LEN];
  char got[65];
  sha256_init(&c);
  const uint8_t *p = msg;
  for (size_t done = 0; done < len; done += chunk) {
    sha256_update(&c, p + done, len - done < chunk ? len - done : chunk);
  }
  sha256_final(&c, d);
  hex(d, sizeof d, got);
  if (strcmp(got, want) != 0) {
    printf("sha256 %zu B: %s, want %s\n", len, got, want);
    exit(1);
  }
}

static void test_sha256(void)
{
  check_sha("", 0, 1, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
  check_sha("abc", 3, 1, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  const char *m = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
  check_sha(m, strlen(m), 7, "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
  static uint8_t a[1000000];
  memset(a, 'a', sizeof a);
  check_sha(a, sizeof a, 4096, "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
  printf("  ok: SHA-256, the FIPS 180-4 vectors, fed in pieces\n");
}

static void test_built(const char *path)
{
  FILE *f = fopen(path, "rb");
  assert(f != NULL);
  static uint8_t blob[65536];
  size_t n = fread(blob, 1, sizeof blob, f);
  fclose(f);
  assert(n > BUNDLE_PREFIX_LEN + BUNDLE_HASH_LEN);

  uint32_t h = bundle_header_len(blob);
  assert(h > 0);
  bundle_info_t info;
  bundle_err_t err = bundle_parse(blob + BUNDLE_PREFIX_LEN, h, (uint32_t)n, &info);
  if (err != BUNDLE_OK) {
    printf("%s: %s\n", path, bundle_err_name(err));
    exit(1);
  }
  assert(strcmp(info.app, "envsensor") == 0 && info.api >= 3 && info.mpy == 6 && info.trial_s == 60);
  assert(strcmp(info.pack, "demo") == 0 && info.ncore == 0);   // app.json's pack
  bool main_seen = false;
  for (uint32_t i = 0; i < info.nfiles; i++) {
    main_seen |= strcmp(info.files[i].path, "main.py") == 0;
  }
  assert(main_seen);
  assert(info.files[info.nfiles - 1].offset + info.files[info.nfiles - 1].len + BUNDLE_HASH_LEN == n);
  assert(info.hash_at + BUNDLE_HASH_LEN == n && info.sig == 0);

  sha256_ctx_t c;
  uint8_t d[SHA256_LEN];
  sha256_init(&c);
  sha256_update(&c, blob, n - BUNDLE_HASH_LEN);
  sha256_final(&c, d);
  assert(memcmp(d, blob + n - BUNDLE_HASH_LEN, SHA256_LEN) == 0);

  // Main's stub is the file the builder wrote.
  for (uint32_t i = 0; i < info.nfiles; i++) {
    if (strcmp(info.files[i].path, "main.py") == 0) {
      assert(info.files[i].len == 16 && memcmp(blob + info.files[i].offset, "import app_main\n", 16) == 0);
    }
  }
  printf("  ok: the builder's %s bundle (%u files) parses, its hash checks\n", info.app, (unsigned)info.nfiles);
}

// A header with the given files, each of length 10; the bundle's size is what
// they add up to unless @p size_delta says otherwise.
typedef struct {
  const char *app;
  const char *version;
  int trial;           // < 0: absent
  bool extra_key;
  const char *paths[BUNDLE_MAX_FILES + 1];
  int nfiles;
  const char *pack;    // NULL: absent
  const char *core[10];
  int ncore;           // < 0: absent
  uint32_t mpy;        // 0: absent
} spec_t;

static bundle_err_t parse_spec(const spec_t *s, int size_delta, bundle_info_t *info)
{
  static uint8_t buf[2 * BUNDLE_HEADER_MAX];
  QCBOREncodeContext e;
  QCBOREncode_Init(&e, (UsefulBuf){ buf, sizeof buf });
  QCBOREncode_OpenMap(&e);
  if (s->app) {
    QCBOREncode_AddSZStringToMapSZ(&e, "app", s->app);
  }
  if (s->version) {
    QCBOREncode_AddSZStringToMapSZ(&e, "version", s->version);
  }
  QCBOREncode_AddUInt64ToMapSZ(&e, "api", 3);
  if (s->mpy != 0) {
    QCBOREncode_AddUInt64ToMapSZ(&e, "mpy", s->mpy);
  }
  if (s->trial >= 0) {
    QCBOREncode_AddUInt64ToMapSZ(&e, "trial", (uint64_t)s->trial);
  }
  if (s->extra_key) {
    QCBOREncode_AddSZStringToMapSZ(&e, "notes", "later");
  }
  if (s->pack) {
    QCBOREncode_AddSZStringToMapSZ(&e, "pack", s->pack);
  }
  if (s->ncore >= 0) {
    QCBOREncode_OpenArrayInMapSZ(&e, "core");
    for (int i = 0; i < s->ncore; i++) {
      QCBOREncode_AddSZString(&e, s->core[i]);
    }
    QCBOREncode_CloseArray(&e);
  }
  QCBOREncode_OpenArrayInMapSZ(&e, "files");
  for (int i = 0; i < s->nfiles; i++) {
    QCBOREncode_OpenArray(&e);
    QCBOREncode_AddSZString(&e, s->paths[i]);
    QCBOREncode_AddUInt64(&e, 10);
    QCBOREncode_CloseArray(&e);
  }
  QCBOREncode_CloseArray(&e);
  QCBOREncode_CloseMap(&e);
  UsefulBufC out;
  assert(QCBOREncode_Finish(&e, &out) == QCBOR_SUCCESS);
  uint32_t size = BUNDLE_PREFIX_LEN + (uint32_t)out.len + 10u * (uint32_t)s->nfiles + BUNDLE_HASH_LEN;
  return bundle_parse(out.ptr, (uint32_t)out.len, (uint32_t)((int)size + size_delta), info);
}

static void test_rules(void)
{
  bundle_info_t info;
  spec_t ok = { "envsensor", "0.2.0", -1, false, { "main.py", "lib/sht4x.mpy", "tables/cal.json" }, 3,
                NULL, { NULL }, -1 };
  assert(parse_spec(&ok, 0, &info) == BUNDLE_OK);
  assert(info.nfiles == 3 && info.trial_s == BUNDLE_TRIAL_DEFAULT_S && info.mpy == 0);
  assert(info.pack[0] == '\0' && info.ncore == 0);   // no pack, no core sets: a bundle built before packs
  assert(strcmp(info.files[2].path, "tables/cal.json") == 0 && info.files[1].offset + 10 == info.files[2].offset);

  spec_t s = ok;
  s.extra_key = true;
  s.trial = 120;
  assert(parse_spec(&s, 0, &info) == BUNDLE_OK && info.trial_s == 120);   // unknown keys are ignored

  assert(parse_spec(&ok, 1, &info) == BUNDLE_E_SIZE);
  assert(parse_spec(&ok, -1, &info) == BUNDLE_E_SIZE);

  static const char *bad_paths[] = { "../main.py", "/main.py", "lib//x.py", "lib/./x.py", "a b.py",
                                     "lib/", "x\\y.py" };
  for (size_t i = 0; i < sizeof bad_paths / sizeof *bad_paths; i++) {
    s = ok;
    s.paths[1] = bad_paths[i];
    assert(parse_spec(&s, 0, &info) == BUNDLE_E_PATH);
  }
  s = ok;
  s.paths[2] = "main.py";   // twice
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_PATH);
  s = ok;
  s.paths[1] = "bundle.json";   // the installer's
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_PATH);
  s = ok;
  s.paths[0] = "app.py";    // no main.py
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_PATH);

  s = ok;
  s.app = "EnvSensor";
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_NAME);
  s = ok;
  s.app = NULL;
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_NAME);
  s = ok;
  s.version = "0.2 beta";
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_NAME);
  s = ok;
  s.app = "a_name_that_is_far_too_long";
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_NAME);

  s = ok;
  s.trial = 2;
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_HEADER);

  s = ok;
  s.nfiles = 0;
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_FILES);
  // The most files, each with the longest path (47 characters): the header
  // stays within BUNDLE_HEADER_MAX and parses whole. One more is refused.
  static char names[BUNDLE_MAX_FILES + 1][BUNDLE_PATH_MAX];
  s = ok;
  s.nfiles = BUNDLE_MAX_FILES;
  for (int i = 1; i <= BUNDLE_MAX_FILES; i++) {
    snprintf(names[i], sizeof names[i], "lib/nodescale_features/m%02u_longest_path_allowed", (unsigned)i % 100u);
    assert(strlen(names[i]) == BUNDLE_PATH_MAX - 1);
    s.paths[i] = names[i];
  }
  assert(parse_spec(&s, 0, &info) == BUNDLE_OK);
  assert(info.nfiles == BUNDLE_MAX_FILES && strcmp(info.files[BUNDLE_MAX_FILES - 1].path, names[BUNDLE_MAX_FILES - 1]) == 0);
  s.nfiles = BUNDLE_MAX_FILES + 1;
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_FILES);

  uint8_t prefix[8] = { 'F', 'P', 'K', '1', 0x10, 0, 0, 0 };
  assert(bundle_header_len(prefix) == 16);
  prefix[5] = 0x10;   // 4112 bytes, over the limit
  assert(bundle_header_len(prefix) == 0);
  prefix[0] = 'G';
  assert(bundle_header_len(prefix) == 0);
  assert(parse_spec(&ok, 0, &info) == BUNDLE_OK);
  uint8_t junk[] = { 0x83, 1, 2, 3 };   // an array, not a map
  assert(bundle_parse(junk, sizeof junk, 100, &info) == BUNDLE_E_HEADER);

  s = ok;
  s.pack = "demo";
  s.ncore = 2;
  s.core[0] = "tagctl";
  s.core[1] = "thrdnet";
  assert(parse_spec(&s, 0, &info) == BUNDLE_OK);
  assert(strcmp(info.pack, "demo") == 0 && info.ncore == 2 && strcmp(info.core[1], "thrdnet") == 0);
  s.pack = "Demo";
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_PACK);
  s.pack = "a_pack_name_that_is_too_long";
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_PACK);
  s.pack = "demo";
  s.core[1] = "a_set_name_too_long";
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_PACK);
  s.core[1] = "thrdnet";
  s.ncore = BUNDLE_CORE_MAX + 1;
  for (int i = 2; i < s.ncore; i++) {
    s.core[i] = "pwr";
  }
  assert(parse_spec(&s, 0, &info) == BUNDLE_E_PACK);
  printf("  ok: paths, names, trial, file count, sizes, pack, core sets and the prefix are each enforced\n");
}

// A bundle whose .mpy files carry native code: the "mpy" key's second byte.
// A secure build refuses it by name; a dev build parses it (whether this core
// can run that architecture is the image's to decide).
static void test_native(void)
{
  bundle_info_t info;
  spec_t bytecode = { "envsensor", "0.2.0", -1, false, { "main.py", "lib/fast.mpy" }, 2, NULL, { NULL }, -1, 6 };
  spec_t native = bytecode;
  native.mpy = 6U | (0x5AU << 8);   // a sub-version and an architecture
  assert(parse_spec(&bytecode, 0, &info) == BUNDLE_OK && info.mpy == 6);
#if defined(NODESCALE_SECURE_BUILD)
  assert(parse_spec(&native, 0, &info) == BUNDLE_E_NATIVE);
  assert(strstr(bundle_err_name(BUNDLE_E_NATIVE), "native code") != NULL);
  printf("  ok: a secure build refuses a bundle carrying native code, and takes bytecode\n");
#else
  assert(parse_spec(&native, 0, &info) == BUNDLE_OK && info.mpy == native.mpy);
  printf("  ok: a dev build parses a bundle carrying native code\n");
#endif
}

static size_t slurp(const char *dir, const char *name, uint8_t *buf, size_t size)
{
  char path[512];
  snprintf(path, sizeof path, "%s/%s", dir, name);
  FILE *f = fopen(path, "rb");
  if (f == NULL) {
    printf("cannot read %s\n", path);
    exit(1);
  }
  size_t n = fread(buf, 1, size, f);
  fclose(f);
  return n;
}

// The node's whole check of a bundle: its structure, then its hash, then
// (bundle_sig_check) who signed it. "ok" means the first two pass.
static const char *node_check(const uint8_t *blob, size_t n, bundle_info_t *info)
{
  uint32_t h = n >= BUNDLE_PREFIX_LEN ? bundle_header_len(blob) : 0;
  if (h == 0 || BUNDLE_PREFIX_LEN + h > n) {
    return "magic";
  }
  switch (bundle_parse(blob + BUNDLE_PREFIX_LEN, h, (uint32_t)n, info)) {
    case BUNDLE_OK:
      break;
    case BUNDLE_E_SIZE:
      return "size";
    case BUNDLE_E_SIG:
      return "scheme";
    default:
      return "header";
  }
  sha256_ctx_t c;
  uint8_t d[SHA256_LEN];
  sha256_init(&c);
  sha256_update(&c, blob, info->hash_at);
  sha256_final(&c, d);
  return memcmp(d, blob + info->hash_at, SHA256_LEN) == 0 ? "ok" : "hash";
}

static const char *verdict_word(bundle_sig_verdict_t v)
{
  switch (v) {
    case BUNDLE_SIG_ACCEPT:   return "accept";
    case BUNDLE_SIG_NO_KEY:   return "no-key";
    case BUNDLE_SIG_UNSIGNED: return "unsigned";
    case BUNDLE_SIG_BAD:      return "bad";
  }
  return "?";
}

static void test_vectors(const char *dir)
{
  static char text[4096];
  size_t tn = slurp(dir, "site-key.hex", (uint8_t *)text, sizeof text - 1);
  text[tn] = '\0';
  uint8_t key[BUNDLE_SITE_KEY_LEN];
  for (int i = 0; i < BUNDLE_SITE_KEY_LEN; i++) {
    unsigned b;
    assert(sscanf(text + 2 * i, "%2x", &b) == 1);
    key[i] = (uint8_t)b;
  }
  tn = slurp(dir, "vectors.txt", (uint8_t *)text, sizeof text - 1);
  text[tn] = '\0';
  int count = 0, accepted = 0;
  static uint8_t blob[4096];
  for (char *line = strtok(text, "\n"); line != NULL; line = strtok(NULL, "\n")) {
    if (line[0] == '#') {
      continue;
    }
    char name[64], check[16], sig[4], dev[16], secure[16];
    assert(sscanf(line, "%63s %15s %3s %15s %15s", name, check, sig, dev, secure) == 5);
    size_t n = slurp(dir, name, blob, sizeof blob);
    bundle_info_t info;
    const char *got = node_check(blob, n, &info);
    if (strcmp(got, check) != 0) {
      printf("%s: the check gives %s, vectors.txt says %s\n", name, got, check);
      exit(1);
    }
    count++;
    if (strcmp(check, "ok") != 0) {
      continue;
    }
    assert(info.sig == (uint32_t)atoi(sig));
#if defined(NODESCALE_SECURE_BUILD)
    const char *want = secure;
#else
    const char *want = dev;
#endif
    const char *v = verdict_word(bundle_sig_check(&info, blob, key));
    if (strcmp(v, want) != 0) {
      printf("%s: %s, vectors.txt says %s\n", name, v, want);
      exit(1);
    }
    accepted += strcmp(v, "accept") == 0;
    // With no site key stored a secure build installs nothing at all.
#if defined(NODESCALE_SECURE_BUILD)
    assert(bundle_sig_check(&info, blob, NULL) == BUNDLE_SIG_NO_KEY);
#else
    assert(bundle_sig_check(&info, blob, NULL) == BUNDLE_SIG_ACCEPT);
#endif
  }
  assert(count >= 8);
  printf("  ok: %d shared vectors reach vectors.txt's verdicts (%d installed)\n", count, accepted);

#if defined(NODESCALE_SECURE_BUILD)
  // Every one-bit change of the signed vector's signature, and of the key, is refused.
  size_t n = slurp(dir, "signed.fpk", blob, sizeof blob);
  bundle_info_t info;
  assert(strcmp(node_check(blob, n, &info), "ok") == 0 && info.sig == BUNDLE_SIG_P256);
  assert(bundle_sig_check(&info, blob, key) == BUNDLE_SIG_ACCEPT);
  int flips = 0;
  for (size_t bit = 0; bit < 8 * BUNDLE_SIG_LEN; bit++) {
    uint8_t *p = blob + info.hash_at + BUNDLE_HASH_LEN + bit / 8;
    *p ^= (uint8_t)(1u << (bit % 8));
    assert(bundle_sig_check(&info, blob, key) == BUNDLE_SIG_BAD);
    *p ^= (uint8_t)(1u << (bit % 8));
    flips++;
  }
  for (size_t bit = 0; bit < 8 * BUNDLE_SITE_KEY_LEN; bit++) {
    key[bit / 8] ^= (uint8_t)(1u << (bit % 8));
    assert(bundle_sig_check(&info, blob, key) == BUNDLE_SIG_BAD);
    key[bit / 8] ^= (uint8_t)(1u << (bit % 8));
    flips++;
  }
  printf("  ok: all %d one-bit changes of the signature and the site key are refused\n", flips);
#endif
}

int main(int argc, char **argv)
{
  printf("bundle:\n");
  test_sha256();
  if (argc > 1) {
    test_built(argv[1]);
  }
  if (argc > 2) {
    test_vectors(argv[2]);
  }
  test_rules();
  test_native();
  return 0;
}
