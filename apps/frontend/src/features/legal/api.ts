import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/shared/api/client";

export type LegalSlug = "datos-personales" | "terminos" | "garantias";

export interface PostSaleContact {
  whatsapp_number: string;
  display_number: string;
  whatsapp_url: string;
  whatsapp_message: string;
  updated_at: string;
}

export interface LegalDocument {
  slug: LegalSlug;
  title: string;
  content: string;
  updated_at: string;
  post_sale_contact: PostSaleContact | null;
}

export const legalDocumentKey = (slug: LegalSlug) => ["legal", slug] as const;

export function useLegalDocument(slug: LegalSlug) {
  return useQuery({
    queryKey: legalDocumentKey(slug),
    queryFn: () => apiFetch<LegalDocument>(`/legal/${slug}`),
  });
}

export function formatLegalDate(isoDate: string): string {
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) return isoDate;
  return new Intl.DateTimeFormat("es-CO", {
    dateStyle: "long",
    timeZone: "America/Bogota",
  }).format(parsed);
}
