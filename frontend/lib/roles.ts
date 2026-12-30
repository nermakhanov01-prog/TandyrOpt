import type { StaffRole } from "@/types/api";

export function homeForRole(role: StaffRole): string {
  if (role === "DRIVER") return "/driver";
  if (role === "BAKER") return "/production";
  return "/admin";
}

const OFFICE: StaffRole[] = ["OWNER", "ADMIN", "OPERATOR", "ACCOUNTANT"];
const OPS: StaffRole[] = ["OWNER", "ADMIN", "OPERATOR"];
const MGMT: StaffRole[] = ["OWNER", "ADMIN", "ACCOUNTANT"];

export const NAV_ROLES: Record<string, StaffRole[]> = {
  dashboard: OFFICE,
  orders: OFFICE,
  customers: OFFICE,
  products: OFFICE,
  pricing: OFFICE,
  production: OPS,
  dispatches: OPS,
  routes: OPS,
  drivers: OPS,
  returns: OFFICE,
  payments: OFFICE,
  debts: OFFICE,
  reports: MGMT,
  staff: ["OWNER", "ADMIN"],
  settings: OFFICE,
  audit: MGMT,
};

export const isFinance = (r?: StaffRole) => r === "OWNER" || r === "ACCOUNTANT";
export const isManager = (r?: StaffRole) => r === "OWNER" || r === "ADMIN";
export const canApproveCredit = (r?: StaffRole) => r === "OWNER" || r === "ADMIN" || r === "ACCOUNTANT";
export const isOps = (r?: StaffRole) => r === "OWNER" || r === "ADMIN" || r === "OPERATOR";
