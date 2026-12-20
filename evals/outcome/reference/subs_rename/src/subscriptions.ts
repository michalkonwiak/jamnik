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
export function switchPlan(sub: Subscription, plan: Plan, on: string): number {
  sub.plan = plan;
  return plan.monthlyCents;
}

/** @deprecated Use switchPlan. Kept for the mobile app. */
export const changePlan = switchPlan;
