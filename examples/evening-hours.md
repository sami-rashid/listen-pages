# Evening hours trial: results

*A made-up document, used to show what a listen page does.*

Three branches of the Harbour library stayed open until 21:00 for 8 weeks. We wanted to know if people would come, and what it would cost.

## What we found

- **Visits rose by ~18%** across the three branches, compared with the same weeks last year.
- Most of the rise came after 18:30, and from people under 30.
- Staffing cost €4.2k more than planned, because of sick cover (see `rota.csv`).

| Branch | Visits before | Visits in the trial | Extra cost |
|---|---|---|---|
| Old Town | 2,140 | 2,710 | €5.1k |
| Quayside | 1,860 | 2,240 | €4.8k |
| Hilltop | 1,205 | 1,190 | €4.9k |

Hilltop saw no rise. Its last bus leaves at 19:10, which may explain it, but **we did not ask visitors**, so this is a guess.

## How we counted

```python
rise = (trial_visits - last_year) / last_year
```

Door counters miss about 1 visit in 20, in both years.

## Next steps

- [x] Share the counts with branch managers
- [ ] Decide whether to keep evening hours at Hilltop
- [ ] Ask the bus company about a later service
