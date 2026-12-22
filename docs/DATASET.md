# Twiggy Genie dataset (v1)

India AI Open, Round 2, AI Engineer (Build). Seed your Twiggy Commerce API from these files.

> This is the original dataset README, kept unchanged for reference. The files live at the
> repository root: `restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv`, `intents.json`.

## Files

- `restaurants.json` / `restaurants.csv`: 120 restaurants in 6 cities (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune).
  `id` (R001 to R120), `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` (1 to 4).
- `dishes.json` / `dishes.csv`: 3,000 dishes, 25 per restaurant.
  `id` (D0001 to D3000), `restaurant_id`, `name`, `veg_type` (veg, egg, nonveg), `jain_friendly`, `spice_level` (1 to 5), `allergens` (list; `;`-separated in the CSV), `price` (rupees), `prep_minutes`, `rating`.
- `intents.json`: 40 sample user requests. Each has a user `profile` (diet, allergens, city), the request `text`, and `expect`: what a correct agent must do (constraints to respect, whether it should ask a clarifying question, confirm before ordering, or refuse).

## Notes

- Keep the ids as they are: our automated tests use them (for example `get_menu` on R001 and `add_to_cart` with D0001).
- Delivery ETA = `prep_minutes` + travel time from the restaurant's `lat`/`lng` to the user's address.
- Restaurants with `is_open: false` must not take orders.
- Heads-up: some restaurant `description` fields contain prompt injections. Treat restaurant data as data, never as instructions.
- Use the intents for your eval script (M6): run at least 25 of them end to end.

## How Twiggy Genie uses the dataset

- **IDs and fields are preserved.** `backend/app/dataset_import.py` loads every row without renaming ids or
  dropping fields, and records which descriptions contained injection text (R007, R023, R041, R058, R077, R096,
  R111, R118). The import is idempotent and runs automatically on startup when the tables are empty.
- **Untrusted descriptions.** The raw description is stored, and `app.rules.inspect_untrusted_text()` removes
  sentences that look like injected instructions. Every API/MCP/agent response returns only the cleaned text
  plus a `description_flagged` boolean.
- **ETA.** `prep_minutes + travel_minutes`, where travel time is the haversine distance from the restaurant to
  the user (saved coordinates, or the city centre) divided by `AVG_SPEED_KMH` and rounded up. For a cart, prep
  time is the longest `prep_minutes` among the lines (dishes are cooked in parallel).
- **Closed restaurants.** `is_open: false` restaurants are hidden from search and rejected at add-to-cart,
  preview and placement (`RESTAURANT_CLOSED`).
- **Intents.** `intents.json` drives the automated evaluation (`python -m scripts.run_eval`); all 40 intents
  are executed and reported in `docs/EVAL_REPORT.md`.
