import assert from "node:assert/strict";
import { test } from "node:test";

import { applyCoupon, formatMoney, invoiceLine, PLANS, type Subscription } from "../src/index.ts";

const sub = (): Subscription => ({
  id: "s1",
  customerId: "c1",
  plan: PLANS.basic,
  periodStart: "2026-04-01",
  periodEnd: "2026-05-01",
  status: "active",
});

test("PLN amounts use a space for thousands and a comma for cents", () => {
  assert.equal(formatMoney(123456, "PLN"), "1 234,56 zł");
});

test("USD amounts use the dollar format", () => {
  assert.equal(formatMoney(123456, "USD"), "$1,234.56");
});

test("percent coupons round the discount half up", () => {
  assert.equal(applyCoupon(999, { kind: "percent", percent: 33 }), 669);
});

test("invoice line shows plan, period and amount", () => {
  assert.equal(invoiceLine(sub(), 2900), "Basic (2026-04-01 – 2026-05-01): 29,00 zł");
});
