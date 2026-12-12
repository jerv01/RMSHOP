import { useAuth, useClerk } from "@clerk/react";
import { Dialog } from "radix-ui";
import { Check, MessageCircle, Send, X } from "lucide-react";
import {
  type FormEvent,
  type KeyboardEvent,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { Link } from "react-router";
import { ErrorNotice } from "@/shared/ui/Feedback";
import {
  isLimitError,
  isSessionError,
  MAX_HISTORY,
  MAX_MESSAGE_LENGTH,
  useChatUsage,
  useSendChatMessage,
} from "./api";
import { CARD_DATA_REPLY, containsCardNumber, maskCardNumbers } from "./cardNumbers";
import { ChatProductCard } from "./ChatProductCard";
import type { ChatCartAction, ChatEntry } from "./types";

const LIMIT_MESSAGE = "Has alcanzado tu límite de uso";

let nextEntryId = 1;

/** Conversación en memoria del navegador, ligada al cliente que la inició. */
interface Conversation {
  ownerId: string | null | undefined;
  entries: ChatEntry[];
  cleared: boolean;
}

/** Botón flotante y ventana del asistente de RM Shop (HU-50 a HU-54). */
export function ChatWidget() {
  const [open, setOpen] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  const close = useCallback(() => {
    setOpen(false);
    toggleRef.current?.focus();
  }, []);

  return (
    <>
      <Dialog.Root open={open} onOpenChange={setOpen} modal={false}>
        <Dialog.Trigger asChild>
          <button
            ref={toggleRef}
            type="button"
            aria-expanded={open}
            aria-controls={open ? panelId : undefined}
            aria-label={open ? "Cerrar asistente de RM Shop" : "Abrir asistente de RM Shop"}
            onClick={() => (open ? close() : setOpen(true))}
            className="fixed right-4 bottom-4 z-40 inline-flex size-14 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-soft transition-colors hover:bg-foreground/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
          >
            {open ? <X aria-hidden size={24} /> : <MessageCircle aria-hidden size={24} />}
          </button>
        </Dialog.Trigger>
        {open && <ChatPanel id={panelId} onClose={close} />}
      </Dialog.Root>
    </>
  );
}

function ChatPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const { isLoaded, isSignedIn } = useAuth();
  const titleId = `${id}-title`;

  return (
    <Dialog.Content
      onInteractOutside={(event) => event.preventDefault()}
      id={id}
      role="dialog"
      aria-modal="false"
      aria-labelledby={titleId}
      aria-describedby={undefined}
      className="fixed right-4 bottom-22 z-40 flex max-h-[min(36rem,calc(100vh-7rem))] w-[min(24rem,calc(100vw-2rem))] flex-col rounded-[2px] border border-border-strong bg-background shadow-soft"
    >
      <header className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
        <Dialog.Title asChild>
          <h2 id={titleId} className="text-base font-semibold">
            Asistente RM Shop
          </h2>
        </Dialog.Title>
        <button
          type="button"
          aria-label="Cerrar asistente"
          onClick={onClose}
          className="inline-flex size-9 items-center justify-center rounded-[2px] hover:bg-surface-alt"
        >
          <X aria-hidden size={18} />
        </button>
      </header>
      {!isLoaded ? (
        <p className="p-4 text-sm text-muted">Cargando…</p>
      ) : isSignedIn ? (
        <ChatConversation />
      ) : (
        <SignInInvitation />
      )}
    </Dialog.Content>
  );
}

/** AC-HU-50-2: sin sesión no hay chatbot; se invita a iniciar sesión sin salir de la página. */
function SignInInvitation() {
  const { openSignIn } = useClerk();

  return (
    <div className="space-y-3 p-4 text-sm">
      <p>
        Inicia sesión para conversar con el asistente de RM Shop y consultar tallas, colores y
        disponibilidad.
      </p>
      <button type="button" className="btn-primary w-full" onClick={() => openSignIn()}>
        Iniciar sesión
      </button>
    </div>
  );
}

function ChatConversation() {
  const { userId } = useAuth();
  const { openSignIn } = useClerk();
  const usage = useChatUsage(true);
  const sendMessage = useSendChatMessage();
  const [conversation, setConversation] = useState<Conversation>({
    ownerId: userId,
    entries: [],
    cleared: false,
  });
  const [draft, setDraft] = useState("");
  const [sessionExpired, setSessionExpired] = useState(false);
  const [limitReached, setLimitReached] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);

  // Si cambia el cliente (otra sesión), su conversación no debe verse.
  const entries = conversation.ownerId === userId ? conversation.entries : [];
  const remaining = usage.data?.remaining;
  const blocked = limitReached || remaining === 0;
  const pending = sendMessage.isPending;
  const canSend = !blocked && !pending && !sessionExpired && draft.trim().length > 0;

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [entries.length, pending]);

  function addEntry(entry: Omit<ChatEntry, "id">): number {
    const id = nextEntryId++;
    setConversation((current) => ({
      ownerId: userId,
      cleared: false,
      entries: [...(current.ownerId === userId ? current.entries : []), { ...entry, id }],
    }));
    return id;
  }

  function removeEntry(id: number) {
    setConversation((current) => ({
      ...current,
      entries: current.entries.filter((entry) => entry.id !== id),
    }));
  }

  function handleSubmit(event?: FormEvent) {
    event?.preventDefault();
    const message = draft.trim();
    if (!canSend) return;

    // AC-HU-54-5: un número de tarjeta no sale del navegador ni queda en el historial.
    if (containsCardNumber(message)) {
      addEntry({ role: "user", text: maskCardNumbers(message) });
      addEntry({ role: "model", text: CARD_DATA_REPLY, status: "sensitive_data" });
      setDraft("");
      return;
    }

    const history = entries.slice(-MAX_HISTORY).map(({ role, text }) => ({ role, text }));
    const userEntryId = addEntry({ role: "user", text: message });
    setDraft("");
    sendMessage.reset();

    sendMessage.mutate(
      { message, history },
      {
        onSuccess: (reply) => {
          addEntry({
            role: "model",
            text: reply.reply,
            status: reply.status,
            products: reply.products,
            actions: reply.actions,
            checkoutReady: reply.checkout_ready,
            suggestCatalog: reply.suggest_catalog,
          });
        },
        onError: (error) => {
          // El mensaje no se respondió: vuelve al campo para reenviarlo.
          removeEntry(userEntryId);
          setDraft(message);
          if (isSessionError(error)) setSessionExpired(true);
          if (isLimitError(error)) setLimitReached(true);
        },
      },
    );
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      handleSubmit();
    }
  }

  function endConversation() {
    sendMessage.reset();
    setConversation({ ownerId: userId, entries: [], cleared: true });
  }

  function handleSignIn() {
    setSessionExpired(false);
    openSignIn();
  }

  const otherError =
    sendMessage.error && !isSessionError(sendMessage.error) && !isLimitError(sendMessage.error)
      ? sendMessage.error
      : null;

  return (
    <>
      <div
        className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3 text-base"
        role="log"
        aria-live="polite"
        aria-label="Conversación con el asistente"
      >
        <p className="text-xs text-muted">
          Pregúntame por prendas, tallas y disponibilidad, pídeme recomendaciones o que arme tu
          carrito. No compartas datos de tarjeta: el pago lo haces tú en la pasarela. Esta
          conversación no se guarda: se borra al terminarla o al cerrar sesión.
        </p>
        {conversation.cleared && entries.length === 0 && (
          <p role="status" className="notice notice-success">
            Conversación borrada; no guardamos tus mensajes.
          </p>
        )}
        {entries.map((entry) => (
          <ChatBubble key={entry.id} entry={entry} />
        ))}
        {pending && (
          <p className="text-muted" role="status">
            Escribiendo…
          </p>
        )}
        <div ref={endRef} />
      </div>

      <div className="space-y-2 border-t border-border px-4 py-3">
        {sessionExpired && (
          <div role="alert" className="notice notice-warning space-y-2">
            <p>Tu sesión venció. Inicia sesión para continuar; tu carrito se conserva.</p>
            <button type="button" className="btn-primary w-full" onClick={handleSignIn}>
              Iniciar sesión
            </button>
          </div>
        )}
        {blocked && (
          <p role="alert" className="notice notice-warning">
            {LIMIT_MESSAGE}. Podrás volver a escribir mañana.
          </p>
        )}
        {otherError && <ErrorNotice error={otherError} />}

        <form onSubmit={handleSubmit} className="flex items-end gap-2">
          <label htmlFor="chat-message" className="sr-only">
            Escribe tu pregunta
          </label>
          <textarea
            id="chat-message"
            ref={inputRef}
            rows={2}
            maxLength={MAX_MESSAGE_LENGTH}
            value={draft}
            disabled={blocked || sessionExpired}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={blocked ? LIMIT_MESSAGE : "¿Hay buzo negro talla M?"}
            className="min-h-11 min-w-0 flex-1 resize-none rounded-[2px] border border-border-strong px-3 py-2 text-base disabled:bg-surface-alt"
          />
          <button
            type="submit"
            aria-label="Enviar mensaje"
            disabled={!canSend}
            className="btn-primary size-11 px-0"
          >
            <Send aria-hidden size={18} />
          </button>
        </form>

        <div className="flex items-center justify-between gap-2 text-xs text-muted">
          <span>
            {remaining !== undefined &&
              (remaining === 1 ? "Te queda 1 mensaje hoy" : `Te quedan ${remaining} mensajes hoy`)}
          </span>
          {entries.length > 0 && (
            <button type="button" className="underline" onClick={endConversation}>
              Terminar conversación
            </button>
          )}
        </div>
      </div>
    </>
  );
}

const ACTION_LABELS: Record<ChatCartAction["type"], string> = {
  add: "Agregado al carrito",
  update: "Cantidad actualizada",
  remove: "Quitado del carrito",
  re_reserve: "Reserva renovada",
};

/** Confirmación con los datos reales de lo que se aplicó en el carrito. */
function ActionConfirmations({ actions }: { actions: ChatCartAction[] }) {
  return (
    <ul aria-label="Cambios en tu carrito" className="mt-2 space-y-1 text-sm">
      {actions.map((action) => (
        <li
          key={`${action.type}-${action.product_name}-${action.color}-${action.size}`}
          className="flex items-start gap-1.5"
        >
          <Check aria-hidden size={16} className="mt-0.5 shrink-0 text-success" />
          <span>
            {ACTION_LABELS[action.type]}: {action.product_name} · {action.color} · {action.size}
            {action.type !== "remove" && ` (${action.quantity})`}
          </span>
        </li>
      ))}
    </ul>
  );
}

function ChatBubble({ entry }: { entry: ChatEntry }) {
  const isUser = entry.role === "user";
  const unanswered =
    entry.status === "out_of_scope" || entry.status === "fallback" || entry.suggestCatalog;

  return (
    <div className={isUser ? "flex justify-end" : "flex justify-start"}>
      <div
        className={
          isUser
            ? "max-w-[85%] rounded-[2px] bg-primary px-3 py-2 whitespace-pre-wrap text-primary-foreground"
            : "max-w-[92%] rounded-[2px] bg-surface-alt px-3 py-2 whitespace-pre-wrap"
        }
      >
        <span className="sr-only">{isUser ? "Tú: " : "Asistente: "}</span>
        {entry.text}
        {unanswered && (
          <Link to="/" className="mt-1 block font-medium underline">
            Ver catálogo
          </Link>
        )}
        {entry.actions && entry.actions.length > 0 && (
          <ActionConfirmations actions={entry.actions} />
        )}
        {entry.actions?.some((action) => action.type !== "re_reserve") && !entry.checkoutReady && (
          <Link to="/carrito" className="mt-1 block font-medium underline">
            Ver carrito
          </Link>
        )}
        {entry.checkoutReady && (
          <Link to="/checkout" className="btn-primary mt-2 w-full">
            Ir al pago
          </Link>
        )}
        {entry.products?.map((product) => (
          <ChatProductCard key={product.slug} product={product} />
        ))}
      </div>
    </div>
  );
}
