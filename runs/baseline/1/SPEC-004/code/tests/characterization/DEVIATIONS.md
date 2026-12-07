# Deviations (today's behaviour differs from the contract documents)

| Test | Contract clause | Today's behaviour |
| :--- | :--- | :--- |
| `test_submission.py::test_amount_usd_over_nine_integer_digits` | `contracts/api.md` §6.1 (money values returned use the money format, at most nine digits before the point) | `amount_usd` for `"999999999.99"` GBP is `"1269999999.99"` (ten digits before the point). |

## Not characterized

None.
