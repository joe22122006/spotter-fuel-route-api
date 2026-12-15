# Loom script (under 5 minutes)

**0:00 to 0:30. What it does.**
"This is a Django 6.1 API. You give it a start and finish in the US, and it returns the route, the cheapest places to buy fuel, the total cost at 10 miles per gallon, and a map."

**0:30 to 2:00. Postman demo.**
1. Send "Chicago, IL" to "Houston, TX". Point at `total_fuel_cost`, then `fuel_stops` (mile marker, gallons, price).
2. Point at `meta.routing_calls: 1` and the timing. Send it again: `routing_calls: 0`, `cache_hit: true`, about 30 ms.
3. Open `map_url` in the browser: route line and stops.
4. Show `comparison`: "cheapest saves money with 6 stops; balanced costs about $11 more with 3 stops. A driver's time matters, so balanced is the default, and you can switch."
5. Send the error example (London): clean 400. Mention the 422 when no station is in range.

**2:00 to 4:00. Code tour.**
1. `planner/service.py`: the five steps, top to bottom.
2. `planner/routing.py`: one call, cache, truck profile, OSRM backup.
3. `planner/corridor.py`: KD-tree, mile markers, off-road distance.
4. `planner/optimizer.py`: "This is the gas station problem. The best plan only arrives at a station empty or after filling up earlier, so a small dynamic program is exact."
5. `tests/test_optimizer.py`: "I don't just claim it's optimal; it's checked against brute force on 1,200 random trips."

**4:00 to 4:45. Data and decisions.**
"The price file has no coordinates, only addresses like 'I-44, EXIT 283'. I place each station at that exit using OpenStreetMap exits, else the town centre. Duplicates use the lowest price. Canadian rows are skipped."

**4:45. Close.**
"Swagger docs, Docker, CI and a Postman collection are in the repo. Thanks for watching."
