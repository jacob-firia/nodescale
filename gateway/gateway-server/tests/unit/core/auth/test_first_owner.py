# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The first owner and owner recovery: a one-time setup code, never a default user."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from src.core.auth.first_owner import (
    ALPHABET,
    CODE_LENGTH,
    AlreadyClaimedError,
    CodePurpose,
    FirstOwnerSetup,
    InvalidOwnerError,
    TooManyCodesError,
    WrongCodeError,
    display_code,
    new_code,
    normalize_code,
)
from src.core.auth.one_time_codes import MAX_WRONG_CODES, WRONG_CODE_WINDOW_S, WrongCodeLimiter
from src.core.auth.user_changes import UsersUnreadableError

if TYPE_CHECKING:
    from collections.abc import Callable

pytestmark = pytest.mark.unit

ADDRESS = "10.0.0.5"

PASSWORD = "a-long-password"  # noqa: S105 — test-only credential


class Users:
    def __init__(self, users: dict[str, Any] | None = None) -> None:
        self.users = dict(users or {})
        self.saves = 0

    def load(self) -> dict[str, Any]:
        return self.users

    def save(self, users: dict[str, Any]) -> None:
        """What another writer (gw-usermgr) does to the file; the claim itself only updates."""
        self.users = dict(users)

    def update(self, change: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
        self.users = change(dict(self.users))
        self.saves += 1
        return self.users


class Codes:
    """Keeps the code in the clear, which the real store never does; the rules are the same."""

    def __init__(self) -> None:
        self.code: str | None = None
        self.kind: CodePurpose | None = None

    def issue(self, purpose: CodePurpose) -> str:
        code = new_code()
        self.code, self.kind = code, purpose
        return code

    def purpose(self) -> CodePurpose | None:
        return self.kind

    def matches(self, code: str) -> CodePurpose | None:
        return self.kind if self.code is not None and code == self.code else None

    def clear(self) -> None:
        self.code = self.kind = None


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def _setup(users: dict[str, Any] | None = None) -> tuple[FirstOwnerSetup, Users, Codes, Clock]:
    u, c, clock = Users(users), Codes(), Clock()
    return FirstOwnerSetup(u, c, lambda p: f"hash:{p}", WrongCodeLimiter(clock)), u, c, clock


class TestCodes:
    def test_a_code_is_twelve_symbols_with_no_look_alikes(self) -> None:
        code = new_code()
        assert len(code) == CODE_LENGTH
        assert set(code) <= set(ALPHABET)
        assert not set("01OIL") & set(ALPHABET)

    def test_codes_differ(self) -> None:
        assert len({new_code() for _ in range(50)}) == 50

    def test_a_code_is_shown_in_groups_of_four_and_read_back_however_it_was_typed(self) -> None:
        code = new_code()
        shown = display_code(code)
        assert shown == f"{code[:4]}-{code[4:8]}-{code[8:]}"
        assert normalize_code(shown.lower()) == code
        assert normalize_code(f" {code[:6]} {code[6:]} ") == code


class TestNoDefaultUser:
    def test_a_gateway_with_no_users_has_no_owner_and_issues_no_code_at_start(self) -> None:
        setup, users, codes, _ = _setup()
        assert setup.on_start() is True
        assert codes.code is None
        assert not setup.claimed()
        assert users.users == {}
        assert users.saves == 0

    async def test_a_code_the_command_issued_still_works_after_a_start(self) -> None:
        setup, _, codes, _ = _setup()
        purpose, code = setup.issue_code()
        assert purpose is CodePurpose.FIRST_OWNER
        assert setup.on_start() is True
        assert codes.code == code
        assert (await setup.claim(code, "alice", PASSWORD, ADDRESS)).username == "alice"

    async def test_each_code_replaces_the_last(self) -> None:
        setup, *_ = _setup()
        first = setup.issue_code()[1]
        second = setup.issue_code()[1]
        assert first != second
        with pytest.raises(WrongCodeError):
            await setup.claim(first, "alice", PASSWORD, ADDRESS)

    def test_users_without_an_owner_still_leave_the_gateway_unclaimed(self) -> None:
        setup, *_ = _setup({"op": {"hash": "h", "role": "operator"}})
        assert not setup.claimed()
        assert setup.on_start() is True
        assert setup.issue_code()[0] is CodePurpose.FIRST_OWNER

    def test_a_claimed_gateway_drops_a_leftover_first_owner_code_at_start(self) -> None:
        setup, users, codes, _ = _setup()
        setup.issue_code()
        assert codes.code is not None
        users.save({"o": {"hash": "h", "role": "owner"}})  # an owner added with gw-usermgr
        assert setup.on_start() is False
        assert codes.code is None

    def test_a_claimed_gateway_issues_recovery_codes(self) -> None:
        setup, *_ = _setup({"o": {"hash": "h", "role": "owner"}})
        assert setup.issue_code()[0] is CodePurpose.RECOVERY

    def test_a_legacy_admin_record_counts_as_an_owner(self) -> None:
        setup, *_ = _setup({"admin": {"hash": "h", "is_admin": True}})
        assert setup.claimed()
        assert setup.on_start() is False


class TestClaim:
    async def test_the_code_makes_the_first_owner_once(self) -> None:
        setup, users, codes, _ = _setup()
        code = setup.issue_code()[1]
        assert code is not None
        claim = await setup.claim(display_code(code), "alice", PASSWORD, ADDRESS)
        assert (claim.username, claim.recovered) == ("alice", False)
        assert users.users == {"alice": {"hash": f"hash:{PASSWORD}", "role": "owner"}}
        assert codes.code is None
        assert setup.claimed()
        with pytest.raises(AlreadyClaimedError):
            await setup.claim(code, "mallory", PASSWORD, ADDRESS)
        assert set(users.users) == {"alice"}

    async def test_a_wrong_code_is_refused_and_creates_no_one(self) -> None:
        setup, users, _, _ = _setup()
        setup.issue_code()
        with pytest.raises(WrongCodeError):
            await setup.claim("2222-2222-2222", "alice", PASSWORD, ADDRESS)
        assert users.users == {}

    async def test_no_code_issued_means_every_claim_is_wrong(self) -> None:
        setup, users, _, _ = _setup()
        with pytest.raises(WrongCodeError):
            await setup.claim("", "alice", PASSWORD, ADDRESS)
        assert users.users == {}

    @pytest.mark.parametrize(
        ("username", "password"),
        [
            ("", PASSWORD),
            ("-alice", PASSWORD),
            ("al ice", PASSWORD),
            ("a" * 65, PASSWORD),
            ("alice\n", PASSWORD),
            ("alice", "short"),
        ],
    )
    async def test_an_unusable_owner_is_refused_and_the_code_kept(self, username: str, password: str) -> None:
        setup, users, codes, _ = _setup()
        code = setup.issue_code()[1]
        assert code is not None
        with pytest.raises(InvalidOwnerError):
            await setup.claim(code, username, password, ADDRESS)
        assert users.users == {}
        assert codes.code == code

    async def test_existing_users_are_kept_when_the_first_owner_is_made(self) -> None:
        setup, users, _, _ = _setup({"op": {"hash": "h", "role": "operator"}})
        code = setup.issue_code()[1]
        assert code is not None
        await setup.claim(code, "alice", PASSWORD, ADDRESS)
        assert users.users["op"] == {"hash": "h", "role": "operator"}
        assert users.users["alice"]["role"] == "owner"

    async def test_the_code_is_spent_even_if_saving_the_owner_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        setup, users, codes, _ = _setup()
        code = setup.issue_code()[1]
        assert code is not None

        def broken(change: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
            change(dict(users.users))
            raise OSError("disk full")

        monkeypatch.setattr(users, "update", broken)
        with pytest.raises(OSError, match="disk full"):
            await setup.claim(code, "alice", PASSWORD, ADDRESS)
        assert codes.code is None

    async def test_an_owner_made_after_the_first_check_is_seen_under_the_lock(self) -> None:
        """gw-usermgr adds an owner between the claim's quick check and its locked write: the claim is refused."""
        setup, users, codes, _ = _setup()
        code = setup.issue_code()[1]
        assert code is not None
        plain_update = users.update

        def racing(change: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
            users.save({"o": {"hash": "h", "role": "owner"}})
            return plain_update(change)

        users.update = racing  # type: ignore[method-assign]
        with pytest.raises(AlreadyClaimedError):
            await setup.claim(code, "mallory", PASSWORD, ADDRESS)
        assert users.users == {"o": {"hash": "h", "role": "owner"}}
        assert codes.code == code

    async def test_a_users_file_that_cannot_be_read_refuses_the_claim_and_keeps_the_code(self) -> None:
        setup, users, codes, _ = _setup()
        code = setup.issue_code()[1]
        assert code is not None

        def unreadable(*_: object) -> dict[str, Any]:
            raise UsersUnreadableError("users.json", "not JSON")

        def unreadable_update(change: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
            return unreadable(change)

        users.load = unreadable  # type: ignore[method-assign]
        users.update = unreadable_update  # type: ignore[method-assign]
        with pytest.raises(UsersUnreadableError):
            await setup.claim(code, "mallory", PASSWORD, ADDRESS)
        assert codes.code == code
        assert users.users == {}


class TestWrongCodeLimit:
    async def test_five_wrong_codes_a_minute_then_even_the_right_code_waits(self) -> None:
        setup, users, _, clock = _setup()
        code = setup.issue_code()[1]
        assert code is not None
        for _ in range(MAX_WRONG_CODES):
            with pytest.raises(WrongCodeError):
                await setup.claim("2222-2222-2222", "alice", PASSWORD, ADDRESS)
        with pytest.raises(TooManyCodesError):
            await setup.claim(code, "alice", PASSWORD, ADDRESS)
        assert users.users == {}
        clock.t += WRONG_CODE_WINDOW_S
        assert (await setup.claim(code, "alice", PASSWORD, ADDRESS)).username == "alice"

    async def test_the_limit_is_per_address_so_one_guesser_never_locks_out_another(self) -> None:
        setup, users, _, _ = _setup()
        code = setup.issue_code()[1]
        assert code is not None
        for _ in range(MAX_WRONG_CODES):
            with pytest.raises(WrongCodeError):
                await setup.claim("2222-2222-2222", "mallory", PASSWORD, "10.0.0.66")
        with pytest.raises(TooManyCodesError):
            await setup.claim(code, "mallory", PASSWORD, "10.0.0.66")
        assert (await setup.claim(code, "alice", PASSWORD, "10.0.0.7")).username == "alice"
        assert users.users["alice"]["role"] == "owner"

    async def test_wrong_codes_spread_over_more_than_a_minute_are_not_limited(self) -> None:
        setup, _, _, clock = _setup()
        setup.issue_code()
        for _ in range(MAX_WRONG_CODES * 3):
            with pytest.raises(WrongCodeError):
                await setup.claim("2222-2222-2222", "alice", PASSWORD, ADDRESS)
            clock.t += WRONG_CODE_WINDOW_S / MAX_WRONG_CODES + 0.1


OWNED = {"alice": {"hash": "old", "role": "owner"}, "op": {"hash": "h", "role": "operator"}}


class TestRecovery:
    async def test_a_recovery_code_resets_an_owner_and_keeps_every_other_user(self) -> None:
        setup, users, codes, _ = _setup(OWNED)
        code = codes.issue(CodePurpose.RECOVERY)
        assert setup.recovery_pending()
        claim = await setup.claim(code, "alice", PASSWORD, ADDRESS)
        assert claim.recovered
        assert users.users["alice"] == {"hash": f"hash:{PASSWORD}", "role": "owner"}
        assert users.users["op"] == {"hash": "h", "role": "operator"}
        assert codes.code is None
        assert not setup.recovery_pending()

    async def test_a_recovery_code_can_make_a_new_owner_or_promote_a_user(self) -> None:
        setup, users, codes, _ = _setup(OWNED)
        await setup.claim(codes.issue(CodePurpose.RECOVERY), "op", PASSWORD, ADDRESS)
        assert users.users["op"]["role"] == "owner"
        await setup.claim(codes.issue(CodePurpose.RECOVERY), "bob", PASSWORD, ADDRESS)
        assert users.users["bob"]["role"] == "owner"
        assert users.users["alice"] == {"hash": "old", "role": "owner"}

    async def test_a_recovery_code_works_once(self) -> None:
        setup, _, codes, _ = _setup(OWNED)
        code = codes.issue(CodePurpose.RECOVERY)
        await setup.claim(code, "alice", PASSWORD, ADDRESS)
        with pytest.raises(AlreadyClaimedError):
            await setup.claim(code, "alice", PASSWORD, ADDRESS)

    async def test_a_claimed_gateway_with_no_recovery_code_refuses_every_claim(self) -> None:
        setup, users, _, _ = _setup(OWNED)
        with pytest.raises(AlreadyClaimedError):
            await setup.claim("2222-2222-2222", "mallory", PASSWORD, ADDRESS)
        assert set(users.users) == {"alice", "op"}

    async def test_a_first_owner_code_left_behind_cannot_take_over_a_claimed_gateway(self) -> None:
        setup, users, codes, _ = _setup(OWNED)
        code = codes.issue(CodePurpose.FIRST_OWNER)
        with pytest.raises(AlreadyClaimedError):
            await setup.claim(code, "mallory", PASSWORD, ADDRESS)
        assert "mallory" not in users.users
        assert not setup.recovery_pending()
