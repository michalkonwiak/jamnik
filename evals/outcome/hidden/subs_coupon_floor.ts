import assert from "node:assert/strict";
import { test } from "node:test";

import { applyCoupon } from "../src/index.ts";

test("an amount coupon larger than the price gives zero, not a negative price", () => {
  assert.equal(applyCoupon(2900, { kind: "amount", cents: 5000 }), 0);
});

test("an amount coupon smaller than the price still applies", () => {
  assert.equal(applyCoupon(2900, { kind: "amount", cents: 900 }), 2000);
});

test("percent coupons are unchanged", () => {
  assert.equal(applyCoupon(999, { kind: "percent", percent: 33 }), 669);
  assert.equal(applyCoupon(999, { kind: "percent", percent: 100 }), 0);
});
