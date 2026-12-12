export type ChatRole = "user" | "model";

/** `ok`: respuesta del asistente; `out_of_scope`: pregunta ajena a RM Shop;
 * `fallback`: respuesta vacía o con error (no descuenta del límite);
 * `sensitive_data`: el mensaje traía datos de tarjeta y no se procesó (HU-54). */
export type ChatReplyStatus = "ok" | "out_of_scope" | "fallback" | "sensitive_data";

/** Cambio del carrito ya aplicado por el asistente, con datos reales (HU-53, HU-53b, HU-54). */
export interface ChatCartAction {
  type: "add" | "update" | "remove" | "re_reserve";
  product_name: string;
  color: string;
  size: string;
  quantity: number;
}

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
  actions: ChatCartAction[];
  /** El asistente modificó el carrito: hay que volver a consultarlo. */
  cart_updated: boolean;
  /** El carrito quedó listo para pagar: se muestra el botón «Ir al pago». */
  checkout_ready: boolean;
  /** Sin opciones o petición vaga: se sugiere navegar el catálogo. */
  suggest_catalog: boolean;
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
  actions?: ChatCartAction[];
  checkoutReady?: boolean;
  suggestCatalog?: boolean;
}
