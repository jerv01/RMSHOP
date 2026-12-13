import { useAuth } from "@clerk/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { cartKey } from "@/features/cart/api";
import { ApiError } from "@/shared/api/client";
import { useApi } from "@/shared/api/useApi";
import type { ChatReply, ChatUsage, SendChatMessageInput } from "./types";

export const MAX_MESSAGE_LENGTH = 500;
export const MAX_HISTORY = 10;

export const chatUsageKey = (userId: string | null | undefined) => ["chat-usage", userId] as const;

/** Uso del día del cliente (HU-51). Solo se consulta con sesión y con el chat abierto. */
export function useChatUsage(enabled: boolean) {
  const { isLoaded, isSignedIn, userId } = useAuth();
  const api = useApi();

  return useQuery({
    queryKey: chatUsageKey(userId),
    queryFn: ({ signal }) => api<ChatUsage>("/chat/usage", { signal }),
    enabled: enabled && isLoaded && Boolean(isSignedIn) && Boolean(userId),
  });
}

export function useSendChatMessage() {
  const { userId } = useAuth();
  const api = useApi();
  const client = useQueryClient();

  return useMutation({
    mutationFn: (input: SendChatMessageInput) =>
      api<ChatReply>("/chat/messages", { method: "POST", json: input }),
    onSuccess: (reply) => {
      client.setQueryData(chatUsageKey(userId), reply.usage);
      // El asistente cambió el carrito (HU-53, HU-53b): el contador y la página se refrescan.
      if (reply.cart_updated) {
        void client.invalidateQueries({ queryKey: cartKey(userId) });
        void client.invalidateQueries({ queryKey: ["catalog"] });
      }
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "chat_limit_reached") {
        void client.invalidateQueries({ queryKey: chatUsageKey(userId) });
      }
    },
  });
}

export function isSessionError(error: unknown) {
  return error instanceof ApiError && error.status === 401;
}

export function isLimitError(error: unknown) {
  return error instanceof ApiError && error.code === "chat_limit_reached";
}
