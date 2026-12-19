"""Policy regression checks with the previous demo profiles."""
from check_policy import check as check_policy
from lending import CASES, assess, public_reply, review_case

expected = ["Approved", "Approved", "Counteroffer", "Manual review", "Declined", "Manual review", "Declined"]
for profile, result in zip(CASES.values(), expected, strict=True):
    reply = public_reply(profile)
    assert set(reply) == {"status","offer"} and reply["status"] == result
first = assess(CASES["LC-01"])
assert round(first["scorecard"]["score"],2)==554.54
assert round(first["scorecard"]["probability_bad"],4)==.1794
assert round(assess(CASES["LC-07"])["scorecard"]["probability_bad"],4)==.3332
tight = assess(CASES["LC-03"])
assert tight["offer"]["amount"]==8700 and tight["offer"]["dsr"]<=.40
assert review_case(tight,"Reduce limit",8000,"Verified documents")["offer"]["amount"]==8000
assert review_case(assess(CASES["LC-04"]),"Approve",10000,"Enquiries verified")["status"]=="Approved"
assert assess(dict(CASES["LC-05"],bankrupt=False))["status"]=="Declined"
for case, action, value, note in [
    (tight,"Approve",25000,"Capacity exception"),
    (tight,"Reduce limit",8800,"Over limit"),
    (first,"Decline",10000,""),
    (assess(CASES["LC-05"]),"Approve",10000,"Bankruptcy override"),
    (assess(CASES["LC-06"]),"Approve",8000,"Missing inputs"),
    (assess(CASES["LC-07"]),"Approve",10000,"Over risk limit")]:
    try:
        review_case(case, action, value, note)
    except ValueError:
        continue
    raise AssertionError("Unexpected override")
print("PASS • policy decisions, visibility, hard stops, review and limit controls")
check_policy()
