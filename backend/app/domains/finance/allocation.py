from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.domains.finance.models import AllocationMode, FinancialLedgerEntry, LedgerOperationType

ZERO = Decimal("0.00")
_CENT = Decimal("0.01")
_REVERSAL = LedgerOperationType.REVERSAL.value
_FIFO = AllocationMode.FIFO.value
_EXPLICIT = AllocationMode.EXPLICIT.value


def q2(v: Decimal) -> Decimal:
    return Decimal(v).quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class PlannedAllocation:
    credit_id: uuid.UUID
    charge_id: uuid.UUID
    amount: Decimal
    mode: str


def charge_due(e: FinancialLedgerEntry) -> date:
    return e.due_date or e.effective_date


def live_entries(entries: list[FinancialLedgerEntry]) -> list[FinancialLedgerEntry]:
    reversed_ids = {e.reversed_entry_id for e in entries if e.reversed_entry_id is not None}
    return [e for e in entries if e.id not in reversed_ids and e.operation_type != _REVERSAL]


def _charge_key(e):
    return (e.due_date or e.effective_date, e.effective_date, e.created_at, e.id.int)


def _credit_key(e):
    return (e.effective_date, e.created_at, e.id.int)


def plan_allocations(
    entries: list[FinancialLedgerEntry],
    explicit: dict[uuid.UUID, list[tuple[uuid.UUID, Decimal]]] | None = None,
) -> tuple[list[PlannedAllocation], list[tuple[FinancialLedgerEntry, Decimal]]]:
    """Deterministically allocate every live credit against live charges.

    Returns planned allocations and the remaining open charges in FIFO order.
    """
    live = live_entries(entries)
    charges = sorted((e for e in live if e.amount_signed > 0), key=_charge_key)
    credits = sorted((e for e in live if e.amount_signed < 0), key=_credit_key)
    open_amt = {c.id: q2(c.amount_signed) for c in charges}
    left = {c.id: q2(-c.amount_signed) for c in credits}
    planned: list[PlannedAllocation] = []

    if explicit:
        for cr in credits:
            for charge_id, amt in explicit.get(cr.id, ()):
                if charge_id not in open_amt:
                    continue
                take = min(q2(amt), open_amt[charge_id], left[cr.id])
                if take > 0:
                    planned.append(PlannedAllocation(cr.id, charge_id, take, _EXPLICIT))
                    open_amt[charge_id] -= take
                    left[cr.id] -= take

    idx = 0
    n = len(charges)
    for cr in credits:
        cid = cr.id
        rem = left[cid]
        while rem > 0 and idx < n:
            ch_id = charges[idx].id
            avail = open_amt[ch_id]
            if avail <= 0:
                idx += 1
                continue
            take = rem if rem < avail else avail
            planned.append(PlannedAllocation(cid, ch_id, take, _FIFO))
            open_amt[ch_id] = avail - take
            rem -= take

    remaining = [(c, open_amt[c.id]) for c in charges[idx:] if open_amt[c.id] > 0]
    return planned, remaining


def open_charges(
    entries: list[FinancialLedgerEntry],
    explicit: dict[uuid.UUID, list[tuple[uuid.UUID, Decimal]]] | None = None,
) -> list[tuple[FinancialLedgerEntry, Decimal]]:
    """Same remaining charges as plan_allocations, without materializing FIFO pairs."""
    if explicit:
        return plan_allocations(entries, explicit)[1]
    charges = []
    credit = ZERO
    for e in live_entries(entries):
        amt = e.amount_signed
        if amt > 0:
            charges.append(e)
        else:
            credit -= amt
    charges.sort(key=_charge_key)
    for i, c in enumerate(charges):
        amt = c.amount_signed
        if credit >= amt:
            credit -= amt
            continue
        return [(c, q2(amt - credit))] + [(x, q2(x.amount_signed)) for x in charges[i + 1:]]
    return []


def explicit_map(
    entries: list[FinancialLedgerEntry], payments_explicit: dict[uuid.UUID, list | None]
) -> dict[uuid.UUID, list[tuple[uuid.UUID, Decimal]]]:
    out: dict[uuid.UUID, list[tuple[uuid.UUID, Decimal]]] = {}
    if not payments_explicit:
        return out
    for e in entries:
        if e.payment_id and e.operation_type == LedgerOperationType.PAYMENT.value:
            rows = payments_explicit.get(e.payment_id)
            if rows:
                out[e.id] = [
                    (uuid.UUID(str(r["charge_ledger_entry_id"])), Decimal(str(r["allocated_amount"])))
                    for r in rows
                ]
    return out
