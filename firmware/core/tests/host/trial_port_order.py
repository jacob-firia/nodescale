# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Hold the trial port's boot to the order test_fw_trial simulates.

test_fw_trial runs the boot's steps as fw_trial_boot_next() orders them, with
a reset after each. The port must do the same: fw_trial_port_init() hands
every step to boot_steps(), which asks fw_trial_boot_next() for each, and no
other code in the port drops the staged record or saves at boot.

  trial_port_order.py <fw_trial_port.c>   exit 1 naming what breaks the order
"""
import re
import sys


def code_of(text):
    """The C text with its comments and string literals blanked."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', text)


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
    steps = body(code, "boot_steps")
    init = body(code, "fw_trial_port_init")
    if steps is None:
        return ["no boot_steps()"]
    if init is None:
        return ["no fw_trial_port_init()"]
    found = []
    for fn in ("fw_trial_boot_next", "fw_slot_forget_staged", "fw_trial_dropped", "save"):
        if not calls(steps, fn):
            found.append("boot_steps() does not call %s()" % fn)
    boot_at = re.search(r"\bfw_trial_boot\s*\(", init)
    steps_at = re.search(r"\bboot_steps\s*\(", init)
    if not boot_at or not steps_at or steps_at.start() < boot_at.start():
        found.append("fw_trial_port_init() does not call boot_steps() after fw_trial_boot()")
    for fn in ("save", "fw_slot_forget_staged", "fw_trial_dropped", "nvm3_writeData", "nvm3_deleteObject"):
        if calls(init, fn):
            found.append("fw_trial_port_init() calls %s() itself" % fn)
    rest = code.replace(steps, "")
    for fn in ("fw_slot_forget_staged", "fw_trial_dropped", "fw_trial_boot_next"):
        if calls(rest, fn):
            found.append("%s() is called outside boot_steps()" % fn)
    return found


def main():
    with open(sys.argv[1]) as f:
        found = problems(f.read())
    for p in found:
        print("%s: %s" % (sys.argv[1], p))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
