import { useState } from "react";
import { Link } from "react-router";
import { formatLegalDate, type LegalSlug, type PostSaleContact } from "@/features/legal/api";
import { apiFieldErrors, useFieldErrors, type FormErrors } from "@/shared/ui/useFieldErrors";
import { ErrorNotice, QueryFeedback, SuccessNotice } from "@/shared/ui/Feedback";
import {
  type AdminLegalDocument,
  useAdminLegal,
  useUpdateLegalDocument,
  useUpdatePostSaleContact,
} from "./api";

const DOCUMENT_META: Record<LegalSlug, { label: string; publicPath: string; hu: string }> = {
  "datos-personales": {
    label: "Tratamiento de datos",
    publicPath: "/datos-personales",
    hu: "HU-55",
  },
  terminos: {
    label: "Términos y condiciones",
    publicPath: "/terminos",
    hu: "HU-56",
  },
  garantias: {
    label: "Política de garantías",
    publicPath: "/garantias",
    hu: "HU-57",
  },
};

function DocumentEditorForm({ document }: { document: AdminLegalDocument }) {
  const [title, setTitle] = useState(document.title);
  const [content, setContent] = useState(document.content);
  const { setErrors, clearError, accessibility, fieldError } = useFieldErrors();
  const [savedAt, setSavedAt] = useState<string | null>(null);
  const updateDocument = useUpdateLegalDocument();

  const meta = DOCUMENT_META[document.slug];

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setErrors({});
    setSavedAt(null);
    const trimmedTitle = title.trim();
    const trimmedContent = content.trim();
    const errors: FormErrors = {};
    if (!trimmedTitle) errors.title = "El título del documento es obligatorio.";
    if (!trimmedContent) errors.content = "El contenido del documento es obligatorio.";
    setErrors(errors);
    if (Object.keys(errors).length) return;

    try {
      const updated = await updateDocument.mutateAsync({
        slug: document.slug,
        title: trimmedTitle,
        content: trimmedContent,
      });
      setTitle(updated.title);
      setContent(updated.content);
      setSavedAt(updated.updated_at);
    } catch (error) {
      setErrors(apiFieldErrors(error));
    }
  }

  return (
    <form noValidate onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
        <span>
          {meta.hu} · Última actualización vigente:{" "}
          <strong className="text-foreground">
            {formatLegalDate(savedAt ?? document.updated_at)}
          </strong>
        </span>
        <Link
          to={meta.publicPath}
          target="_blank"
          rel="noopener noreferrer"
          className="font-semibold text-foreground underline underline-offset-4"
        >
          Ver página pública ({meta.publicPath})
        </Link>
      </div>

      <ErrorNotice error={updateDocument.error} />
      {savedAt && (
        <SuccessNotice>
          Documento actualizado correctamente. Fecha vigente: {formatLegalDate(savedAt)}.
        </SuccessNotice>
      )}

      <label className="field">
        <span>Título del documento</span>
        <input
          type="text"
          maxLength={160}
          {...accessibility("title")}
          value={title}
          disabled={updateDocument.isPending}
          onChange={(e) => {
            setTitle(e.target.value);
            clearError("title");
          }}
        />
        {fieldError("title")}
      </label>

      <label className="field">
        <span>Contenido (separa los párrafos con una línea en blanco)</span>
        <textarea
          rows={10}
          {...accessibility("content")}
          value={content}
          disabled={updateDocument.isPending}
          onChange={(e) => {
            setContent(e.target.value);
            clearError("content");
          }}
        />
        {fieldError("content")}
      </label>

      <div className="flex justify-end">
        <button type="submit" disabled={updateDocument.isPending} className="btn-primary">
          {updateDocument.isPending ? "Guardando..." : "Guardar documento"}
        </button>
      </div>
    </form>
  );
}

function PostSaleContactForm({ contact }: { contact: PostSaleContact }) {
  const [whatsappNumber, setWhatsappNumber] = useState(contact.whatsapp_number);
  const [whatsappMessage, setWhatsappMessage] = useState(contact.whatsapp_message);
  const { setErrors, clearError, accessibility, fieldError } = useFieldErrors();
  const [savedContact, setSavedContact] = useState<PostSaleContact | null>(null);
  const updateContact = useUpdatePostSaleContact();

  const current = savedContact ?? contact;

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setErrors({});
    setSavedContact(null);
    if (!/^\+?[\d\s()-]{8,25}$/.test(whatsappNumber.trim())) {
      setErrors({
        whatsapp_number:
          "Ingresa un número de WhatsApp con indicativo de país (ej. +57 300 000 0000).",
      });
      return;
    }

    try {
      const updated = await updateContact.mutateAsync({
        whatsapp_number: whatsappNumber.trim(),
        whatsapp_message: whatsappMessage.trim(),
      });
      setWhatsappNumber(updated.whatsapp_number);
      setWhatsappMessage(updated.whatsapp_message);
      setSavedContact(updated);
    } catch (error) {
      setErrors(apiFieldErrors(error));
    }
  }

  return (
    <form noValidate onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
      <p className="text-sm text-muted">
        Este enlace y número se muestran <strong>únicamente</strong> en{" "}
        <code className="text-foreground">/terminos</code> y{" "}
        <code className="text-foreground">/garantias</code> para gestionar cambios, garantías y
        devoluciones por WhatsApp (HU-58).
      </p>

      <ErrorNotice error={updateContact.error} />
      {savedContact && (
        <SuccessNotice>
          Contacto de postventa guardado ({savedContact.display_number}).
        </SuccessNotice>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <label className="field">
          <span>Número de WhatsApp (con indicativo)</span>
          <input
            type="tel"
            maxLength={25}
            placeholder="+57 300 000 0000"
            {...accessibility("whatsapp_number")}
            value={whatsappNumber}
            disabled={updateContact.isPending}
            onChange={(e) => {
              setWhatsappNumber(e.target.value);
              clearError("whatsapp_number");
            }}
          />
          {fieldError("whatsapp_number")}
        </label>

        <div className="rounded-[2px] border border-border bg-surface-alt p-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-wider text-muted">
            Vista previa actual
          </p>
          <p className="mt-1 font-semibold text-foreground">{current.display_number}</p>
          <a
            href={current.whatsapp_url}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-1 inline-block text-xs underline underline-offset-4"
          >
            Probar enlace de WhatsApp
          </a>
        </div>
      </div>

      <label className="field">
        <span>Mensaje prellenado (opcional)</span>
        <textarea
          rows={2}
          maxLength={300}
          {...accessibility("whatsapp_message")}
          value={whatsappMessage}
          disabled={updateContact.isPending}
          onChange={(e) => {
            setWhatsappMessage(e.target.value);
            clearError("whatsapp_message");
          }}
        />
        {fieldError("whatsapp_message")}
      </label>

      <div className="flex justify-end">
        <button type="submit" disabled={updateContact.isPending} className="btn-primary">
          {updateContact.isPending ? "Guardando..." : "Guardar contacto"}
        </button>
      </div>
    </form>
  );
}

export function LegalAdminPage() {
  const { data, isPending, error, refetch } = useAdminLegal();
  const [selectedSlug, setSelectedSlug] = useState<LegalSlug>("datos-personales");

  if (isPending || error || !data) {
    return (
      <div className="space-y-4">
        <h1>Documentos legales y postventa</h1>
        <QueryFeedback pending={isPending} error={error} retry={refetch} />
      </div>
    );
  }

  const activeDocument =
    data.documents.find((doc) => doc.slug === selectedSlug) ?? data.documents[0];

  return (
    <div className="space-y-8">
      <header className="border-b border-border pb-4">
        <span className="text-xs font-semibold uppercase tracking-wider text-muted">
          Políticas y postventa · HU-55 a HU-58
        </span>
        <h1 className="mt-1">Documentos legales y postventa</h1>
        <p className="mt-2 max-w-2xl text-sm text-muted">
          Edita los textos legales vigentes y el canal de WhatsApp para cambios, garantías y
          devoluciones. Al guardar un documento se actualiza automáticamente su fecha de vigencia.
        </p>
      </header>

      <section aria-labelledby="legal-docs-heading" className="panel space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <h2 id="legal-docs-heading">Documentos legales</h2>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Seleccionar documento">
            {data.documents.map((doc) => {
              const isSelected = activeDocument?.slug === doc.slug;
              return (
                <button
                  key={doc.slug}
                  type="button"
                  aria-pressed={isSelected}
                  onClick={() => setSelectedSlug(doc.slug)}
                  className={isSelected ? "btn-primary" : "btn-secondary"}
                >
                  {DOCUMENT_META[doc.slug]?.label ?? doc.title}
                </button>
              );
            })}
          </div>
        </div>

        {activeDocument && (
          <DocumentEditorForm
            key={`${activeDocument.slug}:${activeDocument.updated_at}`}
            document={activeDocument}
          />
        )}
      </section>

      <section aria-labelledby="postsale-contact-heading" className="panel space-y-4">
        <h2 id="postsale-contact-heading" className="border-b border-border pb-3">
          Contacto de postventa por WhatsApp
        </h2>
        <PostSaleContactForm
          key={data.post_sale_contact.updated_at}
          contact={data.post_sale_contact}
        />
      </section>
    </div>
  );
}
