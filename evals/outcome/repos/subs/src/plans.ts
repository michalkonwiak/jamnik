export type Currency = "PLN" | "EUR" | "USD";

export interface Plan {
  id: string;
  name: string;
  monthlyCents: number;
  currency: Currency;
}

export const PLANS: Record<string, Plan> = {
  basic: { id: "basic", name: "Basic", monthlyCents: 2900, currency: "PLN" },
  pro: { id: "pro", name: "Pro", monthlyCents: 8900, currency: "PLN" },
  team: { id: "team", name: "Team", monthlyCents: 24900, currency: "PLN" },
};
