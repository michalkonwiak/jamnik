import assert from "node:assert/strict";
import { test } from "node:test";

import { formatMoney, invoiceLine, PLANS, type Subscription } from "../src/index.ts";

test("EUR amounts use the euro sign", () => {
  assert.equal(formatMoney(123456, "EUR"), "1 234,56 €");
  assert.equal(formatMoney(5, "EUR"), "0,05 €");
});

test("PLN amounts are unchanged", () => {
  assert.equal(formatMoney(123456, "PLN"), "1 234,56 zł");
});

test("an invoice for a EUR plan shows euros", () => {
  const sub: Subscription = {
    id: "s1",
    customerId: "c1",
    plan: { ...PLANS.pro, currency: "EUR" },
    periodStart: "2026-04-01",
    periodEnd: "2026-05-01",
    status: "active",
  };
  assert.equal(invoiceLine(sub, 8900), "Pro (2026-04-01 – 2026-05-01): 89,00 €");
});
