export function money(value: string | number | null | undefined): string {
  const amount = Number(value ?? 0);
  return new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number.isFinite(amount) ? amount : 0);
}

export function quantity(value: string | number | null | undefined): string {
  const amount = Number(value ?? 0);
  return new Intl.NumberFormat("en-IN", {
    maximumFractionDigits: 4,
  }).format(Number.isFinite(amount) ? amount : 0);
}

export function todayForCompany(
  fyStart?: string,
  fyEnd?: string,
): string {
  const today = new Date().toISOString().slice(0, 10);
  if (fyStart && today < fyStart) return fyStart;
  if (fyEnd && today > fyEnd) return fyEnd;
  return today;
}
