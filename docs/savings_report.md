# Savings report

Run on Dec 15, 2026 with `python manage.py savings_report` (OpenRouteService, one routing call per route). Costs are for a 500-mile-range, 10 mpg truck using the provided fuel prices, on the default **balanced** plan. The naive plan drives as far as it safely can, then fills up at the cheapest station near that point.

**19 routes, 15,976 miles.** Naive plan $5,447.23, balanced plan $5,080.68: **$366.55 saved (6.7%)**. The biggest savings are where prices change a lot along the way (San Diego to El Paso 27.7%, Phoenix to Salt Lake City 21.4%). Short trips that need no stop, or a single obvious one, save nothing, as expected.

| Route | Miles | Naive | Balanced | Saved |
|---|---:|---:|---:|---:|
| New York, NY -> Los Angeles, CA | 2,775 | $856.91 | $854.83 | 0.2% |
| Chicago, IL -> Houston, TX | 1,088 | $352.63 | $340.29 | 3.5% |
| Seattle, WA -> Miami, FL | 3,304 | $1,057.08 | $1,045.66 | 1.1% |
| Boston, MA -> Washington, DC | 448 | $192.46 | $165.00 | 14.3% |
| Denver, CO -> Las Vegas, NV | 748 | $263.27 | $253.05 | 3.9% |
| Atlanta, GA -> Dallas, TX | 784 | $246.34 | $235.81 | 4.3% |
| Phoenix, AZ -> Salt Lake City, UT | 665 | $257.83 | $202.63 | 21.4% |
| Minneapolis, MN -> St. Louis, MO | 561 | $198.62 | $180.26 | 9.2% |
| Nashville, TN -> Charlotte, NC | 410 | $141.82 | $120.52 | 15.0% |
| Kansas City, MO -> Albuquerque, NM | 788 | $251.75 | $231.96 | 7.9% |
| Detroit, MI -> Philadelphia, PA | 584 | $215.47 | $181.97 | 15.5% |
| San Diego, CA -> El Paso, TX | 724 | $389.11 | $281.47 | 27.7% |
| Oklahoma City, OK -> Memphis, TN | 466 | $134.18 | $134.18 | 0.0% |
| Jacksonville, FL -> New Orleans, LA | 547 | $177.47 | $173.43 | 2.3% |
| Boise, ID -> Billings, MT | 624 | $231.89 | $223.17 | 3.8% |
| Omaha, NE -> Indianapolis, IN | 613 | $198.37 | $187.01 | 5.7% |
| Sacramento, CA -> Reno, NV | 132 | $46.56 | $46.56 | 0.0% |
| Pittsburgh, PA -> Columbus, OH | 185 | $72.41 | $72.41 | 0.0% |
| San Antonio, TX -> Tulsa, OK | 532 | $163.06 | $150.47 | 7.7% |

## Skipped: San Francisco, CA to Portland, OR

The API correctly refused this route: the longest stretch without a station is 548 miles, from the start. This is a gap in the provided price file, not a bug: its 16 California rows are all in the far south-east (El Centro, Brawley, Calexico, Coachella and nearby), and the first stations on I-5 are in Oregon (Halsey and Albany, near mile 550). No station within the corridor means no plan can fit a 500-mile range, so the API returns 422 `no_fuel_in_range` with the gap's length and position instead of a wrong answer.
