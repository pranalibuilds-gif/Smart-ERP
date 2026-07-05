import { z } from "zod";

export const partySchema = z.object({
  name: z.string().min(3, "Name must be at least 3 characters"),
  display_name: z.string().optional(),
  mobile: z.string().optional(),
  email: z.string().email("Invalid email").optional().or(z.literal("")),
  gstin: z.string().max(15, "Invalid GSTIN").optional().or(z.literal("")),
  pan: z.string().max(10, "Invalid PAN").optional().or(z.literal("")),
  address: z.string().optional(),
  credit_limit: z.number().min(0),
  is_customer: z.boolean(),
  is_supplier: z.boolean(),
  is_active: z.boolean(),
});

export type PartyFormData = z.infer<typeof partySchema>;
