import assert from "node:assert/strict";
import { test } from "node:test";

import { changePlan, PLANS, type Subscription } from "../src/index.ts";

const sub = (): Subscription => ({
  id: "s1",
  customerId: "c1",
  plan: PLANS.basic,
  periodStart: "2026-04-01",
  periodEnd: "2026-05-01",
  status: "active",
});

test("an upgrade mid-period charges the prorated difference", () => {
  const s = sub();
  // 20 of 30 days left: (8900 - 2900) * 20 / 30 = 4000
  assert.equal(changePlan(s, PLANS.pro, "2026-04-11"), 4000);
  assert.equal(s.plan.id, "pro");
});

test("proration rounds half up to a whole cent", () => {
  // 7 of 30 days: (24900 - 2900) * 7 / 30 = 5133.33 -> 5133; 1 day: 733.33 -> 733
  assert.equal(changePlan(sub(), PLANS.team, "2026-04-24"), 5133);
  assert.equal(changePlan(sub(), PLANS.team, "2026-04-30"), 733);
  // a 50-cent difference over 3 of 30 days is 5.0; over 1 of 4 days it is 12.5 -> 13
  const tiny = { ...PLANS.basic, id: "tiny", monthlyCents: 2950 };
  assert.equal(changePlan(sub(), tiny, "2026-04-28"), 5);
  const short = { ...sub(), periodStart: "2026-04-01", periodEnd: "2026-04-05" };
  assert.equal(changePlan(short, tiny, "2026-04-04"), 13);
});

test("an upgrade on the first day charges the whole difference", () => {
  assert.equal(changePlan(sub(), PLANS.pro, "2026-04-01"), 6000);
});

test("a downgrade charges nothing now", () => {
  const s = { ...sub(), plan: PLANS.team };
  assert.equal(changePlan(s, PLANS.basic, "2026-04-11"), 0);
  assert.equal(s.plan.id, "basic");
});
