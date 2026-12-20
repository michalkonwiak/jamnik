import { formatMoney } from "./money.ts";
import type { Subscription } from "./subscriptions.ts";

export function invoiceLine(sub: Subscription, amountCents: number): string {
  return `${sub.plan.name} (${sub.periodStart} – ${sub.periodEnd}): ${formatMoney(amountCents, sub.plan.currency)}`;
}
