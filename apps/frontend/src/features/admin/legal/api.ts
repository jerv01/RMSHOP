import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { LegalDocument, LegalSlug, PostSaleContact } from "@/features/legal/api";
import { useApi } from "@/shared/api/useApi";

export type AdminLegalDocument = Omit<LegalDocument, "post_sale_contact">;

export interface AdminLegalOverview {
  documents: AdminLegalDocument[];
  post_sale_contact: PostSaleContact;
}

export const adminLegalKey = ["admin", "legal"] as const;

export function useAdminLegal() {
  const api = useApi();
  return useQuery({
    queryKey: adminLegalKey,
    queryFn: () => api<AdminLegalOverview>("/admin/legal"),
  });
}

export function useUpdateLegalDocument() {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ slug, title, content }: { slug: LegalSlug; title: string; content: string }) =>
      api<AdminLegalDocument>(`/admin/legal/documents/${encodeURIComponent(slug)}`, {
        method: "PATCH",
        json: { title, content },
      }),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: adminLegalKey });
      void queryClient.invalidateQueries({ queryKey: ["legal", updated.slug] });
    },
  });
}

export function useUpdatePostSaleContact() {
  const api = useApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { whatsapp_number: string; whatsapp_message: string }) =>
      api<PostSaleContact>("/admin/legal/contact", {
        method: "PATCH",
        json: payload,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: adminLegalKey });
      void queryClient.invalidateQueries({ queryKey: ["legal"] });
    },
  });
}
