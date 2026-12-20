export type Coupon = { kind: "percent"; percent: number } | { kind: "amount"; cents: number };

export function applyCoupon(priceCents: number, coupon: Coupon | null): number {
  if (coupon === null) return priceCents;
  if (coupon.kind === "percent") {
    return priceCents - Math.round((priceCents * coupon.percent) / 100);
  }
  return Math.max(priceCents - coupon.cents, 0);
}
