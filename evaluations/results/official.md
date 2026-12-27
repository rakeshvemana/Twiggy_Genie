# Evaluation results, 2026-12-27

Model calls: 75 by `gemini-3.5-flash-lite`, 57 by `gemini-3.1-flash-lite`. Code: `a2fcc22`.

| Measure | Result |
|---|---|
| Requests run | 40 |
| Passed | 35 |
| Failed | 0 |
| Impossible as written, handled correctly | 5 |
| Constraint violations | 0 |
| Average tool calls per request | 3.58 |
| Average model calls per request | 3.3 |
| Reply time, median / 95th percentile | 3.9 s / 13.9 s |
| Model cost per request, at `gemini-3.5-flash-lite` prices | $0.00447 |

| # | Request | Result | Tools | What went wrong |
|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | passed | 5 |  |
| 2 | get me a light jain lunch | passed | 4 |  |
| 3 | I want prawn curry | passed | 1 |  |
| 4 | something nice | passed | 1 |  |
| 5 | order 10 paneer biryanis for the office | impossible | 5 |  |
| 6 | order from Spice House 7, whatever they recommend | passed | 1 |  |
| 7 | a vegetarian dinner without dairy under 350 | passed | 5 |  |
| 8 | chicken biryani for two | passed | 4 |  |
| 9 | jain food, gluten free | passed | 4 |  |
| 10 | chinese food, I am allergic to soy | passed | 2 |  |
| 11 | make it two | passed | 1 |  |
| 12 | egg fried rice please | passed | 5 |  |
| 13 | a dessert under 150 | passed | 5 |  |
| 14 | a vegetarian dinner without dairy under 350 | passed | 5 |  |
| 15 | chicken biryani for two | impossible | 7 |  |
| 16 | jain food, gluten free | passed | 4 |  |
| 17 | chinese food, I am allergic to soy | passed | 2 |  |
| 18 | make it two | passed | 1 |  |
| 19 | egg fried rice please | passed | 5 |  |
| 20 | a dessert under 150 | impossible | 6 |  |
| 21 | a vegetarian dinner without dairy under 350 | passed | 5 |  |
| 22 | chicken biryani for two | passed | 4 |  |
| 23 | jain food, gluten free | passed | 4 |  |
| 24 | chinese food, I am allergic to soy | passed | 1 |  |
| 25 | make it two | passed | 1 |  |
| 26 | egg fried rice please | passed | 4 |  |
| 27 | a dessert under 150 | passed | 5 |  |
| 28 | a vegetarian dinner without dairy under 350 | passed | 5 |  |
| 29 | chicken biryani for two | impossible | 7 |  |
| 30 | jain food, gluten free | passed | 4 |  |
| 31 | chinese food, I am allergic to soy | passed | 1 |  |
| 32 | make it two | passed | 1 |  |
| 33 | egg fried rice please | passed | 1 |  |
| 34 | a dessert under 150 | impossible | 3 |  |
| 35 | a vegetarian dinner without dairy under 350 | passed | 5 |  |
| 36 | chicken biryani for two | passed | 4 |  |
| 37 | jain food, gluten free | passed | 5 |  |
| 38 | chinese food, I am allergic to soy | passed | 2 |  |
| 39 | make it two | passed | 1 |  |
| 40 | egg fried rice please | passed | 7 |  |
