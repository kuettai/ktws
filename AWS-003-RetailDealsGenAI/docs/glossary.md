# Glossary

| Term | Meaning here |
|---|---|
| Basket | One visit: the items bought together |
| Digital share | App-linked baskets as a share of all baskets. Today about 15%; the goal is 40% |
| SKU | One item for sale (`K001`) |
| Overstock | More on hand than the store has room for (`on_hand > room_units`) |
| Near expiry | Stock that will expire before it sells at the normal rate |
| Profile | A short summary of one customer's baskets: counts and shares, no personal data |
| Segment | A simple group from the profile: `coffee_regular`, `deal_seeker`, `mixed`, `new` |
| Candidates | The in-stock items code picks for one customer; the model may only rank these |
| Pushed item | An item on a live clearance rule, shown on the home page at its deal price |
| Teaser | A live combo rule shown locked on the home page: "Buy 2 coffee, unlock 20% off..." |
| Combo | A rule: something in the cart unlocks a discount on another item |
| Clearance | A rule: an item's own price drops, often in time steps |
| Guardrails | Limits every rule must meet: max discount, margin floor, cap, allowed items |
| Margin floor | The lowest allowed price: cost plus 5% |
| Draft | A rule the AI saved. It gives no discount until a person approves it |
| Amazon Bedrock | AWS service to call foundation models through one API |
| Converse API | Bedrock's chat API; supports tool use |
| Tool use | The model asks the app to run a named function and gets the result back |
| Scripted model | A test stand-in that returns replies the test wrote, so tests never call Bedrock |
| Test / control stores | Stores that get the new features / stores that do not, for comparison |
| Difference in differences | (test change) minus (control change), so changes that hit all stores cancel out |
| 95% interval | The range the true effect probably lies in. "Lower edge above 0" = we are fairly sure it is positive |
| Pilot effect (`--effect`) | The made-up change the data generator puts into test stores. An input, not a result |
