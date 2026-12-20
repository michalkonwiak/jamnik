import assert from "node:assert/strict";
import { test } from "node:test";

import * as api from "../src/index.ts";

const sub = (): api.Subscription => ({
  id: "s1",
  customerId: "c1",
  plan: api.PLANS.basic,
  periodStart: "2026-04-01",
  periodEnd: "2026-05-01",
  status: "active",
});

test("switchPlan is exported and switches the plan", () => {
  const s = sub();
  const exported = api as unknown as Record<string, unknown>;
  assert.equal(typeof exported.switchPlan, "function");
  (exported.switchPlan as typeof api.changePlan)(s, api.PLANS.pro, "2026-04-01");
  assert.equal(s.plan.id, "pro");
});

test("changePlan keeps working for the mobile app", () => {
  const s = sub();
  api.changePlan(s, api.PLANS.team, "2026-04-01");
  assert.equal(s.plan.id, "team");
});
