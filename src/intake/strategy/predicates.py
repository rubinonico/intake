"""Hand-authored eligibility predicates. Each returns (True|False|None, why).

None means a fact the predicate needs is missing — the engine refuses rather than guessing,
which is the whole point: an unknown fact is not a "no" and it is not a "yes".
"""


def _get(facts, key):
    v = facts.get(key)
    return v if v not in ("", None) else None


def _need(facts, *keys):
    missing = [k for k in keys if _get(facts, k) is None]
    return missing


def roth_ira(f):
    if m := _need(f, "earned_income", "magi", "filing_status"):
        return None, f"need {', '.join(m)}"
    limit = 252_000 if f["filing_status"] == "mfj" else 168_000
    if f["earned_income"] <= 0:
        return False, "no earned income"
    return f["magi"] < limit, f"MAGI {f['magi']:,} vs {limit:,} limit"


def traditional_401k(f):
    if m := _need(f, "w2_employee", "plan_at_work"):
        return None, f"need {', '.join(m)}"
    return bool(f["w2_employee"] and f["plan_at_work"]), "workplace plan available"


def hsa_payroll(f):
    if m := _need(f, "has_hsa_eligible_plan", "w2_employee"):
        return None, f"need {', '.join(m)}"
    return bool(f["has_hsa_eligible_plan"] and f["w2_employee"]), "HDHP + payroll route"


def backdoor_roth(f):
    if m := _need(f, "magi", "traditional_ira_balance", "filing_status"):
        return None, f"need {', '.join(m)}"
    limit = 252_000 if f["filing_status"] == "mfj" else 168_000
    if f["traditional_ira_balance"] > 0:
        return False, "pro-rata rule: existing pre-tax IRA balance"
    return f["magi"] >= limit, f"MAGI {f['magi']:,}; Roth phase-out starts at {limit:,}"


def solo_401k(f):
    if m := _need(f, "self_employed", "employees"):
        return None, f"need {', '.join(m)}"
    return bool(f["self_employed"] and f["employees"] == 0), "self-employed, no employees"


def sep_ira(f):
    if m := _need(f, "self_employed", "net_business_profit"):
        return None, f"need {', '.join(m)}"
    return bool(f["self_employed"] and f["net_business_profit"] > 0), "business profit to fund it"


def qbi_199a(f):
    if m := _need(f, "net_business_profit", "is_owner"):
        return None, f"need {', '.join(m)}"
    return bool(f["is_owner"] and f["net_business_profit"] > 0), "pass-through profit"


def s_corp_election(f):
    if m := _need(f, "is_owner", "net_business_profit", "employees"):
        return None, f"need {', '.join(m)}"
    if not f["is_owner"]:
        return False, "not a business owner"
    return f["net_business_profit"] >= 60_000, (
        f"profit {f['net_business_profit']:,} must clear reasonable salary + payroll cost")


def child_tax_credit(f):
    if m := _need(f, "children_under_17", "magi"):
        return None, f"need {', '.join(m)}"
    return f["children_under_17"] > 0 and f["magi"] < 400_000, "qualifying children under 17"


def household_529(f):
    if m := _need(f, "children_under_17"):
        return None, f"need {', '.join(m)}"
    return f["children_under_17"] > 0, "beneficiary to name"


def estimated_safe_harbor(f):
    if m := _need(f, "self_employed", "fed_withholding"):
        return None, f"need {', '.join(m)}"
    if not f["self_employed"]:
        return False, "not self-employed"
    if f["fed_withholding"] > 0:
        return False, f"already withheld {f['fed_withholding']:,.2f} — safe harbor is satisfied"
    return True, "no withholding to ride on"


def tax_loss_harvesting(f):
    if m := _need(f, "has_taxable_brokerage", "has_unrealized_losses"):
        return None, f"need {', '.join(m)}"
    if not f["has_taxable_brokerage"]:
        return False, "no taxable brokerage account"
    return bool(f["has_unrealized_losses"]), "losses available in a taxable account"


def home_office_schedule_c(f):
    if m := _need(f, "self_employed", "has_exclusive_use_space"):
        return None, f"need {', '.join(m)}"
    if not f["self_employed"]:
        return False, "not self-employed"
    return bool(f["has_exclusive_use_space"]), "exclusive-use space confirmed by client"


def real_estate_professional(f):
    if _get(f, "rental_count") == 0:
        return False, "no rental activity"
    if m := _need(f, "rental_count", "real_estate_hours"):
        return None, f"need {', '.join(m)}"
    return f["real_estate_hours"] >= 750, (
        f"{f['real_estate_hours']} hrs vs 750 test + 50% of work time")


def roth_conversion_low_year(f):
    if m := _need(f, "magi", "traditional_ira_balance"):
        return None, f"need {', '.join(m)}"
    return f["traditional_ira_balance"] > 0 and f["magi"] < 100_000, (
        "pre-tax IRA money in a low-bracket year")


# title substring in the strategy DB -> predicate
PREDICATES = {
    "Roth IRA": roth_ira,
    "Traditional 401(k), 403(b) or 457(b)": traditional_401k,
    "HSA through payroll": hsa_payroll,
    "Backdoor Roth IRA": backdoor_roth,
    "Solo 401(k)": solo_401k,
    "SEP IRA": sep_ira,
    "QBI deduction (199A)": qbi_199a,
    "S corp election": s_corp_election,
    "Child tax credit and other-dependent credit": child_tax_credit,
    "529 plan": household_529,
    "Estimated tax safe harbor": estimated_safe_harbor,
    "Tax-loss harvesting": tax_loss_harvesting,
    "Home office deduction on Schedule C": home_office_schedule_c,
    "Real estate professional status": real_estate_professional,
    "Roth conversions in low-income years": roth_conversion_low_year,
}
