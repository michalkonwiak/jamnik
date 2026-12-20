import type { Currency } from "./plans.ts";

function groupThousands(n: number, sep: string): string {
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, sep);
}

export function formatMoney(cents: number, currency: Currency): string {
  const whole = Math.floor(Math.abs(cents) / 100);
  const frac = String(Math.abs(cents) % 100).padStart(2, "0");
  const sign = cents < 0 ? "-" : "";
  if (currency === "USD") {
    return `${sign}$${groupThousands(whole, ",")}.${frac}`;
  }
  const symbol = currency === "EUR" ? "€" : "zł";
  return `${sign}${groupThousands(whole, " ")},${frac} ${symbol}`;
}
