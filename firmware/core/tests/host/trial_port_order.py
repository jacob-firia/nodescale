# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Hold the trial port's boot to the policy's steps.

The order of the boot's steps is the policy's own code, fw_trial_boot_steps(),
which test_fw_trial runs with a reset after each step. This reads the port and
fails unless it hands its boot to that function:

- fw_trial_port_init() calls fw_trial_boot_steps() as the statement right
  after fw_trial_boot(), and does no step of its own (no save, no drop, no
  tick, no NV write);
- only drop_staged(), the drop the port passes in, drops the staged record,
  and it saves nothing.

It reads names, so it cannot see a step hidden in another helper; the order
itself is not the port's to change.

  trial_port_order.py <fw_trial_port.c>   exit 1 naming each problem
"""
import re
import sys

TOKENS = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*.*?\*/', re.S)


def code_of(text):
    """The C text with string and character literals emptied and comments blanked, in one pass."""
    def blank(m):
        s = m.group(0)
        return s[0] * 2 if s[0] in "\"'" else " "
    return TOKENS.sub(blank, text)


def body(code, name):
    """The braces-and-all body of function @p name, or None."""
    m = re.search(r"\b%s\s*\([^)]*\)\s*\{" % re.escape(name), code)
    if not m:
        return None
    depth, i = 0, m.end() - 1
    for j in range(i, len(code)):
        depth += {"{": 1, "}": -1}.get(code[j], 0)
        if depth == 0:
            return code[i:j + 1]
    return None


def calls(code, fn):
    return re.search(r"\b%s\s*\(" % re.escape(fn), code) is not None


def problems(text):
    code = code_of(text)
    init = body(code, "fw_trial_port_init")
    drop = body(code, "drop_staged")
    if init is None:
        return ["no fw_trial_port_init()"]
    if drop is None:
        return ["no drop_staged()"]
    found = []
    if not re.search(r"\bfw_trial_boot\s*\([^;]*\)\s*;\s*fw_trial_boot_steps\s*\(", init):
        found.append("fw_trial_port_init() does not call fw_trial_boot_steps() right after fw_trial_boot()")
    for fn in ("save", "save_step", "drop_staged", "tick", "fw_slot_forget_staged", "fw_slot_drop_staged",
               "fw_trial_dropped", "fw_trial_next", "nvm3_writeData", "nvm3_deleteObject"):
        if calls(init, fn):
            found.append("fw_trial_port_init() calls %s() itself" % fn)
    rest = code.replace(drop, "")
    for fn in ("fw_slot_forget_staged", "fw_slot_drop_staged"):
        if calls(rest, fn):
            found.append("%s() is called outside drop_staged()" % fn)
    for fn in ("save", "save_step", "nvm3_writeData"):
        if calls(drop, fn):
            found.append("drop_staged() calls %s()" % fn)
    return found


def main():
    with open(sys.argv[1]) as f:
        found = problems(f.read())
    for p in found:
        print("%s: %s" % (sys.argv[1], p))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
