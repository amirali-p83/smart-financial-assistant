"""Accounts, categories, parties."""

from collections.abc import Callable

import pytest
from sqlalchemy import select

from app.domain.enums import AccountType, CategoryKind, PartyType
from app.domain.errors import Conflict, RuleViolation
from app.models import AuditLog, Category
from app.services.reference import DEFAULT_CATEGORIES, seed_default_categories
from app.services.schemas import CreateAccount, CreateCategory, CreateParty
from tests.services.actors import Actor

pytestmark = pytest.mark.integration


def test_accounts_report_their_balance_and_can_be_archived(me: Actor) -> None:
    account = me.ref.create_account(
        CreateAccount(name="  صندوق   مغازه ", type=AccountType.CASH, opening_balance_rial=500)
    )
    assert account.name == "صندوق مغازه"  # whitespace is normalised
    assert account.balance_rial == 500
    me.income(250, account.id)
    assert me.ref.get_account(account.id).balance_rial == 750
    assert [a.id for a in me.ref.list_accounts()] == [account.id]
    archived = me.ref.archive_account(account.id)
    assert archived.is_archived is True and archived.balance_rial == 750
    assert me.ref.list_accounts() == []
    assert [a.id for a in me.ref.list_accounts(include_archived=True)] == [account.id]


@pytest.mark.parametrize("opening", [-1, 10**13 + 1])
def test_opening_balance_must_be_in_range(me: Actor, opening: int) -> None:
    with pytest.raises(RuleViolation) as error:
        me.ref.create_account(
            CreateAccount(name="x", type=AccountType.BANK, opening_balance_rial=opening)
        )
    assert error.value.code == "AMOUNT_OUT_OF_RANGE"


@pytest.mark.parametrize("name", ["", "   ", "x" * 121])
def test_names_must_not_be_blank_or_too_long(me: Actor, name: str) -> None:
    with pytest.raises(RuleViolation):
        me.ref.create_party(CreateParty(name=name, type=PartyType.PERSON))


def test_duplicate_names_are_conflicts_per_user_only(
    me: Actor, make_actor: Callable[[], Actor]
) -> None:
    other = make_actor()
    me.ref.create_account(CreateAccount(name="صندوق", type=AccountType.CASH))
    with pytest.raises(Conflict) as error:
        me.ref.create_account(CreateAccount(name="صندوق", type=AccountType.BANK))
    assert error.value.code == "DUPLICATE_NAME"
    other.ref.create_account(CreateAccount(name="صندوق", type=AccountType.CASH))  # other user: fine
    me.ref.create_party(CreateParty(name="شرکت میهن", type=PartyType.COMPANY))
    with pytest.raises(Conflict):
        me.ref.create_party(CreateParty(name="شرکت میهن", type=PartyType.PERSON))
    me.ref.create_category(CreateCategory(name="اجاره", kind=CategoryKind.EXPENSE))
    me.ref.create_category(CreateCategory(name="اجاره", kind=CategoryKind.INCOME))  # kind differs
    with pytest.raises(Conflict):
        me.ref.create_category(CreateCategory(name="اجاره", kind=CategoryKind.EXPENSE))


def test_default_categories_are_seeded_once_per_user(me: Actor) -> None:
    seed_default_categories(me.session, me.user_id)
    me.session.commit()
    rows = (
        me.session.execute(select(Category).where(Category.user_id == me.user_id)).scalars().all()
    )
    assert len(rows) == len(DEFAULT_CATEGORIES)
    assert all(row.is_system for row in rows)
    incomes = me.ref.list_categories(CategoryKind.INCOME)
    assert {c.name for c in incomes} == {"فروش", "سایر درآمدها"}


def test_party_lifecycle(me: Actor) -> None:
    person = me.ref.create_party(
        CreateParty(name="آقای محمدی", type=PartyType.PERSON, phone="0912", note="مشتری")
    )
    me.ref.create_party(CreateParty(name="شرکت پخش", type=PartyType.COMPANY))
    assert me.ref.get_party(person.id).phone == "0912"
    assert [p.name for p in me.ref.list_parties(party_type=PartyType.PERSON)] == ["آقای محمدی"]
    me.ref.archive_party(person.id)
    assert [p.name for p in me.ref.list_parties()] == ["شرکت پخش"]
    assert len(me.ref.list_parties(include_archived=True)) == 2


def test_creating_reference_data_is_audited(me: Actor) -> None:
    account = me.account()
    actions = (
        me.session.execute(select(AuditLog.action).where(AuditLog.entity_id == account))
        .scalars()
        .all()
    )
    assert actions == ["account.create"]
