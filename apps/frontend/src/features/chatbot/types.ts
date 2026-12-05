export type ChatRole = "user" | "model";

/** `ok`: respuesta del asistente; `out_of_scope`: pregunta ajena a RM Shop;
 * `fallback`: respuesta vacía o con error (no descuenta del límite). */
export type ChatReplyStatus = "ok" | "out_of_scope" | "fallback";

export interface ChatUsage {
  used: number;
  limit: number;
  remaining: number;
  resets_at: string;
}

export interface ChatProductVariant {
  id: number;
  color: string;
  size: string;
  available_stock: number;
}

export interface ChatProduct {
  slug: string;
  name: string;
  price: string;
  image_url: string | null;
  image_alt: string;
  variants: ChatProductVariant[];
}

export interface ChatReply {
  reply: string;
  status: ChatReplyStatus;
  products: ChatProduct[];
  usage: ChatUsage;
}

export interface ChatHistoryItem {
  role: ChatRole;
  text: string;
}

export interface SendChatMessageInput {
  message: string;
  history: ChatHistoryItem[];
}

/** Mensaje visible en la ventana de chat. Solo vive en memoria del navegador. */
export interface ChatEntry {
  id: number;
  role: ChatRole;
  text: string;
  status?: ChatReplyStatus;
  products?: ChatProduct[];
}
