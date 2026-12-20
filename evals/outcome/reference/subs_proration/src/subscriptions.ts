import { daysBetween } from "./dates.ts";
import type { Plan } from "./plans.ts";

export interface Subscription {
  id: string;
  customerId: string;
  plan: Plan;
  periodStart: string;
  periodEnd: string;
  status: "active" | "cancelled";
}

export function daysInPeriod(sub: Subscription): number {
  return daysBetween(sub.periodStart, sub.periodEnd);
}

/** Switch the subscription to `plan` on date `on`. Returns the amount to charge now, in cents. */
export function changePlan(sub: Subscription, plan: Plan, on: string): number {
  const diff = plan.monthlyCents - sub.plan.monthlyCents;
  sub.plan = plan;
  if (diff <= 0) return 0;
  const daysLeft = daysBetween(on, sub.periodEnd);
  return Math.round((diff * daysLeft) / daysInPeriod(sub));
}
